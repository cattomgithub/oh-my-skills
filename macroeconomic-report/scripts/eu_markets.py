"""Public benchmark yields, licensed Eurozone PMI headlines and ICE Endex settlements."""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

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


def ice_expiries(raw):
    """Read the exchange CSV or visible expiry table, never its FSD column."""
    text = raw.decode("utf-8-sig")
    if re.search(r"<table\b", text, re.I):
        table, = [t for t in Tables(raw).tables if t and t[0] and t[0][0] == "Contract Symbol"]
        reader = iter(table)
    elif re.search(r"Contract Symbol\s*[|\t]", text):
        reader = (re.split(r"\s*[|\t]\s*", line.strip().strip("|").strip()) for line in text.splitlines())
    else:
        reader = csv.reader(io.StringIO(text))
    header = next((r for r in reader if r and r[0].strip() == "Contract Symbol"), None)
    if not header:
        raise ValueError("expected ICE contract calendar")
    column, = [i for i, h in enumerate(header) if h.strip() in ("LTD", "LTD (Last Trade Date)")]
    seen = set()
    for r in reader:
        if not r or not re.fullmatch(r"[A-Za-z]{3}\d{2}", r[0].strip()):
            continue
        month = datetime.strptime(r[0].strip(), "%b%y").strftime("%Y-%m")
        expiry = datetime.strptime(r[column].strip(), "%m/%d/%Y").date().isoformat()
        if month in seen:
            raise ValueError("duplicate ICE contract month")
        seen.add(month)
        yield month, expiry


def ttf(raw, calendar=None, *, strip=None):
    """Read normalized EOD settlements. Select the front of a strip only with verified LTDs."""
    seen = set()
    dates = set()
    for r in csv_rows(raw):
        if (r["exchange"], r["symbol"], r["unit"]) != ("ICE Endex", "TFM", "EUR/MWh"):
            raise ValueError("expected ICE Endex TFM settlements in EUR/MWh")
        when, contract = r["date"], r["contract"]
        dates.add(when)
        embedded = "prev_expiry" in r or "expiry" in r
        if (strip is True and embedded) or (strip is False and not embedded) or (not embedded and not calendar):
            raise ValueError("expected adjacent LTD columns for daily input or a calendar for a strip")
        if calendar is not None:
            delivery = date.fromisoformat(contract + "-01")
            previous = (delivery - timedelta(days=1)).strftime("%Y-%m")
            if contract not in calendar or previous not in calendar:
                if embedded:
                    raise ValueError("check archived LTDs for both adjacent contracts")
                continue
            if embedded and (r.get("prev_expiry"), r.get("expiry")) != (calendar[previous], calendar[contract]):
                raise ValueError("settlement extract disagrees with ICE LTDs")
            r["prev_expiry"], r["expiry"] = calendar[previous], calendar[contract]
            if not embedded and not r["prev_expiry"] < when <= r["expiry"]:
                continue
        if not rules.ttf_window(when, contract, r["prev_expiry"], r["expiry"]):
            raise ValueError("contract outside front-month window or missing adjacent LTDs")
        quoted, released = (datetime.fromisoformat(r[k]) for k in ("quoted", "released"))
        if (not quoted.tzinfo or not released.tzinfo or released < quoted or when in seen
                or quoted.astimezone(ZoneInfo("Europe/Amsterdam")).date().isoformat() != when):
            raise ValueError("invalid or duplicate ICE quote, trading day or publication time")
        seen.add(when)
        yield observation("EU-TTF", when, "TFM", r["settlement"], "欧元/MWh", contract=contract,
                          expiry_checked=calendar is not None,
                          prev_expiry=r["prev_expiry"], expiry=r["expiry"], quoted=quoted.isoformat(),
                          released=released.isoformat())
    if seen != dates:
        raise ValueError("no unambiguous front month for every trade date, check both adjacent LTDs")
