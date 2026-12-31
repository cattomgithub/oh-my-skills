"""Read specific public Chinese releases as candidates. Do not attest values, access or vintages."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from unicodedata import normalize
from urllib.parse import urljoin, urlsplit

if __package__:
    from . import cn_calculate as calc, cn_rules as rules, cn_markets as markets, cn_tma
    from .policy_data import fetch
else:
    import cn_calculate as calc
    import cn_rules as rules
    import cn_markets as markets
    import cn_tma
    from policy_data import fetch


NBS = "https://www.stats.gov.cn/sj/zxfb/"
PBC = "https://www.pbc.gov.cn/"
MOF = "https://www.mof.gov.cn/zhengwuxinxi/caizhengshuju/"
GACC = "https://www.customs.gov.cn/customs/302249/zfxxgk/fdzdgknr/302274/"
XLS_LIMIT = 8_000_000
BJT = timezone(timedelta(hours=8))
# Markers locate evidence, not a series ID or an assertion about the unit.
GROUPS = {
    NBS: {
        "GDP": "国内生产总值|GDP", "NOMGDP": "国内生产总值|GDP",
        "PMI": "制造业采购经理指数|制造业PMI", "NONMFG": "非制造业商务活动",
        "OUTPUT": "生产指数|生产.*新订单", "ORDERS": "新订单", "FACTORYPRICE": "出厂价格",
        "IP": "规模以上工业增加值|规上工业增加值", "PROFIT": "利润总额",
        "INVENTORY": "产成品存货", "CAPACITY": "工业产能利用率",
        "FAI": "固定资产投资", "MFG": "制造业投资|制造业[+0-9-]", "INFRA": "基础设施投资",
        "INFRAEX": "基础设施投资", "REINV": "房地产开发投资", "AREA": "商品房销售面积",
        "SALES": "商品房销售额", "NEW": "新建商品住宅销售价格指数", "USED": "二手住宅销售价格指数",
        "CPI": "居民消费价格|CPI", "CORECPI": "核心CPI|扣除食品和能源",
        "PPI": "工业生产者出厂价格|PPI", "RETAIL": "社会消费品零售总额", "UR": "城镇调查失业率",
    },
    "https://data.stats.gov.cn/": {"YOUTH": "16[-—–至~]24岁"},
    "https://www.gov.cn/gongbao/": {"TARGET": "经济增长|国内生产总值增长"},
    PBC + "diaochatongjisi/116219/index.html": {
        "M1": "M1|狭义货币", "M2": "M2|广义货币", "TSF": "社会融资规模增量",
        "TSFSTOCK": "社会融资规模存量",
        "TSFYOY": "社会融资规模存量", "GOV": "政府债券",
        "LOANS": "人民币贷款增加|人民币贷款减少", "HH": "住户贷款|居民贷款",
        "CORP": "企(?:\\(事\\))?业(?:单位)?贷款", "LOANBAL": "各项贷款|人民币贷款余额",
        "HHBAL": "住户贷款", "CORPBAL": "企(?:\\(事\\))?业单位贷款",
    },
    PBC + "zhengcehuobisi/125207/125213/125440/3876551/index.html": {
        "LPR1": "1年期LPR", "LPR5": "5年期以上LPR",
    },
    PBC + "zhengcehuobisi/125207/125213/125434/index.html": {"RRR": "存款准备金率"},
    PBC + "zhengcehuobisi/125207/125213/125431/125475/index.html": {
        "REPO7": "7天期逆回购", "ON": "隔夜逆回购", "OMOIN": "逆回购", "OMOOUT": "逆回购",
    },
    MOF: {"REVENUE": "全国一般公共预算收入", "SPEND": "全国一般公共预算支出", "LAND": "国有土地使用权出让收入"},
    "https://yss.mof.gov.cn/": {"DEFICIT": "赤字"},
    "https://zwgls.mof.gov.cn/tjsj/": {"SPECIAL": "专项债券"},
    "https://zwgls.mof.gov.cn/ywgg/": {"TREASURY": "国债发行|实际发行面值|实际发行额|实际发行金额"},
    "https://www.safe.gov.cn/safe/whcb/index.html": {"FXRES": "外汇储备"},
    GACC: {"EXPORT": "出口", "IMPORT": "进口", "US": "美国", "EU": "欧洲联盟|欧盟",
           "ASEAN": "东南亚国家联盟|东盟"},
}
MARKERS = {"CN-" + key: pattern for group in GROUPS.values() for key, pattern in group.items()}
MARKET = {
    "cfets": (rules.CFETS, "https://www.chinamoney.com.cn/chinese/"),
    "chinabond": (rules.CHINABOND, "https://yield.chinabond.com.cn/cbweb-mn/yield_main"),
    "pmi": (rules.PMI, markets.PMI_HOME),
}
SURVEYS = {
    "CN-GDP": "实际GDP|国内生产总值|real GDP|GDP", "CN-PMI": "官方制造业PMI|制造业采购经理指数|official manufacturing PMI",
    "CN-CPI": "居民消费价格|CPI|consumer prices", "CN-PPI": "工业生产者出厂价格|PPI|producer prices",
    "CN-IP": "工业增加值|industrial output|industrial production", "CN-RETAIL": "社会消费品零售总额|社零|retail sales",
    "CN-EXPORT": r"(?<!进)出口|\bexports\b",
}
POLL_HOSTS = ("economy.caixin.com", "www.yicai.com", "m.yicai.com", "cbnri.yicai.com", "www.reuters.com", "www.chinanews.com.cn",
              "www.cnfin.com", "www.cs.com.cn", "www.stcn.com", "www.chinadaily.com.cn", "www.xinhuanet.com")
TRADE_HOSTS = ("www.mofcom.gov.cn", "data.mofcom.gov.cn", "www.gov.cn", "www.news.cn",
               "www.xinhuanet.com", "www.chinanews.com.cn", "www.yicai.com", "www.cnfin.com",
               "www.cs.com.cn", "www.stcn.com")
FLOW_REPOSTS = {
    **{metric: ("www.ndrc.gov.cn", "jrj.sh.gov.cn") for metric in calc.LOANS},
    "CN-TREASURY": ("jrj.sh.gov.cn",),
}
WEB_FALLBACK = {
    "CN-YOUTH": "查国家数据或统计局原文，核实当月全国城镇不含在校生的 16 至 24 岁调查失业率",
    "CN-RRR": "查央行准备金率公告，核对机构范围、各次实际生效日及调整幅度，不把公告日当生效日",
    "CN-DEFICIT": "查财政部全国一般公共预算报告，分列年度预算、执行与决算，核对全国赤字金额",
    "CN-TREASURY": "查央行月报中的国债毛发行额，未列时按实际发行日汇总财政部国债公告，不能代入政府债券净融资",
    **{k: "查当月新增原值或同口径公开转引。仅在两期累计新增同版、精确且可比时做差，不能用余额差"
       for k in calc.LOANS},
}
OFFICIAL = {
    "stats.gov.cn": ("stats.gov.cn",), "pbc.gov.cn": ("pbc.gov.cn",),
    "mof.gov.cn": ("mof.gov.cn", "www.gov.cn"), "safe.gov.cn": ("safe.gov.cn",),
    "customs.gov.cn": ("customs.gov.cn", "mofcom.gov.cn"),
    "www.gov.cn": ("www.gov.cn", "www.moe.gov.cn", "www.ln.gov.cn", "www.npc.gov.cn"),
}


def catalog():
    routes = {}
    for page, group in GROUPS.items():
        for key in group:
            metric = "CN-" + key
            routes[metric] = dict(handler="cn_sources.py", public_pages=[page], access="free-anonymous",
                                  calculation=metric in rules.CALCULATED, consensus=metric in rules.SURVEYS)
            if metric in SURVEYS:
                routes[metric].update(survey_keywords=SURVEYS[metric], survey_hosts=POLL_HOSTS)
            if metric in WEB_FALLBACK:
                routes[metric]["web_fallback"] = WEB_FALLBACK[metric]
            if metric in FLOW_REPOSTS:
                routes[metric]["secondary_hosts"] = FLOW_REPOSTS[metric]
            if page == GACC:
                routes[metric].update(secondary_hosts=TRADE_HOSTS, web_fallback=(
                    "先查海关公开表，直连失败导入海关原始 XLS，再查同口径具名公开转引。"
                    "分地区出口取两年同月美元金额，核对范围后计算同比。"))
            if metric in rules.CALCULATED:
                routes[metric]["calculation_mode"] = "required" if metric in rules.RECOMPUTE else "if-needed"
    for source, (keys, page) in MARKET.items():
        for metric in sorted(keys):
            link = markets.CFETS+markets.FEEDS[metric][0] if source == "cfets" else page
            routes[metric] = dict(handler="cn_markets.py", source=source, public_pages=[link],
                                  access="personal-authorized", calculation=False, consensus=False)
    fix = routes["CN-FIX"]
    fix.update(source="safe", access="free-anonymous", public_pages=[markets.SAFE_URL, *fix["public_pages"]],
               fallback_source="cfets", fallback_access="personal-authorized")
    for metric in markets.PUBLIC_BOND_METRICS | {"CN-CGB2"}:
        fallback = markets.MOF_CURVE if metric == "CN-CGB2" else markets.BOND_PUBLIC
        routes[metric]["anonymous_fallback"] = fallback
        routes[metric]["public_pages"].append(fallback)
    routes["CN-NCD"]["guidance"] = "仅用商业银行同业存单 AAA 到期曲线 1 年点。普通债曲线同时包含其他银行债券，不能代替。"
    for metric in rules.PMI:
        routes[metric]["web_fallback"] = "直连失败逐份核验当月公开网页。同一原稿可传入纯文本，具名转引仅核实值并标 secondary。"
    routes["CN-TREASURY"]["public_pages"].insert(0, PBC + "jinrongshichangsi/147160/147173/index.html")
    routes[rules.TMA] = dict(handler="cn_tma.py", source="exchange",
                             public_pages=[cn_tma.PAGE, cn_tma.HISTORY], supplemental_page=cn_tma.SPOT_PAGE,
                             web_fallback="只查港交所和台湾期交所公开转发的香港定盘。无同口径实值保留缺口，禁止直连原编制方。",
                             access="free-anonymous", calculation=False, consensus=False)
    routes["CN-REPO7"]["valid_before"] = rules.POLICY_SWITCH.isoformat()
    routes["CN-ON"]["valid_from"] = rules.POLICY_SWITCH.isoformat()
    for metric, (inputs, _, _, _) in calc.FORMULAS.items():
        pages = [p for k in inputs for p in routes.get(k, {}).get("public_pages", [])]
        if "XA-US10" in inputs:
            pages.append("https://home.treasury.gov/resource-center/data-chart-center/interest-rates")
        routes[metric] = dict(handler="cn_calculate.py", inputs=inputs, public_pages=list(dict.fromkeys(pages)),
                              access="derived", calculation=True, calculation_mode="required", consensus=False)
    for code in rules.TOPIC_ONLY:
        routes[code]["topic_only"] = True
    for metric, note in rules.CONTEXT.items():
        routes[metric]["research_use"] = note
    return routes


def public_url(url, page, survey=False, metric=None):
    u = urlsplit(url)
    host = urlsplit(page).hostname
    domains = next(domains for domain, domains in OFFICIAL.items() if host == domain or host.endswith("." + domain))
    allowed = u.hostname in POLL_HOSTS if survey else any(
        u.hostname == d or (u.hostname or "").endswith("." + d) for d in domains)
    if page == GACC and not survey and u.hostname in TRADE_HOSTS:
        allowed = True
    if not survey and u.hostname in FLOW_REPOSTS.get(metric, ()):
        allowed = True
    if (not allowed or u.scheme != "https" or u.netloc != u.hostname or u.fragment
            or re.search(r"[\s\\\x00-\x1f]", url)
            or u.query and not re.fullmatch(r"id=\d+|jump=true", u.query)):
        raise ValueError("需要对应发布方的公开 HTTPS 原文，禁止私有链接或带凭据请求")
    return url


def compact(text):
    return "".join(normalize("NFKC", text).split())


def customs_url(url):
    return ("." + (urlsplit(url).hostname or "")).endswith(".customs.gov.cn")


class Release(HTMLParser):
    """Keep visible text and cell boundaries, including older GBK tables."""
    def __init__(self, raw):
        super().__init__()
        self.lines, self.attachments, self.dates, self.buffer = [], [], [], []
        self.cells = None
        self.skip = 0
        try:
            html = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            html = raw.decode("gb18030")
        self.feed(html)
        self.close()
        self.flush()

    def flush(self):
        line = "\t".join(" ".join(s.split()) for s in "".join(self.buffer).split("\t"))
        if line.strip():
            self.lines.append(line)
        self.buffer.clear()

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "svg"}:
            self.skip += 1
        if self.skip:
            return
        a = dict(attrs)
        if tag == "a" and (a.get("href") or "").lower().endswith(".xls"):
            self.attachments.append(a["href"])
        if tag == "meta" and (a.get("property") or a.get("name") or "").lower() in {
                "pubdate", "article:published_time", "datepublished", "publishdate", "article:modified_time"}:
            self.dates.append(a.get("content") or "")
        if tag in {"title", "tr", "h1", "h2", "p", "div", "table", "li"}:
            self.flush()
        if tag == "tr":
            self.cells = []
            self.start = len(self.lines)
        elif tag in {"th", "td"} and self.cells is not None:
            self.cells.append([])

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "svg"} and self.skip:
            self.skip -= 1
        if not self.skip:
            if tag in {"title", "tr", "h1", "h2", "p", "div", "table", "li"}:
                self.flush()
            if tag == "tr" and self.cells is not None:
                if len(self.cells) > 1:
                    row = "\t".join(" ".join("".join(cell).split()) for cell in self.cells)
                    self.lines[self.start:] = [row] if row.strip() else []
                self.cells = None

    def handle_data(self, data):
        if not self.skip:
            self.buffer.append(data.replace("\t", " "))
            if self.cells:
                self.cells[-1].append(data)


def trade_sheet(raw):
    """Read data cells only. Do not run spreadsheet processes, links or macros."""
    if len(raw) > XLS_LIMIT or not raw.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise ValueError("未取得海关 XLS 原表，请查看官网工作表")
    try:
        import xlrd
    except ImportError:
        raise ValueError("可选依赖 xlrd 不可用，请在海关月报页核对公开工作表") from None
    try:
        book = xlrd.open_workbook(file_contents=raw, on_demand=True)
        try:
            if book.nsheets != 1:
                raise ValueError("expected one Customs sheet")
            sheet = book.sheet_by_index(0)
            if sheet.nrows > 3000 or sheet.ncols > 128:
                raise ValueError("unexpected Customs sheet size")
            return ["\t".join(str(v).strip() for v in sheet.row_values(i)) for i in range(sheet.nrows)]
        finally:
            book.release_resources()
    except Exception as exc:
        raise ValueError("海关 XLS 不可读，请核实月份、工作表和单位") from exc


def period_pattern(period):
    """Match a dated observation or release title, never a substring such as 1月 in 11月."""
    year = period[:4]
    if len(period) == 4:
        return rf"(?<!\d){year}年"
    if "Q" in period:
        q = int(period[-1])
        return rf"{year}年(?:第)?[{q}{'一二三四'[q-1]}]季度|{year}Q{q}"
    month = int(period[5:7])
    if len(period) == 10:
        d = int(period[8:])
        return rf"{year}年0?{month}月0?{d}日|{period}"
    return rf"{year}年(?:1[-—至~])?0?{month}月(?!\d+日)|{year}[.-]0?{month}(?![\d.-])"


def numeric(value):
    value = compact(value).replace("−", "-")
    if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", value):
        raise ValueError("非有效原始数值，需核对表头、缺测或单位")
    return value.replace(",", "")


def city_inputs(lines, metric, period, vintage):
    kind = "新建商品住宅" if metric == "CN-NEW" else "二手住宅"
    title = re.compile(rf"(?:{period_pattern(period)})70个大中城市{kind}销售价格指数$")
    sets = []
    for i, line in enumerate(lines):
        if not title.search(compact(line)):
            continue
        rows = []
        for row in lines[i+1:i+42]:
            if re.match(r"表\d+[:：]?", compact(row)):
                break
            if "\t" in row:
                rows.append(list(map(compact, row.split("\t"))))
        if not rows or rows[0][:3] != ["城市", "环比", "同比"]:
            continue
        offsets = [j for j, v in enumerate(rows[0]) if v == "城市"]
        if len(offsets) != 2 or rows[0][offsets[1]:offsets[1]+3] != ["城市", "环比", "同比"]:
            raise ValueError("70 城分栏结构变化")
        if (len(rows) != 37 or [v for v in rows[1] if v in {"上月=100", "上年同月=100"}]
                != ["上月=100", "上年同月=100"]*2):
            raise ValueError("70 城表缺行或基期不明")
        cities = {}
        for row in rows[2:]:
            for j in offsets:
                if len(row) < j+3 or row[j] in cities or row[j] not in calc.CITIES:
                    raise ValueError("缺城、重复或未知城市")
                cities[row[j]] = [numeric(v) for v in row[j+1:j+3]]
        sets.append(cities)
    if not sets or any(s != sets[0] for s in sets):
        raise ValueError("未取得同版 70 城总指数或不同表格冲突")
    result = {}
    for j, comparison in enumerate(("mom", "yoy")):
        bundle = dict(metric=metric, period=period, comparison=comparison, inputs=[
            dict(city=city, value=values[j], series=metric[3:]+"-"+comparison.upper(),
                 unit="指数", period=period, vintage=vintage) for city, values in sets[0].items()])
        calc.calculate(bundle)
        result[comparison] = bundle
    return result


def pbc_table(rows, metric, period):
    """Match flow rows or stock columns by their actual dated headings."""
    heading = rows[0][0]
    month = int(period[-2:])
    tag = period[:4] + "." + f"{month:02d}"
    if "社会融资规模增量统计表" in heading and metric in {"CN-TSF", "CN-GOV"}:
        labels, = [r for r in rows if r[0] == "社会融资规模增量" and "政府债券" in r]
        row, = [r for r in rows if r[0] == tag]
        column = labels.index("政府债券" if metric == "CN-GOV" else "社会融资规模增量")+1
        if not any("单位:亿元" in "".join(r) for r in rows):
            raise ValueError("缺少社融流量单位")
        return dict(value=numeric(row[column]), unit="亿元", basis="月增量")
    if "社会融资规模存量统计表" in heading and metric in {"CN-TSFSTOCK", "CN-TSFYOY"}:
        tags, = [r for r in rows if len(r) > 1 and r[1] in {period[:4]+".1", period[:4]+".01"}]
        labels, = [r for r in rows if r[0].startswith("项目") and "存量" in r]
        row, = [r for r in rows if r[0].startswith("社会融资规模存量AFRE")]
        index = 2*month-1
        if (tags[month] not in {tag, period[:4]+"."+str(month)}
                or labels[index:index+2] != ["存量", "增速(%)"]
                or not any("单位:万亿元" in "".join(r) for r in rows)):
            raise ValueError("社融存量月份、单位或列名变动")
        growth = metric == "CN-TSFYOY"
        return dict(value=numeric(row[index+int(growth)]), unit="%" if growth else "万亿元",
                    basis="存量同比" if growth else "月末存量")
    if "金融机构人民币信贷收支表" in heading and metric in {"CN-LOANBAL", "CN-HHBAL", "CN-CORPBAL"}:
        labels, = [r for r in rows if r[0].startswith("项目") and tag in r]
        if not any("单位:亿元" in "".join(r) for r in rows):
            raise ValueError("缺少人民币信贷收支表单位")
        sector = ""
        for row in rows:
            if "住户贷款" in row[0]:
                sector = "CN-HHBAL"
            elif "企(事)业单位贷款" in row[0]:
                sector = "CN-CORPBAL"
            elif re.match(r"\d+\.", row[0]):
                sector = ""
            if (metric == "CN-LOANBAL" and "各项贷款" in row[0]
                    or sector == metric and "中长期贷款" in row[0]):
                data = dict(value=numeric(row[labels.index(tag)]), unit="亿元", basis="人民币月末余额")
                if metric == "CN-CORPBAL":
                    data["sector"] = "enterprise-institution"
                return data
        raise ValueError("人民币信贷收支表未找到目标部门")


NBS_MONTH = {
    "CN-IP": ("规模以上工业增加值", 2, "%", "当月实际同比"),
    "CN-FAI": ("固定资产投资(不含农户)(亿元)", 4, "%", "累计同比"),
    "CN-REINV": ("房地产开发投资(亿元)", 4, "%", "累计同比"),
    "CN-AREA": ("新建商品房销售面积(万平方米)", 3, "万平方米", "年初至今"),
    "CN-SALES": ("新建商品房销售额(亿元)", 3, "亿元", "年初至今"),
    "CN-RETAIL": ("社会消费品零售总额(亿元)", 2, "%", "当月名义同比"),
    "CN-UR": ("全国城镇调查失业率(%)", 1, "%", "全国城镇当月"),
    "CN-CPI": ("居民消费价格", 2, "%", "当月同比"),
    "CN-PPI": ("工业生产者出厂价格", 2, "%", "当月同比"),
}


def monthly_table(rows, metric, period):
    label, column, unit, basis = NBS_MONTH[metric]
    month = int(period[-2:])
    if rules.combined_period(metric, period) and metric in {"CN-RETAIL", "CN-IP"}:
        column, basis = 4, "1—2月合并" + basis[2:]
    head = ["指标", f"{month}月", f"1—{month}月"]
    fields = ["绝对量", "同比增长(%)"] * 2
    matches = set()
    for i, row in enumerate(rows[:-1]):
        if row != head or rows[i+1] != fields:
            continue
        for data in rows[i+2:]:
            if len(data) != 5:
                break
            if re.sub(r"^[一二三四五六七八九十]+、", "", data[0]) == label:
                matches.add(numeric(data[column]))
    if len(matches) > 1:
        raise ValueError("不同表格的同一统计期数据冲突")
    if matches:
        return dict(value=matches.pop(), unit=unit, basis=basis)


PMI_COLUMNS = {
    "CN-PMI": ("中国制造业PMI及构成指数", "PMI"),
    "CN-OUTPUT": ("中国制造业PMI及构成指数", "生产"),
    "CN-ORDERS": ("中国制造业PMI及构成指数", "新订单"),
    "CN-FACTORYPRICE": ("中国制造业PMI其他相关指标情况", "出厂价格"),
    "CN-NONMFG": ("中国非制造业主要分类指数", "商务活动"),
}


def pmi_table(rows, metric, period):
    title, label = PMI_COLUMNS[metric]
    tag = f"{period[:4]}年{int(period[-2:])}月"
    hits = set()
    for i, row in enumerate(rows):
        if title not in row[0] or "季节调整" not in row[0]:
            continue
        headings = []
        for r in rows[i+1:]:
            if r[0].startswith("表"):
                break
            if r[0] == tag:
                if label not in headings or len(headings)+1 != len(r):
                    raise ValueError("PMI 目标列或表头不完整")
                hits.add(numeric(r[1+headings.index(label)]))
                break
            if len(r) > 1 and not re.match(r"\d{4}年", r[0]):
                headings.extend(c for c in r if c)
    if len(hits) != 1:
        raise ValueError("缺少对应 PMI 分项或不同版本冲突")
    return dict(value=hits.pop(), unit="点", original_unit="%", basis=title+"·"+label+"，季调，按指数点读取原数值")


def youth_rate(rows, text, period):
    """Only the monthly 16–24 rate excluding students, with a matching period in the same row/paragraph."""
    if period < "2023-12":
        return dict(missing=["不含在校生的青年失业率自 2023 年 12 月起单列，勿用旧口径拼接"])
    ages = MARKERS["CN-YOUTH"]
    label = rf"(?:不包?含在校生的?{ages}|{ages}\(不包?含在校生\))"
    measure = r"(?:城镇)?(?:青年)?(?:劳动力)?(?:调查)?失业率"
    values = set()
    # Official prose gives the three age groups in one ordered sentence in some releases.
    pattern = (label + r"(?:、25[-—–至~]29岁、30[-—–至~]59岁)?" + measure
               + r"(?:分别)?(?:为|:)(\d+(?:\.\d+)?)%")
    # In the NBS annual release the national monthly total is followed by
    # household-registration breakdowns and then the age breakdown. Only that
    # uninterrupted sequence may carry its month and scope across sentences.
    annual = text.startswith(period[:4]+"年国民经济")
    for line in text.splitlines():
        in_scope = False
        for sentence in re.split(r"[。;！？]", line):
            anchor = re.search(r"(?:^|,)(?:(\d{4})年)?(\d{1,2})月份?,?全国城镇", sentence)
            if anchor:
                year = anchor[1] or (period[:4] if annual else "")
                in_scope = f"{year}-{int(anchor[2]):02d}" == period
                sentence = sentence[anchor.end():]
            if not in_scope:
                continue
            if anchor and re.fullmatch(r"调查失业率为[\d.]+%", sentence):
                continue
            if re.fullmatch(r"(?:本地|外来)户籍劳动力调查失业率为[\d.]+%"
                            r"(?:,其中外来农业户籍劳动力调查失业率为[\d.]+%)?", sentence):
                continue
            hit = re.match(r"(?:其中,?)?"+pattern, sentence)
            if hit:
                values.add(numeric(hit[1]))
            in_scope = False
    columns = []
    for row in rows:
        if len(row) > 1 and row[0] in {"指标", "指标名称"}:
            month = rf"{period[:4]}年0?{int(period[5:])}月份?|{period[:4]}[.-]{period[5:]}"
            columns = [j for j, tag in enumerate(row) if re.fullmatch(month, tag)]
        if len(columns) == 1 and columns[0] < len(row) and re.fullmatch(
                rf"全国城镇{label}{measure}\(%\)", row[0]):
            values.add(numeric(row[columns[0]]))
    if len(values) != 1 or not 0 <= float(next(iter(values))) <= 100:
        return dict(missing=[WEB_FALLBACK["CN-YOUTH"]])
    return dict(observation=dict(value=values.pop(), unit="%", basis="全国城镇16至24岁劳动力调查失业率，不含在校生"))


def reserve_change(text, period):
    """Parse a single effective adjustment, not a weighted level, interest rate or announcement date."""
    effective = rf"(?:自|从|于)(?:{period_pattern(period)})起?,?"
    pattern = (effective + r"(下调|降低|提高|上调)([^,;。\n]{1,100}?)(?:人民币)?存款准备金率"
               r"(\d+(?:\.\d+)?)个百分点(\([^)\n]+\))?")
    hits = set(re.findall(pattern, text))
    if len(hits) != 1:
        return dict(missing=[WEB_FALLBACK["CN-RRR"]])
    direction, sector, magnitude, exclusions = hits.pop()
    if "外汇" in sector or not re.search("银行|金融机构|信用社|公司", sector):
        return dict(missing=[WEB_FALLBACK["CN-RRR"]])
    value = ("-" if direction in {"下调", "降低"} else "") + magnitude
    return dict(observation=dict(value=value, unit="个百分点", effective=period, institutions=sector+exclusions,
                                 basis="人民币存款准备金率调整幅度，上调为正、下调为负"))


def fiscal_deficit(text, period):
    """Budget reports combine two years, central/local breakdowns and deficit ratios."""
    year, stage = None, None
    hits = set()
    for line in text.splitlines():
        heading = re.fullmatch(r"(?:[一二三四五六七八九十]+、)?(\d{4})年(?:中央和地方|全国)"
                               r"(预算执行情况|预算草案|决算|预算)(?:报告)?。?", line)
        if heading:
            year, stage = heading.groups()
            continue
        explicit = re.match(r"(\d{4})年(?:全国)?(?:财政)?(?:预算|决算|赤字)", line)
        if explicit and explicit[1] != period:
            continue
        if year != period and not explicit:
            continue
        kind = stage if year == period else None
        if explicit:
            phase = re.search(r"决算|预算执行|预算草案|预算|安排", line)
            if phase:
                kind = "预算安排" if phase[0] == "安排" else phase[0]
        if not kind:
            continue
        national = r"全国(?:财政)?赤字(?:规模)?(?:安排|为|是|:)?"
        if re.match(r"(?:\d+\.)?全国一般公共预算", line) and "全国一般公共预算支出" in line:
            national += r"|(?:收支总量相抵,|。)赤字"
        for amount, unit in re.findall(r"(?:"+national+r")(\d+(?:\.\d+)?)(万?亿元)", line):
            hits.add((amount, unit, kind))
    if len(hits) != 1:
        return dict(missing=[WEB_FALLBACK["CN-DEFICIT"]])
    amount, unit, kind = hits.pop()
    return dict(observation=dict(value=amount, unit=unit, basis="全国财政赤字金额，"+kind))


def official_sentence(text, metric, period):
    if metric == "CN-TARGET":
        target = re.search(r"今年[^\n。]{0,12}主要预期目标是:(?:国内生产总值|经济)增长([^,;。\n]+)", text)
        if target and re.search(period+r"年[^。\n]{0,20}政府工作报告", text):
            return dict(target_text=target[1], review="保留区间或左右等限定，不取中点")
    if metric in {"CN-REVENUE", "CN-SPEND", "CN-LAND"}:
        window = rf"1[-—至]{int(period[-2:])}月,"
        total = re.search(window+r"[^\n]*?"+MARKERS[metric]+r"([\d.]+)亿元", text)
        if total:
            return dict(observation=dict(value=numeric(total[1]), unit="亿元", basis="年初至今累计"))
    if metric == "CN-CAPACITY":
        value = re.search(rf"(?:{period_pattern(period)}),?全国规模以上工业产能利用率为([\d.]+)%", text)
        if value:
            return dict(observation=dict(value=numeric(value[1]), unit="%", basis="当季产能利用率"))
    if metric in {"CN-LPR1", "CN-LPR5"}:
        # The date in a PBC LPR release is the observation date, unlike the posting
        # dates of monthly statistics. Never relax the period guard for other data.
        dates = re.findall(r"(\d{4})年(\d{1,2})月(?:(\d{1,2})日)?(?=[^。\n]{0,48}(?:LPR|贷款市场报价利率))", text)
        for year, month, day in dates:
            if datetime(int(year), int(month), int(day or 1)).strftime("%Y-%m") != period:
                raise ValueError("LPR 公告月份与统计期不符或混有多期报价")
        values = set(re.findall(r"(?<!\d)"+MARKERS[metric]+r"为([\d.]+)%", text))
        if dates and len(values) == 1:
            return dict(observation=dict(value=numeric(values.pop()), unit="%", basis=MARKERS[metric]))
        return dict(missing=["核对当月 LPR 公告日期、对应期限与报价"])
    if metric == "CN-RRR":
        return reserve_change(text, period)
    if metric == "CN-DEFICIT":
        return fiscal_deficit(text, period)
    growth = {
        "CN-CORECPI": ("核心CPI同比", "当月同比"),
        "CN-FAI": (r"全国固定资产投资\(不含农户\)[\d.]+亿元,同比", "累计同比"),
        "CN-MFG": (r"制造业投资(?:同比)?", "累计同比"),
        "CN-INFRA": (r"基础设施投资(?:\(口径详见附注\d+\))?同比", "含电热气水累计同比"),
        "CN-INFRAEX": (r"基础设施投资(?:\(不含电力、热力、燃气及水生产和供应业\))?同比", "不含电热气水累计同比"),
        "CN-PROFIT": (r"全国规模以上工业企业实现利润总额[\d.]+亿元,同比", "规上工业累计同比"),
        "CN-INVENTORY": (r"产成品存货[\d.]+万?亿元,(?:同比)?", "月末产成品存货同比"),
    }
    if metric in growth:
        label, basis = growth[metric]
        match = re.search(label+r"(上涨|增长|下降|下跌)([\d.]+)%", text)
        if match:
            value = ("-" if match[1] in {"下降", "下跌"} else "")+numeric(match[2])
            return dict(observation=dict(value=value, unit="%", basis=basis))
    return {}


def export_component(metric, period, amount, unit, text, region):
    members = re.search(re.escape(region)+r"包括:([^。\n]+)", text)
    basis = "当月货物出口美元金额" + ("，成员为"+members[1] if members else "")
    data = dict(component=dict(series=calc.LEVELS[metric], value=numeric(amount), period=period,
                               unit=unit, basis=basis), review="同比需上年同月同口径金额，核对区域成员")
    if metric != "CN-US" and not members:
        data["missing"] = ["缺少区域成员表注，先核实同口径"]
    return data


def trade_period(period, posted):
    tag = rf"{period[:4]}年0?{int(period[5:])}月份?(?!\d+日)"
    if posted:
        local = posted.astimezone(BJT)
        if (local.year - int(period[:4]))*12 + local.month - int(period[5:]) == 1:
            # "按美元计价，11月份我国..." is attributable only in a dated December release.
            tag += rf"|(?<=[按以]美元计价,)0?{int(period[5:])}月份?(?!\d+日)"
    return "(?:"+tag+")"


def trade_sentence(text, metric, period, posted):
    """Conservative fallback for public reports quoting Customs. Never take regional YoY as amount."""
    tag = trade_period(period, posted)
    hits = []
    for sentence in re.split(r"[。\n]", text.replace("。其中,", ",其中,")):
        if not re.search(tag, sentence) or re.search(
                r"预期|预测|预计|前值|累计|人民币|季调|服务贸易|前\d+个月|去年[按以]美元", sentence):
            continue
        if len(re.findall(r"\d+月份?", sentence)) != 1:
            continue
        # The country and currency must refer to the observation, not an unrelated headline.
        match = re.search(tag+r",?(?:[按以]美元计[价值]?,?)?(?:我国|中国|全国)(?:货物贸易)?(.+)", sentence)
        if not match:
            continue
        body = match[1]
        if metric in rules.TRADE:
            amount = re.match(r"对("+MARKERS[metric]+r")出口(?:金额|额|总值)?(?:为)?"
                              r"([\d,.]+)(千美元|万美元|百万美元|亿美元|美元)", body)
            if amount:
                hits.append(export_component(metric, period, amount[2], amount[3], text, amount[1]))
            continue
        if not body.startswith(("进出口", "出口", "进口")):
            continue
        pattern = (r"(?:^|[,;])(?:其中,?)?" + MARKERS[metric] + r"(?:金额|额|总值)?(?:为)?"
                   r"(?:[\d,.]+(亿美元|万美元|美元),?)?同比(增长|增加|下降|减少|下跌|上涨)([\d.]+)%")
        for hit in re.finditer(pattern, body):
            # An unlabeled "出口" after a partner/subgroup total belongs to that
            # subgroup, even when the sentence starts with China's national total.
            prefix = body[:hit.start()].removeprefix("进出口")
            if re.search(r"进出口|(?:对|与|向|从)[^,;]+(?:进口|出口|贸易)|分地区|分国别", prefix):
                break
            unit, direction, value = hit.groups()
            if unit or re.search(r"[按以]美元计", sentence):
                signed = ("-" if direction in {"下降", "减少", "下跌"} else "") + numeric(value)
                hits.append(dict(observation=dict(value=signed, basis="美元当月同比", unit="%")))
    if hits and all(item == hits[0] for item in hits):
        return hits[0]
    return dict(missing=["未确认唯一的当月美元口径，请回查海关原表或具名同口径公开网页"])


def monthly_flow(text, metric, period):
    """Prefer an explicit national monthly release. Do not reuse a YTD or stock figure."""
    month = rf"0?{int(period[5:])}月份?"
    title = r"金融市场运行情况" if metric == "CN-TREASURY" else r"(?:金融统计数据报告|新增人民币贷款情况)"
    if not re.search(period[:4] + "年" + month + title, text):
        return None
    prefix = rf"(?:^|。)(?:{period[:4]}年)?{month},?"
    if metric == "CN-TREASURY":
        hits = set(re.findall(prefix + r"债券市场共发行各类债券[\d.]+万?亿元[。,]\s*"
                              r"(?:其中,?)?国债发行([\d.]+)(万?亿元)", text, re.M))
        if len(hits) == 1:
            amount, unit = hits.pop()
            return dict(value=numeric(amount), unit=unit, basis="国债当月发行额",
                        review="核实月报统计范围与所需国债类别一致")
        return None
    amount = r"(增加|减少)([\d.]+)(万?亿元)"
    start = prefix + r"人民币贷款" + amount
    if metric != "CN-LOANS":
        sector = "住户" if metric == "CN-HH" else r"企\(事\)业单位"
        start += (r"(?:,同比[^。\n]+)?。\s*分部门看,?(?:[^。\n]*?;)?"
                  + sector + r"贷款[^;。\n]*?中长期贷款" + amount)
    hits = {m.groups()[-3:] for m in re.finditer(start, text, re.M)}
    if len(hits) == 1:
        direction, value, unit = hits.pop()
        result = dict(value=("-" if direction == "减少" else "") + numeric(value),
                      unit=unit, basis="人民币贷款当月新增")
        if metric == "CN-CORP":
            result["sector"] = "enterprise-institution"
        return result


def observations(lines, metric, period, vintage, posted=None):
    rows = [list(map(compact, line.split("\t"))) for line in lines]
    text = "\n".join(compact(line) for line in lines)
    if metric in FLOW_REPOSTS:
        direct = monthly_flow(text, metric, period)
        if direct:
            return dict(observation=direct)
    if metric in calc.HOUSING:
        return dict(calculator_inputs=city_inputs(lines, metric, period, vintage))
    if metric in PMI_COLUMNS:
        return dict(observation=pmi_table(rows, metric, period))
    if metric == "CN-YOUTH":
        return youth_rate(rows, text, period)
    if metric in NBS_MONTH:
        item = monthly_table(rows, metric, period)
        if item:
            return dict(observation=item)
    if metric == "CN-FXRES":
        reserve = re.search(rf"(?:{period_pattern(period)})末,?我国外汇储备规模为([\d.]+)亿美元", text)
        if reserve:
            return dict(observation=dict(value=numeric(reserve[1]), unit="亿美元", basis="月末外汇储备"))
    if metric in {"CN-GDP", "CN-NOMGDP"}:
        for i, row in enumerate(rows):
            if row[0] == "GDP" and i >= 2 and "绝对额(亿元)" in rows[i-2] and "比上年同期增长(%)" in rows[i-2]:
                q = int(period[-1])
                caption = rows[i-3][0] if i >= 3 else ""
                if not re.search(rf"(?:{period_pattern(period)})(?:GDP|国内生产总值)", caption):
                    raise ValueError("GDP 表题未明确指定年份、季度和单季口径")
                if rows[i-1][0] not in (str(q)+"季度", "一二三四"[q-1]+"季度"):
                    raise ValueError("当季列与统计期不符")
                if len(row) == 5 and (len(rows[i-1]) != 4 or rows[i-1][2] != rows[i-1][0]):
                    raise ValueError("GDP 总量和增速列季度不一致")
                if len(row) not in {3, 5} or "增长速度按不变价计算" not in text:
                    raise ValueError("GDP 表列或核算口径变化")
                if metric == "CN-GDP":
                    return dict(observation=dict(value=numeric(row[3] if len(row) == 5 else row[2]), unit="%", basis="实际同比"))
                return dict(component=dict(value=numeric(row[1]), unit="亿元", period=period,
                                            series="NOMINAL-GDP", basis="当季现价GDP"))
    if metric in {"CN-TSF", "CN-GOV", "CN-TSFSTOCK", "CN-TSFYOY", "CN-LOANBAL", "CN-HHBAL", "CN-CORPBAL"}:
        item = pbc_table(rows, metric, period)
        if item:
            return dict(observation=item)
    if metric in {"CN-M1", "CN-M2"}:
        found = re.search(rf"\({metric[3:]}\)余额[\d.]+万亿元,同比(增长|下降)([\d.]+)%", text)
        if found:
            return dict(observation=dict(value=("-" if found[1] == "下降" else "")+numeric(found[2]), unit="%", basis="余额同比"))
    if metric in calc.LOANS:
        # One release often gives YTD only. Preserve reported units and never
        # assume that a rounded flow is exact enough to difference.
        marker = {"CN-LOANS": r"人民币贷款", "CN-HH": r"住户贷款[^;。]*?中长期贷款",
                  "CN-CORP": r"企(?:\(事\))?业单位贷款[^;。]*?中长期贷款"}[metric]
        for line in text.splitlines():
            if "人民币贷款" not in line or "分部门看" not in line:
                continue
            amount = re.search(marker+r"(增加|减少)([\d.]+)(万?亿元)", line)
            if amount and re.match(r"(?:\d{4}年)?(?:前[一二三四五六七八九十0-9]+个月|上半年|前三季度|全年)", line):
                value = ("-" if amount[1] == "减少" else "")+numeric(amount[2])
                return dict(component=dict(value=value, unit=amount[3], period=period, series=calc.LOANS[metric]),
                            missing=["仅有累计流量，待核实精度、部门和上月同版数据，禁止用余额差"])
    if metric in calc.OPERATIONS or metric in {"CN-ON", "CN-REPO7"}:
        if "公开市场业务交易公告" not in text or "买断式逆回购" in text:
            raise ValueError("非同口径常规逆回购公告")
        if not re.search(rf"(?:{period_pattern(period)})[^\n。]{{0,75}}开展了?[\d.]+亿元(?:隔夜|\d+天期)逆回购", text):
            raise ValueError("公告中的操作日期与指定日期不符，实际到期量需回查前期公告")
        # Multiple tenors can share a single verb. Do not assume that a second
        # date or a maturity in the same document belongs to today's issuance.
        dates = {(int(y or period[:4]),int(m),int(d)) for y,m,d in
                 re.findall(r"(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日", text)}
        dates.update(tuple(map(int, s.split("-"))) for s in re.findall(r"\d{4}-\d\d-\d\d", text))
        if dates - {tuple(map(int, period.split("-")))}:
            return dict(missing=["公告涉及多个日期，请逐笔区分历史、当日和到期操作"])
        if metric in calc.OPERATIONS:
            deals = [dict(value=numeric(v), unit="亿元", tenor=t) for v, t in
                     re.findall(r"(?:开展了?|和|及|、)([\d.]+)亿元(隔夜|\d+天期)逆回购", text)]
            if len(deals) != len(re.findall(r"亿元[^\n。，,；;亿逆]{0,12}逆回购", text)) or not deals:
                return dict(missing=["常规逆回购存在未匹配期限或金额，不得计作完整操作量"])
            result = dict(operations=deals, review="逐笔核对起息、实际到期、节假日和完整性，勿由期限推定到期日")
            if metric == "CN-OMOOUT":
                result["missing"] = ["仅见交易记录，实际到期日未核对"]
            return result
        tenor = "隔夜" if metric == "CN-ON" else "7天"
        if (period >= rules.POLICY_SWITCH.isoformat()) != (metric == "CN-ON") or "固定利率" not in text:
            raise ValueError("固定利率制度或期限不符")
        for i, row in enumerate(rows):
            if i and row[0] == tenor and "操作利率" in rows[i-1]:
                rate = row[rows[i-1].index("操作利率")]
                if rate.endswith("%"):
                    return dict(observation=dict(value=numeric(rate[:-1]), unit="%", basis=tenor+"固定利率"))
        raise ValueError("缺少对应期限的固定操作利率列")
    if metric in {"CN-INFRA", "CN-INFRAEX"}:
        # Explicit scope only. An unanchored 包括 also matches 不包括.
        scope = r"基础设施投资(?:\(|:)?"
        utility = r"电力、热力(?:生产和供应业)?[、,]燃气(?:生产和供应业)?[及、,]水"
        excluded = re.search(scope+r"(?:不含|不包括|未包括|不包含|剔除)"+utility, text)
        included = re.search(scope+r"(?:包括|包含|含)"+utility, text)
        if bool(included) == bool(excluded) or bool(included) != (metric == "CN-INFRA"):
            raise ValueError("基建含电热气水口径或剔除口径未得到原文确认，核实可比金额后再计算")
    if metric in rules.TRADE | {"CN-IMPORT", "CN-EXPORT"}:
        if "美元" not in text:
            raise ValueError("海关总表必须为美元值")
        if not any("进出口" in r and "出口" in r and "进口" in r for r in rows):
            return trade_sentence(text, metric, period, posted)
        if metric in rules.TRADE:
            region, = [r for r in rows if any(re.fullmatch(MARKERS[metric], c) for c in r[:2])]
            name = next(i for i, c in enumerate(region[:2]) if re.fullmatch(MARKERS[metric], c))
            unit = re.search(r"单位[:∶]?(千美元|万美元|百万美元|亿美元|美元)", text)
            m = int(period[-2:])
            # Only the exact monthly amount pairs preceding the cumulative
            # growth fields are supported, even if a new layout looks similar.
            header, = [i for i,r in enumerate(rows) if "出口" in r and "进口" in r and "进出口" in r
                       and f"{m}月" not in r]
            groups = [c for c in rows[header] if c in {"进出口", "出口", "进口"}]
            labels = [c for c in rows[header+1] if c]
            if (not unit or groups != ["进出口", "出口", "进口"] or len(labels) < 6
                    or not all(labels[i] == f"{m}月" and re.fullmatch(rf"1[至—-]{m}月(?:累计)?", labels[i+1])
                               for i in (0, 2, 4))):
                raise ValueError("缺少海关分国别月度金额列或币种单位")
            return export_component(metric, period, region[name+3], unit[1], text, region[name])
        for i, row in enumerate(rows):
            if period.replace("-", ".") in row and "第二行数字为与去年同期比" in text:
                start = row.index(period.replace("-", ".")) + 1
                columns = ["进出口", "出口", "进口"]
                if (not any(r[start:start+3] == columns and r[start-1] == "年月" and "1至当月累计" in r
                            for r in rows[:i]) or rows[i+1][start-1]):
                    raise ValueError("未核实海关当月金额与增速列序，请查美元月表")
                j = start + (1 if metric == "CN-EXPORT" else 2)
                return dict(observation=dict(value=numeric(rows[i+1][j]), basis="美元当月同比", unit="%"))
    if metric == "CN-SPECIAL":
        for line in text.splitlines():
            if re.search(rf"{period[:4]}年0?{int(period[-2:])}月,全国发行新增地方政府债券", line):
                amounts = re.findall(r"专项债券([\d.]+)亿元", line)
                if len(amounts) == 3:
                    return dict(special_bonds=dict(zip(("new", "refinancing", "gross"), amounts)), unit="亿元")
    if metric == "CN-TREASURY":
        amount = re.search(r"实际发行(?:面值金额|金额|额)([\d.]+)亿元", text)
        if amount:
            return dict(issue_amount=dict(value=numeric(amount[1]), unit="亿元"), review="核实实际发行日、批次及当月全部发行")
    return official_sentence(text, metric, period)


# Publication timestamps must come from the actual release or the public poll, never the URL.
STAMP = r"20\d\d[-/年]\d{1,2}[-/月]\d{1,2}日?(?:[T ]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)?)?"


def published(text, china=True):
    match = re.search(STAMP, text)
    if not match:
        return None
    value = re.sub(r"[/年月]", "-", match[0]).replace("日", "").replace("Z", "+00:00")
    parts = re.split("[ T]", value, maxsplit=1)
    d = datetime.strptime(parts[0], "%Y-%m-%d").date()
    moment = datetime.fromisoformat(d.isoformat()+"T"+(parts[1] if len(parts) > 1 else "23:59:59"))
    if not moment.tzinfo:
        if not china:
            return None
        moment = moment.replace(tzinfo=BJT)
    return moment


def survey(lines, metric, period, posted, released):
    """Identify poll evidence separately from eligibility and keep every source independent."""
    text = "\n".join(lines)
    sample = re.search(r"\d+\s*(?:位|家|名|个)\s*(?:首席经济学家|经济学家|分析师|机构|专家)|\d+ (?:economists|analysts)", text, re.I)
    freeze = re.search(r"(?:调查截止|调研截止|调查截至|调查结束|封卷|截样|poll closed)(?:时间)?[为至：: ]*("+STAMP+r")", text, re.I)
    frozen = (published(freeze[1], china="poll closed" not in freeze[0].lower())
              if freeze and ":" in freeze[1] else None)
    year = period[:4]
    if "Q" in period:
        q = int(period[-1])
        target = rf"(?<!前)[{q}{'一二三四'[q-1]}]季度|Q{q}|{['first','second','third','fourth'][q-1]}[ -]quarter"
    else:
        m = int(period[-2:])
        target = rf"(?<![\d—至-])0?{m}月(?!\d+日)|{datetime(2000,m,1):%B}\b"
        if rules.combined_period(metric, period):
            target = (r"(?<!\d)0?1月?\s*[-–—至~]\s*0?2月|前两个月|"
                      r"January\s*(?:-|–|—|and|to|through)\s*February|first two months")
    forecast = r"预期|预测|中位数|均值|forecast|expected|poll|median"
    hits = []
    for line in lines:
        for sentence in re.split(r"。|；|(?<=\.)\s+", normalize("NFKC", line)):
            unit_pattern = r"\b[1-9]\d(?:\.\d+)?\b|(?<!\d)\d{2}\.\d+" if metric == "CN-PMI" else r"\d\s*(?:%|percent)"
            if not (re.search(SURVEYS[metric], sentence, re.I) and re.search(target, sentence, re.I)
                    and re.search(forecast, sentence, re.I) and re.search(unit_pattern, sentence, re.I)):
                continue
            if metric == "CN-EXPORT" and (not re.search(r"美元|U\.?S\.? dollars?|USD", sentence, re.I)
                                          or re.search(r"进[、和与]?出口|进口|\bimports?\b|trade balance", sentence, re.I)):
                continue
            if metric != "CN-PMI" and not re.search(r"同比|year.on.year|year.earlier|annual", sentence, re.I):
                continue
            if re.search(r"核心CPI|core CPI|名义GDP", sentence, re.I) or (metric=="CN-PMI" and re.search(r"财新|RatingDog", sentence, re.I)):
                continue
            if "累计同比" in sentence and not rules.combined_period(metric, period):
                continue
            if re.search(r"20\d\d", sentence) and year not in sentence:
                continue
            hits.append(sentence.strip()[:500])
    end_month = q*3 if "Q" in period else m
    method = re.search(r"中位数|中值|均值|平均数|\bmedian\b|\baverage\b|mean forecast", "\n".join(hits), re.I)
    checks = {
        "具名调查": re.search(r"调查|调研|poll|survey", text, re.I),
        "调查公开时刻早于首次发布": posted and posted < released,
        "统计期和预期口径": hits and (any(year in hit for hit in hits) or (
            posted and 0 <= 12*(released.year-int(year))+released.month-end_month <= 2
            and abs(12*(posted.year-int(year))+posted.month-end_month) <= 2)),
        "调查样本": sample, "统计方法": method,
        "调查截止时刻不晚于公开时刻": frozen and posted and frozen <= posted,
    }
    core = (checks["具名调查"] and checks["调查公开时刻早于首次发布"]
            and checks["统计期和预期口径"] and not (freeze and (not frozen or frozen > posted)))
    grade = "A" if core and all(checks.values()) else "B" if core else "C"
    return dict(candidates=list(dict.fromkeys(hits)), missing=[k for k, v in checks.items() if not v],
                survey_grade=grade, eligible=grade in {"A", "B"}, allow_surprise=grade == "A",
                sample=sample[0] if sample else None, method=method[0] if method else None,
                frozen=frozen.isoformat() if frozen else None)


def validate_request(metric, period, released):
    if metric not in MARKERS:
        raise ValueError("请按目录改用指定市场脚本、计算器或手动引用")
    if metric in {"CN-GDP", "CN-NOMGDP", "CN-CAPACITY"}:
        if not re.fullmatch(r"[12]\d{3}Q[1-4]", period):
            raise ValueError("expected YYYYQn")
    elif metric in {"CN-TARGET", "CN-DEFICIT"}:
        if not re.fullmatch(r"[12]\d{3}", period):
            raise ValueError("expected YYYY")
    elif metric in {"CN-REPO7", "CN-ON", "CN-RRR", *calc.OPERATIONS}:
        calc.day(period)
    else:
        calc.day(period+"-01")
        if metric in rules.COMBINED | {"CN-INVENTORY"} and period.endswith("-01") and period >= "2012-01":
            raise ValueError("核查 1—2 月合并发布制度，不能自动构造 1 月值")
    if released is not None and (metric not in SURVEYS or not released.tzinfo):
        raise ValueError("仅限七项调查，需提供带时区的实际或计划首次发布时刻")


def read_release(metric, period, url, directory, released=None, xls_file=None, retrieved=None):
    pages = catalog()[metric]["public_pages"]
    host = urlsplit(url).hostname or ""
    page = MOF if metric == "CN-TREASURY" and not host.endswith(".pbc.gov.cn") else pages[0]
    public_url(url, page, released is not None, metric)
    source = dict(url=url)
    if host in FLOW_REPOSTS.get(metric, ()):
        source.update(source="secondary", original_publisher="中国人民银行")
    if xls_file is not None:
        parsed = urlsplit(url)
        if (page != GACC or released or not customs_url(url)
                or not parsed.path.lower().endswith((".xls",".htm",".html"))
                or re.search(r"/index\w*\.html?$", parsed.path, re.I) or not retrieved or not retrieved.tzinfo):
            raise ValueError("本地 XLS 只接受海关总署公开附件或具体原文网址，需原始检索时间和时区")
        imported = datetime.now(timezone.utc)
        if retrieved > imported or retrieved.astimezone(BJT).strftime("%Y-%m") < period:
            raise ValueError("海关原始检索时间晚于导入时刻或早于统计月")
        path = Path(xls_file)
        if not path.is_file() or path.stat().st_size > XLS_LIMIT:
            raise ValueError("需要不超过 8 MB 的海关 XLS 原件")
        with path.open("rb") as f:
            raw = f.read(XLS_LIMIT+1)
        source.update(retrieved=retrieved.isoformat(), local_import=True, imported_at=imported.isoformat(),
                      xls_sha256=sha256(raw).hexdigest())
        article = None
    else:
        raw = fetch(url)
        source["retrieved"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        article = Release(raw) if not raw.startswith(b"\xd0\xcf") else None
    if page == GACC and not released and not customs_url(url):
        if not article or not re.search(r"海关总署|据海关统计", compact("".join(article.lines))):
            raise ValueError("须明确转引海关总署的公开原文")
        source.update(source="secondary", original_publisher="海关总署")
    lines = article.lines if article else trade_sheet(raw)
    if page == GACC and not released and article and article.attachments:
        link, = set(public_url(urljoin(url, link), page) for link in article.attachments)
        if not customs_url(link):
            raise ValueError("只自动读取海关原始附件，其他公开来源须人工核查")
        source["attachment"] = link
        # The sheet itself must establish the requested period and units.
        sheet = fetch(link)
        lines = trade_sheet(sheet)
        source["xls_sha256"] = sha256(sheet).hexdigest()
        source["retrieved"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not lines or not re.search(r"\d", "\n".join(lines)):
        raise ValueError("无可核验正文或表格，可能为动态页面")
    dates = []
    if article:
        china = urlsplit(url).hostname not in {"www.reuters.com", "www.chinadaily.com.cn"}
        dates = [published(x, china) for x in article.dates]
        if not any(dates) or not any(":" in x for x in article.dates):
            for line in article.lines[:25]:
                if re.search(r"发布时间|发布日期|文章来源|(?:第一财经|海关总署)\s*20\d\d|^20\d\d[-/]\d+[-/]\d+\s+\d\d:\d\d", line):
                    stamp = published(line, china)
                    if stamp and re.search(r"\d\d:\d\d", line):
                        dates = [d for d in dates if d and d.date() != stamp.date()]
                    dates.append(stamp)
    posted = max((d for d in dates if d), default=None)
    source["published"] = posted.isoformat() if posted else None
    text = "\n".join(lines)
    digest = sha256(text.encode()).hexdigest()[:16]
    if released is not None:
        source.update(survey(lines, metric, period, posted, released))
        if not source["candidates"] and not re.search(r"调查|调研|poll|survey", text, re.I):
            raise ValueError("未识别调查正文，查公开具名调查原件")
    else:
        pat = period_pattern(period)
        if len(period) == 7 and posted and page == NBS:
            m = int(period[-2:])
            diff = 12*(posted.year-int(period[:4])) + posted.month-m
            if 0 <= diff <= 2 and re.search(rf"(?<!\d)0?{m}月份", compact(lines[0])):
                pat += rf"|(?<!\d)0?{m}月(?!\d+日)"
        if metric == "CN-TREASURY":
            pat += rf"|{period[:4]}年0?{int(period[-2:])}月\d+日(?:开始计息|发行)"
        if page == GACC:
            pat += "|" + trade_period(period, posted)
        if metric in {"CN-LPR1", "CN-LPR5"}:
            pat += rf"|{period[:4]}年0?{int(period[5:])}月\d{{1,2}}日(?=[^。\n]{{0,48}}(?:LPR|贷款市场报价利率))"
        if metric == "CN-YOUTH" and compact(lines[0]).startswith(period[:4]+"年国民经济"):
            pat += rf"|(?<!\d)0?{int(period[5:])}月份"
        if len(period) == 7:
            title = compact(lines[0])
            if (re.search(r"20\d\d年(?:1[-—至~])?\d{1,2}月(?!\d+日)", title)
                    and not re.search(period_pattern(period), title)):
                raise ValueError("发布标题与指定统计期不符")
        if "Q" in period and re.search(r"\d{4}年(?:第)?[一二三四1-4]季度", compact(lines[0])):
            if not re.search(pat, compact(lines[0])):
                raise ValueError("季度标题与指定统计期不符")
        if not any(re.search(pat, compact(cell)) for line in lines for cell in line.split("\t")):
            raise ValueError("未找到指定统计期，不能用当前版替代")
        source.update(observations(lines, metric, period, digest, posted))
        hits = list(dict.fromkeys(line for line in lines if re.search(MARKERS[metric], compact(line), re.I)))
        source["evidence"] = [line[:450] for line in hits[:6]]
        if not any(k in source for k in ("observation", "component", "operations", "calculator_inputs",
                                         "special_bonds", "issue_amount", "target_text", "missing")):
            if not hits or not any(re.search(r"\d+(?:\.\d+)?(?:%|万?亿元|亿美元|万平方米|个百分点)", compact(s)) for s in lines):
                raise ValueError("缺少可核验的指标、数值或单位，请核对发布正文和表头")
            source["review"] = "仅定位正文，未自动确认目标列、统计期、单位及版本"
            source["missing"] = ["逐项核对原文"]
    if rules.combined_period(metric, period):
        source["window"] = "jan-feb"
    path = Path(directory) / f"{metric}-{period}-{sha256(url.encode()).hexdigest()[:12]}.txt"
    with path.open("x", encoding="utf8") as out:
        out.write(text)
    source["artifact"] = str(path)
    return source


def collect(metric, period, urls, directory, released=None, *, xls_file=None, retrieved=None):
    route = catalog().get(metric, {})
    report = dict(metric=metric, period=period, candidate_only=True, route=route, sources=[], errors=[])
    try:
        validate_request(metric, period, released)
        if not urls:
            raise ValueError("请从目录定位具体期次，提供 --url，首页或检索摘要不能代替发布原件")
        if (xls_file is None) != (retrieved is None) or (xls_file is not None and len(urls) != 1):
            raise ValueError("本地导入请同时提供 --xls-file、--retrieved 和一条 --url")
        for i, url in enumerate(dict.fromkeys(urls), 1):
            try:
                report["sources"].append(read_release(metric, period, url, directory, released, xls_file, retrieved))
            except (OSError, HTTPException, ValueError, ArithmeticError, IndexError) as exc:
                report["errors"].append(f"来源 {i}：{exc}")
    except ValueError as exc:
        report["errors"].append(str(exc))
    report["needs_web_check"] = bool(report["errors"] or any(s.get("missing") for s in report["sources"]))
    if released is not None:
        report["first_release"] = released.isoformat()
        report["survey_status"] = "candidate" if any(s.get("eligible") for s in report["sources"]) else "暂缺"
    if report["needs_web_check"]:
        if released:
            report["fallback"] = "同口径具名事前调查缺少样本、方法或冻结时刻时按 B 级保留；仅 A 级可算预期差。首发后资料、机构自预测只作线索"
        elif metric in rules.TRADE | {"CN-IMPORT", "CN-EXPORT"}:
            report["fallback"] = ("先查海关公开数据，直连失败可用 --xls-file、--retrieved 和海关原始 --url 导入原表。"
                                  "仍缺则用 --url 查具名转引海关的公开网页。"
                                  + ("分地区出口取两年同月美元金额，核实成员后复算。" if metric in rules.TRADE
                                     else "全国总表取美元当月同比。"))
        else:
            report["fallback"] = route.get("guidance") or route.get(
                "web_fallback", "查官方发布页和统计表，核对版本、统计期和单位；没有同口径证据则标暂缺")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--catalog", action="store_true")
    cli.add_argument("metric", nargs="?", choices=sorted(catalog()))
    cli.add_argument("--period", help="YYYY, YYYYQn, YYYY-MM or YYYY-MM-DD")
    cli.add_argument("--url", action="append", help="Public release URL. Repeat to keep distinct sources.")
    cli.add_argument("--output-dir", type=Path, help="Existing temporary directory")
    cli.add_argument("--consensus", action="store_true", help="Read public pre-release poll articles")
    cli.add_argument("--released", type=datetime.fromisoformat, help="First release time incl. UTC offset")
    cli.add_argument("--xls-file", type=Path, help="Original public Customs XLS, with one matching --url")
    cli.add_argument("--retrieved", type=datetime.fromisoformat, help="Original XLS retrieval time incl. UTC offset")
    args = cli.parse_args()
    if args.catalog:
        print(json.dumps(catalog(), ensure_ascii=False, indent=2))
        sys.exit(0)
    if not args.metric or not args.period or not args.output_dir or not args.output_dir.is_dir():
        cli.error("provide a metric, --period and existing --output-dir")
    if args.consensus != bool(args.released):
        cli.error("use --consensus and --released together")
    report = collect(args.metric, args.period, args.url, args.output_dir, args.released,
                     xls_file=args.xls_file, retrieved=args.retrieved)
    print(json.dumps(report, ensure_ascii=False, allow_nan=False))
    sys.exit(2 if report["needs_web_check"] else 0)
