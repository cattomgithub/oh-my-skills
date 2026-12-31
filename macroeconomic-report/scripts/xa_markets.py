"""Public index panels, London metal benchmarks and ICE MOVE for private research."""
from __future__ import annotations

import csv
import re
from datetime import date, datetime
from decimal import Decimal
from http.client import HTTPException
from zoneinfo import ZoneInfo

if __package__:
    from . import global_rules, index_sessions, xa_browser as browser, xa_review
    from .policy_tables import Tables, csv_rows
else:
    import global_rules
    import index_sessions
    import xa_browser as browser
    import xa_review
    from policy_tables import Tables, csv_rows


SOURCES = {
    "XA-CSI300": browser.CSI, "XA-HSI": browser.HSI,
    "XA-GOLD": browser.METALS, "XA-SILVER": browser.METALS,
    "XA-COPPER": browser.COPPER, "XA-MOVE": browser.MOVE,
}
INDEXES = {"XA-CSI300", "XA-HSI"}
SPECS = global_rules.XA_SERIES | {"XA-MOVE": ("MOVE", "点")}
AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,8})?"
CLOSE = r"(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}"
CHI = ZoneInfo("Asia/Shanghai")
HKT = ZoneInfo("Asia/Hong_Kong")
LON = ZoneInfo("Europe/London")
LBMA = "https://www.lbma.org.uk/prices-and-data/lbma-precious-metal-prices"
WGC = "https://www.gold.org/goldhub/data/gold-prices"
FIXES = {"XA-GOLD": "15:00", "XA-SILVER": "12:00"}


def catalog():
    routes = {m: dict(source=u, series=SPECS[m][0], unit=SPECS[m][1],
                      source_type="public" if m in INDEXES else "secondary")
              for m, u in SOURCES.items()}
    routes["XA-MOVE"]["fallback"] = browser.EOD
    routes["XA-GOLD"]["review_pages"] = [LBMA, WGC]
    routes["XA-SILVER"]["review_pages"] = [LBMA]
    return routes


def price(text):
    if not re.fullmatch(AMOUNT, text) or Decimal(text.replace(",", "")) <= 0:
        raise ValueError("invalid positive quote")
    return text.replace(",", "")


def observation(metric, day, value, **details):
    series, unit = SPECS[metric]
    if day.weekday() >= 5:
        raise ValueError("unexpected weekend quote")
    return dict(metric=metric, period=day.isoformat(), series=series, value=price(value), unit=unit, **details)


def csi_values(ticker, previous):
    """DOM fields are separate. Old visible extracts sometimes join positive change to the level."""
    pairs = []
    for i in range(1, len(ticker)):
        close, change = ticker[:i].strip(), ticker[i:].strip()
        if (re.fullmatch(AMOUNT, close) and re.fullmatch(rf"[+-]?(?!0\d){AMOUNT}", change)
                and Decimal(price(close)) - Decimal(price(previous)) == Decimal(change.replace(",", ""))):
            pairs.append((close, change))
    if len(set(pairs)) != 1:
        raise ValueError("index level and daily change disagree or ambiguous CSI fields")
    return pairs[0]


def panel(metric, text, calendar=None):
    """Require the exact price-index panel and an exchange-specific closing window."""
    text = " ".join(text.split())
    if metric == "XA-CSI300":
        if not re.search(r"沪深300指数\s*\(000300\)", text):
            raise ValueError("wrong CSI index")
        stamp, ticker, previous = single(
            rf"更新日期\s*[:：]\s*(\d{{4}}-\d\d-\d\d \d\d:\d\d)\s+([\d., +\-]{{3,50}}?)"
            rf"\s*\(\s*[+-]?\d+(?:\.\d+)?%\s*\)\s+昨收[:：]\s*({AMOUNT})(?![.,\d])", text)
        close, change = csi_values(ticker, previous)
        at = datetime.strptime(stamp, "%Y-%m-%d %H:%M").replace(tzinfo=CHI)
        settled = at.strftime("%H:%M") == "15:00"
    else:
        close, change, previous, high, low, stamp = single(
            rf"Hang Seng Index\s+({CLOSE})\s+[+-]?\d+\.\d+%\s+([+-]?{CLOSE})\s+"
            rf"Previous Close\s+({CLOSE})\s+Today High\s+({CLOSE})\s+Today Low\s+({CLOSE})\s+"
            r"Updated:\s*(\d{1,2} \w+ \d{4} \d\d:\d\d) HKT", text)
        at = datetime.strptime(stamp, "%d %b %Y %H:%M").replace(tzinfo=HKT)
        start = index_sessions.floor(metric, at.date(), calendar)
        settled = start <= at.strftime("%H:%M") <= start[:2] + ":10"
        check_range(close, low, high)
    if Decimal(price(close)) - Decimal(price(previous)) != Decimal(change.replace(",", "")):
        raise ValueError("index level and daily change disagree")
    if index_sessions.session(metric, at.date(), calendar) == "CLOSED":
        raise ValueError("index quote on a closed day")
    return at, close if settled else None


def single(pattern, text):
    hits = re.findall(pattern, text)
    if len(hits) != 1:
        raise ValueError("missing or ambiguous index quote")
    return hits[0]


def check_range(close, low, high):
    if not Decimal(price(low)) <= Decimal(price(close)) <= Decimal(price(high)):
        raise ValueError("close outside daily range")


def index_rows(raw, metric, calendar=None, as_of=None, excluded=None):
    """Read official visible text plus dated tooltips or checked closing-value exports."""
    if metric not in INDEXES:
        raise ValueError("expected a price index")
    text = raw.decode("utf-8-sig")
    if text.startswith("series,date,close"):
        for row in csv_rows(raw):
            day = date.fromisoformat(row["date"])
            if (list(row) != ["series", "date", "close"] or row["series"] != SPECS[metric][0]
                    or day.isoformat() != row["date"]):
                raise ValueError("wrong index history")
            yield observation(metric, day, row["close"], basis="官网价格指数收盘，核对日表时间")
        return
    snapshot, *points = text.split(browser.TOOLTIP)
    at, close = panel(metric, snapshot, calendar)
    if close:
        yield observation(metric, at.date(), close, quoted=at.isoformat(), basis="官网价格指数收盘候选，保留页面更新时点")
    observed = {}
    for point in points:
        label = " ".join(point.split())
        if metric == "XA-CSI300":
            day, high, low, value = single(
                rf"^沪深300\(000300\) (\d{{4}}-\d\d-\d\d) 开：{AMOUNT} 高：({AMOUNT}) "
                rf"低：({AMOUNT}) 收：({AMOUNT})(?: |$)", label)
            check_range(value, low, high)
            day = date.fromisoformat(day)
        else:
            day, value = single(rf"^(\d{{1,2}}-\d{{1,2}}-\d{{4}}) Hang Seng Index ({CLOSE})$", label)
            day = datetime.strptime(day, "%d-%m-%Y").date()
        # The last plotted point may still be intraday. Require the dated panel for it.
        if day == at.date() and close and Decimal(price(value)) != Decimal(price(close)):
            raise ValueError("latest chart point disagrees with closing panel")
        if metric == "XA-CSI300" and index_sessions.session(metric, day, calendar) == "CLOSED":
            if excluded is not None:
                excluded.append(dict(period=str(day), value=value, reason="closed_tooltip"))
            continue
        if day < at.date():
            if day in observed and observed[day] != Decimal(price(value)):
                raise ValueError("duplicate conflicting index tooltip")
            if day in observed:
                continue
            observed[day] = Decimal(price(value))
            yield observation(metric, day, value, basis="官网图表逐日提示框，核对收盘及发布时间")
    # Some 1Y charts stop one session early. Use only the explicit Previous Close
    # field from a completed, in-scope panel and a confirmed adjacent session.
    if metric == "XA-HSI" and close and as_of and at <= as_of:
        previous = index_sessions.expected(metric, at.replace(hour=0, minute=0), calendar)
        if (index_sessions.session(metric, previous, calendar) != "UNKNOWN"
                and index_sessions.session(metric, at.date(), calendar) != "UNKNOWN"):
            level = single(rf"Previous Close\s+({CLOSE})\s+Today High", " ".join(snapshot.split()))
            if previous in observed:
                if observed[previous] != Decimal(price(level)):
                    raise ValueError("HSI tooltip and Previous Close disagree")
                return
            yield observation(metric, previous, level, panel_at=at.isoformat(),
                              basis="恒指公司收市面板 Previous Close，按核实的前一交易日归属，另核发布时间")


def matching_tables(page, header):
    matches = [t for t in page.tables if t and [h.casefold() for h in t[0]] == header]
    if not matches:
        raise ValueError("missing exact market table columns")
    for table in matches:
        for row in table[1:]:
            if not any(row) or row == table[0]:
                continue
            if len(row) != len(header):
                raise ValueError("ragged market table")
            yield row


def precious(raw, codes):
    page = Tables(raw)
    if "london fix" not in " ".join(page.words).lower():
        raise ValueError("not the London Fix archive")
    seen = {}
    for row in matching_tables(page, ["date", "gold am", "gold pm", "silver (noon)"]):
        day = datetime.strptime(row[0], "%d %b %Y").date()
        # The latest session may be repeated in a separate summary table.
        if day in seen:
            if seen[day] != row:
                raise ValueError("conflicting London fixes")
            continue
        seen[day] = row
        for metric, col in (("XA-GOLD", 2), ("XA-SILVER", 3)):
            clock = FIXES[metric]
            if metric in codes and row[col] not in {"", "—", "-", "N/A"}:
                yield observation(metric, day, row[col], basis=f"GoldSilver 转引 LBMA，伦敦 {clock} 拍卖",
                                  auction_local=clock)


def reviewed_fixes(raw, url, codes):
    """Only checked public USD benchmark observations; WGC is gold-only."""
    allowed = {SPECS[m][0]: m for m in codes & FIXES.keys()
               if global_rules.source_ok(m, "secondary" if url == WGC else "public", url)}
    for row in csv_rows(raw):
        if list(row) != ["series", "date", "value"] or row["series"] not in allowed:
            raise ValueError("expected the authorized LBMA USD series and source")
        day = date.fromisoformat(row["date"])
        if str(day) != row["date"]:
            raise ValueError("invalid London fixing date")
        metric = allowed[row["series"]]
        yield observation(metric, day, row["value"], basis="官方基准或世界黄金协会同口径转引，已核公开日表",
                          auction_local=FIXES[metric], reviewed_extract=True)


def copper(raw, year=None):
    page = Tables(raw)
    header = ["date", "lme copper cash-settlement", "lme copper 3-month", "lme copper stock"]
    for row in matching_tables(page, header):
        day = datetime.strptime(row[0], "%d. %B %Y").date()
        if year and day.year != year:
            raise ValueError("Westmetall quote year does not match request")
        if row[1] not in {"", "—", "-", "N/A"}:
            yield observation("XA-COPPER", day, row[1], basis="Westmetall 转引 LME Copper Cash-Settlement")


def move(raw, eod=False):
    page = Tables(raw)
    if eod:
        title = r"\bINDEX,\s*MOVE End of Day and Historical Quotes"
        header = ["date", "open", "high", "low", "close", "volume"]
        fmt, col, source = "%d %b %y", 4, "EODData"
    else:
        title = r"\bICE BofA(?:ML)? MOVE(?: Index)? Historical"
        header = ["date", "price", "open", "high", "low", "change %"]
        fmt, col, source = "%b %d, %Y", 1, "Investing.com"
    if not re.search(title, " ".join(page.words), re.I):
        raise ValueError("unidentified MOVE index")
    for row in matching_tables(page, header):
        day = datetime.strptime(row[0], fmt).date()
        if row[col] not in {"", "-", "N/A"}:
            check_range(row[col], row[3 if eod else 4], row[2 if eod else 3])
            yield observation("XA-MOVE", day, row[col], basis=f"{source} 转引 ICE MOVE 收盘点位")


def by_cutoff(rows, as_of, calendar=None):
    # A later download may include the cutoff day's final close even when the
    # task was frozen before settlement. These bounds never establish release.
    schedule = {"XA-COPPER": (LON, "12:35")}
    for row in rows:
        zone, clock = schedule.get(row["metric"], (LON, row.get("auction_local")))
        if row["metric"] in INDEXES:
            day = date.fromisoformat(row["period"])
            if index_sessions.session(row["metric"], day, calendar) == "CLOSED":
                raise ValueError("index quote on a closed day")
            zone = HKT if row["metric"] == "XA-HSI" else CHI
            clock = index_sessions.floor(row["metric"], day, calendar)
        cutoff = as_of.astimezone(zone)
        if (clock and cutoff.date().isoformat() == row["period"] and cutoff.strftime("%H:%M") < clock
                and not row.get("quoted")):
            continue
        yield row


def read(reader, url, parser, *, render=False, secondary=True, calendar=None):
    try:
        args = reader.args
        if render and url not in args.files and not args.offline and not args.no_browser:
            try:
                raw = browser.render(url, args.periods, args.as_of)
                reader.record(url, raw)
            except browser.Unavailable:
                if url in (browser.CSI, browser.HSI):
                    raise
                raw = reader.get(url)
        else:
            if url in (browser.CSI, browser.HSI) and url not in args.files:
                raise ValueError("dynamic index page requires browser or saved evidence")
            raw = reader.get(url)
        n = reader.add(url, by_cutoff(parser(raw), args.as_of, calendar), secondary=secondary)
        if not n:
            raise ValueError("no eligible quotes")
        return n
    except (OSError, ValueError, ArithmeticError, LookupError, HTTPException, csv.Error) as exc:
        reader.fail(url, exc)
        return 0


def collect(reader):
    args, codes = reader.args, reader.codes - reader.covered
    if args.purpose != "personal-education":
        return
    for metric in sorted(codes & INDEXES):
        url = SOURCES[metric]
        calendar = reader.sessions.get(metric)
        dropped = []
        count = read(reader, url, lambda raw: index_rows(raw, metric, calendar, args.as_of, dropped), render=True,
                     secondary=False, calendar=calendar)
        if dropped:
            reader.excluded_tooltips = dropped
        if count < args.periods:
            reader.browser_tasks.append(dict(metrics=[metric], source=url,
                action=f"核对官网收盘与休市日。可用 --file 导入核准的 series,date,close CSV，代码 {SPECS[metric][0]}。"))
    if codes & FIXES.keys():
        read(reader, browser.METALS, lambda raw: precious(raw, codes), render=True)
        for url in (LBMA, WGC):
            if url in args.files and (url == LBMA or "XA-GOLD" in codes):
                read(reader, url, lambda raw: reviewed_fixes(raw, url, codes), secondary=url == WGC)
    if "XA-COPPER" in codes:
        year = args.as_of.astimezone(LON).year
        count = 0
        for y in range(year, year - 2 - args.periods // 240, -1):
            annual = browser.COPPER + f"&year={y}"
            url = (browser.COPPER if y == year and annual not in args.files
                   and (browser.COPPER in args.files or year == datetime.now(LON).year) else annual)
            count += read(reader, url, lambda raw: copper(raw, y))
            if count >= args.periods:
                break
    if "XA-MOVE" in codes:
        read(reader, browser.MOVE, move, render=True)
        days = sorted({r["period"] for r in reader.rows if r["metric"] == "XA-MOVE"})[-args.periods:]
        if (len(days) < args.periods or browser.EOD in args.files
                or any(xa_review.gaps(days + [reader.end.isoformat()]))):
            read(reader, browser.EOD, lambda raw: move(raw, eod=True), render=True)
