"""Read CNHFIX republications only. Never contact the benchmark administrator."""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, time, timezone
from hashlib import sha256
from pathlib import Path
from unicodedata import normalize
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from . import cn_markets as markets
    from .policy_tables import csv_rows
else:
    import cn_markets as markets
    from policy_tables import csv_rows


PAGE = "https://www.hkex.com.hk/Services/Trading/Derivatives/Final-Settlement-Prices?sc_lang=en"
HISTORY = "https://mis.taifex.com.tw/futures/"
SPOT_PAGE = "https://china-snapshot.com/indicators/usd-cnh-offshore-yuan"
METRIC = "CN-USDCNH"
SERIES = "CNHFIX"
HK = ZoneInfo("Asia/Hong_Kong")
# Fetch only named public publishers. Other public pages can be checked in a
# browser and imported as plain text, never turned into arbitrary GET targets.
EXCHANGES = {"www.hkex.com.hk", "www.taifex.com.tw", "mis.taifex.com.tw"}


def is_exchange(url):
    return (is_secondary(url) and urlsplit(url).hostname in EXCHANGES
            and "/fxfsp" not in urlsplit(url).path.lower())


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
    """Accept visible horizontal rows, vertical daily tables or individual visible cells."""
    normalized = []
    for original in lines:
        line = " ".join(normalize("NFKC", original).replace("|", " ").split()).lstrip("# ")
        if line and not (line.startswith("---") and not line.strip("-: ")):
            normalized.append(line)
    date_col = {"日期", "Date"}
    rate_col = {"汇率", "匯率", "Rate"}
    for i, heading in enumerate(normalized):
        if not LABEL.fullmatch(heading) or i+2 >= len(normalized):
            continue
        header = normalized[i+1].split()
        if header[0] not in date_col:
            continue
        if len(header) == 2 and header[1] in rate_col:
            yield heading
            for line in normalized[i+2:]:
                if not re.fullmatch(rf"{DAY} (?:{RATE}|N/A|—|-)", line):
                    break
                yield line
            continue
        fields = header[1:]
        j = i+2
        while j < len(normalized) and re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", normalized[j]):
            fields.append(normalized[j])
            j += 1
        if j == len(normalized) or normalized[j].split()[0] not in rate_col:
            continue
        rates = normalized[j].split()[1:]
        j += 1
        while j < len(normalized) and re.fullmatch(rf"{RATE}|N/A|—|-", normalized[j]):
            rates.append(normalized[j])
            j += 1
        if (not fields or len(fields) != len(rates) or len(set(map(day_text, fields))) != len(fields)
                or not all(re.fullmatch(rf"{RATE}|N/A|—|-", x) for x in rates)):
            raise ValueError("ambiguous TMA history columns")
        yield heading
        for date_cell, rate in zip(fields, rates, strict=True):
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


FIXING_FIELDS = "source,sha256,period,value,quoted,published,released"
CLOCKS = ("quoted", "published", "released")


def read_fixing_times(path):
    if not path:
        return {}
    with path.open("rb") as stream:
        data = stream.read(1_000_001)
    if len(data) > 1_000_000:
        raise ValueError("oversized fixing time evidence")
    result = {}
    receipt = sha256(data).hexdigest()
    for item in csv_rows(data):
        if (list(item) != FIXING_FIELDS.split(",") or not is_exchange(item["source"])
                or not re.fullmatch("[0-9a-f]{64}", item["sha256"]) or not re.fullmatch(RATE, item["value"])):
            raise ValueError("invalid TMA time source, digest or value")
        day = markets.check_day(item["period"])
        if day in result:
            raise ValueError("duplicate TMA time evidence")
        clocks = {k: datetime.fromisoformat(item[k]) for k in CLOCKS}
        if any(t.utcoffset() is None for t in clocks.values()):
            raise ValueError("TMA timestamps require offsets")
        result[day] = (item["source"], item["sha256"], item["value"], clocks, receipt)
    if not result:
        raise ValueError("empty TMA time file")
    return result


def check_fixing(row, page, digest, fetched, cutoff, times):
    p = row["period"]
    if p in times:
        source, version, value, stamps, receipt = times[p]
        if (source, version, value) != (page, digest, row["value"]):
            raise ValueError("unmatched TMA time source, version or rate")
        for k, stamp in stamps.items():
            if row.get(k) and datetime.fromisoformat(row[k]) != stamp:
                raise ValueError("time conflicts with original")
            row[k] = stamp.isoformat()
        row.update(missing=[], time_review_sha256=receipt)
    stamps = {k: datetime.fromisoformat(row[k]) for k in CLOCKS if k in row}
    if (p > fetched.astimezone(HK).date().isoformat()
            or "quoted" in stamps and stamps["quoted"].astimezone(HK).date().isoformat() != p
            or any(t.astimezone(HK).date().isoformat() < p or t > fetched for t in stamps.values())
            or list(stamps.values()) != sorted(stamps.values())):
        raise ValueError("inconsistent TMA timestamps or observation after retrieval")
    return not cutoff or (p <= cutoff.astimezone(HK).date().isoformat()
                          and all(t <= cutoff for t in stamps.values()))


def settlements(lines, day, periods, fetched, cutoff):
    """CUS only. A published final settlement attests its last trading day, never today by default."""
    text = " ".join(" ".join(lines).split())
    if not all(x in text for x in ("HKATS Code", "Last Trading Date", "Final Settlement Price", "Publish Date")):
        raise ValueError("missing HKEX settlement headers")
    field = r"(\d{1,2}-(?:\d{1,2}|[A-Za-z]{3})-(?:20)?\d{2})"

    def dt(s):
        for fmt in ("%d-%b-%y", "%d-%m-%y", "%d-%b-%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                continue
        raise ValueError("invalid HKEX date")

    result = {}
    product = (r"USD/CNH\s+Futures?(?:\s*&\s*Options\s*/\s*Mini\s+USD/CNH\s+Futures)?"
               r"\s+CUS(?:\s*/\s*MCS)?\s+")
    for m in re.finditer(product + field + r"\s+(" + RATE + r")\s+" + field, text, re.I):
        last, pub = dt(m[1]), dt(m[3])
        p = last.isoformat()
        if pub < last or last.weekday() > 4 or (p in result and result[p]["value"] != m[2]):
            raise ValueError("inconsistent CUS settlement")
        upper = datetime.combine(pub, time(23, 59, 59), HK)
        if upper > fetched or cutoff and upper > cutoff or day and p > day:
            continue
        result[p] = dict(markets.observation(METRIC, p, SERIES, m[2], "人民币/美元"),
                         role="history", item="CUS", released=upper.isoformat(), time_kind="day", time_source=PAGE,
                         basis="港交所 CUS 最后交易日香港定盘，公布日末上界，仅历史", missing=[])
    if not result or day and day not in result:
        raise ValueError("no eligible dated CUS settlement")
    return [result[p] for p in sorted(result, reverse=True)[:periods]]


def history_rows(lines, day, periods):
    cells = list(history_lines(lines))
    if periods == 1:
        return [parse(cells, day)]
    observations = {}
    for cell in cells:
        if LABEL.fullmatch(cell):
            continue
        field, value = cell.rsplit(" ", 1)
        p = day_text(field)
        if p in observations and observations[p] != value:
            raise ValueError("conflicting TMA history values")
        observations[p] = value
    if day and day not in observations:
        raise ValueError("no matching TMA history date")
    dates = sorted((d for d in observations if not day or d <= day), reverse=True)[:periods]
    rows = [parse(["USD/CNY(HK) Spot Rate", p+" "+observations[p]], p)
            for p in dates if re.fullmatch(RATE, observations[p])]
    if not rows or day and rows[0]["period"] != day:
        raise ValueError("missing TMA fixing for requested day")
    return rows


def collect(directory, purpose, day=None, *, url=None, text=None, retrieved=None, periods=1,
            as_of=None, fixing_times=None, compare_text=None, compare_retrieved=None):
    """Only read exchange republications and explicitly requested supplemental quotes."""
    if purpose != "personal-education":
        raise ValueError("TMA collection requires the personal research grant")
    if not 1 <= periods <= 365 or as_of is not None and as_of.utcoffset() is None:
        raise ValueError("use 1–365 periods and a zoned cutoff")
    times = read_fixing_times(fixing_times)
    if (compare_text or compare_retrieved) and not (text and url == HISTORY and compare_text and compare_retrieved
            and compare_retrieved.utcoffset() is not None and compare_retrieved <= datetime.now(timezone.utc)):
        raise ValueError("use --compare-text and --compare-retrieved with the dedicated history page")
    if text is not None and periods > 1 and url not in (HISTORY, PAGE):
        raise ValueError("multiple periods require the TMA history page")
    if day is not None:
        markets.check_day(day)
    if url is not None and not (is_exchange(url) or is_spot_url(url)):
        raise ValueError("require an HKEX/TAIFEX republication or separate spot input")
    if text is not None:
        if not url or not retrieved or not retrieved.tzinfo or retrieved > datetime.now(timezone.utc):
            raise ValueError("supply the public URL and original retrieval time with offset")
        pages = [url]
    else:
        if retrieved is not None or (url and not is_exchange(url)):
            raise ValueError("only exchange public pages may be fetched")
        pages = [url] if url else [PAGE, HISTORY]
    report = dict(candidate_only=True, purpose=purpose, rows=[], supplements=[], evidence={}, errors={},
                  public_pages={METRIC: pages}, attempts=[], needs_web_check=True)
    for page in pages:
        spot = is_spot_url(page)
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
            history = page == HISTORY and bool(list(history_lines(lines)))
            content = "\n".join(lines).encode()
            digest = sha256(content).hexdigest()
            if history:
                batch = history_rows(lines, day, periods)
            elif page == PAGE and "HKATS Code" in content.decode("utf8"):
                batch = settlements(lines, day, periods, fetched, as_of)
            else:
                batch = [parse(lines, day, spot=spot, secondary=False)]
            if compare_text:
                with compare_text.open("rb") as stream:
                    cmp_raw = stream.read(markets.LIMIT+1)
                if len(cmp_raw) > markets.LIMIT:
                    raise ValueError("oversized comparison text")
                other = parse(cmp_raw.decode("utf-8-sig").splitlines())
                if other["period"] > compare_retrieved.astimezone(HK).date().isoformat():
                    raise ValueError("comparison after retrieval")
                overlap = parse(history_lines(lines), other["period"])
                if overlap["value"] != other["value"]:
                    raise ValueError("TMA market and history disagree")
                report["overlap"] = dict(source=PAGE, period=other["period"], value=other["value"],
                                         retrieved=compare_retrieved.isoformat(), sha256=sha256(cmp_raw).hexdigest())
            if set(times) - {r["period"] for r in batch}:
                raise ValueError("unmatched TMA time period")
            batch = [r for r in batch if check_fixing(r, page, digest, fetched, as_of, times)]
            if not batch or day and batch[0]["period"] != day:
                raise ValueError("TMA observation after cutoff")
        except markets.ERRORS as exc:
            report["attempts"].append(dict(url=page, error=type(exc).__name__ if isinstance(exc,OSError) else str(exc)))
            continue
        artifact = Path(directory) / (key + ".txt")
        try:
            with artifact.open("xb") as stream:
                stream.write(content)
        except OSError as exc:
            report["errors"][key] = str(exc)
            break
        for row in batch:
            row.update(evidence=key, access="free-anonymous", source="secondary", url=page)
        report["evidence"][key] = dict(artifact=str(artifact), sha256=sha256(content).hexdigest(),
                                       url=page, method="GET" if text is None else "manual-text",
                                       retrieved=fetched.isoformat(), processed=datetime.now(timezone.utc).isoformat())
        report["supplements" if spot else "rows"].extend(batch)
        report["needs_web_check"] = (spot or all(r.get("role")=="history" for r in batch)
                                     or any(r["missing"] for r in batch) or len(batch) < periods)
        report["shortfall"] = periods - len(batch)
        if not spot:
            report["time_review"] = [dict(source=page, sha256=digest, period=r["period"], value=r["value"],
                                          **{k:r.get(k, "") for k in CLOCKS}) for r in batch if r["missing"]]
        break
    if not report["rows"]:
        report["errors"].setdefault(METRIC, "未核实香港定盘，普通离岸即期仅供独立补充")
    if report["needs_web_check"]:
        report["guidance"] = ("只从港交所、台湾期交所读取同口径 CNHFIX，禁止访问编制方网站。可用 --url、--text、--retrieved 导入转发原文。"
                              "核实 CNHFIX 报价、公布及实际可得时间。按 time_review 核对 --fixing-times，不能用检索时间或最低延迟推算。")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--purpose", choices=["personal-education"], required=True)
    cli.add_argument("--output-dir", type=Path, required=True)
    cli.add_argument("--as-of", type=datetime.fromisoformat, help="zoned availability cutoff")
    cli.add_argument("--periods", type=int, default=1, help="latest N history columns through --date")
    cli.add_argument("--compare-text", type=Path, help="market page text for overlapping history date")
    cli.add_argument("--compare-retrieved", type=datetime.fromisoformat)
    cli.add_argument("--fixing-times", type=Path, help="reviewed UTC-offset clocks: " + FIXING_FIELDS)
    cli.add_argument("--date", help="exact observation day, YYYY-MM-DD")
    cli.add_argument("--url", help="exchange republication URL, or supplemental spot URL for --text")
    cli.add_argument("--text", type=Path, help="offline UTF-8 visible page text")
    cli.add_argument("--retrieved", type=datetime.fromisoformat, help="original retrieval time with offset")
    args = cli.parse_args()
    try:
        args.output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        cli.error("cannot create the evidence directory")
    if args.output_dir.is_symlink() or not args.output_dir.is_dir():
        cli.error("use an existing output directory")
    try:
        result = collect(args.output_dir, args.purpose, args.date, url=args.url, text=args.text,
                         retrieved=args.retrieved, periods=args.periods, as_of=args.as_of,
                         compare_text=args.compare_text, compare_retrieved=args.compare_retrieved,
                         fixing_times=args.fixing_times)
    except (ValueError, OSError, csv.Error) as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    sys.exit(2 if result["needs_web_check"] else 0)
