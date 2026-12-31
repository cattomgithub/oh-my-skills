"""Read SAFE fixings, authorized China market snapshots and public PMI releases."""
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
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

if __package__:
    from .policy_tables import Tables, number
else:
    from policy_tables import Tables, number


SAFE_URL = "https://www.safe.gov.cn/AppStructured/hlw/RMBQuery.do"
CFETS = "https://www.chinamoney.com.cn"
DATA = CFETS + "/r/cms/www/chinamoney/data/"
REPO = "/english/mdtrptdbl/?tabNum=2"
# Public page, embedded daily snapshot, date field, series discriminator and value.
FEEDS = {
    "CN-DR007": (REPO, "currency/pr-dly-bltn-interbank-mark", "lastDate",
                 "instrmntCd", "DR007", "wghtdAvgRepoRate"),
    "CN-R007": (REPO, "currency/pr-dly-bltn-mark", "lastDate",
                "instrmntCd", "R007", "wghtdAvgRepoRate"),
    "CN-FIX": ("/chinese/bkccpr/", "fx/ccpr", "lastDate", "vrtEName", "USD/CNY", "price"),
    "CN-CFETS": ("/chinese/bkrmbidx/", "fx/rmb-idx", "date", "indexType", "3", "indexRateStr"),
    "CN-USDCNY": ("/english/mdtqapspt/", "fx/rfx-sp-iday-chrt", "lastDate",
                  None, "USD/CNY 16:30", "closeSpotPrice"),
}
BOND = "https://yield.chinabond.com.cn/cbweb-mn/"
BOND_PUBLIC = "https://yield.chinabond.com.cn/cbweb-cbrc-web/cbrc/showCbrc"
MOF_CURVE = "https://yield.chinabond.com.cn/cbweb-czb-web/czb/czbIndex"
GOV_CURVE_ID = "2c9081e50a2f9606010a3068cae70001"
CURVES = {
    "中债国债收益率曲线(到期)": (GOV_CURVE_ID,
                         {y: f"CN-CGB{y}" for y in (1, 2, 3, 5, 10, 30)}),
    "中债中短期票据收益率曲线(AAA)(到期)": ("2c9081880fa9d507010fb8505b393fe7", {3: "CN-MTN3"}),
    "中债商业银行同业存单收益率曲线(AAA)(到期)": ("8308218D1D030E0DE0540010E03EE6DA", {1: "CN-NCD"}),
}
BOND_METRICS = {metric for _, terms in CURVES.values() for metric in terms.values()}
# The public AAA bank curve includes both NCDs and other bonds, never pure NCDs.
PUBLIC_BOND_METRICS = BOND_METRICS - {"CN-CGB2", "CN-NCD"}
PMI_HOME = "https://www.spglobal.com/market-intelligence/en/solutions/products/pmi"
PRESS = re.compile(r"https://(?:www\.)?pmi\.spglobal\.com/Public/Home/PressRelease/[0-9A-Fa-f]{32}")
SECTORS = {"manufacturing": ("CN-PRIVMFG", "制造业"), "services": ("CN-PRIVSVC", "服务业")}
LIMIT = 12_000_000
ERRORS = (HTTPException, OSError, ValueError, ArithmeticError, TypeError, LookupError, AttributeError)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("redirect, check the public page without signing in")


def fetch(url, post=False):
    body = urlencode(post).encode() if isinstance(post, dict) else b"" if post else None
    request = Request(url, data=body)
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


def safe_fix(raw, day=None):
    """The SAFE daily table quotes CNY per 100 USD. CFETS already quotes per USD."""
    table, = [t for t in Tables(raw).tables if t and t[0][:1] == ["日期"] and "美元" in t[0]]
    header = table[0]
    if header.count("美元") != 1:
        raise ValueError("ambiguous USD column")
    dated = [r for r in table[1:] if r and re.fullmatch(r"\d{4}-\d\d-\d\d", r[0])]
    if not dated:
        raise ValueError("missing SAFE observation dates")
    # Do not fall back to an older day if the latest fixing is missing or invalid.
    period = check_day(day or max(r[0] for r in dated))
    matches = [r for r in dated if r[0] == period]
    if len(matches) != 1:
        raise ValueError(f"missing or duplicate SAFE fixing for {period}")
    row = matches[0]
    if len(row) != len(header):
        raise ValueError("incomplete SAFE fixing row")
    value = row[header.index("美元")]
    if not re.fullmatch(r"\d{1,5}(?:\.\d{1,10})?", value):
        raise ValueError("invalid SAFE fixing")
    result = observation("CN-FIX", period, "USD/CNY", format(number(value).scaleb(-2), "f"), "人民币/美元")
    return dict(result, original_value=value, original_unit="人民币/100美元", divisor=100)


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
        # Reject the ambiguous curve only. A broken MTN table must not discard a
        # fully verified NCD table from the same valuation day.
        for label in labels:
            if len(labels) != 1 or label in curves or not table or table[0] != ["标准期限", "收益率(%)"]:
                curves[label] = []
            else:
                curves[label] = table[1:]
    return bond_points(dict(period=period, curves=curves))


def bond_points(tables):
    """Replay the inert labeled standard-tenor tables without evaluating any HTML."""
    period, curves = check_day(tables["period"]), tables["curves"]
    if not isinstance(curves, dict) or curves.keys() - CURVES.keys():
        raise ValueError("unknown ChinaBond table")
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


def public_bond_url(day=None):
    if not day:
        return BOND_PUBLIC
    return BOND_PUBLIC.rsplit("/", 1)[0] + "/queryGjqxInfo?&workTime=" + check_day(day) + "&locale=zh_CN"


def public_bonds(raw, day=None):
    """Only government and AAA CP/notes have matching curves on the public table."""
    table, = [t for t in Tables(raw).tables if t and t[0] and
              re.fullmatch(r"\d{4}-\d\d-\d\d\(%\)", t[0][0])]
    period = check_day(table[0][0][:10])
    if day and period != day:
        raise ValueError("wrong public ChinaBond valuation date")
    header = table[0]
    rows = []
    for labels, tenors in [
        (("中债国债收益率曲线", "ChinaBond Government Bond Yield Curve"),
         {y: f"CN-CGB{y}" for y in (1, 3, 5, 10, 30)}),
        (("中债中短期票据收益率曲线(AAA)", "ChinaBond CP&Note Yield Curve (AAA)"), {3: "CN-MTN3"}),
    ]:
        matches = [r for r in table[1:] if r and r[0] in labels]
        if len(matches) != 1 or len(matches[0]) != len(header):
            continue
        for year, metric in tenors.items():
            term = f"{year}年"
            if header.count(term) != 1:
                continue
            try:
                rows.append(observation(metric, period, f"{labels[0]} {year}Y",
                                        matches[0][header.index(term)]))
            except ValueError:
                continue  # One missing tenor does not void the remainder of the table.
    if not rows:
        raise ValueError("missing public ChinaBond tenors")
    return rows


def mof_curve_url(day=None):
    base = MOF_CURVE.rsplit("/", 1)[0]
    if day:
        return base + "/czbQueryXy?zblx=xy&workTime=" + check_day(day) + "&qxmc=1"
    return base + "/czbChartIndex"


def mof_cgb2(raw, day=None):
    # The Ministry's chart includes the date. Keep the quoted precision of the JSON literals.
    curve = json.loads(raw, parse_float=str)
    if isinstance(curve, list):
        curve, = curve
    period = check_day(curve["worktime"])
    if day and period != day:
        raise ValueError("wrong Ministry of Finance valuation date")
    if (curve["ycDefId"] != GOV_CURVE_ID or
            curve["ycDefName"] not in {"中债国债收益率曲线", "财政部-中国国债收益率曲线"}):
        raise ValueError("expected Ministry of Finance government curve")
    value, = [point[1] for point in curve["seriesData"]
              if isinstance(point, list) and len(point) == 2 and number(point[0]) == 2]
    return observation("CN-CGB2", period, "财政部-中国国债收益率曲线 2Y", value)


MONTH_NAME = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
SURVEY = re.compile(rf"\b({MONTH_NAME}) (20\d\d)\b|(20\d\d)\s*年\s*(\d{{1,2}})\s*月", re.I)
EMBARGO = re.compile(
    rf"Embargoed until\s+[^.]{{0,100}}?(\d{{1,2}} {MONTH_NAME} 20\d\d)"
    rf"(?:\s*/\s*\d{{2}}:?\d{{2}}\s+UTC\s+(\d{{1,2}} {MONTH_NAME} 20\d\d))?"
    r"|最早发布时间[：:\s]*(20\d\d)\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", re.I)


def pmi_dates(body, heading):
    """Require a named survey independently of the embargo, in either PDF reading order."""
    header = body[:1200]
    notices = list(EMBARGO.finditer(header))
    if len(notices) != len(re.findall(r"Embargoed until|最早发布时间", header, re.I)):
        raise ValueError("unrecognized PMI embargo date")
    releases, stamps = set(), set()
    for hit in notices:
        if hit[1]:
            releases.update(datetime.strptime(v, "%d %B %Y").date() for v in hit.groups()[:2] if v)
        else:
            releases.add(date(*map(int, hit.groups()[2:])))
        for clock, when in re.findall(rf"\b(\d{{2}}:?\d{{2}})\s+UTC\s+(\d{{1,2}} {MONTH_NAME} 20\d\d)",
                                      hit[0], re.I):
            stamp = datetime.strptime(when + " " + clock.replace(":", ""), "%d %B %Y %H%M")
            stamps.add(stamp.replace(tzinfo=timezone.utc).isoformat())
    if len(stamps) > 1:
        raise ValueError("conflicting UTC embargo times")
    if len(releases) > 1:
        raise ValueError("conflicting PMI embargo dates")
    expected = None
    if releases:
        expected = (releases.pop().replace(day=1) - timedelta(days=1)).replace(day=1)
    # Do not take a date from the embargo, fieldwork interval or historical comparison.
    title = EMBARGO.sub(" ", body[heading.end():heading.end()+650])
    title = re.sub(r"Data were collected [^.]{1,100}\.", " ", title, flags=re.I)
    for match in SURVEY.finditer(title):
        if re.search(r"\b(?:since|versus|from|in|compared with)\s+$", title[:match.start()], re.I):
            continue
        survey = (datetime.strptime(match[0], "%B %Y").date() if match[1]
                  else date(int(match[3]), int(match[4]), 1))
        if expected and survey != expected:
            raise ValueError("PMI survey month disagrees with embargo")
        return survey, next(iter(stamps), None)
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
    article = body[heading.end():]
    survey, released = pmi_dates(body, heading)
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
    result = observation(metric, period, heading[0], hits.pop(), "点")
    if released:
        result["released"] = released
    return result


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


def collect(source, directory, purpose, day=None, month=None, releases=None, *, offline=False, as_of=None):
    if offline and source != "pmi":
        raise ValueError("offline import is for PMI originals only")
    if (source not in {"all", "chinabond", "cfets", "pmi", "safe"}
            or purpose != "personal-education" and not (source == "safe" and purpose == "public")):
        raise ValueError("public mode only supports --source safe")
    if day:
        check_day(day)
    if month:
        check_day(month + "-01")
    report = dict(candidate_only=True, purpose=purpose, rows=[], public_pages={},
                  errors={}, evidence={}, attempts={})

    def save(key, rows, raw, ext, url, method, access="personal-authorized"):
        path = directory / (key + ext)
        with path.open("xb") as out:
            out.write(raw)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        report["evidence"][key] = dict(artifact=str(path), sha256=sha256(raw).hexdigest(),
                                       url=url, method=method, access=access, processed=now,
                                       retrieved=None if method in {"manual-text", "local-pdf"} else now)
        report["rows"].extend(dict(row, evidence=key, access=access) for row in rows)

    def save_table(key, rows, url, method, cells, access="free-anonymous"):
        # Save only inert table data, not executable HTML.
        save(key, rows, json.dumps(cells, ensure_ascii=False).encode(), ".json", url, method, access)

    if source in {"all", "cfets", "safe"}:
        report["public_pages"]["CN-FIX"] = SAFE_URL
        try:
            raw = fetch(SAFE_URL, post={"startDate": day, "endDate": day}) if day else fetch(SAFE_URL)
            fixing = safe_fix(raw, day)
            save_table("CN-FIX", [fixing], SAFE_URL, "POST" if day else "GET", fixing)
        except ERRORS as exc:
            report["attempts"]["safe"] = str(exc)
            if purpose == "public":
                report["errors"]["CN-FIX"] = str(exc)
    if source in {"all", "cfets", "safe"} and purpose == "personal-education":
        for metric, (page, path, *_) in FEEDS.items():
            if source == "safe" and metric != "CN-FIX":
                continue
            if metric == "CN-FIX" and metric in report["evidence"]:
                continue
            report["public_pages"][metric] = CFETS + page
            url = DATA + path + ".json"
            try:
                raw = fetch(url)
                row = cfets(metric, json.loads(raw), day)
                save(metric, [row], raw, ".json", url, "GET")
            except ERRORS as exc:
                report["errors"][metric] = str(exc)
    if source in {"all", "chinabond"}:
        report["public_pages"]["chinabond"] = BOND + "yield_main?locale=zh_CN"
        url = curve_url(day)
        target = day
        missing = dict.fromkeys(sorted(BOND_METRICS), "no matching curve point")
        try:
            rows, skipped, tables = chinabond(fetch(url, post=True), day)
            target = tables["period"]
            save_table("chinabond", rows, url, "POST", tables, "personal-authorized")
            missing = skipped
        except ERRORS as exc:
            report["attempts"]["chinabond"] = str(exc)
            missing["CN-NCD"] = str(exc)
        # Anchor every supplemental point to the actual valuation date already read.
        if missing.keys() & PUBLIC_BOND_METRICS:
            url = public_bond_url(target)
            report["public_pages"]["chinabond-public"] = BOND_PUBLIC
            try:
                rows = [r for r in public_bonds(fetch(url), target) if r["metric"] in missing]
                if rows:
                    target = rows[0]["period"]
                    save_table("chinabond-public", rows, url, "GET", rows)
                    for row in rows:
                        del missing[row["metric"]]
            except ERRORS as exc:
                report["attempts"]["chinabond-public"] = str(exc)
        if "CN-CGB2" in missing:
            url = mof_curve_url(target)
            report["public_pages"]["mof"] = MOF_CURVE
            try:
                row = mof_cgb2(fetch(url), target)
                save_table("mof", [row], url, "GET", row)
                del missing["CN-CGB2"]
            except ERRORS as exc:
                missing["CN-CGB2"] = str(exc)
        report["errors"].update(missing)
    if source in {"all", "pmi"}:
        for sector, (metric, _) in SECTORS.items():
            report["public_pages"][metric] = PMI_HOME
            url, path = (releases or {}).get(sector, (None, None))
            if not url or not PRESS.fullmatch(url):
                report["errors"][metric] = f"locate the public China {sector} release and supply --{sector}-url"
                continue
            report["public_pages"][metric] = url
            try:
                method = "GET"
                if not offline:
                    try:
                        raw = fetch(url)
                        if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-2048:]:
                            raise ValueError("expected complete public release PDF")
                        row = parse_pmi(sector, pdf_text(raw), month)
                    except ERRORS as exc:
                        report["attempts"][metric] = str(exc)
                        if not path:
                            raise ValueError(f"{exc}; verify original and pass --{sector}-file") from exc
                        method = "local"
                if offline or method == "local":
                    if not path:
                        raise ValueError(f"need --{sector}-file with original URL")
                    with path.open("rb") as stream:
                        raw = stream.read(LIMIT + 1)
                    if not 0 < len(raw) <= LIMIT:
                        raise ValueError("invalid release size")
                    if raw.startswith(b"%PDF-"):
                        if __package__:
                            from .gl_pmi import check_pdf
                        else:
                            from gl_pmi import check_pdf
                        check_pdf(raw, url, path)
                        if b"%%EOF" not in raw[-2048:]:
                            raise ValueError("incomplete public release PDF")
                        row = parse_pmi(sector, pdf_text(raw), month)
                        method = "local-pdf"
                    else:
                        if path.suffix.lower() == ".pdf" or b"\x00" in raw:
                            raise ValueError("expected original PDF or its visible text")
                        row = parse_pmi(sector, raw.decode("utf-8-sig"), month)
                        method = "manual-text"
                if as_of and (not row.get("released") or datetime.fromisoformat(row["released"]) > as_of):
                    raise ValueError("verify original embargo at or before cutoff")
                save(metric, [row], raw, ".txt" if method == "manual-text" else ".pdf", url, method)
            except ERRORS as exc:
                report["errors"][metric] = str(exc)
    modes = {row["access"] for row in report["rows"]}
    report["access"] = "mixed" if len(modes) > 1 else next(iter(modes), None)
    report["needs_web_check"] = bool(report["errors"])
    return report


def replay_bonds(path, as_of, day=None):
    if __package__:
        from . import snapshots, cn_calculate
    else:
        import snapshots, cn_calculate
    if path.is_symlink() or path.stat().st_size>snapshots.LIMIT or not as_of or not as_of.tzinfo:
        raise ValueError("require a saved ChinaBond snapshot and zoned cutoff")
    raw=path.read_bytes()
    rows=snapshots.bond_rows(raw,as_of)
    if day and rows[0]["period"]!=check_day(day):
        raise ValueError("unexpected valuation day")
    points={r["metric"]:r for r in rows}
    needed=["CN-MTN3","CN-CGB3"]
    if all(m in points for m in needed):
        parts=[dict(points[m],series=m) for m in needed]
        record=dict(metric="CN-CREDIT",period=parts[0]["period"],inputs=parts)
        result=cn_calculate.calculate(record)
        rows.append(dict(metric="CN-CREDIT",period=record["period"],value=str(result["value"]),unit="bp",
                         source_type="derived",inputs=needed,released=max(r["released"] for r in parts)))
    return dict(candidate_only=True,rows=rows,snapshot_sha256=sha256(raw).hexdigest(),
                missing=sorted(BOND_METRICS-points.keys()),needs_web_check=not BOND_METRICS<=points.keys())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--purpose", required=True, choices=["personal-education", "public"])
    cli.add_argument("--source", required=True, choices=["cfets", "safe", "chinabond", "pmi", "all"])
    cli.add_argument("--output-dir", required=True, type=Path)
    cli.add_argument("--date", help="SAFE/ChinaBond date and exact CFETS snapshot date, YYYY-MM-DD")
    cli.add_argument("--month", help="PMI survey month, YYYY-MM")
    cli.add_argument("--snapshot", type=Path, help="offline ChinaBond snapshot with observed upper bound")
    cli.add_argument("--offline", action="store_true", help="read only supplied China PMI PDFs or text")
    cli.add_argument("--as-of", type=datetime.fromisoformat, help="zoned cutoff for PMI embargo")
    for group in SECTORS:
        cli.add_argument(f"--{group}-url", help="S&P Global public China PMI release PDF permalink")
        cli.add_argument(f"--{group}-text", f"--{group}-file", type=Path, help="public PDF or UTF-8 release text")
    args = cli.parse_args()
    if args.snapshot:
        if (not args.offline or args.source!="chinabond" or args.purpose!="personal-education"
                or args.month or any(getattr(args,g+"_url") or getattr(args,g+"_text") for g in SECTORS)):
            cli.error("ChinaBond snapshots require personal-education, --source chinabond --offline")
        try:
            result=replay_bonds(args.snapshot,args.as_of,args.date)
        except ERRORS as exc:
            cli.error(str(exc))
        print(json.dumps(result,ensure_ascii=False))
        sys.exit(2 if result["needs_web_check"] else 0)
    if args.as_of and (args.as_of.utcoffset() is None or args.source not in {"all","pmi"}):
        cli.error("--as-of needs a timezone and a PMI source")
    try:
        args.output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        cli.error("cannot create the evidence directory")
    if args.output_dir.is_symlink() or not args.output_dir.is_dir():
        cli.error("use an existing temporary directory")
    pairs = {k: (getattr(args, k + "_url"), getattr(args, k + "_text")) for k in SECTORS}
    if any((url and not PRESS.fullmatch(url)) or (path and not url) for url, path in pairs.values()):
        cli.error("use an official S&P Global PressRelease PDF URL for each text file")
    if (args.source == "pmi" and args.date or args.source in {"cfets", "chinabond", "safe"}
            and (args.month or any(url for url, _ in pairs.values()))):
        cli.error("use --date for markets and --month or release options for PMI")
    try:
        result = collect(args.source, args.output_dir, args.purpose, args.date, args.month, pairs, offline=args.offline, as_of=args.as_of)
    except ValueError as exc:
        cli.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    sys.exit(2 if result["needs_web_check"] else 0)
