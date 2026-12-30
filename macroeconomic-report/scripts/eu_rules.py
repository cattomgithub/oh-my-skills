"""European source boundaries and units shared by the readers and the report audit."""
from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import urlsplit

if __package__:
    from .cn_markets import PRESS
    from .eu_calculate import BONDS
else:
    from cn_markets import PRESS
    from eu_calculate import BONDS


PMI = {"EU-PMIMFG": "MFG-PMI", "EU-PMISVC": "SVC-ACTIVITY"}
LICENSED_ORIGINALS = set(PMI) | {"EU-TTF"}
SURVEYS = {"EU-GDP", "EU-HICP", "EU-COREHICP", "UK-BANK"}
MARKET_ZONES = {"EU-TTF": "Europe/Amsterdam", "EU-IT10": "Europe/Rome",
                "EU-DE10": "Europe/Berlin", "EU-FR10": "Europe/Paris"}
ICE = "https://www.ice.com/report/159"
TFM = "https://www.ice.com/products/27996665/Dutch-TTF-Natural-Gas-Futures"
EXPIRIES = "https://www.ice.com/api/productguide/spec/27996665/expiry/csv"
BUND = "BBSSY.D.REN.EUR.A630.000000WT1010.A"
BDS = "https://www.bancaditalia.it/statistiche/basi-dati/bds/index.html"
FR = "https://www.banque-france.fr/fr/publications-et-statistiques/statistiques/taux-et-cours/taux-indicatifs-des-bons-du-tresor-et-oat"
SYMBOLS = {"EU-IT10": "ITABM10A", "EU-FR10": "FRABM10A"}
PERSONAL_GRANTS = LICENSED_ORIGINALS | SYMBOLS.keys() | SURVEYS
BOURSE = "https://www.boursorama.com/bourse/taux/cours/"
INW = "INW.Q.U2.N.INWR.000000.4F0.GY.IX"


def benchmark_url(metric, history=False):
    return BOURSE + ("historique/" if history else "") + "2x" + SYMBOLS[metric] + ("" if history else "/")


def bourse_host(url):
    host = (urlsplit(url).hostname or "").rstrip(".")
    return host == "boursorama.com" or host.endswith(".boursorama.com")


def access_ok(metric, role, source, urls, access):
    """Grants follow the specific source and use, not every row of a metric."""
    if any(map(bourse_host, urls)):
        return (metric in SYMBOLS and all(map(bourse_host, urls))
                and source == "secondary" and access == "personal-authorized")
    if metric in LICENSED_ORIGINALS and source != "secondary":
        return access == "personal-authorized"
    if metric in SURVEYS and role == "consensus":
        return access in {"free-anonymous", "personal-authorized"}
    return access == "free-anonymous"


def raw_source(metric, source, url):
    """Permit other public quotes only as named secondary sources, never as ICE grants."""
    u = urlsplit(url)
    if u.scheme != "https" or u.port not in (None, 443) or u.username is not None:
        return False
    host = u.hostname or ""
    address = url.split("#", 1)[0]
    if metric in PMI:
        return source != "secondary" and bool(PRESS.fullmatch(address))
    if metric == "EU-TTF":
        if source == "secondary":
            return host != "ice.com" and not host.endswith(".ice.com")
        return address.rstrip("/") in (ICE, TFM, TFM + "/data")
    if bourse_host(url):
        return metric in SYMBOLS and source == "secondary" and any(
            address.rstrip("/") == benchmark_url(metric, history).rstrip("/") for history in (True, False))
    if metric not in BONDS:
        return True
    if host.endswith(".ecb.europa.eu") or "tec10" in url.lower() or "indices-obligataires" in url.lower():
        return False  # The harmonised IRS series is monthly and TEC10 is interpolated.
    domain = {"EU-DE10": "bundesbank.de", "EU-IT10": "bancaditalia.it",
              "EU-FR10": "banque-france.fr"}[metric]
    if host == domain or host.endswith("." + domain):
        return source != "secondary"
    return source == "secondary" and metric in SYMBOLS


def ttf_window(period, contract, previous, expiry):
    """Require published last trading days on BOTH sides of the roll, holidays included."""
    try:
        delivery = date.fromisoformat(contract + "-01")
        current = date.fromisoformat(period)
        before, last = date.fromisoformat(previous), date.fromisoformat(expiry)
    except (TypeError, ValueError):
        return False
    if delivery.year < 2:
        return False
    prior_month = (delivery - timedelta(days=1)).replace(day=1)
    return (delivery.isoformat()[:7] == contract and before < current <= last
            and all(d.weekday() < 5 and d.isoformat() == raw for d, raw in
                    ((before, previous), (current, period), (last, expiry)))
            and 2 <= (delivery - last).days <= 10 and 2 <= (prior_month - before).days <= 10)


def check_row(row, quote, check):
    m, n = row.metric, row.node
    series = n.get("data-series")
    if m in PMI:
        check(row.unit == "点" and row.number is not None and 0 <= row.number <= 100
              and series == PMI[m] and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", row.period)
              and n.get("data-vintage") == ("flash" if row.status == "preliminary" else "final"),
              "expected eurozone headline PMI, reference month and matching flash/final version")
    elif m == "EU-TTF":
        check(series == "TFM" and row.unit == "欧元/MWh" and row.number is not None and quote
              and ttf_window(row.period, n.get("data-contract"), n.get("data-prev-expiry"), n.get("data-expiry")),
              "expected ICE Endex TFM settlement, quote and dated front-month roll")
    elif m in BONDS:
        daily = n.get("data-quote-precision") == "day"
        timing = (not n.get("data-quoted") and re.search(r"日频|日表|日终|日度|daily", row.basis, re.I)
                  if daily else quote and not n.get("data-quote-precision"))
        check(series == BONDS[m] and row.unit == "%" and row.number is not None and timing,
              "expected dated 10Y benchmark yield and quote time or disclosed day precision")
    elif m in {"EU-HICP", "EU-COREHICP"} and n.get("data-role") in ("", "current", "history"):
        check(series == ("TOTAL" if m == "EU-HICP" else "TOT_X_NRG_FOOD")
              and n.get("data-vintage") == ("flash" if row.status == "preliminary" else "final")
              and row.unit == "%" and row.number is not None
              and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", row.period),
              "European inflation needs headline/core series and matching flash/final version")
