"""Optional Japanese e-Stat research series. Never contribute to the JP denominator."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

if __package__:
    from . import jp_calculate, jp_estat, jp_tables
else:
    import jp_calculate
    import jp_estat
    import jp_tables


@dataclass(frozen=True)
class Series:
    name: str
    dimensions: dict[str, tuple[str, str]]
    raw_unit: str
    unit: str
    basis: str

    @property
    def metric(self):
        return "JP-" + self.name.split("-")[0]


# Match both codes and labels. The corporate table uses cat01 as its measure
# and encodes quarters differently from national accounts.
CORPORATE = dict(cat02=("104", "全産業（除く金融保険業）"), cat03=("26", "全規模"))
WATCH = dict(tab=("140", "ＤＩ"), cat01=("100", "合計"))
TABLES = {
    "0003355222": ("00100401", ("主要需要者別機械受注額",), (
        Series("MACH", dict(tab=("100", "金額"), cat01=("160", "民間需要(船舶・電力を除く)"),
                            cat02=("100", "季調系列")), "100万円", "百万日元", "季调民间机械订单，剔除船舶和电力"),
    )),
    "0003446461": ("00100406", ("長期系列",), (
        Series("LEAD", dict(tab=("100", "CI指数"), cat01=("100", "先行指数")),
               "2020年=100", "点", "景气先行 CI，2020 年=100"),
        Series("COINC", dict(tab=("100", "CI指数"), cat01=("110", "一致指数")),
               "2020年=100", "点", "景气一致 CI，2020 年=100"),
    )),
    "0004052037": ("00200573", ("2025年基準",), (
        Series("SERVICECPI", dict(tab=("3", "前年同月比"), cat01=("0220", "0220 サービス"),
                                  area=("00000", "全国")), "%", "%", "全国服务 CPI 同比"),
    )),
    "0003060191": ("00350600", ("金融業、保険業以外の業種", "原数値"), (
        Series("PROFIT", dict(cat01=("086", "経常利益(当期末)"), **CORPORATE),
               "百万円", "百万日元", "非金融保险业全规模法人经常利润，季度原值"),
        Series("ACTCAPEX", dict(cat01=("225", "ソフトウェアを除く設備投資(当期末新設固定資産)"), **CORPORATE),
               "百万円", "百万日元", "非金融保险业全规模法人已发生的名义设备投资，剔除软件，季度原值"),
    )),
    "0003348423": ("00100001", ("季節調整値", "全国の分野・業種別"), (
        Series("WATCH", dict(cat02=("100", "景気の現状判断（方向性）"), **WATCH),
               "", "点", "景气观察全国合计，季调现状方向 DI"),
        Series("WATCH-OUTLOOK", dict(cat02=("110", "景気の先行き判断（方向性）"), **WATCH),
               "", "点", "景气观察全国合计，季调前景方向 DI"),
    )),
}
METRICS = frozenset(s.metric for _, _, series in TABLES.values() for s in series)


def _period(table, code):
    if table.sid == "0003060191":
        if not re.fullmatch(r"[0-9]{4}[1-4]", code):
            raise ValueError("unexpected corporate quarter code")
        end_month = int(code[-1]) * 3
        table.require("time", code, f"{code[:4]}年{end_month-2}-{end_month}月")
        return f"{code[:4]}Q{code[4]}"
    period = jp_estat.period(code)
    if period:
        table.require("time", code, f"{period[:4]}年{int(period[5:])}月")
    return period


def _observations(table, series, cells, calendar):
    values = {}
    for cell in cells:
        if any(cell.get("@" + key) != code for key, (code, _) in series.dimensions.items()):
            continue
        period = calendar[cell["@time"]]
        if period in values:
            raise ValueError("duplicate observation")
        values[period] = None
        try:
            value = jp_tables.numeric(cell.get("$"))
        except ValueError:
            continue
        if series.raw_unit:
            table.check_unit(cell, series.raw_unit)
        else:
            units = [cell.get("@unit"), table.axes["tab"]["140"].get("@unit")]
            if any(jp_estat.norm(u) not in ("DI", "ポイント") for u in units if u):
                raise ValueError("unexpected Economy Watchers DI unit")
        if series.metric == "JP-WATCH" and not 0 <= value <= 100:
            raise ValueError("DI outside 0–100")
        if series.name in ("MACH", "LEAD", "COINC", "ACTCAPEX") and value < 0:
            raise ValueError("negative level")
        values[period] = value
    return values


def _rows(client, table, series, values, calendar, periods):
    # Tokyo can already have a flash CPI while nationwide CPI is still pending.
    codes = {p: code for code, p in calendar.items()}
    latest = max(codes)
    lag = series.name == "SERVICECPI" and values.get(latest) is None
    dates = list(jp_estat.calendar_window(latest, periods + int(lag), "Q" in latest))[:periods]
    gaps = [p for p in dates if values.get(p) is None]
    if gaps:
        client.issue("JP-" + series.name, "研究补充序列缺期 " + ", ".join(gaps))
    for p in dates:
        if values.get(p) is None:
            continue
        row = dict(metric=series.metric, series=series.name, period=p, value=format(values[p], "f"),
                   unit=series.unit, basis=series.basis, source=table.source, updated=table.updated,
                   open_date=table.info.get("OPEN_DATE"),
                   role="supplement", status="candidate", source_type="public", statsDataId=table.sid,
                   dimensions={"time": codes[p], **{k: v[0] for k, v in series.dimensions.items()}})
        if series.name == "SERVICECPI":
            row.update(jp_estat.cpi_basis(p))
            row["basis"] += f"，{row['base_year']} 年基准"
        if series.name in ("LEAD", "COINC"):
            row["base_year"] = 2020
        yield row
        if series.name == "MACH":
            previous = jp_calculate.previous(p)
            if not values.get(previous):
                client.issue("JP-MACH-MOM/" + p, "缺少同表相邻月正数基值，未计算机械订单环比")
                continue
            mom = ((values[p] / values[previous] - 1) * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            yield dict(row, series="MACH-MOM", unit="%", value=format(mom, "f"),
                       source_type="derived", check_only=True,
                       basis=series.basis + "环比，按公布金额复算", formula="(current / previous - 1) * 100",
                       components=[dict(period=d, value=format(values[d], "f"), unit=series.unit)
                                   for d in (previous, p)])


def collect(client, metrics: set[str], periods: int, as_of: datetime) -> list[dict]:
    """Batch selected series by table. Keep update dates separate from first releases."""
    result = []
    for sid, (code, titles, series) in TABLES.items():
        selected = [s for s in series if s.metric in metrics]
        if not selected:
            continue
        try:
            table = jp_estat.Table(client, sid, code, titles, as_of)
            if set(table.axes) != set(selected[0].dimensions) | {"time"}:
                raise ValueError("unexpected e-Stat dimensions")
            params = {}
            for key in selected[0].dimensions:
                choices = dict(s.dimensions[key] for s in selected)
                for item, label in choices.items():
                    table.require(key, item, label)
                params["cd" + key.capitalize()] = ",".join(choices)
            end = table.cutoff
            cutoff = f"{end.year}Q{(end.month+2)//3}" if sid == "0003060191" else end.strftime("%Y-%m")
            # Request one extra month for mechanical-order growth or the Tokyo-only CPI flash.
            count = periods + int(sid in ("0003355222", "0004052037"))
            dates = sorted((t, p) for t in table.axes["time"] if (p := _period(table, t)) and p <= cutoff)
            calendar = dict(dates[-count:])
            if not calendar:
                raise ValueError("no eligible dates")
            cells = table.timed_cells(params, list(calendar))
        except (ValueError, LookupError, TypeError, AttributeError):
            client.issue("e-Stat/" + sid, "研究补充表请求或校验失败，核对表名、分类和截止版本")
            continue
        for s in selected:
            try:
                values = _observations(table, s, cells, calendar)
                result.extend(_rows(client, table, s, values, calendar, periods))
            except (ValueError, LookupError, TypeError, AttributeError, ArithmeticError):
                client.issue("JP-" + s.name, "研究补充序列无可用数据，核对金额单位、基期与时间")
    return result
