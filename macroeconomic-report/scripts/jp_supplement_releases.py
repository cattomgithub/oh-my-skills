"""Dated original releases for the three Japanese Dashboard supplements."""
from __future__ import annotations

import re
from datetime import date, datetime, time

if __package__:
    from . import jp_dashboard, jp_rules, jp_tables as t
else:
    import jp_dashboard
    import jp_rules
    import jp_tables as t


CGPI = "https://www.boj.or.jp/en/statistics/pi/cgpi_release/index.htm"
IMPORTS = {"JP-IMPORTJPY": 8, "JP-IMPORTFX": 10}


def _row(metric, period, value, edition, flash, revised=False, **extra):
    return t.obs(metric, period, t.one_decimal(value), metric.removeprefix("JP-"),
                 role="history", basis=jp_dashboard.SUPPLEMENTS[metric], release_period=edition,
                 status="preliminary" if flash else "revised" if revised else "verified",
                 vintage="flash" if flash else "final", **extra)


def fixedpay(raw, edition, flash, periods):
    """Read nominal scheduled and overtime pay, not special payments or real pay."""
    rows = t.sheet(raw, "賃金指数")
    if not (re.search(r"(?<!\d)5人以上", rows[3]["A"]) and rows[4]["C"].replace(" ", "") == "調査産業計"
            and rows[6]["D"] == "前年比" and rows[7]["D"] == "%"):
        raise ValueError("unexpected fixed-pay coverage or unit")
    start, = [i for i, row in rows.items() if row.get("A", "").replace(" ", "") == "きまって支給する給与"]
    year, values = None, {}
    for i, row in rows.items():
        if i <= start:
            continue
        label = row.get("A", "").replace(" ", "")
        m = re.fullmatch(r"(?:(\d{4})年)?(\d+)月(\(速報\))?", label)
        if not m:
            if values:
                break
            continue
        year = int(m[1]) if m[1] else year
        if not year:
            raise ValueError("missing year in fixed-pay block")
        period = date(year, int(m[2]), 1).isoformat()[:7]
        if period in values or bool(m[3]) != (period == edition and flash):
            raise ValueError("ambiguous fixed-pay period or vintage")
        values[period] = row["D"]
    if not values or max(values) != edition:
        raise ValueError("wrong fixed-pay month")
    for p in sorted(values)[-periods:]:
        yield _row("JP-FIXEDPAY", p, values[p], edition, p == edition and flash, revised=True)


def _wages(reader):
    entries = set()
    for url, _, _ in reader.links(reader.routes["wages"]):
        match = re.search(r"/monthly/r\d+/(\d\d)(\d\d)([rp])/", url)
        if match:
            period = f"20{match[1]}-{match[2]}"
            if period <= reader.end.isoformat():
                entries.add((period, match[3], url))
    for edition, version, url in sorted(entries, reverse=True)[:4]:
        links = reader.links(url)
        if not links:
            continue
        label = "速報" if version == "p" else "確報"
        release = re.search(r"(\d{4})(?:\(令和\d+\))?年(\d+)月分結果" + label +
                            r"\s+(20\d\d(?:\(令和\d+\))?年\d+月\d+日)", t.page(reader.get(url)))
        if not release or f"{release[1]}-{int(release[2]):02}" != edition:
            continue
        day = t.jpdate(re.sub(r"\(令和\d+\)", "", release[3]))
        if day > reader.end or day.isoformat()[:7] <= edition:
            continue
        for path, _, _ in links:
            if not path.endswith("/xls/" + edition[2:].replace("-", "") + "t01" + version + ".xlsx"):
                continue
            rows = reader.read(path, lambda b: fixedpay(b, edition, version == "p", reader.n), day)
            if rows:
                return rows
    return []


def _month(name, year):
    return f"{year}-{datetime.strptime(name[:3], '%b').month:02}"


def imports(raw, edition, day, metrics, periods):
    """BOJ CGPI first page. Column pairs 8/9 and 10/11 (one-based) cover import prices."""
    text = t.clean(t.pdf(raw)).replace("−", "-")
    header = t.match(r"FOR RELEASE (\d+):(\d\d) A\.M\. \w+, (\w+ \d+, 20\d\d) "
                     r"Monthly Report on the Corporate Goods Price Index \( ?Preliminary Figures for "
                     r"(\w+) (20\d\d) ?\)", text)
    if (t.eng(header[3]) != day or _month(header[4], header[5]) != edition or day.isoformat()[:7] <= edition
            or not re.search(r"CY2020\s*=\s*100,\s*%", text) or "Import Price Index" not in text
            or "Yen basis Contract currency basis Yen basis Contract currency basis" not in text
            or "Yearly change" not in text):
        raise ValueError("check CGPI month, basis, release or table headings")
    released = datetime.combine(day, time(int(header[1]), int(header[2])), jp_rules.JST)
    # Names and values can span lines in the PDF. Count all 12 columns, including
    # the final exchange-rate change, before selecting the two year-on-year rates.
    table = text.split("Notes:", 1)[0]
    number = r"(?:r\s+)?[+-]?\d+\.\d+"
    pattern = (r"(?:(20\d\d)/\s*)?([A-Z][a-z]+)\.?\s+(Preliminary Figures\s+)?"
               rf"({number}(?:\s+{number}){{11}})(?=\s+(?:20\d\d/|[A-Z])|\s*$)")
    year, values = None, {}
    for m in re.finditer(pattern, table):
        year = m[1] or year
        if not year:
            raise ValueError("unknown CGPI year")
        p = _month(m[2], year)
        if p in values or bool(m[3]) != (p == edition):
            raise ValueError("ambiguous CGPI period or vintage")
        values[p] = re.findall(number, m[4])
    if not values or max(values) != edition:
        raise ValueError("wrong CGPI edition")
    for p in sorted(values)[-periods:]:
        for metric, i in IMPORTS.items():
            if metric not in metrics:
                continue
            value = values[p][i]
            yield _row(metric, p, value.split()[-1], edition, p == edition, value.startswith("r"),
                       base_year=2020, publication_day=day.isoformat(), released=released.isoformat(),
                       precision="minute")


def _imports(reader, wanted):
    for url, _, before in reader.links(CGPI):
        match = re.search(r"/cgpi(\d\d)(\d\d)\.pdf$", url)
        entry = re.search(r"([A-Za-z]+\.? \d+, 20\d\d) ([A-Za-z]+) (20\d\d)$", before)
        if not match or not entry:
            continue
        day = t.eng(entry[1])
        edition = f"20{match[1]}-{match[2]}"
        if day > reader.end or _month(entry[2], entry[3]) != edition:
            continue
        return reader.read(url, lambda b: [r for r in imports(b, edition, day, wanted, reader.n)
                                            if datetime.fromisoformat(r["released"]) <= reader.args.as_of])
    return []


def collect(reader):
    wanted = set(reader.args.supplements)
    result = []
    for selected, fetch in ((wanted & {"JP-FIXEDPAY"}, _wages),
                            (wanted & IMPORTS.keys(), lambda r: _imports(r, wanted))):
        if not selected:
            continue
        try:
            rows = fetch(reader)
        except (ValueError, LookupError, TypeError, ArithmeticError, OSError):
            rows = []
        if not rows:
            reader.issues["/".join(sorted(selected))] = "补充项当期原件未核实，核对月报发行日期和发布版本"
        result.extend(rows)
    return result
