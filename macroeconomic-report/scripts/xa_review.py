"""Reconcile dated market evidence with already collected quotes and expose coverage."""
from __future__ import annotations

from datetime import date, timedelta
from hashlib import sha256
from zoneinfo import ZoneInfo

if __package__:
    from . import global_rules, jp_sources as jp, policy_rules, validate_report as audit
    from .policy_tables import csv_rows
else:
    import global_rules
    import jp_sources as jp
    import policy_rules
    import validate_report as audit
    from policy_tables import csv_rows


TIME_FIELDS = "metric,series,period,value,unit,source,quoted,released"
NY = ZoneInfo("America/New_York")


def key(row):
    return row["metric"], row["series"], row["period"], row["source"]


def read_times(path, allowed, cutoff):
    """Only annotations. Never fetch a URL supplied in the timing file or create an observation."""
    with path.open("rb") as stream:
        data = stream.read(8_000_001)
    if len(data) > 8_000_000:
        raise ValueError("oversized market timing file")
    digest = sha256(data).hexdigest()
    end = cutoff.astimezone(NY).date()
    times = {}
    for row in csv_rows(data):
        if list(row) != TIME_FIELDS.split(","):
            raise ValueError("expected " + TIME_FIELDS)
        metric, series, period, url = key(row)
        day = date.fromisoformat(period)
        if (metric not in allowed or not series or not row["unit"] or period != day.isoformat()
                or key(row) in times or not audit.is_valid_public_url(url)[0]
                or not policy_rules.public_route(metric, url)):
            raise ValueError("duplicate, invalid or out-of-scope market time")
        if metric in audit.OAS and not global_rules.oas_first(end) <= day <= end:
            raise ValueError("outside the three-year OAS window")
        quote = audit.timestamp(row["quoted"])
        release = audit.timestamp(row["released"])
        zone = audit.market_zone(metric, [url], release or cutoff)
        if (not release or release.astimezone(zone).date() < day or row["quoted"] and not quote
                or quote and (quote.astimezone(zone).date() != day or quote > release)
                or metric == "XA-JP10" and release < jp.earliest_jgb(day)):
            raise ValueError("invalid publication or quote time")
        times[key(row)] = dict(value=jp.t.numeric(row["value"]), unit=row["unit"], quote=quote,
                               release=release, digest=digest)
    if not times:
        raise ValueError("empty market timing file")
    return times


def annotate(row, times, matched):
    """Require matching raw values, any existing quote clock and any dated edition."""
    if not times or row.get("source_type") == "derived" or key(row) not in times:
        return row
    checked = times[key(row)]
    quote = audit.timestamp(row.get("quoted"))
    release = checked["release"]
    zone = audit.market_zone(row["metric"], [row["source"]], release)
    if (checked["value"] != jp.t.numeric(row["value"]) or checked["unit"] != row["unit"]
            or quote and (quote > release or checked["quote"] and quote != checked["quote"])
            or row.get("publication_day") and row["publication_day"] != str(release.astimezone(zone).date())
            or row.get("edition_day") and row["edition_day"] != str(release.astimezone(NY).date())
            or row.get("released") and row.get("precision") != "day" and audit.timestamp(row["released"]) != release):
        return row
    clock = row.get("auction_local")
    if clock:
        earliest = row["period"] + "T" + clock
        if (checked["quote"] or release).astimezone(zone).isoformat()[:16] < earliest:
            return row
    matched.add(key(row))
    out = dict(row, released=release.isoformat(), precision="instant", time_source=row["source"],
               time_review_sha256=checked["digest"])
    if checked["quote"] and not quote:
        out["quoted"] = checked["quote"].isoformat()
    return out


class JapanReader(jp.Reader):
    """Check a documented BOJ release before the day-only cutoff in the regional reader."""
    def read(self, url, parser, published=None, **defaults):
        if parser is not jp.t.usd or not self.args.times or not published:
            return super().read(url, parser, published, **defaults)

        def fx(raw):
            for r in parser(raw):
                row = annotate(dict(r, source=url, publication_day=str(published)), self.args.times, set())
                if not row.get("released"):
                    row["published"] = published
                elif audit.timestamp(row["released"]) > self.args.as_of:
                    continue
                yield row
        return super().read(url, fx, **defaults)


def gaps(days):
    """Intervals with an intervening weekday. The market calendar determines actual gaps."""
    for a, b in zip(days, days[1:]):
        first = date.fromisoformat(a) + timedelta(days=1)
        while first.weekday() >= 5:
            first += timedelta(days=1)
        if first < date.fromisoformat(b):
            yield a, b


CHECKS = {
    "XA-JP10": "核对财务省英文当期、历史及日文表。查下一营业日实际公开时刻，勿用惯例代填。",
    "XA-SPREAD": "分别核对两国 10 年收益率的末日和时间。仅取共同交易日，不用上一日补齐。",
    "XA-USDJPY": "查日银当日 PDF 与发布目录，核东京 17 时买价。缺日改用 ECB 同快照两条汇率。",
    "XA-OIL": "核对 EIA 日表的 Release Date 和报价日。Next Release Date 仅为预告，缺日留空。",
    "XA-GOLD": "仅核 LBMA Gold PM USD。检查伦敦定价日历和同基准可见日表，上午价不可代填。",
    "XA-SILVER": "仅核 LBMA Silver Price USD。检查伦敦定价日历和同基准可见日表，空白不补值。",
    "XA-MOVE": "核 Investing 与 EODData 的 MOVE 收盘，不跨断档连线。查无当期值时保留历史及检索说明。",
    "XA-SLOPE": "核实同一交易日两端的美债收益率及各自可得时间，不跨休市日配对。",
}


def coverage(reader, rows):
    """Report actual series bounds separately from the requested window and any component rows."""
    result = {}
    assigned = {m: task for task in reader.browser_tasks for m in task["metrics"]}
    for m in sorted(reader.wanted - reader.blocked):
        series = [r for r in rows if r["metric"] == m and r["role"] != "input"]
        days = sorted(r["period"] for r in series)
        info = dict(count=len(days), requested=reader.target(m), first=days[0] if days else None,
                    last=days[-1] if days else None, gaps=list(gaps(days)),
                    current=next((r["period"] for r in series if r["role"] == "current"), None),
                    missing_releases=[r["period"] for r in series if not r.get("released")],
                    day_bounds=[r["period"] for r in series if r.get("precision") == "day"])
        result[m] = info
        action = CHECKS.get(m)
        if m in audit.OAS:
            info.update(allowed_first=str(global_rules.oas_first(reader.end)), allowed_last=str(reader.end))
            action = "仅核纽约截止日滚动三年内 FRED 同序列，保留实际起止和空档。原始百分数转基点。"
        if m == "XA-OIL" and series:
            info.update({field: series[-1][field] for field in ("edition_day", "next_edition") if field in series[-1]})
            if info.get("next_edition") and info["next_edition"] <= str(reader.end):
                reader.issues[m+"/next"] = "预告更新日已到，请核实 EIA 有无新版日表，勿以前一版代填"
        if m in reader.input_last:
            info["input_last"] = reader.input_last[m]
        if m in reader.sessions and reader.sessions[m] and info["gaps"]:
            confirmed = {str(day) for day in reader.sessions[m]}
            info["gaps"] = [(a, b) for a,b in info["gaps"] if any(a < d < b for d in confirmed)]
        if info["gaps"]:
            reader.issues[m+"/gaps"] = f"有 {len(info['gaps'])} 段跨工作日间隔，核对休市和缺期，不跨断档连线"
        if info["day_bounds"]:
            reader.issues[m+"/precision"] = "仅核到日期，日末上界不能用于日内判断"
        if info["current"] and not any(k == m or k.startswith(m+"/") for k in reader.issues):
            continue
        route = reader.routes[m]
        pages = [route.get("source"), route.get("fallback"), *route.get("review_pages", [])]
        if series:
            pages.append(series[-1].get("source"))
        if m == "XA-JP10":
            pages.append(jp.YIELD_JA)
        if m == "XA-USDJPY":
            pages.extend(u for u in reader.issues if u.startswith(jp.BOJ) and u.endswith(".pdf"))
        for code in route.get("inputs", []):
            pages.append(reader.routes[code]["source"])
        task = assigned.get(m)
        if not task:
            task = dict(metrics=[m], source=route.get("source"), fallback=route.get("fallback"),
                        inputs=route.get("inputs", []), action=action or route.get("action") or
                        "核对原始日表、交易日历和实际发布版本，必要时用 --file 回读同一来源。")
            reader.browser_tasks.append(task)
        task["public_pages"] = list(dict.fromkeys(filter(None, pages)))
        if info["missing_releases"] or info["day_bounds"]:
            task["action"] += "核实原始行报价与实际公开时间后可用 --market-times 回读，派生项只补分量。"
    return result
