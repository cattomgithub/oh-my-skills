"""Private research source boundaries shared by GL/XA collectors and ledger checks."""
from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from .cn_markets import PRESS
else:
    from cn_markets import PRESS


GL_SERIES = {"GL-BDI": "BDI", "GL-SCFI": "SCFI", "GL-PMI": "JPM-GLOBAL-MFG"}
XA_SERIES = {
    "XA-SP500": ("SP500", "点"), "XA-NASDAQ": ("NASDAQCOM", "点"), "XA-VIX": ("VIXCLS", "点"),
    "XA-CSI300": ("000300", "点"), "XA-HSI": ("HSI", "点"),
    "XA-GOLD": ("LBMA-GOLD-PM-USD", "美元/金衡盎司"), "XA-SILVER": ("LBMA-SILVER-USD", "美元/金衡盎司"),
    "XA-COPPER": ("LME-CU-CASH", "美元/公吨"),
}
PERSONAL_GRANTS = GL_SERIES.keys() | XA_SERIES.keys()
FRED = {m: XA_SERIES[m][0] for m in ("XA-SP500", "XA-NASDAQ", "XA-VIX")}
FRED.update({"XA-IGOAS": "BAMLC0A0CM", "XA-HYOAS": "BAMLH0A0HYM2"})
GL_ZONES = {"GL-PMI": "Europe/London", "GL-SCFI": "Asia/Shanghai", "GL-BDI": "Europe/London"}


def oas_first(end):
    """First permitted New York observation in the open-left, three-year window."""
    try:
        anniversary = end.replace(year=end.year - 3)
    except ValueError:
        anniversary = end.replace(year=end.year - 3, day=28)
    return anniversary + timedelta(days=1)


def source_ok(metric, source, url):
    """A report grant is specific to one indicator and a public route."""
    part = urlsplit(url)
    if part.scheme != "https" or part.port not in (None, 443) or part.username is not None:
        return False
    host = (part.hostname or "").lower().rstrip(".")
    path = part.path.rstrip("/")
    query = parse_qs(part.query)
    secondary = source == "secondary"
    if metric == "GL-BDI":
        return (secondary and bool(path) and host != "balticexchange.com"
                and not host.endswith(".balticexchange.com"))
    if metric == "GL-PMI":
        return not secondary and bool(PRESS.fullmatch(url.split("#", 1)[0]))
    if metric == "GL-SCFI":
        return (not secondary and host in {"www.sse.net.cn", "sse.net.cn"}
                and ((path == "/index/singleIndex" and query.get("indexType") == ["scfi"])
                     or path == "/index/scfilist"))
    if host == "fred.stlouisfed.org" and metric in FRED:
        series = FRED[metric]
        return secondary and (path == "/series/" + series or
                              path == "/graph/fredgraph.csv" and query.get("id") == [series])
    if metric == "XA-SP500":
        return not secondary and host == "www.spglobal.com" and path.endswith("/indices/equity/sp-500")
    if metric == "XA-NASDAQ":
        return not secondary and host == "indexes.nasdaqomx.com" and path in ("/Index/History/COMP", "/Index/Overview/COMP")
    if metric == "XA-VIX":
        return not secondary and ((host == "www.cboe.com" and path.endswith("/vix/vix-historical-data"))
            or (host in {"cdn.cboe.com", "cdn-api.cboe.com"} and path.endswith("/daily_prices/VIX_History.csv")))
    if metric == "XA-CSI300":
        return (not secondary and host == "www.csindex.com.cn"
                and (part.fragment == "/indices/family/detail?indexCode=000300" or path.endswith("/index-detail/000300")))
    if metric == "XA-HSI":
        return (not secondary and host == "www.hsi.com.hk"
                and (query.get("seriesCode") == ["hsi"] or path.endswith("/all-indexes/hsi")))
    if metric == "XA-COPPER":
        if secondary:
            return (host == "www.westmetall.com" and path == "/en/markdaten.php"
                    and query.get("field") == ["LME_Cu_cash"] and query.get("action") == ["table"])
        return host == "www.lme.com" and path.lower().endswith("/lme-official-prices")
    if metric in {"XA-GOLD", "XA-SILVER"}:
        if secondary:
            return ((host in {"goldsilver.com", "www.goldsilver.com"} and path == "/price-charts/historical-london-fix")
                    or metric == "XA-GOLD" and host == "www.gold.org" and path == "/goldhub/data/gold-prices")
        return host == "www.lbma.org.uk" and path == "/prices-and-data/lbma-precious-metal-prices"
    return False


def check_access(metric, access, source, urls, series, unit, value, period, agency, released, check):
    """Public manual XA references remain valid. Private automation requires the matching grant."""
    if metric not in GL_SERIES and access != "personal-authorized":
        return
    check(access == "personal-authorized" and all(source_ok(metric, source, u) for u in urls),
          "global/market source and personal authorization must match")
    if metric in GL_SERIES:
        month = metric == "GL-PMI"
        try:
            when = date.fromisoformat(period + "-01" if month else period)
            valid = when.isoformat()[:len(period)] == period and len(period) == (7 if month else 10)
        except ValueError:
            valid = False
        check(valid and released and when <= released.astimezone(ZoneInfo(GL_ZONES[metric])).date()
              and series == GL_SERIES[metric] and unit == "点" and value is not None
              and (0 <= value <= 100 if month else value > 0), "check global benchmark, unit and observation period")
        if metric == "GL-BDI":
            check(not re.fullmatch(r"(?i)unknown|secondary|未披露|未知|二手来源|转引", agency.strip()),
                  "name the BDI secondary publisher")
    else:
        check((series, unit) == XA_SERIES[metric] and value is not None and value > 0,
              "expected the authorized benchmark and exact unit")
