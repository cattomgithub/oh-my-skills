"""Collect Japanese releases, authorized e-Stat data and public Dashboard candidates."""
from __future__ import annotations

import argparse
import csv
import html
import json
import logging
import re
import shutil
import subprocess
import sys
import zipfile
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib.error import URLError
from zoneinfo import ZoneInfo
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET

if __package__:
    from . import market_timing, jp_series, jp_supplement_releases
    from . import eu_surveys, jp_calculate as calc, jp_rules as rules, jp_tables as t, policy_data, jp_surveys, us_calculate
else:
    import market_timing
    import jp_series
    import jp_supplement_releases
    import eu_surveys
    import jp_calculate as calc
    import jp_rules as rules
    import jp_tables as t
    import policy_data
    import jp_surveys
    import us_calculate

fetch = policy_data.fetch
BOJ = "https://www.boj.or.jp/en/"
MOF = "https://www.mof.go.jp/"
YIELD = MOF + "english/policy/jgbs/reference/interest_rate/"
YIELD_JA = MOF + "jgbs/reference/interest_rate/jgbcm.csv"
YIELD_JA_ARCHIVE = MOF + "jgbs/reference/interest_rate/data/jgbcm_all.csv"
INT = MOF + "policy/international_policy/reference/feio/data/"
MIC = "https://www.stat.go.jp/"
STAT = "https://www.e-stat.go.jp/stat-search/"
ESRI = "https://www.esri.cao.go.jp/jp/sna/data/data_list/sokuhou/files/"
BIS = "https://data.bis.org/static/bulk/"
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/"
            "xml?data=daily_treasury_yield_curve&field_tdr_date_value=")
ECB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"
ROUTES = {
    "esri": ESRI + "{year}/toukei_{year}.html",
    "outlook": BOJ + "mopo/outlook/index.htm",
    "tankan": BOJ + "statistics/tk/gaiyo/{year}/index.htm",
    "tokyo": MIC + "data/cpi/sokuhou/tsuki/index-t.html",
    "national": MIC + "data/cpi/sokuhou/tsuki/index-z.html",
    "wages": "https://www.mhlw.go.jp/toukei/list/30-1a.html",
    "rengo": "https://www.jtuc-rengo.or.jp/activity/roudou/shuntou/{year}/yokyu_kaito/",
    "labor": MIC + "data/roudou/sokuhou/tsuki/index.html",
    "household": MIC + "english/data/kakei/156.htm",
    "production": STAT + "files?page=1&layout=dataset&toukei=00550300&tstat=000001022877&cycle=1&tclass1=000001078035&tclass2val=0",
    "intervention": INT + "monthly/index.html",
    "rate": BOJ + "mopo/mpmdeci/state_{year}/index.htm",
    "purchases": BOJ + "statistics/boj/fm/juqf/index.htm",
    "funds": BOJ + "statistics/boj/other/acmai/index.htm",
    "yields": YIELD + "jgbcme.csv",
    "trade": "https://www.customs.go.jp/toukei/shinbun/happyou_e.htm",
    "fiscal": "https://www.jbaudit.go.jp/report/new/index.html",
    "nikkei": rules.DAILY + "en.csv",
    "fx": BOJ + "statistics/market/forex/fxdaily/index.htm",
    "assets": BIS + "WS_CBTA_csv_flat.zip",
    "money": BOJ + "statistics/money/ms/index.htm",
    "spread": TREASURY + "{year}",
}
RELATED = {"XA-JP10": "yields", "XA-SPREAD": "spread", "XA-USDJPY": "fx",
           "XA-NIKKEI": "nikkei", "GL-CBASSETS": "assets", "GL-MONEY": "money"}
FALLBACK = {
    "esri": ESRI + "files_sokuhou.html", "tankan": BOJ+"statistics/tk/index.htm",
    "production": "https://www.meti.go.jp/statistics/tyo/iip/result-1.html",
    "yields": YIELD+"historical/jgbcme_all.csv", "nikkei": rules.ARCHIVE,
    "intervention": INT+"quarter/index.html", "fx": ECB, "assets": "https://data.bis.org/bulkdownload",
    "money": BIS+"WS_XRU_csv_flat.zip", "purchases": BOJ+"statistics/boj/fm/ope/index.htm",
    "funds": BOJ+"mopo/measures/term_cond/etf_s1.htm",
    "fiscal": MOF+"policy/budget/budger_workflow/account/index.html",
}
ERRORS = (OSError, HTTPException, ValueError, ArithmeticError, LookupError, TypeError, AttributeError,
          ET.ParseError, csv.Error, zipfile.BadZipFile, StopIteration)
DAY = r"([A-Z][a-z]+\.? \d{1,2}, 20\d\d)"


def catalog():
    return {m: dict(series=s, unit=u, frequency=f, source=ROUTES[g], fallback=FALLBACK.get(g),
                    inputs=calc.FORMULAS.get(m, ()), auxiliary=rules.AUX.get(m, {}),
                    research=rules.CONTEXT.get(m, ""),
                    survey=jp_surveys.SEARCH.get(m, [])) for m, (s,u,f,g) in rules.SPEC.items()}


def anchors(raw, base):
    """Resolve only same-origin HTTPS links. Include preceding row text for edition dates."""
    text = re.sub(r"<!--.*?-->", "", t.decode(raw), flags=re.S)
    for a in re.finditer(r"""<a\b[^>]*\bhref\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""", text, re.S | re.I):
        url = urljoin(base, html.unescape(a[1]))
        u = urlsplit(url)
        if (u.scheme != "https" or u.netloc != urlsplit(base).netloc or u.fragment
                or u.query and not (url.startswith(STAT) and re.fullmatch(r"statInfId=\d+&fileKind=[02]", u.query))):
            continue
        before = t.clean(text[max(0,a.start()-1200):a.start()])
        yield url, t.clean(a[2]), before


def stamp(day):
    return datetime.combine(day, time(23, 59, 59), rules.JST)


def earliest_jgb(day):
    """Next weekday 09:30 JST is a lower bound, not proof of holiday/publication timing."""
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return datetime.combine(day, time(9, 30), rules.JST)


def daily_file(url):
    """Direct, anonymous Nikkei CSV download. Never forward credentials or follow redirects."""
    if url not in {rules.DAILY+"en.csv", rules.DAILY+"jp.csv"}:
        raise ValueError("invalid Nikkei file")
    return _anonymous_file(url)


def _anonymous_file(url):
    if (url not in {rules.DAILY+"en.csv", rules.DAILY+"jp.csv", jp_surveys.SITEMAP}
            and not jp_surveys.ARTICLE.fullmatch(url)):
        raise ValueError("unexpected download URL")
    try:
        data = subprocess.run(["curl", "-q", "--silent", "--fail", "--proto", "=https",
                               "--max-filesize", "8000000", "--max-time", "30", url],
                              capture_output=True, check=True, timeout=35).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("public download failed") from exc
    if not data or len(data) > 8_000_000:
        raise ValueError("unexpected public file size")
    return data


class Reader:
    def __init__(self, args):
        self.args = args
        self.end_zone = rules.JST
        self.end = args.as_of.astimezone(self.end_zone).date()
        self.wanted = set(args.metrics)
        self.codes = self.wanted | ({"XA-JP10", "XA-US10"} if "XA-SPREAD" in self.wanted else set())
        self.groups = {rules.SPEC[m][3] if m in rules.SPEC else RELATED[m] for m in self.wanted}
        if "spread" in self.groups:
            self.groups.add("yields")
        self.n = args.periods
        self.etf_month = ""
        self.jgb_editions = {}
        self.rows, self.tasks, self.surveys = [], [], []
        self.cache, self.attempts, self.issues, self.evidence = {}, {}, {}, {}
        self.routes = {key: url.format(year=self.end.year) for key,url in ROUTES.items()}

    def get(self, url):
        if url in self.cache:
            return self.cache[url]
        if urlsplit(url).hostname == rules.NIK_HOST and self.args.purpose != "personal-education":
            raise ValueError("Nikkei automatic processing requires the personal grant")
        method = "GET"
        if url in self.args.files:
            method = "file"
            with Path(self.args.files[url]).open("rb") as stream:
                raw = stream.read(32_000_001)
        elif self.args.offline:
            raise ValueError("source not in offline files")
        elif url.startswith(rules.DAILY) and shutil.which("curl"):
            method = "curl"
            raw = daily_file(url)
        elif (url == jp_surveys.SITEMAP or jp_surveys.ARTICLE.fullmatch(url)) and shutil.which("curl"):
            method = "curl"
            raw = _anonymous_file(url)
        else:
            try:
                raw = fetch(url)
            except (URLError, TimeoutError, ConnectionError) as exc:
                # One retry for transient transport failures on public GETs.
                # Never retry a denied request or a parsing failure.
                if getattr(exc, "code", None) not in {None, 502, 503, 504}:
                    raise
                raw = fetch(url)
                method = "GET-retry"
        if not 0 < len(raw) <= 32_000_000:
            raise ValueError("invalid source file size")
        self.cache[url] = raw
        self.evidence[url] = dict(sha256=sha256(raw).hexdigest(), method=method,
                                  retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return raw

    def fail(self, url, exc):
        if isinstance(exc, ValueError):
            self.attempts[url] = str(exc)[:145]
        else:
            self.attempts[url] = f"HTTP {exc.code}" if hasattr(exc, "code") else type(exc).__name__

    def links(self, url):
        try:
            return list(anchors(self.get(url), url))
        except ERRORS as exc:
            self.fail(url, exc)
            return []

    def read(self, url, parser, published=None, **defaults):
        if published and published > self.end:
            return []
        try:
            raw = self.get(url)
            records = []
            national = {}
            for r in parser(raw):
                if published and r.get("published") and r["published"] != published:
                    raise ValueError("directory and original publication dates disagree")
                when = r.pop("published", published)
                if when:
                    available = stamp(when)
                    precision = defaults.get("precision", "day")
                    if when <= self.end and r["metric"] in {"JP-CORE", "JP-CORECORE"}:
                        if when not in national:
                            try:
                                national[when] = rules.jp_public.national_time(self, r["period"], when)
                            except ERRORS:
                                national[when] = None
                                self.issues["national/time"] = "全国 CPI 仅核到日期，同日调查需另查原表公开时刻"
                        if national[when]:
                            available, r["time_source"] = national[when]
                            r["exact"] = True
                            precision = "minute"
                    if available > self.args.as_of:
                        if when == self.end:
                            self.issues[url] = "同日发布须回查具体公开时刻"
                        continue
                    r.update(publication_day=str(when), released=available.isoformat(), precision=precision)
                if r.get("quoted") and datetime.fromisoformat(r["quoted"]) > self.args.as_of:
                    continue
                p = r["period"]
                if r["series"] != "JGB-PLAN" and not p.startswith("FY"):
                    until = f"{self.end.year}Q{(self.end.month+2)//3}" if "Q" in p else self.end.isoformat()
                    if p > until:
                        continue
                records.append(dict(source=url, retrieved=self.evidence[url]["retrieved"], source_type="public",
                                    access="free-anonymous", status="verified") | defaults | r)
            if not records:
                raise ValueError("no eligible rows, check cutoff and original")
            return records
        except ERRORS as exc:
            self.fail(url, exc)
            return []

    def add(self, rows):
        for r in rows:
            if r["metric"] in self.codes:
                r["id"] = f"J{len(self.rows)+1}"
                self.rows.append(r)

    def esri(self):
        releases = {}
        for year in range(self.end.year, max(1993, self.end.year - 2 - self.n // 4), -1):
            for url, _, context in self.links(ROUTES["esri"].format(year=year)):
                m = re.search(r"/qe(\d\d)([1-4])(_2)?/gdemenuja.html$", url)
                dates = re.findall(r"20\d\d年\d+月\d+日", context)
                if m and dates:
                    when = t.jpdate(dates[-1])
                    if when == self.end and stamp(when) > self.args.as_of:
                        self.issues[url] = "同日发布须回查具体公开时刻"
                    if stamp(when) <= self.args.as_of:
                        key = f"20{m[1]}Q{m[2]}", "second" if m[3] else "first"
                        releases.setdefault(key, (when, url))
            if len({q for q, _ in releases}) >= self.n:
                break
        if not releases:
            return
        quarters = sorted({q for q, _ in releases})[-self.n:]
        if len(quarters) < self.n:
            self.issues["esri/archive"] = f"发布档案仅定位到 {len(quarters)} 季，另核历史首发版"
        latest = max(releases)
        # Take revised history once, from the newest release. Each archived
        # first/second estimate contributes only its own reference quarter.
        for quarter, vintage in sorted(releases, reverse=True):
            if quarter not in quarters:
                continue
            when, url = releases[quarter, vintage]
            done = set()
            for path, _, _ in self.links(url):
                m = re.search(r"/tables/(ritu-jk|nritu-jk|kiyo-jk|gaku-mk)\d+\.csv$", path)
                if not m:
                    continue
                kind = m[1]
                related = {"gaku-mk": set(calc.SHARES), "nritu-jk": {"JP-ANNUAL"}}.get(kind, {"JP-GDP"})
                if kind in done or not related & self.codes:
                    continue
                count = self.n if (quarter, vintage) == latest else 1
                rows = self.read(path, lambda raw: t.gdp(raw, kind, quarter, count), when)
                if rows:
                    done.add(kind)
                for row in rows:
                    v = vintage if row["period"] == quarter else "revised"
                    row.update(vintage=v, release_period=quarter, status="preliminary" if v == "first" else "revised")
                self.add(rows)

    def index(self, group, pattern, parser, limit, *, source=None, label=None):
        url = source or self.routes[group]
        count = tries = 0
        for path, name, before in self.links(url):
            if not re.search(pattern, path) or label and not re.search(label, name):
                continue
            dates = re.findall(DAY, before[-36:])
            published = t.eng(dates[-1]) if dates else None
            if published and published > self.end:
                continue
            tries += 1
            if tries > limit+3:
                break
            rows = self.read(path, parser, published)
            if rows:
                # A monetary policy release can also establish the ETF plan
                # if the first request through the disposal directory failed.
                self.add([r for r in rows if r["series"] != "ETF-PLAN" or not any(
                    old["series"] == "ETF-PLAN" and old["source"] == path for old in self.rows)])
                count += 1
            if count >= limit:
                break
        return count

    def tankan(self):
        year = self.end.year - (self.end.year-1) % 5
        count = self.index("tankan", r"/tka\d{4}\.pdf$", t.tankan, self.n,
                           source=ROUTES["tankan"].format(year=year))
        if not count:
            self.index("tankan", r"/tka\d{4}\.pdf$", t.tankan, 1, source=FALLBACK["tankan"])

    def outlook(self):
        self.index("outlook", r"/gor\d{4}a\.pdf$", t.forecast, self.n)

    def rate(self):
        for y in [self.end.year, self.end.year-1]:
            count = self.index("rate", r"/k\d{6}a\.pdf$", t.policy, self.n,
                               source=ROUTES["rate"].format(year=y), label=r"^Statement on|^Change in the Guideline")
            if count:
                break

    def prices(self, tokyo):
        url = self.routes["tokyo" if tokyo else "national"]
        rows = [] if tokyo else self.read(url, t.price)
        if not rows:
            for path, _, _ in self.links(url):
                if path.endswith("/kubu.pdf" if tokyo else "/zenkoku.pdf"):
                    label = t.page(self.get(url))
                    rows = self.read(path, lambda raw: t.price(raw, tokyo, label))
                    if rows:
                        break
        if rows:
            base = re.search(r"(20\d\d)年基準\s*消費者物価指数", t.page(self.get(url)))
            if base:
                for row in rows:
                    row.update(jp_series.jp_estat.cpi_basis(row["period"], int(base[1])))
        if not tokyo or (rows and self.n == 1):
            self.add(rows)
            return
        # The monthly workbook labels only its latest month as flash. Its
        # directory date bounds this edition, not the original release time.
        from urllib.parse import quote
        listing = STAT+"files?layout=dataset&toukei=00200573&cycle=1&query="+quote("中分類指数 東京都区部 月次")
        self.add(rows)
        try:
            directory = t.decode(self.get(listing))
        except ERRORS as exc:
            self.fail(listing, exc)
            return
        entries = set()
        for block in re.findall(r'<article class="stat-resource_list-item[^>]*>(.*?)</article>', directory, re.S):
            text = t.clean(block).replace(" ", "").split("ファイル:")[0]
            info = re.search(r"調査年月(20\d\d)年(\d+)月公開\(更新\)日(\d{4}-\d\d-\d\d).*?中分類指数\(東京都区部\)月次", text)
            file_id = re.search(r"statInfId=(\d+)&(?:amp;)?fileKind=0", block)
            if info and file_id and stamp(date.fromisoformat(info[3])) <= self.args.as_of:
                entries.add((f"{info[1]}-{int(info[2]):02}", date.fromisoformat(info[3]), file_id[1]))
        seen = {(r["metric"], r["period"], r["vintage"]): r for r in rows}
        periods = {r["period"] for r in rows}
        for edition, when, file_id in sorted(entries, reverse=True)[:self.n]:
            path = STAT+f"file-download?statInfId={file_id}&fileKind=0"
            history = self.read(path, lambda raw: t.tokyo_history(raw, edition, self.n), when)
            for row in reversed(history):
                p = row["period"]
                row.update(jp_series.jp_estat.cpi_basis(p, row["base_year"]))
                if p not in periods and len(periods) >= self.n:
                    continue
                periods.add(p)
                key = row["metric"], p, row["vintage"]
                if key in seen:
                    if t.numeric(seen[key]["value"]) != t.numeric(row["value"]):
                        self.issues["/".join(key)] = "东京 CPI 同月同阶段数值不同，核查发布版本与基期"
                    continue
                seen[key] = row
                self.add([row])

    def wages(self):
        entries = set()
        for url, _, _ in self.links(self.routes["wages"]):
            m = re.search(r"/monthly/r\d+/(\d\d)(\d\d)([rp])/", url)
            if m and f"20{m[1]}-{m[2]}" <= self.end.isoformat():
                entries.add((f"20{m[1]}-{m[2]}", m[3], url))
        candidates = {}
        revisions = []
        periods = set()
        for p, version, url in sorted(entries, reverse=True)[:2*self.n+4]:
            if p not in periods and len(periods) >= self.n:
                break
            links = self.links(url)
            if not links:
                continue
            dates = re.findall(r"20\d\d(?:年\(令和\d+年\)|\(令和\d+\)年)\d+月\d+日", t.page(self.get(url)))
            if not dates:
                continue
            when = t.jpdate(re.sub(r"\(令和\d+\)", "", dates[0]))
            rows = []
            for pat, parser in ((rf"t01{version}\.xlsx$", lambda b, month: t.wages(b, month, version == "p")),
                                (rf"/pdf\d+{version}\.pdf$", t.wage_pdf)):
                for path, _, _ in links:
                    if re.search(pat, path):
                        rows = self.read(path, lambda raw: parser(raw, p), when)
                        if rows:
                            break
                if rows:
                    break
            if rows:
                periods.add(p)
                for r in rows:
                    if r["period"] < p or version == "r":
                        r.update(status="revised", vintage="final")
                    else:
                        r.update(status="preliminary", vintage="flash")
                    key = r["metric"], r["period"], r["vintage"]
                    if r["period"] == p or key not in candidates:
                        later = candidates.get(key)
                        if later and later["release_period"] > p and later["value"] != r["value"]:
                            revisions.append(later)
                        candidates[key] = dict(r, release_period=p)
        window = sorted({p for _, p, _ in candidates})[-self.n:]
        self.add([r for r in [*candidates.values(), *revisions] if r["period"] in window])

    def rengo(self):
        for y in (self.end.year, self.end.year-1):
            found = False
            for url, _, before in self.links(ROUTES["rengo"].format(year=y)):
                edition = re.search(r"/kaito/press_no(\d+)\.pdf$", url)
                if not edition:
                    continue
                n = int(edition[1])
                info = re.search(rf"第{n}回(\(最終\))?回答集計\({y}年.{{1,36}}?(\d+月\d+日)公表", before)
                if not info:
                    continue
                when = t.jpdate(f"{y}年{info[2]}")
                vintage = "final" if info[1] else "first" if n == 1 else "interim"
                rows = self.read(url, lambda b: t.shunto(b, y, n), when, vintage=vintage,
                                 status={"first":"preliminary", "final":"verified", "interim":"revised"}[vintage])
                if when <= self.end and (not rows or rows[0].get("scan")):
                    self.tasks.append(dict(metrics=sorted({"JP-PAY","JP-BASE"} & self.codes), source=url,
                                           action=f"对照第{n}轮汇总原页逐项核对 OCR、样本数及两种加薪口径，缺项可导入原文"))
                self.add(rows)
                found |= bool(rows)
            if found:
                break

    def production(self):
        url = self.routes["production"]
        source = t.decode(self.get(url))
        # Each e-Stat result has one file ID, a publication day and an explicit edition.
        found, seen = set(), set()
        for block in re.split(r'公開（更新）日(?:&nbsp;|\s)*</span>', source)[1:]:
            info = re.search(r"(\d{4})-(\d\d)-(\d\d).*?statInfId=(\d+)&(?:amp;)?fileKind=0.*?"
                             r"鉱工業（生産・出荷・在庫）指数\s*(20\d\d)年(\d+)月分(速報|確報)", block, re.S)
            if not info:
                continue
            when = date(*map(int, info.group(1,2,3)))
            period = f"{info[5]}-{int(info[6]):02}"
            flash = info[7] == "速報"
            if (period, flash) in seen or (period not in found and len(found) >= self.n):
                continue
            path = STAT+f"file-download?statInfId={info[4]}&fileKind=0"
            rows = self.read(path, lambda b: t.production(b, period, flash), when,
                             status="preliminary" if flash else "revised", vintage="flash" if flash else "final")
            if not rows and when <= self.end:
                self.tasks.append(dict(metrics=["JP-IP"], source=path[:-1]+"2", period=period,
                                       action="查同版 PDF 第一页生産、季節調整済、前月比，乱码时看原页"))
            if rows:
                found.add(period)
                seen.add((period, flash))
                self.add(rows)

    def intervention(self):
        self.index("intervention", r"/\d{8}\.html$", t.fxintervention, self.n)
        self.index("intervention", r"/\d{4}_\dQ\.html$", t.fxintervention, max(1, self.n//3),
                   source=FALLBACK["intervention"])

    def purchases(self):
        count = 0
        for url, label, before in self.links(self.routes["purchases"]):
            if not re.search(r"/juqf\d{2}\.xlsx$", url):
                continue
            p = datetime.strptime(t.match(r"^(\w+ 20\d\d)", label)[1], "%B %Y").strftime("%Y-%m")
            when = t.eng(t.match(DAY+r"$", before)[1])
            rows = self.read(url, lambda raw: t.bonds(raw, p), when)
            self.add(rows)
            count += bool(rows)
            if count >= self.n:
                break
        self.index("purchases", r"/mpr\d{6}[a-z]\.pdf$", t.bond_plan, self.n+1,
                   source=BOJ+f"mopo/mpmdeci/mpr_{self.end.year}/index.htm", label="^Quarterly Schedule of Outright Purchases")
        count = 0
        for url, _, before in self.links(FALLBACK["purchases"]):
            match = re.search(r"/m_release/(20\d\d)/ope(\d\d)(\d\d)\.xlsx$", url)
            day = re.search(DAY+r"$", before)
            if not match or not day or match[1][2:] != match[2]:
                continue
            period = f"{match[1]}-{match[3]}"
            batch = self.read(url, lambda raw: t.awards(raw, period), t.eng(day[1]))
            self.add(batch)
            count += bool(batch)
            if count >= self.n:
                break
        if not count:
            self.tasks.append(dict(metrics=["JP-BUY"], source=FALLBACK["purchases"],
                                   action="查月度操作原表的分期限中标额，仅作 input，不替换月度实绩"))

    def funds(self):
        # Select the dated window before fetching individual accounts. A failed
        # month cannot turn an older pair into the current observation.
        accounts = {}
        for url, label, before in self.links(self.routes["funds"]):
            if not re.search(r"/ac\d{6}\.htm$", url) or not re.fullmatch(DAY, label):
                continue
            close = t.eng(label)
            if (close+timedelta(days=1)).day != 1 or close >= self.end:
                continue
            dates = re.findall(DAY, before[-36:])
            published = t.eng(dates[-1]) if dates else None
            if published and stamp(published) > self.args.as_of:
                continue
            accounts.setdefault(close.isoformat()[:7], set()).add((url, published))
        self.etf_month = max(accounts, default="")
        for p in sorted(accounts, reverse=True)[:self.n+1]:
            if len(accounts[p]) != 1:
                self.issues["JP-ETF/"+p] = "同月出现多版账户，先核对更正公告"
                continue
            url, published = next(iter(accounts[p]))
            rows = self.read(url, t.holdings, published)
            if rows and rows[0]["period"] == p:
                self.add(rows)
            else:
                self.issues["JP-ETF/"+p] = "月末 ETF 账户未核实"
        # A change in the annual pace can precede its effective month. Do not infer it
        # from the last rate decision or from the amount shown in the old policy terms.
        for year in (self.end.year, self.end.year - 1):
            directory = BOJ + f"mopo/mpmdeci/mpr_{year}/index.htm"
            links = self.links(directory)
            changes = {Path(url).stem[:-1] for url, name, _ in links if "Pace of Sales of ETFs" in name
                       and re.search(r"/k\d{6}[a-z]\.pdf$", url)}
            for url, name, _ in links:
                if Path(url).stem[:-1] in changes and name.startswith("Statement on Monetary Policy"):
                    self.add([r for r in self.read(url, t.policy) if r["metric"] == "JP-ETF"])
            if changes:
                break
        text = t.page(self.get(FALLBACK["funds"]))
        issued = t.eng(t.match(r"日本語 (\w+ \d+, 20\d\d) Pursuant", text)[1])
        pace = t.match(r"ETFs shall be sold at a pace of about ([\d,]+) billion yen \(book value basis\) per year", text)[1]
        self.add(self.read(FALLBACK["funds"], lambda _: [
            t.obs("JP-ETF", issued.isoformat(), pace, "ETF-PLAN", "十亿日元/年", role="input")], issued))

    def fiscal(self):
        url = self.routes["fiscal"]
        text = t.page(self.get(url))
        year = int(t.match(r"令和(\d+)年度決算検査報告", text)[1]) + 2018
        # Submission is not proof of public availability. Check the dated correction or publication separately.
        directory = urljoin(url, "all/index.html")
        for path, label, _ in self.links(directory):
            if "国の財政" in label and re.search(rf"/fy{year-2018:02}_\d+_\d+_zaisei\.pdf$", path):
                summary = t.page(self.get("https://www.jbaudit.go.jp/report/"))
                published = t.match(rf"令和{year-2018}年度決算検査報告\(令和\d+年\((20\d\d)年\)(\d+)月公表", summary)
                month = date(int(published[1]), int(published[2]), 1)
                bound = (month + timedelta(days=32)).replace(day=1) - timedelta(days=1)
                rows = self.read(path, lambda raw: t.fiscal(raw, year), bound, precision="month")
                for r in rows:
                    r["published_month"] = r.pop("publication_day")[:7]
                self.add(rows)
                self.issues["JP-DEFICIT"] = "核对会计检查院该财年原表公开日及勘误，按原表万亿日元精度复核"
                break

    def trade(self):
        months = defaultdict(set)
        for path, _, _ in self.links(self.routes["trade"]):
            # 1 and 2 are only the first ten/twenty days. The monthly index
            # replaces links as editions change, but prior XMLs remain public.
            m = re.search(r"/(20\d\d)/(\1(?:0[1-9]|1[012]))([4567])e\.html$", path)
            if not m or m[2] > self.end.strftime("%Y%m"):
                continue
            months[m[2]].add(path)
        found = 0
        for month in sorted(months, reverse=True)[:self.n+2]:
            if found >= self.n:
                break
            paths = months[month]
            current = max(paths)
            if "/trade-st_e/" in current:
                paths.update(current[:-7]+str(n)+"e.html" for n in range(4, int(current[-7])))
            available = False
            for path in sorted(paths, reverse=True):
                edition = path[-7]
                parsed = False

                def parse(raw):
                    nonlocal parsed
                    for row in t.trade(raw):
                        if row["period"].replace("-", "") != month:
                            raise ValueError("customs release month does not match index")
                        yield dict(row, edition=edition)
                    parsed = True

                xml = path[:-4]+"xml"
                rows = self.read(xml, parse)
                if not rows and not parsed:
                    rows = self.read(path, parse)
                if rows:
                    available = True
                    self.add(rows)
            found += available

    def yields(self):
        # Compare all four rolling files. A file's last date alone cannot prove availability.
        cal = getattr(self.args, "calendar", {})
        marks = cal.get("JP-JGB10") or cal.get("XA-JP10", {})
        latest_possible = market_timing.jgb_latest_possible(self.args.as_of, marks)
        rows = []
        for url in (FALLBACK["yields"], YIELD_JA_ARCHIVE, self.routes["yields"], YIELD_JA):
            points = self.read(url, t.market)
            self.jgb_editions[url] = dict(
                sha256=self.evidence.get(url, {}).get("sha256"),
                last={m: max((r["period"] for r in points if r["metric"] == m), default=None)
                      for m in sorted(rules.MARKETS)},
                review_through=str(latest_possible),
                required=market_timing.jgb_due(self.args.as_of, marks))
            rows.extend(points)
        by_day = {}
        conflicts = set()
        if getattr(self.args, "jgb_snapshots", []):
            if __package__:
                from . import snapshots
            else:
                import snapshots
            for path in self.args.jgb_snapshots:
                rows.extend(snapshots.jgb_rows(path.read_bytes(),self.args.as_of))
        limits = {k: str(market_timing.jgb_latest_possible(self.args.as_of, cal.get(k, marks))) for k in rules.MARKETS}
        for r in rows:
            key = r["metric"], r["period"]
            schedule = cal.get(r["metric"], marks)
            if (r["period"] > limits[r["metric"]]
                    or schedule.get(r["period"], {}).get("state") == "closed"):
                continue
            if key in by_day and t.numeric(by_day[key]["value"]) != t.numeric(r["value"]):
                conflicts.add(key)
                self.issues["/".join(key)] = "财务省当期和历史表数值冲突"
            if r.get("role") == "candidate":
                r.pop("role")
            by_day[key] = r
        for code in rules.MARKETS:
            dates = sorted(k for k in by_day if k[0] == code and k not in conflicts)
            selected = [by_day[k] for k in dates[-self.n:]]
            if selected and selected[-1]["period"] < latest_possible.isoformat() and (
                    code in self.codes or code == "JP-JGB10" and "XA-JP10" in self.codes):
                self.issues["yields/"+code] = ("日债表末期 " + selected[-1]["period"]
                    + "，核查假期及下一营业日 09:30 公开情况，不以前值补齐")
            # Regional frozen selections and XA use the same completed-day rule.
            marks = cal.get(code, cal.get("XA-JP10", {}))
            due = market_timing.required(code, self.args.as_of, marks)
            if selected and (self.args.manifest or marks) and (
                    selected[-1]["period"] < due or any(m == code and d > selected[-1]["period"] for m,d in conflicts)):
                self.issues[code+"/lag"] = f"末期早于应核交易日 {due}，仅作历史"
                for row in selected:
                    row["role"] = "history"
            self.add(selected)
            if code == "JP-JGB10" and "XA-JP10" in self.codes:
                self.add([dict(by_day[k], metric="XA-JP10") for k in dates[-self.n-10:]])

    def nikkei(self):
        if self.args.purpose != "personal-education":
            self.issues[rules.NIKKEI] = "未启用日经个人研究许可，禁用自动下载、导入和计算"
            return
        options = [self.routes["nikkei"], rules.DAILY+"jp.csv", rules.ARCHIVE]
        for url in sorted(options, key=lambda u: u not in self.args.files):
            rows = self.read(url, lambda raw: t.market(raw, True), access="personal-authorized")
            if rows:
                self.add(sorted(rows, key=lambda r: r["period"])[-self.n:])
                return

    def spread(self):
        def us(raw):
            for entry in ET.fromstring(raw).findall(".//{*}properties"):
                p = date.fromisoformat(entry.findtext("{*}NEW_DATE")[:10])
                level = entry.findtext("{*}BC_10YEAR")
                if level and p <= self.args.as_of.astimezone(ZoneInfo("America/New_York")).date():
                    yield t.obs("XA-US10", str(p), level, "CMT10")
        rows = self.read(self.routes["spread"], us)
        if len(rows) < self.n+10:
            rows += self.read(TREASURY+str(self.end.year-1), us)
        self.add(sorted(rows, key=lambda r: r["period"])[-self.n-10:])

    def fx(self):
        # Prefer the BOJ bid on each available day. An older successful PDF
        # must not suppress fallback for a failed newer release.
        direct, gaps = {}, set()
        index = self.links(self.routes["fx"])
        if self.args.offline and any(u.startswith(BOJ) and re.search(r"/fx[0-9]{6}\.pdf$", u)
                                     for u in self.args.files) and not any(
                re.search(r"/fx[0-9]{6}\.pdf$", link) for link, _, _ in index):
            self.issues["XA-USDJPY"] = "已给日银 PDF 但目录链接缺失，请保留日期与原 href 后回读，不切换 ECB"
            return
        for path, _, before in index:
            m = re.search(r"/fx(\d{6})\.pdf$", path)
            if not m:
                continue
            day = datetime.strptime(m[1], "%y%m%d").date()
            if day > self.end or day in direct or day in gaps:
                continue
            dates = re.findall(DAY, before[-36:])
            published = t.eng(dates[-1]) if dates else None
            batch = self.read(path, t.usd, published)
            if (len(batch) == 1 and batch[0]["period"] == day.isoformat()
                    and (not published or published >= day)):
                direct[day] = batch[0]
            else:
                gaps.add(day)
            if len(direct) >= self.n or len(gaps) >= self.n+3:
                break
        pairs = {}
        if not direct or gaps or len(direct) < self.n:
            def ecb(raw):
                seen = set()
                for block in ET.fromstring(raw).findall(".//{*}Cube[@time]"):
                    day = date.fromisoformat(block.get("time"))
                    if day in seen:
                        raise ValueError("ambiguous ECB fixing date")
                    seen.add(day)
                    if day in direct or day.weekday() >= 5 or day > self.args.as_of.astimezone(ZoneInfo("Europe/Berlin")).date():
                        continue
                    rates = {c.get("currency"): c.get("rate") for c in block}
                    if (len(rates) != len(block) or not {"JPY","USD"} <= rates.keys()
                            or min(t.numeric(rates[c]) for c in ("JPY", "USD")) <= 0):
                        self.issues["ECB/"+str(day)] = "当日交叉汇率分量不全、重复或非正"
                        continue
                    for ccy, unit in (("JPY", "日元/欧元"), ("USD", "美元/欧元")):
                        yield t.obs("XA-USDJPY", str(day), rates[ccy], "EUR"+ccy, unit, role="input")
            rows = self.read(ECB, ecb)
            pairs = {date.fromisoformat(y["period"]): (y, d) for y, d in zip(rows[::2], rows[1::2])}
        for day in sorted(direct.keys() | pairs.keys())[-self.n:]:
            if day in direct:
                self.add([direct[day]])
                continue
            yen, dollar = pairs[day]
            result = us_calculate.calculate(dict(metric="XA-USDJPY", EURJPY=yen["value"], EURUSD=dollar["value"]))
            self.add([yen, dollar])
            self.add([t.obs("XA-USDJPY", yen["period"], result["value"], "ECB-CROSS", result["unit"],
                            source_type="derived", inputs=[yen["id"], dollar["id"]])])
            self.issues["XA-USDJPY"] = "ECB 同一快照 EURJPY / EURUSD，核实 quoted、released，与日银 17 时买价分列"

    def assets(self):
        rows = self.read(self.routes["assets"], lambda b: t.bis(b, True))
        for freq in (True, False):
            self.add(sorted((r for r in rows if ("Q" in r["period"]) == freq),
                            key=lambda r:r["period"])[-self.n:])

    def money(self):
        self.index("money", r"/ms\d{4}\.pdf$", t.money, self.n)
        periods = sorted({r["period"] for r in self.rows if r["series"] == "JP-M2"})[-self.n:]
        while self.rows and self.rows[-1]["series"] == "JP-M2" and self.rows[-1]["period"] not in periods:
            self.rows.pop()
        rows = self.read(FALLBACK["money"], lambda b: t.bis(b, False))
        self.add(sorted(rows, key=lambda r:r["period"])[-self.n:])

    def derive(self):
        # Group by both vintage and period. A partial update can never borrow another edition's denominator.
        inputs = defaultdict(dict)
        for r in self.rows:
            m, p, s = r["metric"], r["period"], r["series"]
            if s in calc.FORMULAS.get(m, ()):
                inputs[m, p, r.get("vintage")][s] = r
        for (m,p,v), group in list(inputs.items()):
            try:
                if m == "JP-ETF":
                    before = inputs.get((m, calc.previous(p), v))
                    if not before:
                        continue
                    pair = [before["ETF-BOOK"], group["ETF-BOOK"]]
                else:
                    pair = [group[s] for s in calc.FORMULAS[m]]
                out = calc.calculate(m, pair)
                if m == "JP-ETF":
                    out["role"] = "current" if p == self.etf_month else "history"
                self.add([dict(out, status=pair[-1]["status"], retrieved=max(r["retrieved"] for r in pair))])
            except ERRORS as exc:
                self.issues[m+"/"+p] = str(exc)[:120]
        if "XA-SPREAD" in self.wanted:
            a,b = ({r["period"]:r for r in self.rows if r["metric"] == m} for m in ("XA-US10","XA-JP10"))
            for p in sorted(a.keys() & b.keys())[-self.n:]:
                diff = us_calculate.calculate({"metric":"XA-SPREAD", "period":p,
                                               "XA-US10":a[p]["value"], "XA-JP10":b[p]["value"]})
                self.add([t.obs("XA-SPREAD",p,diff["value"],"US-JP",diff["unit"],source_type="derived",
                                inputs=[a[p]["id"],b[p]["id"]],
                                **({"role":"history"} if b[max(b)].get("role")=="history" else {}))])
            if a and b and max(a) != max(b):
                self.issues["XA-SPREAD"] = "最新交易日不一致，保留共同日并披露缺口，不跨日填补"

    def consensus(self):
        wanted = rules.SURVEYS & self.wanted
        first = {}
        for r in self.rows:
            m = r["metric"]
            if (m in wanted and r["series"] == rules.SPEC[m][0] and r["status"] != "revised"
                    and r.get("publication_day")):
                first[m,r["period"]] = r
        if not wanted:
            return {}
        for index, file in enumerate(self.args.survey_file, 1):
            name = f"survey-file-{index}"
            try:
                with file.open("rb") as fp:
                    raw = fp.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise ValueError("oversized survey file")

                def invalid(line):
                    self.issues[f"{name}/{line}"] = "调查行未通过口径、来源或时间校验，其他来源保留"

                self.surveys.extend(jp_surveys.checked(raw, first, self.args.as_of, self.args.public, invalid))
            except ERRORS as exc:
                self.fail(name, exc)

        def accept(entry):
            actual = first.get((entry["metric"], entry["period"]))
            if (not actual or actual["publication_day"] != entry["scheduled_day"]
                    or datetime.fromisoformat(entry["available_by"]) > self.args.as_of):
                return
            row = jp_surveys.published_poll(entry, actual, self.args.as_of)
            if row:
                self.surveys.append(row)
            else:
                self.surveys.append(dict(entry, actual_id=actual["id"], role="lead",
                                         requires_check=["first_release", *entry["requires_check"]]))

        events = {date.fromisoformat(r["publication_day"]) for r in first.values()}
        weeks = {date.fromisoformat(w) for w in self.args.week}
        if not weeks:
            weeks = {eu_surveys.preceding_friday(day) for day in events}
        for issued in sorted(weeks):
            if eu_surveys.issue_stamp(issued) > self.args.as_of:
                continue
            url = eu_surveys.issue_url(issued)
            try:
                for item in jp_surveys.week(self.get(url), issued):
                    accept(item)
            except ERRORS as exc:
                self.fail(url, exc)
        if events and not self.args.week:
            # Restrict discovery to the days preceding the actual releases. No
            # sitemap URL is fetched until the fixed public article pattern matches.
            days = {(day - timedelta(days=1)).isoformat() for day in events}
            try:
                for url in jp_surveys.previews(self.get(jp_surveys.SITEMAP), days):
                    try:
                        for item in jp_surveys.day_ahead(self.get(url), url):
                            accept(item)
                    except ERRORS as exc:
                        self.fail(url, exc)
            except ERRORS as exc:
                self.fail(jp_surveys.SITEMAP, exc)
        # Keep distinct sources and disagreements. Prefer a complete observation
        # over a partial duplicate of the same source, event and value.
        unique = {}
        for row in self.surveys:
            key = (row["metric"], row["period"], row["source"], t.numeric(row["value"]), row["role"])
            if key not in unique or row.get("grade") == "A":
                unique[key] = row
        self.surveys = list(unique.values())
        for item in self.surveys:
            if item["source"] in self.evidence:
                item["retrieved"] = self.evidence[item["source"]]["retrieved"]
        result = {}
        for metric in sorted(wanted):
            period = max((r["period"] for r in self.rows if r["metric"] == metric and r.get("role") != "input"),
                         default=None)
            matched = [r for r in self.surveys if r["role"] == "consensus"
                       and (r["metric"], r["period"]) == (metric, period)]
            if not any(r.get("grade") == "A" for r in matched):
                result[metric] = dict(period=period, grade="B" if matched else "missing",
                                      searches=jp_surveys.SEARCH[metric],
                                      verify=["first_release","sample","method","frozen","released"])
        return result

    def collect(self):
        api = None
        if not self.args.offline and not self.args.no_api:
            api = jp_series.collect(self.args)
            if self.args.api_only:
                jp_series.compare(api, [])
                api["needs_web_check"] = bool(api["missing"] or api["issues"])
                return api
        methods = {"national":lambda:self.prices(False), "tokyo":lambda:self.prices(True),
                   "labor":lambda:self.add(self.read(self.routes["labor"],t.labor)),
                   "household":lambda:self.add(self.read(self.routes["household"],t.household))}
        for group in sorted(self.groups):
            try:
                action = methods.get(group) or getattr(self,group)
                action()
            except ERRORS as exc:
                self.fail(self.routes[group], exc)
        self.derive()
        if "JP-ETF" in self.wanted:
            books = {r["period"] for r in self.rows if r["series"] == "ETF-BOOK"}
            changes = {r["period"] for r in self.rows if r["series"] == "ETF-BOOK-DECREASE"}
            if books and (max(books) not in changes or len(changes) < self.n):
                self.issues["JP-ETF"] = "月末余额不连续或历史不足，按实际覆盖期列示，缺月不计算"
        extra = jp_supplement_releases.collect(self) + rules.jp_public.collect(self)
        rules.jp_public.identify(extra)
        if api:
            jp_series.check_tables(api, self)
            jp_series.compare(api, self.rows + extra)
            self.issues.update(api["issues"])
        missing_extras = jp_series.availability(api, self.rows + extra, self.args.supplements)
        for m in missing_extras:
            self.issues[m] = "冻结研究补充未核实，按原表补查或登记暂缺，不计入当期分母"
            if m in rules.jp_public.DIRECTORIES:
                self.tasks.append(dict(metrics=[m], source=rules.jp_public.DIRECTORIES[m],
                                       action="回查公开工作簿、对应版本及发布日期，缺证登记暂缺"))
        lookups = self.consensus()
        main = set()
        for r in self.rows:
            m = r["metric"]
            if r.get("role") not in {"input", "history"} and m in self.wanted:
                main.add(m)
            if m in ("GL-CBASSETS","GL-MONEY"):
                continue
            if not r.get("released"):
                self.issues.setdefault(m, "核实报价和该版公开时刻，勿用检索时间代填")
        for metric, needed in (("GL-MONEY", {"JP-M2","JPY-PER-USD"}),("GL-CBASSETS",{"JP-CB"})):
            if metric in self.wanted:
                parts = defaultdict(set)
                for r in self.rows:
                    if r["metric"] == metric:
                        parts[r["period"]].add(r["series"])
                if any(needed <= s for s in parts.values()):
                    main.add(metric)
                self.issues[metric] = "仅日本分量，核实 BIS 版本可得时间，四地同期后计算"
        missing = sorted(self.wanted-main)
        for m in missing:
            if m == rules.NIKKEI and self.args.purpose != "personal-education":
                continue
            group = rules.SPEC[m][3] if m in rules.SPEC else RELATED[m]
            action = {"JP-ETF":"核对相邻两个月末 ETF 信托余额及可得时间，前月末减本月末。缺分量不可用计划或成交额补位",
                      "JP-DEFICIT":"查一般会计決算的税収等、財政経費与公开日，禁止用法定结余",
                      "XA-NIKKEI":"核对日经原站 225 历史收盘，导出日线 CSV 后用 --file URL FILE 补跑"}.get(
                          m,"核对原表、口径及版本，浏览器保存同源文件后用 --file URL FILE 补跑，缺证保留暂缺")
            self.tasks.append(dict(metrics=[m], source=self.routes[group], fallback=FALLBACK.get(group), action=action))
        return dict(candidate_only=True, purpose=self.args.purpose, as_of=self.args.as_of.isoformat(),
                    research={m: note for m,note in rules.CONTEXT.items()
                              if m in self.wanted or m in self.args.supplements},
                    jgb_editions=self.jgb_editions, requested=sorted(self.wanted), rows=self.rows, evidence=self.evidence, missing=missing, api=api,
                    supplement_releases=extra, missing_supplements=missing_extras,
                    attempts=self.attempts, issues=self.issues, browser_tasks=self.tasks, surveys=self.surveys,
                    survey_search=lookups, needs_web_check=bool(missing or self.issues or self.tasks or lookups or self.attempts))


def arguments(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--catalog", action="store_true")
    cli.add_argument("--api-catalog", action="store_true", help="show database, Dashboard and research mappings")
    cli.add_argument("--supplements", nargs="+", choices=["all", *sorted(rules.SUPPLEMENTS)])
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--api-only", action="store_true", help="diagnose API data, without release verification")
    modes.add_argument("--no-api", action="store_true", help="only use original releases")
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--as-of")
    cli.add_argument("--purpose", choices=["personal-education","general"])
    cli.add_argument("--metrics", nargs="+", choices=sorted(rules.SPEC.keys() | rules.EXTRAS))
    cli.add_argument("--periods", type=int, default=3)
    cli.add_argument("--offline", action="store_true")
    cli.add_argument("--file", nargs=2, action="append", default=[], metavar=("URL","FILE"))
    cli.add_argument("--week", action="append", default=[])
    cli.add_argument("--market-calendar", type=Path)
    cli.add_argument("--survey-file", type=Path, action="append", default=[])
    args = cli.parse_args(argv)
    args.jgb_snapshots = []
    if args.catalog or args.api_catalog:
        return args
    if args.api_only and (args.offline or args.file or args.survey_file or args.week):
        cli.error("API diagnostics cannot use offline files or surveys")
    if args.supplements and "all" in args.supplements:
        args.supplements = sorted(rules.SUPPLEMENTS)
    if __package__:
        from . import codex_collect, validate_report
    else:
        import codex_collect
        import validate_report
    if args.manifest:
        if args.purpose or args.as_of:
            cli.error("manifest already specifies purpose and cutoff")
        manifest = codex_collect._read_manifest(args.manifest)
        scope = manifest["scope"]
        args.jgb_snapshots = [args.manifest.resolve().parents[1]/"evidence"/v["file"]
                              for v in manifest.get("snapshots",[]) if v["kind"]=="jgb"]
        frozen = set(scope.get("supplements", [])) & rules.SUPPLEMENTS.keys()
        if args.supplements and not set(args.supplements) <= frozen:
            cli.error("expected Japan supplements within frozen scope")
        args.supplements = args.supplements or sorted(frozen)
        allowed = set(manifest["expected_metrics"]) & (rules.SPEC.keys() | rules.EXTRAS)
        if not allowed or args.metrics and not set(args.metrics) <= allowed:
            cli.error("expected metrics within frozen scope")
        args.metrics = args.metrics or sorted(allowed)
        args.purpose = scope.get("purpose") or "general"
        args.as_of = scope["asOf"]
    args.supplements = args.supplements or []
    args.metrics = args.metrics or sorted(rules.SPEC)
    if args.api_only and not (set(args.metrics) & jp_series.AVAILABLE or args.supplements):
        cli.error("no API series requested")
    args.as_of = validate_report.timestamp(args.as_of) if args.as_of is not None else datetime.now(timezone.utc)
    args.purpose = args.purpose or "general"
    args.public = lambda url: validate_report.public_source("JP-GDP","consensus","secondary",[url])
    if not args.as_of or not 1 <= args.periods <= 365:
        cli.error("need a zoned cutoff and 1–365 periods")
    args.calendar = {}
    if args.market_calendar:
        if __package__:
            from . import xa_review
        else:
            import xa_review
        args.calendar = xa_review.calendar(args.market_calendar, market_timing.JGB, args.as_of)
    args.files = dict(args.file)
    if len(args.files) != len(args.file):
        cli.error("duplicate source URL")
    for url in args.files:
        if not validate_report.is_valid_public_url(url)[0] or not validate_report.policy_rules.public_route("",url):
            cli.error("only public original URLs allowed")
        if urlsplit(url).hostname == rules.NIK_HOST and (url not in rules.NIK_URLS or args.purpose != "personal-education"):
            cli.error("Nikkei 225 requires personal-education and an official daily source")
    for week in args.week:
        if not rules.valid_period(week,"D"):
            cli.error("invalid weekly publication date")
    return args


if __name__ == "__main__":
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    config = arguments()
    result = jp_series.catalog() if config.api_catalog else catalog() if config.catalog else Reader(config).collect()
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    sys.exit(2 if result.get("needs_web_check") else 0)
