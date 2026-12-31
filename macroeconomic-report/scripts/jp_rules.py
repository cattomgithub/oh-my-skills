"""Japanese source boundaries, observation identities and reproducible ledger checks."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from urllib.parse import parse_qsl, urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from . import jp_calculate as calc, jp_dashboard, jp_public
else:
    import jp_calculate as calc
    import jp_dashboard
    import jp_public

JST = ZoneInfo("Asia/Tokyo")
SURVEYS = {"JP-GDP", "JP-CORE", "JP-RATE"}
NIKKEI = "XA-NIKKEI"
NIK_HOST = "indexes.nikkei.co.jp"
DAILY = f"https://{NIK_HOST}/nkave/historical/nikkei_stock_average_daily_"
ARCHIVE = f"https://{NIK_HOST}/en/nkave/archives/data"
NIK_URLS = {DAILY + lang + ".csv" for lang in ("en", "jp")} | {
    ARCHIVE, ARCHIVE.replace("/en/", "/"), f"https://{NIK_HOST}/en/nkave/index/profile?idx=nk225",
    f"https://{NIK_HOST}/nkave/index/profile?idx=nk225", f"https://{NIK_HOST}/en/nkave/archives/summary"}
MARKETS = {"JP-JGB10", "JP-JGB30"}
EXTRAS = {NIKKEI, "XA-JP10", "XA-SPREAD", "XA-USDJPY", "GL-CBASSETS", "GL-MONEY"}
# Optional research rows may be frozen independently of the 30 current observations.
SUPPLEMENTS = {
    "JP-MACH": ("MACH", "百万日元", "M", "supplement"),
    "JP-LEAD": ("LEAD", "点", "M", "supplement"),
    "JP-COINC": ("COINC", "点", "M", "supplement"),
    "JP-SERVICECPI": ("SERVICECPI", "%", "M", "supplement"),
    "JP-PROFIT": ("PROFIT", "百万日元", "Q", "supplement"),
    "JP-ACTCAPEX": ("ACTCAPEX", "百万日元", "Q", "supplement"),
    "JP-WATCH": ("WATCH", "点", "M", "supplement"),
    "JP-FIXEDPAY": ("FIXEDPAY", "%", "M", "supplement"),
    "JP-IMPORTJPY": ("IMPORTJPY", "%", "M", "supplement"),
    "JP-IMPORTFX": ("IMPORTFX", "%", "M", "supplement"),
}

# These are public, credential-free evidence pages for data fetched with an
# individual registration. IP levels and annual trade detail are checks only.
ESTAT_BASE = "https://www.e-stat.go.jp/stat-search/database?statdisp_id="
ESTAT_TABLES = {
    "0003113542": {"JP-GDP", "JP-ANNUAL"},
    "0003109785": {"JP-CONS", "JP-EQUIP"},
    "0004052037": {"JP-CORE", "JP-CORECORE", "JP-TOKYO", "JP-TOKYOCORE", "JP-SERVICECPI"},
    "0002070001": {"JP-HHSPEND"},
    "0003355222": {"JP-MACH"},
    "0003446461": {"JP-LEAD", "JP-COINC"},
    "0003060191": {"JP-PROFIT", "JP-ACTCAPEX"},
    "0003348423": {"JP-WATCH"},
}
DASHBOARD = "https://dashboard.e-stat.go.jp/api/1.0/Json/getData"
FIXED_PAY_RELEASE = re.compile(
    r"https://www\.mhlw\.go\.jp/toukei/itiran/roudou/monthly/r\d+/(\d{4})([rp])/xls/\1t01\2\.xlsx")
IMPORT_RELEASE = re.compile(r"https://www\.boj\.or\.jp/en/statistics/pi/cgpi_release/cgpi(\d{4})\.pdf")
# Main series, unit, period type, permitted publisher group.
SPEC = {
    "JP-GDP": ("REAL-QOQ", "%", "Q", "esri"),
    "JP-ANNUAL": ("REAL-SAAR", "%", "Q", "esri"),
    "JP-CONS": ("CONS-SHARE", "%", "Q", "esri"),
    "JP-EQUIP": ("EQUIP-SHARE", "%", "Q", "esri"),
    "JP-FORECAST": ("REAL-GDP-MEDIAN", "%", "M", "outlook"),
    "JP-MFG": ("LARGE-DI", "点", "Q", "tankan"),
    "JP-NONMFG": ("LARGE-DI", "点", "Q", "tankan"),
    "JP-CAPEX": ("LARGE-ALL-LAND", "%", "Q", "tankan"),
    "JP-TOKYO": ("TOKYO-ALL", "%", "M", "tokyo"),
    "JP-TOKYOCORE": ("TOKYO-EX-FRESH", "%", "M", "tokyo"),
    "JP-CORE": ("JP-EX-FRESH", "%", "M", "national"),
    "JP-CORECORE": ("JP-EX-FRESH-ENERGY", "%", "M", "national"),
    "JP-WAGE": ("CASH-YOY", "%", "M", "wages"),
    "JP-REALWAGE": ("REAL-EX-RENT-YOY", "%", "M", "wages"),
    "JP-BASE": ("BASE-ONLY", "%", "Y", "rengo"),
    "JP-PAY": ("TOTAL-INCL-STEP", "%", "Y", "rengo"),
    "JP-UR": ("UR-SA", "%", "M", "labor"),
    "JP-HHSPEND": ("HOUSEHOLD-2+", "日元", "M", "household"),
    "JP-REALCONS": ("HOUSEHOLD-REAL-YOY", "%", "M", "household"),
    "JP-IP": ("PRODUCTION-SA-MOM", "%", "M", "production"),
    "JP-FXINT": ("INTERVENTION", "亿日元", "D", "intervention"),
    "JP-RATE": ("CALL-TARGET", "%", "D", "rate"),
    "JP-BUY": ("JGB-ACTUAL", "亿日元", "M", "purchases"),
    "JP-ETF": ("ETF-BOOK-DECREASE", "千日元", "M", "funds"),
    "JP-JGB10": ("JGB10", "%", "D", "yields"),
    "JP-JGB30": ("JGB30", "%", "D", "yields"),
    "JP-DEFICIT": ("GA-BALANCE", "万亿日元", "FY", "fiscal"),
    "JP-TRADE": ("BALANCE", "百万日元", "M", "trade"),
    "JP-IMPORT": ("IMPORT-YOY", "%", "M", "trade"),
    "JP-EXPORT": ("EXPORT-YOY", "%", "M", "trade"),
}
AUX = {
    "JP-GDP": {"DOMESTIC": "百分点", "NET-EXPORTS": "百分点"},
    "JP-MFG": {"LARGE-OUTLOOK": "点"}, "JP-NONMFG": {"LARGE-OUTLOOK": "点"},
    "JP-BUY": {"JGB-PLAN": "亿日元", "JGB-AWARD": "亿日元"},
    "JP-FXINT": {"QUARTER": "亿日元", "DAILY": "亿日元"},
    "JP-RATE": {"NEUTRAL-ESTIMATE": "%"},
    "JP-ETF": {"ETF-PLAN": "十亿日元/年", "ETF-BOOK": "千日元", "ETF-SALES": "亿日元"},
    **{m: dict.fromkeys(calc.FORMULAS[m], calc.UNITS[m]) for m in calc.FORMULAS if m != "JP-ETF"},
}
LOW_PRIORITY = {
    "JP-ANNUAL": "与环比同源，跨国折年比较时展开",
    "JP-HHSPEND": "名义金额放附录，购买力看实际支出",
    "JP-CONS": "长期消费结构专题展开",
    "JP-EQUIP": "资本深化专题展开，周期看订单与投资实绩",
    "JP-DEFICIT": "决算滞后，财政专题展开",
    "JP-TOKYO": "与核心明显分化或食品冲击时展开",
    "JP-COINC": "确认转折，避免与工业生产重复论证",
}
FOCUS = {
    "JP-SERVICECPI": "服务价格与固定工资的传导",
    "JP-FIXEDPAY": "含加班、剔奖金，与实际工资和消费对照",
    "JP-IMPORTJPY": "与合同货币进口价格配对看汇率传导",
    "JP-IMPORTFX": "与日元进口价格配对看外币成本",
    "JP-MACH": "设备投资意向与短观计划",
    "JP-ACTCAPEX": "核对投资计划的兑现方向",
    "JP-PROFIT": "加薪及投资的盈利基础",
}
CONTEXT = {
    **{m: "常规降权，" + note for m, note in LOW_PRIORITY.items()},
    **{m: "重点，" + note for m, note in FOCUS.items()},
    "JP-FORECAST": "同财年预测修正时展开", "JP-PAY": "春斗发布期核对同轮样本与纯加薪",
    "JP-UR": "就业转折时展开", "JP-FXINT": "干预事件或日元急变时展开",
    "JP-TRADE": "能源、汇率或贸易结构变化时展开",
    "JP-LEAD": "周期预警或背离时展开", "JP-WATCH": "内需转折或背离时展开",
    "XA-JP10": "与 JP-JGB10 共用观测，分别入账，正文只解释一次",
}
BOJ = ("boj.or.jp",)
MIC = ("stat.go.jp", "e-stat.go.jp")
HOSTS = dict(esri=("esri.cao.go.jp",), outlook=BOJ, tankan=BOJ, tokyo=MIC, national=MIC,
             wages=("mhlw.go.jp", "e-stat.go.jp"), rengo=("jtuc-rengo.or.jp",), labor=MIC, household=MIC,
             production=("meti.go.jp", "e-stat.go.jp"), intervention=("mof.go.jp",), rate=BOJ, purchases=BOJ,
             funds=BOJ, yields=("mof.go.jp",), fiscal=("mof.go.jp", "jbaudit.go.jp"), trade=("customs.go.jp",))


def estat_evidence(metric, urls):
    return len(urls) == 1 and any(urls[0] == ESTAT_BASE + sid and metric in metrics
                                  for sid, metrics in ESTAT_TABLES.items())


def dashboard_evidence(metric, role, urls):
    if len(urls) != 1 or metric not in jp_dashboard.SPEC or metric == "JP-IP":
        return False
    if metric == "GL-MONEY" and role != "input":
        return False
    if not urls[0].startswith(DASHBOARD + "?") or "#" in urls[0]:
        return False
    try:
        query = parse_qsl(urlsplit(urls[0]).query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        return False
    return sorted(query) == sorted(jp_dashboard.params(metric).items())


def supplement_release(metric, urls):
    if len(urls) == 1:
        if metric == "JP-FIXEDPAY":
            return FIXED_PAY_RELEASE.fullmatch(urls[0])
        if metric in {"JP-IMPORTJPY", "JP-IMPORTFX"}:
            return IMPORT_RELEASE.fullmatch(urls[0])
    return None


def source_ok(metric, role, source, urls):
    if estat_evidence(metric, urls) or dashboard_evidence(metric, role, urls):
        return (role in {"", "current", "history", "input"} and source in ("public", "")
                and (metric not in SUPPLEMENTS or role in {"history", "input"})
                and (metric not in calc.SHARES or role == "input"))
    if metric in SUPPLEMENTS:
        return (role in {"input", "history"} and source in {"", "public"}
                and (supplement_release(metric, urls) is not None or jp_public.evidence(metric, urls)))
    for url in urls:
        part = urlsplit(url)
        host = (part.hostname or "").lower().rstrip(".")
        if host == "e-stat.go.jp" or host.endswith(".e-stat.go.jp"):
            # An anonymous monthly file must not bypass table/series matching.
            if (host != "www.e-stat.go.jp" or role == "consensus"
                    or not part.path.startswith(("/stat-search/", "/en/stat-search/"))
                    or part.path.rstrip("/").endswith("/database")
                    or any(k.lower() in {"appid", "app_id", "statdisp_id"}
                           for k, _ in parse_qsl(part.query, keep_blank_values=True))):
                return False
        if host == NIK_HOST:
            if metric != NIKKEI or url not in NIK_URLS or source == "secondary":
                return False
        if metric not in SPEC:
            continue
        if part.scheme != "https" or part.port not in (443, None) or part.username is not None:
            return False
        if role == "consensus":
            if metric not in SURVEYS:
                return False
            continue
        domains = HOSTS[SPEC[metric][3]]
        if source == "secondary" or not any(host == d or host.endswith("." + d) for d in domains):
            return False
        if (metric in {"JP-CORE", "JP-CORECORE"} and part.path.endswith(("/index-t.html", "/kubu.pdf"))
                or metric in {"JP-TOKYO", "JP-TOKYOCORE"} and part.path.endswith(("/index-z.html", "/zenkoku.pdf"))):
            return False
    return True


def nikkei_access(source, urls, access):
    if access == "personal-authorized":
        return source in ("public", "") and bool(urls) and all(u in NIK_URLS for u in urls)
    # Public manual pages remain usable for anonymous reports. No CSV grant by implication.
    return access == "free-anonymous" and not any(u.startswith(DAILY) for u in urls)


def valid_period(period, kind):
    if kind == "D":
        try:
            return date.fromisoformat(period).isoformat() == period
        except ValueError:
            return False
    return bool(re.fullmatch({"M": r"\d{4}-(?:0[1-9]|1[0-2])", "Q": r"\d{4}Q[1-4]",
                              "Y": r"\d{4}", "FY": r"FY\d{4}"}[kind], period))


def disclosed(field):
    return field.strip().lower() not in {"", "未知", "未披露", "unknown", "n/a", "—", "-", "null", "不详"}


def check_row(row, urls, timestamp, check):
    m, node = row.metric, row.node
    role, series = node.get("data-role"), node.get("data-series")
    vintage, src = node.get("data-vintage"), node.get("data-source")
    if m == NIKKEI:
        check(row.unit == "点" and row.number is not None and row.number > 0, "expected Nikkei 225 price index")
        if series == "NK225":
            check(node.get("data-access") == "personal-authorized", "automated NK225 requires the personal grant")
        if node.get("data-access") == "personal-authorized":
            quote = timestamp(node.get("data-quoted"))
            close = "15:30" if row.period >= "2024-11-05" else "15:00"
            check(series == "NK225" and quote and quote.astimezone(JST).strftime("%H:%M:%S") == close + ":00"
                  and quote.astimezone(JST).weekday() < 5, "expected authorized Nikkei 225 Tokyo close")
        return
    main, unit, kind, group = SUPPLEMENTS[m] if m in SUPPLEMENTS else SPEC[m]
    if m in SUPPLEMENTS:
        check(role in {"history", "input"} and (src in {"", "public"} or node.get("data-provider") == "futu"
              or (m == "JP-ACTCAPEX" and src == "derived" and series == main)),
              "Japan supplements require history or input rows")
        if jp_public.evidence(m, urls):
            file = jp_public.FILE.fullmatch(urls[0])
            if m == "JP-ACTCAPEX":
                check(role == "input" and series in calc.FORMULAS[m] and file and vintage == file[1],
                      "equipment investment workbook needs original inputs and a matching edition")
            if m == "JP-PROFIT":
                check(file and vintage == file[1], "check profit workbook edition")
        elif m == "JP-ACTCAPEX" and src != "derived":
            check(series == main, "registered capex must be the published non-software series")
        if m == "JP-WATCH" and series == "WATCH-OUTLOOK":
            main = series
        original = supplement_release(m, urls)
        if original:
            edition = f"20{original[1][:2]}-{original[1][2:]}"
            flash = row.period == edition and (m != "JP-FIXEDPAY" or original[2] == "p")
            check(valid_period(edition, "M") and row.period <= edition
                  and row.released and row.released.astimezone(JST).strftime("%Y-%m") > edition
                  and vintage == ("flash" if flash else "final")
                  and (row.status == "preliminary") == flash,
                  "check Japan supplement release month and vintage")
    if node.get("data-survey-grade"):
        check(role == "consensus" and node.get("data-survey-grade") in ("A", "B"),
              "only Japanese public polls A/B may enter consensus")
    if role == "surprise":
        check(m in SURVEYS, "unexpected Japan surprise")
        return
    if role == "consensus":
        frozen = timestamp(node.get("data-frozen"))
        partial = node.get("data-survey-grade") == "B"
        check(m in SURVEYS and src != "derived" and row.released
              and (not node.get("data-frozen") or frozen and frozen <= row.released)
              and (partial or frozen and all(disclosed(node.get(k)) for k in ("data-sample", "data-method"))),
              "Japan survey needs sample, method and freeze time for grade A")
    if role == "input" and series in AUX.get(m, {}):
        unit = AUX[m][series]
        kind = {"ETF-PLAN": "D", "JGB-AWARD": "D", "QUARTER": "Q"}.get(series, kind)
    else:
        check(series == main, "wrong Japan main series or auxiliary used as actual")
    if not check(row.number is not None and row.unit == unit and valid_period(row.period, kind),
                 "invalid Japan period, numeric value or unit"):
        return
    if role == "consensus":
        return
    if row.released:
        d = row.released.astimezone(JST).date()
        limit = {"D": d.isoformat(), "M": d.strftime("%Y-%m"), "Y": str(d.year),
                 "Q": f"{d.year}Q{(d.month+2)//3}", "FY": f"FY{d.year-1-(d.month < 4)}"}[kind]
        check(series == "JGB-PLAN" or row.period <= limit, "Japan observation after publication")
    if m in calc.FORMULAS and m != "JP-ACTCAPEX":
        check((src == "derived") == (series == calc.OUTPUT[m]), "Japan amount needs ordered recomputation")
    if series in ("ETF-SALES", "ETF-BOOK", "ETF-PLAN", "JGB-ACTUAL", "JGB-PLAN", "JGB-AWARD",
                  "INTERVENTION", "DAILY", "QUARTER", "HOUSEHOLD-2+", "UR-SA"):
        check(row.number >= 0, "negative Japan amount")
    if group == "esri":
        check(vintage in ("first", "second", "revised")
              and row.status == ("preliminary" if vintage == "first" else "revised"), "invalid ESRI vintage")
    if group in {"wages", "production", "tokyo"}:
        check(vintage == ("flash" if row.status == "preliminary" else "final"), "invalid Japan flash/final")
    if group == "rengo":
        check(vintage in {"first", "interim", "final"}
              and row.status == {"first": "preliminary", "interim": "revised", "final": "verified"}.get(vintage)
              and re.fullmatch(r"[1-9]\d?", node.get("data-item"))
              and (node.get("data-item") == "1") == (vintage == "first")
              and re.fullmatch(r"[1-9]\d*", node.get("data-sample")), "check Shunto round and union sample")
    if group == "trade":
        check(vintage and (row.status == "preliminary") == (vintage == "provisional")
              and vintage in ("provisional", "detailed", "revised"), "check Japan trade vintage")
    if group == "tankan" and m != "JP-CAPEX":
        check(-100 <= row.number <= 100 and row.number == int(row.number), "invalid Tankan DI")
    if m == "JP-WATCH":
        check(0 <= row.number <= 100, "invalid Economy Watchers DI")
    if m in {"JP-MACH", "JP-ACTCAPEX", "JP-LEAD", "JP-COINC"}:
        check(row.number >= 0, "invalid Japanese supplement level")
    if m in ("JP-FORECAST", "JP-CAPEX"):
        check(valid_period(node.get("data-horizon"), "FY"), "Japan forecast needs target fiscal year")
    if series == "UR-SA":
        check(row.number <= 100, "invalid unemployment rate")
    if series == "CALL-TARGET" and row.released:
        check(row.released.astimezone(JST).date().isoformat() == row.period, "expected BOJ announcement date")
    if series == "INTERVENTION":
        start, end = node.get("data-start"), node.get("data-end")
        check(valid_period(start, "D") and start < end == row.period
              and not any("/quarter/" in u for u in urls), "need MOF intervention window")
    if series == "QUARTER":
        check(row.released and row.released.astimezone(JST).strftime("%Y-%m")
              > f"{row.period[:4]}-{int(row.period[-1])*3:02}", "quarterly intervention details not yet available")
    if series == "DAILY":
        q = f"{row.period[:4]}Q{(int(row.period[5:7])+2)//3}"
        check(node.get("data-horizon") == q and node.get("data-item") and "/quarter/" in " ".join(urls)
              and row.released and row.released.astimezone(JST).strftime("%Y-%m") > f"{q[:4]}-{int(q[-1])*3:02}",
              "daily intervention needs published quarterly details and direction")
    if series == "NEUTRAL-ESTIMATE":
        check(node.get("data-method") and "估" in row.basis, "identify the neutral-rate estimate and model")
    if series == "ETF-SALES":
        check(role == "input" and "成交" in row.basis and "估算" not in row.basis
              and not any("/acmai/" in u or "/term_cond/" in u for u in urls),
              "ETF sales need actual trades, not account balances or plans")
    if series == "ETF-BOOK-DECREASE":
        check("账面" in row.basis and "减少" in row.basis and not vintage, "disclose ETF book decrease")
    if series == "ETF-BOOK":
        check(row.released and row.released.astimezone(JST).strftime("%Y-%m") > row.period
              and all("/acmai/" in u for u in urls), "need ETF month-end accounts")
    if m == "JP-DEFICIT":
        check(vintage == row.period, "general-account vintage must identify the fiscal year")
    if series == "JGB-ACTUAL":
        check(not any("/mpmdeci/" in u for u in urls), "JGB schedule cannot establish actual purchases")
    if series == "JGB-AWARD":
        check(node.get("data-item") and all("/fm/ope/" in u for u in urls),
              "JGB award requires an operation result and maturity bucket")
    if m in MARKETS:
        quote = timestamp(node.get("data-quoted"))
        check(quote and row.released and quote <= row.released and quote.astimezone(JST).strftime("%Y-%m-%d %H:%M:%S")
              == row.period + " 15:00:00" and quote.astimezone(JST).weekday() < 5, "expected Tokyo 15:00 JGB quote")


def derived(row, sources, check):
    try:
        result = calc.calculate(row.metric, [
            dict(id=s.key, metric=s.metric, period=s.period, series=s.node.get("data-series"),
                 unit=s.unit, value=s.number, vintage=s.node.get("data-vintage"),
                 source_type=s.node.get("data-source"), role=s.node.get("data-role"), released=s.released.isoformat())
            for s in sources])
        check(row.period == result["period"] and row.unit == result["unit"] and row.number == Decimal(result["value"])
              and row.released == max(s.released for s in sources)
              and row.node.get("data-series") == result["series"]
              and row.node.get("data-vintage") == result.get("vintage", ""),
              "incorrect Japanese derived amount, period, vintage or availability")
    except (ValueError, ArithmeticError, TypeError, KeyError) as exc:
        check(False, str(exc))
