#!/usr/bin/env python3
"""Validate a macroeconomic report offline against the bundled metric catalogue."""
from __future__ import annotations

import argparse
import ipaddress
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from . import market_timing
    from . import report_record, policy_rules, us_calculate, cn_calculate, cn_rules, eu_calculate, eu_rules, legacy_report
    from . import jp_rules, global_rules, xa_iron, vendor_rules
else:
    import market_timing
    import cn_calculate
    import cn_rules
    import eu_calculate
    import eu_rules
    import jp_rules
    import global_rules
    import xa_iron
    import vendor_rules
    import legacy_report
    import report_record
    import policy_rules
    import us_calculate

ROOT = Path(__file__).resolve().parents[1]
SECTIONS = ["abstract", "report-body", "audit-trail"]
CDN = "https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"
STATUS = {"verified": "已核验", "preliminary": "初值", "revised": "修订值", "missing": "暂缺"}
# Support read-only verification of existing single-file reports after the
# introduction of the collapsible appendix. New drafts use assets/report.js.
ARCHIVED_RUNTIME = "f34a98872b8e65654530683e1b24ebcbc080989d35c3aa09dc4b73122baff600"
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
EMPTY = {"", "—", "-", "--", "暂缺", "N/A", "null", "None", "NaN"}
TOKEN = re.compile(r"\{\{[^{}]*\}\}|(?<![a-zA-Z0-9_])(?:PLACEHOLDER|TBD|TODO)(?![a-zA-Z0-9_])")
IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


@dataclass(eq=False)
class Element:
    tag: str
    attrs: dict
    line: int
    parent: Element | None = None
    children: list = field(default_factory=list)

    def get(self, key):
        return self.attrs.get(key, "")

    def ancestor(self, tag):
        node = self.parent
        while node and node.tag != tag:
            node = node.parent
        return node

    def within(self, other):
        node = self.parent
        while node:
            if node is other:
                return True
            node = node.parent
        return False

    def raw(self):
        return "".join(c if isinstance(c, str) else c.raw() for c in self.children)

    def text(self):
        return " ".join(self.raw().split())

    def hidden(self, *, reveal=()):
        node = self
        while node:
            if (("hidden" in node.attrs and node.get("id") not in reveal)
                    or (node.tag == "details" and "open" not in node.attrs)
                    or re.search(r"(display\s*:\s*none|visibility\s*:\s*hidden)", node.get("style"), re.I)):
                return True
            node = node.parent
        return False


def visible_text(node, *, reveal=()):
    """Read text in DOM order, including direct section text and split inline labels."""
    def chunks(element):
        if element.tag in {"script", "style", "template"} or element.hidden(reveal=reveal):
            return
        for child in element.children:
            if isinstance(child, str):
                yield child
            else:
                if child.tag in {"br", "p", "li", "td", "th", "div", "h2", "h3"}:
                    yield " "
                yield from chunks(child)
    if node.ancestor("template"):
        return ""
    return " ".join("".join(chunks(node)).split())


def footnote_tokens(text, rows):
    """Distinguish references to known rows or metric IDs from ordinary bracketed prose."""
    yield from re.findall(r"#audit-[A-Za-z0-9_-]+", text)
    for match in re.finditer(r"[\[［【]([^\[\]［］【】]+)[\]］】]", text):
        ids = re.split(r"[\s,，、;；/|]+", match[1].strip())
        if any(key in rows or re.fullmatch(r"(?:US|CN|EU|UK|JP|GL|XA)-[A-Za-z0-9_-]+", key) for key in ids):
            yield match[0]


def chart_caption_text(option):
    """Inspect displayed ECharts labels, never serialize raw coordinates or audit bindings."""
    for component in ("title", "xAxis", "yAxis", "legend", "graphic", "series", "tooltip"):
        for item in as_list(option.get(component)):
            if not isinstance(item, dict) or item.get("show") is False or item.get("invisible") or item.get("ignore"):
                continue
            if component == "title":
                for label_key in ("text", "subtext"):
                    if isinstance(item.get(label_key), str):
                        yield item[label_key]
                for label_key in ("link", "sublink"):
                    if isinstance(item.get(label_key), str) and item[label_key].strip().startswith("#audit-"):
                        yield item[label_key]
            if component in {"xAxis", "yAxis", "series"} and isinstance(item.get("name"), str):
                yield item["name"]
            if component == "graphic":
                style = item.get("style")
                if isinstance(style, dict) and isinstance(style.get("text"), str):
                    yield style["text"]
                for group in ("elements", "children"):
                    if group in item:
                        yield from chart_caption_text({"graphic": item[group]})
            labels = [item.get("label"), item.get("axisLabel")]
            if component == "tooltip":
                labels.append(item)
            if component == "series":
                labels.extend(p.get("label") for p in as_list(item.get("data")) if isinstance(p, dict))
            for label in labels:
                if isinstance(label, dict) and label.get("show") is not False and isinstance(label.get("formatter"), str):
                    yield label["formatter"]
            if component in {"legend", "xAxis", "yAxis"}:
                if isinstance(item.get("axisLabel"), dict) and item["axisLabel"].get("show") is False:
                    continue
                for label in as_list(item.get("data")):
                    if isinstance(label, dict):
                        label = label.get("name" if component == "legend" else "value")
                    if isinstance(label, str):
                        yield label


class MacroReportParser(HTMLParser):
    """Small structural parser. Close optional table tags before starting a sibling."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = [Element("#document", {}, 0)]
        self.nodes = []
        self.by_tag = defaultdict(list)
        self.ids = {}
        self.cell_links = defaultdict(list)
        self.errors = []
        self.tokens = set()
        self.doctype = False

    def handle_decl(self, decl):
        self.doctype = decl.lower().split() == ["doctype", "html"]

    def close_optional(self, tags, boundary):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag in (boundary if isinstance(boundary, set) else {boundary}):
                return
            if self.stack[i].tag in tags:
                del self.stack[i:]
                return

    def handle_starttag(self, tag, pairs):
        if tag in {"td", "th"}:
            self.close_optional({"td", "th"}, "tr")
        if tag in {"tr", "tbody", "tfoot", "thead"}:
            self.close_optional({"tr"}, "table")
        if tag in {"tbody", "tfoot", "thead"}:
            self.close_optional({"tbody", "tfoot", "thead"}, "table")
        if tag == "li":
            self.close_optional({"li"}, {"ul", "ol"})
        if tag in {"p", "section", "article", "table", "figure", "div", "h2", "h3", "ul", "ol"}:
            self.close_optional({"p"}, "td")
        line = self.getpos()[0]
        attrs = {k: v or "" for k, v in pairs}
        if len(attrs) != len(pairs):
            self.errors.append(f"L{line} duplicate HTML attributes")
        node = Element(tag, attrs, line, self.stack[-1])
        node.source_pos = (*self.getpos(), self.get_starttag_text())
        self.stack[-1].children.append(node)
        self.nodes.append(node)
        self.by_tag[tag].append(node)
        if tag == "a":
            self.cell_links[node.ancestor("td") or node.ancestor("th")].append(node)
        for value in attrs.values():
            self.tokens.update(TOKEN.findall(value))
        if "id" in attrs:
            key = attrs["id"]
            if not key or key in self.ids or re.search(r"\s", key):
                self.errors.append(f"L{line} duplicate or invalid id {key!r}")
            else:
                self.ids[key] = node
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                for child in self.stack[i + 1:]:
                    if child.tag in {"section", "article", "main", "table", "figure"} or "data-section" in child.attrs:
                        self.errors.append(f"L{child.line} unclosed <{child.tag}>")
                del self.stack[i:]
                return

    def handle_data(self, data):
        node = self.stack[-1]
        node.children.append(data)
        if node.tag not in {"script", "style"} or node.get("type") == "application/json":
            self.tokens.update(TOKEN.findall(data))


def is_valid_public_url(url):
    """Check URL syntax and literal destinations, without DNS or network requests."""
    try:
        if not url or re.search(r"[\s\\\x00-\x1f\x7f]", url):
            return False, "empty, whitespace or malformed URL"
        if policy_rules.has_app_id(url):
            return False, "application credential in URL"
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        if (parts.scheme not in {"http", "https"} or not host or parts.username is not None
                or parts.port == 0 or parts.netloc.endswith(":") or "%" in host):
            return False, "invalid scheme, authority or port"
        if "[" in parts.netloc and not re.fullmatch(r"\[[0-9A-Fa-f:.]+\](?::[0-9]+)?", parts.netloc):
            return False, "invalid bracketed host"
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            host = host.encode("idna").decode("ascii").lower()
            if (len(host) > 253 or "." not in host or re.fullmatch(r"(?:0x[0-9a-f]+|\d+)", host.split(".")[-1])
                    or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", p) for p in host.split("."))):
                return False, "malformed domain"
            for suffix in ("localhost", "local", "internal", "lan", "test", "invalid", "example",
                           "example.com", "example.net", "example.org", "home.arpa"):
                if host == suffix or host.endswith("." + suffix):
                    return False, "local or placeholder host"
        else:
            if not ip.is_global or ip.is_multicast or ip.is_reserved:
                return False, "non-public IP"
    except (ValueError, UnicodeError):
        return False, "malformed URL"
    return True, "ok"


def timestamp(value):
    """Return an aware datetime. Ambiguous local timestamps are not valid."""
    if not isinstance(value, str):
        return None
    m = re.fullmatch(r"(\d{4}-\d\d-\d\d[ T]\d\d:\d\d(?::\d\d)?)\s*(?:Z|UTC|GMT|(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d\d))?)", value)
    if not m:
        return None
    h, minute = int(m[3] or 0), int(m[4] or 0)
    if minute >= 60 or h > 14 or (h == 14 and minute):
        return None
    try:
        offset = timedelta(hours=h, minutes=minute) * (-1 if m[2] == "-" else 1)
        return datetime.fromisoformat(m[1]).replace(tzinfo=timezone(offset))
    except ValueError:
        return None


def research_publication_iso(value: str, as_of: datetime) -> str:
    """Use the same cutoff and HTML time value in handoffs and finished reports."""
    if not isinstance(as_of, datetime) or as_of.utcoffset() is None:
        raise ValueError("a report cutoff with timezone is required")
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        day = date.fromisoformat(value)
        if day > as_of.date():
            raise ValueError("publication date after report cutoff")
        if day == as_of.date():
            raise ValueError("cutoff-day research needs a publication time and timezone")
        return day.isoformat()
    published = timestamp(value)
    if published is None:
        raise ValueError("expected YYYY-MM-DD or a publication timestamp with timezone")
    if published > as_of:
        raise ValueError("publication time after report cutoff")
    return published.isoformat()


def strict_json(raw):
    def finite(value):
        if not math.isfinite(float(value)):
            raise ValueError(f"non-finite number {value}")
        return Decimal(value)

    def unique(pairs):
        obj = dict(pairs)
        if len(pairs) != len(obj):
            raise ValueError("duplicate JSON keys")
        return obj

    return json.loads(raw, parse_constant=finite, parse_float=finite, parse_int=finite, object_pairs_hook=unique)


def numeric(text, unit):
    if not unit or not text.endswith(unit):
        return None
    raw = text[:-len(unit)].strip().replace("−", "-")
    if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", raw):
        return None
    return Decimal(raw.replace(",", ""))


@dataclass
class Observation:
    key: str
    node: Element
    metric: str
    status: str
    period: str
    unit: str
    number: Decimal | None
    released: datetime | None
    basis: str


ECONOMIES = dict(US="美国", CN="中国", EU="欧元区", UK="英国", JP="日本", GL="全球先行", XA="跨资产")
FORMULAS = {
    **{code: (list(parts), "%", "bp", 100) for code, parts in policy_rules.SPREADS.items()},
    "US-NET": (["US-WALCL", "US-TGA", "US-RRP"], "百万美元", "百万美元", 1),
    "XA-SLOPE": (["XA-US10", "XA-US2"], "%", "bp", 100),
    "XA-SPREAD": (["XA-US10", "XA-JP10"], "%", "bp", 100),
    **eu_calculate.FORMULAS,
    **cn_calculate.FORMULAS,
}
DAILY = FORMULAS.keys() - {"CN-GDPGAP", "CN-PRICEGAP", "CN-MGAP"}
# Each basket needs its own levels. Regional growth rates and adjusted balances
# are not interchangeable with these monthly inputs.
BASKETS = {
    "GL-CBASSETS": dict.fromkeys(["US-CB", "CN-CB", "EA-CB", "JP-CB"], "十亿美元"),
    "GL-MONEY": {
        "US-M2": "十亿美元", "CN-M2": "十亿元人民币", "EA-M3": "十亿欧元", "JP-M2": "十亿日元",
        "CNY-PER-USD": "人民币/美元", "EUR-PER-USD": "欧元/美元", "JPY-PER-USD": "日元/美元",
    },
}
PUBLIC_OPTIONAL = {"US-OIS", "XA-MOVE"}
OAS = {"XA-IGOAS", "XA-HYOAS"}
# Trading and fixing dates belong to the local market, even when the source
# publishes its file much later or the research cutoff uses another timezone.
MARKET_ZONES = {
    **eu_rules.MARKET_ZONES,
    "XA-JP10": "Asia/Tokyo", "XA-NIKKEI": "Asia/Tokyo",
    "XA-CSI300": "Asia/Shanghai", "XA-IRON": "Asia/Shanghai", "XA-HSI": "Asia/Hong_Kong",
    "XA-GOLD": "Europe/London", "XA-SILVER": "Europe/London", "XA-COPPER": "Europe/London",
    "XA-OIL": "America/Chicago", "XA-VIX": "America/Chicago",
}
RETAIL_COMPONENTS = us_calculate.COMPONENTS
# Reading priorities never change audit coverage or declared critical metrics.
US_CONTEXT = {
    "US-SOFR-IORB": "复算核对，回购压力时展开",
    "US-M2": "存量放附录，货币专题展开",
    "US-ADP": "侧重非农发布前或样本背离",
    "US-UMICH": "侧重情绪与实际消费背离",
    "US-DURABLE": "总额降权，设备投资另查核心资本品",
    "US-HPI": "住房或财富效应专题展开",
    **{code: "新增事件、复盘或政策专题展开"
       for code in ("US-FOMC-MP1", "US-FOMC-MP2", "US-FOMC-SHOCK")},
    **{code: "美国单区通常放附录，出现相关反证时展开"
       for code in ("XA-IRON", "XA-CSI300", "XA-HSI", "XA-SILVER")},
}
US_SURVEYS = {
    "US-GDP", "US-CPI", "US-CORECPI", "US-COREPCE", "US-NFP", "US-UR", "US-ISMMFG", "US-ISMSVC",
}
SURVEY_METRICS = US_SURVEYS | cn_rules.SURVEYS | eu_rules.SURVEYS | jp_rules.SURVEYS


def market_zone(metric, urls, reference):
    """FX may use different fixing providers. Preserve the source offset for other quotes."""
    if metric in {"XA-USDJPY", "XA-EURUSD"}:
        for url in urls:
            host = "." + (urlsplit(url).hostname or "").rstrip(".")
            if host.endswith((".ecb.europa.eu", ".ecb.int")):
                return ZoneInfo("Europe/Berlin")
            if host.endswith(".boj.or.jp"):
                return ZoneInfo("Asia/Tokyo")
            if host.endswith((".stlouisfed.org", ".federalreserve.gov")):
                return ZoneInfo("America/New_York")
        return reference.tzinfo
    return ZoneInfo(MARKET_ZONES.get(metric, "America/New_York"))


def public_source(metric, role, source_type, urls):
    """Check routes offline. Permission and actual use are checked separately."""
    if any(vendor_rules.reserved(url) for url in urls):
        return False  # authenticated API evidence goes through the provider-specific checks
    if metric == xa_iron.METRIC:
        return source_type in {"", "public"} and len(urls) == 1 and urls[0] in xa_iron.SOURCES
    if source_type == "derived":
        return (metric not in PUBLIC_OPTIONAL | {"US-FEDWATCH"}
                and (metric not in jp_rules.SUPPLEMENTS or metric == "JP-ACTCAPEX")
                and not any(policy_rules.has_app_id(url) for url in urls))
    if source_type not in {"", "public", "secondary"} or not urls or not all(
            is_valid_public_url(url)[0] and policy_rules.public_route(metric, url) for url in urls):
        return False
    if not jp_rules.source_ok(metric, role, source_type, urls):
        return False
    if metric in global_rules.GL_SERIES:
        return all(global_rules.source_ok(metric, source_type, url) for url in urls)
    if any(cn_rules.tma_url(url) for url in urls):
        return False
    if metric == "US-FEDWATCH":
        return source_type != "secondary"
    if metric == "UK-BANK" and role != "input":
        if any(("." + (urlsplit(url).hostname or "").rstrip(".")).endswith(".bis.org") or
               "/boeapps/database/bank-rate.asp" in urlsplit(url).path.lower() for url in urls):
            return False
    if any(map(eu_rules.bourse_host, urls)) and metric not in eu_rules.SYMBOLS:
        return False
    if metric in eu_rules.LICENSED_ORIGINALS or metric in eu_calculate.BONDS:
        return all(eu_rules.raw_source(metric, source_type, url) for url in urls)
    if metric == "US-EXISTING" and source_type != "secondary":
        hosts = [(urlsplit(url).hostname or "").lower().rstrip(".") for url in urls]
        return all(host == "nar.realtor" or host.endswith(".nar.realtor") for host in hosts)
    return True


def read_catalogue():
    catalogue = {}
    for line in (ROOT / "references" / "metric.md").read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        parts = [s.strip() for s in line.strip("|").split("|")]
        if parts[0] == "---" or parts[-1] == "核验项编号":
            continue
        if len(parts) != 5 or not parts[-1]:
            raise ValueError(f"malformed metric row: {line}")
        for code in parts[-1].split():
            if code.split("-")[0] not in ECONOMIES or code in catalogue or not IDENT.fullmatch(code):
                raise ValueError(f"invalid/duplicate metric {code}")
            catalogue[code] = f"{parts[1]}（{parts[3]}）"
    if {k.split("-")[0] for k in catalogue} != ECONOMIES.keys():
        raise ValueError("incomplete metric catalogue")
    return catalogue


class Validation:
    def __init__(self, parser):
        self.doc = parser
        self.fails = self.warns = 0
        self.rows = {}
        self.scope = {}
        self.prior_catalogue = False
        self.sections = {}
        self.as_of = None

    def log(self, level, check, detail):
        self.fails += level == "FAIL"
        self.warns += level == "WARN"
        print(f"[{level}] {check}: {detail}")

    def require(self, condition, check, detail):
        if not condition:
            self.log("FAIL", check, detail)
        return bool(condition)

    def quality(self, condition, check, detail):
        self.log("PASS" if condition else "WARN", check, detail)

    def payload(self, key):
        node = self.doc.ids.get(key)
        if not self.require(node and node.tag == "script" and node.get("type") == "application/json",
                            key, "expected one application/json script"):
            return {}
        try:
            result = strict_json(node.raw())
        except (ValueError, RecursionError, ArithmeticError) as exc:
            self.log("FAIL", key, f"L{node.line} invalid JSON: {exc}")
            return {}
        return result if self.require(isinstance(result, dict), key, "expected object") else {}

    def audit(self):
        doc = self.doc
        trail = self.sections["audit-trail"]
        start = self.fails
        for tr in doc.by_tag["tr"]:
            if "data-audit-row" not in tr.attrs:
                if tr.within(trail) and tr.ancestor("tbody"):
                    self.log("FAIL", "AuditTrailRows", f"L{tr.line} unmarked tbody row")
                continue
            label = f"L{tr.line} {tr.get('id')}"

            def check(ok, detail):
                return self.require(ok, "AuditTrailCompliance", f"{label}: {detail}")

            check(tr.within(trail) and tr.ancestor("tbody") and not tr.hidden(), "expected visible audit tbody row")
            cells = [c for c in tr.children if isinstance(c, Element) and c.tag in {"td", "th"}]
            if not check(len(cells) == 10 and all(c.get("colspan") in {"", "1"} and c.get("rowspan") in {"", "1"}
                                                  for c in cells), "expected 10 unmerged audit cells"):
                continue
            key, economy, name, period, value, basis, state, agency, source, retrieved = [c.text() for c in cells]
            status = tr.get("data-status")
            metric = tr.get("data-metric")
            unit = tr.get("data-unit")
            check(IDENT.fullmatch(key) and tr.get("id") == "audit-" + key and key not in self.rows, "invalid or duplicate row key")
            check(economy == tr.get("data-economy") and economy not in EMPTY, "economy mismatch")
            check(name not in EMPTY and metric and basis not in EMPTY, "indicator, data-metric and basis/reason required")
            check(status in STATUS and state == STATUS.get(status), "status attribute and status cell must agree")
            released = timestamp(tr.get("data-released"))
            number = numeric(value, unit)
            links = doc.cell_links[cells[8]]
            urls = [a.get("href") for a in links]
            if status == "missing":
                check(value == "暂缺" and len(basis) >= 4 and not tr.get("data-released"),
                      "missing rows require 暂缺 and a reason, no release")
                for a, url in zip(links, urls):
                    check(is_valid_public_url(url)[0] and policy_rules.public_route(metric, url)
                          and a.text() and not a.hidden(), "invalid missing-row source link")
            else:
                check(all(v not in EMPTY for v in [period, value, agency, source, retrieved]), "missing mandatory field")
                check("暂缺" not in value and (number is not None if unit else not re.match(r"^[+−-]?\d", value)),
                      "numeric values require matching data-unit and displayed unit")
                checked = timestamp(retrieved)
                check(checked, "invalid retrieval timestamp in cell 10")
                check(released, "data-released must identify the version's release time")
                if released:
                    check(not checked or released <= checked, "retrieved before publication")
                    check(not self.as_of or released <= self.as_of, "publication after report cutoff")
                personal = self.scope.get("purpose") == "personal-education"
                vendor = bool(tr.get("data-provider"))
                if vendor:
                    valid_source = vendor_rules.check_row(
                        tr, urls, metric, tr.get("data-role") or "current", period, number, unit,
                        released, checked, self.as_of, personal, timestamp)
                    check(valid_source, "invalid provider, ID, value, series, unit, timing or personal grant")
                else:
                    valid_source = public_source(metric, tr.get("data-role"), tr.get("data-source"), urls)
                check(valid_source, f"{metric} requires its specified public source")
                if metric == xa_iron.METRIC:
                    check(xa_iron.ledger_ok(tr, period, number, unit),
                          "expected DCE iron settlement and prior trading day's maximum open interest contract")
                if metric in cn_rules.SURVEYS and tr.get("data-role") == "consensus":
                    check(jp_rules.disclosed(agency), "China survey needs a named poll")
                if metric in jp_rules.SURVEYS and tr.get("data-role") == "consensus":
                    check(jp_rules.disclosed(agency), "Japanese consensus needs a named source")
                if metric == "XA-USDJPY":
                    series = tr.get("data-series")
                    if series == "BOJ-17-BID":
                        fix = timestamp(tr.get("data-quoted"))
                        check(fix and fix.astimezone(jp_rules.JST).strftime("%Y-%m-%d %H:%M:%S") == period+" 17:00:00"
                              and fix.astimezone(jp_rules.JST).weekday() < 5
                              and unit == "日元/美元" and number is not None and number > 0
                              and valid_source and tr.get("data-source") in ("", "public")
                              and all(url.startswith("https://www.boj.or.jp/") for url in urls),
                              "expected a Bank of Japan 17:00 JST USD/JPY bid")
                    if series == "ECB-CROSS":
                        check(tr.get("data-source") == "derived", "ECB cross requires linked inputs")
                if tr.get("data-source") == "derived":
                    inputs = tr.get("data-inputs").split()
                    check((metric in FORMULAS or metric in BASKETS or metric in {"US-RETAIL","US-OIS-FWD"}
                           or (metric == "US-ISSUE" and tr.get("data-role") == "input")
                           or (metric in {"US-REV1", "US-REV2", "XA-USDJPY"} and tr.get("data-role") != "input")
                           or metric in policy_rules.CALCULATED or metric in cn_rules.CALCULATED
                           or metric in jp_rules.calc.FORMULAS
                           or tr.get("data-role") == "surprise") and inputs
                          and [a.get("href") for a in links] == ["#audit-" + key for key in inputs]
                          and all(a.text() and not a.hidden() for a in links),
                          "derived source must link to each input row in order")
                else:
                    access = tr.get("data-access")
                    if not vendor and valid_source and metric.startswith("CN-"):
                        check(cn_rules.access_ok(metric, tr.get("data-role"), access,
                                                 tr.get("data-source"), urls, tr.get("data-series")),
                              "China source, indicator and authorization must match")
                    if not vendor and valid_source and metric in global_rules.PERSONAL_GRANTS:
                        global_rules.check_access(metric, access, tr.get("data-source"), urls,
                                                  tr.get("data-series"), unit, number, period, agency, released, check)
                    if not vendor and valid_source and metric == jp_rules.NIKKEI:
                        check(jp_rules.nikkei_access(tr.get("data-source"), urls, access),
                              "Nikkei 225 authorization must match the daily source")
                    if not vendor and valid_source and metric in eu_rules.PERSONAL_GRANTS:
                        check(eu_rules.access_ok(metric, tr.get("data-role"), tr.get("data-source"), urls, access),
                              "European source and personal authorization must match")
                    if vendor:
                        label = "同花顺" if tr.get("data-provider") == "fuyao" else "富途"
                        check(label in source or label in agency, "name the authorized data provider")
                    elif valid_source and jp_rules.estat_evidence(metric, urls):
                        check(personal and access == "personal-authorized",
                              "e-Stat database requires personal authorization and personal-education purpose")
                    elif valid_source and jp_rules.dashboard_evidence(metric, tr.get("data-role"), urls):
                        check(access == "free-anonymous" and (metric != "GL-MONEY" or tr.get("data-series") == "JP-M2"),
                              "Dashboard must use free-anonymous access and the matching Japanese series")
                    elif access == "personal-authorized" or metric == "US-FEDWATCH":
                        check(personal and access == "personal-authorized"
                              and metric in policy_rules.PERSONAL_GRANTS
                              and (tr.get("data-role") != "consensus" or metric in eu_rules.SURVEYS),
                              "requires personal-education purpose and a matching personal authorization")
                    else:
                        check(access == "free-anonymous", "declare free anonymous access")
                    quote = timestamp(tr.get("data-quoted"))
                    try:
                        market_timing.validate(tr.get("data-time-kind"), tr.get("data-time-source"), released,
                                               quote, tr.get("data-exact"), lambda u: is_valid_public_url(u)[0]
                                               and policy_rules.public_route(metric, u))
                    except ValueError as exc:
                        check(False, str(exc))
                    if tr.get("data-quote-precision"):
                        check(metric in eu_calculate.BONDS or metric=="US-OIS" and tr.get("data-quote-precision")=="day",
                              "day precision only applies to European bonds or documented OIS dates")
                    if tr.get("data-quoted"):
                        check(quote and released and quote <= released, "quote time must precede availability")
                    # Spreads, crosses and realized volatility bind their day to
                    # these checked raw observations in the formula validators.
                    if (metric.startswith("XA-") or metric in eu_rules.MARKET_ZONES) and released:
                        zone = market_zone(metric, urls if valid_source else [], quote or released)
                        check(policy_rules.full_date(period)
                              and period <= released.astimezone(zone).date().isoformat()
                              and (not self.as_of or period <= self.as_of.astimezone(zone).date().isoformat())
                              and (not quote or period == quote.astimezone(zone).date().isoformat()),
                              "check market observation date against quote, availability and cutoff")
                    check(links, "no source link in cell 9")
                    for a in links:
                        ok, reason = is_valid_public_url(a.get("href"))
                        check(ok and a.text() and not a.hidden(), f"invalid source link ({reason})")
                        if metric == "US-TGA":
                            check("WTREGEN" not in a.get("href").upper(), "weekly average TGA is not a Wednesday level")
            self.rows[key] = Observation(key, tr, metric, status, period, unit, number, released, basis)
            if status != "missing" and (metric in jp_rules.SPEC or metric in jp_rules.SUPPLEMENTS
                                        or metric == jp_rules.NIKKEI):
                jp_rules.check_row(self.rows[key], urls, timestamp, check)
            if status != "missing" and metric.startswith("EU-") and tr.get("data-source") != "derived":
                eu_rules.check_row(self.rows[key], timestamp(tr.get("data-quoted")), check)
            if status != "missing" and metric == "UK-BANK" and tr.get("data-series") == "D:GB":
                check(tr.get("data-role") == "input", "BIS Bank Rate level is only a cross-check")

        self.require(self.rows, "AuditTrailRows", "no audit entries")
        missing = sum(row.status == "missing" for row in self.rows.values())
        if self.fails == start:
            self.log("PASS", "AuditTrailCompliance", f"{len(self.rows)} rows, {missing} missing")
        if missing:
            disclosures = [n for n in doc.nodes if "data-missing-disclosure" in n.attrs
                           and n.within(trail) and not n.hidden()]
            self.require(any(n.get("data-missing-count") == str(missing) and "置信度" in n.text()
                             and "暂缺" in n.text() and len(n.text()) >= 12 for n in disclosures),
                         "MissingDisclosure", f"disclose {missing} missing rows and confidence impact")

    def coverage(self):
        catalogue = read_catalogue()
        plan = self.scope
        mode = plan.get("mode")

        def names(field, allowed):
            items = plan.get(field, [])
            if not isinstance(items, list) or not all(isinstance(i, str) and i in allowed for i in items):
                self.log("FAIL", "ReportScope", f"invalid {field}")
                return set()
            self.require(len(items) == len(set(items)), "ReportScope", f"duplicate {field}")
            return set(items)

        regions = names("regions", ECONOMIES.keys() - {"XA"})
        topics = names("metrics", catalogue)
        supplements = names("supplements", policy_rules.EXTRAS)
        if supplements & policy_rules.MPT:
            self.require(plan.get("purpose") == "personal-education", "ReportScope", "MPT is restricted to personal/educational use")
        self.require(self.as_of, "ReportScope", "asOf needs a timestamp and timezone")
        expected = {k for k in catalogue if k.startswith("XA-")}
        if mode == "global":
            expected = set(catalogue)
            self.require(not regions and not topics, "ReportScope", "global is not a subset")
        elif mode == "region":
            self.require(regions and not topics, "ReportScope", "region mode requires regions only")
            expected.update(k for k in catalogue if k.split("-")[0] in regions)
        elif mode == "topic":
            self.require(topics and not regions, "ReportScope", "topic mode requires explicit metrics")
            expected.update(topics)
        else:
            self.log("FAIL", "ReportScope", "mode must be global, region or topic")
        # Applicability is known at freeze time. An obsolete policy instrument
        # cannot inflate either missing counts or coverage with a stale quote.
        if self.as_of:
            inactive = cn_rules.inactive_policy(self.as_of)
            if inactive in expected:
                expected.remove(inactive)
                print(f"[INFO] ChinaPolicyRegime: {inactive} outside current coverage")
                if inactive in topics:
                    self.require(any(r.metric == inactive and r.node.get("data-role") == "history"
                                     for r in self.rows.values()), "ReportScope",
                                 f"{inactive}: include the requested history or disclose its absence")
        if mode != "topic" and not self.prior_catalogue:
            expected -= cn_rules.TOPIC_ONLY
        if "mandate" in plan:
            if __package__:
                from . import mandate
            else:
                import mandate
            try:
                mandate.validate(plan)
            except (ValueError,TypeError,KeyError) as e:
                self.log("FAIL","Mandate",str(e))
                return
        critical = names("critical", expected)
        flags = names("flags", {"conflict", "stale", "divergent", "offline-limited", "partial", "estimated"})
        current = {}
        seen = set()
        for row in self.rows.values():
            metric, node = row.metric, row.node
            prefix = metric.split("-")[0]
            role = node.get("data-role") or "current"
            self.require((metric in catalogue or metric in supplements and role in {"history", "input"})
                         and node.get("data-economy") == ECONOMIES.get(prefix),
                         "MetricCoverage", f"{row.key}: unknown metric or wrong economy for {metric}")
            self.require(role in {"current", "history", "input", "consensus", "surprise"},
                         "MetricCoverage", f"{row.key}: unknown role {role}")
            if metric in cn_rules.TOPIC_ONLY and not self.prior_catalogue:
                self.require(metric in topics, "ReportScope", f"{metric}: select this metric explicitly in topic mode")
            if role == "current":
                self.require(metric in expected and metric not in current, "MetricCoverage",
                             f"{row.key}: duplicate or out-of-scope current metric {metric}")
                self.require(metric not in PUBLIC_OPTIONAL or row.status != "missing", "MetricCoverage",
                             f"{metric}: disclose exclusion instead of a missing current row")
                current[metric] = row
            if role in {"current", "history"}:
                identity = (metric, row.period, row.basis, row.released, node.get("data-series"),
                            node.get("data-item") if metric.startswith("EU-SMA-") else "",
                            node.get("data-horizon"), node.get("data-panel"), node.get("data-bin"), node.get("data-window"))
                self.require(identity not in seen, "MetricCoverage", f"{row.key}: duplicate observation")
                seen.add(identity)
            if row.status != "missing":
                self.derivation(row, role)
        # Keep the frozen selection intact. Only two public series may drop out of the
        # denominator, and only with a visible record of the failed lookup.
        excluded = set()
        for note in self.doc.nodes:
            if "data-excluded-metric" not in note.attrs:
                continue
            code = note.get("data-excluded-metric")
            if self.require(code in PUBLIC_OPTIONAL & expected and code not in current and code not in excluded
                            and note.within(self.sections["audit-trail"]) and not note.hidden()
                            and not note.ancestor("table") and code in note.text()
                            and len(note.text().replace(code, "").strip()) >= 4,
                            "MetricCoverage", f"{code}: invalid public source exclusion"):
                excluded.add(code)
        expected -= excluded
        if excluded:
            print(f"[INFO] PublicSourceExclusions: {', '.join(sorted(excluded))}")
        omitted = expected - current.keys()
        self.require(not omitted, "MetricCoverage", f"unreported: {', '.join(sorted(omitted))}")
        self.market_pricing()
        self.require(supplements <= {r.metric for r in self.rows.values()}, "ReportScope", "unreported supplement")
        policy_rules.audit(self, timestamp)
        cn_rules.audit(self, timestamp)
        self.us_observations()
        self.survey_coverage(current)
        complete = {k for k in expected if k in current and current[k].status != "missing"}
        for region in sorted({k.split("-")[0] for k in expected} | {"ALL"}):
            keys = expected if region == "ALL" else {k for k in expected if k.startswith(region + "-")}
            n, total = len(complete & keys), len(keys)
            print(f"[INFO] MetricCoverage: {region} {n}/{total} ({n / total:.2%})")
        n, total = len(complete), len(expected)
        missing_critical = critical - complete
        if (n * 100 < total * 55
                or len(missing_critical) >= 2
                or flags & {"conflict", "offline-limited"}):
            maximum = 0
        elif (n * 100 < total * 80
              or len(missing_critical) == 1
              or flags & {"estimated", "stale"}):
            maximum = 1
        else:
            maximum = 2
        if plan.get("mandate",{}).get("kind")=="annual":
            if __package__:
                from . import report_claims
            else:
                import report_claims
            self.history_coverage = report_claims.annual_history(self.rows,plan["mandate"])
            spans = set(self.history_coverage["both_halves"])
            print(f"[INFO] AnnualCoverage: {self.history_coverage['quarter_metrics']}, both halves {len(spans)}")
            if not spans:
                maximum = 0
                self.require(any("data-missing-disclosure" in n.attrs and not n.hidden()
                    and n.within(self.sections["audit-trail"]) and "截面" in n.text()
                    for n in self.doc.nodes),"AnnualCoverage","only a snapshot, disclose 截面 in appendix")
            elif critical and not spans & critical:
                maximum = min(maximum,1)
        rating = plan.get("confidence")
        self.require(rating in ["低", "中", "高"][:maximum + 1], "Confidence",
                     f"rating cannot exceed {['低', '中', '高'][maximum]}")
        abstract = self.sections["abstract"]
        badge = [n for n in self.doc.nodes if n.within(abstract) and "data-confidence" in n.attrs]
        self.require(len(badge) == 1 and badge[0].get("data-confidence") == rating
                     and isinstance(rating, str) and rating in badge[0].text() and not badge[0].hidden(),
                     "Confidence", "show the declared rating in the abstract")

    def us_observations(self):
        if not self.as_of:
            return
        end = self.as_of.astimezone(ZoneInfo("America/New_York")).date()
        start = global_rules.oas_first(end)
        for row in self.rows.values():
            if row.status == "missing":
                continue
            if row.metric in OAS | {"XA-MOVE"}:
                try:
                    day = date.fromisoformat(row.period)
                except ValueError:
                    day = None
                self.require(day and day.isoformat() == row.period and day <= end
                             and row.released and day <= row.released.astimezone(ZoneInfo("America/New_York")).date()
                             and (row.metric not in OAS or day >= start)
                             and row.unit == ("bp" if row.metric in OAS else "点") and row.number is not None,
                             "MarketPricing", f"{row.key}: check trading date, unit and three-year OAS window")
            if row.metric == "US-ISSUE" and row.node.get("data-role") in {"", "current", "history"}:
                self.require(re.fullmatch(r"\d{4}Q[1-4]", row.period) and row.unit == "十亿美元"
                             and row.node.get("data-series") == "NET-MARKETABLE-PRIVATE",
                             "Treasury", f"{row.key}: expected quarterly privately held net marketable borrowing")

    def survey_coverage(self, current):
        required = {k for k in SURVEY_METRICS & current.keys() if current[k].status != "missing"}
        for survey in self.rows.values():
            if survey.node.get("data-role") != "consensus" or survey.metric not in required:
                continue
            release = current[survey.metric]
            if survey.period != release.period:
                continue
            if survey.status == "missing":
                required.remove(survey.metric)
                continue
            first = self.rows.get(survey.node.get("data-for"))
            if not first or (survey.unit, survey.basis) != (release.unit, release.basis):
                continue
            final_hicp = (release.metric in {"EU-HICP", "EU-COREHICP"}
                          and release.node.get("data-vintage") == "final")
            if first is release or ((release.status == "revised" or final_hicp) and first.released and release.released
                                    and first.released < release.released):
                required.remove(survey.metric)
        for code in sorted(required):
            self.log("FAIL", "Consensus", f"{code} {current[code].period}: record the pre-release survey or why it is missing")

    def market_pricing(self):
        distributions = defaultdict(dict)
        declared_ranges = {}
        representatives = {}
        availability = {}
        ois_nodes = set()
        ny = ZoneInfo("America/New_York")
        snapshots = {}
        for r in self.rows.values():
            if r.metric not in {"US-FEDWATCH", "US-OIS"} or r.status == "missing" or not r.released:
                continue
            if not self.require(r.unit == "%" and r.number is not None and
                                r.node.get("data-role") in {"", "current", "history", "input"},
                                "MarketPricing", f"{r.key}: expected pricing in %, separate from surveys"):
                continue
            series = r.node.get("data-series").strip()
            if r.metric == "US-FEDWATCH":
                meeting = r.node.get("data-meeting")
                quote = timestamp(r.node.get("data-quoted"))
                historical = r.node.get("data-item") == "CME-HISTORICAL"
                if historical:
                    quote = timestamp(r.node.get("data-observed"))
                    if not self.require(r.node.get("data-role") == "history" and not r.node.get("data-provider")
                            and not r.node.get("data-quoted") and quote == r.released
                            and policy_rules.full_date(r.period) and r.period <= meeting
                            and r.period <= r.released.astimezone(ny).date().isoformat(),
                            "MarketPricing", "CME Historical must be dated history with observed upper bound"):
                        continue
                elif r.node.get("data-provider") == "futu" and not r.node.get("data-quoted"):
                    # An independently recorded live snapshot is an observation, not an exchange quote.
                    quote = timestamp(r.node.get("data-observed"))
                    self.require(quote == r.released and "观测" in r.basis, "MarketPricing",
                                 f"{r.key}: identify Futu observation time when no quote was supplied")
                if not self.require(quote and quote <= r.released, "MarketPricing",
                                    f"{r.key}: FedWatch needs its actual quote time"):
                    continue
                key = (("history", r.period) if historical else quote), meeting
                identity = r.node.get("data-provider"), r.node.get("data-evidence-sha256")
                self.require(snapshots.setdefault(key, identity) == identity, "MarketPricing",
                             "do not mix different FedWatch snapshots")
                bins = distributions[key]
                ranges = r.node.get("data-ranges").split()
                declared_ranges.setdefault(key, ranges)
                availability.setdefault(key, r.released)
                if r.node.get("data-role") in {"", "current"}:
                    representatives[key] = series
                self.require(timestamp(meeting + " 00:00 UTC") and (historical or
                             meeting >= quote.astimezone(ny).date().isoformat() == r.period)
                             and r.released == availability[key] and series in ranges and ranges == declared_ranges[key]
                             and series not in bins and 0 <= r.number <= 100,
                             "MarketPricing", f"{r.key}: check FedWatch meeting, target range and probability")
                bins[series] = r.number
            else:
                # An explicit forward tenor can be verified without inventing
                # calendar dates or assuming a meeting-to-meeting interval.
                start, end = r.node.get("data-start"), r.node.get("data-end")
                tenor = r.node.get("data-tenor")
                quoted = timestamp(r.node.get("data-quoted"))
                term = r.node.get("data-term")
                coarse = r.node.get("data-quote-precision") == "day"
                method = r.node.get("data-method")
                valid_day = (coarse and not quoted and method in {"quote","estimate","trade"}
                             and r.node.get("data-time-kind") and r.node.get("data-time-source")
                             and policy_rules.full_date(r.period)
                             and r.period <= r.released.astimezone(ny).date().isoformat())
                if not self.require(valid_day or not coarse and quoted and
                                    r.period == quoted.astimezone(ny).date().isoformat(),
                                    "MarketPricing", f"{r.key}: OIS needs matching quote date and timestamp or day evidence"):
                    continue
                day = date.fromisoformat(r.period)
                try:
                    if tenor:
                        interval = (not start and not end and not term and
                                    re.fullmatch(r"[1-9]\d*[DWMY]x[1-9]\d*[DWMY]", tenor))
                    elif term:
                        interval = not end and day < date.fromisoformat(start) and re.fullmatch(r"[1-9]\d*[DWMY]", term)
                    else:
                        interval = day < date.fromisoformat(start) < date.fromisoformat(end)
                    if start and r.node.get("data-role") in {"","current"} and self.as_of:
                        interval = interval and date.fromisoformat(start) > self.as_of.astimezone(ny).date()
                except ValueError:
                    interval = False
                if self.scope.get("mandate") or method:
                    self.require(method in {"trade","quote","estimate"} and
                                 (method!="estimate" or r.node.get("data-role")!="current" or
                                  "estimated" in self.scope.get("flags",[])),
                                 "MarketPricing", f"{r.key}: disclose OIS method and flag current estimates")
                node = (quoted or r.period, series.upper().removeprefix("USD-"), start, end, tenor, term, method)
                self.require(interval and node[1] == "SOFR" and node not in ois_nodes,
                             "MarketPricing", f"{r.key}: OIS needs a benchmark and forward dates or tenor")
                ois_nodes.add(node)
        if ois_nodes:
            self.require(any("data-ois-coverage" in n.attrs and not n.hidden()
                             and n.within(self.sections["audit-trail"]) and len(n.text().strip()) >= 8
                             for n in self.doc.nodes), "MarketPricing", "disclose OIS nodes and missing ranges")
        for (snapshot, meeting), bins in distributions.items():
            ranges = declared_ranges[snapshot, meeting]
            bounds = [re.fullmatch(r"(\d+)-(\d+)bp", name) for name in ranges]
            self.require(set(bins) == set(ranges) and len(bins) == len(ranges) and all(bounds)
                         and all(int(m[2]) - int(m[1]) == 25 for m in bounds)
                         and all(a[2] == b[1] for a, b in zip(bounds, bounds[1:])),
                         "MarketPricing", "FedWatch: incomplete or malformed source ranges")
            if (snapshot, meeting) in representatives and set(bins) == set(ranges):
                self.require(representatives[snapshot, meeting] == max(ranges, key=bins.get),
                             "MarketPricing", "FedWatch current row must be the modal range")
            rounding = sum(Decimal("0.5").scaleb(p.as_tuple().exponent) for p in bins.values())
            self.require(abs(sum(bins.values()) - 100) <= rounding, "MarketPricing",
                         f"FedWatch {snapshot} for {meeting}: probabilities must sum to 100% within rounding")

    def derivation(self, row, role):
        def check(ok, detail):
            return self.require(ok, "Derivation", f"{row.key}: {detail}")

        keys = row.node.get("data-inputs").split()
        sources = [self.rows.get(k) for k in keys]
        if not check(all(s and s.status != "missing" and s is not row and s.released and row.released
                         and s.released <= row.released for s in sources), "invalid or unavailable input"):
            return
        if role == "consensus":
            actual = self.rows.get(row.node.get("data-for"))
            if row.node.get("data-provider") and actual and actual.status != "missing":
                check(row.node.get("data-series") == actual.node.get("data-series"),
                      "provider consensus must match the actual series")
                if actual.node.get("data-provider") and actual.node.get("data-item") == "actual":
                    check(row.node.get("data-provider-id") == actual.node.get("data-provider-id"),
                          "provider survey must target the same calendar event type")
            if row.metric in cn_rules.SURVEYS and actual and actual.status != "missing":
                if row.node.get("data-series") and actual.node.get("data-series"):
                    check(row.node.get("data-series") == actual.node.get("data-series"),
                          "China survey series differs from actual")
                if row.node.get("data-survey-grade") == "B" and row.released and actual.released:
                    china = ZoneInfo("Asia/Shanghai")
                    if row.released.astimezone(china).date() == actual.released.astimezone(china).date():
                        check(row.node.get("data-exact") == actual.node.get("data-exact") == "true",
                              "same-day China grade B requires explicit publication times")
            if row.metric in jp_rules.SURVEYS and actual and actual.status != "missing":
                check(actual.node.get("data-series") == row.node.get("data-series")
                      and (row.metric != "JP-GDP" or actual.node.get("data-vintage") == "first"),
                      "Japan consensus requires a matching first release")
                if (row.released and actual.released and
                        row.released.astimezone(jp_rules.JST).date() == actual.released.astimezone(jp_rules.JST).date()):
                    check(actual.node.get("data-exact") == "true" and row.node.get("data-exact") == "true",
                          "same-day Japanese survey and release need exact publication times")
            if actual and row.metric in {"EU-HICP", "EU-COREHICP"} and actual.status != "missing":
                check(actual.status == "preliminary" and actual.node.get("data-vintage") == "flash",
                      "European inflation surveys must target the flash estimate")
            if actual and actual.status == "missing" and row.metric in SURVEY_METRICS:
                scheduled = timestamp(row.node.get("data-scheduled"))
                check(actual.node.get("data-role") in {"", "current"}
                      and (row.metric, row.period) == (actual.metric, actual.period)
                      and row.period not in EMPTY and row.number is not None
                      and scheduled and self.as_of and self.as_of < scheduled,
                      "pending survey needs a matching period and future release time")
                return
            check(actual and actual.node.get("data-role") in {"", "current", "history"}
                  and actual.status not in {"revised", "missing"} and actual.released and row.released
                  and row.released < actual.released and actual.number is not None and row.number is not None
                  and (actual.metric, actual.period, actual.unit, actual.basis) == (row.metric, row.period, row.unit, row.basis),
                  "consensus must precede a matching first release")
            return
        if role == "surprise":
            if check(len(sources) == 2, "surprise requires actual and consensus"):
                actual, survey = sources
                if row.metric in cn_rules.SURVEYS:
                    check(survey.node.get("data-survey-grade") in ("", "A"), "China surprise requires a grade A survey")
                if row.metric in jp_rules.SURVEYS:
                    check(survey.node.get("data-survey-grade") in ("", "A"),
                          "Japan surprise requires a grade A survey")
                check(survey.node.get("data-role") == "consensus" and survey.node.get("data-for") == actual.key
                      and (row.metric, row.period) == (actual.metric, actual.period)
                      and row.unit == ("百分点" if actual.unit == "%" else actual.unit)
                      and actual.number is not None and survey.number is not None
                      and row.number == actual.number - survey.number
                      and row.node.get("data-source") == "derived"
                      and row.released == actual.released, "invalid surprise")
            return
        if row.metric=="US-OIS-FWD":
            if __package__:
                from . import ois_curve
            else:
                import ois_curve
            ois_curve.validate_derived(row,sources,check)
            return
        if row.metric in jp_rules.calc.FORMULAS and row.node.get("data-source") == "derived":
            jp_rules.derived(row, sources, check)
            return
        if row.metric in cn_rules.CALCULATED and row.node.get("data-source") == "derived":
            cn_rules.derived(row, sources, check)
            return
        if row.metric == "US-ISSUE" and role == "input":
            self.issuance(row, sources, check)
            return
        if row.metric in {"US-REV1", "US-REV2", "XA-USDJPY"} and row.node.get("data-source") == "derived":
            if not check(len(sources) == 2 and all(
                    s.metric == row.metric and s.period == row.period and s.node.get("data-role") == "input"
                    and s.number is not None for s in sources) and row.released == max(s.released for s in sources),
                    "expected two matching raw inputs at latest release"):
                return
            a, b = sources
            labels = [s.node.get("data-series") for s in sources]
            if row.metric == "XA-USDJPY":
                if row.node.get("data-series") == "ECB-CROSS":
                    for s in sources:
                        links = [a for cell in s.node.children if isinstance(cell, Element)
                                 for a in self.doc.cell_links.get(cell, [])]
                        check(links and all(a.get("href").startswith("https://www.ecb.europa.eu/") for a in links),
                              "ECB cross requires ECB sources")
                check(labels == ["EURJPY", "EURUSD"] and a.number > 0 and b.number > 0
                      and (a.unit, b.unit, row.unit) == ("日元/欧元", "美元/欧元", "日元/美元")
                      and timestamp(a.node.get("data-quoted")) is not None
                      and timestamp(a.node.get("data-quoted")) == timestamp(b.node.get("data-quoted"))
                      and row.number == a.number / b.number, "expected matching FX fixings and cross rate")
            else:
                check(labels == ["REVISED", "PRIOR"] and a.unit == b.unit == row.unit
                      and a.released > b.released and row.number == a.number - b.number,
                      "expected revision from successive employment releases")
            return
        if row.metric in BASKETS:
            self.basket(row, role, sources, check)
            return
        if row.metric == "US-RETAIL":
            self.retail(row, role, sources, check)
            return
        if row.metric not in FORMULAS:
            return
        metrics, in_unit, out_unit, factor = FORMULAS[row.metric]
        if not check([s.metric for s in sources] == metrics and all(
                s.period == row.period and s.number is not None and (s.unit == in_unit or
                (row.metric == "US-NET" and s.metric == "US-RRP" and s.unit == "十亿美元"))
                and s.node.get("data-role") in {"", "current", "history", "input"} for s in sources),
                f"need matching period, ordered {' '.join(metrics)} in {in_unit}"):
            return
        if row.metric in policy_rules.SPREADS:
            check(all(s.node.get("data-series") == "RATE" for s in sources), "need same-day benchmark levels")
        if row.metric in eu_calculate.FORMULAS:
            check(row.node.get("data-source") == "derived" and row.released == max(s.released for s in sources),
                  "European spread must link both inputs at their latest availability")
            try:
                out = eu_calculate.calculate(row.metric, *(
                    dict(metric=s.metric, id=s.key, period=s.period, series=s.node.get("data-series"),
                         unit=s.unit, value=s.number, source_type=s.node.get("data-source")) for s in sources))
                check(row.unit == out["unit"] and row.number == Decimal(out["value"]), "incorrect European spread")
            except (ValueError, ArithmeticError) as exc:
                check(False, str(exc))
            return
        if row.metric in cn_calculate.FORMULAS:
            if row.metric in {"CN-PRICEGAP", "CN-MGAP", "CN-GDPGAP"}:
                check(all(not s.node.get("data-provider") or
                          s.node.get("data-series") == ("REAL-YOY" if s.metric == "CN-GDP" else "YOY")
                          for s in sources), "need comparable year-on-year inputs")
            check(all(s.metric not in cn_rules.RECOMPUTE or s.node.get("data-source") == "derived"
                      for s in sources), "China formula needs the recomputed components")
        if row.metric in {"XA-SPREAD", "XA-SLOPE", "US-NET"} | cn_calculate.FORMULAS.keys() | policy_rules.SPREADS.keys():
            check(row.node.get("data-source") == "derived" and row.released == max(s.released for s in sources),
                  "link the components and use their latest release time")
        if row.metric == "CN-OMO":
            check(all(s.number >= 0 for s in sources), "operation and maturity amounts must be nonnegative")
        if row.metric in DAILY:
            try:
                day = datetime.strptime(row.period, "%Y-%m-%d")
                check(day.strftime("%Y-%m-%d") == row.period, "use YYYY-MM-DD")
                if row.metric == "US-NET":
                    check(day.weekday() == 2, "net liquidity must use Wednesday levels")
                    check(all(s.node.get("data-series") == code for s, code in zip(sources, ["WALCL", "WDTGAL", "RRPONTSYD"])),
                          "expected Wednesday levels and daily ON RRP, normalized to millions")
            except ValueError:
                check(False, "full observation date required")
        elif row.metric == "CN-GDPGAP":
            check(re.fullmatch(r"\d{4}Q[1-4]", row.period), "same quarter required")
        else:
            check(re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", row.period), "same month required")
        if row.metric == "US-NET":
            try:
                result = us_calculate.net(row.period, *(s.number for s in sources), sources[2].unit)
            except ValueError as exc:
                check(False, str(exc))
                return
        else:
            result = (sources[0].number - sources[1].number) * factor
        check(row.unit == out_unit and row.number == result, f"expected {result} {out_unit}")

    @staticmethod
    def issuance(row, sources, check):
        """Keep gross auction inputs separate from the quarterly net figure."""
        series = row.node.get("data-series")
        if series not in {"TOTAL", "SOMA", "PUBLIC", "GROSS"} and row.node.get("data-source") != "derived":
            return  # Other descriptive Treasury inputs (plans, cash balances).
        group = row.node.get("data-type"), row.node.get("data-term")
        check(group[0] in {"Bills", "Notes", "Bonds", "TIPS", "FRN"} and group[1].strip()
              and row.unit == "美元" and row.number is not None and row.number >= 0,
              "expected auction type, term and nonnegative USD")
        identity = ("data-auction", "data-cusip")
        if series != "GROSS":
            sale, cusip = (row.node.get(k) for k in identity)
            check(policy_rules.full_date(sale) and policy_rules.full_date(row.period)
                  and sale <= row.period and re.fullmatch(r"[A-Z0-9]{9}", cusip),
                  "expected auction date, CUSIP and settlement date")
        if row.node.get("data-source") != "derived":
            check(series in {"TOTAL", "SOMA", "PUBLIC"} and not sources, "gross supply must be derived")
            return
        if not check(sources and row.released == max(s.released for s in sources)
                     and all(s.metric == row.metric and s.node.get("data-role") == "input"
                             and s.number is not None and s.unit == row.unit
                             and (s.node.get("data-type"), s.node.get("data-term")) == group for s in sources),
                     "expected matching auction inputs"):
            return
        if series == "PUBLIC":
            check([s.node.get("data-series") for s in sources] == ["TOTAL", "SOMA"]
                  and all(s.period == row.period and all(s.node.get(k) == row.node.get(k) for k in identity)
                          for s in sources) and row.number == sources[0].number - sources[1].number,
                  "expected same-auction total less SOMA")
        else:
            check(series == "GROSS" and re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", row.period)
                  and all(s.node.get("data-series") == "PUBLIC" and s.period[:7] == row.period for s in sources)
                  and len({tuple(s.node.get(k) for k in identity) for s in sources}) == len(sources)
                  and row.number == sum(s.number for s in sources), "expected unique monthly public allotments")

    @staticmethod
    def retail(row, role, sources, check):
        """Recompute the control group from the two monthly columns of one MARTS release."""
        if not check(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", row.period), "retail needs YYYY-MM"):
            return
        if role == "input":
            check(not sources and row.node.get("data-series") in RETAIL_COMPONENTS
                  and row.unit == "百万美元" and row.number is not None and row.number >= 0,
                  "retail needs a seasonally adjusted component in million USD")
            return
        try:
            previous = (date.fromisoformat(row.period + "-01") - timedelta(days=1)).isoformat()[:7]
        except (ValueError, OverflowError):
            check(False, "invalid retail month")
            return
        if not check(row.node.get("data-source") == "derived" and len(sources) == 10
                     and [s.node.get("data-series") for s in sources] == RETAIL_COMPONENTS * 2
                     and [s.period for s in sources] == [row.period] * 5 + [previous] * 5
                     and all(s.metric == row.metric and s.node.get("data-role") == "input"
                             and s.number is not None and s.released == row.released for s in sources),
                     "need ordered current and previous month inputs from one retail release"):
            return
        try:
            result = us_calculate.pct(*(us_calculate.control([s.number for s in sources[i:i+5]])
                                        for i in (0, 5)))
        except (ArithmeticError, ValueError) as exc:
            check(False, str(exc))
            return
        check(row.unit == "%" and row.number == result, f"expected retail control change {result}%")

    @staticmethod
    def basket(row, role, sources, check):
        units = BASKETS[row.metric]
        monthly = re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", row.period)
        quarterly = row.metric == "GL-CBASSETS" and re.fullmatch(r"\d{4}Q[1-4]", row.period)
        check(monthly or quarterly, "use YYYY-MM or, for central bank assets only, YYYYQn")
        if role == "input":
            check(not sources and row.node.get("data-source") != "derived"
                  and units.get(row.node.get("data-series")) == row.unit
                  and row.number is not None and row.number > 0, "invalid basket series, unit or level")
            return
        if not check(row.node.get("data-source") == "derived"
                     and [s.node.get("data-series") for s in sources] == list(units)
                     and all(s.metric == row.metric and s.period == row.period
                             and s.node.get("data-role") == "input" and s.number is not None and s.number > 0
                             for s in sources), "need ordered same-period basket inputs"):
            return
        check(row.released == max(s.released for s in sources), "use latest basket input release")
        values = [s.number for s in sources]
        total = sum(values) if row.metric == "GL-CBASSETS" else (
            values[0] + sum(level / fx for level, fx in zip(values[1:4], values[4:]))
        )
        try:
            rounded = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except InvalidOperation:
            check(False, "invalid basket magnitude")
            return
        check(row.unit == "十亿美元" and row.number == rounded, f"expected {rounded} 十亿美元")

    def structure(self):
        doc = self.doc
        for message in doc.errors:
            self.log("FAIL", "HTML", message)
        self.require(not any(policy_rules.has_app_id(n.get(key)) for n in doc.nodes
                             for key in ("href", "src") if key in n.attrs),
                     "Privacy", "application credential in report link")
        html = doc.by_tag["html"]
        viewport = [n for n in doc.by_tag["meta"] if n.get("name").lower() == "viewport"]
        self.require(doc.doctype and len(html) == 1 and html[0].get("lang").lower() == "zh-cn"
                     and len(doc.by_tag["body"]) == 1 and len(doc.by_tag["title"]) == 1
                     and doc.by_tag["title"][0].text()
                     and any(n.get("charset").lower() == "utf-8" for n in doc.by_tag["meta"])
                     and len(viewport) == 1 and {"width=device-width", "initial-scale=1.0"}.issubset(
                         re.sub(r"\s+", "", viewport[0].get("content").lower()).split(",")),
                     "HTML5Basics", "check HTML5, zh-CN, UTF-8, title, viewport width and initial scale")
        self.require(not doc.tokens, "Placeholders", repr(sorted(doc.tokens)[:5]))
        sections = [n for n in doc.nodes if "data-section" in n.attrs]
        if not self.require([n.get("data-section") for n in sections] == SECTIONS and all(
                n.ancestor("body") and not n.hidden() and not any(n.within(m) for m in sections)
                and not n.ancestor("template") for n in sections), "RequiredSections",
                "need visible, unique, non-nested abstract → report-body → audit-trail in body"):
            return False
        self.sections = dict(zip(SECTIONS, sections))
        self.require(any(n.tag == "footer" and "data-disclaimer" in n.attrs and "免责声明" in n.text()
                         and len(n.text()) >= 15 and not n.hidden() for n in doc.nodes),
                     "Disclaimer", "visible footer disclaimer required")
        for key, tag in CONTROLS.items():
            n = doc.ids.get(key)
            self.require(n and n.tag == tag, "Interactions", f"expected {tag}#{key}")
            if n and tag == "select":
                values = {o.get("value") if "value" in o.attrs else o.text()
                          for o in doc.by_tag["option"] if o.ancestor("select") is n}
                attr = "data-status" if key == "auditStatusFilter" else "data-economy"
                needed = {"all"} | {tr.get(attr) for tr in doc.by_tag["tr"] if "data-audit-row" in tr.attrs}
                self.require(needed <= values, "Interactions", f"{key} missing options {sorted(needed - values)}")
        runtime = doc.ids.get("report-runtime")
        script_text = runtime.raw().replace("\r\n", "\n").strip() if runtime else ""
        self.archived_runtime = report_record.digest(script_text.encode()) == ARCHIVED_RUNTIME
        before_runtime = set(doc.nodes[:doc.nodes.index(runtime)]) if runtime else set()
        dependencies = [n for n in doc.nodes if n.get("id") in CONTROLS or n.get("src") == CDN
                        or n.get("id") in {"report-chart-data", "report-scope"} or "data-audit-row" in n.attrs]
        self.require(runtime and runtime.tag == "script" and not runtime.get("src") and runtime.ancestor("body")
                     and runtime.get("type") in {"", "text/javascript", "application/javascript"}
                     and (script_text == (ROOT / "assets" / "report.js").read_text(encoding="utf-8").strip()
                          or (self.archived_runtime and report_record.has_record(doc)))
                     and before_runtime.issuperset(dependencies),
                     "Interactions", "inline assets/report.js at end of body after controls, data and ECharts")
        return True

    def research_references(self):
        """Check each cited publication, including those added by the author in STEP 3."""
        if __package__:
            from . import handoff_checks
        else:
            import handoff_checks

        doc, trail = self.doc, self.sections["audit-trail"]
        check = "PublicResearchRefs"
        blocks = [n for n in doc.nodes if "data-research-refs" in n.attrs]
        count, start = 0, self.fails
        for block in blocks:
            if not self.require(block.within(trail) and block.tag in {"div", "section", "ol", "ul"}
                                and not block.hidden() and not block.ancestor("template")
                                and not block.ancestor("table") and not any(t.within(block) for t in doc.by_tag["table"])
                                and not any(block.within(b) for b in blocks),
                                check, f"L{block.line}: use a visible appendix list separate from the ledger"):
                continue
            entries = [li for li in doc.by_tag["li"] if li.within(block)]
            empty = [n for n in doc.nodes if "data-research-empty" in n.attrs and n.within(block)]
            self.require(not (empty and entries), check, f"L{block.line}: remove the empty research notice")
            links = defaultdict(list)
            dates = defaultdict(list)
            for a in doc.by_tag["a"]:
                if a.within(block):
                    item = a.ancestor("li")
                    self.require(item in entries and not a.ancestor("template") and visible_text(a)
                                 and not handoff_checks.private_url(a.get("href")), check,
                                 f"L{a.line}: expected a visible title and public link without credentials")
                    links[item].append(a)
            for t in doc.by_tag["time"]:
                if t.within(block):
                    dates[t.ancestor("li")].append(t)
            for item in entries:
                if not self.require(not item.hidden() and not item.ancestor("template") and links[item]
                                    and len(dates[item]) == 1, check,
                                    f"L{item.line}: each publication needs a visible title link and one publication date"):
                    continue
                t = dates[item][0]
                try:
                    published = research_publication_iso(t.get("datetime"), self.as_of)
                    shown = research_publication_iso(visible_text(t), self.as_of)
                except ValueError as exc:
                    self.log("FAIL", check, f"L{t.line}: invalid research publication date ({exc})")
                    continue
                self.require(not t.ancestor("template") and published == shown, check,
                             f"L{t.line}: displayed publication date must match datetime")
                count += 1
        if self.fails == start:
            self.quality(count, check, f"{count} public research references")

    def quality_checks(self):
        doc = self.doc
        abstract, body = self.sections["abstract"], self.sections["report-body"]
        items = [n for n in doc.nodes if n.within(abstract) and (n.tag == "li" or "data-conclusion-item" in n.attrs)
                 and not n.ancestor("li") and n.text() and not n.hidden()]
        self.quality(3 <= len(items) <= 5, "AbstractConclusions", f"{len(items)} conclusions (target 3–5)")
        paragraphs = [n.text() for n in doc.by_tag["p"] if n.within(body) and n.text() and not n.hidden()
                      and not n.ancestor("table") and not n.ancestor("figure")]
        count = sum(len(re.sub(r"\s+", "", p)) for p in paragraphs)
        headings = sum(n.within(body) and not n.ancestor("figure") and not n.ancestor("table") and not n.hidden()
                       for n in doc.by_tag["h3"])
        self.quality(len(paragraphs) >= 10 and count >= 2500 and headings >= 2, "AnalyticalDepth",
                     f"{len(paragraphs)} paragraphs, {count} chars, {headings} subsections")
        if len(paragraphs) >= 6 and count >= 800:
            # Count readings joined to abbreviations (GDP5%, PMI50), but keep
            # the digits in single-letter labels such as M2 and Q1 out.
            num_pat = re.compile(
                r"(?:(?<![A-Za-z0-9_])|(?<=[A-Za-z]{2}))"
                r"[+−-]?\d+(?:,\d{3})*(?:\.\d+)?(?:%|bp|百分点|万|亿|美元|元|点)?"
            )
            para_stats = [(len(re.sub(r"\s+", "", p)), len(num_pat.findall(p))) for p in paragraphs]
            total_nums = sum(n for _, n in para_stats)
            density = total_nums * 100 / count
            short_stat_ratio = sum(length < 60 and n >= 2 for length, n in para_stats) / len(paragraphs)
            self.quality(density <= 4.5 and short_stat_ratio <= 0.4, "ProseDataDensity",
                         f"{density:.2f} numbers/100 chars, short-stat paragraphs {short_stat_ratio:.0%}")
        self.research_references()
        icons = doc.by_tag["svg"]
        self.quality(icons and all(i.get("data-icon-source") == "kubai" for i in icons),
                     "InlineIcons", f"{len(icons)} inline SVGs, check Kubai source")
        self.quality(any(re.search(r"@media\s+print\b", n.raw(), re.I) for n in doc.by_tag["style"]),
                     "PrintStyles", "check @media print")

    def point(self, point, kind, location, axis_period=None):
        """Every numeric observation must match exactly one audit cell, including scale."""
        if not self.require(isinstance(point, dict), "ChartPoint", f"{location}: expected an object"):
            return
        values = [None] if point.get("value") is None else as_list(point["value"])
        if kind == "heatmap":
            if not self.require(len(values) == 3, "ChartPoint", f"{location}: need [column,row,value]"):
                return
            values = values[2:]
        refs, periods, units = (as_list(point.get(k)) for k in ("audit", "period", "unit"))
        if not self.require(values and len(values) == len(refs) == len(periods) == len(units),
                            "ChartPoint", f"{location}: value/audit/period/unit dimensions differ"):
            return
        for value, ref, period, unit in zip(values, refs, periods, units):
            row = self.rows.get(ref) if isinstance(ref, str) else None
            axis = point.get("horizon")
            ok = (row and period == row.period and (axis_period is None or axis_period in (axis, period))
                  and ("horizon" not in point or axis and axis == row.node.get("data-horizon"))
                  and ((row.status == "missing" and value is None and "value" in point)
                       or (row.status != "missing" and isinstance(value, Decimal) and value == row.number and unit == row.unit)))
            self.require(ok, "ChartPoint", f"{location}: {ref!r} unknown or mismatched value, period or unit")
            if row and (row.metric in policy_rules.PATHS or row.metric in policy_rules.DISTS or row.metric in policy_rules.MPT or row.metric == "US-DOTS"):
                self.require(point.get("horizon") == row.node.get("data-horizon") and point.get("horizon"),
                             "ChartPoint", f"{location}: wrong forecast horizon")
            if row and row.metric in policy_rules.EVENTS:
                self.require(point.get("window") == row.node.get("data-window"), "ChartPoint", f"{location}: wrong event window")
            if row and row.metric in policy_rules.DISTS:
                self.require(point.get("bucket") == row.node.get("data-bin"), "ChartPoint", f"{location}: wrong probability bin")
        if "children" in point:
            if self.require(isinstance(point["children"], list), "ChartPoint", f"{location}: invalid children"):
                for child in point["children"]:
                    self.point(child, kind, location)

    def series(self, option, cid):
        for i, series in enumerate(as_list(option.get("series"))):
            pos = f"{cid}.series[{i}]"
            if not self.require(isinstance(series, dict) and isinstance(series.get("type"), str)
                                and series["type"] in CHART_TYPES, "ChartSeries", f"{pos}: invalid type"):
                continue
            kind = series["type"]
            data = series.get("links" if kind == "sankey" else "data")
            if not self.require(isinstance(data, list) and data, "ChartSeries", f"{pos}: empty data"):
                continue
            self.require("encode" not in series and "dataset" not in option and "renderItem" not in series
                         and not series.get("connectNulls")
                         and not isinstance(series.get("symbolSize"), str), "ChartSeries",
                         f"{pos}: use direct data and JSON-native settings")
            if kind == "sankey":
                nodes = series.get("data", series.get("nodes", []))
                self.require(isinstance(nodes, list) and nodes and all(isinstance(n, dict) and n.get("name")
                             and "value" not in n for n in nodes), "ChartSeries", f"{pos}: invalid nodes")
            labels = None
            if kind in {"line", "bar", "boxplot"}:
                for dim in ("xAxis", "yAxis"):
                    axes = as_list(option.get(dim))
                    index = series.get(dim + "Index", 0)
                    if not self.require(isinstance(index, (int, Decimal)) and 0 <= index < len(axes)
                                        and index == int(index) and isinstance(axes[int(index)], dict),
                                        "ChartSeries", f"{pos}: missing {dim}"):
                        continue
                    axis = axes[int(index)]
                    if axis.get("type") == "category" or "data" in axis:
                        categories = axis.get("data")
                        if self.require(isinstance(categories, list) and len(categories) == len(data),
                                        "ChartSeries", f"{pos}: category count mismatch"):
                            if any(isinstance(v, str) and re.match(r"^\d{4}(?:$|[-Q年])", v) for v in categories):
                                labels = categories
            for j, point in enumerate(data):
                self.point(point, kind, f"{pos}.data[{j}]", labels[j] if labels else None)
                if kind == "heatmap" and isinstance(point, dict) and "bucket" in point:
                    coords = point.get("value")
                    axes = as_list(option.get("xAxis"))
                    categories = axes[0].get("data") if axes and isinstance(axes[0], dict) else None
                    self.require(isinstance(coords, list) and len(coords) == 3 and isinstance(categories, list)
                                 and isinstance(coords[0], Decimal) and 0 <= coords[0] < len(categories)
                                 and coords[0] == int(coords[0]) and categories[int(coords[0])] == point["bucket"],
                                 "ChartPoint", f"{pos}: heatmap column must match probability bin")
            self.require(any(isinstance(p, dict) and p.get("value") is not None for p in data),
                         "ChartSeries", f"{pos}: no observations")

    def check_footnotes(self, charts):
        abstract, body = self.sections["abstract"], self.sections["report-body"]
        # report.js reveals only these containers on a chart/CDN failure. Their
        # descendants may still have permanent hidden attributes of their own.
        reveal = {"fallback-" + s["id"] for s in charts if isinstance(s, dict) and isinstance(s.get("id"), str)}
        broken, links = set(), set()
        for a in self.doc.by_tag["a"]:
            href = re.sub(r"[\r\n\t]", "", a.get("href")).strip()
            if not href.startswith("#audit-") or a.ancestor("template") or a.hidden(reveal=reveal):
                continue
            if href[7:] not in self.rows:
                broken.add(href[7:])
            if a.within(abstract) or a.within(body):
                links.add(href)
        self.require(not broken, "BrokenAuditLinks", f"unresolved: {sorted(broken)}")
        if legacy_report.marked(self.doc):
            return
        tokens = set()
        for section in (abstract, body):
            tokens.update(footnote_tokens(visible_text(section, reveal=reveal), self.rows))
        for spec in charts:
            if isinstance(spec, dict) and isinstance(spec.get("option"), dict):
                for text in chart_caption_text(spec["option"]):
                    tokens.update(footnote_tokens(text, self.rows))
        self.require(not links and not tokens, "NoBodyFootnotes",
                     f"remove data footnotes from abstract/report-body: links={sorted(links)[:5]}, tokens={sorted(tokens)[:5]}")

    def charts(self):
        doc = self.doc
        body = self.sections["report-body"]
        payload = self.payload("report-chart-data")
        charts = payload.get("charts")
        if not self.require(isinstance(charts, list), "ChartDataJSON", "expected charts array"):
            return
        self.check_footnotes(charts)
        containers = [n for n in doc.nodes if "data-chart" in n.attrs]
        libraries = [n for n in doc.by_tag["script"] if n.get("src")]
        if not charts:
            reason = payload.get("noChartReason")
            numeric_count = sum(r.number is not None and r.status != "missing" for r in self.rows.values())
            self.require(not containers and not libraries and isinstance(reason, str) and len(reason.strip()) >= 6
                         and any(n.within(body) and "data-no-chart" in n.attrs and reason in n.text()
                                 and not n.hidden() for n in doc.nodes)
                         and self.scope.get("confidence") == "低"
                         and (numeric_count < 2 or payload.get("notComparable") is True),
                         "ChartDataJSON", "no-chart mode requires insufficient numeric evidence, visible reason and low confidence")
            if numeric_count >= 2 and payload.get("notComparable") is True:
                self.log("WARN", "ChartDataJSON", "review stated reason for excluding incomparable observations")
            return
        self.require(len(libraries) == 1 and libraries[0].get("src") == CDN
                     and libraries[0].get("type") in {"", "text/javascript", "application/javascript"}
                     and not {"async", "defer", "nomodule"}.intersection(libraries[0].attrs),
                     "EChartsCDN", f"expected exactly one synchronous {CDN}")
        start = self.fails
        seen, panels = set(), defaultdict(list)
        for index, spec in enumerate(charts):
            if not self.require(isinstance(spec, dict) and all(isinstance(spec.get(k), str) and spec[k].strip()
                                for k in ["id", "title", "fallbackSummary"]) and IDENT.fullmatch(spec["id"])
                                and ("group" not in spec or isinstance(spec["group"], str) and spec["group"].strip()),
                                "ChartDataJSON", f"charts[{index}] invalid id, title, group or fallbackSummary"):
                continue
            cid = spec["id"]
            canvas, fallback = doc.ids.get(cid), doc.ids.get("fallback-" + cid)
            fig = canvas.ancestor("figure") if canvas else None
            if not self.require(cid not in seen and canvas in containers and fig and fig.within(body)
                                and not canvas.hidden() and fallback and fallback.ancestor("figure") is fig
                                and not fallback.within(canvas) and "hidden" in fallback.attrs
                                and fallback.text() == " ".join(spec["fallbackSummary"].split()),
                                "ChartDataJSON", f"{cid}: duplicate or missing figure, canvas or fallback"):
                continue
            seen.add(cid)
            option = spec.get("option")
            if not self.require(isinstance(option, dict) and option.get("series")
                                and not any(k in option for k in ("baseOption", "options", "media", "dataset")),
                                "ChartDataJSON", f"{cid}: direct series required"):
                continue
            self.series(option, cid)
            panels[fig].append(classify_chart_archetype(option))
        self.require(len(containers) == len(seen), "ChartDataJSON", "unbound chart containers")
        if self.fails == start:
            self.log("PASS", "ChartDataJSON", f"{len(charts)} bound charts in {len(panels)} figures")
        signatures = []
        for fig in doc.by_tag["figure"]:
            if fig in panels:
                parts = panels[fig]
                signatures.append(parts[0] if len(parts) == 1 else (
                    "small-multiples:" + ",".join(sorted({p[0] for p in parts})), False))
        distinct = len({sig for sig, _ in signatures})
        adjacent = any(a == b and a[1] for a, b in zip(signatures, signatures[1:]))
        self.quality(distinct >= min(3, len(signatures)) and not adjacent, "ChartDiversity",
                     f"{distinct} types over {len(signatures)} figures, adjacent repeats={adjacent}")

    def inspect(self):
        if self.structure():
            self.scope = self.payload("report-scope")
            self.as_of = timestamp(self.scope.get("asOf"))
            self.audit()
            self.coverage()
            self.charts()
            if "mandate" in self.scope and not self.fails:
                if __package__:
                    from . import report_claims
                else:
                    import report_claims
                report_claims.audit(self,self.payload("report-chart-data").get("charts",[]))
            self.quality_checks()


CONTROLS = dict(auditEconomyFilter="select", auditStatusFilter="select", auditSearchInput="input",
                auditResetBtn="button", auditVisibleCount="output", printReportBtn="button")
CHART_TYPES = set("bar line scatter heatmap radar sankey treemap boxplot pie".split())


def as_list(value):
    return value if isinstance(value, list) else ([] if value is None else [value])


def classify_chart_archetype(option):
    series = [s for s in as_list(option.get("series")) if isinstance(s, dict)]
    types = sorted({str(s.get("type", "unknown")) for s in series})
    modifiers = []
    axes = as_list(option.get("yAxis"))
    if len(as_list(option.get("grid"))) > 1:
        modifiers.append("multi-grid")
    elif len(axes) > 1:
        modifiers.append("dual-axis")
    if any(isinstance(a, dict) and a.get("type") == "category" for a in axes):
        modifiers.append("horizontal")
    if any(s.get("stack") for s in series):
        modifiers.append("stacked")
    if any("areaStyle" in s for s in series):
        modifiers.append("area")
    return "+".join(types + modifiers), len(types) == 1 and not modifiers


def parse_html(raw: bytes):
    doc = MacroReportParser()
    doc.feed(raw.decode("utf-8"))
    doc.close()
    return doc


def inspect_html(raw: bytes):
    doc = parse_html(raw)
    validation = Validation(doc)
    validation.inspect()
    return validation


def validate_report(html_path: Path) -> int:
    try:
        raw = html_path.read_bytes()
        v = inspect_html(raw)
        if not v.fails:
            if report_record.has_record(v.doc):
                try:
                    record = report_record.read_record(raw, v)
                    mode = "legacy, read-only" if record.legacy else "bound"
                    print(f"[INFO] ReportRecord: task={record.task} lock={record.lock} ({mode})")
                except ValueError as exc:
                    v.log("FAIL", "ReportRecord", str(exc))
            else:
                print("[INFO] Unbound HTML: static checks only")
        print(f"Summary: {v.fails} FAIL, {v.warns} WARN")
        return int(v.fails > 0)
    except (OSError, ValueError, ArithmeticError, RecursionError, KeyError, TypeError) as exc:
        print(f"[FAIL] ReportRead: {exc}")
        return 1


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path, nargs="?")
    cli.add_argument("--catalog", action="store_true")
    args = cli.parse_args()
    if args.catalog:
        if args.report:
            cli.error("--catalog must be used alone")
        for code, title in read_catalogue().items():
            if code in US_CONTEXT:
                title += f"〔美国常规研报 · {US_CONTEXT[code]}〕"
            if code in cn_rules.TOPIC_ONLY:
                title += "〔仅限显式专题〕"
            if code in cn_rules.CONTEXT:
                title += f"〔中国常规研报 · {cn_rules.CONTEXT[code]}〕"
            if code in jp_rules.CONTEXT:
                title += f"〔日本常规研报 · {jp_rules.CONTEXT[code]}〕"
            if code in global_rules.CONTEXT:
                title += f"〔全球研报 · {global_rules.CONTEXT[code]}〕"
            if code in SURVEY_METRICS:
                title += "〔附公布前一致预期〕"
            if code in PUBLIC_OPTIONAL:
                title += "〔仅查公开来源，查无当期值时说明并剔除〕"
            print(code, ECONOMIES[code.split("-")[0]], title, sep="\t")
        return 0
    if not args.report:
        cli.error("expected report path")
    return validate_report(args.report)


if __name__ == "__main__":
    raise SystemExit(main())
