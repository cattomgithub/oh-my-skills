"""Verified symbols, regular daily closes, exchange calendars and raw inputs for realized volatility."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

if __package__:
    from . import vendor_rules as rules, vendor_cli, policy_math
else:
    import vendor_rules as rules
    import vendor_cli
    import policy_math


ERRORS = (ValueError, TypeError, LookupError, ArithmeticError, OSError, OverflowError, AttributeError)
EQUITIES = rules.MARKETS.keys() - {"XA-VIX"}


def milliseconds(day):
    return int(datetime.combine(day, datetime.min.time(), rules.SH).timestamp()) * 1000


def ranges(start, end, length):
    while start <= end:
        stop = min(end, start+timedelta(days=length-1))
        yield start, stop
        start = stop+timedelta(days=1)


def sessions(client, market, start, end):
    days = {}
    for a, b in ranges(start, end, 365):
        data, _, _ = client.futu("trading-days", "--market", market, "--start", a, "--end", b)
        for row in data["trading_days"]:
            d, kind = date.fromisoformat(row["time"]), row["trade_date_type"]
            if d in days or not a <= d <= b or kind not in {"WHOLE", "MORNING", "AFTERNOON"}:
                raise ValueError("unexpected trading calendar")
            days[d] = kind
    if not days:
        raise ValueError("empty market calendar")
    return days


def bars(client, metric, start, end):
    symbol, _, name, zone, _ = rules.MARKETS[metric]
    if metric == "XA-CSI300":
        data, digest, retrieved = client.fuyao("index history", "--thscode", symbol,
            "--start-ms", milliseconds(start), "--end-ms", milliseconds(end+timedelta(days=1))-1)
        if data["thscode"] != symbol or data["interval"] != "1d":
            raise ValueError("wrong Fuyao index or interval")
        for row in data["item"]:
            day = datetime.fromtimestamp(row["date_ms"]/1000, zone).date()
            yield day, row["close_price"], row["low_price"], row["high_price"], digest, retrieved
    else:
        for a, b in ranges(start, end, 365):
            result, digest, retrieved = client.futu("history-kline", symbol, "--start", a, "--end", b,
                                                   "--autype", 0, "--ktype", 2, "--num", 370)
            if result.get("pagination", {}).get("has_more"):
                raise ValueError("incomplete daily K-line response")
            for row in result.get("data", result)["kline_list"]:
                day = datetime.strptime(str(row["date"]), "%Y%m%d").date()
                if row["sc_name"] != name or not a <= day <= b:
                    raise ValueError("wrong Futu symbol or date")
                yield day, row["close"], row["low"], row["high"], digest, retrieved


def close_rows(client, metric, start, cutoff, calendar):
    symbol, series, name, zone, _ = rules.MARKETS[metric]
    cutoff = min(cutoff, vendor_cli.now()).astimezone(zone)
    end = cutoff.date()
    provider = "fuyao" if metric == "XA-CSI300" else "futu"
    rows = {}
    for day, close, low, high, digest, retrieved in bars(client, metric, start, end):
        if not start <= day <= end or day in rows or day.weekday() > 4:
            raise ValueError("duplicate or out-of-window index date")
        if not 0 < rules.decimal(low) <= rules.decimal(close) <= rules.decimal(high):
            raise ValueError("inconsistent index close")
        session = calendar.get(day, "")
        clock = rules.close_floor(metric, day, session)
        if day == end and (cutoff.strftime("%H:%M") < clock or not session):
            continue
        attrs = {"provider": provider, "provider-id": symbol, "evidence-sha256": digest,
                 "provider-value": str(close)}
        if session:
            attrs["session"] = session
        rows[day] = dict(metric=metric, series=series, period=str(day), value=str(close), unit="点",
                         retrieved=retrieved, source=rules.market_url(metric), attrs=attrs,
                         source_type="secondary", access="personal-authorized",
                         basis=name+"，本币价格指数日收盘" if metric != "XA-VIX" else "Cboe VIX 指数日收盘")
    return rows


def collect(reader):
    """Return completed routes. The existing readers still run for missing or short series."""
    complete = set()
    calendars = {}
    for m in sorted(reader.codes & rules.MARKETS.keys()):
        symbol, _, _, zone, _ = rules.MARKETS[m]
        cutoff = min(reader.args.as_of, vendor_cli.now()).astimezone(zone)
        target = reader.target(m)
        end = cutoff.date()
        start = end - timedelta(days=min(1824, target*2+12))
        market = "SH" if m == "XA-CSI300" else symbol.split(".")[0]
        cache_key = market, start, end
        if cache_key not in calendars:
            try:
                calendars[cache_key] = sessions(reader.vendor, market, start, end)
            except ERRORS:
                calendars[cache_key] = {}
        calendar = calendars[cache_key]
        if not calendar:
            reader.issues[m+"/sessions"] = "待核交易日历，不能据日线条数认定完整"
        try:
            rows = close_rows(reader.vendor, m, start, cutoff, calendar)
            if not rows:
                raise ValueError("no eligible close")
            reader.sessions[m] = calendar
            # Always consult the existing source on stale dates, truncated data or actual session gaps.
            closed = end in calendar and cutoff.strftime("%H:%M") >= rules.close_floor(m, end, calendar[end])
            expected = sorted(d for d in calendar if d < end or d == end and closed)[-target:]
            chosen = sorted(rows)[-target:]
            if len(chosen) >= target and chosen == expected:
                complete.add(m)
            else:
                reader.issues[m+"/vendor"] = "核实缺期、特殊交易日、截止时刻及原来源"
            reader.rows.extend(rows[d] for d in chosen)
        except ERRORS as exc:
            reader.fail(rules.market_url(m), exc)
    return complete


def volatility(rows, calendars, windows, issues):
    results = []
    for metric, calendar in calendars.items():
        if metric not in EQUITIES:
            continue
        series = sorted((r for r in rows if r["metric"] == metric and r["role"] in {"current","history"}),
                        key=lambda r:r["period"])
        for window in windows:
            subset = series[-window-1:]
            days = [r["period"] for r in subset]
            if (len(days) != window+1 or not calendar or subset[-1]["role"] != "current" or
                    sorted(str(d) for d in calendar if days[0] <= str(d) <= days[-1]) != days):
                issues[f"XA-RVOL/{metric}/{window}"] = "缺连续 N+1 个收盘或交易日历证据"
                continue
            value = policy_math.realized(days, [Decimal(r["value"]) for r in subset], window, False)
            result = dict(metric="XA-RVOL", series=metric, period=days[-1], role="history", unit="%/日",
                          source_type="derived", inputs=[r["id"] for r in subset], value=str(value),
                          window=str(window), calendar="complete")
            if all(r.get("released") for r in subset):
                result["released"] = max((r["released"] for r in subset), key=datetime.fromisoformat)
            results.append(result)
    return results
