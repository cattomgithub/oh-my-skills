"""Collect global leading indicators as review candidates. No credentials or private sessions."""
from __future__ import annotations

import argparse
import csv
import html
import json
import logging
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib.parse import parse_qsl, urljoin, urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from . import cn_markets, gl_liquidity, gl_pmi, gl_tables as tables, global_rules, policy_data, validate_report
else:
    import cn_markets
    import gl_liquidity
    import gl_pmi
    import gl_tables as tables
    import global_rules
    import policy_data
    import validate_report


fetch = policy_data.fetch
KCS = "https://www.customs.go.kr/kcs/na/ntt/selectNttList.do?mi=2891&bbsId=1362"
MOTIR = "https://english.motir.go.kr/eng/article/EATCLdfa319ada"
INDIA = "https://www.mospi.gov.in/latest-releases"
TAIWAN = "https://www.moea.gov.tw/Mns/dos_e/home/Home.aspx"
BDI = "https://www.shikyo.biz/baltic_dry_index.htm"
BDI_MORE = "https://www.investing.com/indices/baltic-dry-historical-data"
SCFI = "https://www.sse.net.cn/index/singleIndex?indexType=scfi"
SCFI_HISTORY = "https://www.sse.net.cn/index/scfilist"
TARIFF = {"CN": "https://gss.mof.gov.cn/gzdt/zhengcefabu/",
          "US": "https://ustr.gov/issue-areas/presidential-tariff-actions",
          "EU": "https://policy.trade.ec.europa.eu/news_en"}
# Directory, covered metrics, headline filter, public search hints for non-static sites.
DIRECTORIES = {
    "customs": (KCS, {"GL-KR10", "GL-KR20", "GL-KREXPORT"}, r"수출입\s*현황", "site:customs.go.kr 수출입 현황 1일 10일 / 20일 / 월간 확정치"),
    "trade": (MOTIR, {"GL-KREXPORT", "GL-KRCHIP"}, r"^(?!.*\bICT\b).*exports", "site:english.motir.go.kr Korea exports semiconductor year-on-year"),
    "india": (INDIA, {"GL-INDIA"}, r"\bGDP\b|gross domestic product", "site:mospi.gov.in quarterly estimates real GDP press note"),
    "taiwan": (TAIWAN, {"GL-TWORDERS"}, r"Export Orders", "site:moea.gov.tw Export Orders in US$ Table 3 Electronic Products"),
    "pmi": (gl_pmi.DIRECTORY, {"GL-PMI"},
            r"Global Manufacturing PMI", 'site:pmi.spglobal.com/Public/Home/PressRelease "J.P.Morgan Global Manufacturing PMI"'),
    "CN": (TARIFF["CN"], {"GL-TARIFF"}, r"关税税则委员会", "国务院关税税则委员会 公告 商品 生效"),
    "US": (TARIFF["US"], {"GL-TARIFF"}, r"tariff|duty|proclamation|import surcharge", "site:ustr.gov tariff notice effective annex"),
    "EU": (TARIFF["EU"], {"GL-TARIFF"}, r"tariff|duties|quota", "site:policy.trade.ec.europa.eu tariff regulation entry into force"),
}
ZONES = {**global_rules.GL_ZONES, "GL-INDIA": "Asia/Kolkata", "GL-TWORDERS": "Asia/Taipei"}
AGENCIES = {
    "customs": "韩国关税厅", "trade": "韩国产业通商部门（MOTIR）", "india": "印度统计和计划执行部（MoSPI）",
    "taiwan": "台湾经济部统计处", "scfi": "上海航运交易研究所（筹）", "pmi": "J.P.Morgan / S&P Global",
    "CN": "国务院关税税则委员会", "US": "美国贸易代表办公室", "EU": "欧盟委员会",
}
ACTIONS = {
    "GL-KR10": "核关税厅前 10 日美元出口同比和工作日差异，勿用日均同比。",
    "GL-KR20": "核关税厅前 20 日美元出口同比和工作日差异，勿用日均同比。",
    "GL-KREXPORT": "查关税厅全月终值或产业通商部门月报，注明版本。",
    "GL-KRCHIP": "查全月半导体出口同比，勿代入整个 ICT 行业。",
    "GL-INDIA": "查 MoSPI 季度 GDP 新闻稿或 PIB 原文，不变价同比，按自然季入账并列财年季。",
    "GL-TWORDERS": "查 MOEA 外销订单月报美元同比及电子产品分项，优先 Table 3，不得代用实际出口。",
    "GL-PMI": "限本人授权。查 S&P 官方 J.P.Morgan 全球制造业总指数新闻稿，核发布日期与调查月。",
    "GL-BDI": "限本人授权的具名公开二手 BDI 点位和发布日。保留断档，不能用单船型指数或付费终端。",
    "GL-SCFI": "限本人授权。核 SCFI 综合点位和周发布日期。多期公开表按 date,SCFI 回读。",
    "GL-TARIFF": "逐经济体核官方公告与附件，按商品和生效阶段分行整理 economy,product,announced,effective,measure。",
}
ERRORS = (OSError, HTTPException, ValueError, ArithmeticError, TypeError, LookupError, RuntimeError, csv.Error)


def catalog():
    result = {}
    for code, action in ACTIONS.items():
        directories = [d[0] for d in DIRECTORIES.values() if code in d[1]]
        pages = {"GL-BDI": [BDI, BDI_MORE], "GL-SCFI": [SCFI, SCFI_HISTORY]}.get(code, directories)
        result[code] = dict(source=pages[0], public_pages=pages, action=action,
                            search=[d[3] for d in DIRECTORIES.values() if code in d[1]])
        if code in global_rules.GL_SERIES:
            result[code].update(series=global_rules.GL_SERIES[code], unit="点", access="personal-authorized",
                                source_type="secondary" if code == "GL-BDI" else "public")
    result.update(gl_liquidity.catalog())
    return result


def article(url):
    """Classify only documented public sources. Do not fetch arbitrary --url targets."""
    if url in TARIFF.values():
        return None
    if not validate_report.is_valid_public_url(url)[0] or not validate_report.policy_rules.public_route("", url):
        return None
    u = urlsplit(url)
    if u.scheme != "https" or u.port is not None or u.fragment or re.search(r"\.\.|%(2f|5c|2e)", u.path, re.I):
        return None
    host, path = u.hostname, u.path.lower()
    pairs = parse_qsl(u.query, keep_blank_values=True)
    args = dict(pairs)
    if len(args) != len(pairs):
        return None
    def query(names, key):
        return args.keys() <= set(names.split()) and args.get(key, "").isdigit() and all(
            re.fullmatch("[a-zA-Z0-9_-]+", v) for v in args.values())
    if url in {SCFI, SCFI_HISTORY}:
        return "scfi"
    if url in {BDI, BDI_MORE, BDI_MORE.replace("www.", "ca.")}:
        return "bdi"
    if cn_markets.PRESS.fullmatch(url):
        return "pmi"
    if (host == "www.customs.go.kr" and path == "/kcs/na/ntt/selectnttinfo.do" and
            args.get("bbsId") == "1362" and query("mi bbsId nttSn nttSnUrl", "nttSn")):
        return "customs"
    if host in {"www.korea.kr", "m.korea.kr"} and path == "/briefing/pressreleaseview.do" and query(
            "newsId pWise pWiseSub", "newsId"):
        return "customs"
    if re.fullmatch(re.escape(MOTIR)+r"/\d+/view(?:\?bbsCdN=2)?", url):
        return "trade"
    if host == "www.moea.gov.tw" and (
            path == "/mns/dos_e/bulletin/bulletin_en.aspx" and query("menu_id bull_id kind html", "bull_id") or
            path == "/mns/english/news/news.aspx" and query("menu_id news_id kind", "news_id") or
            path == "/mns/dos_e/publish/whandpublish_file.ashx" and query("pub_id", "pub_id")):
        return "taiwan"
    if host == "www.pib.gov.in" and re.fullmatch(r"/pressrel(?:easepage|easedetail|esedetailm)\.aspx", path) and query(
            "PRID lang reg", "PRID"):
        return "india"
    if u.query:
        return None
    if host in {"www.mospi.gov.in", "mospi.gov.in"} and re.fullmatch(
            r"/uploads/(?:latestreleases(?:files)?|release_calendar)/[\w%().-]+\.pdf", path):
        return "india"
    if host == "gss.mof.gov.cn" and re.fullmatch(r"/gzdt/zhengcefabu/\d{6}/t\d{8}_\d+\.htm", path):
        return "CN"
    if (host in {"ustr.gov", "www.ustr.gov"} and path.startswith(("/sites/default/files/", "/about/", "/issue-areas/"))
            or host == "www.whitehouse.gov" and path.startswith("/presidential-actions/")):
        return "US"
    if (host == "policy.trade.ec.europa.eu" and path.startswith("/news/") or
            host == "eur-lex.europa.eu" and path.startswith("/eli/")):
        return "EU"
    return None


def links(raw, group):
    """Extract same-publication links, including pages saved after dynamic rendering."""
    if group == "pmi":
        yield from gl_pmi.releases(raw)
        return
    base, _, pattern, _ = DIRECTORIES[group]
    text = re.sub(r"<!--.*?-->|<(script|style)\b[^>]*>.*?</\1>", "", raw.decode("utf-8-sig"), flags=re.I|re.S)
    for m in re.finditer(r"""<a\b[^>]*\bhref\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""", text, re.I|re.S):
        url = urljoin(base, html.unescape(m[1])).split("#")[0]
        title = tables.clean(m[2])
        if group == "taiwan" and not title:
            title = " ".join(re.findall(r"""(?:title|alt)=["']([^"']+)["']""", m[0], re.I))
        if article(url) == group and re.search(pattern, title, re.I):
            yield url, title[:175]


def parse(raw, group, url):
    if group in TARIFF:
        return tables.tariff(raw, group)
    if group == "bdi":
        return tables.bdi(raw, history=url != BDI)
    return {"scfi": tables.scfi, "pmi": tables.pmi, "customs": tables.kcs,
            "trade": tables.motir, "india": tables.india, "taiwan": tables.taiwan}[group](raw)


def separated(code, later, earlier):
    """Flag apparent gaps for calendar checks, never manufacture expected observations."""
    if code == "GL-TARIFF":
        return False
    if code in {"GL-BDI", "GL-SCFI"}:
        distance = (date.fromisoformat(later) - date.fromisoformat(earlier)).days
        return distance > (7 if code == "GL-SCFI" else 3)
    scale, digits = (4, 1) if code == "GL-INDIA" else (12, 2)
    years = int(later[:4]) - int(earlier[:4])
    return years * scale + int(later[-digits:]) - int(earlier[-digits:]) > 1


class Reader:
    def __init__(self, args):
        self.args = args
        self.wanted = set(args.metrics)
        self.evidence, self.attempts, self.issues = {}, {}, {}
        self.candidates, self.rows, self.tasks = [], [], []
        self.explicit = defaultdict(list)
        self.browser = rendered if args.browser else None
        for url in dict.fromkeys(args.url + list(args.files)):
            group = article(url)
            if group:
                self.explicit[group].append(url)

    def get(self, url, render=False):
        if url in self.args.files:
            method = "local-extract"
            with Path(self.args.files[url]).open("rb") as f:
                raw = f.read(32_000_001)
        elif self.args.offline:
            raise ValueError("source not in offline files")
        elif render and self.browser:
            method = "anonymous-browser"
            raw = self.browser(url)
        else:
            method = "GET"
            raw = fetch(url)
        if not 0 < len(raw) <= 32_000_000:
            raise ValueError("invalid public file size")
        self.evidence[url] = dict(source=url, method=method, sha256=sha256(raw).hexdigest(),
                                  retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return raw

    def fail(self, url, exc):
        # No paths, browser profiles, cookies or redirection destinations in output.
        error = type(exc).__name__
        if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError):
            error = str(exc)[:150]
        elif getattr(exc, "code", None):
            error = f"HTTP {exc.code}"
        self.attempts[url] = dict(source=url, error=error)

    def read(self, group, url):
        try:
            raw = self.get(url, group in {"customs", "trade", "taiwan", "pmi"} and ".ashx" not in url.lower())
            rows = list(parse(raw, group, url))
            if not rows:
                raise ValueError("no matching observations in the public source")
            for row in rows:
                code = row["metric"]
                if code not in self.wanted:
                    continue
                zone = ZONES.get(code, {"US": "America/New_York", "EU": "Europe/Brussels",
                                       "CN": "Asia/Shanghai"}.get(group, "Asia/Seoul"))
                end = self.args.as_of.astimezone(ZoneInfo(zone)).date()
                if row.get("released") and datetime.fromisoformat(row["released"]) > self.args.as_of:
                    continue
                day = row.get("publication_day", "")
                if day > end.isoformat() or "Q" not in row["period"] and row["period"] > end.isoformat():
                    continue
                if code == "GL-TWORDERS" and row["period"] >= end.strftime("%Y-%m"):
                    continue  # Full-month orders cannot be known during the reference month.
                licensed = code in global_rules.GL_SERIES
                source_type = "secondary" if code == "GL-BDI" else "public"
                if licensed and (self.args.purpose != "personal-education" or
                                 not global_rules.source_ok(code, source_type, url)):
                    raise ValueError("wrong private research source")
                if group in TARIFF:
                    row["effective_after_cutoff_day"] = row["effective"] > end.isoformat()
                    if row.get("effective_at"):
                        row["effective_after_cutoff"] = datetime.fromisoformat(row["effective_at"]) > self.args.as_of
                if code == "GL-BDI":
                    row["agency"] = "Baltic Exchange，经"+row["secondary_publisher"]+"转引"
                elif group == "US" and urlsplit(url).hostname == "www.whitehouse.gov":
                    row["agency"] = "美国白宫"
                else:
                    row["agency"] = AGENCIES[group]
                self.candidates.append(dict(row, source=url, evidence=url, retrieved=self.evidence[url]["retrieved"],
                                       source_type=source_type, access="personal-authorized" if licensed else "free-anonymous"))
        except ERRORS as exc:
            self.fail(url, exc)

    def discover(self, group):
        directory = DIRECTORIES[group][0]
        if group in self.explicit:
            for url in self.explicit[group]:
                self.read(group, url)
            return
        try:
            raw = self.get(directory, group not in TARIFF)
            pages = {url: title for url, title in links(raw, group) if article(url) == group}
            if not pages:
                raise ValueError("no usable public release links in directory")
        except ERRORS as exc:
            self.fail(directory, exc)
            return
        # Multi-stage US and EU actions require product-by-product review before entry.
        for url, title in list(pages.items())[:min(12, self.args.periods*3+2)]:
            if group == "customs":
                within_month = re.search(r"[~∼-]\s*\d+월\s*(10|20)일", title)
                code = "GL-KR"+within_month[1] if within_month else "GL-KREXPORT"
                if code not in self.wanted:
                    continue
            if group not in ("US", "EU"):
                self.read(group, url)
            if group in TARIFF and (group != "CN" or url in self.attempts):
                self.tasks.append(dict(metrics=["GL-TARIFF"], source=url, economy=group, title=title,
                                       action=ACTIONS["GL-TARIFF"]))

    def select(self):
        grouped = defaultdict(list)
        latest = {}
        for r in self.candidates:
            # Different goods or effective dates are separate tariff events on a common release date.
            key = tuple(r.get(k) for k in ("metric", "period", "economy", "product", "effective"))
            grouped[key].append(r)
            latest[r["metric"]] = max(latest.get(r["metric"], ""), r["period"])
        selected = defaultdict(list)
        for (code, period, *_), rows in grouped.items():
            final = [r for r in rows if r.get("vintage") == "final"]
            best = final or rows
            values = {r["value"] if code == "GL-TARIFF" else Decimal(r["value"]) for r in best}
            if len(values) != 1:
                self.issues[code] = f"{period} 同版来源冲突，核实前不采用"
                continue
            row = max(best, key=lambda r: ("electronics_yoy" in r, "released" in r))
            selected[code].append(row)
        for code, rows in sorted(selected.items()):
            dates = sorted({r["period"] for r in rows}, reverse=True)[:self.args.periods]
            for i, r in enumerate(sorted(rows, key=lambda r: r["period"], reverse=True)):
                if r["period"] not in dates:
                    continue
                role = "current" if not i and r["period"] == latest[code] else "history"
                if code == "GL-TARIFF" and i and r["period"] == dates[0]:
                    role = "input"
                self.rows.append(dict(r, id=f"G{len(self.rows)+1}", role=role))
                if not r.get("released"):
                    self.issues.setdefault(code, "核对版本和实际发布时间，检索时刻不得代填")
            if len(dates) < self.args.periods:
                self.issues[code] = self.issues.get(code, "")+f" 仅取得 {len(dates)} 个期间，核缺口并按实际日期保留"
            gaps = [(b, a) for a, b in zip(dates, dates[1:]) if separated(code, a, b)]
            if gaps:
                lo, hi = gaps[0]
                self.issues[code] = self.issues.get(code, "")+f" {lo} 至 {hi} 等 {len(gaps)} 处间隔较长，核查休市和缺期，不补值"

    def collect(self):
        licensed = set(global_rules.GL_SERIES)
        blocked = self.wanted & licensed if self.args.purpose != "personal-education" else set()
        for m in blocked:
            self.issues[m] = "此采集路径限用户 personal-education 授权，未读取来源"
        active = self.wanted - blocked
        for code, group, default in (("GL-BDI", "bdi", BDI), ("GL-SCFI", "scfi", SCFI)):
            if code not in active:
                continue
            for url in self.explicit.get(group, [default]):
                self.read(group, url)
            if group == "bdi" and group not in self.explicit and not self.args.offline and len(
                    {r["period"] for r in self.candidates if r["metric"] == code}) < self.args.periods:
                self.read(group, BDI_MORE)
        for group, (_, codes, *_) in DIRECTORIES.items():
            if active & codes:
                self.discover(group)
        self.select()
        routes = catalog()
        for code in sorted(active & ACTIONS.keys()):
            matches = [r for r in self.rows if r["metric"] == code]
            if not matches or not any(r["role"] == "current" for r in matches) or len(
                    {r["period"] for r in matches}) < self.args.periods or code == "GL-TARIFF" or (
                    code == "GL-TWORDERS" and "electronics_yoy" not in matches[0]) or (
                    code in {"GL-KR10", "GL-KR20"} and "working_days" not in matches[0]):
                self.tasks.append(dict(metrics=[code], **routes[code]))
        liquidity = sorted(self.wanted & gl_liquidity.catalog().keys())
        if liquidity:
            args = argparse.Namespace(**vars(self.args))
            args.metrics = liquidity
            args.files = {u: p for u, p in self.args.files.items() if gl_liquidity.allowed(u)}
            result = gl_liquidity.collect(args)
            self.rows.extend(result["rows"])
            self.tasks.extend(result["browser_tasks"])
            self.evidence.update(result["evidence"])
            self.issues.update(result["issues"])
            self.attempts.update(result["attempts"])
        missing = sorted(self.wanted-{r["metric"] for r in self.rows if r.get("role", "current") == "current"})
        return dict(candidate_only=True, purpose=self.args.purpose, as_of=self.args.as_of.isoformat(),
                    requested=sorted(self.wanted), rows=self.rows, evidence=self.evidence, missing=missing,
                    issues=self.issues, attempts=self.attempts, browser_tasks=self.tasks,
                    needs_web_check=bool(self.tasks or missing or self.issues or self.attempts))


def india_directory(page):
    """The MoSPI press-note list uses a language menu and visible PDF-launch buttons."""
    page.set_default_timeout(12000)
    page.get_by_role("button", name="Language", exact=True).click()
    page.get_by_role("button", name="English", exact=True).click()
    page.get_by_placeholder("Search", exact=True).first.fill("Quarterly Estimates")
    rows = page.locator("tbody tr:visible").filter(has_text=re.compile("Quarterly Estimates", re.I))
    rows.first.wait_for()
    out = []
    for row in rows.all()[:6]:
        title = row.inner_text().splitlines()[0]
        if not re.search(DIRECTORIES["india"][2], title, re.I):
            continue
        row.get_by_role("link", name="pdf icon").first.click()
        page.get_by_text("This would open the PDF file", exact=False).first.wait_for()
        with page.expect_popup(timeout=20000) as popup:
            page.get_by_role("button", name="OK", exact=True).click()
        tab = popup.value
        try:
            href = tab.url
            if article(href) == "india":
                out.append(f'<a href="{html.escape(href)}">{html.escape(title)}</a>')
        finally:
            tab.close()
    return "\n".join(out).encode()


def rendered(url):
    """Open only the public directory/article in a new, anonymous browser context."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise ValueError("install optional Playwright with local Chrome or use public extracts") from exc
    group = next((g for g, d in DIRECTORIES.items() if d[0] == url), None)
    if not group and article(url) not in {"trade", "customs", "taiwan", "pmi"}:
        raise ValueError("unsupported browser URL")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            try:
                page = browser.new_page(accept_downloads=False, service_workers="block")
                if article(url) == "pmi":
                    return gl_pmi.press(page, url)
                response = page.goto(url, wait_until="domcontentloaded", timeout=22000)
                if not response or not response.ok or page.url.rstrip("/") != url.rstrip("/"):
                    raise ValueError(f"public article unavailable or redirected (HTTP {response.status if response else '?'})")
                if group == "pmi":
                    return gl_pmi.directory(page)
                if group == "india":
                    return india_directory(page)
                if not group:
                    return page.locator("body").inner_text(timeout=5000).encode()
                if group == "taiwan":
                    page.locator('a[href*="wHandPublish_File"]:visible').first.wait_for(timeout=8000)
                else:
                    page.locator("a:visible").filter(has_text=re.compile(DIRECTORIES[group][2], re.I)).first.wait_for(timeout=8000)
                anchors = page.locator("a:visible").evaluate_all(
                    "els => els.map(e => [e.href,e.innerText.trim() || e.title || e.querySelector('img')?.alt || ''])")
                return "\n".join(f'<a href="{html.escape(u)}">{html.escape(t)}</a>' for u, t in anchors
                                 if u and article(u.split("#")[0]) == group).encode()
            finally:
                browser.close()
    except Error as exc:
        raise ValueError("browser could not load public content, check original release manually") from exc


def arguments(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--catalog", action="store_true")
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--purpose", choices=["general", "personal-education"])
    cli.add_argument("--as-of")
    cli.add_argument("--metrics", nargs="+", choices=sorted(catalog()))
    cli.add_argument("--periods", type=int, default=3)
    cli.add_argument("--allow-quarterly", action="store_true", help="allow common quarter ends for GL-CBASSETS")
    cli.add_argument("--file", nargs=2, action="append", default=[], metavar=("URL", "FILE"))
    cli.add_argument("--url", action="append", default=[], help="specific release permalink, repeat for history")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--browser", action="store_true", help="render public release directories using Playwright and Chrome")
    args = cli.parse_args(argv)
    if args.catalog:
        return args
    allowed = set(catalog())
    if args.manifest:
        if args.purpose is not None or args.as_of is not None:
            cli.error("use frozen purpose and cutoff from manifest")
        if __package__:
            from . import codex_collect
        else:
            import codex_collect
        manifest = codex_collect._read_manifest(args.manifest)
        allowed &= set(manifest["expected_metrics"])
        args.as_of = manifest["scope"]["asOf"]
        args.purpose = manifest["scope"].get("purpose")
    if not allowed or args.metrics and not set(args.metrics) <= allowed:
        cli.error("expected global indicators within frozen scope")
    args.metrics = args.metrics or sorted(allowed)
    args.purpose = args.purpose or "general"
    args.as_of = validate_report.timestamp(args.as_of) if args.as_of is not None else datetime.now(timezone.utc)
    if not args.as_of or not 1 <= args.periods <= 365:
        cli.error("specify a zoned cutoff and 1–365 periods")
    args.files = dict(args.file)
    urls = args.url+list(args.files)
    if len(set(urls)) != len(args.file)+len(args.url) or args.offline and args.url:
        cli.error("one --file or --url per URL, --url requires online mode")
    for url in urls:
        group = article(url)
        if not group and url in args.files:
            if gl_liquidity.allowed(url) and set(args.metrics)&gl_liquidity.catalog().keys():
                continue
            group = next((g for g, d in DIRECTORIES.items() if d[0] == url), None)
        codes = DIRECTORIES[group][1] if group in DIRECTORIES else {
            "bdi": {"GL-BDI"}, "scfi": {"GL-SCFI"}}.get(group, set())
        if not codes.intersection(args.metrics):
            cli.error("expected public release URL for a selected metric")
        if codes.intersection(global_rules.GL_SERIES) and args.purpose != "personal-education":
            cli.error("this source requires the personal research grant")
    return args


if __name__ == "__main__":
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    config = arguments()
    result = catalog() if config.catalog else Reader(config).collect()
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    sys.exit(2 if result.get("needs_web_check") else 0)
