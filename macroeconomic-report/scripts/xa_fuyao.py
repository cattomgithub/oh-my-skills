"""DCE fallback: verify dated delivery months, previous-day positions and same-contract settlement."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal

if __package__:
    from . import vendor_cli, vendor_markets, vendor_rules as rules, xa_iron as iron
else:
    import vendor_cli
    import vendor_markets
    import vendor_rules as rules
    import xa_iron as iron


TICK = Decimal("0.5")
TONS_PER_LOT = 100


def daily(client, symbol, start, end):
    data, digest, _ = client.fuyao("futures daily", "--thscode", symbol, "--start",
                                  vendor_markets.milliseconds(start), "--end",
                                  vendor_markets.milliseconds(end+timedelta(days=1))-1)
    if data["thscode"] != symbol or data["interval"] not in {"1d", "day_1"}:
        raise ValueError("wrong futures contract")
    out = {}
    for item in data["item"]:
        day = datetime.fromtimestamp(item["timestamp"]/1000, rules.SH).date()
        if day not in out and start <= day <= end and day.weekday() < 5:
            out[day] = (iron.integer(str(item["open_interest"])), item)
        else:
            raise ValueError("unexpected futures day")
    return out, digest


def positions(client, start, end):
    data, _, _ = client.fuyao("symbol search", "--q", "铁矿石", "--asset-type", "futures", "--limit", 50)
    contracts = {}
    for item in data["item"]:
        symbol = item["thscode"]
        if not re.fullmatch(r"I\d{2}(0[1-9]|1[0-2])\.DCE", symbol):
            continue
        if symbol in contracts or item["exchange"] != "DCE" or item["name"] != "铁矿石"+symbol[1:5]:
            raise ValueError("inconsistent delivery month")
        first = date.fromisoformat(item["list_date"])
        last = date.fromisoformat(item["last_trade_date"])
        if first <= end and last >= start:
            contracts[symbol] = first, last
    total, digest = daily(client, "I8888.DCE", start, end)
    books = {d: {} for d in total}
    for symbol, (first, last) in contracts.items():
        bars, _ = daily(client, symbol, max(first, start), min(last, end))
        for day, values in bars.items():
            if day in books:
                books[day][symbol[:5].lower()] = values
    valid = {}
    for day, book in books.items():
        active = {s[:5].lower() for s,(a,b) in contracts.items() if a <= day <= b}
        if (book.keys() == active and len(book) >= 2 and total[day][0] > 0
                and sum(oi for oi, _ in book.values()) == total[day][0]):
            valid[day] = book
    return sorted(total), valid, digest


def settlements(client, contract):
    data, digest, retrieved = client.fuyao("futures basis-history", "--thscode", contract.upper()+".DCE",
                                           "--spot-indicator-id", 2911136)
    out = {}
    for item in data["item"]:
        day = date.fromisoformat(item["date"])
        if day in out:
            raise ValueError("duplicate settlement day")
        out[day] = item
    return out, digest, retrieved


def checked_price(record, bar):
    # Fuyao's basis table can display 606.5 as 607. The settlement itself must match
    # the selected contract's traded tick exactly. Never round a reported settlement.
    close = rules.decimal(bar["close_price"])
    shown = rules.decimal(record["close_price"])
    rounded = shown % 1 == 0 and shown - close == TICK
    if close <= 0 or close % TICK or not (close == shown or rounded):
        raise ValueError("unmatched contract close")
    price = rules.decimal(record["settle_price"])
    # Cross-check the raw settlement against the day's volume-weighted price at
    # DCE tick precision. A rounded half-tick in settle_price is not recoverable here.
    lots = iron.integer(str(bar["volume"]))
    amount = rules.decimal(bar["turnover"])
    tons = lots * TONS_PER_LOT
    if (price <= 0 or price % TICK or not lots or amount % (TICK * TONS_PER_LOT)
            or not price * tons <= amount < (price + TICK) * tons):
        raise ValueError("settlement differs from traded tick, check DCE daily sheet")
    return price, rounded


def collect(reader, official=None):
    client = reader.vendor
    cutoff = min(reader.args.as_of, vendor_cli.now()).astimezone(rules.SH)
    end = cutoff.date() - timedelta(days=int(cutoff.hour < 15))
    start = end - timedelta(days=min(365, 2*reader.n+16))
    days, books, aggregate = positions(client, start, end)
    if len(days) < 2:
        raise ValueError("need adjacent DCE trading days")
    cache, result = {}, []
    existing = {date.fromisoformat(r["period"]) for r in reader.rows if r["metric"] == iron.METRIC}
    for before, day in list(zip(days, days[1:]))[-reader.n:]:
        if day in existing or before not in books or day not in books or (day-before).days > 15:
            continue
        oi = {code: n for code, (n, _) in books[before].items()}
        code = iron.winner(oi, before)
        if code not in books[day]:
            continue
        today = books[day][code][1]
        try:
            if code not in cache:
                cache[code] = settlements(client, code)
            quotes, digest, retrieved = cache[code]
            record = quotes.get(day)
            if not record or record.get("settle_price") is None:
                reader.issues[f"{iron.METRIC}/{day}"] = f"{code} 同花顺历史基差缺该日结算列"
                continue
            price, rounded = checked_price(record, today)
            if official and day in official:
                original = official[day]["contracts"].get(code)
                if not original or original["settle"] != price:
                    raise ValueError("DCE and Fuyao disagree")
        except vendor_cli.Unavailable as exc:
            reader.fail("fuyao/iron", exc)
            break
        except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
            reader.issues[f"{iron.METRIC}/{day}"] = str(exc) if isinstance(exc, ValueError) else "缺同约核对字段"
            continue
        attrs = {"provider": "fuyao", "provider-id": code.upper()+".DCE", "provider-value": str(price),
                 "evidence-sha256": digest, "item": "settle_price", "calendar": "complete",
                 "position-total": str(sum(oi.values())), "calendar-sha256": aggregate}
        row = dict(metric=iron.METRIC, series=iron.SERIES, contract=code, unit="元/吨", period=str(day),
                   agency="大连商品交易所", source_type="secondary", access="personal-authorized",
                   source=rules.iron_url(code), retrieved=retrieved, value=str(price), attrs=attrs,
                   selection_day=str(before), open_interest=oi[code],
                   positions=" ".join(f"{k}={v}" for k,v in sorted(oi.items())),
                   basis=f"同花顺金融数据 API 转引，{before} 持仓最大 {code}，{day} 同约结算价")
        if rounded:
            row["basis"] += "，基差表收盘显示整元，已核同约成交额、成交量与结算价位"
        if result and result[-1]["period"] == str(before):
            row["roll"] = result[-1]["contract"] != code
        if day != days[-1] or (end - day).days > 4:
            row["role"] = "history"
        result.append(row)
    if days[-1] not in existing and not any(r["period"] == str(days[-1]) for r in result):
        reader.issues[iron.METRIC] = f"{days[-1]} 缺已核同约结算价，勿以旧日、主连或收盘填当期"
    reader.rows.extend(result)
    return len(result)
