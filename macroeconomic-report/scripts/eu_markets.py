"""Public benchmark yields and licensed Eurozone PMI headlines."""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime, timedelta
from decimal import Decimal
from html.parser import HTMLParser

if __package__:
    from . import eu_rules as rules
    from .cn_calculate import unique
    from .eu_tables import observation
    from .policy_tables import Tables, csv_rows, day
else:
    import eu_rules as rules
    from cn_calculate import unique
    from eu_tables import observation
    from policy_tables import Tables, csv_rows, day


BUND_API = "https://api.statistiken.bundesbank.de/rest/data/" + rules.BUND.replace(".", "/", 1)


def bund(raw):
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
    if next(rows, None) != ["", rules.BUND, rules.BUND + "_FLAGS"]:
        raise ValueError("not the current 10-year Bund")
    unit = None
    for when, value, flag in rows:
        if when == "unit":
            unit = value
        if re.fullmatch(r"\d{4}-\d\d-\d\d", when) and value not in ("", "."):
            if unit != "PROZENT":
                raise ValueError("expected Bund yields in percent")
            yield observation("EU-DE10", day(when), "BUND10", value, flags=flag)


class Faceplate(HTMLParser):
    """Only the requested benchmark's own rate. Navigation contains unrelated quotes."""

    def __init__(self, raw, symbol):
        super().__init__()
        self.symbol = symbol
        self.matches = []
        self.feed(raw.decode("utf-8-sig"))
        self.close()

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if data.get("data-faceplate-symbol") == data.get("data-ist") == self.symbol:
            self.matches.append(json.loads(data["data-ist-init"], object_pairs_hook=unique, parse_float=Decimal))


def benchmark(raw, metric, history):
    symbol = rules.SYMBOLS[metric]
    name = symbol[:3] + " BENCHMARK 10A"
    if name.encode() not in raw:
        raise ValueError("not the requested 10Y benchmark")
    if history:
        if ("Historique Taux " + name + " " + symbol).encode() not in raw:
            raise ValueError("wrong benchmark history")
        table, = [t for t in Tables(raw).tables if t and t[0][:3] == ["Date", "Dernier", "Var. BP"]]
        for r in table[1:]:
            if len(r) != len(table[0]) or not re.fullmatch(r"-?\d+(,\d+)?", r[1]):
                raise ValueError("invalid daily benchmark row")
            yield observation(metric, day(r[0]), rules.BONDS[metric], r[1].replace(",", "."),
                              provider_symbol=symbol, precision="daily table")
    else:
        quote, = Faceplate(raw, "2x" + symbol).matches
        if (quote["symbol"], quote["category"], quote["exchangeCode"]) != ("2x" + symbol, "RTE", "RTS"):
            raise ValueError("wrong quote type")
        stamp = datetime.strptime(quote["tradeDate"], "%Y-%m-%d %H:%M:%S")
        # A provider tradeDate without an offset is NOT proof of a closing time.
        yield observation(metric, stamp.date().isoformat(), rules.BONDS[metric], quote["last"],
                          provider_symbol=symbol, provider_clock=quote["tradeDate"], precision="snapshot")


def bond_extract(raw, metric):
    """Normalized reviewed daily benchmark table. Never substitute an interpolated yield."""
    seen = set()
    for row in csv_rows(raw):
        if (list(row) != ["series","date","yield_pct"] or row["series"] != rules.BONDS[metric]
                or row["date"] in seen or day(row["date"]) != row["date"]):
            raise ValueError("expected unique ISO dates and the exact bond benchmark")
        seen.add(row["date"])
        yield observation(metric, row["date"], row["series"], row["yield_pct"], precision="daily table")


def official_btp(raw):
    """Normalized extract of a reviewed Bank of Italy BMK0200 export, never BMK0100."""
    for r in csv_rows(raw):
        if (r["table"], r["benchmark"], r["unit"]) != ("BMK0200", "BTP10", "%"):
            raise ValueError("expected BMK0200 daily gross BTP 10-year yields")
        yield observation("EU-IT10", day(r["date"]), "BTP10", r["gross_yield"], table=r["table"])


def pmi(text):
    """The flash release carries both indices. Finals appear in two different PDFs."""
    # PDF text extraction may put the first-page heading AFTER the two columns.
    body = " ".join(text.replace("®", "").replace("™", "").split())[:8000]
    head = re.search(r"News Release.{0,100}?Embargoed until.{0,55}?(\d{4}) UTC\)\s*(\d{1,2} [a-z]+ 20\d\d)"
                     r"\s+(?:Data were collected [^.]{1,100}\.\s+)?"
                     r"(HCOB|S&P Global|HSBC)\s+(Flash )?Eurozone (?:(Manufacturing|Composite|Services) )?PMI\b",
                     body, re.I)
    if not head or "S&P Global" not in " ".join(text.split()):
        raise ValueError("missing Eurozone release heading, publisher or UTC embargo")
    release = datetime.strptime(head[2] + " " + head[1] + " +0000", "%d %B %Y %H%M %z")
    flash = bool(head[4])
    if flash == bool(head[5]):
        raise ValueError("unexpected Eurozone release type")
    survey = release.date().replace(day=1)
    if not flash:
        survey = (survey - timedelta(days=1)).replace(day=1)
    content = body[head.end():head.end()+1600] if head.start() < 300 else body[:min(head.start(), 1700)]
    month = survey.strftime("%B %Y")
    if not re.search(r"\b" + month + r"\b", content[:650], re.I):
        raise ValueError("no matching survey month after the embargo")
    labels = {"EU-PMIMFG": "Manufacturing PMI", "EU-PMISVC": "Services PMI Business Activity Index"}
    prefix = "Flash " if flash else r"(?<!Flash )"
    for metric, label in labels.items():
        if not flash and (head[5].lower() == "manufacturing") != (metric == "EU-PMIMFG"):
            continue
        hits = re.findall(rf"\b{prefix}Eurozone {label}(?:\(\d\))?\s*(?:at|:)\s*(\d{{1,2}}\.\d)(?!\d)", content, re.I)
        if len(hits) != 1:
            raise ValueError("absent or ambiguous Eurozone PMI headline")
        yield observation(metric, survey.isoformat()[:7], rules.PMI[metric], hits[0], "点",
                          vintage="flash" if flash else "final", sponsor=head[3], released=release.isoformat())
