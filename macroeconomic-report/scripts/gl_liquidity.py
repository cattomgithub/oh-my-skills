"""Candidate four-economy liquidity baskets for gl_sources; no missing-country substitution."""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from calendar import monthrange
from collections import defaultdict
from datetime import datetime, time, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urljoin
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

if __package__:
    from . import global_rules, jp_tables as t, policy_data, policy_tables
    from .jp_calculate import previous
    from .validate_report import BASKETS, timestamp
else:
    import global_rules
    import jp_tables as t
    import policy_data
    import policy_tables
    from jp_calculate import previous
    from validate_report import BASKETS, timestamp

ASSETS, MONEY = "GL-CBASSETS", "GL-MONEY"
BIS = "https://data.bis.org/bulkdownload"
CBTA = "https://data.bis.org/static/bulk/WS_CBTA_csv_flat.zip"
XRU = "https://data.bis.org/static/bulk/WS_XRU_csv_flat.zip"
H6 = "https://www.federalreserve.gov/releases/h6/current/"
FRED_TABLE = "https://fred.stlouisfed.org/data/M2NS.txt"
M2NS = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=M2NS"
PBC = "https://www.pbc.gov.cn/diaochatongjisi/116219/"
CHINA = PBC + "index.html"
REPORTS = PBC + "116225/index.html"
M3_KEY = "BSI.M.U2.N.V.M30.X.1.U2.2300.Z01.E"
M3 = policy_data.ECB + M3_KEY.replace(".", "/", 1) + "?format=csvdata"
BOJ = "https://www.boj.or.jp/en/statistics/money/ms/"
JP_CODE = "MAM1NAM2M2MO"
JP_API = "https://www.stat-search.boj.or.jp/api/v1/getDataCode?format=json&lang=en&db=MD02&code=" + JP_CODE
BOOK = re.compile(r"https://www\.pbc\.gov\.cn/diaochatongjisi/attachDir/20\d\d/\d{2}/\d+\.xlsx")
REPORT = re.compile(re.escape(PBC) + r"116225/[0-9a-f]{5,32}/index\.html")
MONEY_PDF = re.compile(re.escape(BOJ) + r"ms\d{4}\.pdf")
DIRECTORY = re.compile(re.escape(PBC) + r"116319/[0-9a-z]+/(?:[0-9a-z]+/)?index\.html")
MONEY_SOURCES = (H6, FRED_TABLE, M2NS, CHINA, REPORTS, M3, JP_API, BOJ + "index.htm", XRU, BIS)
ERRORS = (ValueError, OSError, HTTPException, ArithmeticError, LookupError, TypeError, AttributeError,
          csv.Error, ET.ParseError, zipfile.BadZipFile, StopIteration, RecursionError, RuntimeError)
MONTH = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])")
QUARTER = re.compile(r"\d{4}Q[1-4]")
FX = {"CN": "CNY", "XM": "EUR", "JP": "JPY"}
AREAS = {"US": "US-CB", "CN": "CN-CB", "XM": "EA-CB", "JP": "JP-CB"}
BASIS = {ASSETS: "四地央行总资产，欧元体系合并，BIS 断点调整美元值，同频同期合计",
         MONEY: "美日 M2 月均、中 M2 及欧元区 M3 月末，未季调存量，按月末每美元本币数折算"}


def catalog():
    routes = {m: dict(source=pages[0], public_pages=list(pages), inputs=list(BASKETS[m]), basis=BASIS[m],
                      unit="十亿美元", source_type="derived", frequency="M")
              for m, pages in ((ASSETS, (CBTA, BIS)), (MONEY, MONEY_SOURCES))}
    routes[ASSETS].update(fallback_frequency="Q", fallback_option="--allow-quarterly")
    return routes


def allowed(url):
    return (url in (CBTA, *MONEY_SOURCES)
            or any(p.fullmatch(url) for p in (BOOK, REPORT, DIRECTORY, MONEY_PDF)))


def edition_times(path, metrics):
    """Bind a checked publication instant to a whole edition, never a month or a rolling URL alone."""
    result = {}
    if path.stat().st_size > 2_000_000:
        raise ValueError("oversized liquidity edition list")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        data = csv.reader(stream, strict=True)
        if next(data, None) != ["source", "sha256", "released"]:
            raise ValueError("expected source,sha256,released")
        for url, digest, text in data:
            instant = timestamp(text)
            valid = (url == CBTA and ASSETS in metrics or MONEY in metrics and
                     (url in (H6, FRED_TABLE, M2NS, M3, JP_API, XRU) or
                      any(p.fullmatch(url) for p in (BOOK, REPORT, MONEY_PDF))))
            if not valid or url in result or not re.fullmatch("[0-9a-f]{64}", digest) or not instant:
                raise ValueError("invalid liquidity edition")
            result[url] = (digest, instant)
    if not result:
        raise ValueError("empty liquidity edition list")
    return result


def component(series, period, value, basis, **extra):
    metric = ASSETS if series in BASKETS[ASSETS] else MONEY
    if not (MONTH.fullmatch(period) or metric == ASSETS and QUARTER.fullmatch(period)):
        raise ValueError("invalid liquidity period")
    if t.numeric(value) <= 0:
        raise ValueError("invalid nonpositive liquidity input")
    return t.obs(metric, period, value, series, BASKETS[metric][series], role="input", basis=basis, **extra)


def dollar_levels(values, rates):
    return [values[0], *(level/rate for level, rate in zip(values[1:4], rates, strict=True))]


def calculate(metric, rows):
    """Use ledger order and propagate publication time only when all inputs have one."""
    units = BASKETS[metric]
    ids = [r["id"] for r in rows]
    if (list(units) != [r["series"] for r in rows] or len(set(ids)) != len(rows) or not all(ids)
            or any(r["metric"] != metric or r["role"] != "input" or r["unit"] != units[r["series"]]
                   or r.get("status") == "missing" or r.get("source_type") == "derived" for r in rows)):
        raise ValueError("need complete ordered raw inputs in the required units")
    period, = {r["period"] for r in rows}
    values = [t.numeric(r["value"]) for r in rows]
    if min(values) <= 0 or not (MONTH.fullmatch(period) or metric == ASSETS and QUARTER.fullmatch(period)):
        raise ValueError("need positive same-period levels")
    amount = sum(values) if metric == ASSETS else sum(dollar_levels(values, values[4:]))
    status = next((s for s in ("preliminary", "revised") if any(r.get("status") == s for r in rows)), "verified")
    result = t.obs(metric, period, amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                   "FOUR-CB-USD" if metric == ASSETS else "FOUR-MONEY-USD", "十亿美元",
                   basis=BASIS[metric], inputs=ids, status=status, source_type="derived")
    stamps = [datetime.fromisoformat(r["released"]) for r in rows if r.get("released")]
    if any(stamp.tzinfo is None for stamp in stamps):
        raise ValueError("unqualified release time")
    if len(stamps) == len(rows):
        result.update(released=max(stamps).isoformat(),
                      precision="day" if any(r.get("precision") == "day" for r in rows) else "instant")
    else:
        result["needs_release_check"] = True
    return result


def comparison(metric, prior, current):
    """Use complete adjacent input sets before rounding. Keep analysis out of the ledger."""
    old = [t.numeric(r["value"]) for r in prior]
    new = [t.numeric(r["value"]) for r in current]
    if metric == MONEY:
        base = dollar_levels(old, old[4:])
        fixed = dollar_levels(new, old[4:])
        actual = dollar_levels(new, new[4:])
    else:
        base, fixed, actual = old, new, new
    denominator = sum(base)

    def pp(change):
        return global_rules.rounded(change * 100 / denominator)

    result = dict(start=prior[0]["period"], end=current[0]["period"],
                  row_ids=[r["id"] for r in prior + current],
                  change_pct=pp(sum(actual)-denominator),
                  contributions_pp={r["series"]: pp(b-a) for r, a, b in zip(current[:4], base, fixed, strict=True)},
                  needs_release_check=any(not r.get("released") or r.get("precision") == "day"
                                          for r in prior + current))
    if metric == MONEY:
        result.update(fixed_fx_change_pct=pp(sum(fixed)-denominator), fx_pp=pp(sum(actual)-sum(fixed)),
                      local_change_pct={r["series"]: global_rules.rounded((b/a-1)*100)
                                        for r, a, b in zip(current[:4], old[:4], new[:4], strict=True)})
    return result


def bis(raw, assets):
    """Stream the two large archives. Select exact BIS keys, never national EUR histories."""
    name = "WS_CBTA" if assets else "WS_XRU"
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        item = archive.getinfo(name + "_csv_flat.csv")
        if item.file_size > 550_000_000:
            raise ValueError("oversize BIS CSV")
        with archive.open(item) as stream:
            reader = csv.reader(io.TextIOWrapper(stream, encoding="utf-8-sig", newline=""))
            names = [c.partition(":")[0] for c in next(reader)]
            cols = ["STRUCTURE_ID", "FREQ", "REF_AREA", "CURRENCY", "COLLECTION", "TIME_PERIOD",
                    "OBS_VALUE", "UNIT_MULT", "OBS_STATUS"]
            if assets:
                cols.extend(["COMP_METHOD", "UNIT_MEASURE", "TRANSFORMATION"])
            if len(names) != len(set(names)) or not set(cols) <= set(names):
                raise ValueError("invalid BIS columns")
            frequency, area = names.index("FREQ"), names.index("REF_AREA")
            valid_freqs = {"M", "Q"} if assets else {"M"}
            for fields in reader:
                if not fields or fields[frequency].partition(":")[0] not in valid_freqs:
                    continue
                country = fields[area].partition(":")[0]
                if country not in (AREAS if assets else FX):
                    continue
                data = dict(zip(names, fields, strict=True))
                d = {k: data[k].partition(":")[0] for k in cols}
                if not data["STRUCTURE_ID"].startswith("BIS:" + name + "("):
                    raise ValueError("wrong BIS dataflow")
                if d["COLLECTION"] != "E" or d["OBS_STATUS"] not in {"A", "P"} or not d["OBS_VALUE"]:
                    continue
                if assets:
                    unit, ccy = ("XDC", "USD") if country == "US" else ("USD", "_Z")
                    if (d["COMP_METHOD"], d["UNIT_MEASURE"], d["CURRENCY"], d["TRANSFORMATION"]) != (
                            "B", unit, ccy, "B"):
                        continue
                    series, scale = AREAS[country], 9
                    key = f"{d['FREQ']}.{country}.B.{unit}.{ccy}.B"
                    basis = "BIS CBTA 期末总资产，美元，已调整断点"
                else:
                    if d["CURRENCY"] != FX[country]:
                        continue
                    series, scale = d["CURRENCY"] + "-PER-USD", 0
                    key = f"M.{country}.{d['CURRENCY']}.E"
                    basis = "BIS XRU 月末每美元本币数"
                period = d["TIME_PERIOD"].replace("-Q", "Q")
                if ((d["FREQ"] == "M") != bool(MONTH.fullmatch(period))
                        or d["UNIT_MULT"] not in {"0", "3", "6", "9", "12"}):
                    raise ValueError("wrong BIS period or unit multiplier")
                value = t.numeric(d["OBS_VALUE"]).scaleb(int(d["UNIT_MULT"]) - scale)
                yield component(series, period, value, basis, source_series=key, raw_value=d["OBS_VALUE"],
                                unit_multiplier=d["UNIT_MULT"], status="preliminary" if d["OBS_STATUS"] == "P" else "verified")


def h6(raw):
    page = policy_tables.Tables(raw)
    text = " ".join(" ".join(page.words).split())
    pub = t.eng(t.match(r"Release Date: (\w+ \d+, 20\d\d)", text)[1])
    table, = [tab for tab in page.tables if tab and "Not seasonally adjusted" in tab[0]]
    if ("Billions of dollars" not in text or table[0][:3] != ["Date", "Seasonally adjusted", "Not seasonally adjusted"]
            or [s[:2] for s in table[1] if s.startswith("M1") or s.startswith("M2")] != ["M1", "M2", "M1", "M2"]
            or not table[1][2].startswith("Monetary base") or not table[1][4].startswith("M2")):
        raise ValueError("unexpected H.6 Table 1 columns")
    for row in table[2:]:
        if len(row) == 11 and re.fullmatch(r"[A-Za-z]+\.? \d{4}", row[0]):
            period = datetime.strptime(row[0][:3] + row[0][-4:], "%b%Y").strftime("%Y-%m")
            yield component("US-M2", period, row[7], "H.6 表 1，未季调 M2 月均，十亿美元",
                            published=pub, zone="America/New_York")


def fred(raw):
    """FRED's public data table carries the update timestamp. An imported CSV may not."""
    stamp = {}
    if raw.lstrip().startswith(b"<"):
        meta, values = policy_tables.Tables(raw).tables
        fields = dict(meta)
        if (len(fields) != len(meta) or fields["Series ID"] != "M2NS" or fields["Release"] != "H.6 Money Stock Measures"
                or fields["Seasonal Adjustment"] != "Not Seasonally Adjusted"
                or fields["Frequency"] != "Monthly" or fields["Units"] != "Billions of Dollars"
                or values[0] != ["DATE", "VALUE"]):
            raise ValueError("wrong FRED series or units")
        when, zone = fields["Last Updated"].rsplit(" ", 1)
        published = datetime.strptime(when, "%Y-%m-%d %I:%M %p").replace(tzinfo=ZoneInfo("America/Chicago"))
        if published.tzname() != zone:
            raise ValueError("check FRED update timezone")
        stamp = dict(released=published.isoformat(), precision="minute")
        observations = values[1:]
    else:
        observations = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
        if next(observations, None) != ["observation_date", "M2NS"]:
            raise ValueError("wrong FRED CSV")
    for day, value in observations:
        if not day.endswith("-01"):
            raise ValueError("expected FRED monthly M2NS")
        if value not in ("", "."):
            yield component("US-M2", day[:-3], value,
                            "圣路易斯联储转引理事会 H.6，未季调 M2 月均，十亿美元",
                            source_series="M2NS", source_type="secondary", **stamp)


def ecb(raw):
    for r in policy_tables.csv_rows(raw):
        if (r["KEY"] != M3_KEY or r["UNIT"] != "EUR" or r["UNIT_MULT"] != "6"
                or r["ADJUSTMENT"] != "N" or r["DATA_TYPE"] != "1" or r["COLLECTION"] != "E"):
            raise ValueError("expected unadjusted euro area M3 stocks")
        if r["OBS_VALUE"] and r["OBS_STATUS"] in ("P", "A"):
            yield component("EA-M3", r["TIME_PERIOD"], t.numeric(r["OBS_VALUE"])/1000,
                            "ECB 欧元区未季调 M3 月末余额，百万欧元除以 1000",
                            raw_value=r["OBS_VALUE"], source_series=M3_KEY,
                            status="preliminary" if r["OBS_STATUS"] == "P" else "verified")


def boj(raw):
    obj = json.loads(raw, parse_float=Decimal)
    record, = obj["RESULTSET"]
    if (obj["STATUS"] != 200 or obj["PARAMETER"]["DB"] != "MD02" or obj["NEXTPOSITION"] is not None
            or record["SERIES_CODE"] != JP_CODE or record["FREQUENCY"] != "MONTHLY"
            or record["NAME_OF_TIME_SERIES"] != "M2/Average Amounts Outstanding/Money Stock"
            or record["UNIT"] != "100 million yen"):
        raise ValueError("wrong BOJ money series")
    update = datetime.strptime(str(record["LAST_UPDATE"]), "%Y%m%d").date()
    data = record["VALUES"]
    for month, value in zip(data["SURVEY_DATES"], data["VALUES"], strict=True):
        if value is not None:
            period = datetime.strptime(str(month), "%Y%m").strftime("%Y-%m")
            yield component("JP-M2", period, t.numeric(value)/10, "日银未季调 M2 月均余额，亿日元除以 10",
                            raw_value=str(value), source_series=JP_CODE, published=update, zone="Asia/Tokyo")


def boj_pdf(raw):
    for row in t.money(raw):
        when = datetime.combine(row.pop("published"), time(8, 50), ZoneInfo("Asia/Tokyo"))
        yield dict(row, released=when.isoformat(), precision="minute", basis="日银未季调 M2 月均余额，万亿日元乘以 1000")


def pbc_book(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as book:
        if sum(f.file_size for f in book.infolist()) > 32_000_000:
            raise ValueError("oversize PBC workbook")
        sheet = ET.fromstring(book.read("xl/workbook.xml")).find(".//{*}sheet").get("name")
    rows = list(policy_tables.excel_rows(raw, sheet, header=False))
    labels = {v.strip() for row in rows[:6] for v in row.values()}
    if "货币供应量" not in labels or not any("亿元人民币" in v for v in labels):
        raise ValueError("wrong PBC sheet")
    columns, = [r for r in rows if any(v.startswith("项目") for v in r.values())]
    balances, = [r for r in rows if re.fullmatch(r"(?:货币和准货币|广义货币)[(（]M2[)）]", r.get("A", "").strip())]
    for col, label in columns.items():
        if re.fullmatch(r"20\d\d\.\d\d?", label) and balances.get(col):
            # Excel stores numeric YYYY.10 as YYYY.1 in general format.
            if len(label) == 6 and (label[-1] != "1" or label[:5] + "01" not in columns.values()):
                raise ValueError("ambiguous PBC month")
            period = label.replace(".", "-").ljust(7, "0")
            yield component("CN-M2", period, t.numeric(balances[col])/10, "人民银行货币供应量，M2 月末余额，亿元除以 10",
                            cell=col + balances["_row"], sheet=sheet, raw_value=balances[col])


def report_month(title):
    m = re.fullmatch(r"(20\d\d)年(\d{1,2}月|一季度|上半年|前三季度)?金融统计数据报告", title)
    if m:
        month = {None: 12, "一季度": 3, "上半年": 6, "前三季度": 9}.get(m[2])
        return f"{m[1]}-{month or int(m[2][:-1]):02d}"


def pbc_report(raw):
    text = raw.decode("utf-8-sig")
    period = report_month(t.clean(t.match(r"<title>(.*?)</title>", text)[1]))
    if not period:
        raise ValueError("unexpected PBC title")
    when = t.match(r'id="shijian">\s*(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)', text)[1]
    stamp = datetime.fromisoformat(when).replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    amount = t.match(rf"(?<!\d){int(period[5:])}月末,\s*广义货币\(M2\)余额([\d.]+)万亿元", t.clean(text))[1]
    yield component("CN-M2", period, t.numeric(amount)*1000, "人民银行金融统计报告，M2 月末余额，万亿元乘以 1000",
                    raw_value=amount, released=stamp.isoformat())


def window(period, n):
    for _ in range(n):
        yield period
        if "Q" in period:
            year, number = map(int, period.split("Q"))
            period = f"{year-1}Q4" if number == 1 else f"{year}Q{number-1}"
        else:
            period = previous(period)


class Reader:
    def __init__(self, args):
        self.args = args
        self.rows, self.tasks = [], []
        self.comparisons, self.coverage = {}, {}
        self.times = getattr(args, "liquidity_times", None) or {}
        self.attempts, self.issues, self.evidence, self.cache = {}, {}, {}, {}
        self.end = previous(args.as_of.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m"))
        self.target = set(window(self.end, args.periods))
        self.parts = defaultdict(dict)

    def get(self, url):
        if not allowed(url):
            raise ValueError("unrecognized liquidity source")
        if url not in self.cache:
            if url in self.args.files:
                with Path(self.args.files[url]).open("rb") as stream:
                    raw = stream.read(32_000_001)
            elif self.args.offline:
                raise ValueError("offline file missing")
            else:
                raw = policy_data.fetch(url)
            if not 0 < len(raw) <= 32_000_000:
                raise ValueError("invalid source size")
            self.cache[url] = raw
            self.evidence[url] = dict(source=url, sha256=sha256(raw).hexdigest(),
                                      method="file" if url in self.args.files else "GET",
                                      retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return self.cache[url]

    def fail(self, url, exc):
        error = (f"HTTP {exc.code}" if hasattr(exc, "code") else
                 str(exc)[:110] if type(exc) is ValueError else type(exc).__name__)
        self.attempts[url] = dict(source=url, error=error)

    def links(self, url):
        try:
            text = self.get(url).decode("utf-8-sig")
            for m in re.finditer(r"""<a\b[^>]*?\bhref=["']([^"']+)["'][^>]*>(.*?)</a>""", text, re.S | re.I):
                address = urljoin(url, m[1])
                if allowed(address):
                    yield address, t.clean(m[2]), m[2]
        except ERRORS as exc:
            self.fail(url, exc)

    def read(self, url, parser, **defaults):
        # Commit each parsed document atomically. Later fallbacks fill holes only.
        rows = {}
        try:
            raw = self.get(url)
            reviewed = self.times.get(url)
            if reviewed and reviewed[0] != self.evidence[url]["sha256"]:
                raise ValueError("publication evidence does not match this source edition")
            for row in parser(raw):
                p, s = row["period"], row["series"]
                end = p[:4] + f"-{3*int(p[-1]):02d}" if "Q" in p else p
                if reviewed:
                    # Check the entire edition, even periods outside the requested window.
                    last_day = monthrange(int(end[:4]), int(end[5:]))[1]
                    if reviewed[1].date().isoformat() < f"{end}-{last_day:02d}":
                        raise ValueError("reviewed release predates the end of a period in this edition")
                if end > self.end:
                    continue
                row = dict(source_type="public", status="verified") | defaults | row
                if day := row.pop("published", None):
                    stamp = datetime.combine(day, time(23, 59, 59), ZoneInfo(row.pop("zone")))
                    row.update(released=stamp.isoformat(), precision="day", publication_day=str(day))
                if reviewed:
                    stamp = reviewed[1]
                    if row.get("released"):
                        known = datetime.fromisoformat(row["released"])
                        if row.get("precision") == "day":
                            matches = stamp.astimezone(known.tzinfo).date() == known.date()
                        else:
                            matches = stamp == known
                        if not matches:
                            raise ValueError("reviewed time conflicts with source edition")
                    row.update(released=stamp.isoformat(), precision="instant", reviewed_time=True)
                if row.get("released"):
                    published = datetime.fromisoformat(row["released"])
                    if published > self.args.as_of:
                        continue
                    if published.strftime("%Y-%m") < end:
                        raise ValueError("release predates its observation")
                if t.numeric(row["value"]) <= 0:
                    raise ValueError("nonpositive liquidity input")
                if (p, s) in rows:
                    raise ValueError("duplicate liquidity observation")
                rows[p, s] = dict(row, source=url, evidence=url, access="free-anonymous",
                                  retrieved=self.evidence[url]["retrieved"])
            if not rows:
                raise ValueError("no eligible observations, check edition and cutoff")
        except ERRORS as exc:
            self.fail(url, exc)
            return
        for (p, s), row in rows.items():
            self.parts[s].setdefault(p, row)

    def bulk(self, url):
        when = {}
        # The date on the directory belongs to the whole downloadable edition.
        if BIS in self.args.files or url not in self.args.files and not self.args.offline:
            for path, _, body in self.links(BIS):
                if path == url:
                    stamp = re.search(r"<time\b[^>]*>(\d{1,2} [A-Za-z]+ \d{4})</time>", body)
                    if stamp:
                        try:
                            day = datetime.strptime(stamp[1], "%d %b %Y").date()
                            when = dict(published=day, zone="Europe/Zurich", time_source=BIS)
                        except ValueError as exc:
                            self.fail(BIS, exc)
                    break
        self.read(url, lambda raw: bis(raw, url == CBTA), **when)

    def china(self):
        for url in self.args.files:
            if BOOK.fullmatch(url):
                self.read(url, pbc_book)
        years = {p[:4] + "年统计数据" for p in self.target}
        if not self.target <= self.parts["CN-M2"].keys():
            for directory, title, _ in self.links(CHINA):
                if title not in years or not DIRECTORY.fullmatch(directory):
                    continue
                page = next((url for url, label, _ in self.links(directory)
                             if label.startswith("货币统计概览") and DIRECTORY.fullmatch(url)), None)
                if page:
                    try:
                        raw = self.get(page).decode("utf-8-sig")
                    except ERRORS as exc:
                        self.fail(page, exc)
                        continue
                    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", raw, re.S | re.I):
                        if "货币供应量" not in row:
                            continue
                        for link in re.findall(r"""href=["']([^"']+\.xlsx)["']""", row):
                            book = urljoin(page, link)
                            if BOOK.fullmatch(book) and book not in self.args.files:
                                self.read(book, pbc_book)
        for url in self.args.files:
            if REPORT.fullmatch(url):
                self.read(url, pbc_report)
        if not self.target <= self.parts["CN-M2"].keys():
            for url, name, _ in self.links(REPORTS):
                if REPORT.fullmatch(url) and report_month(name) in self.target - self.parts["CN-M2"].keys():
                    self.read(url, pbc_report)

    def japan(self):
        self.read(JP_API, boj)
        if self.target <= self.parts["JP-M2"].keys():
            return
        urls = {u for u in self.args.files if MONEY_PDF.fullmatch(u)}
        urls.update(u for u, _, _ in self.links(BOJ + "index.htm") if MONEY_PDF.fullmatch(u))
        # Each PDF can also supply a revised previous month.
        for url in sorted(urls, reverse=True):
            month = "20" + url[-8:-6] + "-" + url[-6:-4]
            if MONTH.fullmatch(month) and month <= self.end and (
                    {month, previous(month)} & (self.target - self.parts["JP-M2"].keys())):
                self.read(url, boj_pdf)

    def money(self):
        self.read(H6, h6)
        if not self.target <= self.parts["US-M2"].keys():
            self.read(FRED_TABLE, fred)
            # A dated version after the cutoff must not be replaced by an undated copy.
            if FRED_TABLE not in self.cache:
                self.read(M2NS, fred)
        self.read(M3, ecb)
        self.bulk(XRU)
        self.japan()
        # Locate the Chinese editions for the latest month the other inputs can support,
        # also around January when those series may still end in the previous year.
        upstream = [set(self.parts[s]) for s in BASKETS[MONEY] if s != "CN-M2" and self.parts[s]]
        joint = set.intersection(*upstream) if upstream else set()
        if joint:
            self.target = set(window(max(joint), self.args.periods))
        self.china()

    def publish(self, metric):
        names = list(BASKETS[metric])
        available = [self.parts[s].keys() for s in names]
        common = set.intersection(*(set(v) for v in available))
        quarterly = (metric == ASSETS and self.args.allow_quarterly and bool(common)
                     and all("Q" in p for p in common))
        all_periods = {p for v in available for p in v if ("Q" in p) == quarterly}
        complete = all_periods & common
        reasons = []
        if quarterly and complete:
            reasons.append("四地无共同月，按任务允许统一改用季末")
        if not complete:
            reasons.append("缺少同频同期完整分量，不能合计")
            if not all_periods:
                reasons.append("待核对 " + "、".join(names))
        anchor = max(complete or all_periods, default=None)
        selected = set(window(anchor, self.args.periods)) if anchor else set()
        # Include the most recent partial period as evidence, never as a smaller basket.
        if all_periods and max(all_periods) > anchor:
            selected.add(max(all_periods))
        absent, undated, day_bounds, complete_inputs = set(), set(), set(), {}
        missing_inputs = {}
        for p in sorted(selected):
            inputs = []
            for series in names:
                row = self.parts[series].get(p)
                if row is None:
                    absent.add(series)
                    missing_inputs.setdefault(p, []).append(series)
                    continue
                if not row.get("released"):
                    undated.add(series)
                elif row.get("precision") == "day":
                    day_bounds.add(series)
                entry = dict(row, id=f"L{len(self.rows)+1}")
                self.rows.append(entry)
                inputs.append(entry)
            if p in complete:
                result = calculate(metric, inputs)
                complete_inputs[p] = inputs
                self.rows.append(dict(result, id=f"L{len(self.rows)+1}",
                                      role="current" if p == anchor else "history",
                                      retrieved=max(r["retrieved"] for r in inputs)))
        latest = max(complete, default=None)
        fully_timed = [p for p in complete if all(self.parts[s][p].get("released")
                       and self.parts[s][p].get("precision") != "day" for s in names)]
        frontier = max(all_periods, default=None)
        if latest and not quarterly and latest < self.end:
            reasons.append(f"最近完整月 {latest}，与截止前完整自然月 {self.end} 不同，核实发布滞后")
        self.coverage[metric] = dict(latest_common=latest, latest_fully_timed=max(fully_timed, default=None),
                                     latest_component_period=frontier, last_completed_month=self.end,
                                     newer_incomplete=bool(frontier and (not latest or latest < frontier)),
                                     latest_by_series={s: max((p for p in self.parts[s] if p in all_periods),
                                                              default=None) for s in names},
                                     missing_inputs=missing_inputs, undated_series=sorted(undated),
                                     day_bounds=sorted(day_bounds))
        if anchor in complete_inputs and self.args.periods >= 2:
            _, prior = window(anchor, 2)
            if prior in complete_inputs:
                self.comparisons[metric] = comparison(metric, complete_inputs[prior], complete_inputs[anchor])
        if selected - complete:
            reasons.append("缺期 " + "、".join(sorted(selected - complete)) + "，缺分量 " + "、".join(sorted(absent)))
        if undated:
            reasons.append("需核实版本公开日与时刻 " + "、".join(sorted(undated)))
        if day_bounds:
            reasons.append("仅核到版次日期，日末上界不可作实际公开时间 " + "、".join(sorted(day_bounds)))
        if reasons:
            self.issues[metric] = "。".join(reasons)
            self.tasks.append(dict(metrics=[metric], source=catalog()[metric]["source"],
                                   public_pages=catalog()[metric]["public_pages"],
                                   action=self.issues[metric] + "。核对原件与实际可得时刻，核准整版发布时间后用 "
                                   "--liquidity-times 回读。保留最新完整共同期，缺期不拼接。"))


def edition_review(rows, evidence):
    """Expose one release check per raw edition, even if used by several components."""
    pending = {}
    for row in rows:
        if row["role"] != "input" or (row.get("released") and row.get("precision") != "day"):
            continue
        url = row["source"]
        pending[url] = dict(source=url, sha256=evidence[url]["sha256"], released="")
    return list(pending.values())


def collect(args):
    reader = Reader(args)
    for metric in sorted(BASKETS.keys() & set(args.metrics)):
        if metric == ASSETS:
            reader.bulk(CBTA)
        else:
            reader.money()
        reader.publish(metric)
    for url in reader.times.keys() - reader.evidence.keys():
        reader.attempts.setdefault(url, dict(source=url, error="reviewed edition was not loaded"))
    return dict(rows=reader.rows, evidence=reader.evidence, attempts=reader.attempts,
                time_review=edition_review(reader.rows, reader.evidence),
                coverage=reader.coverage, comparisons=reader.comparisons,
                browser_tasks=reader.tasks, issues=reader.issues)
