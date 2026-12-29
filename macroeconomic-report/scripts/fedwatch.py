"""Offline diagnostic for synthetic Current tables. No network or report import."""
import argparse
import calendar
import json
import re
import sys
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo


DATE = r"(\d{1,2})\s+([A-Za-z]+|\d{1,2}月)\s+(\d{4})"
RANGE = re.compile(r"([0-9]+)\s*[-–]\s*([0-9]+)(?:\s*\(Current\))?\s+([0-9]+(?:\.[0-9]+)?)%")
PAGE = "https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool"


def parse_date(day, month, year):
    m = int(month[:-1]) if month.endswith("月") else list(calendar.month_abbr).index(month[:3].title())
    return date(int(year), m, int(day))


def parse_current(text, expected_ranges=None):
    # The date in the first data row follows the Meeting Date header. The
    # chart title can be present in an accessibility snapshot as well.
    # A browser accessibility snapshot repeats each row in its child cells.
    rows = re.findall(r'^\s*- row "([^"\n]+)"', text, re.M)
    if rows:
        text = "\n".join(rows)
    meeting = re.search(r"Meeting Date.*?" + DATE + r"\s+ZQ\w+", text, re.S | re.I)
    table = re.search(r"Target Rate\s*\(bps\)\s+Probability\s*\(%\)\s+Now\b(.*?)"
                      r"Data as of\s+" + DATE + r"\s+(\d{1,2}:\d{2}:\d{2})\s+(C[DS]?T|E[DS]?T)\b",
                      text, re.S | re.I)
    if not meeting or not table:
        raise ValueError("missing meeting, Now column or timestamp in the rendered Current view")
    day = parse_date(*meeting.groups())
    body, d, m, y, clock, zone = table.groups()
    local = datetime.combine(parse_date(d, m, y), time.fromisoformat(clock.zfill(8)))
    eastern = ZoneInfo("America/New_York")
    local = local.replace(tzinfo=ZoneInfo("America/Chicago") if zone.upper().startswith("C") else eastern)
    if len(zone) == 3 and zone.upper() != local.tzname():
        raise ValueError("time zone label and daylight saving rules disagree")
    stamp = local.astimezone(eastern)
    if day < stamp.date():
        raise ValueError("meeting predates quote")
    bins = {}
    current = []
    previous = None
    for line in body.splitlines():
        line = line.strip()
        if not re.match(r"^\d+\s*[-–]", line):
            continue
        hit = RANGE.match(line)
        if not hit:
            raise ValueError("missing Now probability")
        low, high, number = hit.groups()
        key = f"{low}-{high}bp"
        value = Decimal(number)
        if (int(high) - int(low) != 25 or previous is not None and int(low) != previous
                or key in bins or not 0 <= value <= 100):
            raise ValueError("invalid or duplicate target range or probability")
        previous = int(high)
        bins[key] = value
        if "(Current)" in hit.group():
            current.append(key)
    if expected_ranges is not None and list(bins) != list(expected_ranges):
        raise ValueError("source bin list mismatch, including zero-probability endpoints")
    tolerance = sum(Decimal("0.5").scaleb(x.as_tuple().exponent) for x in bins.values())
    if len(current) != 1 or abs(sum(bins.values()) - 100) > tolerance:
        raise ValueError("incomplete or inconsistent distribution")
    return {"source": PAGE, "meeting": day.isoformat(), "released": stamp.isoformat(sep=" "),
            "current": current[0],
            "probabilities_pct": {k: str(v) for k, v in bins.items()}}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--expected-ranges", nargs="+", required=True, help="independent ordered list, e.g. 400-425bp 425-450bp")
    args = cli.parse_args()
    try:
        print(json.dumps(parse_current(sys.stdin.read(), args.expected_ranges), ensure_ascii=False, indent=2))
    except ValueError as exc:
        sys.exit(f"FedWatch: {exc}")
