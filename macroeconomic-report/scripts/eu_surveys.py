"""Locate public pre-release survey rows without treating a bank forecast as consensus."""
from __future__ import annotations

import io
import re
from datetime import date, datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo

SCOTIA = ("https://www.scotiabank.com/content/dam/scotiabank/sub-brands/scotiabank-economics/"
          "english/documents/the-global-week-ahead/globalweekahead")
MNI = re.compile(r"https://media\.marketnews\.com/[A-Za-z0-9_-]*EZCPI_Preview_[A-Za-z0-9_-]+\.pdf", re.I)
NUM = r"[-+]?\d+(?:\.\d+)?"
EC = re.compile(r"EC (\d\d-\d\d) \d\d:\d\d (GDP \(q/q\)|Euro zone (?:Core )?CPI Estimate \(y/y\)) "
                rf"([1-4]Q A|[A-Z][a-z]{{2}} P) ({NUM}) (?:{NUM}|--)")
BANK = re.compile(rf"Bank of England [–-] Bank Rate {NUM} ([A-Za-z]+ \d{{1,2}}, \d{{4}}) (?:{NUM}|--) ({NUM})")
SOURCES = {
    "EU-GDP": "Euro area GDP q/q advance EC 1Q–4Q A",
    "EU-HICP": "Euro zone CPI Estimate y/y preliminary",
    "EU-COREHICP": "Euro zone Core CPI Estimate y/y preliminary",
    "UK-BANK": "Bank of England Bank Rate consensus next meeting",
}
SEARCH = {
    "EU-GDP": ["Scotiabank The Global Week Ahead EC GDP (q/q) A",
               "euro area flash GDP q/q economists Reuters poll"],
    "EU-HICP": ["MNI Eurozone Inflation Preview HICP consensus", "Eurostat flash CPI Reuters poll"],
    "EU-COREHICP": ["MNI Eurozone Inflation Preview core HICP consensus", "euro area flash core Reuters poll"],
    "UK-BANK": ["Scotiabank Bank of England Consensus Forecasts", "Bank Rate MPC Reuters poll economists"],
}


def preceding_friday(event):
    return event - timedelta(days=(event.weekday() - 4) % 7 or 7)


def gdp_issues(period):
    """Search windows only. A printed EC quarter, event date and consensus are still required."""
    year, quarter = map(int, period.split("Q"))
    following = date(year + (quarter == 4), quarter * 3 % 12 + 1, 1)
    return {preceding_friday(following + timedelta(days=i)) for i in range(26, 33)}


def issue_url(issued):
    return SCOTIA + issued.strftime("%Y%m%d") + ".pdf"


def issue_stamp(issued):
    # Date-only research: conservative source-local end of day, never a guessed intraday timestamp.
    return datetime.combine(issued, time(23, 59, 59), ZoneInfo("America/Toronto"))


def parse_page(text, issued):
    header = ""
    page = "\n".join(" ".join(line.split()) for line in text.splitlines())
    stamp = issued.strftime("%B %d, %Y").replace(" 0", " ")
    if "THE GLOBAL WEEK AHEAD\n" + stamp not in page:
        return
    for line in page.splitlines():
        if line.startswith(("Country Date Time", "Rate Current Rate")):
            header = line
            continue
        ec, bank = EC.fullmatch(line), BANK.fullmatch(line)
        if ec and header == "Country Date Time Indicator Period Consensus Latest":
            dates = [issued + timedelta(days=i) for i in range(1, 11)]
            scheduled = next((d for d in dates if d.strftime("%m-%d") == ec[1]), None)
            if not scheduled:
                continue
            if ec[2].startswith("GDP") and ec[3].endswith("Q A"):
                last = scheduled.replace(day=1) - timedelta(days=1)
                if last.month != int(ec[3][0]) * 3:
                    continue
                metric, period = "EU-GDP", f"{last.year}Q{ec[3][0]}"
            elif "CPI" in ec[2] and ec[3].endswith(" P"):
                month = datetime.strptime(ec[3][:3], "%b").month
                period = f"{scheduled.year - (month > scheduled.month)}-{month:02}"
                if (scheduled - date.fromisoformat(period + "-01")).days > 45:
                    continue
                metric = "EU-COREHICP" if "Core" in ec[2] else "EU-HICP"
            else:
                continue
            value = ec[4]
        elif bank and header == "Rate Current Rate Next Meeting Scotia's Forecasts Consensus Forecasts":
            scheduled = datetime.strptime(bank[1], "%B %d, %Y").date()
            if not 0 < (scheduled - issued).days <= 10:
                continue
            metric, period, value = "UK-BANK", scheduled.isoformat(), bank[2]
        else:
            continue
        yield dict(metric=metric, role="consensus", period=period, value=value, unit="%",
                   scheduled_day=scheduled.isoformat(), publication_day=issued.isoformat(),
                   available_by=issue_stamp(issued).isoformat(), agency="Scotiabank Global Economics",
                   access="free-anonymous", source_type="secondary")


def read_week(raw, issued):
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 40:
            raise ValueError("invalid weekly report")
        for i, page in enumerate(reader.pages, start=1):
            for row in parse_page(page.extract_text(), issued):
                yield dict(row, page=i, source=issue_url(issued) + f"#page={i}")
    except Exception as exc:
        raise ValueError("verify the dated weekly PDF and Consensus column manually (optional pypdf)") from exc


def mni_preview(raw, url):
    """Read only explicitly labelled survey entries, never forecast prose or a post-release review."""
    if not MNI.fullmatch(url):
        raise ValueError("expected public MNI Eurozone inflation preview")
    if raw.startswith(b"%PDF-"):
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw))
            if reader.is_encrypted or not 1 <= len(reader.pages) <= 60:
                raise ValueError("unexpected MNI file")
            text = reader.pages[0].extract_text()
        except Exception as exc:
            raise ValueError("check MNI preview in browser or pass first-page text") from exc
    else:
        text = raw.decode("utf-8-sig")
    page = "\n".join(" ".join(line.split()) for line in text.splitlines())
    title = re.search(r"^MNI Eurozone Inflation Preview [–-] ([A-Za-z]+ 20\d\d)$", page, re.M)
    stamp = re.search(r"^([A-Za-z]+ \d{1,2}, 20\d\d)$", page[:400], re.M)
    event = re.search(r"Eurozone [–-] \d{4} (?:GMT|BST|CET|CEST) ([A-Za-z]+) (\d{1,2})\b", page)
    if not (title and stamp and event and page.count("Eurozone MNI Consensus:") == 1):
        raise ValueError("check dated preview, euro area release and labelled consensus table")
    reference = datetime.strptime(title[1], "%B %Y").date()
    published = datetime.strptime(stamp[1], "%B %d, %Y").date()
    month = datetime.strptime(event[1][:3], "%b").month
    scheduled = date(reference.year + (month < reference.month), month, int(event[2]))
    if not (reference <= published < scheduled and 0 <= (scheduled - reference).days <= 45):
        raise ValueError("not a pre-release MNI survey")
    block = page.split("Eurozone MNI Consensus:")[1].strip().splitlines()[:2]
    # No source time zone in the PDF. Use an upper bound, not an invented posting time.
    latest = datetime.combine(published, time(23, 59, 59), timezone.utc) + timedelta(hours=12)
    for line in block:
        match = re.fullmatch(rf"[•-]?\s*(Core\s*:?\s*)?HICP\s*:?\s*({NUM})% Y/Y(?:\s+\(vs [^)]*\))?", line)
        if match:
            yield dict(metric="EU-COREHICP" if match[1] else "EU-HICP", role="consensus",
                       period=reference.strftime("%Y-%m"), value=match[2], unit="%",
                       scheduled_day=scheduled.isoformat(), publication_day=published.isoformat(),
                       available_by=latest.isoformat(), agency="MNI", page=1,
                       source=url + "#page=1", access="free-anonymous", source_type="public")
