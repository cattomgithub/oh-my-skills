"""Read public DTCC CFTC cumulative rates tapes. Never turn a spot swap into a forward."""
from __future__ import annotations

import csv
import io
import re
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zipfile import ZipFile
from zoneinfo import ZoneInfo


NY = ZoneInfo("America/New_York")
UTC = timezone.utc
BASE = "https://pddata.dtcc.com/ppd/api/report/cumulative/cftc/"
GUIDE = "https://kgc0418-tdw-data2-0.s3.amazonaws.com/gtr/static/gtr/docs/RT_PPD_quick_ref_guide.pdf"
NAME = re.compile(r"CFTC_CUMULATIVE_RATES_(\d{4}_\d\d_\d\d)\.zip")
SOFR = {"USD-SOFR-COMPOUND", "USD-SOFR-OIS COMPOUND", "USD-SOFR"}
ID = "Dissemination Identifier"
OLD = "Original Dissemination Identifier"
REQUIRED = {
    ID, OLD, "Action type", "Event type", "Execution Timestamp", "Effective Date", "Expiration Date",
    "Asset Class", "UPI FISN", "UPI Underlier Name", "Notional currency-Leg 1", "Notional currency-Leg 2",
    "Fixed rate-Leg 1", "Fixed rate-Leg 2", "Spread-Leg 1", "Spread-Leg 2", "Package indicator",
    "Non-standardized term indicator", "Other payment amount", "Other payment type", "Post-priced swap indicator",
    "Embedded Option type", "Amendment indicator",
}


def archive_name(day):
    return day.strftime("CFTC_CUMULATIVE_RATES_%Y_%m_%d.zip")


def published_by(day):
    # PPD guide, Cumulative Slice Reports: the UTC *publication* day, not execution date.
    return datetime.combine(day, time(23, 59, 59), UTC)


def _rows(raw, day):
    with ZipFile(io.BytesIO(raw)) as archive:
        if len(archive.infolist()) != 1:
            raise ValueError("archive_members")
        item = archive.infolist()[0]
        if (item.filename != archive_name(day)[:-4]+".csv" or item.flag_bits & 1
                or not 0 < item.file_size <= 96_000_000):
            raise ValueError("archive_identity_or_size")
        with archive.open(item) as stream:
            rows = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig", newline=""), strict=True)
            if (not rows.fieldnames or len(rows.fieldnames) != len(set(rows.fieldnames))
                    or not REQUIRED <= set(rows.fieldnames)):
                raise ValueError("dtcc_schema")
            for row in rows:
                if None in row or None in row.values():
                    raise ValueError("dtcc_row_length")
                yield row


# Spot eligibility, not a convention for calculating maturity dates. Use a full week
# guard where no reviewed holiday schedule is available. See references/us-ois.md.
_HOLIDAYS = {2026: set("0101 0119 0216 0525 0619 0703 0907 1012 1111 1126 1225".split()),
             2027: set("0101 0118 0215 0326 0531 0618 0705 0906 1011 1111 1125 1224".split())}


def spot_guard(quoted):
    day = quoted
    count = 0
    while count < 2:
        day += timedelta(days=1)
        if day.year not in _HOLIDAYS:
            return quoted + timedelta(days=7)
        if day.weekday() < 5 and day.strftime("%m%d") not in _HOLIDAYS[day.year]:
            count += 1
    return day


def _clean_trade(row, published):
    """Return a reason code or a candidate. Only isolated, plain new trades enter the sample."""
    if row["Action type"] != "NEWT" or row["Event type"] != "TRAD" or row[OLD]:
        return "not_new_trade"
    if not re.fullmatch(r"[0-9]{1,32}", row[ID]):
        return "invalid_identifier"
    if row["Asset Class"] != "IR" or row["UPI FISN"].upper() != "NA/SWAP OIS USD":
        return "not_usd_ois"
    if (row["UPI Underlier Name"].upper() not in SOFR
            or any(row[f"Notional currency-Leg {i}"] != "USD" for i in (1, 2))
            or any(row.get(f"Settlement currency-Leg {i}") not in (None, "", "USD") for i in (1, 2))):
        return "not_single_currency_sofr"
    if (row["Package indicator"].upper() != "FALSE" or row.get("Package transaction price")
            or row.get("Package transaction spread")):
        return "package_or_unspecified"
    if (any(row.get(k, "").upper() not in ("", "FALSE") for k in (
            "Non-standardized term indicator", "Post-priced swap indicator", "Amendment indicator",
            "Prime brokerage transaction indicator")) or row["Embedded Option type"] or row.get("Option Type")
            or row.get("Option Premium Amount") or row["Other payment type"]
            or any(row.get(f"Notional amount in effect on associated effective date-Leg {i}") for i in (1, 2))):
        return "nonstandard_terms"
    if any(not re.fullmatch(r"(?:[-+]?0(?:\.0+)?)?", row[k])
           for k in ("Spread-Leg 1", "Spread-Leg 2", "Other payment amount")):
        return "spread_or_payment"
    legs = [i for i in (1, 2) if row[f"Fixed rate-Leg {i}"]]
    if len(legs) != 1:
        return "ambiguous_fixed_leg"
    fixed, = legs
    raw = row[f"Fixed rate-Leg {fixed}"]
    # CFTC element 67 is a signed annual decimal. Never infer percent vs bp from magnitude.
    if not re.fullmatch(r"[-+]?0(?:\.\d{1,10})?", raw):
        return "invalid_decimal_rate"
    try:
        stamp = row["Execution Timestamp"]
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", stamp):
            return "invalid_execution_timestamp"
        quote = datetime.fromisoformat(stamp[:-1]+"+00:00")
        start, end = (date.fromisoformat(row[k]) for k in ("Effective Date", "Expiration Date"))
    except ValueError:
        return "invalid_dates"
    if quote > published or end <= start:
        return "invalid_chronology"
    if start <= spot_guard(quote.astimezone(NY).date()):
        return "spot_or_backward"
    count = row.get(f"Fixed rate day count convention-leg {fixed}") or "未披露"
    floating = row.get(f"Floating rate day count convention-leg {3-fixed}") or "未披露"
    if any(c != "未披露" and not re.fullmatch(r"[A-Z0-9]{1,8}", c) for c in (count, floating)):
        return "invalid_convention"
    return dict(identifier=row[ID], quoted=quote, start=start, end=end, rate=Decimal(raw)*100,
                basis=f"固定腿 {fixed} 对 SOFR 浮动腿 {3-fixed}，计息代码 {count}/{floating}，披露号 {row[ID]}",
                source=BASE + archive_name(published.date()), agency="DTCC DDR / CFTC", method="trade",
                released=published, time_kind="day", time_source=GUIDE)


def parse(raw, day):
    """Parse one archive atomically. Invalidations include rows outside the target product."""
    candidates, replaced, counts, seen = [], set(), Counter(), set()
    published = published_by(day)
    for row in _rows(raw, day):
        if row[OLD]:
            replaced.add(row[OLD])
        if row[ID] in seen:
            replaced.add(row[ID])
        seen.add(row[ID])
        item = _clean_trade(row, published)
        if isinstance(item, str):
            counts[item] += 1
        else:
            candidates.append(item)
    return candidates, replaced, counts
