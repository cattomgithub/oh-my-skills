"""Recompute Chinese report candidates from normalized, source-linked observations.

Each record contains metric, period and ordered inputs (series, period, unit,
value plus method-specific metadata). A vintage identifies a comparable data
snapshot, not necessarily the publication date of every underlying document.
The caller must verify the evidence for completeness and comparability.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path


# National Bureau of Statistics, tables 1 and 2, city totals (not size bands).
# https://www.stats.gov.cn/sj/zxfb/202612/t20261215_1966077.html
CITIES = tuple("""
北京 天津 石家庄 太原 呼和浩特 沈阳 大连 长春 哈尔滨 上海 南京 杭州 宁波 合肥 福州 厦门
南昌 济南 青岛 郑州 武汉 长沙 广州 深圳 南宁 海口 重庆 成都 贵阳 昆明 西安 兰州 西宁 银川 乌鲁木齐
唐山 秦皇岛 包头 丹东 锦州 吉林 牡丹江 无锡 徐州 扬州 温州 金华 蚌埠 安庆 泉州 九江
赣州 烟台 济宁 洛阳 平顶山 宜昌 襄阳 岳阳 常德 韶关 湛江 惠州 桂林 北海 三亚 泸州 南充 遵义 大理
""".split())

FORMULAS = {
    "CN-PRICEGAP": (["CN-PPI", "CN-CPI"], "%", "百分点", 1),
    "CN-MGAP": (["CN-M1", "CN-M2"], "%", "百分点", 1),
    "CN-GDPGAP": (["CN-NOMGDP", "CN-GDP"], "%", "百分点", 1),
    "CN-OMO": (["CN-OMOIN", "CN-OMOOUT"], "亿元", "亿元", 1),
    "CN-CREDIT": (["CN-MTN3", "CN-CGB3"], "%", "bp", 100),
    "CN-USSPREAD": (["CN-CGB10", "XA-US10"], "%", "bp", 100),
}
LEVELS = {"CN-NOMGDP": "NOMINAL-GDP", "CN-US": "EXPORT-US",
          "CN-EU": "EXPORT-EU", "CN-ASEAN": "EXPORT-ASEAN"}
USD_UNITS = {"美元", "千美元", "万美元", "百万美元", "亿美元"}
LOANS = {"CN-LOANS": "YTD-LOANS", "CN-HH": "YTD-HH", "CN-CORP": "YTD-CORP"}
INFRA = {"CN-INFRA": ("INFRA-EXCL", 1), "CN-INFRAEX": ("INFRA-INCL", -1)}
OPERATIONS = {"CN-OMOIN": "start", "CN-OMOOUT": "maturity"}
HOUSING = {"CN-NEW", "CN-USED"}
QUARTERLY = {"CN-NOMGDP", "CN-GDPGAP"}
DAILY = {"CN-OMO", "CN-CREDIT", "CN-USSPREAD", *OPERATIONS}


def label(row, key):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"expected nonempty {key} without surrounding whitespace")
    return value


def day(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("expected YYYY-MM-DD")
    return date.fromisoformat(value)


def check_period(metric, period):
    if metric in DAILY:
        day(period)
    elif metric in QUARTERLY:
        if not re.fullmatch(r"[0-9]{4}Q[1-4]", period) or period.startswith("0000"):
            raise ValueError("expected YYYYQn")
    else:
        day(period + "-01")


def number(row, series, period, unit):
    if (row.get("series"), row.get("period"), row.get("unit")) != (series, period, unit):
        raise ValueError(f"expected {series} for {period} in {unit}")
    raw = row.get("value")
    if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?", str(raw)):
        raise ValueError(f"expected finite number for {series}")
    try:
        return Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError(f"invalid number for {series}") from exc


def common(rows, *fields):
    for field in fields:
        if len({label(row, field) for row in rows}) != 1:
            raise ValueError(f"expected one common {field}")


def rounded(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def growth(metric, period, rows, comparable):
    """Single-quarter GDP, monthly exports, or comparable YTD investment."""
    if len(rows) != (4 if metric in INFRA else 2) or int(period[:4]) <= 1:
        raise ValueError("need current and previous-year observations")
    prior = f"{int(period[:4])-1:04d}{period[4:]}"
    common(rows, "vintage", "basis")
    if metric in INFRA:
        if comparable is not True:
            raise ValueError("verify comparable investment amounts before combining sectors")
        series, sign = INFRA[metric]
        levels = []
        for i, month in ((0, period), (2, prior)):
            base = number(rows[i], series, month, "亿元")
            utilities = number(rows[i+1], "UTILITIES", month, "亿元")
            if min(base, utilities) < 0:
                raise ValueError("negative investment amount")
            levels.append(base + sign * utilities)
        current, previous = levels
    else:
        unit = label(rows[0], "unit")
        if unit not in ({"亿元"} if metric == "CN-NOMGDP" else USD_UNITS):
            raise ValueError("expected current-price GDP in 亿元 or exports in USD")
        current = number(rows[0], LEVELS[metric], period, unit)
        previous = number(rows[1], LEVELS[metric], prior, unit)
    if previous <= 0 or current < 0 or (metric == "CN-NOMGDP" and current == 0):
        raise ValueError("invalid level or nonpositive denominator")
    return rounded((current - previous) * 100 / previous)


def monthly_loan(metric, period, rows):
    month = int(period[-2:])
    if len(rows) != (1 if month == 1 else 2) or any(row.get("exact") is not True for row in rows):
        raise ValueError("expected exact cumulative loan flows, January alone or two adjacent months")
    common(rows, "vintage", "basis")
    current = number(rows[0], LOANS[metric], period, "亿元")
    if month == 1:
        return current
    prior = f"{period[:4]}-{month-1:02d}"
    return current - number(rows[1], LOANS[metric], prior, "亿元")


def housing(metric, period, rows, comparison):
    if comparison not in ("mom", "yoy"):
        raise ValueError("specify mom or yoy for the housing index")
    if len(rows) != 70 or {label(row, "city") for row in rows} != set(CITIES):
        raise ValueError("expected exactly one observation for each of the 70 cities")
    common(rows, "vintage")
    series = f"{metric[3:]}-{comparison.upper()}"
    indices = [number(row, series, period, "指数") for row in rows]
    if min(indices) <= 0:
        raise ValueError("expected positive city price indices based at 100")
    # Each city receives one vote. Round only the final change, never a city input.
    return rounded(sum(value - 100 for value in indices) / len(indices))


def aggregate(metric, period, rows, record):
    if record.get("complete") is not True:
        raise ValueError("verify complete coverage of all eligible transactions")
    if metric in OPERATIONS:
        if not rows and record.get("verified_zero") is True:
            return Decimal(0)
        if len(rows) == 1 and rows[0].get("series") == "VERIFIED-ZERO":
            if number(rows[0], "VERIFIED-ZERO", period, "亿元") != 0:
                raise ValueError("verified absence must have zero amount")
            return Decimal(0)
    if not rows or record.get("verified_zero"):
        raise ValueError("expected transactions or explicit evidence of no operations")
    seen = set()
    total = Decimal(0)
    for row in rows:
        key = label(row, "id")
        if key in seen:
            raise ValueError(f"duplicate transaction {key}")
        seen.add(key)
        if metric in OPERATIONS:
            start, maturity = label(row, "start"), label(row, "maturity")
            if day(start) >= day(maturity) or row[OPERATIONS[metric]] != period:
                raise ValueError("expected actual start and maturity dates aligned with the operation day")
            amount = number(row, "REVERSE-REPO", start, "亿元")
        else:
            issue_date, series = label(row, "period"), label(row, "series")
            if day(issue_date).isoformat()[:7] != period or series not in ("BOOK-ENTRY", "SAVINGS"):
                raise ValueError("expected a domestic Treasury issue during the selected month")
            amount = number(row, series, issue_date, "亿元")
        if amount <= 0:
            raise ValueError("transaction amount must be positive")
        total += amount
    return total


def calculate(record):
    if not isinstance(record, dict):
        raise ValueError("expected a calculation object")
    metric, period = label(record, "metric"), label(record, "period")
    rows = record.get("inputs")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("expected an inputs array of observations")
    check_period(metric, period)
    with localcontext() as ctx:
        ctx.prec = 50
        if metric in FORMULAS:
            series, unit, output, scale = FORMULAS[metric]
            if len(rows) != 2:
                raise ValueError("expected two ordered components")
            a, b = [number(row, code, period, unit) for row, code in zip(rows, series)]
            if metric == "CN-OMO" and min(a, b) < 0:
                raise ValueError("operation and maturity amounts must be nonnegative")
            value = (a - b) * scale
        elif metric in LEVELS or metric in INFRA:
            value, output = growth(metric, period, rows, record.get("comparable")), "%"
        elif metric in LOANS:
            value, output = monthly_loan(metric, period, rows), "亿元"
        elif metric in HOUSING:
            value, output = housing(metric, period, rows, record.get("comparison")), "%"
        elif metric in OPERATIONS or metric == "CN-TREASURY":
            value, output = aggregate(metric, period, rows, record), "亿元"
        else:
            raise ValueError(f"unknown calculation {metric}")
    return {"value": value, "unit": output}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def pair(current, prior, vintage):
    """Bind two reviewed cn_sources snapshots without transcribing their amounts."""
    metric = current["metric"]
    if metric not in LEVELS or prior["metric"] != metric:
        raise ValueError("pair two releases of the same nominal GDP or regional export series")
    inputs = []
    for report in (current, prior):
        if report.get("needs_web_check") is not False or report.get("errors"):
            raise ValueError("resolve source gaps before comparing releases")
        source, = report["sources"]
        part = source["component"]
        if part["period"] != report["period"] or part.get("vintage", vintage) != vintage:
            raise ValueError("inconsistent period or vintage")
        provenance = {k: source[k] for k in ("source", "attachment", "local_import", "xls_sha256")
                      if k in source}
        inputs.append(dict(part, vintage=vintage, url=source["url"],
                           published=source.get("published"), retrieved=source["retrieved"], **provenance))
    return dict(metric=metric, period=current["period"], inputs=inputs)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pair", nargs=2, type=Path, metavar=("CURRENT", "PRIOR"),
                     help="current and prior year cn_sources JSON reports")
    cli.add_argument("--vintage", help="reviewed common vintage of paired observations")
    args = cli.parse_args()
    if bool(args.pair) != bool(args.vintage):
        cli.error("use --pair together with --vintage")
    try:
        if args.pair:
            reports = [json.loads(p.read_text(encoding="utf-8"), parse_float=Decimal, object_pairs_hook=unique)
                       for p in args.pair]
            record = pair(*reports, args.vintage)
        else:
            record = json.load(sys.stdin, parse_float=Decimal, object_pairs_hook=unique)
        result = calculate(record)
        output = dict(metric=record["metric"], period=record["period"], candidate_only=True, result=result)
        if args.pair:
            output["inputs"] = record["inputs"]
        print(json.dumps(output, default=str, ensure_ascii=False, allow_nan=False))
    except (ArithmeticError, ValueError, TypeError, AttributeError, KeyError, OSError) as error:
        sys.exit(f"Cannot calculate: {error}")
