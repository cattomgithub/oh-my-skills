"""China-specific evidence and calculation checks for the offline report validator."""
from __future__ import annotations

from datetime import date
from urllib.parse import parse_qsl, unquote, urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from . import cn_calculate, cn_markets, cn_tma
else:
    import cn_calculate
    import cn_markets
    import cn_tma


SURVEYS = {"CN-GDP", "CN-PMI", "CN-CPI", "CN-PPI", "CN-IP", "CN-RETAIL", "CN-EXPORT"}
PMI = {metric for metric, _ in cn_markets.SECTORS.values()}
CFETS = set(cn_markets.FEEDS)
CHINABOND = cn_markets.BOND_METRICS
TMA = cn_tma.METRIC
PERSONAL_GRANTS = PMI | CFETS | CHINABOND
TOPIC_ONLY = {"CN-INFRAEX", "CN-TREASURY"}
TRADE = cn_calculate.LEVELS.keys() - {"CN-NOMGDP"}
RECOMPUTE = cn_calculate.HOUSING | cn_calculate.LEVELS.keys() | cn_calculate.OPERATIONS.keys()
CALCULATED = RECOMPUTE | cn_calculate.LOANS.keys() | cn_calculate.INFRA.keys() | {"CN-TREASURY"}
COMBINED = cn_calculate.INFRA.keys() | {"CN-IP", "CN-PROFIT", "CN-FAI", "CN-MFG", "CN-REINV",
                                      "CN-AREA", "CN-SALES", "CN-RETAIL"}
POLICY_SWITCH = date(2026, 11, 2)
CONTEXT = {
    "CN-REPO7": "仅在 2026-11-02 之前适用，此后仅留历史",
    "CN-ON": "自 2026-11-02 起使用隔夜固定利率",
    "CN-TARGET": "年度目标发布或变更时更新，保留原文",
    "CN-DEFICIT": "年度预算、调整、执行与决算分别核实",
    "CN-RRR": "按政策事件更新，注明适用机构和生效日",
    "CN-CAPACITY": "按季度更新，供给约束或产能过剩时展开",
    "CN-YOUTH": "月度核对，就业、消费或居民信心专题展开",
    "CN-FXRES": "月度核对，汇率、跨境资金或国际收支专题展开",
    "CN-TREASURY": "仅专题点名时采集国债发行总额",
    "CN-INFRAEX": "仅专题点名时采集剔除电热气水的累计基建投资",
    "CN-CGB5": "常规降权，曲线中段或久期专题展开",
    **{k: "余额降权，放附录，杠杆和部门资产负债表专题展开"
       for k in ("CN-TSFSTOCK", "CN-LOANBAL", "CN-HHBAL", "CN-CORPBAL")},
    **{k: "逐笔复算净投放，到期、跨季或操作异常时展开"
       for k in ("CN-OMOIN", "CN-OMOOUT")},
}


def inactive_policy(as_of):
    """Only the fixed-rate instrument in force belongs in current coverage."""
    day = as_of.astimezone(ZoneInfo("Asia/Shanghai")).date()
    return "CN-REPO7" if day >= POLICY_SWITCH else "CN-ON"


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
        return host in {"yield.chinabond.com.cn", "valuation.chinabond.com.cn"} and path.startswith("/cbweb-mn/")
    if metric in PMI:
        return bool(cn_markets.PRESS.fullmatch(url.split("#", 1)[0]))
    return False


def access_ok(metric, role, access, source, urls, series=""):
    if not urls or access not in {"personal-authorized", "free-anonymous"}:
        return False
    if access == "personal-authorized":
        return role != "consensus" and source != "secondary" and all(authorized_url(metric, url) for url in urls)
    if metric in CHINABOND:
        # The public bank-bond composite is not a pure NCD curve. Only the
        # Ministry of Finance fallback supplies a separate 2Y point here.
        return all(public_curve_url(metric, url) for url in urls)
    if any(("." + (urlsplit(url).hostname or "").rstrip(".")).endswith(
            (".chinamoney.com.cn", ".tma.org.hk", ".pmi.spglobal.com", ".chinabond.com.cn")) for url in urls):
        return False
    if role == "consensus":
        return metric in SURVEYS and access == "free-anonymous"
    if metric in PMI:
        # Independently accessible reporting of the headline, never the vendor
        # database or a reconstruction of undisclosed subindices.
        return (source == "secondary" and role in {"", "current", "history"}
                and all(u.scheme == "https" and u.path.strip("/")
                        and not ("." + (u.hostname or "").rstrip(".")).endswith(".spglobal.com")
                        for u in map(urlsplit, urls)))
    if metric == TMA:
        return (source == "secondary" and
                (series == "CNH-SPOT" and role == "input" and all(map(cn_tma.is_spot_url, urls))
                 or series == cn_tma.SERIES and all(map(cn_tma.is_exchange, urls))))
    # Ordinary government releases (e.g. SAFE's fixing table) stay anonymous.
    if metric == "CN-FIX":
        return all((urlsplit(url).hostname or "").endswith((".safe.gov.cn", ".pbc.gov.cn"))
                   for url in urls)
    return metric not in CFETS


def public_curve_url(metric, url):
    u = urlsplit(url)
    path = unquote(u.path).lower()
    if u.scheme != "https" or u.port not in (None, 443) or u.username is not None or ".." in path:
        return False
    if metric == "CN-CGB2":
        if any(k.lower() in {"qxmc", "nametype"} and v == "2" for k, v in parse_qsl(u.query)):
            return False  # Ministry of Finance local-government curve
        return ((u.hostname == "yield.chinabond.com.cn" and path.startswith("/cbweb-czb-web/czb/"))
                or (u.hostname or "").endswith(".mof.gov.cn") and bool(path.strip("/")))
    return (metric in cn_markets.PUBLIC_BOND_METRICS and u.hostname == "yield.chinabond.com.cn"
            and path.startswith(("/cbweb-pbc-web/", "/cbweb-cbrc-web/")))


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
            grade = n.get("data-survey-grade") or "A"
            unknown = {"", "-", "—", "未披露", "暂无", "未知", "暂缺", "n/a", "none", "null"}
            full = frozen and all(n.get(field).strip().lower() not in unknown
                                  for field in ("data-sample", "data-method"))
            check(m in SURVEYS and grade in {"A", "B"} and r.released
                  and (not n.get("data-frozen") or frozen and frozen <= r.released)
                  and (grade == "B" or full)
                  and r.unit == ("点" if m == "CN-PMI" else "%")
                  and (n.get("data-access") == "free-anonymous" or n.get("data-provider") == "futu")
                  and n.get("data-source") != "derived",
                  "China survey requires a pre-release A or B poll, grade A needs sample, method and freeze")
            continue
        if role == "surprise":
            check(m in SURVEYS, "unexpected China survey target")
            continue
        if m == TMA:
            quote, published = timestamp(n.get("data-quoted")), timestamp(n.get("data-published"))
            series = n.get("data-series")
            secondary = n.get("data-source") == "secondary"
            if role == "history" and series == cn_tma.SERIES and n.get("data-item") == "CUS":
                check(n.get("data-time-kind") == "day" and n.get("data-time-source") == cn_tma.PAGE
                      and secondary and not quote and not published and r.released
                      and r.released.astimezone(cn_tma.HK).date().isoformat() >= r.period
                      and r.number and r.number > 0 and r.unit == "人民币/美元", "HKEX CUS history requires dated disclosure")
                continue
            check(quote and r.released and quote <= r.released
                  and (series == "CNH-SPOT" and not n.get("data-published")
                       or published and quote <= published <= r.released)
                  and quote.astimezone(cn_tma.HK).date().isoformat() == r.period
                  and r.number is not None and r.number > 0 and r.unit == "人民币/美元",
                  "CN-USDCNH needs a dated HK quote and verified availability")
            if series == "CNH-SPOT":
                check(secondary and role == "input", "ordinary offshore spot is supplemental only")
            else:
                check(secondary and role in {"current", "history"} and series == cn_tma.SERIES,
                      "use a named exchange republication of CNHFIX")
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
        if m in {"CN-ON", "CN-REPO7"}:
            try:
                day = date.fromisoformat(r.period)
                check(day.isoformat() == r.period and (day >= POLICY_SWITCH) == (m == "CN-ON")
                      and r.released and day <= r.released.astimezone(shanghai).date()
                      and r.number is not None and r.unit == "%", "wrong fixed-rate regime for reverse repo")
            except ValueError:
                check(False, "invalid reverse repo date")
        if role == "input":
            continue
        if m in RECOMPUTE:
            check(n.get("data-source") == "derived", "require linked China calculation")
        if m in cn_calculate.HOUSING and role == "current":
            check(n.get("data-comparison") == "mom", "70-city current is month-on-month")
        if m in {"CN-CORP", "CN-CORPBAL"}:
            check(n.get("data-sector") in {"enterprise", "enterprise-institution"},
                  "state the enterprise loan sector")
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
