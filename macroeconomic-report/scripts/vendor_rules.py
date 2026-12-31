"""Private research grant for specific, identified observations. No CLI or network access here."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


FUTU = "https://webapi.futunn.com/api/v1.0/quote/"
FUYAO = "https://fuyao.aicubes.cn/api/"
DETAIL = "https://news.futunn.com/new-calendar/detail?show_bottom_bar=1&indicatorId="
WATCH = FUTU + "macro/fed-watch/target-rate"
DOTS = FUTU + "macro/fed-watch/dot-plot"
INDEX = FUYAO + "a-share-index/prices/historical?thscode=000300.SH"
BASIS = FUYAO + "futures/basis/historical?thscode="
SH = ZoneInfo("Asia/Shanghai")
NY = ZoneInfo("America/New_York")
# symbol, ledger series, Chinese name, local zone, earliest regular closing time
MARKETS = {
    "XA-SP500": ("US..SPX", "SP500", "标普500指数", NY, "16:00"),
    "XA-NASDAQ": ("US..IXIC", "NASDAQCOM", "纳斯达克综合指数", NY, "16:00"),
    "XA-VIX": ("US..VIX", "VIXCLS", "标普500波动率指数", NY, "16:15"),
    "XA-HSI": ("HK.800000", "HSI", "恒生指数", ZoneInfo("Asia/Hong_Kong"), "16:08"),
    "XA-NIKKEI": ("JP..N225", "NK225", "日经225", ZoneInfo("Asia/Tokyo"), "15:30"),
    "XA-CSI300": ("000300.SH", "000300", "沪深300", SH, "15:00"),
}
# CLI history returns a fraction for PERCENT. Calendar values are already in percentage points.
# Deliberately exclude Japan's ambiguous benchmark rate, core CPI and GDP YoY.
HISTORY = {
    "1003000006": ("US-NFP", "SA-CHANGE", "千人", "M", "0.001"),
    "1003000007": ("US-UR", "U3-SA", "%", "M", "100"),
    "1003000008": ("US-IC", "INITIAL-SA", "人", "W", "1"),
    "1003000013": ("US-FFHIGH", "UPPER", "%", "D", "100"),
    "1003000017": ("US-WALCL", "WALCL", "百万美元", "D", "0.000001"),
    "1003000026": ("US-EFFR", "RATE", "%", "D", "100"),
    "1003000036": ("CN-CPI", "YOY", "%", "M", "100"),
    "1003000038": ("CN-GDP", "REAL-YOY", "%", "Q", "100"),
    "1003000041": ("CN-RETAIL", "NOMINAL-YOY", "%", "M", "100"),
    "1003000042": ("CN-PMI", "MFG-PMI", "点", "M", "1"),
    "1003000043": ("CN-PPI", "YOY", "%", "M", "100"),
    "1003000044": ("CN-M2", "YOY", "%", "M", "100"),
    "1003000051": ("CN-LPR1", "LPR1", "%", "M", "100"),
    "1003000053": ("CN-UR", "UR", "%", "M", "100"),
}
SUPPLEMENT = {
    "US-FFLOW", "US-FFHIGH", "US-WALCL", "US-IORB", "US-EFFR", "US-DOTS",
    "US-DEFICIT", "US-STARTS", "US-EXISTING", "US-NEWHOME", "US-PERMITS", "US-HPI",
    "EU-IP", "EU-RETAIL", "JP-CORE", "JP-CAPEX", "JP-WAGE", "JP-LEAD", "JP-COINC",
    "JP-WATCH", "GL-KREXPORT", "GL-TWORDERS",
}
INPUT_ONLY = {"130", "131", "132", "133", "134", "106", "107", "108", "109", "110",
              "328", "322", "552"}
EFFECTIVE = {"US-IORB", "EU-DFR", "EU-MRO"}
NEWS = {
    "US-GDPNOW": "GDPNow", "GL-BDI": "波罗的海干散货", "GL-SCFI": "SCFI",
    "GL-KR10": "韩国前10日出口", "GL-KR20": "韩国前20日出口", "GL-KRCHIP": "韩国半导体出口",
    "GL-INDIA": "印度GDP", "GL-TARIFF": "关税", "GL-PMI": "全球制造业PMI",
}


@dataclass(frozen=True)
class Indicator:
    id: str
    metric: str
    series: str
    unit: str
    frequency: str
    vintage: str
    factor: str
    survey: str
    country: str
    title: str
    verified_label: str
    verified_event: str


def _calendar():
    path = Path(__file__).resolve().parents[1]/"references/futu-calendar.tsv"
    with path.open(encoding="utf-8") as f:
        entries = [Indicator(**row) for row in csv.DictReader(f, delimiter="\t")]
    result = {i.id: i for i in entries}
    if len(result) != len(entries) or result.keys() & HISTORY.keys():
        raise ValueError("duplicate vendor ID")
    return result


CALENDAR = _calendar()
MACRO = {i.metric for i in CALENDAR.values()} | {i[0] for i in HISTORY.values()} | {"US-FEDWATCH", "US-DOTS"}
GRANTS = MACRO | MARKETS.keys() | {"XA-IRON"}


def calendar_url(key, event):
    return f"{DETAIL}{key}&event_time={event}"


def history_url(key):
    return FUTU + "macro/indicator-history?indicator_id=" + key


def close_floor(metric, day, session):
    if session == "MORNING":
        return {"XA-HSI": "12:08", "XA-SP500": "13:00", "XA-NASDAQ": "13:00",
                "XA-VIX": "13:15"}[metric]
    if metric == "XA-NIKKEI" and day < date(2024, 11, 5):
        return "15:00"
    return MARKETS[metric][4]


def market_url(metric):
    return INDEX if metric == "XA-CSI300" else FUTU + MARKETS[metric][0] + "/history-kline"


def iron_url(contract):
    return BASIS + contract.upper() + ".DCE&spot_indicator_id=2911136"


def decimal(raw):
    if not re.fullmatch(r"[+-]?\d{1,18}(?:\.\d{1,12})?", str(raw)):
        raise ValueError("invalid numeric field")
    return Decimal(str(raw))


def number(raw, factor="1"):
    return format(decimal(raw) * Decimal(factor), "f")


def calendar_key(url):
    match = re.fullmatch(re.escape(DETAIL) + r"(\d+)&event_time=(\d{10})", url)
    if not match or match[1] not in CALENDAR:
        raise ValueError("unknown calendar identity")
    return match[1], int(match[2])


def reserved(url):
    # Public news articles are independent sources. API endpoints must always carry the grant.
    try:
        u = urlsplit(url)
        return (u.hostname or "").rstrip(".") in {"webapi.futunn.com", "fuyao.aicubes.cn"}
    except ValueError:
        return False


def period_ok(metric, freq, period, at, role):
    """Check shapes and implausible windows, never infer a missing month from an announcement."""
    area = {"US": NY, "EU": ZoneInfo("Europe/Brussels"), "UK": ZoneInfo("Europe/London"),
            "JP": ZoneInfo("Asia/Tokyo")}.get(metric.split("-")[0], SH)
    d = at.astimezone(area).date()
    if freq == "Q":
        if not re.fullmatch(r"\d{4}Q[1-4]", period):
            return False
        lag = 4*(d.year-int(period[:4])) + (d.month+2)//3 - int(period[-1])
        return 0 <= lag <= 2
    if freq == "M":
        if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", period):
            return False
        lag = 12*(d.year-int(period[:4])) + d.month - int(period[-2:])
        return 0 <= lag <= 6
    ref = date.fromisoformat(period)
    if str(ref) != period:
        return False
    if freq == "W":
        return ref.weekday() == 5 and 0 < (d-ref).days <= 35
    if metric in EFFECTIVE:
        return 0 <= (ref-d).days <= 21
    if metric == "US-WALCL" and ref.weekday() != 2:
        return False
    if metric in {"JP-RATE", "UK-BANK"}:
        return d == ref
    return 0 <= (d-ref).days <= 21


def check_row(node, urls, metric, role, period, value, unit, released, retrieved, as_of, personal, timestamp):
    """Strict alternatives to publisher URL rules. Use the public detail URL or credential-free API path."""
    def field(k):
        return node.get("data-"+k)
    try:
        key, provider = field("provider-id"), field("provider")
        series = field("series")
        if (not personal or metric not in GRANTS or len(urls) != 1 or not released or not as_of
                or role not in {"current", "input", "history", "consensus"}
                or not retrieved or value is None or not value.is_finite() or field("access") != "personal-authorized"
                or field("source") != "secondary" or not re.fullmatch(r"[0-9a-f]{64}", field("evidence-sha256"))
                or provider != ("fuyao" if metric in {"XA-CSI300", "XA-IRON"} else "futu")):
            return False
        url, raw = urls[0], decimal(field("provider-value"))
        if metric in MARKETS:
            symbol, expected, _, zone, _ = MARKETS[metric]
            day = date.fromisoformat(period)
            if field("session") not in {"", "WHOLE", "MORNING", "AFTERNOON"}:
                return False
            clock = close_floor(metric, day, field("session"))
            quote = timestamp(field("quoted"))
            if quote and quote.astimezone(zone).strftime("%H:%M") < clock:
                return False
            return (role != "consensus" and url == market_url(metric) and key == symbol and series == expected
                    and unit == "点" and raw == value > 0 and day.weekday() < 5
                    and released.astimezone(zone).strftime("%Y-%m-%d %H:%M") >= period+" "+clock)
        if metric == "XA-IRON":
            return (url == iron_url(field("contract")) and key == field("contract").upper()+".DCE"
                    and role != "consensus" and raw == value > 0 and value % Decimal("0.5") == 0
                    and field("item") == "settle_price"
                    and released.astimezone(SH).strftime("%Y-%m-%d %H:%M") >= period+" 15:00")
        if metric == "US-FEDWATCH":
            return (url == WATCH and key == "target-rate" and raw == value and unit == "%"
                    and field("complete") == "true" and role in {"current", "history", "input"})
        if metric == "US-DOTS":
            return (url == DOTS and key == "dot-plot" and series == "COUNT" and raw == value
                    and role in {"input", "history"} and unit == "人")
        if key == "1003000013" and role != "input":
            return False  # daily upper-bound level does not identify a policy decision
        if key in HISTORY:
            dt = released
            m, s, u, freq, factor = HISTORY[key]
            if url != history_url(key) or role == "consensus" or field("item") != "value":
                return False
        else:
            spec = CALENDAR[key]
            m, s, u, freq, factor = spec.metric, spec.series, spec.unit, spec.frequency, spec.factor
            found, event = calendar_key(url)
            dt = datetime.fromtimestamp(event, timezone.utc)
            if found != key or (key in INPUT_ONLY and role != "input"):
                return False
            if role == "consensus":
                snap = timestamp(field("observed"))
                if (spec.survey != "yes" or not snap or snap > retrieved or snap != released or snap >= dt
                        or timestamp(field("scheduled")) != dt or field("item") != "consensus"):
                    return False
            else:
                if dt > released or field("item") != "actual":
                    return False
                if spec.vintage != "-":
                    initial = spec.vintage in {"first", "flash", "provisional", "preliminary"}
                    if (field("vintage") != spec.vintage or initial != (field("status") == "preliminary")
                            or spec.vintage in {"second", "revised"} and field("status") != "revised"):
                        return False
                if metric in EFFECTIVE and field("effective") != period:
                    return False
        if (metric, series, unit, value) != (m, s, u, raw * Decimal(factor)):
            return False
        if metric == "CN-M1" and period >= "2025-01" and field("basis") != "M1-2025":
            return False
        return period_ok(m, freq, period, dt, role)
    except (ValueError, KeyError, TypeError, ArithmeticError, OSError, OverflowError):
        return False

