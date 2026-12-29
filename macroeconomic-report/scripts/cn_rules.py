"""China-specific evidence and calculation checks for the offline report validator."""
from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from . import cn_calculate, cn_markets
else:
    import cn_calculate
    import cn_markets


SURVEYS = {"CN-GDP", "CN-PMI", "CN-CPI", "CN-PPI", "CN-IP", "CN-RETAIL", "CN-EXPORT"}
PMI = {metric for metric, _ in cn_markets.SECTORS.values()}
CFETS = set(cn_markets.FEEDS)
CHINABOND = {metric for _, terms in cn_markets.CURVES.values() for metric in terms.values()}
TMA = "CN-USDCNH"
PERSONAL_GRANTS = PMI | CFETS | CHINABOND | {TMA}
TRADE = cn_calculate.LEVELS.keys() - {"CN-NOMGDP"}
RECOMPUTE = cn_calculate.HOUSING | cn_calculate.LEVELS.keys() | cn_calculate.OPERATIONS.keys()
CALCULATED = RECOMPUTE | cn_calculate.LOANS.keys() | cn_calculate.INFRA.keys() | {"CN-TREASURY"}
COMBINED = cn_calculate.INFRA.keys() | {"CN-IP", "CN-PROFIT", "CN-FAI", "CN-MFG", "CN-REINV",
                                      "CN-AREA", "CN-SALES", "CN-RETAIL"}


def combined_period(metric, period):
    return metric in COMBINED and period >= "2012-02" and period.endswith("-02")


def tma_url(url):
    host = (urlsplit(url).hostname or "").rstrip(".")
    return host == "tma.org.hk" or host.endswith(".tma.org.hk")


def authorized_url(metric, url):
    """An individual's grant covers one provider's named series, not other products."""
    u = urlsplit(url)
    if u.scheme != "https" or u.port not in (None, 443) or u.username is not None:
        return False
    host, path = u.hostname, unquote(u.path).lower().rstrip("/")
    if not path or ".." in path.split("/") or "\\" in path:
        return False
    if metric in CFETS:
        if path.startswith("/r/"):
            return url == cn_markets.DATA + cn_markets.FEEDS[metric][1] + ".json"
        return host in {"www.chinamoney.com.cn", "chinamoney.com.cn"} and path.startswith(
            ("/chinese/", "/english/", "/ags/", "/dqs/", "/fe/"))
    if metric in CHINABOND:
        return host in {"yield.chinabond.com.cn", "valuation.chinabond.com.cn"} and path.startswith("/cbweb-")
    if metric in PMI:
        return bool(cn_markets.PRESS.fullmatch(url.split("#", 1)[0]))
    if metric == TMA:
        return host == "benchmark.tma.org.hk" and path == "/benchmark/marketdata"
    return False


def access_ok(metric, role, access, source, urls):
    if not urls:
        return False
    if access == "personal-authorized":
        return role != "consensus" and source != "secondary" and all(authorized_url(metric, url) for url in urls)
    if metric in CHINABOND:
        return all(urlsplit(url).hostname == "yield.chinabond.com.cn"
                   and urlsplit(url).path.startswith(("/cbweb-pbc-web/", "/cbweb-cbrc-web/"))
                   for url in urls)
    if any(("." + (urlsplit(url).hostname or "").rstrip(".")).endswith(
            (".chinamoney.com.cn", ".tma.org.hk", ".pmi.spglobal.com", ".chinabond.com.cn")) for url in urls):
        return False
    if role == "consensus":
        return metric in SURVEYS and access == "free-anonymous"
    # Ordinary government releases (e.g. SAFE's fixing table) stay anonymous.
    if metric == "CN-FIX":
        return all((urlsplit(url).hostname or "").endswith((".safe.gov.cn", ".pbc.gov.cn"))
                   for url in urls)
    return metric not in CFETS | PMI | {TMA}


def derived(row, sources, check):
    """Translate HTML attributes to the very same calculator record used at collection."""
    if not check(sources and len({s.key for s in sources}) == len(sources)
                 and all(s.metric == row.metric and s.node.get("data-role") == "input"
                         and s.number is not None and s.node.get("data-source") != "derived"
                         and not s.node.get("data-inputs") for s in sources)
                 and row.released == max(s.released for s in sources),
                 "need distinct China raw inputs of the same metric at latest availability"):
        return
    payload = dict(metric=row.metric, period=row.period, inputs=[],
                   comparison=row.node.get("data-comparison"),
                   complete=row.node.get("data-complete") == "true",
                   comparable=row.node.get("data-comparable") == "true")
    for s in sources:
        item = {k: s.node.get("data-" + k) for k in
                ("series", "city", "vintage", "basis", "start", "maturity", "id")}
        item.update(value=s.number, period=s.period, unit=s.unit,
                    exact=s.node.get("data-exact") == "true")
        payload["inputs"].append(item)
    if row.metric == "CN-CORP":
        check(all(s.node.get("data-sector") == row.node.get("data-sector") for s in sources),
              "inconsistent loan sector")
    try:
        result = cn_calculate.calculate(payload)
    except (ArithmeticError, KeyError, ValueError, TypeError, OverflowError) as error:
        check(False, f"invalid China calculation: {error}")
        return
    check((row.number, row.unit) == (result["value"], result["unit"]),
          f"expected {result['value']} {result['unit']}")


def audit(report, timestamp):
    quotes = []
    housing = {}
    shanghai = ZoneInfo("Asia/Shanghai")
    for r in report.rows.values():
        m, n = r.metric, r.node
        if not m.startswith("CN-"):
            continue

        def check(ok, message):
            return report.require(ok, "ChinaData", f"{r.key}: {message}")

        role = n.get("data-role") or "current"
        if m in cn_calculate.HOUSING and (role == "current" or
                role == "input" and n.get("data-comparison") == "yoy"):
            group = housing.setdefault((m, r.period), {})
            check(role not in group, "duplicate 70-city comparison")
            group[role] = r
            if role == "input" and r.status != "missing":
                check(n.get("data-source") == "derived", "require 70-city year-on-year inputs")
        if r.status == "missing":
            continue
        if m in COMBINED | {"CN-INVENTORY"} and r.period >= "2012-01" and role != "input":
            check(not r.period.endswith("-01"), "no standalone January release")
            if combined_period(m, r.period) and role != "surprise":
                check(n.get("data-window") == "jan-feb", "identify the combined January-February window")
        if role == "consensus":
            frozen = timestamp(n.get("data-frozen"))
            unknown = {"", "-", "—", "未披露", "暂无", "未知", "暂缺", "n/a", "none", "null"}
            check(m in SURVEYS and frozen and r.released and frozen <= r.released
                  and r.unit == ("点" if m == "CN-PMI" else "%")
                  and all(n.get(field).strip().lower() not in unknown for field in ("data-sample", "data-method"))
                  and n.get("data-access") == "free-anonymous" and n.get("data-source") != "derived",
                  "China survey needs public sample, method and freeze before publication")
            continue
        if role == "surprise":
            check(m in SURVEYS, "unexpected China survey target")
            continue
        if m == TMA:
            quotes.append(r)
            quote, published = timestamp(n.get("data-quoted")), timestamp(n.get("data-published"))
            check(role == "current" and n.get("data-use") == "one-off" and quote and published
                  and r.released and quote <= published and r.released - published >= timedelta(days=1)
                  and quote.astimezone(ZoneInfo("Asia/Hong_Kong")).date().isoformat() == r.period
                  and r.number is not None and r.number > 0 and r.unit == "人民币/美元",
                  "TMA needs a one-off HK fixing available at least 24 hours after original publication")
        if m in cn_calculate.OPERATIONS and n.get("data-source") == "derived" and report.as_of:
            check(r.period <= report.as_of.astimezone(shanghai).date().isoformat(),
                  "future reverse repo operation or maturity")
        if m == "CN-USDCNY":
            quote = timestamp(n.get("data-quoted"))
            check(quote and quote.astimezone(shanghai).strftime("%Y-%m-%d %H:%M:%S")
                  == r.period + " 16:30:00" and r.unit == "人民币/美元",
                  "USD/CNY requires the 16:30 onshore close")
        if m in CFETS | CHINABOND:
            expected = {"CN-CFETS": "点", "CN-FIX": "人民币/美元", "CN-USDCNY": "人民币/美元"}.get(m, "%")
            try:
                day = date.fromisoformat(r.period)
                check(day.isoformat() == r.period and r.released and day <= r.released.astimezone(shanghai).date()
                      and r.number is not None and r.unit == expected, "check market date, rate and quote units")
            except ValueError:
                check(False, "invalid China market observation date")
        if role == "input":
            continue
        if m in RECOMPUTE:
            check(n.get("data-source") == "derived", "require linked China calculation")
        if m in cn_calculate.HOUSING and role == "current":
            check(n.get("data-comparison") == "mom", "70-city current is month-on-month")
        if m in {"CN-CORP", "CN-CORPBAL"}:
            check(n.get("data-sector") in {"enterprise", "enterprise-institution"},
                  "state the enterprise loan sector")
        if m in {"CN-ON", "CN-REPO7"}:
            try:
                day = date.fromisoformat(r.period)
                check(day.isoformat() == r.period and (day >= date(2026, 11, 2)) == (m == "CN-ON")
                      and r.released and day <= r.released.astimezone(shanghai).date()
                      and r.number is not None and r.unit == "%", "wrong fixed-rate regime for reverse repo")
            except ValueError:
                check(False, "invalid reverse repo date")
    for (metric, period), group in housing.items():
        current, companion = group.get("current"), group.get("input")
        if current and current.status != "missing":
            report.require(companion and (companion.status == "missing"
                           or companion.released == current.released),
                           "ChinaData", f"{metric} {period}: supply matching 70-city YoY or disclose the gap")
            if companion and companion.status != "missing":
                vintages = {report.rows[k].node.get("data-vintage") for r in (current, companion)
                            for k in r.node.get("data-inputs").split() if k in report.rows}
                report.require(len(vintages) == 1, "ChinaData", f"{metric} {period}: mixed housing vintages")
    report.require(len(quotes) <= 1, "ChinaData", "TMA only permits an occasional delayed citation here")
