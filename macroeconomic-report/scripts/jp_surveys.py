"""Dated Japanese polls (A/B) and separate institution forecasts (C)."""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

if __package__:
    from . import eu_surveys as weeks, jp_rules, jp_tables as tables
else:
    import eu_surveys as weeks
    import jp_rules
    import jp_tables as tables

SEARCH = {
    "JP-GDP": ["Japan GDP quarterly q/q Reuters poll median first estimate", "日本 GDP 1次速報 前期比 事前調査",
               "Japan GDP SA QoQ preliminary consensus GGMA Day Ahead"],
    "JP-CORE": ["Japan nationwide CPI excluding fresh food Reuters poll", "全国 生鮮食品を除く 事前予測 ロイター調査",
                "JN Natl CPI Ex Fresh Food YoY consensus GGMA Day Ahead"],
    "JP-RATE": ["Bank of Japan next meeting policy rate Reuters poll economists", "日銀 決定会合 事前調査 政策金利",
                "BoJ decision preview consensus target rate economists"],
}
JN = re.compile(r"JN (\d\d-\d\d \d\d:\d\d) (GDP \(q/q\)|National CPI Ex Fresh Food \(y/y\)) "
                r"([1-4]Q P|[A-Z][a-z]{2}) ([-\d.]+) (?:[-\d.]+|--)")
RATE = re.compile(r"Bank of Japan [–-] Policy Rate [-\d.]+ (\w+ \d+, 20\d\d) (?:[-\d.]+|--) ([-\d.]+)")


def quarter(day, label):
    # A first estimate appears in the second month of the following quarter.
    end = (day.replace(day=1)-timedelta(days=1)).replace(day=1)-timedelta(days=1)
    if label != f"{end.month//3}Q P" or end.month % 3:
        return None
    return f"{end.year}Q{end.month//3}"


def week(raw, issued):
    text = tables.pdf(raw, 32)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    if not any(line == "THE GLOBAL WEEK AHEAD" and lines[i+1] == issued.strftime("%B %d, %Y").replace(" 0", " ")
               for i, line in enumerate(lines[:-1])):
        raise ValueError("check dated weekly report")
    header = ""
    for line in lines:
        line = line.replace("−", "-").replace("’", "'")
        if line.startswith(("Country Date Time", "Rate Current Rate")):
            header = line
        jp, rate = JN.fullmatch(line), RATE.fullmatch(line)
        if jp and header == "Country Date Time Indicator Period Consensus Latest":
            local = next((issued+timedelta(days=i) for i in range(1, 10)
                          if (issued+timedelta(days=i)).strftime("%m-%d") == jp[1][:5]), None)
            if not local:
                continue
            # Scotia's eastern calendar often places a Tokyo morning release on the previous date.
            event = datetime.fromisoformat(f"{local}T{jp[1][-5:]}").replace(tzinfo=ZoneInfo("America/Toronto"))
            day = event.astimezone(jp_rules.JST).date()
            previous = day.replace(day=1)-timedelta(days=1)
            if jp[2].startswith("GDP") and jp[3].endswith("Q P"):
                metric, period = "JP-GDP", quarter(day, jp[3])
                if not period:
                    continue
            elif "CPI" in jp[2] and previous.strftime("%b") == jp[3]:
                metric, period = "JP-CORE", previous.strftime("%Y-%m")
            else:
                continue
            value = jp[4]
        elif rate and header == "Rate Current Rate Next Meeting Scotia's Forecasts Consensus Forecasts":
            day = tables.eng(rate[1])
            if not 0 < (day-issued).days <= 10:
                continue
            metric, period, value = "JP-RATE", str(day), rate[2]
        else:
            continue
        yield dict(metric=metric, period=period, value=format(tables.numeric(value), "f"), unit="%",
                   series=jp_rules.SPEC[metric][0], scheduled_day=str(day), agency="Scotiabank Global Economics",
                   available_by=weeks.issue_stamp(issued).isoformat(), source=weeks.issue_url(issued),
                   precision="day", requires_check=["sample", "method", "frozen"], access="free-anonymous")


SITEMAP = "https://ggma-app.com/sitemap.xml"
ARTICLE = re.compile(r"https://ggma-app\.com/public-article/[a-z0-9-]+-ggma-day-ahead-\d+")
EVENT = re.compile(r"(\d\d:\d\d) (CEST|CET) · JN (GDP SA QoQ|Natl CPI Ex Fresh Food YoY|BoJ Policy Rate)"
                   r"(?: \(([^)]+)\))?: consensus ([-+]?\d+(?:\.\d+)?)%(?:, previous .*)?")


def previews(raw, days):
    """Use sitemap dates for discovery only. The article must independently establish timing."""
    found = set()
    for item in ET.fromstring(raw).findall("{*}url"):
        url = item.findtext("{*}loc") or ""
        modified = item.findtext("{*}lastmod") or ""
        if ARTICLE.fullmatch(url) and modified[:10] in days and url not in found:
            found.add(url)
            yield url


def day_ahead(raw, url):
    """Accept explicit consensus cells only. Reject later updates and mismatched event dates."""
    if not ARTICLE.fullmatch(url):
        raise ValueError("unsupported preview URL")
    html = raw.decode("utf-8-sig")
    articles = re.findall(r'<script type="application/ld\+json">\s*(.*?)</script>', html, re.S)
    meta, = [v for block in articles if isinstance(v := json.loads(block), dict) and v.get("@type") == "NewsArticle"]
    if meta["url"] != url or meta.get("isAccessibleForFree") is not True:
        raise ValueError("check public article identity")
    published, modified = [datetime.fromisoformat(meta[k]) for k in ("datePublished", "dateModified")]
    if not published.tzinfo or not modified.tzinfo or modified < published:
        raise ValueError("check preview publication and revision timestamps")
    body, = re.findall(r"<article>(.*?)</article>", html, re.S)
    label = tables.match(r"</time></p><p>(\w+, \d+ \w+ 20\d\d) ", body)[1]
    day = datetime.strptime(label, "%A, %d %B %Y").date()
    if label.split(",")[0] != day.strftime("%A"):
        raise ValueError("wrong preview weekday")
    for cell in re.findall(r"<li><p>(.*?)</p></li>", body, re.S):
        m = EVENT.fullmatch(tables.clean(cell).replace("−", "-"))
        if not m:
            continue
        event = datetime.fromisoformat(f"{day}T{m[1]}").replace(tzinfo=ZoneInfo("Europe/Berlin"))
        if event.tzname() != m[2] or modified >= event:
            continue
        local = event.astimezone(jp_rules.JST).date()
        if m[3] == "GDP SA QoQ":
            metric, period = "JP-GDP", quarter(local, m[4])
            if not period:
                continue
        elif m[3] == "Natl CPI Ex Fresh Food YoY":
            prev = local.replace(day=1) - timedelta(days=1)
            if prev.strftime("%b") != m[4]:
                continue
            metric, period = "JP-CORE", prev.strftime("%Y-%m")
        else:
            metric, period = "JP-RATE", local.isoformat()
        yield dict(metric=metric, period=period, value=m[5], unit="%", series=jp_rules.SPEC[metric][0],
                   agency="GGMA Day Ahead", source=url, scheduled_day=local.isoformat(),
                   available_by=modified.isoformat(), precision="timestamp", access="free-anonymous",
                   requires_check=["sample", "method", "frozen"])


def published_poll(r, actual, cutoff):
    """A publication strictly before the Japanese release day is safe even without a release minute."""
    available = datetime.fromisoformat(r["available_by"])
    if r["scheduled_day"] != actual["publication_day"] or available > cutoff:
        return None
    if (available.astimezone(jp_rules.JST).date().isoformat() == actual["publication_day"]
            and r.get("precision") != "timestamp"):
        return None
    if actual.get("precision") == "minute":
        if not available < datetime.fromisoformat(actual["released"]) <= cutoff:
            return None
    elif available.astimezone(jp_rules.JST).date().isoformat() >= actual["publication_day"]:
        return None
    if available.microsecond:
        # Handoff timestamps have second precision. Round availability up.
        available = available.replace(microsecond=0) + timedelta(seconds=1)
        if available > cutoff or available >= datetime.fromisoformat(actual["released"]):
            return None
    return dict(r, actual_id=actual["id"], role="consensus", grade="B",
                exact=r.get("precision") == "timestamp",
                source_type="secondary", released=available.isoformat())


def _extract(r, actual, cutoff, public):
    metric = r["metric"]
    released = datetime.fromisoformat(r["released"])
    first = (datetime.fromisoformat(r["first_release"])
             if jp_rules.disclosed(r.get("first_release", "")) else None)
    known_freeze = jp_rules.disclosed(r.get("frozen", ""))
    frozen = datetime.fromisoformat(r["frozen"]) if known_freeze else None
    gaps = [k for k in ("sample", "method", "frozen", "first_release") if not jp_rules.disclosed(r.get(k, ""))]
    grade = r.get("grade", "").strip().upper() or ("B" if gaps else "A")
    if (metric not in SEARCH or r["series"] != jp_rules.SPEC[metric][0] or r["unit"] != "%"
            or grade not in {"A", "B", "C"} or (grade == "A" and gaps)
            or not released.tzinfo or released > cutoff
            or frozen and (not frozen.tzinfo or frozen > released)
            or not public(r["source"]) or not jp_rules.disclosed(r["agency"])
            or not actual.get("publication_day") or actual.get("status") in {"missing", "revised"}):
        raise ValueError("invalid Japan survey or first release evidence")
    if first:
        if (not first.tzinfo or not released < first <= cutoff
                or first.astimezone(jp_rules.JST).date().isoformat() != actual["publication_day"]
                or actual.get("precision") == "minute" and first != datetime.fromisoformat(actual["released"])):
            raise ValueError("survey does not precede matching first release")
    elif released.astimezone(jp_rules.JST).date().isoformat() >= actual["publication_day"]:
        raise ValueError("same-day poll needs precise first release")
    value = tables.numeric(r["value"])
    record = dict(metric=metric, period=r["period"], series=r["series"], value=format(value, "f"), unit="%",
                  agency=r["agency"], source=r["source"], grade=grade, released=released.isoformat(), exact=True,
                  role="reference" if grade == "C" else "consensus", access="free-anonymous",
                  source_type="secondary", actual_id=actual["id"], requires_check=gaps)
    for field in ("sample", "method", "frozen", "first_release"):
        if field not in gaps:
            record[field] = r[field]
    if grade == "A":
        record["surprise_pp"] = format(tables.numeric(actual["value"])-value, "f")
    return record


def checked(raw, actuals, cutoff, public, on_error=None):
    """Read named pre-release extracts. A bad row must not erase valid independent evidence."""
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if (not rows.fieldnames or len(set(rows.fieldnames)) != len(rows.fieldnames)
            or not {"metric","period","series","agency","source","unit","value","released"} <= set(rows.fieldnames)):
        raise ValueError("invalid Japan survey columns")
    for r in rows:
        key = r["metric"], r["period"]
        if key not in actuals:
            continue
        try:
            if None in r or None in r.values():
                raise ValueError("incomplete survey fields")
            yield _extract(r, actuals[key], cutoff, public)
        except (ValueError, TypeError, ArithmeticError, LookupError):
            if not on_error:
                raise ValueError("invalid Japan survey or first release evidence") from None
            on_error(rows.line_num)
