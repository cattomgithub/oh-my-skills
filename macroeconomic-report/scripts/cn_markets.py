"""Authorized personal study only. Read named public China market data and PMI releases."""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

if __package__:
    from .policy_tables import Tables, number
else:
    from policy_tables import Tables, number


CFETS = "https://www.chinamoney.com.cn"
DATA = CFETS + "/r/cms/www/chinamoney/data/"
REPO = "/english/mdtrptdbl/?tabNum=2"
# Public page, embedded daily snapshot, date field, series discriminator and value.
FEEDS = {
    "CN-DR007": (REPO, "currency/pr-dly-bltn-interbank-mark", "lastDate",
                 "instrmntCd", "DR007", "wghtdAvgRepoRate"),
    "CN-R007": (REPO, "currency/pr-dly-bltn-mark", "lastDate",
                "instrmntCd", "R007", "wghtdAvgRepoRate"),
    "CN-SHIBOR": ("/chinese/bkshibor/", "shibor/shibor", "showDateCN", "termCode", "3M", "shibor"),
    "CN-FIX": ("/chinese/bkccpr/", "fx/ccpr", "lastDate", "vrtEName", "USD/CNY", "price"),
    "CN-CFETS": ("/chinese/bkrmbidx/", "fx/rmb-idx", "date", "indexType", "3", "indexRateStr"),
    "CN-USDCNY": ("/english/mdtqapspt/", "fx/rfx-sp-iday-chrt", "lastDate",
                  None, "USD/CNY 16:30", "closeSpotPrice"),
}
BOND = "https://yield.chinabond.com.cn/cbweb-mn/"
CURVES = {
    "中债国债收益率曲线(到期)": ("2c9081e50a2f9606010a3068cae70001",
                         {y: f"CN-CGB{y}" for y in (1, 2, 3, 5, 10, 30)}),
    "中债中短期票据收益率曲线(AAA)(到期)": ("2c9081880fa9d507010fb8505b393fe7", {3: "CN-MTN3"}),
    "中债商业银行同业存单收益率曲线(AAA)(到期)": ("8308218D1D030E0DE0540010E03EE6DA", {1: "CN-NCD"}),
}
PMI_HOME = "https://www.spglobal.com/market-intelligence/en/solutions/products/pmi"
PRESS = re.compile(r"https://(?:www\.)?pmi\.spglobal\.com/Public/Home/PressRelease/[0-9A-Fa-f]{32}")
SECTORS = {"manufacturing": ("CN-PRIVMFG", "制造业"), "services": ("CN-PRIVSVC", "服务业")}
LIMIT = 12_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("redirect, check the public page without signing in")


def fetch(url, post=False):
    request = Request(url, data=b"" if post else None)
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        raw = response.read(LIMIT + 1)
        if response.status != 200 or not 0 < len(raw) <= LIMIT:
            raise ValueError("unexpected response status or size")
        return raw


def check_day(day):
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError("expected YYYY-MM-DD")
    return day


def observation(metric, period, series, value, unit="%"):
    if not re.fullmatch(r"-?[0-9]{1,5}(?:\.[0-9]{1,12})?", str(value)):
        raise ValueError("missing or invalid numeric field")
    if unit != "%" and number(value) <= 0:
        raise ValueError("nonpositive index or exchange rate")
    return dict(metric=metric, period=period, series=series, value=str(value), unit=unit)


def cfets(metric, payload, day=None):
    _, _, date_key, discriminator, series, field = FEEDS[metric]
    if str(payload["head"]["rep_code"]) != "200":
        raise ValueError("CFETS feed unavailable")
    data = payload["data"]
    period, _, clock = data[date_key].partition(" ")
    check_day(period)
    if day and period != day:
        raise ValueError(f"snapshot is for {period}, check the published history")
    unit = "%"
    if discriminator:
        row, = [r for r in payload["records"] if r[discriminator] == series]
        if metric == "CN-CFETS":
            if (row["indexTypeCn"] != "CFETS人民币汇率指数"
                    or number(row[field]) != number(data["vo"]["cfetsIndexRate"])):
                raise ValueError("CFETS basket or value mismatch")
            unit = "点"
        elif metric == "CN-FIX":
            unit = "人民币/美元"
    else:
        # The live chart also contains an intraday price. Its close before 16:30
        # or during the following calendar day's night session is ambiguous.
        if not clock or datetime.strptime(clock, "%H:%M").time() < time(16, 30):
            raise ValueError("no unambiguous 16:30 close for this date")
        row, unit, clock = data, "人民币/美元", "16:30"
    result = observation(metric, period, series, row[field], unit)
    result["field"] = field
    if clock:
        result["quoted"] = datetime.strptime(f"{period} {clock}", "%Y-%m-%d %H:%M").isoformat() + "+08:00"
    return result


def curve_url(day):
    ids = ",".join(code for code, _ in CURVES.values())
    return (f"{BOND}yc/ycDetail?ycDefIds={ids}&&zblx=txy&&workTime={day or ''}"
            "&&dxbj=&&qxlx=&&yqqxN=&&yqqxK=&&wrjxCBFlag=0&&locale=zh_CN")


def chinabond(raw, day=None):
    # The anonymous form returns label/table pairs and repeats its actual work
    # date in the standard-tenor download links. Never supply a missing date.
    dates = set(re.findall(rb"[?&]workTime=(\d{4}-\d\d-\d\d)(?:&|\")", raw))
    if len(dates) != 1:
        raise ValueError("missing or mixed ChinaBond valuation dates")
    period = check_day(dates.pop().decode())
    if day and period != day:
        raise ValueError("wrong ChinaBond valuation date")
    tables = Tables(raw).tables
    curves = {}
    for title, table in zip(tables, tables[1:]):
        labels = [v for row in title for v in row if v in CURVES]
        if not labels:
            continue
        label, = labels
        if label in curves or not table or table[0] != ["标准期限", "收益率(%)"]:
            raise ValueError("duplicate or malformed ChinaBond curve")
        curves[label] = table[1:]
    rows, missing = [], {}
    for name, (_, tenors) in CURVES.items():
        for years, metric in tenors.items():
            values = [r[1] for r in curves.get(name, []) if len(r) == 2 and r[0] == f"{years}.0y"]
            try:
                if len(values) != 1:
                    raise ValueError("missing or duplicate curve point")
                rows.append(observation(metric, period, f"{name} {years}Y", values[0]))
            except ValueError as exc:
                missing[metric] = str(exc)
    if not rows:
        raise ValueError("no standard maturity points for requested curves")
    return rows, missing, dict(period=period, curves=curves)


def survey_month(header, title):
    # A headline can mention a much earlier month ("fastest since May 2023").
    # Match an explicit month, checking the next-month publication when given.
    pattern = (r"(January|February|March|April|May|June|July|August|September|October|"
               r"November|December) (20\d\d)|(?:20\d\d)\s*年\s*\d{1,2}\s*月")

    def months(text):
        for hit in re.finditer(pattern, text, re.I):
            if hit[1]:
                yield datetime.strptime(hit[0].title(), "%B %Y").date()
            else:
                year, m = map(int, re.findall(r"\d+", hit[0]))
                yield date(year, m, 1)

    publication = next(months(header), None) if re.search(r"Embargoed until|最早发布时间", header, re.I) else None
    for candidate in months(title):
        if not publication or candidate == (publication - timedelta(days=1)).replace(day=1):
            return candidate
    raise ValueError("no matching survey month in PMI heading")


def parse_pmi(sector, text, month=None):
    """Only parse an explicit headline. Do not take a previous value or composite PMI."""
    metric, cn = SECTORS[sector]
    body = " ".join(text.replace("®", "").split())
    heading = re.search(r"(RatingDog|Caixin|财新|S&P Global)\s*(?:China (?:General )?("
                        r"Manufacturing|Services)|中国(?:通用)?(制造业|服务业))\s*PMI\b", body[:650], re.I)
    if not heading or (heading[2] or "").lower() != sector and heading[3] != cn:
        raise ValueError("missing or mismatched China PMI release title")
    if not re.search(r"S&P Global|标普全球", body, re.I):
        raise ValueError("check PMI publisher")
    if not re.search(r"News Release|新闻稿", body[:650], re.I):
        raise ValueError("expected a public news release")
    # Restrict the period to the heading, after the embargo date.
    article = body[heading.end():]
    survey = survey_month(body[:heading.start()], article[:320])
    period = survey.isoformat()[:7]
    if month and month != period:
        raise ValueError("wrong PMI survey month")
    article = re.split(r"Composite (?:PMI|Output)|综合(?:产出|PMI)", article[:6000],
                       maxsplit=1, flags=re.I)[0]
    # Deliberately narrow, since layout changes and interleaved chart text can
    # move a prior value, neutral threshold or another index beside the heading.
    labels = (rf"China (?:General )?{sector} (?:PMI|Business Activity Index)|"
              rf"中国(?:通用)?{cn}\s*(?:PMI|经营活动指数)")
    english_month = survey.strftime("%B")
    patterns = [
        rf"(?:{labels})\s*(?:registered|stood at|posted at|came in at|rose to|fell to|录得|为|回升至|下降至)\s*"
        rf"(\d{{1,2}}\.\d)(?!\d)(?! in (?!{english_month}\b)[a-z]+\b)",
    ]
    if sector == "services":
        patterns.extend([
            r"China (?:General )?Services Business Activity Index posted (?:further )?"
            r"(?:above|below) the 50\.0 (?:neutral|no-change) mark in "
            + english_month + r" at (\d{1,2}\.\d)(?!\d)",
            r"China (?:General )?Services Business Activity Index [^.]{1,45}50\.0 [^.]{1,200}\. "
            r"At (\d{1,2}\.\d), (?:up|down) from",
            r"中国(?:通用)?服务业经营活动指数.{0,90}?当月标题指数从.{1,45}?(?:升至|降至)\s*(\d{1,2}\.\d)(?!\d)",
        ])
    else:
        patterns.append(rf"采购经理人指数[（(]PMI[）)]\s*(?:在\s*0?{survey.month}\s*月份?\s*)?"
                        r"录得\s*(\d{1,2}\.\d)(?!\d)")
    hits = {m[1] for p in patterns for m in re.finditer(p, article, re.I)}
    if len(hits) != 1:
        raise ValueError("check headline manually: ambiguous or absent PMI reading")
    return observation(metric, period, heading[0], hits.pop(), "点")


def pdf_text(raw):
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("optional pypdf unavailable, review the public PDF and pass its text") from exc
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 12:
            raise ValueError("unexpected PMI release format")
        return "\n".join(page.extract_text() for page in reader.pages)
    except Exception as exc:
        raise ValueError("cannot read PMI PDF, check original") from exc


def collect(source, directory, purpose, day=None, month=None, releases=None):
    if purpose != "personal-education" or source not in {"all", "chinabond", "cfets", "pmi"}:
        raise ValueError("only named sources for authorized personal study")
    if day:
        check_day(day)
    if month:
        check_day(month + "-01")
    report = dict(candidate_only=True, purpose=purpose, access="personal-authorized",
                  rows=[], public_pages={}, errors={}, evidence={})

    def save(key, raw, ext, url, method):
        path = directory / (key + ext)
        with path.open("xb") as out:
            out.write(raw)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        report["evidence"][key] = dict(artifact=str(path), sha256=sha256(raw).hexdigest(),
                                       url=url, method=method, processed=now,
                                       retrieved=None if method == "manual-text" else now)

    errors = (HTTPException, OSError, ValueError, ArithmeticError, TypeError, LookupError, AttributeError)
    if source in {"all", "cfets"}:
        for metric, (page, path, *_) in FEEDS.items():
            report["public_pages"][metric] = CFETS + page
            url = DATA + path + ".json"
            try:
                raw = fetch(url)
                row = cfets(metric, json.loads(raw), day)
                save(metric, raw, ".json", url, "GET")
                report["rows"].append(dict(row, evidence=metric))
            except errors as exc:
                report["errors"][metric] = str(exc)
    if source in {"all", "chinabond"}:
        report["public_pages"]["chinabond"] = BOND + "yield_main?locale=zh_CN"
        url = curve_url(day)
        try:
            rows, missing, tables = chinabond(fetch(url, post=True), day)
            # Preserve the published cells as inert JSON, never replay the HTML.
            save("chinabond", json.dumps(tables, ensure_ascii=False).encode(), ".json", url, "POST")
            report["rows"].extend(dict(row, evidence="chinabond") for row in rows)
            report["errors"].update(missing)
        except errors as exc:
            report["errors"]["chinabond"] = str(exc)
    if source in {"all", "pmi"}:
        for sector, (metric, _) in SECTORS.items():
            report["public_pages"][metric] = PMI_HOME
            url, path = (releases or {}).get(sector, (None, None))
            try:
                if not url or not PRESS.fullmatch(url):
                    raise ValueError(f"locate the public China {sector} release and supply --{sector}-url")
                report["public_pages"][metric] = url
                if path:
                    with path.open("rb") as stream:
                        raw = stream.read(LIMIT + 1)
                    if len(raw) > LIMIT or b"\x00" in raw:
                        raise ValueError("expected plain public release text")
                    body = raw.decode("utf-8-sig")
                    row = parse_pmi(sector, body, month)
                    save(metric, raw, ".txt", url, "manual-text")
                else:
                    raw = fetch(url)
                    if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-2048:]:
                        raise ValueError("expected complete public release PDF")
                    save(metric, raw, ".pdf", url, "GET")
                    row = parse_pmi(sector, pdf_text(raw), month)
                report["rows"].append(dict(row, evidence=metric))
            except errors as exc:
                report["errors"][metric] = str(exc)
    report["needs_web_check"] = bool(report["errors"])
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--purpose", required=True, choices=["personal-education"])
    cli.add_argument("--source", required=True, choices=["cfets", "chinabond", "pmi", "all"])
    cli.add_argument("--output-dir", required=True, type=Path)
    cli.add_argument("--date", help="ChinaBond valuation day and exact CFETS snapshot date, YYYY-MM-DD")
    cli.add_argument("--month", help="PMI survey month, YYYY-MM")
    for group in SECTORS:
        cli.add_argument(f"--{group}-url", help="S&P Global public China PMI release PDF permalink")
        cli.add_argument(f"--{group}-text", type=Path, help="UTF-8 release text from that PDF, instead of network")
    args = cli.parse_args()
    if not args.output_dir.is_dir():
        cli.error("use an existing temporary directory")
    pairs = {k: (getattr(args, k + "_url"), getattr(args, k + "_text")) for k in SECTORS}
    if any((url and not PRESS.fullmatch(url)) or (path and not url) for url, path in pairs.values()):
        cli.error("use an official S&P Global PressRelease PDF URL for each text file")
    if (args.source == "pmi" and args.date or args.source in {"cfets", "chinabond"}
            and (args.month or any(url for url, _ in pairs.values()))):
        cli.error("use --date for markets and --month or release options for PMI")
    try:
        result = collect(args.source, args.output_dir, args.purpose, args.date, args.month, pairs)
    except ValueError as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    sys.exit(2 if result["needs_web_check"] else 0)
