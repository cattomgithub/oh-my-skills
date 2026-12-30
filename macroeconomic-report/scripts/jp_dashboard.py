"""Read nationwide monthly Statistics Dashboard series as current-vintage candidates.

The API's RESULT.date is the request time, not the date of a statistical release.
The caller must check publication times and historical vintages against releases.
"""
from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import NamedTuple
from zoneinfo import ZoneInfo

if __package__:
    from .jp_calculate import previous
else:
    from jp_calculate import previous


class Series(NamedTuple):
    code: str
    stat: str
    title: str
    series: str
    seasonal: str = "1"
    raw_unit: str = "001"


# Units are keyed by the Dashboard unit dimension, independent of the ledger unit.
UNITS = {"001": "%", "116": "円", "121": "億円", "000": ""}
SPEC = {
    "JP-WAGE": Series("0302030202010030010", "00450071", "（前年同月比）名目賃金指数（現金給与総額）", "CASH-YOY"),
    "JP-REALWAGE": Series("0302030201010030010", "00450071", "（前年同月比）実質賃金指数（現金給与総額）",
                          "REAL-EX-RENT-YOY"),
    "JP-UR": Series("0301010000020020010", "00200531", "完全失業率（男女計）", "UR-SA", "2"),
    "JP-HHSPEND": Series("0704010101000010000", "00200561", "二人以上の世帯　消費支出", "HOUSEHOLD-2+",
                         raw_unit="116"),
    "JP-REALCONS": Series("0704010101000230000", "00200561", "（前年同月比）二人以上の世帯　消費支出（実質）",
                          "HOUSEHOLD-REAL-YOY"),
    "JP-IP": Series("0502070301000090010", "00550300", "鉱工業生産指数　2020年基準", "PRODUCTION-SA-MOM",
                    "2", "000"),
    "GL-MONEY": Series("0702010200000010010", "20070207", "マネーストック（Ｍ2）", "JP-M2", raw_unit="121"),
    "JP-FIXEDPAY": Series("0302020001000030000", "00450071", "（前年同月比）きまって支給する給与", "FIXEDPAY"),
    "JP-IMPORTJPY": Series("0703060401000030010", "20070301", "（前年同月比）輸入物価指数（総平均）（円ベース）2020年基準",
                           "IMPORTJPY"),
    "JP-IMPORTFX": Series("0703060402000030010", "20070301", "（前年同月比）輸入物価指数（総平均）（契約通貨ベース）2020年基準",
                          "IMPORTFX"),
}
SUPPLEMENTS = {
    "JP-FIXEDPAY": "全国每月勤劳统计固定支付工资同比，含加班费，不含奖金等特别支付",
    "JP-IMPORTJPY": "日本进口物价总平均指数同比，日元计价，2020 年基准",
    "JP-IMPORTFX": "日本进口物价总平均指数同比，合同货币计价，2020 年基准",
}


def params(metric):
    spec = SPEC[metric]
    return dict(Lang="JP", IndicatorCode=spec.code, RegionalRank="2", Cycle="1",
                IsSeasonalAdjustment=spec.seasonal, MetaGetFlg="Y", SectionHeaderFlg="1")


def _index(records, key):
    result = {r[key]: r for r in records}
    if len(result) != len(records):
        raise ValueError("duplicate Dashboard metadata")
    return result


def _metadata(metric, data):
    spec = SPEC[metric]
    if set(_index(data["TABLE_INF"]["STAT_NAME"], "@code")) != {spec.stat}:
        raise ValueError("wrong source survey")
    classes = _index(data["CLASS_INF"]["CLASS_OBJ"], "@id")
    dimensions = {k: _index(v["CLASS"], "@code") for k, v in classes.items()}
    expected = {"unit": (spec.raw_unit, UNITS[spec.raw_unit]), "cycle": ("1", "月"),
                "regionalRank": ("2", "全国（日本）"),
                "isSeasonal": (spec.seasonal, "季調値" if spec.seasonal == "2" else "原数値"),
                "regionCode": ("00000", "全国"), "indicator": (spec.code, spec.title)}
    for dimension, (code, label) in expected.items():
        choices = dimensions[dimension]
        field = "@name" if dimension in {"indicator", "regionCode"} else "$"
        if set(choices) != {code} or choices[code][field] != label:
            raise ValueError(f"unexpected Dashboard {dimension}")
    if metric == "JP-REALWAGE":
        details = dimensions["indicator"][spec.code]["TERM_DETAILS"]["TERM_DETAIL"]
        if not any(d["@name"] == "実質賃金指数" and "持ち家の帰属家賃を除く総合" in d["$"] for d in details):
            raise ValueError("check real-wage deflator")
    return dimensions


def _series(metric, payload, cutoff):
    spec = SPEC[metric]
    response = payload["GET_STATS"]
    if response["RESULT"]["status"] != "0":
        raise ValueError("Dashboard returned no usable data")
    data = response["STATISTICAL_DATA"]
    dim = _metadata(metric, data)
    observations = data["DATA_INF"]["DATA_OBJ"]
    if len(observations) != int(data["RESULT_INF"]["TOTAL_NUMBER"]):
        raise ValueError("incomplete Dashboard reply")
    expected = {"@indicator": spec.code, "@unit": spec.raw_unit, "@stat": spec.stat, "@regionCode": "00000",
                "@cycle": "1", "@regionRank": "2", "@isSeasonal": spec.seasonal}
    values = {}
    for entry in observations:
        cell = entry["VALUE"]
        if any(cell.get(k) != v for k, v in expected.items()):
            raise ValueError("wrong Dashboard cell identity")
        flag = cell["@isProvisional"]
        if flag not in {"0", "1"} or dim["isProvisional"][flag]["$"] != ("速報" if flag == "1" else "確報"):
            raise ValueError("unknown Dashboard release status")
        code = cell["@time"]
        if not re.fullmatch(r"[12][0-9]{3}(0[1-9]|1[0-2])00", code) or code not in dim["time"]:
            raise ValueError("invalid Dashboard month")
        period = code[:4] + "-" + code[4:6]
        if period > cutoff:
            continue
        if period in values:
            raise ValueError("duplicate Dashboard month")
        raw = cell.get("$", "")
        values[period] = None
        if not re.fullmatch(r"-?[0-9]{1,20}(?:\.[0-9]{1,12})?", raw):
            continue
        n = Decimal(raw)
        if (metric == "JP-UR" and not 0 <= n <= 100 or metric == "JP-HHSPEND" and n < 0
                or metric in {"JP-IP", "GL-MONEY"} and n <= 0):
            continue
        values[period] = dict(period=period, value=raw, unit=UNITS[spec.raw_unit], provisional=flag == "1")
    return values


def _rows(metric, values, source, periods):
    spec = SPEC[metric]
    if not values:
        raise ValueError("no Dashboard months before cutoff")
    period = max(values)
    missing = set()
    rows = []
    # Keep a calendar window. Never substitute an older month for an absent cell.
    for _ in range(periods):
        month, period = period, previous(period)
        value = values.get(month)
        if not value:
            missing.add(month)
            continue
        flash = value["provisional"]
        row = dict(metric=metric, series=spec.series, period=month, value=value["value"], source=source,
                   status="preliminary" if flash else "verified", unit="%", role="history",
                   indicator=spec.code, stat_code=spec.stat, provisional=flash,
                   seasonal=spec.seasonal == "2", title=spec.title, source_type="public")
        if metric in SUPPLEMENTS:
            row.update(role="supplement", basis=SUPPLEMENTS[metric])
        if spec.stat in {"00450071", "00550300", "20070301"}:
            row["vintage"] = "flash" if flash else "final"
        if spec.stat in {"00550300", "20070301"}:
            row["base_year"] = 2020
        if metric == "JP-HHSPEND":
            row["unit"] = "日元"
        elif metric == "GL-MONEY":
            row.update(role="input", unit="十亿日元", value=format(Decimal(value["value"]) / 10, "f"),
                       raw_value=value["value"], raw_unit="亿日元")
        elif metric == "JP-IP":
            before = values.get(period)
            if not before:
                missing.add(period)
                continue
            change = (Decimal(value["value"]) / Decimal(before["value"]) - 1) * 100
            # Official month-on-month changes may use unrounded levels. Keep both
            # levels from this same response, never promote the estimate to actual.
            row.update(check_only=True, source_type="derived", formula="(current / previous - 1) * 100",
                       value=str(change.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)),
                       components=[dict(x, unit="2020=100") for x in (before, value)])
        rows.append(row)
    return rows[::-1], sorted(missing)


def collect(client, metrics: set[str], periods: int, as_of: datetime) -> list[dict]:
    """Fetch one filtered public response per series, isolating schema and transport failures."""
    cutoff = as_of.astimezone(ZoneInfo("Asia/Tokyo")).strftime("%Y-%m")
    result = []
    for metric in sorted(SPEC.keys() & metrics):
        query = params(metric)
        key = "dashboard/" + metric
        try:
            values = _series(metric, client.dashboard("getData", query), cutoff)
            rows, gaps = _rows(metric, values, client.dashboard_url("getData", query), periods)
        except (ValueError, LookupError, TypeError, AttributeError, ArithmeticError):
            client.issue(key, "Dashboard 请求或返回校验失败，核查指标、元数据、单位、基期和可用期间")
            continue
        if gaps:
            client.issue(key, "Dashboard 月度缺口或无效值 " + ", ".join(gaps))
        result.extend(rows)
    return result
