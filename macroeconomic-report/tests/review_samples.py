"""Synthetic inputs, never production reports. All quotes and releases are fictional."""

import json
import sys
from pathlib import Path

# Support discovery from either the repository or the skill directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import review_record as rr
from scripts.validate_report import CDN, ECONOMIES, inspect_html

ROOT = Path(__file__).resolve().parents[1]
TASK = "T1"
QUESTION = "就业趋势及长端利率变化如何影响美债期限结构？"
AS_OF = "2025-02-08 00:00 UTC"
RAW = (ROOT / "assets/report.js").read_text()
EXTRA = [
    "US-GDP",
    "US-SEP-GDP",
    "US-SEP-PCE",
    "US-PCE",
    "US-COREPCE",
    "US-CPI",
    "US-CORECPI",
    "US-PRIVATE",
    "US-REV1",
    "US-REV2",
    "US-UR",
    "US-AHE",
    "US-DEFICIT",
    "US-ISSUE",
]
HEAD = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>曲线的两端 · 合成研究样本</title>
<style>
*{box-sizing:border-box}body{margin:auto;max-width:950px;padding:3vw;color:#162b37;font:16px/1.7 system-ui}
h1,h2,h3{line-height:1.4}h1{font-size:clamp(26px,4vw,40px)}h2{margin-top:2em}
p,li,small,code,a,td,th{overflow-wrap:anywhere}p,ol,figure{max-width:740px;margin:1em auto}
small,footer{color:#476172}a{color:#00695d}li{margin:0 0 12px}ol{padding-left:1.6em}
#review-status{font-weight:bold;color:#004c46;border-block:1px solid;padding:.5em 0}
#review-trail{font-size:14px}#review-trail li{border-top:1px solid #ccd6d9;padding-top:.7em;break-inside:avoid}
code{font-size:12px}figure{margin-inline:auto}[data-chart]{height:260px}
table{border-collapse:collapse;font-size:12px}th,td{padding:6px;border-bottom:1px solid #bdcbd2}
.scroll{overflow:auto}button,input,select{font:inherit;margin:2px;padding:4px;max-width:100%}
.is-highlighted{background:#ffe487}[hidden]{display:none!important}
@media print{body{color:black;background:white;padding:0}.controls{display:none}
.scroll{overflow:visible}table{table-layout:fixed;width:100%;font-size:8pt}td,th{padding:2px}tr{break-inside:avoid}h2,h3{break-after:avoid}}
</style></head><body><header><small>验收用虚构材料　·　时间均为模拟值，数据截至 2025-02-08 00:00 UTC</small>
<h1>曲线的两端为何走出了不同方向</h1></header>"""


def scope(long=False):
    return {
        "mode": "topic",
        "metrics": ["US-NFP"] + (EXTRA if long else []),
        "critical": ["US-NFP"],
        "asOf": AS_OF,
        "flags": ["divergent"],
        "confidence": "低",
    }


def row(
    key,
    metric,
    name,
    period,
    value,
    unit,
    role="current",
    status="verified",
    source="M",
    inputs="",
    released=None,
    public_url=None,
    series=None,
):
    econ = ECONOMIES[metric.split("-")[0]]
    attrs = f'id="audit-{key}" data-audit-row data-metric="{metric}" data-role="{role}" data-status="{status}" data-economy="{econ}"'
    if series:
        attrs += f' data-series="{series}"'
    display = {"verified": "已核验", "revised": "修订值", "preliminary": "初值", "missing": "暂缺"}[status]
    org = "合成材料"
    if status == "missing":
        text, basis, origin = "暂缺", "无可靠公布前调查或同版证据", "—"
    else:
        released = released or "2025-02-07 22:00 UTC"
        text, basis = str(value) + unit, "合成值，时间为模拟发布与检索"
        if key in ("P", "Pprev"):
            attrs += ' data-input-kind="forward-pricing"'
            basis = "额外输入，指标号只标所属政策维度，非政策目标或调查快照"
        attrs += f' data-unit="{unit}" data-released="{released}"'
        if inputs:
            attrs += f' data-source="derived" data-inputs="{inputs}"'
            basis, org = "同交易日之差，百分数之差乘100", "自行计算"
            origin = " ".join(f'<a href="#audit-{x}">[{x}]</a>' for x in inputs.split())
        else:
            attrs += ' data-access="free-anonymous"'
            url = public_url or "https://www.federalreserve.gov/"
            origin = f'<a href="{url}">模拟来源 source.txt {source}，仅验证链接格式</a>'
    cells = [key, econ, name, period, text, basis, display, org, origin, AS_OF]
    return f"<tr {attrs}>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


def make_rows(long=False, no_chart=False, wrong=False):
    rows = [
        row(
            "N",
            "US-NFP",
            "就业新增",
            "2024-10" if wrong else "2025-01",
            12,
            "万人",
            status="preliminary",
            source="A",
            released="2025-02-07 14:00 UTC",
        ),
        row("Q", "US-NFP", "就业调查", "2024-10" if wrong else "2025-01", None, "", "consensus", "missing"),
    ]
    if not no_chart:
        for k, month, n in [("Nov", "11", 16), ("Dec", "12", 17)]:
            rows.append(
                row(
                    k,
                    "US-NFP",
                    "就业新增",
                    "2024-" + month,
                    n,
                    "万人",
                    "history",
                    "revised",
                    "A",
                    released="2025-02-07 14:00 UTC",
                )
            )
            rows.append(
                row(
                    k + "old",
                    "US-NFP",
                    "当次公告所列修订前值",
                    "2024-" + month,
                    20 if k == "Nov" else 22,
                    "万人",
                    "input",
                    source="A",
                    released="2025-02-07 14:00 UTC",
                )
            )
        for k, metric, name, num, prev, unit in [
            ("D", "US-ISSUE", "净发行", 70, 45, "单位"),
            ("P", "US-FFHIGH", "远期短端政策利率定价（补充输入，非目标上限）", 4.30, 4.10, "%"),
        ]:
            for suffix, v, label in [("", num, "本周"), ("prev", prev, "上周")]:
                rows.append(
                    row(
                        k + suffix,
                        metric,
                        label + name,
                        "2025-02-07 周报" + label,
                        v,
                        unit,
                        "input",
                        source=k,
                    )
                )
    markets = [
        ("U2", "US2", "美债2年", 4, 4),
        ("U10", "US10", "美债10年", 4.2, 4.4),
        ("R", "TIPS", "美国10年实际收益率", 1.9, 2.1),
        ("J", "JP10", "日债10年", 1.2, 1.3),
        ("Y", "USDJPY", "美元兑日元", 150, 148),
        ("E", "EURUSD", "欧元兑美元", 1.08, 1.09),
        ("S", "SLOPE", "美债斜率", 20, 40),
        ("X", "SPREAD", "美日利差", 300, 310),
    ]
    for suffix, day, role in [("0", "03", "history"), ("", "07", "current")]:
        if no_chart and suffix:
            continue
        for k, code, name, first, last in markets:
            unit = "bp" if k in ("S", "X") else "点" if k in ("Y", "E") else "%"
            deps = f"U10{suffix} U2{suffix}" if k == "S" else f"U10{suffix} J{suffix}" if k == "X" else ""
            rows.append(
                row(
                    k + suffix,
                    "XA-" + code,
                    name,
                    "2025-02-" + day,
                    first if suffix else last,
                    unit,
                    role,
                    "missing" if no_chart else "verified",
                    inputs=deps,
                    released=f"2025-02-{day} 22:00 UTC",
                )
            )
    for code, name, value, unit in [
        ("SP500", "标普500", 6000, "点"),
        ("NASDAQ", "纳斯达克综合", 19000, "点"),
        ("CSI300", "沪深300", 3900, "点"),
        ("HSI", "恒生指数", 21000, "点"),
        ("NIKKEI", "日经225", 38000, "点"),
        ("GOLD", "黄金", 2800, "美元/金衡盎司"),
        ("SILVER", "白银", 30, "美元/金衡盎司"),
        ("COPPER", "铜", 9300, "美元/公吨"),
        ("OIL", "WTI", 70, "美元/桶"),
        ("IRON", "铁矿石", 800, "元/吨"),
        ("VIX", "VIX", 16, "点"),
        ("MOVE", "MOVE", 90, "点"),
        ("IGOAS", "投资级信用利差", 80, "bp"),
        ("HYOAS", "高收益债利差", 300, "bp"),
    ]:
        if no_chart and code == "MOVE":
            continue
        rows.append(row(code, "XA-" + code, name, "2025-02-07", value, unit,
                        status="missing" if no_chart else "verified", source="M2",
                        public_url="https://www.investing.com/indices/ice-bofaml-move-historical-data"
                        if code == "MOVE" else None))
    if long:
        for i, metric in enumerate(EXTRA):
            if metric == "US-ISSUE":
                rows.append(row("F" + str(i), metric, "净融资", "2024Q3", i, "十亿美元",
                                series="NET-MARKETABLE-PRIVATE"))
            else:
                rows.append(row("F" + str(i), metric, "仅规模测试", "2024-09", i, "点", source="规模样本"))
        for i, metric in enumerate(["US-GDP", "US-COREPCE", "US-CPI", "US-CORECPI", "US-UR"]):
            rows.append(row("G" + str(i), metric, "公布前调查", "2024-09", 0, "", "consensus", "missing"))
        for i in range(299 - len(rows)):
            rows.append(
                row(
                    "L" + str(i),
                    "US-NFP",
                    "规模样本",
                    f"{1998 + i // 12}-{1 + i % 12:02}",
                    i,
                    "万人",
                    "history",
                    source="规模样本",
                )
            )
    return rows


def sample(long=False, no_chart=False, wrong=False, view="both"):
    rows = make_rows(long, no_chart, wrong)
    n = sum('data-status="missing"' in r for r in rows)
    opinion = {
        "first": "先检验供给压力，保留政策路径这一替代解释。",
        "second": "优先检验政策路径，保留供给解释。",
        "both": "两种假设并列，现有证据无法判定主次。",
    }[view]
    html = HEAD + '<section data-section="abstract">'
    if no_chart:
        html += '<p id="employment" data-core-claim>仅能确认就业新增 12 万人。<a href="#audit-N">[N]</a></p>'
    else:
        html += f"""<ol>
<li id="employment">就业增量放缓，调查冻结时间不详，不能判断预期差。<a href="#audit-N">[N]</a> <a href="#audit-Q">[Q]</a></li>
<li id="curve">长端上行推动曲线变陡。美日利差与美元兑日元明显背离。<a href="#audit-S0">[S0]</a> <a href="#audit-S">[S]</a> <a href="#audit-X0">[X0]</a> <a href="#audit-X">[X]</a> <a href="#audit-Y0">[Y0]</a> <a href="#audit-Y">[Y]</a></li>
<li id="drivers">{opinion}<a href="#audit-D">[D]</a><a href="#audit-P">[P]</a></li></ol>"""
    html += '<p data-confidence="低">全局置信度低。调查暂缺，跨资产校验受限。</p></section><section data-section="report-body">'
    spec = {"charts": []}
    if no_chart:
        reason = "仅有一个已核实的就业观测，缺少可比序列"
        html += f"<p data-no-chart>{reason}</p>"
        spec["noChartReason"] = reason
    else:
        summary = "2 月 3 日到 7 日，10 年减 2 年由 20bp 升至 40bp。"
        html += f"""<h2 id="jobs">就业仍扩张，最新增量放缓</h2>
<p>11、12 月分别从 20、22 万下修至 16、17 万。1 月初值 12 万，较 12 月少增 5 万。缺少私人部门、参与率与工资资料。若放缓延续，宽松预期可能压低短端，但本周 2 年持平，不能将周内变化归因于就业发布。<a href="#audit-Nov">[Nov]</a> <a href="#audit-Dec">[Dec]</a> <a href="#audit-N">[N]</a></p>
<h2 id="rates">期限结构由长端带动</h2>
<p>美国 2 年持平于 4%，10 年从 4.20% 上升到 4.40%，呈熊陡。实际收益率也上升 20bp，名义减实际均为 2.30%，这是算术拆分。<a href="#audit-R">[R]</a></p>
<figure><h3>名义斜率扩大 20 个基点</h3><div data-chart id="slope"></div>
<p hidden id="fallback-slope">{summary}</p><figcaption>同日相减，单位 bp。<a href="#audit-S0">[S0]</a> <a href="#audit-S">[S]</a></figcaption></figure>
<p>美日利差按两地各自收盘由 300 到 310bp，美元兑日元从 150 降至 148，欧元兑美元从 1.08 升到 1.09。22:00 为快照发布时刻，不代表两地同步交易。简单套息解释出现明显背离，未含对冲成本，无法推定实际资金流或平仓。<a href="#audit-X">[X]</a></p>
<h2 id="debate">哪些机制值得检验</h2>
<p>{opinion} 周环比与周内端点未证实同窗。净发行 45→70 单位，若集中于长端且承接不足，或推高期限补偿。缺分期限和拍卖资料。若下一可比窗口长期供给回落、期限补偿未升，长端跟随平均预期短率上行，则削弱供给解释。</p>
<p>远期政策定价从 4.10% 上升至 4.30%。若重估覆盖足够长的区间，或推高预期短率均值，但单点不能代表整个路径。若下个同窗平均预期短率不升，长期净供给超预期且期限补偿上升、长端仍涨，则削弱政策路径解释。</p>"""
        data = [
            {"value": x, "audit": k, "period": "2025-02-" + day, "unit": "bp"}
            for k, day, x in [("S0", "03", 20), ("S", "07", 40)]
        ]
        option = {
            "animation": False,
            "xAxis": {"type": "category", "data": [p["period"] for p in data]},
            "yAxis": {"type": "value"},
            "series": [{"type": "bar", "data": data, "color": "#176661"}],
        }
        spec["charts"].append(
            {"id": "slope", "title": "名义斜率扩大", "fallbackSummary": summary, "option": option}
        )
        html += f'<script src="{CDN}"></script>'
    options = lambda values: (
        '<option value="all">全部</option>' + "".join(f'<option value="{v}">{v}</option>' for v in values)
    )
    exclusion = '<p data-excluded-metric="XA-MOVE">XA-MOVE 无可验证公开记录</p>' if no_chart else ""
    return (
        html
        + f'''</section><section data-section="audit-trail">
{exclusion}
<h2>数据与出处</h2><p data-missing-disclosure data-missing-count="{n}">暂缺 {n} 项，调查或市场证据不足，限制置信度。</p>
<div class="controls"><select aria-label="经济体" id="auditEconomyFilter">{options(["美国", "跨资产"])}</select>
<select aria-label="状态" id="auditStatusFilter">{options(["verified", "preliminary", "missing", "revised"])}</select>
<input aria-label="搜索" id="auditSearchInput"><button type="button" id="auditResetBtn">重置</button>
<output id="auditVisibleCount"></output><button id="printReportBtn" type="button">打印</button></div>
<div class="scroll"><table><thead><tr>{"".join("<th>" + x + "</th>" for x in ["编号", "经济体", "名称", "统计期", "数值", "口径", "状态", "机构", "来源", "检索时间"])}</tr></thead>
<tbody>{"".join(rows)}</tbody></table></div></section>
<footer data-disclaimer>免责声明　虚构验收样本，不代表市场事实或投资建议。</footer>
<script type="application/json" id="report-scope">{json.dumps(scope(long))}</script>
<script type="application/json" id="report-chart-data">{json.dumps(spec, ensure_ascii=False)}</script>
<script id="report-runtime">{RAW}</script></body></html>'''
    ).encode()


def start(task=TASK, **options):
    return rr.begin(
        sample(**options), task, QUESTION, rr.freeze(task, QUESTION, scope(options.get("long", False)))
    )


def add(raw, ticket, *events, task=TASK):
    return rr.append(
        raw, {"task": task, "version": rr.content_id(raw), "ticket": ticket, "events": list(events)}
    )


def ev(kind, note, **kw):
    return dict(kind=kind, note=note, **kw)


def ask(raw, ticket="B1"):
    return add(raw, ticket, ev("ask", "按原始范围独立复核就业、收益率、跨资产解释与情景。"))


LINKS = {
    "C1": ("employment jobs", "N Nov Dec Novold Decold", "就业最新增量放缓，不能确认预期差。"),
    "C2": (
        "curve rates",
        "U2 U20 U10 U100 R R0 J J0 S S0 X X0 Y Y0 E E0",
        "斜率扩大，利差变化与汇率明显背离。",
    ),
    "C3": ("drivers debate", "D Dprev P Pprev", "两种解释均是待检验假设。"),
}


def checks(view=None):
    for key, (positions, refs, note) in LINKS.items():
        for ref in refs.split():
            detail = {
                "C1": "A 月报 2 月 7 日版，按月核对，未用 3 月数据。",
                "C2": "M 各自收盘，复算同日斜率和利差。",
                "C3": "D、P 周报，周际变化与周内窗口分别处理。",
            }[key]
            yield ev("evidence", detail, ref=ref, result="verified")
        if key == "C1":
            yield ev("evidence", "调查冻结时刻不明，未用作方向依据。", ref="Q", result="unavailable")
        yield ev(
            "claim",
            view if view and key == "C3" else note,
            key=key,
            where=positions,
            refs=refs,
            result="supported",
        )


def complete(raw, ticket="B1", extra=()):
    return add(
        ask(raw, ticket),
        ticket,
        *checks(),
        *extra,
        ev("approve", "逐项核查完毕，证据支持剩余判断，已回答原始问题。"),
    )


def dispute(raw, key="M1", ticket="B1"):
    return add(
        raw,
        ticket,
        ev("issue", "远期报价上行，政策路径也有解释力。", key=key, claim="C3", level="P2"),
        ev("reply", "短端持平，供给变化也可能影响长端，主次未定。", key=key),
    )


def refer(raw, key="M1", ticket="C1"):
    return add(
        raw,
        ticket,
        ev(
            "refer",
            "选择基准假设，影响政策与供给的情景排序。",
            key=key,
            option1="净融资增加，若长端供给增加且承接不足，可抬高期限补偿。反证是缺少分期限资料。",
            option2="远期短率上移，若持续或推升预期短率均值。反证是两年期持平，单点不代表整条路径。",
        ),
    )


def waiting():
    raw = add(ask(start(view="first")), "B1", *checks())
    return add(
        refer(dispute(raw)),
        "C1",
        ev("rule", "缺同窗完整预期曲线、分期限发行与承接信息。", key="M1", result="undecided"),
    )


def revised(raw, **opts):
    return rr.begin(
        sample(**opts),
        TASK,
        QUESTION,
        rr.freeze(TASK, QUESTION, scope()),
        raw,
        "已按决定修订摘要、驱动机制和反证。",
    )


def status(raw):
    return rr.check(raw, inspect_html(raw))[0].status
