"""Read narrow, checked e-Stat database slices, separate from release originals."""
from __future__ import annotations

import html
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime

if __package__:
    from . import jp_rules as rules, jp_tables as t
else:
    import jp_rules as rules
    import jp_tables as t


def norm(value):
    if isinstance(value, dict):
        value = value.get("$", "")
    return "".join(unicodedata.normalize("NFKC", html.unescape(str(value))).split())


def period(code: str, quarterly=False):
    """Decode a calendar month or a complete calendar quarter, excluding annual aggregates."""
    m = re.fullmatch(r"(\d{4})00(\d\d)(\d\d)", code)
    if m:
        start, end = int(m[2]), int(m[3])
        if quarterly and end in (3, 6, 9, 12) and start == end - 2:
            return f"{m[1]}Q{end // 3}"
        if not quarterly and 1 <= start == end <= 12:
            return f"{m[1]}-{m[2]}"
    return None


def _many(value):
    return value if isinstance(value, list) else [value]


def _title(info):
    return norm(info.get("STATISTICS_NAME", "")) + " " + norm(info["TITLE"])


class Table:
    """Metadata and observations must refer to the same statistic, dimensions and units."""

    def __init__(self, client, sid: str, stats_code: str, required_titles: tuple[str, ...], as_of: datetime):
        if not re.fullmatch(r"[0-9]{10}", sid):
            raise ValueError("invalid e-Stat table ID")
        self.client, self.sid = client, sid
        self.source = "https://www.e-stat.go.jp/stat-search/database?statdisp_id=" + sid
        meta = client.meta(sid)
        info = self.info = meta["TABLE_INF"]
        self.title = _title(info)
        if (info["@id"] != sid or info["STAT_NAME"]["@code"] != stats_code
                or not all(norm(part) in self.title for part in required_titles)):
            raise ValueError("e-Stat table, scope or benchmark mismatch")
        self.updated = info["UPDATED_DATE"]
        # Table dates bound the edition. Neither is a per-observation release timestamp.
        self.cutoff = as_of.astimezone(rules.JST).date()
        if any(date.fromisoformat(d) > self.cutoff for d in (self.updated, info.get("OPEN_DATE") or self.updated)):
            raise ValueError("e-Stat edition after cutoff, check archived release")
        self.axes = {}
        for axis in _many(meta["CLASS_INF"]["CLASS_OBJ"]):
            name = axis["@id"]
            items = _many(axis["CLASS"])
            codes = {item["@code"]: item for item in items}
            if name in self.axes or len(codes) != len(items):
                raise ValueError("duplicate e-Stat axis or code")
            self.axes[name] = codes

    def require(self, axis, code, expected):
        if norm(self.axes[axis][code]["@name"]) != norm(expected):
            raise ValueError(f"e-Stat classification changed: {axis}/{code}")

    def check_unit(self, raw_value, expected_unit):
        units = [raw_value.get("@unit")]
        units.extend(codes[raw_value["@" + axis]].get("@unit") for axis, codes in self.axes.items())
        if {norm(u) for u in units if u} != {norm(expected_unit)}:
            raise ValueError("missing or inconsistent e-Stat unit")

    def cells(self, params):
        values = _many(self.client.values(self.sid, params))
        seen = set()
        for value in values:
            axes = {k[1:] for k in value if re.fullmatch(r"@(?:tab|cat\d+|area|time)", k)}
            key = tuple(value["@" + axis] for axis in self.axes)
            if (axes != self.axes.keys() or key in seen
                    or any(code not in codes for code, codes in zip(key, self.axes.values()))):
                raise ValueError("ambiguous e-Stat observation")
            seen.add(key)
        return values

    def timed_cells(self, params, times):
        """Each dimension accepts at most 100 explicit codes per e-Stat request."""
        values = []
        for start in range(0, len(times), 100):
            block = times[start:start+100]
            for cell in self.cells(dict(params, cdTime=",".join(block))):
                if cell["@time"] not in block:
                    raise ValueError("unexpected e-Stat period")
                values.append(cell)
        return values


# Ordered non-time dimensions. Codes must still have the expected meaning in
# the live metadata. In particular, levels, percentage changes and contributions
# can all share a column name.
REAL, NOMINAL, CPI, HOUSEHOLD = "0003113542", "0003109785", "0004052037", "0002070001"
TABLES = {
    REAL: ("00100409", ("実質季節調整系列", "2020暦年基準"), 2020, "%", {
        "tab": {"13": "寄与度", "14": "前期比", "15": "前期比・年率"},
        "cat01": {"11": "国内総生産(支出側)", "31": "<参考>国内需要", "21": "財貨・サービス_純輸出"},
    }),
    NOMINAL: ("00100409", ("名目季節調整系列", "2020暦年基準"), 2020, "10億円", {
        "tab": {"11": "金額"},
        "cat01": {"11": "国内総生産(支出側)", "12": "民間最終消費支出", "16": "民間企業設備"},
    }),
    CPI: ("00200573", ("消費者物価指数", "2025年基準"), 2025, "%", {
        "tab": {"3": "前年同月比"},
        "cat01": {"0001": "0001 総合", "0161": "0161 生鮮食品を除く総合",
                  "0178": "0178 生鮮食品及びエネルギーを除く総合"},
        "area": {"13100": "13100 東京都区部", "00000": "全国"},
    }),
    HOUSEHOLD: ("00200561", ("家計調査", "二人以上の世帯", "用途分類"), None, "円", {
        "tab": {"01": "金額"}, "cat01": {"059": "消費支出"},
        "cat02": {"03": "二人以上の世帯（2000年～）"}, "area": {"00000": "全国"},
    }),
}
FIELDS = {
    REAL: {"JP-GDP": [("REAL-QOQ", ("14", "11")), ("DOMESTIC", ("13", "31")),
                      ("NET-EXPORTS", ("13", "21"))],
           "JP-ANNUAL": [("REAL-SAAR", ("15", "11"))]},
    NOMINAL: {"JP-CONS": [("CONSUMPTION-SA", ("11", "12")), ("GDP-SA", ("11", "11"))],
              "JP-EQUIP": [("EQUIPMENT-SA", ("11", "16")), ("GDP-SA", ("11", "11"))]},
    CPI: {"JP-TOKYO": [("TOKYO-ALL", ("3", "0001", "13100"))],
          "JP-TOKYOCORE": [("TOKYO-EX-FRESH", ("3", "0161", "13100"))],
          "JP-CORE": [("JP-EX-FRESH", ("3", "0161", "00000"))],
          "JP-CORECORE": [("JP-EX-FRESH-ENERGY", ("3", "0178", "00000"))]},
    HOUSEHOLD: {"JP-HHSPEND": [("HOUSEHOLD-2+", ("01", "059", "03", "00000"))]},
}


def _row(table, cell, metric, series, when, unit, role, **details):
    dimensions = {axis: cell["@" + axis] for axis in table.axes}
    return t.obs(metric, when, cell["$"], series, unit, role=role, source=table.source,
                 statsDataId=table.sid, open_date=table.info.get("OPEN_DATE"), updated=table.updated, status="candidate",
                 dimensions=dimensions, **details)


def cpi_basis(when, table_year=2025):
    # https://www.stat.go.jp/data/cpi/riyou.htm — published YoY changes for
    # the base year itself use the prior benchmark, not linked index ratios.
    year = int(when[:4])
    return dict(table_base_year=table_year, base_year=min(table_year, (year - 1) // 5 * 5),
                yoy_basis="published_by_base")


def calendar_window(last, count, quarterly):
    """An absent classification or observation must not pull in an earlier period."""
    scale = 4 if quarterly else 12
    stop = int(last[:4]) * scale + int(last[5:])
    for n in range(stop - count, stop):
        y, i = divmod(n, scale)
        yield f"{y}Q{i + 1}" if quarterly else f"{y}-{i + 1:02}"


def _core(client, sid, metrics, periods, as_of):
    stat, titles, base, unit, labels = TABLES[sid]
    table = Table(client, sid, stat, titles, as_of)
    if table.axes.keys() != labels.keys() | {"time"}:
        raise ValueError("unexpected e-Stat dimensions")
    selected = {m: fields for m, fields in FIELDS[sid].items() if m in metrics}
    keys = {codes for fields in selected.values() for _, codes in fields}
    params = {}
    for i, (axis, names) in enumerate(labels.items()):
        filters = sorted({key[i] for key in keys})
        for code in filters:
            table.require(axis, code, names[code])
        params["cd" + axis.capitalize()] = ",".join(filters)

    quarterly = sid in {REAL, NOMINAL}
    end = table.cutoff
    limit = f"{end.year}Q{(end.month + 2) // 3}" if quarterly else end.isoformat()[:7]
    # Tokyo flash often adds a month to the table before nationwide data exist.
    dates = sorted((code, p) for code in table.axes["time"] if (p := period(code, quarterly)) and p <= limit)
    calendar = dict(dates[-periods - int(sid == CPI):])
    if not calendar:
        raise ValueError("no e-Stat observations in range")
    for code in calendar:
        start, finish = int(code[6:8]), int(code[8:])
        label = f"{start}～{finish}月期" if quarterly else f"{start}月"
        table.require("time", code, code[:4] + "年" + label)
    data = {}
    for cell in table.timed_cells(params, list(calendar)):
        key = tuple(cell["@" + axis] for axis in labels)
        if key not in keys:
            continue  # Extra cells in a rectangular query are not new indicators.
        try:
            value = t.numeric(cell.get("$"))
        except ValueError:
            continue  # Unpublished, confidential or otherwise nonnumeric.
        table.check_unit(cell, unit)
        if sid in {NOMINAL, HOUSEHOLD} and value <= 0:
            continue
        data[key, calendar[cell["@time"]]] = cell

    rows = []
    for metric, fields in selected.items():
        last = max(calendar.values())
        lag = metric in {"JP-CORE", "JP-CORECORE"} and (fields[0][1], last) not in data
        window = list(calendar_window(last, periods + int(lag), quarterly))[:periods]
        for series, key in fields:
            inputs = rules.AUX.get(metric, {})
            output_unit = inputs.get(series, rules.SPEC[metric][1])
            role = "input" if series in inputs else "history"
            gaps = []
            for when in window:
                cell = data.get((key, when))
                if cell is None:
                    gaps.append(when)
                    continue
                basis = cpi_basis(when) if sid == CPI else ({"base_year": base} if base else {})
                rows.append(_row(table, cell, metric, series, when, output_unit, role, **basis))
            if gaps:
                client.issue(f"estat/{metric}/{series}", "核查 e-Stat 历史长度或缺口 " + ", ".join(gaps))
    return rows


# A bounded directional sample for research. These are neither exhaustive
# country totals nor disjoint commodity trees and must never be summed.
TRADE = {"JP-EXPORT": ("輸出", "70000000", "7_機械類及び輸送用機器"),
         "JP-IMPORT": ("輸入", "30000000", "3_鉱物性燃料")}
PARTNERS = {"50105": "105_中華人民共和国", "50304": "304_アメリカ合衆国"}
EDITION = {"確報": "detailed", "輸入9桁速報": "provisional", "確々報": "revised", "確定": "revised"}


def _trade_editions(title):
    # Older tables span several years. SURVEY_DATE only identifies the final
    # year. Parse the title's intervals, including a distinct HS flash month.
    result = {}
    for scope, start, end in re.findall(r"\(([^()]*)\)(?:([0-9]{4})年[~〜])?([0-9]{4})年", norm(title)):
        years = range(int(start or end), int(end) + 1)
        if not 1 <= len(years) <= 5:
            raise ValueError("invalid trade years")
        for low, high, label in re.findall(r"(?:(\d{1,2})[-~〜])?(\d{1,2})月:(輸入9桁速報|確々報|確報|確定)", scope):
            if not 1 <= int(low or high) <= int(high) <= 12:
                raise ValueError("invalid trade month interval")
            for year in years:
                for month in range(int(low or high), int(high) + 1):
                    when = f"{year}-{month:02}"
                    if when in result:
                        raise ValueError("overlapping trade vintages")
                    result[when] = label
    if not result:
        raise ValueError("unrecognized trade vintage")
    return result


def _trade_rows(table, dates, metric, direction):
    _, commodity, category = TRADE[direction]
    if table.axes.keys() != {"cat01", "cat02", "area", "time"} or "運送形態" in table.title:
        raise ValueError("unexpected trade scope")
    table.require("cat01", commodity, category)
    for code, partner in PARTNERS.items():
        table.require("area", code, partner)
    editions = _trade_editions(table.info["TITLE"])
    by_year = defaultdict(list)
    for when, edition in dates.items():
        if editions.get(when) != edition:
            raise ValueError("trade edition changed")
        by_year[when[:4]].append(int(when[5:]))

    # Batch full calendar years together, keeping the partial first and last
    # years narrow. Only the requested monthly amount columns are eligible.
    blocks = defaultdict(list)
    for year, months in by_year.items():
        table.require("time", year + "000000", year + "年")
        blocks[tuple(months)].append(year + "000000")
    for months, times in blocks.items():
        amount = {str(120 + 20 * m): m for m in months}
        for code, m in amount.items():
            table.require("cat02", code, f"{m}月_金額")
        params = dict(cdCat01=commodity, cdCat02=",".join(amount), cdArea=",".join(PARTNERS))
        for cell in table.timed_cells(params, times):
            if cell["@cat01"] != commodity or cell["@area"] not in PARTNERS:
                raise ValueError("trade sample mismatch")
            when = f'{cell["@time"][:4]}-{amount[cell["@cat02"]]:02}'
            table.check_unit(cell, "千円")
            if not re.fullmatch(r"[0-9]+", str(cell.get("$", ""))):
                continue
            yield _row(table, cell, metric, direction[3:] + "-DETAIL", when,
                       "千日元", "detail", commodity=category, country=PARTNERS[cell["@area"]],
                       edition=editions[when], vintage=EDITION[editions[when]], check_only=True)


def _trade(client, tables, metric, periods, as_of, direction):
    titles = ("全国分", "概況品別国別表", TRADE[direction][0])
    choices = defaultdict(set)
    cutoff = as_of.astimezone(rules.JST).strftime("%Y-%m")
    for info in tables:
        title = _title(info)
        if not all(s in title for s in titles) or "運送形態" in title:
            continue
        try:
            editions = _trade_editions(info["TITLE"])
        except ValueError:
            client.issue("estat/trade/" + direction, "无法辨认部分贸易表的月份或版本，请核实目录")
            continue
        for when, edition in editions.items():
            if when < cutoff:
                choices[when].add((info["@id"], edition))
    if not choices:
        raise ValueError("missing national trade table")
    window = list(calendar_window(max(choices), periods, False))
    if window[-1] < next(calendar_window(cutoff, 3, False)):
        client.issue("estat/lag/" + direction, "贸易分项最后可识别月份为 " + window[-1] + "，核对后续发布")
    grouped = defaultdict(dict)
    for when in window:
        if len(choices[when]) == 1:
            sid, edition = next(iter(choices[when]))
            grouped[sid][when] = edition
    rows = []
    for sid, dates in grouped.items():
        try:
            table = Table(client, sid, "00350300", titles, as_of)
            # Validate the complete slice before accepting it. A failure in a
            # separate historical table must not discard other editions.
            rows.extend(list(_trade_rows(table, dates, metric, direction)))
        except (ValueError, LookupError, TypeError, AttributeError, ArithmeticError):
            client.issue("estat/trade/" + sid, "贸易表校验未通过，核对分类、版本和金额单位")
    found = {(r["period"], r["dimensions"]["area"]) for r in rows}
    gaps = [when for when in window if any((when, code) not in found for code in PARTNERS)]
    if gaps:
        client.issue("estat/" + direction, "贸易分项缺口或版本不唯一，不补零、不代填全国总额 " + ", ".join(gaps))
    return sorted(rows, key=lambda r: (r["period"], r["country"]))


def collect(client, metrics: set[str], periods: int, as_of: datetime) -> list[dict]:
    """Fetch only requested series. A database snapshot alone cannot verify the original release."""
    result = []
    for sid, fields in FIELDS.items():
        if not fields.keys() & metrics:
            continue
        try:
            result.extend(_core(client, sid, metrics, periods, as_of))
        except (ValueError, LookupError, TypeError, AttributeError, ArithmeticError):
            client.issue("estat/" + sid, "e-Stat 采集失败，请检查表号、分类、单位、基期及版本可得时间")
    directions = [m for m in TRADE if m in metrics or "JP-TRADE" in metrics]
    if directions:
        try:
            tables = client.search(dict(statsCode="00350300"))
        except ValueError:
            client.issue("estat/trade", "e-Stat 贸易明细目录不可用，核对海关原件")
            return result
        for direction in directions:
            try:
                metric = direction if direction in metrics else "JP-TRADE"
                result.extend(_trade(client, tables, metric, periods, as_of, direction))
            except (ValueError, LookupError, TypeError, AttributeError, ArithmeticError):
                client.issue("estat/trade/" + direction, "核对贸易明细年度、统计范围和月度版本，仅作分项核验")
    return result
