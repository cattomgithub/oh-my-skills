"""Public Japanese statistical tables. Parse the benchmark and period before the value."""
from __future__ import annotations

import csv
import html
import io
import re
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET

if __package__:
    from .policy_tables import excel_rows, number
else:
    from policy_tables import excel_rows, number


def decode(raw):
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp932")


def clean(text):
    text = re.sub(r"<!--.*?-->|<(script|style)\b[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
    return " ".join(unicodedata.normalize("NFKC", html.unescape(re.sub("<[^>]*>", " ", text))).split())


def page(raw):
    return clean(decode(raw))


def pdf(raw, pages=1, require=""):
    """Read a bounded public PDF or a browser text extract. No OCR guesses."""
    if not raw.startswith(b"%PDF"):
        text = raw.decode("utf-8-sig")
        if "<html" in text.lower():
            raise ValueError("expected a PDF or plain text")
        return text
    try:
        from pypdf import PdfReader
        doc = PdfReader(io.BytesIO(raw))
        if 1 <= len(doc.pages) <= 150:
            text = "\n".join(p.extract_text() for p in doc.pages[:pages])
            if text.strip() and require in text:
                return text
    except Exception:
        pass  # Optional reader or a font that needs native PDF support.
    return native_pdf(raw, str(pages))


@lru_cache(maxsize=1)
def swift_cache():
    return tempfile.TemporaryDirectory(prefix="jp-pdf-")


def native_pdf(raw, mode):
    if sys.platform == "darwin" and Path("/usr/bin/swift").exists():
        try:
            proc = subprocess.run(["/usr/bin/swift", "-module-cache-path", swift_cache().name,
                                   str(Path(__file__).with_name("jp_pdf.swift")), mode],
                                  input=raw, capture_output=True, timeout=90)
            text = proc.stdout.decode()
            if not proc.returncode and text.strip():
                return text
        except (OSError, subprocess.TimeoutExpired):
            pass
    raise ValueError("check PDF in browser or provide visible text (optional pypdf / macOS PDFKit)")


def match(pattern, text):
    result = re.search(pattern, text, re.S)
    if not result:
        raise ValueError("unrecognized official table, period or benchmark")
    return result


def eng(s):
    return datetime.strptime(s.replace("Sept.", "Sep.").replace(".", "")[:3] + s[s.index(" "):],
                             "%b %d, %Y").date()


def jpdate(s):
    m = match(r"(令和)?(\d+)年(?:\((?:令和\d+|\d{4})年\))?(\d+)月(\d+)日", s)
    return date(int(m[2]) + (2018 if m[1] else 0), int(m[3]), int(m[4]))


def period_of(s):
    m = match(r"(20\d\d)年(?:\(令和\d+年\))?(\d+)月分", s)
    return date(int(m[1]), int(m[2]), 1).isoformat()[:7]


def numeric(value):
    if isinstance(value, Decimal):
        return number(value)
    s = str(value).strip().replace("△", "-").replace("▲", "-").replace("−", "-")
    if not re.fullmatch(r"[-+]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", s):
        raise ValueError("missing/non-numeric observation")
    return number(s.replace(",", ""))


def obs(metric, period, value, series, unit="%", **fields):
    return dict(metric=metric, period=period, value=format(numeric(value), "f"), series=series,
                unit=unit, **fields)


def gdp(raw, kind, last, count):
    headers = {"gaku-mk": "名目季節調整系列", "ritu-jk": "実質季節調整系列(前期比)",
               "nritu-jk": "実質季節調整系列(年率)", "kiyo-jk": "実質季節調整系列(寄与度)"}
    table = list(csv.reader(io.StringIO(decode(raw))))
    if table[0][0].strip() != headers[kind] or table[2][1] != "国内総生産(支出側)":
        raise ValueError("GDP nominal/real or annualization mismatch")
    quarterly = {}
    year = None
    for cells in table[7:]:
        key = re.fullmatch(r"(?:(\d{4})/)?(1-3|4-6|7-9|10-12)\.", cells[0].replace(" ", "")) if cells else None
        if not key:
            continue
        year = key[1] or year
        quarter = int(key[2].split("-")[1]) // 3
        p = f"{year}Q{quarter}"
        if not year or p in quarterly or (quarter == 1) != bool(key[1]):
            raise ValueError("ambiguous ESRI year/quarter")
        quarterly[p] = cells
    if not quarterly or max(quarterly) != last:
        raise ValueError("GDP vintage and data endpoint differ")
    for p in sorted(quarterly)[-count:]:
        cells = quarterly[p]
        if kind == "gaku-mk":
            if "10億円" not in "".join(table[0]):
                raise ValueError("expected nominal billion yen")
            for category, metric, series in (("民間最終消費支出", "JP-CONS", "CONSUMPTION-SA"),
                                             ("民間企業設備", "JP-EQUIP", "EQUIPMENT-SA")):
                yield obs(metric, p, cells[table[2].index(category)], series, "十亿日元", role="input")
                yield obs(metric, p, cells[1], "GDP-SA", "十亿日元", role="input")
        elif kind == "kiyo-jk":
            for col, series in ((table[2].index("国内需要"), "DOMESTIC"), (table[3].index("純輸出"), "NET-EXPORTS")):
                yield obs("JP-GDP", p, cells[col], series, "百分点", role="input")
        elif kind == "ritu-jk":
            yield obs("JP-GDP", p, cells[1], "REAL-QOQ")
        else:
            yield obs("JP-ANNUAL", p, cells[1], "REAL-SAAR")


def price(raw, tokyo=False, label=""):
    text = clean(pdf(raw)) if raw.startswith(b"%PDF") else page(raw)
    ref = label or text
    if ("東京都区部" if tokyo else "全国") not in ref:
        raise ValueError("wrong CPI geography")
    period = period_of(ref)
    published = jpdate(match(r"(\d{4}年\d+月\d+日)公表", ref)[1])
    if label and "月分" in text and period_of(text) != period:
        raise ValueError("CPI PDF period differs from index")
    codes = {1: ("JP-TOKYO", "TOKYO-ALL"), 2: ("JP-TOKYOCORE", "TOKYO-EX-FRESH")} if tokyo else {
        2: ("JP-CORE", "JP-EX-FRESH"), 3: ("JP-CORECORE", "JP-EX-FRESH-ENERGY")}
    titles = {1: "総合指数", 2: "生鮮食品を除く総合指数", 3: "生鮮食品及びエネルギーを除く総合指数"}
    for index, (metric, series) in codes.items():
        segment = match(rf"\({index}\)\s*{titles[index]}\s*は.{{0,40}}?前年同月比は\s*(.{{1,23}})", text)[1]
        segment = segment.replace(" ", "")
        if re.match("前[年同月と]*同水準|変動なし", segment):
            change = 0
        else:
            m = match(r"^([\d.]+)%の(上昇|下落|低下|横ばい)", segment)
            change = numeric(m[1]) * (-1 if m[2] in ("下落", "低下") else 1)
        yield obs(metric, period, change, series, published=published,
                  status="preliminary" if tokyo else "verified", vintage="flash" if tokyo else "first")


def tokyo_history(raw, edition, count):
    """e-Stat table 1-2 carries the Tokyo flash month after the final reference month."""
    rows = sheet(raw, "bm01-2 (3)")
    basis = match(r"^(20\d\d)年基準消費者物価指数", rows[4]["I"])[1]
    if (rows[6]["I"] != "中分類指数(東京都区部)" or rows[7]["H"] != "月次,前年同月比(%)"
            or "最新月の数値は速報値" not in rows[8]["H"]
            or (rows[10]["M"], rows[10]["N"]) != ("0001", "0161")
            or not rows[11]["M"].startswith("総合") or not rows[11]["N"].startswith("生鮮食品を除く総合")
            or not all(rows[14][c] == "前年同月比" and rows[15][c] == "%" for c in ("M", "N"))):
        raise ValueError("check Tokyo CPI geography, vintage and year-on-year headings")
    values = {}
    for cells in rows.values():
        m = re.fullmatch(r"((?:19|20)\d\d)00(0[1-9]|1[012])\2", cells.get("H", ""))
        if not m:
            continue
        p = f"{m[1]}-{m[2]}"
        if p in values or cells["J"] != "13100" or not cells["K"].startswith("東京都区部"):
            raise ValueError("ambiguous Tokyo CPI month or region")
        values[p] = cells
    latest = max(values)
    if (date.fromisoformat(latest+"-01") - timedelta(days=1)).isoformat()[:7] != edition:
        raise ValueError("check Tokyo CPI workbook against its directory")
    for p in sorted(values)[-count:]:
        flash = p == latest
        for metric, series, col in (("JP-TOKYO", "TOKYO-ALL", "M"), ("JP-TOKYOCORE", "TOKYO-EX-FRESH", "N")):
            yield obs(metric, p, one_decimal(values[p][col]), series, base_year=int(basis),
                      vintage="flash" if flash else "final", status="preliminary" if flash else "revised")


def labor(raw):
    text = page(raw)
    rate = match(r"完全失業率\(季節調整値\)は([\d.]+)%", text)[1]
    yield obs("JP-UR", period_of(text), rate, "UR-SA", published=jpdate(match(r"(\d{4}年\d+月\d+日)公表", text)[1]))


def household(raw):
    text = page(raw)
    published = datetime.strptime(match(r"Released on (\d+ [A-Za-z]+ \d{4})", text)[1], "%d %B %Y").date()
    sub = text.split("Expenditures for Two-or-more-person Households", 1)[1].split("(2)", 1)[0]
    m = match(r"consumption expenditures per household for (\w+ \d{4}) was ([\d,]+) yen", sub)
    period = datetime.strptime(m[1], "%B %Y").strftime("%Y-%m")
    yield obs("JP-HHSPEND", period, m[2], "HOUSEHOLD-2+", "日元", published=published)
    change = match(r"(up|down) ([\d.]+)% in real terms from the previous year", sub)
    yield obs("JP-REALCONS", period, numeric(change[2]) * (-1 if change[1] == "down" else 1),
              "HOUSEHOLD-REAL-YOY", published=published)


def sheet(raw, name):
    return {int(row["_row"]): {k: unicodedata.normalize("NFKC", v).strip() for k, v in row.items()}
            for row in excel_rows(raw, name, header=False)}


def one_decimal(s):
    x = numeric(s)
    rounded = x.quantize(Decimal("0.1"))
    if abs(x - rounded) > Decimal("1e-10"):
        raise ValueError("verify table precision")
    return rounded


def wages(raw, period, flash=None):
    rows = sheet(raw, "賃金指数")
    if not ("5人以上" in rows[3]["A"] and "調査産業計" in rows[4]["C"].replace(" ", "")
            and rows[6]["D"] == "前年比" and rows[6]["E"].startswith("実質前年比")
            and "現金給与総額" in rows[8]["A"].replace(" ", "")):
        raise ValueError("expected all-industry total cash earnings, 5+ employees")
    reference = date.fromisoformat(period + "-01")
    year = reference.year
    found = {}
    for i, cells in rows.items():
        if i <= 8:
            continue
        key = cells.get("A", "").replace(" ", "")
        m = re.fullmatch(r"(?:(\d{4})年)?(\d+)月(\(速報\))?", key)
        if not m:
            if found:
                break
            continue
        if m[1]:
            year = int(m[1])
        elif not found and int(m[2]) > reference.month:
            year -= 1
        p = date(year, int(m[2]), 1).isoformat()[:7]
        if m[3] and (p != period or flash is False):
            raise ValueError("unexpected provisional wage label")
        if p in found:
            raise ValueError("duplicate wage period")
        found[p] = cells
    if not found or max(found) != period:
        raise ValueError("wrong wage vintage")
    for p, row in found.items():
        yield obs("JP-WAGE", p, one_decimal(row["D"]), "CASH-YOY")
        yield obs("JP-REALWAGE", p, one_decimal(row["E"]), "REAL-EX-RENT-YOY")


def wage_pdf(raw, period):
    t = clean(pdf(raw))
    if period_of(t) != period:
        raise ValueError("wrong wage release")
    for metric, series, start in (("JP-WAGE", "CASH-YOY", "名目賃金"), ("JP-REALWAGE", "REAL-EX-RENT-YOY",
                                  "消費者物価指数(持家の帰属家賃を除く総合)で実質化")):
        m = match(start.replace("(", r"\(").replace(")", r"\)") +
                  r".{0,100}?現金給与総額.{0,40}?\(([\d.]+)%(増|減)\)", t)
        yield obs(metric, period, numeric(m[1]) * (-1 if m[2] == "減" else 1), series)


def production(raw, period, flash):
    rows = sheet(raw, "鉱工業")
    if not (rows[1]["A"].startswith("速報" if flash else "確報")
            and rows[4]["C"] == "Production" and rows[6]["C"] == "Seasonally Adjusted Index"
            and rows[8]["C"].startswith("%Change From Previous Month")):
        raise ValueError("wrong IIP field or vintage")
    values = {}
    for cells in rows.values():
        key = re.fullmatch(r"(\d{4})00(0[1-9]|1[0-2])\2", cells.get("A", ""))
        if key:
            values[f"{key[1]}-{key[2]}"] = one_decimal(cells["C"])
    if not values or max(values) != period:
        raise ValueError("wrong IIP month")
    yield obs("JP-IP", period, values[period], "PRODUCTION-SA-MOM")


def shunto(raw, year, round_no):
    text = clean(pdf(raw))
    scan = raw.startswith(b"%PDF") and len(text) < 100
    if scan:
        text = clean(native_pdf(raw, "scan"))
    if str(year) not in text or not re.search(rf"第\s*{round_no}\s*回", text):
        raise ValueError("wrong Rengo round")
    for metric, series, pattern in (
            ("JP-PAY", "TOTAL-INCL-STEP", r"平均賃金方式で回答を引き出した\s*([\d,]+)\s*組合の加重平均\(規模計\)は"),
            ("JP-BASE", "BASE-ONLY", r"賃上げ分が明確にわかる\s*([\d,]+)\s*組合の賃上げ分(?:\(規模計\))?は")):
        result = match(pattern + r"\s*[\d,]+\s*円[・、]\s*([\d.]+)%", text)
        yield obs(metric, str(year), result[2], series, sample=result[1].replace(",", ""),
                  item=str(round_no), scan=scan)


def forecast(raw):
    text = clean(pdf(raw, 11))
    published = eng(match(r"([A-Z][a-z]+ \d+, 20\d\d) Bank of Japan Outlook for Economic", text)[1])
    block = text.split("Real GDP CPI", 1)[1]
    for year, mid in re.findall(r"Fiscal (20\d\d) [-+\d.]+ to [-+\d.]+ \[([-+\d.]+)\]", block):
        yield obs("JP-FORECAST", published.isoformat()[:7], mid, "REAL-GDP-MEDIAN",
                  published=published, horizon="FY" + year)


def tankan(raw):
    text = pdf(raw, 5)
    header = clean(text[:500])
    p = datetime.strptime(match(r"Tankan Summary \((\w+ 20\d\d)\)", header)[1], "%B %Y")
    published = eng(match(r"([A-Z][a-z]+ \d+, 20\d\d)", header)[1])
    period = f"{p.year}Q{(p.month+2)//3}"
    if "Large Enterprises" not in text or not re.search(r"Actual\s+result\s+Forecast", text):
        raise ValueError("check Tankan enterprise size and forecast columns")
    # The six large-enterprise cells are distinct even where the PDF joins small-firm columns.
    business = text.split("Changes Changes Changes Changes Changes Changes", 1)[1].split("All industries", 1)[0]
    for code, title in (("JP-MFG", "Manufacturing"), ("JP-NONMFG", "Nonmanufacturing")):
        values = match(r"(?m)^" + title + r" +((?:-?\d+ +){5}-?\d+) +", business)[1].split()
        if int(values[2]) - int(values[0]) != int(values[3]) or int(values[4])-int(values[2]) != int(values[5]):
            raise ValueError("Tankan DI change mismatch")
        yield obs(code, period, values[2], "LARGE-DI", "点", published=published)
        yield obs(code, period, values[4], "LARGE-OUTLOOK", "点", published=published, role="input")
    block = text.split("Fixed Investment including Land Purchasing Expenses", 1)[1][:950]
    year = match(r"FY 20\d\d\s+FY (20\d\d)", block)[1]
    capex = match(r"Large Manufacturing.{0,190}?Enterprises Nonmanufacturing.{0,200}?"
                  r"All industries\s+[-.\d]+\s+(?:-|[-.\d]+)\s+([-.\d]+)\s", block)[1]
    yield obs("JP-CAPEX", period, capex, "LARGE-ALL-LAND", published=published, horizon="FY" + year)


def policy(raw):
    text = clean(pdf(raw, 4))
    published = eng(match(r"([A-Z][a-z]+ \d+, 20\d\d) Bank of Japan", text)[1])
    rate = match(r"The Bank will encourage the uncollateralized overnight call rate to remain at around "
                 r"([-.\d]+) percent", text)[1]
    yield obs("JP-RATE", published.isoformat(), rate, "CALL-TARGET", published=published)
    pace = re.search(r"at the MPM held today, the Bank decided to sell its ETF holdings.{0,145}?set the pace of sales at about ([\d,]+) billion yen per year \(on a book value basis\)", text)
    effective = re.search(r"change will be implemented in (\w+ 20\d\d)", text)
    if pace and effective and "sales of ETFs" in text:
        month = datetime.strptime(effective[1], "%B %Y").strftime("%Y-%m")
        yield obs("JP-ETF", published.isoformat(), pace[1], "ETF-PLAN", "十亿日元/年",
                  published=published, role="input", effective=month)


def bonds(raw, period):
    rows = sheet(raw, "実績確報（Final_Figures）")
    month = datetime.strptime(rows[9]["B"].strip("() "), "%B, %Y").strftime("%Y-%m")
    if (month != period or "100 million yen" not in rows[11]["F"] or "Figures" not in rows[12]["E"]
            or "Previous year" in rows[12]["E"]):
        raise ValueError("check current month, scale and actual column of BOJ operations")
    value, = [r["E"] for r in rows.values() if "Outright purchases of JGBs" in r.get("D", "")]
    yield obs("JP-BUY", period, value, "JGB-ACTUAL", "亿日元")


def awards(raw, edition):
    """Regular fixed-rate JGB operations, auction date and successful bid amount."""
    rows = sheet(raw, "ope1")
    month = match(r"Market Operations by the Bank of Japan \((\w+ 20\d\d)\)", rows[2]["A"])[1]
    published = eng(rows[4]["A"])
    if (datetime.strptime(month, "%B %Y").strftime("%Y-%m") != edition
            or published.isoformat()[:7] <= edition
            or not rows[10]["A"].startswith("Outright Purchases of JGBs (Excluding Floating-rate Bonds and Inflation-indexed Bonds)")
            or "100 million yen" not in rows[11]["L"] or rows[12]["F"] != "落札額"
            or rows[16]["A"] != "Offer" or rows[16]["F"] != "Successful"
            or "Residual Maturity" not in rows[15]["K"]):
        raise ValueError("check BOJ operation, dates, amount and maturity")
    seen = set()
    for i, row in rows.items():
        if i <= 18:
            continue
        if not re.fullmatch(r"\d{5}", row.get("A", "")):
            break
        offer = date(1899, 12, 30) + timedelta(days=int(row["A"]))
        tenor, amount = row["L"], numeric(row["F"])
        if (offer.isoformat()[:7] != edition or not re.search(r"\d+ years?\b", tenor)
                or amount < 0 or (offer, tenor) in seen):
            raise ValueError("check BOJ award day and tenor")
        seen.add((offer, tenor))
        yield obs("JP-BUY", offer.isoformat(), amount, "JGB-AWARD", "亿日元", item=tenor,
                  role="input", published=published, release_period=edition,
                  basis="日银常规固定利率国债中标面额，按操作日及剩余期限，剔除浮息与通胀挂钩债")


def bond_plan(raw):
    text = clean(pdf(raw))
    m = match(r"Quarterly Schedule of Outright Purchases of Japanese Government Bonds .*?"
              r"\(([A-Za-z]+)[-–]([A-Za-z]+) (20\d\d)\)", text)
    start, end = (datetime.strptime(s, "%B").month for s in (m[1], m[2]))
    if end != start+2 or "Monthly purchase size" not in text or "100 million yen" not in text:
        raise ValueError("unexpected BOJ schedule period or scale")
    total = match(r"計\s*([\d,]+)\s", text)[1]
    for month in range(start, end+1):
        yield obs("JP-BUY", f"{m[3]}-{month:02}", total, "JGB-PLAN", "亿日元", role="input")


def holdings(raw):
    text = page(raw)
    result = match(r"Bank of Japan Accounts \((\w+ \d+, 20\d\d)\) (\w+ \d+, 20\d\d) Bank of Japan "
                   r"Assets \(thousand yen\)", text)
    close, published = eng(result[1]), eng(result[2])
    if close.month == date.fromordinal(close.toordinal()+1).month or published <= close:
        raise ValueError("not a month-end BOJ account")
    amount = match(r"Pecuniary trusts \(index-linked exchange-traded funds held as trust property\) "
                   r"(?:\d\s+)?([\d,]+)", text)[1]
    yield obs("JP-ETF", close.isoformat()[:7], amount, "ETF-BOOK", "千日元", published=published, role="input")


def fxintervention(raw):
    text = page(raw)
    era = r"令和\d+年\d+月\d+日"
    published = jpdate(match(r"English\s*(" + era + ")", text)[1])
    money = r"((?:[\d,]+兆)?(?:[\d,]+億)?)円"
    def amount(s):
        if s == "0":
            return Decimal(0)
        value = re.fullmatch(r"(?:(\d+)兆)?(?:([\d,]+)億)?", s)
        if not s or not value:
            raise ValueError("missing intervention amount")
        return numeric(value[1] or "0") * 10000 + numeric(value[2] or "0")

    total = amount(match(r"における外国為替平衡操作額\s*" + r"(0|(?:[\d,]+兆)?(?:[\d,]+億)?)円", text)[1])
    window = re.search(r"(" + era + r")[~〜](" + era + r")における外国", text)
    if window:
        start, end = (jpdate(s).isoformat() for s in window.groups())
        yield obs("JP-FXINT", end, total, "INTERVENTION", "亿日元", published=published, start=start, end=end)
        return
    q = match(r"令和(\d+)年(\d+)月[~〜](?:令和\d+年)?(\d+)月期における", text)
    period = f"{2018+int(q[1])}Q{int(q[3])//3}"
    parts = []
    for day, v, side in re.findall(r"(" + era + r")\s*" + money + r"\s*([^\d]{1,15}売り\s*\S+?買い)", text):
        when = jpdate(day)
        if f"{when.year}Q{(when.month+2)//3}" != period:
            raise ValueError("intervention outside quarter")
        parts.append(obs("JP-FXINT", when.isoformat(), amount(v), "DAILY", "亿日元", published=published,
                         role="input", item=side, horizon=period))
    if sum(number(r["value"]) for r in parts) != total:
        raise ValueError("reconcile intervention dates and quarterly total manually")
    yield obs("JP-FXINT", period, total, "QUARTER", "亿日元", published=published, role="input")
    yield from parts


def trade(raw):
    if raw.lstrip().startswith(b"<?xml"):
        block = ET.fromstring(raw).find("./sogakutsuki")
        title = block.findtext("title")
        published = eng(block.findtext("kohyoymd"))
        items = [block.findtext(k+"/sogakutonen") for k in ("export", "import", "sashihiki")]
        changes = [block.findtext(k+"/nobiritsu") for k in ("export", "import")]
    else:
        text = page(raw)
        published = eng(match(r"(\w+ \d+, 20\d\d) Release Ministry of Finance", text)[1])
        title = text.split("Total", 1)[0]
        t = match(r"not seasonally adjusted \).*?millions of YEN.*?Exports ([\d,]+) [\d,]+ ([△\d.-]+) "
                  r"Imports ([\d,]+) [\d,]+ ([△\d.-]+) Balance ([△\d,-]+)", text)
        items, changes = [t[1], t[3], t[5]], [t[2], t[4]]
    if re.search(r"First \d+ days", title, re.I):
        raise ValueError("partial-month trade release")
    month = match(r"Value of Exports and Imports (\w+ 20\d\d)", title)[1]
    p = datetime.strptime(month, "%B %Y").strftime("%Y-%m")
    if abs(numeric(items[0]) - numeric(items[1]) - numeric(items[2])) > 1:
        raise ValueError("trade balance mismatch")
    for key, value, series in (("EXPORT", changes[0], "EXPORT-YOY"), ("IMPORT", changes[1], "IMPORT-YOY"),
                               ("TRADE", items[2], "BALANCE")):
        provisional = ("Provisional" in title if key == "TRADE" else
                       re.search(key.title()+r"s:\s*Provisional", title) or "Provisional" in title and "Detailed" not in title)
        revised = "Fixed Annual" in title or "Revised" in title
        yield obs("JP-"+key, p, value, series, "百万日元" if key == "TRADE" else "%", published=published,
                  status="preliminary" if provisional else "revised" if revised else "verified",
                  vintage="provisional" if provisional else "revised" if revised else "detailed")


def fiscal(raw, year):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", pdf(raw, 12, "財政経費")))
    if "一般会計財政収支" not in text:
        raise ValueError("not a general-account analysis")
    m = match(rf"(?<!\d){year-2018}年度においては、GDP成長率は.{{0,32}}?税収等は、.{{0,140}}?"
              r"して([\d.]+)兆円となっている。また、財政経費は、.{0,55}?して([\d.]+)兆円となっている", text)
    for key, value in zip(("ADJ-REVENUE", "FISCAL-EXPENSE"), m.groups()):
        yield obs("JP-DEFICIT", f"FY{year}", value, key, "万亿日元", vintage=f"FY{year}", role="input")


def market(raw, nikkei=False):
    rows = csv.reader(io.StringIO(decode(raw)))
    if nikkei and not decode(raw).startswith("Date of Data") and b"Close" in raw:
        text = page(raw).replace("|", " ")
        if "Nikkei 225" not in text:
            raise ValueError("wrong Nikkei archive")
        block = re.split(r"Date\s+Open\s+High\s+Low\s+Close", text, maxsplit=1)[1]
        fields = re.findall(r"([A-Za-z]{3}/\d{2}/20\d\d)" + r"\s+([\d,.]+)" * 4, block)
        converted = io.StringIO()
        writer = csv.writer(converted)
        writer.writerow(["Date of Data", "Close", "Open", "High", "Low"])
        for day, opening, high, low, close in fields:
            writer.writerow([datetime.strptime(day, "%b/%d/%Y").strftime("%Y/%m/%d"), close, opening, high, low])
        yield from market(converted.getvalue().encode(), True)
        return
    japanese = False
    if nikkei:
        header = next(rows)
        if header not in (["Date of Data", "Close", "Open", "High", "Low"], ["データ日付", "終値", "始値", "高値", "安値"]):
            raise ValueError("expected Nikkei 225 daily OHLC table")
        fields = [(1, "XA-NIKKEI", "NK225")]
    else:
        title = "".join(next(rows))
        japanese = "国債金利情報" in title and "単位 : %" in title
        if not japanese and "Unit : %" not in title:
            raise ValueError("expected MOF yield percent")
        header = next(rows)
        if japanese and header[0] == "基準日":
            header = ["Date"] + [c.replace("年", "Y") for c in header[1:]]
        if header[0] != "Date" or any(header.count(t) != 1 for t in ("10Y", "30Y")):
            raise ValueError("invalid JGB tenors")
        fields = [(header.index(t), "JP-JGB"+t[:-1], "JGB"+t[:-1]) for t in ("10Y", "30Y")]
    seen = set()
    for row in rows:
        if japanese and row:
            m = re.fullmatch(r"([SHR])(\d+)\.(\d+)\.(\d+)", row[0])
            if m:
                year = {"S":1925, "H":1988, "R":2018}[m[1]] + int(m[2])
                row[0] = f"{year}/{m[3]}/{m[4]}"
        if not row or not re.match(r"\d{4}/", row[0]):
            continue
        period = datetime.strptime(row[0], "%Y/%m/%d").date()
        if period in seen or period.weekday() > 4 and (nikkei or period.year >= 1990):
            raise ValueError("duplicate or invalid market date")
        seen.add(period)
        stamp = "15:30" if nikkei and period >= date(2024, 11, 5) else "15:00"
        for col, metric, series in fields:
            if row[col] in ("", "-"):
                continue
            if nikkei and not 0 < numeric(row[4]) <= numeric(row[1]) <= numeric(row[3]):
                raise ValueError("invalid Nikkei daily close")
            yield obs(metric, period.isoformat(), row[col], series, "点" if nikkei else "%",
                      quoted=f"{period}T{stamp}:00+09:00")


def usd(raw):
    text = clean(pdf(raw))
    p = eng(match(r"([A-Z][a-z]+ \d+, 20\d\d)", text)[1])
    quote = match(r"US dollar/yen Euro/US dollar.*?At 17:00 JST ([\d.]+)-\d+", text)
    if numeric(quote[1]) <= 0 or p.weekday() > 4:
        raise ValueError("check BOJ daily FX observation")
    yield obs("XA-USDJPY", p.isoformat(), quote[1], "BOJ-17-BID", "日元/美元", quoted=f"{p}T17:00:00+09:00")


def money(raw):
    text = clean(pdf(raw))
    p = datetime.strptime(match(r"Money Stock \(Preliminary Figures for (\w+ 20\d\d)\)", text)[1], "%B %Y")
    published = eng(match(r"FOR RELEASE: 8:50 a.m. (\w+ \d+, 20\d\d)", text)[1])
    line = text.split("Average amounts outstanding, trillions of yen)", 1)[1]
    if "M2 M3" not in text or "M2" not in text.split("Average amounts outstanding")[0]:
        raise ValueError("check money stock columns")
    # BOJ prints the revised prior month before the current preliminary value.
    # Only the first amount in each row is unadjusted M2.
    prev = p - timedelta(days=1)
    amount = r"([\d,]+\.\d+)\s"
    previous = re.match(rf"\s*{prev.year}\s*/\s*{prev.month}\s+(r )?{amount}", line)
    period = p.strftime("%Y-%m")
    value = match(rf"\s{p.month} (?:r )?{amount}", " "+line)[1]
    yield obs("GL-MONEY", period, numeric(value)*1000, "JP-M2", "十亿日元",
              published=published, role="input", release_period=period, status="preliminary")
    if previous:
        yield obs("GL-MONEY", prev.strftime("%Y-%m"), numeric(previous[2])*1000, "JP-M2", "十亿日元",
                  published=published, role="input", release_period=period,
                  status="revised" if previous[1] else "verified")


def bis(raw, assets):
    name = "WS_CBTA" if assets else "WS_XRU"
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        info = archive.getinfo(name+"_csv_flat.csv")
        if info.file_size > 500_000_000:
            raise ValueError("unexpected BIS data size")
        with archive.open(info) as stream:
            columns = next(csv.reader([stream.readline().decode()]))
            if not columns[4].startswith("REF_AREA:") or not any(k.startswith("OBS_VALUE:") for k in columns):
                raise ValueError("unexpected BIS schema")
            for line in stream:
                if b"JP: Japan" not in line:
                    continue
                r = next(csv.reader([line.decode()]))
                if r[4] != "JP: Japan" or r[3][:1] not in ("M", "Q"):
                    continue
                if assets and [s.split(":")[0] for s in r[5:9]] == ["B", "USD", "_Z", "B"]:
                    exponent = int(r[next(i for i,h in enumerate(columns) if h.startswith("UNIT_MULT:"))].split(":")[0])
                    yield obs("GL-CBASSETS", r[9].replace("-Q", "Q"), numeric(r[10])*Decimal(10)**(exponent-9),
                              "JP-CB", "十亿美元", role="input", method="break-adjusted")
                elif not assets and r[3].startswith("M:") and r[5].startswith("JPY:") and r[6].startswith("E:"):
                    yield obs("GL-MONEY", r[7], r[8], "JPY-PER-USD", "日元/美元", role="input")

