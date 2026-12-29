"""Fetch BLS v1 inputs and official releases. Save original files, never infer verified values."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request

if __package__:
    from .policy_data import FED, fetch
    from .policy_tables import number
else:
    from policy_data import FED, fetch
    from policy_tables import number

API = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
# CPI/PPI levels are paired NSA, SA. CES employment levels are thousands.
# Revisions require the historical news releases, never today's API levels alone.
BLS = {
    "cpi": {"US-CPI": ["CUUR0000SA0", "CUSR0000SA0"], "US-CORECPI": ["CUUR0000SA0L1E", "CUSR0000SA0L1E"]},
    "ppi": {"US-PPI": ["WPUFD4", "WPSFD4"]},
    "empsit": {"US-NFP": ["CES0000000001"], "US-PRIVATE": ["CES0500000001"],
               "US-UR": ["LNS14000000"], "US-LFPR": ["LNS11300000"], "US-U6": ["LNS13327709"],
               "US-AHE": ["CES0500000003"], "US-HOURS": ["CES0500000002"]},
    "jolts": {"US-JOLTS": ["JTS000000000000000JOL"]},
    "eci": {"US-ECI": ["CIS1010000000000Q"]},
}
CENSUS = {
    "durable": ("manufacturing/m3/adv/pdf/durgd.pdf", "manufacturing/m3/adv/current/index.html"),
    "retail": ("retail/marts/www/marts_current.pdf", "retail/index.html"),
    "housing": ("construction/nrc/pdf/newresconst.pdf", "construction/nrc/"),
    "sales": ("construction/nrs/pdf/newressales.pdf", "construction/nrs/"),
}
BOARD = {"g17", "h41", "h6", "fomc", "sep", "iorb"}


def routes(name, period=None):
    if name in BLS:
        page = f"https://www.bls.gov/news.release/{name}.nr0.htm"
        return page, [page, f"https://www.bls.gov/bls/news-release/{name}.htm"]
    if name in CENSUS:
        pdf, html = ["https://www.census.gov/" + p for p in CENSUS[name]]
        return pdf, [pdf, html]
    if name in {"fomc", "sep", "iorb"}:
        suffix = date.fromisoformat(period or "").strftime("%Y%m%d")
        if name == "sep":
            page = f"{FED}/monetarypolicy/fomcprojtabl{suffix}.htm"
        else:
            tag = "a1" if name == "iorb" else "a"
            page = f"{FED}/newsevents/pressreleases/monetary{suffix}{tag}.htm"
        return page, [page, FED + "/monetarypolicy/fomccalendars.htm"]
    if name not in BOARD:
        raise ValueError("unknown dataset")
    page = f"{FED}/releases/{name}/"
    return page + "current/", [page + "current/", page]


def api_rows(payload, ids):
    if payload["status"] != "REQUEST_SUCCEEDED":
        raise ValueError("BLS request failed")
    series = payload["Results"]["series"]
    if len(series) != len(ids) or {s["seriesID"] for s in series} != set(ids):
        raise ValueError("incomplete BLS series")
    results = {}
    for s in series:
        values = {}
        for r in s["data"]:
            p = r["period"]
            if p in {"M13", "Q05"}:
                continue
            if not re.fullmatch(r"M(0[1-9]|1[0-2])|Q0[1-4]", p):
                raise ValueError("unexpected BLS period")
            key = r["year"] + ("-" + p[1:] if p.startswith("M") else "Q" + p[-1])
            if key in values:
                raise ValueError("duplicate BLS period")
            values[key] = dict(value=str(number(r["value"])), footnotes=r.get("footnotes", []))
        if not values:
            raise ValueError("empty BLS series")
        results[s["seriesID"]] = values
    return results


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.skip:
            self.skip -= 1
        if tag in {"p", "tr", "div", "li"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


MARKERS = {"cpi": "consumer price index", "ppi": "producer price index",
           "empsit": "employment situation", "eci": "employment cost index",
           "jolts": "job openings", "h41": "reserve balances", "h6": "money stock",
           "g17": "industrial production", "sep": "midpoint of target range",
           "iorb": "interest rate paid on reserve balances", "fomc": "federal funds rate"}


def collect(name, directory, period=None):
    url, pages = routes(name, period)
    report = dict(dataset=name, candidate_only=True, release=url, public_pages=pages, errors={})
    if name in BLS:
        ids = [i for group in BLS[name].values() for i in group]
        report.update(api=API, series=BLS[name])
        req = Request(API, data=json.dumps({"seriesid": ids}).encode(), headers={"Content-Type": "application/json"})
        try:
            report["raw_series"] = api_rows(json.loads(fetch(req)), ids)
        except (OSError, HTTPException, KeyError, TypeError, ArithmeticError, ValueError) as e:
            report["errors"]["api"] = str(e)
    try:
        raw = fetch(url)
        if name in CENSUS:
            if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-2048:]:
                raise ValueError("expected a complete release PDF")
            ext = ".pdf"
        else:
            parser = VisibleText()
            parser.feed(raw.decode("utf-8-sig"))
            parser.close()
            text = " ".join(parser.parts)
            if MARKERS[name] not in " ".join(text.lower().split()) or not re.search(r"\b20\d\d\b", text):
                raise ValueError("unrecognized release or error page")
            # Store plain text only. Do not replay downloaded active content.
            raw = text.encode()
            ext = ".txt"
        path = directory / (name + (("-" + period) if name in {"sep","iorb","fomc"} else "") + ext)
        with path.open("xb") as out:
            out.write(raw)
        report["artifact"] = str(path)
    except (OSError, HTTPException, ValueError) as e:
        report["errors"]["release"] = str(e)
    report.update(retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  needs_web_check=bool(report["errors"]))
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dataset", choices=sorted(set(BLS) | set(CENSUS) | BOARD))
    cli.add_argument("--period", help="FOMC, SEP or IORB decision YYYY-MM-DD")
    cli.add_argument("--output-dir", type=Path, required=True, help="existing temporary directory")
    args = cli.parse_args()
    if not args.output_dir.is_dir():
        cli.error("expected a temporary directory")
    if bool(args.period) != (args.dataset in {"sep", "iorb", "fomc"}):
        cli.error("use --period only and always with sep, iorb or fomc")
    try:
        result = collect(args.dataset, args.output_dir, args.period)
    except ValueError as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    sys.exit(2 if result["needs_web_check"] else 0)
