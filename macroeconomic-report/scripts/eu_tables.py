"""Strict readers for public European statistical tables. Outputs are candidates, not vintages."""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal
from itertools import product
from urllib.parse import urlencode

if __package__:
    from . import eu_rules
    from .cn_calculate import unique
    from .policy_tables import Tables, number, csv_rows
else:
    import eu_rules
    from cn_calculate import unique
    from policy_tables import Tables, number, csv_rows


ESTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
NEWS = "https://ec.europa.eu/eurostat/en/news/euro-indicators"
RELEASE = "https://ec.europa.eu/eurostat/web/products-euro-indicators/w/"
PROJECTIONS = "https://www.ecb.europa.eu/mopo/devel/ecana/html/table.en.html"
BOE = "https://www.bankofengland.co.uk/boeapps/database/Bank-Rate.asp"
MPC = "https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/"
BIS = "https://data.bis.org/static/bulk/WS_CBPOL_csv_col.zip"
ONS = "https://www.ons.gov.uk"
UK = {
    "UK-WAGE": "/employmentandlabourmarket/peopleinwork/earningsandworkinghours/timeseries/kai9/lms",
    "UK-SERVICE": "/economy/inflationandpriceindices/timeseries/d7nn/mm23",
}
HICP = {"TOTAL": "EU-HICP", "TOT_X_NRG_FOOD": "EU-COREHICP", "NRG": "EU-HICP", "SERV": "EU-HICP"}
# The last field maps dimension values to the research codes. Never use positional
# assumptions for JSON-stat and never silently substitute another area or adjustment.
TABLES = {
    "namq_10_gdp": (dict(freq="Q", na_item="B1GQ", unit="CLV_PCH_PRE", s_adj="SCA"),
                    "geo", {"EA": "EU-GDP", "DE": "EU-DEGDP", "FR": "EU-FRGDP"}),
    "gov_10q_ggnfa": (dict(freq="Q", sector="S13", na_item="B9", unit="PC_GDP", s_adj="SCA"),
                      "geo", {"EA": "EU-DEFICIT", "DE": "EU-DEDEF", "FR": "EU-FRDEF"}),
    "sts_inpr_m": (dict(freq="M", indic_bt="PRD", s_adj="SCA", unit="PCH_PRE"),
                   "nace_r2", {"B-D": "EU-IP", "C": "EU-DEIP"}),
    "prc_hicp_minr": (dict(freq="M", unit="RCH_A"), "coicop18", HICP),
    "une_rt_m": (dict(freq="M", age="TOTAL", sex="T", s_adj="SA", unit="PC_ACT"), "geo", {"EA": "EU-UR"}),
    "sts_trtu_m": (dict(freq="M", nace_r2="G47", s_adj="SCA", indic_bt="VOL_SLS", unit="PCH_PRE"),
                   "geo", {"EA": "EU-RETAIL"}),
    "ei_bsco_m": (dict(freq="M", indic="BS-CSMCI", s_adj="SA", unit="BAL"), "geo", {"EA": "EU-CONFIDENCE"}),
}


def observations(table, metrics, area):
    fixed, field, labels = TABLES[table]
    for key, metric in labels.items():
        if metric in metrics:
            dims = dict(fixed, geo="DE" if metric == "EU-DEIP" else area)
            dims[field] = area if key == "EA" else key
            yield metric, dims


def euro_url(table, series, count):
    params = {key: sorted({s[key] for _, s in series}) for key in series[0][1]}
    return ESTAT + table + "?" + urlencode(dict(lang="en", lastTimePeriod=count, **params), doseq=True)


def observation(metric, period, series, value, unit="%", **extra):
    return dict(metric=metric, period=period, series=series, value=format(number(value), "f"), unit=unit, **extra)


def eurostat(raw, table, series):
    d = json.loads(raw, object_pairs_hook=unique, parse_float=Decimal)
    keys = d["id"]
    expected = {**series[0][1], "time": None}
    if (d["source"] != "ESTAT" or d["class"] != "dataset" or set(keys) != set(expected)
            or len(keys) != len(expected) or len(keys) != len(d["size"])):
        raise ValueError("unexpected Eurostat dimensions")
    coordinates = []
    for key, size in zip(keys, d["size"]):
        index = d["dimension"][key]["category"]["index"]
        if sorted(index.values()) != list(range(size)):
            raise ValueError("invalid Eurostat category mapping")
        coordinates.append(sorted(index, key=index.get))
    values, flags = d["value"], d.get("status", {})
    for i, parts in enumerate(product(*coordinates)):
        dims = dict(zip(keys, parts))
        when = dims.pop("time")
        selected = [metric for metric, wanted in series if wanted == dims]
        if not selected:
            continue
        value = values.get(str(i)) if isinstance(values, dict) else values[i]
        if value is None:
            continue
        metric, = selected
        period = when.replace("-Q", "Q")
        if not re.fullmatch(r"\d{4}Q[1-4]" if dims["freq"] == "Q" else r"\d{4}-(?:0[1-9]|1[0-2])", period):
            raise ValueError("unexpected Eurostat period")
        flag = flags.get(str(i)) if isinstance(flags, dict) else flags[i]
        item = dims.get("coicop18", table)
        yield observation(metric, period, item, value, "点" if metric == "EU-CONFIDENCE" else "%",
                          dimensions=dims, flags=flag, table_updated=d["updated"],
                          component=item in {"NRG", "SERV"})


def inflation_links(raw):
    """Only follow Eurostat release IDs from the inflation items, not guessed calendar days."""
    html = raw.decode("utf-8")
    for tag in re.findall(r"<a\b[^>]+>", html, re.I):
        match = re.search(r"(?:code=|/w/)(2-\d{8}-ap)\b", tag, re.I)
        if match and re.search(r"\binflation\b", tag, re.I):
            yield match[1].lower()


def inflation(raw, release_id):
    """Preserve flash and full releases separately even if their numeric values coincide."""
    table, = [t for t in Tables(raw).tables if t and t[0] and t[0][0].startswith("Euro area")
              and t[1][-2:] == ["Annual rate", "Monthly rate"]]
    header = table[2]
    published = datetime.strptime(release_id, "2-%d%m%Y-ap").date()
    period = datetime.strptime(header[-2], "%b %y").strftime("%Y-%m")
    if header[-1] != header[-2] or not 0 <= (published - date.fromisoformat(period + "-01")).days <= 60:
        raise ValueError("ambiguous Eurostat release period")
    labels = {"All-items HICP": "TOTAL", "energy, food, alcohol & tobacco": "TOT_X_NRG_FOOD",
              "Energy": "NRG", "Services": "SERV"}
    flash = "annual inflation and its components" in table[0][0]
    if not flash and "selected aggregates" not in table[0][0]:
        raise ValueError("unknown HICP bulletin")
    for label, code in labels.items():
        r, = [r for r in table[3:] if len(r) == len(header) and r[0] == label]
        if r[-2].endswith("e") != flash:
            raise ValueError("check HICP estimate flag")
        yield observation(HICP[code], period, code, r[-2].removesuffix("e"),
                          publication_day=published.isoformat(), vintage="flash" if flash else "final",
                          component=code in {"NRG", "SERV"})


def forecasts(raw):
    for block in re.findall(rb"<table\b.*?</table>", raw, re.S | re.I):
        caption = re.search(rb"<caption>\s*(\w+ 20\d\d) \(annual percentage changes\)", block)
        if not caption:
            continue
        vintage = datetime.strptime(caption[1].decode(), "%B %Y").strftime("%Y-%m")
        table, = Tables(block).tables
        matches = [r for r in table if r and r[0] == "Real GDP"]
        if len(matches) != 1 or len(matches[0]) != len(table[0]):
            continue  # e.g. older tables with multiple scenarios or range estimates
        gdp, = matches
        for year, value in zip(table[0][1:], gdp[1:], strict=True):
            if year.isdigit() and year >= vintage[:4] and re.fullmatch(r"[−-]?\d+\.\d+", value):
                yield observation("EU-FORECAST", vintage, "REAL-GDP", value.replace("−", "-"),
                                  vintage=vintage, horizon=year)


def wages(raw):
    for r in csv_rows(raw):
        if r["KEY"] != eu_rules.INW or not re.fullmatch(r"\d{4}-Q[1-4]", r["TIME_PERIOD"]):
            raise ValueError("expected quarterly ECB negotiated wage growth")
        if r["OBS_VALUE"]:
            yield observation("EU-WAGE", r["TIME_PERIOD"].replace("-Q", "Q"), r["KEY"], r["OBS_VALUE"],
                              flags=r["OBS_STATUS"])


def bank_rate(raw):
    table, = [t for t in Tables(raw).tables if t and t[0] == ["Date Changed", "Rate"]]
    for row in table[1:]:
        if len(row) == 2 and re.fullmatch(r"\d{1,2} [A-Za-z]{3} (?:\d{2}|\d{4})", row[0]):
            fmt = "%d %b %Y" if len(row[0].split()[-1]) == 4 else "%d %b %y"
            when = datetime.strptime(row[0], fmt).date()
            if when < date(2006, 8, 3):
                break
            yield observation("UK-BANK", when.isoformat(), "BANK-RATE", row[1].rstrip("%"), changes_only=True)


def decision(raw, month):
    """The vote, including holds, is announced after the meeting. Ignore the minority."""
    body = " ".join(" ".join(Tables(raw).words).split())
    m = re.search(r"Published on (\d{1,2} [a-z]+ \d{4}).{0,70}?Monetary Policy Summary, "
                  r"([a-z]+ \d{4}).{0,120}?At its meeting ending on (\d{1,2} [a-z]+ \d{4}), "
                  r"the Monetary Policy Committee \(MPC\) voted [^.]{0,50}?"
                  r"to (?:maintain Bank Rate at |(?:reduce|increase) Bank Rate by [\d.]+ percentage points?,? to )"
                  r"(\d+(?:\.\d+)?)%", body, re.I)
    if not m or datetime.strptime(m[2], "%B %Y").strftime("%Y-%m") != month:
        raise ValueError("check MPC decision and publication date")
    pub, meeting = (datetime.strptime(m[i], "%d %B %Y").date() for i in (1, 3))
    if pub < meeting or pub.strftime("%Y-%m") != month:
        raise ValueError("wrong committee dates")
    yield observation("UK-BANK", pub.isoformat(), "BANK-RATE", m[4],
                      meeting=meeting.isoformat(), publication_day=pub.isoformat())


def bis_rate(raw):
    """BIS D:GB is the Bank Rate level, not a meeting decision or an expectation."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        info, = z.infolist()
        if info.filename != "WS_CBPOL_csv_col.csv" or info.file_size > 64_000_000:
            raise ValueError("unexpected BIS archive")
        with z.open(info) as f:
            reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig"))
            header = next(reader)
            values, = [r for r in reader if r[header.index("Series")] == "D:GB"
                       and r[header.index("SOURCE_REF")] == "Bank of England"]
    for when, value in zip(header, values, strict=True):
        if re.fullmatch(r"\d{4}-\d\d-\d\d", when) and when >= "2006-08-03" and value not in ("", "NaN"):
            yield observation("UK-BANK", date.fromisoformat(when).isoformat(), "D:GB", value,
                              level_only=True)


def ons(raw, metric):
    code = UK[metric].split("/")[-2].upper()
    text = raw.decode("utf-8-sig")
    if re.search(r"<table\b", text, re.I):
        doc = Tables(raw)
        ids = re.findall(r"Series ID:\s*(\w+)", " ".join(doc.words))
        if ids != [code]:
            raise ValueError("mismatched ONS HTML series")
        text = "Series ID: " + code + "\n" + "\n".join(
            " | ".join(row) for table in doc.tables for row in table if len(row) == 2)
    if re.search(r"^\s*Series ID:", text, re.M):
        if re.findall(r"^\s*Series ID:\s*(\w+)", text, re.M) != [code]:
            raise ValueError("mismatched ONS web series")
        for period, value in re.findall(r"^[ \t]*(\d{4} [A-Z]{3})[ \t]+\|?[ \t]*(-?\d+(?:\.\d+)?)[ \t]*\r?$", text, re.M):
            yield observation(metric, datetime.strptime(period, "%Y %b").strftime("%Y-%m"), code, value)
        return
    rows = list(csv.reader(io.StringIO(text)))
    cdid, = [r for r in rows if r and r[0].strip().upper() == "CDID"]
    if len(cdid) != 2 or cdid[1].upper() != code:
        raise ValueError("wrong ONS time series")
    for r in rows:
        if len(r) == 2 and re.fullmatch(r"\d{4} [A-Za-z]{3}", r[0]) and r[1] not in ("", "..", ":"):
            period = datetime.strptime(r[0], "%Y %b").strftime("%Y-%m")
            yield observation(metric, period, code, r[1])
