"""Parse the exact public US/ECB series used by the cross-asset collector."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET

if __package__:
    from . import global_rules, jp_tables as t, policy_tables, us_calculate
else:
    import global_rules
    import jp_tables as t
    import policy_tables
    import us_calculate


def treasury(raw, real=False):
    fields = {"TC_10YEAR": ("XA-TIPS", "TIPS10")} if real else {
        "BC_2YEAR": ("XA-US2", "CMT2"), "BC_10YEAR": ("XA-US10", "CMT10")}
    for props in ET.fromstring(raw).findall(".//{*}properties"):
        fields_in_row = [e.tag.split("}")[-1] for e in props]
        if fields_in_row.count("NEW_DATE") != 1:
            raise ValueError("missing or duplicate Treasury date")
        day = date.fromisoformat(props.findtext("{*}NEW_DATE")[:10])
        for field, (metric, series) in fields.items():
            if fields_in_row.count(field) > 1:
                raise ValueError("duplicate Treasury tenor")
            value = props.findtext("{*}"+field)
            if value:
                yield t.obs(metric, day.isoformat(), value, series)


def ecb(raw):
    seen = set()
    for block in ET.fromstring(raw).findall(".//{*}Cube[@time]"):
        day = date.fromisoformat(block.get("time"))
        if day in seen:
            raise ValueError("duplicate ECB date")
        seen.add(day)
        quotes = [e.get("rate") for e in block if e.get("currency") == "USD"]
        if len(quotes) != 1 or t.numeric(quotes[0]) <= 0:
            raise ValueError("expected a unique positive ECB USD rate per euro")
        yield t.obs("XA-EURUSD", day.isoformat(), quotes[0], "EURUSD", "美元/欧元")


def fred(raw, metric, first, last):
    series = global_rules.FRED[metric]
    credit = metric in {"XA-HYOAS", "XA-IGOAS"}
    for r in policy_tables.csv_rows(raw):
        if list(r) not in (["observation_date", series], ["DATE", series]):
            raise ValueError("unexpected FRED series")
        day = date.fromisoformat(r.get("DATE") or r["observation_date"])
        if not first <= day <= last or r[series] in ("", "."):
            continue
        value = t.numeric(r[series])
        if credit:
            spread = us_calculate.calculate(dict(metric=metric, value=value, unit="%"))
            yield t.obs(metric, str(day), spread["value"], series, "bp", original_pct=r[series])
        elif value > 0:
            yield t.obs(metric, str(day), value, series, "点")
        else:
            raise ValueError("non-positive index close")


def vix(raw):
    for r in policy_tables.csv_rows(raw):
        if list(r) != ["DATE", "OPEN", "HIGH", "LOW", "CLOSE"]:
            raise ValueError("expected Cboe VIX daily OHLC")
        day = datetime.strptime(r["DATE"], "%m/%d/%Y").date()
        close = t.numeric(r["CLOSE"])
        if close <= 0 or not t.numeric(r["LOW"]) <= close <= t.numeric(r["HIGH"]):
            raise ValueError("inconsistent VIX close")
        yield t.obs("XA-VIX", str(day), close, "VIXCLS", "点")


def oil(raw):
    """EIA rows are Mon–Fri. Preserve blanks and allow negative WTI prices."""
    page = policy_tables.Tables(raw)
    text = " ".join(" ".join(page.words).split())
    if not re.search(r"Cushing,\s*OK WTI Spot Price FOB\s*\(Dollars per Barrel\)", text, re.I):
        raise ValueError("expected EIA Cushing WTI spot USD/barrel")
    # These dates describe the edition of the whole table, not the original
    # release time for each observation. The next issue is a schedule only.
    edition = {}
    for label, value in re.findall(r"\b(Next )?Release Date:\s*(\d{1,2}/\d{1,2}/\d{4})\b", text, re.I):
        field = "next_edition" if label else "edition_day"
        if field in edition:
            raise ValueError("ambiguous EIA edition")
        edition[field] = datetime.strptime(value, "%m/%d/%Y").date().isoformat()
    if edition.get("next_edition", "9999-12-31") <= edition.get("edition_day", ""):
        raise ValueError("inconsistent EIA edition dates")
    table, = [rows for rows in page.tables if rows and rows[0] == ["Week Of","Mon","Tue","Wed","Thu","Fri"]]
    for row in table[1:]:
        if not any(row):
            continue
        m = re.fullmatch(r"(\d{4} [A-Za-z]{3}- *\d+) to ([A-Za-z]{3}- *\d+)", row[0])
        if not m or len(row) != 6:
            raise ValueError("unrecognized EIA weekly layout")
        start = datetime.strptime(m[1].replace("- ", "-"), "%Y %b-%d").date()
        friday = start + timedelta(days=4)
        end = datetime.strptime(f"{friday.year} {m[2].replace('- ', '-')}", "%Y %b-%d").date()
        if start.weekday() or end != friday:
            raise ValueError("misaligned EIA weekday range")
        for i, cell in enumerate(row[1:]):
            if cell not in {"", "-", "--", "NA", "W"}:
                period = str(start + timedelta(days=i))
                if period > edition.get("edition_day", "9999-12-31"):
                    raise ValueError("WTI quotation after table edition")
                yield t.obs("XA-OIL", period, cell, "RWTCD", "美元/桶", **edition)
