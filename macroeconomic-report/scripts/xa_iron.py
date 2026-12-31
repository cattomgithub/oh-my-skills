"""DCE iron ore. Pick iYYMM from the preceding trading day's complete open interest table."""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo


METRIC = "XA-IRON"
SERIES = "DCE-I-SETTLE"
URL = "http://www.dce.com.cn/dce/channel/list/168.html"
DELAYED = "http://www.dce.com.cn/dce/channel/list/162.html"
SOURCES = (URL, URL.replace("http:", "https:"))
ZONE = ZoneInfo("Asia/Shanghai")
HEADER = ["date", "ordinal", "contract", "open_interest", "settlement", "previous_settlement", "change"]
REVIEW = ("查大商所行情统计 → 日行情 → 期货 → 铁矿石。逐日核对查询日期、本年第几个交易日、"
          "全部 i 合约及总计。前一交易日持仓最大者优先，并列选近月。"
          "用当日同约结算价。隔离页 412/400 只说明该环境失败。优先由宿主在普通 Chrome 打开 168 原址，必要时从 162 进入侧栏日行情，查查询日期和全年序号，"
          "只回读日表。可用 --offline 逐日传 --iron-text 导入可见行，或用 --file 导入连续日表，单日完整表另加 --iron-previous 已核前一交易日。")


def contract_month(code, day):
    if not re.fullmatch(r"i\d{2}(?:0[1-9]|1[0-2])", code):
        raise ValueError("expected an iYYMM futures contract")
    # Expand the two-digit year relative to the observation, including Dec/Jan rolls.
    year = day.year + (int(code[1:3]) - day.year) % 100
    months = 12*(year-day.year) + int(code[3:])-day.month
    if not 0 <= months <= 12:
        raise ValueError("expired or unrelated delivery month")
    return months


def integer(text, signed=False):
    if not re.fullmatch((r"[+-]?" if signed else "") + r"(?:\d+|\d{1,3}(?:,\d{3})+)", text):
        raise ValueError("invalid DCE quantity")
    return int(text.replace(",", ""))


def price(text):
    if text in {"", "-", "--", "—"}:
        return None
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", text):
        raise ValueError("invalid DCE settlement")
    value = Decimal(text.replace(",", ""))
    if value <= 0:
        raise ValueError("non-positive DCE settlement")
    return value


def displayed(day):
    """DCE renders the two frozen columns separately from the scrollable prices."""
    tables = day["tables"]
    if len(tables) != 4:
        raise ValueError("expected two pairs of DCE header and body tables")
    groups = {}
    for headers, body in (tables[:2], tables[2:]):
        header, = headers
        labels = [v.strip() for v in header]
        if any(len(r) != len(labels) for r in body):
            raise ValueError("ragged DCE snapshot")
        for name in ("品种名称", "合约", "持仓量", "结算价", "前结算价", "持仓量变化"):
            if name in labels:
                if name in groups or labels.count(name) != 1:
                    raise ValueError("duplicate DCE header")
                groups[name] = [r[labels.index(name)].strip() for r in body]
    for name, code, oi, settle, previous, change in zip(
            *(groups[k] for k in ("品种名称","合约","持仓量","结算价","前结算价","持仓量变化")), strict=True):
        if name == "总计" and not code:
            code = "TOTAL"
        elif name != "铁矿石":
            raise ValueError("select iron ore futures only")
        yield [day["date"], str(day["ordinal"]), code, oi, settle, previous, change]


def visible_sheet(text):
    """Normalize the two visible row groups from one ordinary-browser daily snapshot."""
    dates = re.findall(r"查询日期\s*[:：]\s*(\d{8})\b", text)
    numbers = re.findall(r"本年第\s*(\d+)\s*个交易日", text)
    if len(dates) != 1 or len(numbers) != 1:
        raise ValueError("expected one DCE trading date and annual ordinal per visible sheet")
    rows = re.findall(r'^\s*- row "([^"\n]+)"', text, re.M)
    rows = [line.strip().split() for line in (rows or text.splitlines()) if line.strip()]
    headers = "开盘价 最高价 最低价 收盘价 前结算价 结算价 涨跌 涨跌1 成交量 持仓量 持仓量变化 成交额".split()
    if rows.count(headers) != 1 or rows.count(["品种名称","合约"]) != 1 or rows.count(["总计"]) != 1:
        raise ValueError("expected one DCE price block and one contract block")
    i, j, k = rows.index(headers), rows.index(["品种名称","合约"]), rows.index(["总计"])
    prices, contracts = rows[i+1:j-1], rows[j+1:k]
    if not i < j < k or len(prices) != len(contracts) or not prices or len(rows[j-1]) != 4:
        raise ValueError("DCE price and contract blocks disagree")
    day = date.fromisoformat(f"{dates[0][:4]}-{dates[0][4:6]}-{dates[0][6:]}").isoformat()
    ordinal, = numbers
    for label, quote in zip(contracts, prices, strict=True):
        if len(label) != 2 or label[0] != "铁矿石" or len(quote) != len(headers):
            raise ValueError("wrong DCE product or incomplete price columns")
        yield [day, ordinal, label[1], quote[9], quote[5], quote[4], quote[10]]
    total = rows[j-1]
    yield [day, ordinal, "TOTAL", total[1], "", "", total[2]]


def visible_csv(paths):
    """Keep the original numeric strings and require the usual daily-book checks afterwards."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(HEADER)
    seen = set()
    for path in paths:
        with path.open("rb") as stream:
            raw = stream.read(2_000_001)
        if len(raw) > 2_000_000 or b"\0" in raw:
            raise ValueError("invalid DCE sheet size or format")
        rows = list(visible_sheet(raw.decode("utf-8-sig")))
        if rows[0][0] in seen:
            raise ValueError("duplicate DCE date")
        seen.add(rows[0][0])
        writer.writerows(rows)
    return out.getvalue().encode()


def snapshots(raw):
    """Accept captured tables or reviewed extracts of the same official daily sheets."""
    text = raw.decode("utf-8-sig")
    if text.lstrip().startswith("["):
        days = json.loads(text)
        records = (fields for day in days for fields in displayed(day))
    else:
        records = csv.reader(io.StringIO(text), strict=True)
        if next(records, None) != HEADER:
            raise ValueError("expected " + ",".join(HEADER))
    books = {}
    for fields in records:
        day, ordinal, code, oi, settle, previous, change = [s.strip() for s in fields]
        d = date.fromisoformat(day)
        n = integer(ordinal)
        if d.isoformat() != day or d.weekday() >= 5 or not 1 <= n <= d.timetuple().tm_yday:
            raise ValueError("invalid DCE trading day or annual ordinal")
        book = books.setdefault(d, dict(ordinal=n, contracts={}))
        if n != book["ordinal"]:
            raise ValueError("different DCE ordinals on the same day")
        if code == "TOTAL":
            if "total" in book:
                raise ValueError("duplicate DCE totals")
            book["total"] = integer(oi)
            book["change"] = integer(change, True)
            continue
        code = code.lower()
        contract_month(code, d)
        if code in book["contracts"]:
            raise ValueError("duplicate DCE contract")
        book["contracts"][code] = dict(oi=integer(oi), change=integer(change, True),
                                       settle=price(settle), previous=price(previous))
    for book in books.values():
        rows = book["contracts"].values()
        if (not book.get("total") or sum(r["oi"] for r in rows) != book["total"]
                or sum(r["change"] for r in rows) != book["change"]):
            raise ValueError("incomplete DCE snapshot or inconsistent totals")
    return books


def adjacent(before, now, prior_no, current_no):
    if not (before < now and before.weekday() < 5 and now.weekday() < 5
            and 1 <= prior_no <= before.timetuple().tm_yday and 1 <= current_no <= now.timetuple().tm_yday):
        return False
    if before.year == now.year:
        return current_no == prior_no + 1
    # The ordinal restarts on New Year. Require the last December weekday
    # and the first January session, plus the inter-day checks below.
    last = date(before.year, 12, 31)
    last -= timedelta(days=max(0, last.weekday()-4))
    return before == last and now.year == before.year+1 and now.month == 1 and current_no == 1


def winner(positions, day):
    if not positions or max(positions.values()) <= 0:
        raise ValueError("no open iron futures on selection day")
    return min(positions, key=lambda c: (-positions[c], contract_month(c, day)))


def ledger_ok(node, period, number, unit):
    """Recheck the exact selected month against the disclosed prior-day position snapshot."""
    try:
        before, now = date.fromisoformat(node.get("data-selection-day")), date.fromisoformat(period)
        items = node.get("data-positions").split()
        positions = {}
        for item in items:
            code, oi = item.split("=")
            if code in positions:
                return False
            positions[code] = integer(oi)
        contract = winner(positions, before)
        contract_month(contract, now)
        if node.get("data-provider") == "fuyao" or node.get("data-item") == "position-change":
            adjacent_ok = (0 < (now-before).days <= 15 and before.weekday() < 5 and now.weekday() < 5
                           and node.get("data-calendar") == "complete"
                           and len(positions) >= 2 and sum(positions.values()) == integer(node.get("data-position-total")))
            if node.get("data-provider") == "fuyao":
                adjacent_ok = adjacent_ok and re.fullmatch(r"[0-9a-f]{64}", node.get("data-calendar-sha256"))
            else:
                adjacent_ok = adjacent_ok and len(positions) == 12
        else:
            adjacent_ok = adjacent(before, now, integer(node.get("data-selection-no")), integer(node.get("data-trade-no")))
        return (node.get("data-series") == SERIES and node.get("data-contract") == contract
                and before.isoformat() == node.get("data-selection-day")
                and positions[contract] == integer(node.get("data-open-interest"))
                and adjacent_ok
                and unit == "元/吨" and number is not None and number > 0)
    except (ValueError, TypeError):
        return False


def choose(before, prior, now, current):
    if not adjacent(before, now, prior["ordinal"], current["ordinal"]):
        raise ValueError("non-adjacent DCE trading days")
    old = prior["contracts"]
    positions = {k: v["oi"] for k,v in old.items()}
    code = winner(positions, before)
    today = current["contracts"]
    if code not in today or today[code]["settle"] is None:
        raise ValueError("selected contract has no current settlement")
    for c in old.keys() & today.keys():
        quote = today[c]
        if quote["oi"] - quote["change"] != old[c]["oi"]:
            raise ValueError("open interest change does not reconcile")
        if quote["previous"] is not None and quote["previous"] != old[c]["settle"]:
            raise ValueError("prior settlement does not reconcile")
    if today[code]["previous"] is None or old[code]["settle"] is None:
        raise ValueError("missing previous settlement of selected contract")
    return dict(metric=METRIC, series=SERIES, unit="元/吨", period=str(now),
                agency="大连商品交易所", contract=code, value=str(today[code]["settle"]),
                selection_day=str(before), selection_no=prior["ordinal"], trade_no=current["ordinal"],
                open_interest=positions[code], positions=" ".join(f"{k}={v}" for k,v in sorted(positions.items())),
                previous_settlement=str(old[code]["settle"]),
                basis=f"{before} 持仓最大 {code}（{old[code]['oi']} 手，并列取近月），{now} 同约结算价")


def from_changes(before, now, current):
    """Single published daily sheet, independently confirmed previous trading date, no roll gap."""
    book = current["contracts"]
    if len(book) != 12 or before.weekday() >= 5 or not 0 < (now-before).days <= 15:
        raise ValueError("need all twelve delivery months and confirmed prior date")
    for code in book:
        contract_month(code, before)
    oi = {c: r["oi"] - r["change"] for c,r in book.items()}
    total = current["total"] - current["change"]
    if min(oi.values()) < 0 or sum(oi.values()) != total:
        raise ValueError("inconsistent inferred prior positions")
    code = winner(oi, before)
    if not book[code]["settle"]:
        raise ValueError("missing selected settlement")
    return dict(metric=METRIC, series=SERIES, unit="元/吨", period=str(now), contract=code,
                value=str(book[code]["settle"]), agency="大连商品交易所", selection_day=str(before),
                open_interest=oi[code], positions=" ".join(f"{k}={v}" for k,v in sorted(oi.items())),
                attrs={"item": "position-change", "calendar": "complete", "position-total": str(total)},
                basis=f"大商所日表逐约持仓减持仓变化还原 {before} 持仓，取 {now} 的 {code} 结算价")


def collect(reader):
    args = reader.args
    url = next((u for u in SOURCES if u in args.files), URL)
    books = {}
    try:
        if args.iron_text:
            raw = reader.record(url, visible_csv(args.iron_text), method="visible-sheets")
        elif url in args.files:
            raw = reader.get(url)
        elif args.offline or args.no_browser:
            raise ValueError("need DCE daily sheets or an anonymous browser")
        else:
            if __package__:
                from . import xa_iron_browser
            else:
                import xa_iron_browser
            data = xa_iron_browser.capture(args.as_of, args.periods)
            raw = reader.record(url, json.dumps(data, ensure_ascii=False).encode())
        books = snapshots(raw)
        cutoff = args.as_of.astimezone(ZONE)
        # A futures trading day is not the night session's wall-clock date.
        days = sorted(d for d in books if d < cutoff.date() or
                      d == cutoff.date() and cutoff.hour >= 15)
        if len(days) == 1 and args.iron_previous:
            reader.add(url, [from_changes(args.iron_previous, days[0], books[days[0]])])
            return
        if len(days) < 2:
            raise ValueError("need both the previous and current daily futures tables")
        rows = []
        for before, now in zip(days, days[1:]):
            try:
                row = choose(before, books[before], now, books[now])
            except ValueError as exc:
                reader.issues[METRIC+"/"+str(now)] = str(exc)
                continue
            if rows and rows[-1]["period"] == str(before):
                row["roll"] = rows[-1]["contract"] != row["contract"]
                if row["roll"]:
                    row["basis"] += "，换月，不作跨合约涨跌比较"
            rows.append(row)
        if not rows or rows[-1]["period"] != str(days[-1]):
            reader.issues[METRIC] = "最新查询日缺少可复核的选约或结算证据，旧记录仅作历史"
            for row in rows:
                row["role"] = "history"
        count = reader.add(url, rows)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, csv.Error, ArithmeticError) as exc:
        reader.fail(url, exc)
        count = 0
    if reader.vendor and (count < args.periods or METRIC in reader.issues):
        if __package__:
            from . import xa_fuyao
        else:
            import xa_fuyao
        try:
            count += xa_fuyao.collect(reader, books)
        except (ValueError, TypeError, LookupError, ArithmeticError, OSError, AttributeError) as exc:
            reader.fail("fuyao/iron", exc)
    if count < args.periods or METRIC in reader.issues:
        reader.browser_tasks.append(dict(metrics=[METRIC], source=url, fallback=DELAYED, action=REVIEW))
