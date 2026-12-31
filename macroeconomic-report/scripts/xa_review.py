"""Reconcile dated market evidence with already collected quotes and expose coverage."""
from __future__ import annotations

import re
from datetime import date, timedelta
from hashlib import sha256
from zoneinfo import ZoneInfo

if __package__:
    from . import market_timing, global_rules, index_sessions, jp_sources as jp, policy_rules, validate_report as audit
    from .policy_tables import csv_rows
else:
    import market_timing
    import global_rules
    import index_sessions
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
    times, alternatives = {}, {}
    for row in csv_rows(data):
        extended = "time_kind" in row
        suffix = ",time_kind,time_source" if extended else ""
        if list(row) not in [(TIME_FIELDS + opt + suffix).split(",") for opt in ("",",sha256")]:
            raise ValueError("expected " + TIME_FIELDS)
        metric, series, period, url = key(row)
        day = date.fromisoformat(period)
        if "sha256" in row and not re.fullmatch("[0-9a-f]{64}", row["sha256"]):
            raise ValueError("invalid market edition digest")
        if (metric not in allowed or not series or not row["unit"] or period != day.isoformat()
                or not audit.is_valid_public_url(url)[0]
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
        kind = market_timing.classification(release, row.get("time_kind"))
        source = row.get("time_source",url)
        if extended and (not row["time_kind"] or not audit.is_valid_public_url(source)[0]
                         or not policy_rules.public_route(metric,source)):
            raise ValueError("expected time evidence URL")
        group = alternatives.setdefault(key(row), [])
        point = dict(value=jp.t.numeric(row["value"]), unit=row["unit"], quote=quote,
                     release=release, digest=digest, edition=row.get("sha256"), kind=kind, source=source)
        if group and (not extended or point in group or any(
                group[0][field] != point[field] for field in ("value","unit","quote","edition"))):
            raise ValueError("duplicate or conflicting market evidence")
        group.append(point)
    for k, group in alternatives.items():
        proofs = {(v["release"],v["kind"],v["source"]): v for v in group}
        times[k] = proofs[market_timing.preferred(proofs)]
    if not times:
        raise ValueError("empty market timing file")
    return times


def annotate(row, times, matched, edition=None):
    """Require matching raw values, any existing quote clock and any dated edition."""
    if not times or row.get("source_type") == "derived" or key(row) not in times:
        return row
    checked = times[key(row)]
    quote = audit.timestamp(row.get("quoted"))
    release = checked["release"]
    zone = audit.market_zone(row["metric"], [row["source"]], release)
    if (checked["edition"] and checked["edition"] != edition
            or checked["value"] != jp.t.numeric(row["value"]) or checked["unit"] != row["unit"]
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
    out = dict(row, released=release.isoformat(), precision=market_timing.KINDS[checked["kind"]],
               time_kind=checked["kind"], time_source=checked["source"],
               time_review_sha256=checked["digest"])
    if checked["quote"] and not quote:
        out["quoted"] = checked["quote"].isoformat()
    return out


def edition(row, evidence):
    """Use the provider evidence digest for CLI data and the raw receipt for public data."""
    return (row.get("attrs", {}).get("evidence-sha256")
            or evidence.get(row.get("evidence", row.get("source")), {}).get("sha256"))


def time_review(rows, evidence):
    pending = {}
    for r in rows:
        if not r.get("source") or r.get("source_type") == "derived":
            continue
        if r.get("released") and r.get("precision") not in {"day","upper"}:
            continue
        record = {k: r.get(k, "") for k in TIME_FIELDS.split(",")}
        record["released"] = ""  # day upper bounds must not round-trip as observed timestamps
        if digest := edition(r, evidence):
            record["sha256"] = digest
        record.update(time_kind="", time_source="")
        pending[key(r)] = record
    return list(pending.values())


def calendar(path, allowed, cutoff):
    """Explicitly reviewed closures or dates due as of the cutoff. No network reads."""
    if not path:
        return {}
    with path.open("rb") as f:
        raw = f.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("oversized calendar")
    out = {}
    for row in csv_rows(raw):
        if list(row) != ["metric","period","state","source"]:
            raise ValueError("wrong market calendar columns")
        m, p, state, url = row.values()
        day = date.fromisoformat(p)
        zone = audit.market_zone(m, [url], cutoff)
        if (m not in allowed or str(day) != p or day > cutoff.astimezone(zone).date()
                or state not in {"closed","due"} or p in out.get(m, {})
                or not audit.is_valid_public_url(url)[0] or not policy_rules.public_route(m,url)):
            raise ValueError("invalid or duplicate market calendar entry")
        out.setdefault(m,{})[p] = {"state":state, "source":url}
    if not out:
        raise ValueError("empty calendar")
    return out


def due(calendar):
    return max((p for p,x in calendar.items() if x["state"] == "due"), default=None)


def unexplained(metric, pair, calendar, sessions=None):
    start, last = map(date.fromisoformat, pair)
    start += timedelta(days=1)
    while start < last:
        mark = calendar.get(str(start), {}).get("state")
        if mark == "due":
            return True
        if mark != "closed" and start.weekday() < 5:
            if sessions and min(sessions) <= start <= max(sessions):
                if start in sessions:
                    return True
            elif metric not in index_sessions.CLOSED or index_sessions.session(metric, start) != "CLOSED":
                return True
        start += timedelta(days=1)
    return False


class JapanReader(jp.Reader):
    """Check a documented BOJ release before the day-only cutoff in the regional reader."""
    def read(self, url, parser, published=None, **defaults):
        if parser is not jp.t.usd or not self.args.times or not published:
            return super().read(url, parser, published, **defaults)

        def fx(raw):
            for r in parser(raw):
                row = annotate(dict(r, source=url, publication_day=str(published)), self.args.times, set(),
                               sha256(raw).hexdigest())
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
    "XA-JP10": "核对财务省日英文当期及历史四表。查下一营业日实际公开时刻，勿用惯例代填。",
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
                    day_bounds=[r["period"] for r in series if r.get("precision") in {"day","upper"}])
        result[m] = info
        action = CHECKS.get(m)
        if m in audit.OAS:
            info.update(allowed_first=str(global_rules.oas_first(reader.end)), allowed_last=str(reader.end))
            action = "仅核纽约截止日滚动三年内 FRED 同序列，保留实际起止和空档。原始百分数转基点。"
        if m == "XA-OIL" and series:
            info.update({field: series[-1][field] for field in ("edition_day", "next_edition") if field in series[-1]})
            if info.get("next_edition") and info["next_edition"] <= str(reader.end):
                reader.issues[m+"/next"] = "预告更新日已到，请核实 EIA 有无新版日表，勿以前一版代填"
        if m in reader.expected_closes:
            info["expected_last"] = reader.expected_closes[m]
        if m in reader.input_last:
            info["input_last"] = reader.input_last[m]
        calendar_rows = reader.args.calendar.get(m, {})
        if calendar_rows:
            info["calendar"] = calendar_rows
        info["gaps"] = [pair for pair in info["gaps"]
                        if unexplained(m, pair, calendar_rows, reader.sessions.get(m))]
        if info["gaps"]:
            reader.issues[m+"/gaps"] = f"有 {len(info['gaps'])} 段跨工作日间隔，核对休市和缺期，不跨断档连线"
        if info["day_bounds"]:
            reader.issues[m+"/precision"] = "仅核到日期或观测上界，不能用于日内判断"
        info["time_pending"] = bool(info["missing_releases"] or info["day_bounds"])
        if series:
            last = max(series, key=lambda r:r["period"])
            zone = audit.market_zone(m, [last.get("source", jp.ECB)], reader.args.as_of)
            local_end = reader.args.as_of.astimezone(zone).date()
            info["age_days"] = (local_end - date.fromisoformat(days[-1])).days
            if (not info.get("expected_last") and m not in {"XA-OIL", "XA-SPREAD", "XA-SLOPE"}
                    and unexplained(m, (days[-1], str(local_end)), calendar_rows, reader.sessions.get(m))):
                reader.issues.setdefault(m+"/lag", f"末期 {days[-1]} 后仍有未核工作日，核休市及版次滞后")
        if info["current"] and not any(k == m or k.startswith(m+"/") for k in reader.issues):
            continue
        route = reader.routes[m]
        pages = [route.get("source"), route.get("fallback"), *route.get("review_pages", [])]
        if series:
            pages.append(series[-1].get("source"))
        if m == "XA-JP10":
            pages.extend([jp.YIELD_JA, jp.YIELD_JA_ARCHIVE])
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
