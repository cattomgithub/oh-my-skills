"""Pre-release Japanese survey leads. Keep incomplete press evidence separate from admissible polls."""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

if __package__:
    from . import eu_surveys as weeks, jp_rules, jp_tables as tables
else:
    import eu_surveys as weeks
    import jp_rules
    import jp_tables as tables

SEARCH = {
    "JP-GDP": ["Japan GDP quarterly q/q Reuters poll median first estimate", "日本 GDP 1次速報 前期比 事前調査"],
    "JP-CORE": ["Japan nationwide CPI excluding fresh food Reuters poll", "全国 生鮮食品を除く 事前予測 ロイター調査"],
    "JP-RATE": ["Bank of Japan next meeting policy rate Reuters poll economists", "日銀 決定会合 事前調査 政策金利"],
}
JN = re.compile(r"JN (\d\d-\d\d \d\d:\d\d) (GDP \(q/q\)|National CPI Ex Fresh Food \(y/y\)) "
                r"([1-4]Q P|[A-Z][a-z]{2}) ([-\d.]+) (?:[-\d.]+|--)")
RATE = re.compile(r"Bank of Japan [–-] Policy Rate [-\d.]+ (\w+ \d+, 20\d\d) (?:[-\d.]+|--) ([-\d.]+)")


def week(raw, issued):
    text = tables.pdf(raw, 32)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    if not any(line == "THE GLOBAL WEEK AHEAD" and lines[i+1] == issued.strftime("%B %d, %Y").replace(" 0", " ")
               for i, line in enumerate(lines[:-1])):
        raise ValueError("check dated weekly report")
    header = ""
    for line in lines:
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
                if previous.month-1 != 3*int(jp[3][0]):
                    continue
                metric, period = "JP-GDP", f"{previous.year}Q{jp[3][0]}"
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
                   requires_check=["sample", "method", "frozen"], access="free-anonymous")


def checked(raw, actuals, cutoff, public):
    """A normalized extract of a named public poll. No network access to supplied URLs."""
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        metric, p = r["metric"], r["period"]
        if (metric, p) not in actuals:
            continue
        actual = actuals[metric, p]
        frozen, released, first = [datetime.fromisoformat(r[k]) for k in ("frozen", "released", "first_release")]
        if (metric not in SEARCH or r["series"] != jp_rules.SPEC[metric][0] or r["unit"] != "%"
                or any(not d.tzinfo for d in (frozen, released, first)) or not frozen <= released < first <= cutoff
                or first.astimezone(jp_rules.JST).date().isoformat() != actual["publication_day"]
                or not public(r["source"]) or not r["agency"].strip()
                or any(r[k].strip().lower() in ("", "未知", "未披露", "n/a", "unknown", "—") for k in ("sample","method"))):
            raise ValueError("invalid Japan survey or first release evidence")
        value = tables.numeric(r["value"])
        yield dict(r, role="consensus", access="free-anonymous", source_type="secondary",
                   actual_id=actual["id"], surprise_pp=format(tables.numeric(actual["value"])-value, "f"))
