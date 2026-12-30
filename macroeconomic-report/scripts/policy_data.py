#!/usr/bin/env python3
"""Fetch anonymous official tables as review candidates, never as as-of attestations."""
from __future__ import annotations

import argparse
import json
import re
import re
import sys
import zipfile
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
from xml.etree import ElementTree as ET

if __package__:
    from .policy_tables import Tables, day, number, csv_rows, excel_rows
    from .policy_math import dots
else:
    from policy_tables import Tables, day, number, csv_rows, excel_rows
    from policy_math import dots


FED = "https://www.federalreserve.gov"
NY = "https://markets.newyorkfed.org/api/rates/"
ECB = "https://data-api.ecb.europa.eu/service/data/"
SMA = "https://www.ecb.europa.eu/stats/ecb_surveys/sma/shared/pdf/"
SMA_INDEX = "https://www.ecb.europa.eu/stats/ecb_surveys/sma/html/index_include.en.html"
SMA_MEETINGS_FROM = "2023-10"
SMA_CSV = re.compile(r"ecb\.smar\d{6}_([a-z]+)(?:_\d{4}_results)?\.en\.csv")
SF = "https://www.frbsf.org/wp-content/uploads/"
MPT = ("https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/"
       "research-and-data/data/market-probability-tracker/mpt_histdata.xlsx")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
FULL = "january february march april may june july august september october november december".split()
EVENTS = {"Statements": "statement", "Press Conferences": "press",
          "Monetary Events": "full", "Minutes": "minutes"}
NY_FIELDS = {"percentRate": "RATE", "percentPercentile1": "P01", "percentPercentile25": "P25",
             "percentPercentile75": "P75", "percentPercentile99": "P99", "volumeInBillions": "VOLUME"}


class SameSite(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dst = urlsplit(newurl)
        if dst.scheme != "https" or dst.netloc != urlsplit(req.full_url).netloc:
            raise ValueError("unexpected redirect from official host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    # No cookies, browser profile, API keys, or user-configurable destination.
    with build_opener(SameSite()).open(url, timeout=35) as response:
        raw = response.read(32_000_001)
        if response.status != 200 or not raw or len(raw) > 32_000_000:
            raise ValueError("unexpected response status or size")
        return raw


def rates(dataset, raw):
    if dataset in ("sofr", "effr"):
        for row in json.loads(raw, parse_float=Decimal)["refRates"]:
            if row["type"] != dataset.upper():
                raise ValueError("wrong NY Fed benchmark")
            fields = {key: number(row[k]) for k, key in NY_FIELDS.items() if row.get(k) is not None}
            quantiles = [fields[k] for k in ("P01", "P25", "P75", "P99") if k in fields]
            if "RATE" not in fields or sorted(quantiles) != quantiles:
                raise ValueError("missing rate or inverted quantiles")
            yield dict(period=day(row["effectiveDate"]), metric="US-" + row["type"], fields=fields,
                       revision=row.get("revisionIndicator"), target=[row.get("targetRateFrom"), row.get("targetRateTo")])
    else:
        for row in csv_rows(raw):
            if row["KEY"] != ECB_KEYS[dataset]:
                raise ValueError("unexpected ECB key")
            yield dict(period=day(row["TIME_PERIOD"]), metric="EU-" + dataset.upper(),
                       rate=number(row["OBS_VALUE"]) if row["OBS_VALUE"] else None, status=row["OBS_STATUS"])


ECB_KEYS = {"estr": "EST.B.EU000A2X2A25.WT", "dfr": "FM.D.U2.EUR.4F.KR.DFR.LEV",
            "mro": "FM.D.U2.EUR.4F.KR.MRR_FR.LEV"}


def sep(raw, vintage):
    table, = [t for t in Tables(raw).tables if t and "midpoint of target range" in " ".join(t[0]).lower()]
    labels = table[0][1:]
    if not labels or len(set(labels)) != len(labels):
        raise ValueError("invalid SEP horizons")
    counts = {key: {} for key in labels}
    for row in table[1:]:
        if not row or not re.fullmatch(r"\d+\.\d+", row[0]):
            continue
        rate = number(row[0])
        if len(row) != len(labels) + 1 or rate in counts[labels[0]]:
            raise ValueError("ragged or duplicate dot plot level")
        for key, n in zip(labels, row[1:]):
            # A blank cell *inside* the official count grid denotes no dot.
            counts[key][rate] = int(n or "0")
    for horizon, grid in counts.items():
        yield dict(metric="US-DOTS", period=vintage, horizon=horizon, stats=dots(grid),
                   counts={str(k): v for k, v in grid.items()})


def iorb(raw, vintage):
    text = " ".join(" ".join(Tables(raw).words).split())
    hit = re.search(r"interest rate paid on reserve balances (?:at|to|of) ([\d.]+) percent,"
                    r" effective ([A-Za-z]+) (\d{1,2}), (\d{4})", text, re.I)
    if not hit:
        raise ValueError("check implementation note for effective date and rate")
    value, month, d, y = hit.groups()
    yield dict(metric="US-IORB", decision=vintage, effective=date(int(y), FULL.index(month.lower())+1,
               int(d)).isoformat(), rate=number(value))


def sme(raw):
    for r in excel_rows(raw, "Sheet1"):
        if r["subject_group"] != "fed_funds_target_range":
            continue
        kind = r["question_type"]
        if kind not in ("probability_distribution", "path_of_modes", "modal_point_estimate"):
            continue
        dist = kind == "probability_distribution"
        stat = r["aggregation"]
        if stat not in ({"count", "avg"} if dist else {"count", "pctl25", "pctl50", "pctl75"}):
            raise ValueError(f"unknown SME aggregate {stat}")
        value = number(r["aggregation_value"]) if r["aggregation_value"] else None
        if value is not None and stat != "count":
            value *= 100  # XLSX stores rates and probabilities as fractions.
        horizon = r["horizon_date"]
        if horizon in ("", "NULL"):
            horizon = r["horizon"]
        elif re.fullmatch(r"\d{5}(?:\.\d+)?", horizon):
            horizon = day(horizon)
        yield dict(metric="US-SME-DIST" if dist else "US-SME-PATH", panel=r["panel_type"],
                   survey_start=day(r["survey_release_date"]), period=day(r["survey_due_date"]),
                   question=r["question_tag"], horizon=horizon, horizon_label=r["horizon"],
                   bucket=r["bucket_range"], stat=stat, value=value, row=r["_row"])


def sma_directory(raw):
    """Pair each official publication date with its CSV. File dates can differ."""
    html = raw.decode("utf-8-sig")
    for published, body in re.findall(r'<dt\b[^>]*\bisodate=["\'](\d{4}-\d\d-\d\d)["\'][^>]*>.*?</dt>\s*'
                                      r'<dd\b[^>]*>(.*?)</dd>', html, re.I | re.S):
        for name in re.findall(r'href=["\'](?:https://www\.ecb\.europa\.eu)?/stats/ecb_surveys/sma/'
                               r'shared/pdf/([^/?\'"]+\.csv)(?:\?[^\'"]*)?["\']', body):
            match = SMA_CSV.fullmatch(name)
            if match and match[1] in FULL:
                yield day(published), match[1], SMA + name


def sma_release(entry, directory):
    """Use the result listing's date and link together, not the file's date stamp."""
    meeting = day(entry["govc_date"])
    month = FULL[int(meeting[5:7]) - 1]
    links = {(stamp, url) for stamp, label, url in directory if stamp[:4] == meeting[:4] and label == month}
    if len(links) > 1:
        raise ValueError("ambiguous SMA result links")
    if links:
        published, url = links.pop()
        if published < meeting:
            raise ValueError("SMA results dated before meeting")
        return url, dict(entry, results_publication=published)
    published = day(entry["results_publication"])
    return SMA + f"ecb.smar{date.fromisoformat(published):%y%m%d}_{month}.en.csv", entry


def sma(raw, calendar):
    meeting = day(calendar["govc_date"])
    expected = datetime.strptime(meeting, "%Y-%m-%d").strftime("%b%y").lower()
    start, deadline = day(calendar["survey_sent"]), day(calendar["survey_deadline"])
    published = day(calendar["results_publication"])
    if not start <= deadline < meeting <= published:
        raise ValueError("inconsistent SMA calendar dates")
    for r in csv_rows(raw):
        item = r["item"]
        if item not in ("DFR", "MRO", "MLF", "ESTR", "DFR_SIZE_DIST_FIRST", "DFR_SIZE_DIST_SEC"):
            continue
        vintage = r["vintage"].strip()
        # ECB's February 2022 result is labelled by the January fieldwork.
        fieldwork = ((start, deadline, meeting, published) == ("2022-01-17", "2022-01-20", "2022-02-03", "2022-02-11")
                     and vintage == "JAN22" and day(r["vintage_date"]) == "2022-01-01")
        if not fieldwork and (not re.fullmatch(r"[a-zA-Z]{3}-?[0-9]{2}", vintage)
                or vintage.lower().replace("-", "") != expected
                or (r.get("vintage_date") not in (None, "", "NULL") and day(r["vintage_date"])[:7] != meeting[:7])):
            raise ValueError("wrong SMA round")
        dist = item.startswith("DFR_SIZE_DIST")
        # September 2023 Q1.2 uses the same keys for the next two *changes*.
        # The October 2023 questionnaire first specifies the next two meetings.
        if dist and meeting[:7] < SMA_MEETINGS_FROM:
            continue
        if r["measure"] not in ({"MEAN"} if dist else {"MEDIAN", "P25", "P75"}):
            raise ValueError("unknown SMA measure")
        horizon = r["date_descr"] if dist else r["time_stamp"]
        if horizon in ("", "NULL"):
            horizon = r["date_descr"]
        try:
            horizon = day(horizon)
        except ValueError:
            if horizon in ("", "NULL"):
                raise ValueError("unidentified SMA horizon")
        yield dict(metric="EU-SMA-DIST" if dist else "EU-SMA-ESTR" if item == "ESTR" else "EU-SMA-PATH",
                   survey_start=start, period=deadline, publication_day=published,
                   vintage=r["vintage"], series=item, stat=r["measure"], horizon=horizon,
                   bucket=r["bin_descr"], value=number(r["value"]) if r["value"] not in ("", "NULL") else None)


def usmpd(raw):
    for sheet, window in EVENTS.items():
        for row in excel_rows(raw, sheet):
            d = day(row["Date"])
            for key in ("MP1", "MP2", "UST2Y", "UST10Y", "ED1", "ED2", "ED3", "ED4"):
                if key not in row:
                    continue
                yield dict(period=d, event_time_excel=row["date_time"], window=window, series=key,
                           metric="US-FOMC-"+key if key in ("MP1", "MP2") else "US-FOMC-REACTION",
                           bp=number(row[key])*100 if row[key] else None, row=row["_row"])


def shocks(raw):
    for r in csv_rows(raw):
        for name, window in (("Statement", "statement"), ("Press Conference", "press"), ("Monetary Event", "full")):
            yield dict(metric="US-FOMC-SHOCK", period=day(r["Date"]), window=window,
                       bp=number(r[name])*100 if r[name] else None)


def treasury(raw):
    for node in ET.fromstring(raw).findall(".//{*}properties"):
        values = {e.tag.split("}")[-1]: e.text for e in node}
        yield dict(period=day(values["NEW_DATE"].split("T")[0]), rates={
            "XA-US"+str(y): number(values[f"BC_{y}YEAR"]) if values.get(f"BC_{y}YEAR") else None
            for y in (2, 5, 10, 30)})


def mpt(raw, start, end):
    by_window = defaultdict(dict)
    targets = {}
    for row in excel_rows(raw, "DATA"):
        d = day(row["date"])
        if not start <= d <= end:
            continue
        key = d, day(row["reference_start"])
        if targets.setdefault(key, row["target_range"]) != row["target_range"] or row["field"] in by_window[key]:
            raise ValueError("inconsistent MPT window")
        by_window[key][row["field"]] = number(row["value"]) if row["value"] else None
    for (d, window), fields in sorted(by_window.items()):
        bins = [v for k, v in fields.items() if k.startswith("Prob: ") and k not in ("Prob: cut", "Prob: hike")]
        if any(x is not None and not 0 <= x <= 100 for k, x in fields.items() if k.startswith("Prob: ")):
            raise ValueError("invalid MPT probability")
        yield dict(period=d, horizon=window, target=targets[d, window], fields=fields,
                   reported_bin_sum=sum(bins) if bins and None not in bins else None,
                   use="personal or educational only")


def collect(args):
    ds = args.dataset
    extra = {}
    if ds in ("sofr", "effr"):
        path = "secured/sofr" if ds == "sofr" else "unsecured/effr"
        url = NY + path + f"/last/{args.days}.json"
        records = rates(ds, fetch(url))
    elif ds in ECB_KEYS:
        url = ECB + ECB_KEYS[ds].replace(".", "/", 1) + f"?lastNObservations={args.days}&format=csvdata"
        records = rates(ds, fetch(url))
    elif ds in ("sep", "iorb"):
        vintage = date.fromisoformat(args.period or "")
        suffix = vintage.strftime("%Y%m%d")
        if ds == "sep":
            url = FED + f"/monetarypolicy/fomcprojtabl{suffix}.htm"
            records = sep(fetch(url), vintage.isoformat())
        else:
            url = FED + f"/newsevents/pressreleases/monetary{suffix}a1.htm"
            records = iorb(fetch(url), vintage.isoformat())
    elif ds in ("sma", "sme"):
        month = date.fromisoformat((args.period or "") + "-01")
        year, m = month.year, month.month - 1
        if ds == "sme":
            if year < 2025:
                raise ValueError("SME series starts in 2025")
            url = f"https://www.newyorkfed.org/medialibrary/media/markets/survey/{year}/{MONTHS[m]}-{year}-data.xlsx"
            records = sme(fetch(url))
        else:
            calendar_url = SMA + "list_of_sma_survey_round_dates.csv"
            entry, = [r for r in csv_rows(fetch(calendar_url)) if day(r["govc_date"])[:7] == args.period]
            try:
                directory = list(sma_directory(fetch(SMA_INDEX)))
            except (OSError, ValueError):
                directory = []
            extra.update(calendar=calendar_url, meeting=day(entry["govc_date"]), directory=SMA_INDEX,
                         calendar_publication=day(entry["results_publication"]))
            url, entry = sma_release(entry, directory)
            records = sma(fetch(url), entry)
    elif ds in ("events", "shocks"):
        url = SF + ("USMPD.xlsx" if ds == "events" else "usmpd-chart2-time-series.csv")
        records = (usmpd if ds == "events" else shocks)(fetch(url))
    elif ds == "treasury":
        year = date(int(args.period or ""), 1, 1).year
        url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
               f"?data=daily_treasury_yield_curve&field_tdr_date_value={year}")
        records = treasury(fetch(url))
    else:
        if not args.personal_education or not args.start or not args.end:
            raise ValueError("MPT requires personal/educational use and bounded observation dates")
        url = MPT
        records = mpt(fetch(url), args.start, args.end)
    filtered = [r for r in records if (not args.start or r.get("period", r.get("effective")) >= args.start)
                and (not args.end or r.get("period", r.get("effective")) <= args.end)]
    if not filtered:
        raise ValueError("no observations in requested range")
    return dict(dataset=ds, source=url, retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                candidate_only=True, **extra, observations=filtered)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=("sofr", "effr", *ECB_KEYS, "iorb", "sep", "sme", "sma",
                                           "events", "shocks", "treasury", "mpt"))
    parser.add_argument("--period", help="SEP/IORB decision YYYY-MM-DD, SME/SMA round YYYY-MM, Treasury YYYY")
    parser.add_argument("--days", type=int, default=30, help="recent observations for NY Fed and ECB rates")
    parser.add_argument("--start", type=day)
    parser.add_argument("--end", type=day)
    parser.add_argument("--personal-education", action="store_true", help="limited to personal/educational MPT use")
    args = parser.parse_args()
    if not 1 <= args.days <= 1000 or (args.start and args.end and args.start > args.end):
        parser.error("invalid observation count or interval")
    try:
        print(json.dumps(collect(args), default=str, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, ArithmeticError, LookupError, TypeError, zipfile.BadZipFile, ET.ParseError) as exc:
        sys.exit(f"{args.dataset}: no usable public table ({exc})")


if __name__ == "__main__":
    main()
