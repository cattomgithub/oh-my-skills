"""Read TMA's Hong Kong USD/CNY benchmark and keep ordinary CNH quotes separate."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from unicodedata import normalize
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from . import cn_markets as markets
else:
    import cn_markets as markets


PAGE = "https://benchmark.tma.org.hk/benchmark/marketdata"
HISTORY = "https://benchmark.tma.org.hk/benchmark/history/usd-cny-spot-rate"
SPOT_PAGE = "https://china-snapshot.com/indicators/usd-cnh-offshore-yuan"
METRIC = "CN-USDCNH"
SERIES = "CNHFIX"
HK = ZoneInfo("Asia/Hong_Kong")
# Fetch only named public publishers. Other public pages can be checked in a
# browser and imported as plain text, never turned into arbitrary GET targets.
PUBLISHERS = {"www.hkex.com.hk", "www.hkma.gov.hk", "www.reuters.com", "www.lseg.com",
              "www.aastocks.com", "www.cnfin.com", "www.yicai.com", "www.stcn.com",
              "www.nbd.com.cn", "finance.sina.com.cn", "quote.eastmoney.com",
              "finance.yahoo.com", "www.investing.com", "cn.investing.com"}


def is_primary(url):
    return url in (PAGE, PAGE + "/", HISTORY, HISTORY + "/")


def is_spot_url(url):
    """A generic offshore-yuan quote page cannot attest a benchmark fixing."""
    if not is_secondary(url):
        return False
    u = urlsplit(url)
    path = unquote(u.path).lower().rstrip("/")
    return ((u.hostname in {"www.china-snapshot.com", "china-snapshot.com"}
             and path == "/indicators/usd-cnh-offshore-yuan")
            or (u.hostname in {"www.investing.com", "cn.investing.com"}
                and path in {"/currencies/usd-cnh", "/currencies/usd-cnh-historical-data"})
            or (u.hostname == "finance.yahoo.com" and path in {"/quote/cnh=x", "/quote/cnh=x/history"})
            or (u.hostname == "quote.eastmoney.com" and path == "/forex/usdcnh.html"))


def is_secondary(url):
    """Public citation only. Automatic network access is more restrictive."""
    if not isinstance(url, str) or re.search(r"[\s\\\x00-\x1f\x7f]", url):
        return False
    try:
        u = urlsplit(url)
        host = u.hostname or ""
        path = unquote(u.path)
    except ValueError:
        return False
    return bool(u.scheme == "https" and u.netloc == host and not u.fragment
                and re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,}", host)
                and not host.endswith((".local", ".internal", ".localhost", ".test", ".invalid",
                                       ".example", ".example.org", ".example.com", ".example.net",
                                       ".lan", ".home.arpa", ".tma.org.hk"))
                and host not in {"tma.org.hk", "example.com", "example.org", "example.net"}
                and path.strip("/") and not re.search(r"[\s\\\x00-\x1f%?#;]|//|\.\.", path)
                and not re.search(r"(?:login|oauth|auth/|password|token|session|api[-_]?key|subscribe|paywall|sign-?in)",
                                  path, re.I)
                and (not u.query or re.fullmatch(r"(?:sc_lang|lang)=[A-Za-z-]{2,8}|id=\d+|date=\d{4}-\d\d-\d\d",
                                                u.query)))


LABEL = re.compile(r"(?:\bCNHFIX\b=?|(?:Spot )?USD\s*/\s*CNY\s*\(HK\)\s*(?:Spot Rate|Fixing)"
                   r"|美元[兑兌]人民[币幣]\(香港\)(?:即期[匯汇]率|定[盘盤][價价]))", re.I)
ATTRIBUTION = re.compile(r"\bTMA\b(?:['’]s)?|Treasury Markets Association|(?:香港)?[財财][資资]市[場场]公[會会]的?", re.I)
DAY = r"(?:\d{4}-\d\d-\d\d|\d{1,2}/\d{1,2}/\d{4}|\d{4}年\d{1,2}月\d{1,2}日|\d{1,2}[- ](?:[A-Za-z]{3,9})[- ]\d{4})"
RATE = r"[1-9]\d?\.\d{4}"
# Only accept explicit timezone-aware timestamps beside this observation.
STAMP = re.compile(r"\b(quoted|published|released)\s*[:=]\s*"
                   r"(\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d))\b", re.I)


def day_text(value):
    if re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        return markets.check_day(value)
    value = value.replace("-", " ")
    for fmt in ("%d/%m/%Y", "%Y年%m月%d日", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError("unrecognized benchmark date")


def history_lines(lines):
    """Transpose only the named USD/CNY(HK) history table, preserving every column."""
    normalized = [" ".join(normalize("NFKC", s).split()) for s in lines if s.strip()]
    for heading, dates, values in zip(normalized, normalized[1:], normalized[2:]):
        if not LABEL.fullmatch(heading):
            continue
        # The Chinese site uses a generic interest-rate row label even here.
        # Match both the full heading and the dedicated URL before trusting it.
        d, v = dates.split(), values.split()
        if d[0] not in {"日期", "Date"} or v[0] not in {"同业拆息", "同業拆息", "汇率", "匯率", "Rate"}:
            continue
        if (len(d) < 2 or len(d) != len(v) or len(set(d)) != len(d)
                or not all(re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", x) for x in d[1:])
                or not all(re.fullmatch(rf"{RATE}|N/A|—|-", x) for x in v[1:])):
            raise ValueError("ambiguous TMA history columns")
        yield heading
        for date_cell, rate in zip(d[1:], v[1:]):
            yield f"{date_cell} {rate}"


def parse(lines, day=None, *, spot=False, secondary=False):
    """Read labeled observations or an explicit two-column dated table."""
    rows = {}
    table = False
    spot_basis = "普通离岸即期，核实报价时点"
    for original in lines:
        original = " ".join(normalize("NFKC", original).replace("|", " ").split())
        line = original
        if not line:
            continue
        if spot:
            # This named page reproduces Yahoo Finance quotes, not the TMA fixing.
            if line == "Period US dollar against the offshore yuan traded in Hong Kong, CNH per USD":
                table = True
                continue
            if table and (match := re.fullmatch(rf"(\d{{4}}-\d\d-\d\d) ({RATE}) CNH per USD", line)):
                spot_basis = "公开日表，普通离岸即期，核实报价时点"
            else:
                table = False
                match = re.fullmatch(rf"USD/CNH(?: Spot)? ({DAY}) ({RATE})", STAMP.sub("", line).strip(), re.I)
        else:
            label = LABEL.search(line)
            if label and (not secondary or ATTRIBUTION.search(line) or "CNHFIX" in line.upper()):
                line = ATTRIBUTION.sub("", LABEL.sub("", line)).strip(" ,:'’的")
                if line.lower() in {"", "date", "日期", "date rate"}:
                    table = True
                    continue
                table = False
            elif label or not table:
                table = False
                continue
            elif line.lower() in {"date rate", "日期 匯率", "日期 汇率"}:
                continue
            line = " ".join(STAMP.sub("", line).split())
            match = re.fullmatch(rf"({DAY})[\s,:=]+({RATE}|N/A|—|-)", line, re.I)
            if not match:
                table = False
        if not match:
            continue
        period = day_text(match[1])
        if day and day != period:
            continue
        stamps = STAMP.findall(original)
        times = {key.lower(): datetime.fromisoformat(value) for key, value in stamps}
        if len(stamps) != len(times):
            raise ValueError("duplicate benchmark timestamps")
        if period in rows and rows[period] != (match[2], times):
            raise ValueError("conflicting rows for the same day")
        rows[period] = match[2], times
    if not rows:
        raise ValueError("no matching dated USD/CNH quote" if spot else "no matching dated TMA fixing")
    period = max(rows)
    value, times = rows[period]
    if not re.fullmatch(RATE, value):
        raise ValueError("no published rate on the observation date")
    slots = ("quoted", "published", "released")
    stamps = [times[k] for k in slots if k in times]
    if (stamps != sorted(stamps)
            or any(t.astimezone(HK).date().isoformat() < period for t in stamps)
            or ("quoted" in times and times["quoted"].astimezone(HK).date().isoformat() != period)):
        raise ValueError("inconsistent benchmark timestamps")
    basis = spot_basis if spot else "TMA USD/CNY(HK) Spot Rate"
    row = markets.observation(METRIC, period, "CNH-SPOT" if spot else SERIES, value, "人民币/美元")
    row.update(basis=basis, **{k: v.isoformat() for k, v in times.items()},
               missing=[k for k in slots if k not in times])
    if spot:
        row["role"] = "input"
    return row


def collect(directory, purpose, day=None, *, url=None, text=None, retrieved=None):
    """Prefer TMA, then a supplied public republication, then a separate spot input."""
    if purpose != "personal-education":
        raise ValueError("TMA collection requires the personal research grant")
    if day is not None:
        markets.check_day(day)
    if url is not None and not (is_primary(url) or is_secondary(url)):
        raise ValueError("expected a public TMA or named market page")
    if text is not None:
        if not url or not retrieved or not retrieved.tzinfo or retrieved > datetime.now(timezone.utc):
            raise ValueError("supply the public URL and original retrieval time with offset")
        pages = [url]
    else:
        if retrieved is not None or (url and not is_primary(url) and not is_spot_url(url)
                                     and urlsplit(url).hostname not in PUBLISHERS):
            raise ValueError("use --url, --text and --retrieved together for other public pages")
        pages = [PAGE]
        if day or url in (HISTORY, HISTORY + "/"):
            pages.append(HISTORY)
        if url and not is_primary(url) and url != SPOT_PAGE:
            pages.append(url)
        pages.append(SPOT_PAGE)
    report = dict(candidate_only=True, purpose=purpose, rows=[], supplements=[], evidence={}, errors={},
                  public_pages={METRIC: pages}, attempts=[], needs_web_check=True)
    for page in pages:
        primary, spot = is_primary(page), is_spot_url(page)
        key = "CNH-SPOT" if spot else METRIC
        try:
            if text is None:
                # Use the same inert HTML reader as other Chinese public releases.
                if __package__:
                    from .cn_sources import Release
                else:
                    from cn_sources import Release
                raw = markets.fetch(page)
                fetched = datetime.now(timezone.utc)
                lines = Release(raw).lines
            else:
                with Path(text).open("rb") as stream:
                    raw = stream.read(markets.LIMIT + 1)
                if len(raw) > markets.LIMIT or b"\0" in raw:
                    raise ValueError("expected UTF-8 public page text")
                lines = raw.decode("utf-8-sig").splitlines()
                fetched = retrieved
            history = page.rstrip("/") == HISTORY
            row = parse(history_lines(lines) if history else lines, day, spot=spot, secondary=not primary)
            if (row["period"] > fetched.astimezone(HK).date().isoformat()
                    or any(datetime.fromisoformat(row[k]) > fetched for k in ("quoted", "published", "released") if k in row)):
                raise ValueError("observation after retrieval")
        except markets.ERRORS as exc:
            report["attempts"].append(dict(url=page, error=str(exc)))
            continue
        artifact = Path(directory) / (key + ".txt")
        content = "\n".join(lines).encode()
        try:
            with artifact.open("xb") as stream:
                stream.write(content)
        except OSError as exc:
            report["errors"][key] = str(exc)
            break
        row.update(evidence=key, access="personal-authorized" if primary else "free-anonymous",
                   source="public" if primary else "secondary", url=page)
        if primary and row["period"] >= "2024-06-01":
            row["minimum_delay_hours"] = 24
        report["evidence"][key] = dict(artifact=str(artifact), sha256=sha256(content).hexdigest(),
                                       url=page, method="GET" if text is None else "manual-text",
                                       retrieved=fetched.isoformat(), processed=datetime.now(timezone.utc).isoformat())
        report["supplements" if spot else "rows"].append(row)
        report["needs_web_check"] = spot or bool(row["missing"])
        break
    if not report["rows"]:
        report["errors"].setdefault(METRIC, "未核实香港定盘，普通离岸即期仅供独立补充")
    if report["needs_web_check"]:
        report["guidance"] = ("先按中国研究流程在浏览器核对 TMA 官网和历史表，可用 --url、--text、--retrieved 导入原文。"
                              "核实 CNHFIX 报价、公布及实际可得时间，不能用检索时间或最低延迟推算。")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--purpose", choices=["personal-education"], required=True)
    cli.add_argument("--output-dir", type=Path, required=True)
    cli.add_argument("--date", help="exact observation day, YYYY-MM-DD")
    cli.add_argument("--url", help="public republication to try after TMA, or original URL for --text")
    cli.add_argument("--text", type=Path, help="offline UTF-8 visible page text")
    cli.add_argument("--retrieved", type=datetime.fromisoformat, help="original retrieval time with offset")
    args = cli.parse_args()
    if not args.output_dir.is_dir():
        cli.error("use an existing output directory")
    try:
        result = collect(args.output_dir, args.purpose, args.date, url=args.url, text=args.text,
                         retrieved=args.retrieved)
    except ValueError as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    sys.exit(2 if result["needs_web_check"] else 0)
