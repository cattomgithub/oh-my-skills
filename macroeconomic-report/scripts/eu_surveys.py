"""Locate public pre-release survey rows without treating a bank forecast as consensus."""
from __future__ import annotations

import io
import re
from datetime import date, datetime, timedelta, time
from zoneinfo import ZoneInfo

SCOTIA = ("https://www.scotiabank.com/content/dam/scotiabank/sub-brands/scotiabank-economics/"
          "english/documents/the-global-week-ahead/globalweekahead")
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
