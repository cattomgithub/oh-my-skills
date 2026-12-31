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
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib.parse import parse_qsl, urljoin, urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from .collection_runtime import isolated_chrome, page_error
    from . import gl_tariffs
    from . import cn_markets, gl_liquidity, gl_pmi, gl_tables as tables, global_rules, policy_data, validate_report
else:
    from collection_runtime import isolated_chrome, page_error
    import gl_tariffs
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
    "US": (TARIFF["US"], {"GL-TARIFF"}, r"tariff|dut(?:y|ies)|proclamation|import surcharge", "site:ustr.gov tariff notice effective annex"),
    "EU": (TARIFF["EU"], {"GL-TARIFF"}, r"tariff|dut(?:y|ies)|quota", "site:policy.trade.ec.europa.eu tariff regulation entry into force"),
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
    "GL-PMI": ("限本人授权。在 S&P 英文发布目录点 JPMorgan Global Manufacturing PMI 对应的 View More，"
               "下载官方 PDF。核对原稿链接和文件名，原名用 --offline --pmi-pdf FILE，改名用 --offline "
               "--file URL FILE。核对调查月、UTC 禁发时刻和制造业总指数，不用产出、综合指数或年均值。"),
    "GL-BDI": "限本人授权的具名公开二手 BDI 点位和发布日。保留断档，不能用单船型指数或付费终端。",
    "GL-SCFI": "限本人授权。核 SCFI 综合点位和周发布日期。历史用 --scfi-snapshot 回读历次单期公开原表，或回读官方综合值 date,SCFI。遇登录即停，缺周不插值。",
    "GL-TARIFF": "逐经济体核官方公告与附件，按商品和生效阶段分行整理 economy,product,announced,effective,measure，可追加 released,attachment。公告日和执行日分列，不用旧事件代表最新情况。",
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
    for code, note in global_rules.research(result).items():
        result[code]["research"] = note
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
    if re.fullmatch(re.escape(MOTIR)+r"/\d+/view(?:\?bbsCdN=2(?:&pageIndex=\d{1,4})?)?", url):
        return "trade"
    if host == "www.moea.gov.tw" and (
            path == "/mns/dos_e/bulletin/bulletin_en.aspx" and query("menu_id bull_id kind html", "bull_id") or
            path == "/mns/english/news/news.aspx" and query("menu_id news_id kind", "news_id") or
            path == "/mns/dos_e/publish/whandpublish_file.ashx" and query("pub_id", "pub_id")):
        return "taiwan"
    if host == "www.pib.gov.in" and re.fullmatch(r"/pressrel(?:easepage|easedetail|esedetailm)\.aspx", path) and query(
            "PRID lang reg", "PRID"):
        return "india"
    if re.fullmatch(gl_tariffs.EU_LEGAL, url):
        return "EU"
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


def directory_links(page, group):
    """Use only anchor targets in visible public results. Keep row labels for icon-only downloads."""
    anchors = page.locator("a[href]:visible").evaluate_all("""els => els.map(e => [
        e.href, e.innerText.trim() || e.title || e.querySelector('img')?.alt || '',
        (e.closest('tr,li')?.innerText || '').slice(0,500)])""")
    seen = set()
    for url, caption, context in anchors:
        url = url.split("#")[0]
        if not url or url in seen or article(url) != group:
            continue
        for value in (caption, context):
            title = " ".join(value.split())
            if title and re.search(DIRECTORIES[group][2], title, re.I):
                seen.add(url)
                yield f'<a href="{html.escape(url)}">{html.escape(title)}</a>'
                break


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
        if not title and group in {"taiwan", "india", "trade", "customs"}:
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
        self.pending_tariffs = []
        self.tariff_directories = {}
        self.tariff_conflicts = set()
        self.explicit = defaultdict(list)
        self.browser = rendered if args.browser else None
        self.pmi_tab = None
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
            if self.pmi_tab is not None:
                raw = (rendered_directory(self.pmi_tab, url, "pmi") if url == gl_pmi.DIRECTORY
                       else gl_pmi.press(self.pmi_tab, url))
            else:
                raw = self.browser(url)
        else:
            method = "GET"
            raw = fetch(url)
        if not 0 < len(raw) <= 32_000_000:
            raise ValueError("invalid public file size")
        if cn_markets.PRESS.fullmatch(url):
            path = self.args.files.get(url)
            if raw.startswith(b"%PDF") or path and Path(path).suffix.lower() == ".pdf":
                gl_pmi.check_pdf(raw, url, path)
                if path:
                    method = "local-pdf"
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

    def read(self, group, url, *, title="", snapshot=None):
        raw = None
        evidence = url
        try:
            if snapshot is not None:
                with snapshot.open("rb") as stream:
                    raw = stream.read(32_000_001)
                if not 0 < len(raw) <= 32_000_000:
                    raise ValueError("invalid SCFI snapshot size")
                digest = sha256(raw).hexdigest()
                evidence = url + "#" + digest
                self.evidence[evidence] = dict(source=url, method="saved-single-issue", sha256=digest,
                    retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"))
                rows = list(tables.scfi(raw, snapshot=True))
            else:
                raw = self.get(url, group in {"customs", "trade", "taiwan", "pmi"} and ".ashx" not in url.lower())
                rows = list(parse(raw, group, url))
            if not rows:
                raise ValueError("no matching observations in the public source")
            if group in TARIFF and rows[0].get("reviewed_extract"):
                if url not in self.args.files:
                    raise ValueError("reviewed tariff CSV must be supplied locally")
                if not self.args.offline:
                    raw = fetch(url)
                    evidence_url = url + "#notice"
                    self.evidence[evidence_url] = dict(source=url, method="GET", sha256=sha256(raw).hexdigest(),
                        retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"))
                    original = gl_tariffs.notice(raw, group, url, title, self.args.as_of)
                    if original is None:
                        return
                    gl_tariffs.bind_extract(rows, original)
                    for row in rows:
                        row["notice_evidence"] = evidence_url
            elif group == "CN":
                note = gl_tariffs.notice(raw, group, url, title, self.args.as_of)
                if note and note["attachments"]:
                    raise ValueError("review the annex before entering product-level measures")
            for row in rows:
                code = row["metric"]
                if code not in self.wanted:
                    continue
                zone = ZONES.get(code, gl_tariffs.ZONES.get(group, "Asia/Seoul"))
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
                if code == "GL-PMI" and self.args.pmi_dir and raw.startswith(b"%PDF-"):
                    gl_pmi.retain(self.args.pmi_dir, url, raw)
                    self.evidence[evidence]["retained_pdf"] = True
                if group in TARIFF:
                    row["effective_after_cutoff_day"] = row["effective"] > end.isoformat()
                    if row.get("effective_at"):
                        row["effective_after_cutoff"] = datetime.fromisoformat(row["effective_at"]) > self.args.as_of
                if code == "GL-BDI":
                    row["agency"] = "Baltic Exchange，经"+row["secondary_publisher"]+"转引"
                elif group == "US" and urlsplit(url).hostname == "www.whitehouse.gov":
                    row["agency"] = "美国白宫"
                elif group == "EU" and urlsplit(url).hostname == "eur-lex.europa.eu":
                    row["agency"] = "欧盟官方公报（EUR-Lex）"
                else:
                    row["agency"] = AGENCIES[group]
                self.candidates.append(dict(row, source=url, evidence=evidence, retrieved=self.evidence[evidence]["retrieved"],
                                       source_type=source_type, access="personal-authorized" if licensed else "free-anonymous"))
        except ERRORS as exc:
            if group in TARIFF:
                pending = gl_tariffs.notice(raw, group, url, title, self.args.as_of)
                if pending is None:
                    return
                self.pending_tariffs.append(pending)
                self.tasks.append(dict(metrics=["GL-TARIFF"], **pending, action=ACTIONS["GL-TARIFF"]))
            self.fail(evidence, exc)

    def discover(self, group):
        directory = DIRECTORIES[group][0]
        if group in self.explicit:
            for url in self.explicit[group]:
                self.read(group, url)
            if group not in TARIFF or self.args.offline and directory not in self.args.files:
                return
        try:
            raw = self.get(directory, group not in TARIFF)
            pages = {url: title for url, title in links(raw, group) if article(url) == group}
            if not pages:
                raise ValueError("no usable public release links in directory")
        except ERRORS as exc:
            self.fail(directory, exc)
            return
        # Always scan the current directory even when reviewing one older announcement.
        subset = list(pages.items())[:min(12, self.args.periods*3+2)]
        if group in TARIFF:
            self.tariff_directories[group] = dict(source=directory, matched=len(pages), inspected=len(subset))
        for url, title in subset:
            if url in self.explicit.get(group, ()):
                continue
            if group == "customs":
                within_month = re.search(r"[~∼-]\s*\d+월\s*(10|20)일", title)
                code = "GL-KR"+within_month[1] if within_month else "GL-KREXPORT"
                if code not in self.wanted:
                    continue
            self.read(group, url, title=title)

    def tariff_review(self):
        rows = [r for r in self.rows if r["metric"] == "GL-TARIFF"]
        current = next((r for r in rows if r["role"] == "current"), None)
        economies = {r["economy"] for r in rows}
        pending = self.pending_tariffs
        unscanned = TARIFF.keys() - self.tariff_directories.keys()
        blocked = (bool(unscanned and not self.args.offline) or
                   any(not current or not p.get("announced") or p["announced"] >= current["announced"]
                       for p in pending) or
                   any(not current or day >= current["announced"] for day in self.tariff_conflicts))
        if blocked:
            for r in rows:
                r["role"] = "history"
        self.issues["GL-TARIFF"] = (self.issues.get("GL-TARIFF", "") +
            (" 离线仅核所供材料，附件归属和目录完整性须另核。" if self.args.offline else "") +
            (" 公告目录、事件或日期尚待核实，已识别事件仅作历史。" if blocked else "") +
            " 仅覆盖已识别事件，须逐经济体核对原文与附件，不能推断没有其他调整。").strip()
        return dict(mode="offline" if self.args.offline else "public-sample",
                    directories=self.tariff_directories, unscanned=sorted(unscanned),
                    pending=pending, blocked_current=blocked, economies_with_rows=sorted(economies),
                    economies_without_rows=sorted(TARIFF.keys()-economies))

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
            values = {(r["measure"], r.get("effective_at")) if code == "GL-TARIFF"
                      else Decimal(r["value"]) for r in best}
            if len(values) != 1:
                if code == "GL-TARIFF":
                    self.tariff_conflicts.add(period)
                self.issues[code] = f"{period} 同版来源冲突，核实前不采用"
                continue
            row = max(best, key=lambda r: ("electronics_yoy" in r, "released" in r))
            if code == "GL-TWORDERS" and not row.get("released"):
                # Same month and value prove a headline cross-check, not the edition time of a separate table.
                headline = next((x for x in best if x.get("released") and "usd_billions" in x), None)
                if headline:
                    row = dict(row, headline_source=headline["source"], headline_released=headline["released"])
            selected[code].append(row)
        for code, rows in sorted(selected.items()):
            dates = sorted({r["period"] for r in rows}, reverse=True)[:self.args.periods]
            for i, r in enumerate(sorted(rows, key=lambda r: r["period"], reverse=True)):
                if r["period"] not in dates:
                    continue
                role = "current" if not i and r["period"] == latest[code] else "history"
                if code == "GL-TARIFF" and i and r["period"] == latest[code]:
                    role = "input"
                self.rows.append(dict(r, id=f"G{len(self.rows)+1}", role=role))
                if not r.get("released"):
                    self.issues.setdefault(code, "核对版本和实际发布时间，检索时刻不得代填")
            if len(dates) < self.args.periods:
                self.issues[code] = self.issues.get(code, "")+f" 仅取得 {len(dates)} 个期间，核缺口并按实际日期保留"
            if code == "GL-PMI":
                cutoff = self.args.as_of.astimezone(ZoneInfo(ZONES[code])).date()
                if dates[0] < (cutoff.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"):
                    self.issues[code+"/lag"] = "调查月早于上月，核对发布目录及后续原稿是否已解禁"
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
            urls = list(self.explicit.get(group, [default]))
            if group == "scfi" and not self.args.offline and SCFI not in urls:
                urls.insert(0, SCFI)
            if group == "scfi" and self.args.offline and group not in self.explicit and self.args.scfi_snapshot:
                urls = []
            for url in urls:
                self.read(group, url)
            if group == "scfi":
                for path in self.args.scfi_snapshot:
                    self.read(group, SCFI, snapshot=path)
            if group == "bdi" and group not in self.explicit and not self.args.offline and len(
                    {r["period"] for r in self.candidates if r["metric"] == code}) < self.args.periods:
                self.read(group, BDI_MORE)
        for group, (directory, codes, *_) in DIRECTORIES.items():
            if not active & codes:
                continue
            if (group == "pmi" and self.browser and group not in self.explicit
                    and directory not in self.args.files):
                try:
                    with isolated_chrome() as (browser, _):
                        self.pmi_tab = browser.new_page(accept_downloads=True, service_workers="block")
                        self.discover(group)
                except ERRORS as exc:
                    self.fail(directory, exc)
                finally:
                    self.pmi_tab = None
            else:
                self.discover(group)
        self.select()
        review = self.tariff_review() if "GL-TARIFF" in active else {}
        history = {}
        if "GL-SCFI" in active:
            days = sorted(r["period"] for r in self.rows if r["metric"] == "GL-SCFI")
            history = dict(requested=self.args.periods, periods=days, shortfall=self.args.periods - len(days),
                           gaps=[[a, b] for a, b in zip(days, days[1:]) if separated("GL-SCFI", b, a)])
        routes = catalog()
        for code in sorted(active & ACTIONS.keys()):
            matches = [r for r in self.rows if r["metric"] == code]
            if not matches or not any(r["role"] == "current" for r in matches) or len(
                    {r["period"] for r in matches}) < self.args.periods or code == "GL-TARIFF" or (
                    code == "GL-SCFI" and history["gaps"]) or code+"/lag" in self.issues or (
                    code == "GL-TWORDERS" and "electronics_yoy" not in matches[0]) or (
                    code in {"GL-KR10", "GL-KR20"} and "working_days" not in matches[0]):
                task = dict(metrics=[code], **routes[code])
                if code in {"GL-KR10","GL-KR20","GL-KREXPORT","GL-KRCHIP","GL-TWORDERS","GL-INDIA","GL-PMI"}:
                    groups = {g for g, (_, codes, *_) in DIRECTORIES.items() if code in codes}
                    task["release_links"] = [u for u in self.attempts if article(u) in groups]
                    task["options"] = ["--release-list FILE", "--url URL", "--offline --file URL FILE"]
                    task["action"] += (" 目录失败按 search 在原站定位。可将公开原稿链接每行一个传 --release-list，"
                                       "或按实际来源用 --offline --file URL FILE 回读 PDF 或可见原文。")
                if code == "GL-PMI":
                    task["pdf_links"] = [u for u in self.attempts if cn_markets.PRESS.fullmatch(u)]
                self.tasks.append(task)
        liquidity = sorted(self.wanted & gl_liquidity.catalog().keys())
        coverage, comparisons, time_review = {}, {}, []
        if liquidity:
            args = argparse.Namespace(**vars(self.args))
            args.metrics = liquidity
            args.files = {u: p for u, p in self.args.files.items() if gl_liquidity.allowed(u)}
            result = gl_liquidity.collect(args)
            coverage, comparisons = result["coverage"], result["comparisons"]
            time_review = result["time_review"]
            self.rows.extend(result["rows"])
            self.tasks.extend(result["browser_tasks"])
            self.evidence.update(result["evidence"])
            self.issues.update(result["issues"])
            self.attempts.update(result["attempts"])
        missing = sorted(self.wanted-{r["metric"] for r in self.rows if r.get("role", "current") == "current"})
        return dict(candidate_only=True, purpose=self.args.purpose, as_of=self.args.as_of.isoformat(),
                    tariff_review=review, scfi_history=history,
                    research=global_rules.research(self.wanted),
                    liquidity_coverage=coverage, comparisons=comparisons, time_review=time_review,
                    requested=sorted(self.wanted), rows=self.rows, evidence=self.evidence, missing=missing,
                    issues=self.issues, attempts=self.attempts, browser_tasks=self.tasks,
                    needs_web_check=bool(self.tasks or missing or self.issues or self.attempts))


def india_directory(page):
    """The MoSPI press-note list uses a language menu and visible PDF-launch buttons."""
    page.set_default_timeout(12000)
    language = page.get_by_role("button", name="Language", exact=True)
    if language.count() and language.first.is_visible():
        language.first.click()
        page.get_by_role("button", name="English", exact=True).first.click()
    direct = list(directory_links(page, "india"))
    if direct:
        return "\n".join(direct).encode()
    page.get_by_placeholder(re.compile("Search", re.I)).first.fill("Quarterly Estimates")
    rows = page.locator("tbody tr:visible").filter(has_text=re.compile("Quarterly Estimates", re.I))
    rows.first.wait_for()
    out = []
    for row in rows.all()[:6]:
        title = " ".join(row.inner_text().split())
        if not re.search(DIRECTORIES["india"][2], title, re.I):
            continue
        link = row.get_by_role("link", name=re.compile("pdf", re.I)).first
        target = urljoin(INDIA, link.get_attribute("href") or "")
        if article(target) == "india":
            out.append(f'<a href="{html.escape(target)}">{html.escape(title)}</a>')
            continue
        link.click()
        page.get_by_text("This would open the PDF file", exact=False).first.wait_for()
        with page.expect_popup(timeout=20000) as popup:
            page.get_by_role("button", name="OK", exact=True).click()
        tab = popup.value
        try:
            tab.wait_for_url(re.compile(r"^https://(?:www\.)?mospi\.gov\.in/uploads/"), wait_until="commit")
            href = tab.url
            if article(href) == "india":
                out.append(f'<a href="{html.escape(href)}">{html.escape(title)}</a>')
        finally:
            tab.close()
    return "\n".join(out).encode()


def rendered(url):
    """Open only the public directory/article in a new, anonymous browser context."""
    group = next((g for g, d in DIRECTORIES.items() if d[0] == url), None)
    if not group and article(url) not in {"trade", "customs", "taiwan", "pmi"}:
        raise ValueError("unsupported browser URL")
    with isolated_chrome() as (browser, _):
        is_pmi_pdf = article(url) == "pmi"
        page = browser.new_page(accept_downloads=is_pmi_pdf, service_workers="block")
        if is_pmi_pdf:
            return gl_pmi.press(page, url)
        return rendered_directory(page, url, group)


def rendered_directory(page, url, group):
    from playwright.sync_api import Error
    try:
        response = page.goto(url, wait_until="domcontentloaded", timeout=35000)
    except Error as exc:
        raise ValueError(page_error(f"{group or article(url)} navigation", exc)) from exc
    if not response or not response.ok or page.url.rstrip("/") != url.rstrip("/"):
        raise ValueError(f"public article unavailable or redirected (HTTP {response.status if response else '?'})")
    try:
        if group == "pmi":
            return gl_pmi.directory(page)
        if group == "india":
            return india_directory(page)
        if not group:
            code = article(url)
            page.get_by_text(re.compile({"trade": "Registration date", "customs": "수출입|수출은",
                                         "taiwan": "Export Orders"}[code], re.I)).first.wait_for(timeout=12000)
            return page.locator("body").inner_text(timeout=5000).encode()
        page.locator("body").get_by_text(re.compile(DIRECTORIES[group][2], re.I)).first.wait_for(timeout=12000)
        return "\n".join(directory_links(page, group)).encode()
    except Error as exc:
        raise ValueError(page_error(f"{group or article(url)} visible results", exc)) from exc


def arguments(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--catalog", action="store_true")
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--purpose", choices=["general", "personal-education"])
    cli.add_argument("--as-of")
    cli.add_argument("--metrics", nargs="+", choices=sorted(catalog()))
    cli.add_argument("--periods", type=int, default=3)
    cli.add_argument("--allow-quarterly", action="store_true", help="allow common quarter ends for GL-CBASSETS")
    cli.add_argument("--liquidity-times", type=Path, metavar="FILE",
                     help="checked edition timestamps CSV: source,sha256,released")
    cli.add_argument("--file", nargs=2, action="append", default=[], metavar=("URL", "FILE"))
    cli.add_argument("--pmi-pdf", type=Path, action="append", default=[], metavar="FILE",
                     help="official GL-PMI download with original 32-hex filename, repeat for history")
    cli.add_argument("--pmi-dir", type=Path, metavar="DIR",
                     help="retain eligible official PMI PDFs for analysis in an existing evidence directory")
    cli.add_argument("--release-list", type=Path, help="reviewed public permalinks, one URL per line")
    cli.add_argument("--url", action="append", default=[], help="specific release permalink, repeat for history")
    cli.add_argument("--scfi-snapshot", action="append", type=Path, default=[],
                     help="saved official SCFI single-issue HTML table, repeat for previous weeks")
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
    if args.pmi_dir:
        if ("GL-PMI" not in args.metrics or args.purpose != "personal-education"
                or not args.pmi_dir.is_dir() or args.pmi_dir.is_symlink()):
            cli.error("saving PMI releases requires authorized GL-PMI and an existing evidence directory")
        if args.manifest and args.pmi_dir.resolve() != args.manifest.resolve().parent.parent / "evidence":
            cli.error("use the frozen task's evidence directory for PMI releases")
    if args.release_list:
        try:
            with args.release_list.open("rb") as stream:
                data = stream.read(65537)
            releases = [s.strip() for s in data.decode("utf-8-sig").splitlines() if s.strip()]
            if len(data) > 65536 or not 1 <= len(releases) <= 48:
                raise ValueError
            for url in releases:
                # Only the explicitly supported trade and PMI release types.
                url = re.sub(r"#page=[1-9]\d*$", "", url)
                if article(url) not in {"pmi", "customs", "trade", "india", "taiwan"}:
                    raise ValueError
                args.url.append(url)
        except (OSError, ValueError):
            cli.error("expected 1–48 official release links without private parameters")
    for pdf in args.pmi_pdf:
        try:
            args.file.append((gl_pmi.permalink(pdf), str(pdf)))
        except ValueError as exc:
            cli.error(str(exc))
    args.files = dict(args.file)
    if args.scfi_snapshot and ("GL-SCFI" not in args.metrics or args.purpose != "personal-education"):
        cli.error("SCFI snapshots require GL-SCFI and the personal research grant")
    if args.liquidity_times:
        try:
            args.liquidity_times = gl_liquidity.edition_times(args.liquidity_times, args.metrics)
        except (OSError, ValueError, csv.Error):
            cli.error("expected unique checked liquidity editions with source,sha256,released and a timezone")
    urls = args.url+list(args.files)
    if len(set(urls)) != len(args.file)+len(args.url) or args.offline and args.url:
        cli.error("one --file, --pmi-pdf or --url per URL, --url requires online mode")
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
