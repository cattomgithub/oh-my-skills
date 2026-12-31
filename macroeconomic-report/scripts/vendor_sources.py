#!/usr/bin/env python3
"""Bounded, personal, read-only macro candidates. Keep unknown periods and scheduled events out of actuals."""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from . import collection_runtime, vendor_cli, vendor_rules as rules, validate_report, policy_math, fedwatch
else:
    import collection_runtime
    import vendor_cli
    import vendor_rules as rules
    import validate_report
    import policy_math
    import fedwatch


ERRORS = (ValueError, TypeError, LookupError, ArithmeticError, OSError, OverflowError, AttributeError)
DEPENDENCIES = {"CN-PRICEGAP": {"CN-CPI", "CN-PPI"}, "CN-MGAP": {"CN-M1", "CN-M2"},
                "EU-CORRIDOR": {"EU-DFR", "EU-MRO"}, "US-NET": {"US-WALCL"},
                "US-EFFR-IORB": {"US-EFFR", "US-IORB"}, "US-SOFR-EFFR": {"US-EFFR"},
                "US-SOFR-IORB": {"US-IORB"}}
EXTRAS = {"JP-LEAD", "JP-COINC", "JP-WATCH"}
ALL = rules.MACRO | rules.NEWS.keys()


def plan(wanted):
    out = {}
    for m in sorted(wanted & ALL):
        order = ("lead" if m in rules.NEWS else "supplement" if m in rules.SUPPLEMENT else "primary")
        out[m] = dict(futu=order, calendar=[i.id for i in rules.CALENDAR.values() if i.metric == m],
                      history=[k for k, entry in rules.HISTORY.items() if entry[0] == m],
                      original="fallback+supplement" if order == "primary" else "primary")
    return out


def provenance(provider_id, raw, digest, item):
    return {"provider": "futu", "provider-id": provider_id, "provider-value": str(raw),
            "evidence-sha256": digest, "item": item}


def event_row(item, spec, retrieved, digest, cutoff):
    """An ID selects semantics. Country and the pinned label detect upstream reassignments."""
    key, event = rules.calendar_key(item["detail_url"])
    if (key != spec.id or item.get("item_type") != "ECONOMIC_DATA"
            or item.get("country") != spec.country or item.get("timestamp") != event
            or item.get("title") != spec.title):
        raise ValueError("calendar identity changed")
    at = datetime.fromtimestamp(event, timezone.utc).astimezone(rules.SH)
    seen = datetime.fromisoformat(retrieved)
    actual = item.get("actual")
    forecast = actual in (None, "", "--")
    if forecast:
        if not (spec.survey == "yes" and seen < at and item.get("consensus") not in (None, "", "--")):
            return None
    elif at > min(cutoff, seen):
        return None
    raw = item["consensus" if forecast else "actual"]
    attrs = provenance(key, raw, digest, "consensus" if forecast else "actual")
    if spec.vintage != "-":
        attrs["vintage"] = spec.vintage
    if forecast:
        attrs.update(observed=retrieved, scheduled=at.isoformat())
    period = None
    # Most calendar records have NO reference period. Never use publication month minus one.
    if spec.frequency == "D" and spec.metric not in rules.EFFECTIVE and not forecast:
        area = rules.NY if spec.metric.startswith("US-") else rules.SH
        period = str(at.astimezone(area).date())
    row = dict(metric=spec.metric, series=spec.series, period=period, frequency=spec.frequency,
               value=rules.number(raw, spec.factor), unit=spec.unit, source=item["detail_url"],
               source_type="secondary", access="personal-authorized", retrieved=retrieved,
               event_time=at.isoformat(), attrs=attrs, name=spec.verified_label,
               role="consensus" if forecast else "input" if key in rules.INPUT_ONLY else
                    "history" if spec.metric in EXTRAS else "candidate")
    if spec.metric == "CN-M1" and at.date() >= date(2025, 2, 1):
        row["review_basis"] = "核实新口径后标 basis=M1-2025"
    if forecast:
        # Proof of availability by observation, not an invented poll publication or freeze time.
        row.update(released=retrieved, pending=seen > cutoff, needs_survey_review=True)
    elif at.time().isoformat() != "00:00:00":
        row["released"] = at.isoformat()
    return row


def calendar(client, wanted, start, end, cutoff, issues):
    result = {}
    while start <= end:
        stop = min(start + timedelta(days=30), end)
        cursor, seen = "", set()
        for _ in range(40):
            opts = ["--begin-date", start, "--end-date", stop, "--page-size", 100]
            if cursor:
                opts.extend(["--page-flag", cursor])
            data, digest, retrieved = client.futu("economic-calendar-list", *opts)
            for item in data["data"]["items"]:
                try:
                    key, event = rules.calendar_key(item.get("detail_url", ""))
                except ValueError:
                    continue  # unrelated indicator, never reconstruct its ID from a name
                spec = rules.CALENDAR[key]
                if spec.metric not in wanted:
                    continue
                identity = key, event
                try:
                    row = event_row(item, spec, retrieved, digest, cutoff)
                    if row is None:
                        continue
                    if identity in result:
                        prior = result[identity]
                        if prior and (prior["value"], prior["role"]) == (row["value"], row["role"]):
                            continue
                        raise ValueError("ambiguous release")
                    result[identity] = row
                except ERRORS:
                    issues[f"{key}/{event}"] = "日历身份、数值或同一时刻多期记录待核，回查原件"
                    result[identity] = None
            paging = data["pagination"]
            if paging.get("completed") is True:
                break
            cursor = paging.get("page_flag")
            if not re.fullmatch(r"\d{1,32}", str(cursor)) or cursor in seen:
                raise ValueError("invalid calendar cursor")
            seen.add(cursor)
        else:
            raise ValueError("calendar page limit")
        start = stop + timedelta(days=1)
    return [r for r in result.values() if r]


def history(client, key, cutoff, n):
    metric, series, unit, freq, factor = rules.HISTORY[key]
    data, digest, retrieved = client.futu("macro-indicator-history", "--indicator-id", key, "--max-count", n)
    rows = []
    for item in data:
        if item.get("value") in ("", None, "--"):
            continue
        if item.get("unit_type") != ("PERCENT" if unit == "%" else "VALUE"):
            raise ValueError("history unit mismatch")
        day = date.fromisoformat(item["data_time"])
        released = datetime.strptime(item["release_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=rules.SH)
        if released > min(cutoff, datetime.fromisoformat(retrieved)):
            continue
        if (day > released.date() or freq == "Q" and (day.month not in (1, 4, 7, 10) or day.day != 1)
                or freq == "M" and day.day != 1 or metric == "US-WALCL" and day.weekday() != 2
                or freq == "W" and day.weekday() != 5):
            raise ValueError("history period mismatch")
        period = {"M": str(day)[:7], "Q": f"{day.year}Q{(day.month+2)//3}"}.get(freq, str(day))
        rows.append(dict(metric=metric, series=series, period=period, frequency=freq, unit=unit,
                         value=rules.number(item["value"], factor), released=released.isoformat(),
                         role="input" if key == "1003000013" else "candidate",
                         source=rules.history_url(key), retrieved=retrieved,
                         access="personal-authorized", source_type="secondary",
                         attrs=provenance(key, item["value"], digest, "value")))
    return rows


def match_periods(events, records):
    """Only match an identical event with an unambiguous period and the same normalized value."""
    by_event = {}
    for r in records:
        by_event.setdefault((r["metric"], r["series"], r["released"]), []).append(r)
    for r in events:
        matches = by_event.get((r["metric"], r["series"], r["event_time"]), [])
        if not r["period"] and r["role"] != "consensus" and len(matches) == 1:
            if Decimal(r["value"]) == Decimal(matches[0]["value"]):
                r["period"] = matches[0]["period"]
            else:
                r["discrepancy"] = "核对精度和发布版本"


# Only same-release panels. A coincident date or common country by itself is insufficient.
PANELS = ({"75","91","76","871","89","88","92","90"}, {"534","541"}, {"531","535"},
          {"540","537","1013"}, {"545","547"}, {"1416","1417"}, {"549","548"},
          {"234","230","232","233"}, {"211","214","212","213","775"}, {"336","335","334"},
          {"616","312"}, {"731","337"}, {"8146","333"}, {"327","326","328","329"},
          {"930","759"}, {"764","622"}, {"395","753"}, {"198","912","913"},
          {"208","8088","8089"}, {"129","130","131","132","133","134"},
          {"105","106","107","108","109","110"})


def bind_panels(events, issues):
    batches = defaultdict(list)
    for row in events:
        key = row["attrs"]["provider-id"]
        group = next((i for i, ids in enumerate(PANELS) if key in ids), None)
        if group is not None and row["role"] != "consensus":
            batches[group, row["event_time"]].append(row)
    for (_, stamp), rows in batches.items():
        periods = {r["period"] for r in rows if r["period"]}
        if len(periods) == 1:
            for r in rows:
                if not r["period"] and not r.get("discrepancy"):
                    r["period"] = next(iter(periods))
                    r["period_from_panel"] = True
                    if r["metric"] in rules.EFFECTIVE:
                        r["attrs"]["effective"] = r["period"]
        elif periods:
            issues[stamp] = "同一发布各项统计期不一致，逐项核原表"


def reviewed_events(path, events):
    """A reviewed publication calendar may supply reference periods but never overwrite the API value."""
    by_url = {e["source"]: e for e in events}
    seen = set()
    with path.open(encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != ["indicator_id", "event_time", "metric", "series", "unit", "period"]:
            raise ValueError("invalid event map columns")
        for item in reader:
            key = item["indicator_id"]
            url = rules.calendar_url(key, item["event_time"])
            if url in seen or url not in by_url:
                raise ValueError("unmatched or duplicate event")
            seen.add(url)
            row, spec = by_url[url], rules.CALENDAR[key]
            p = item["period"]
            if (row["period"] and row["period"] != p or
                    any(row[k] != item[k] for k in ("metric", "series", "unit"))):
                raise ValueError("conflicting event binding")
            at = datetime.fromisoformat(row["event_time"])
            if not rules.period_ok(spec.metric, spec.frequency, p, at, row["role"]):
                raise ValueError("wrong period or event date")
            if spec.metric in rules.EFFECTIVE:
                row["attrs"]["effective"] = p
            row["period"] = p
            row["period_reviewed"] = True


def prior_surveys(path, wanted, cutoff, watch=None):
    """Re-use only an earlier, unannounced event snapshot from this collector."""
    with path.open("rb") as f:
        payload = f.read(16_000_001)
    if len(payload) > 16_000_000:
        raise ValueError("oversized snapshot")
    data = json.loads(payload)
    result = []
    saved = data.get("policy", {}).get("US-FEDWATCH")
    if watch is not None and "US-FEDWATCH" in wanted and saved:
        digest, observed = saved["evidence_sha256"], saved["observed"]
        receipt = data["evidence"][digest]
        when = datetime.fromisoformat(observed)
        if (saved["source"] != rules.WATCH or saved["retrieved"] != observed or
                receipt != dict(provider="futu", command="macro-fed-watch-target-rate", retrieved=observed)):
            raise ValueError("invalid saved FedWatch metadata")
        if when <= cutoff and saved["meeting"] >= cutoff.astimezone(rules.NY).date().isoformat():
            records = []
            for key, value in saved["probabilities_pct"].items():
                match = re.fullmatch(r"(\d+)-(\d+)bp", key)
                if not match:
                    raise ValueError("invalid saved bin")
                a, b = (Decimal(v)/100 for v in match.groups())
                records.append(dict(meeting_date=saved["meeting"], probability=value, target_range=f"{a}-{b}%"))
            rebuilt = fedwatch.distribution(records, digest, observed, cutoff)
            if rebuilt["ranges"] != saved["ranges"] or rebuilt["modal_range"] != saved["modal_range"]:
                raise ValueError("invalid archived FedWatch distribution")
            watch.append(rebuilt)
    for item in data["consensus_snapshots"]:
        key, event = rules.calendar_key(item["source"])
        spec = rules.CALENDAR[key]
        if spec.metric not in wanted:
            continue
        attrs = item["attrs"]
        digest = attrs["evidence-sha256"]
        observed = attrs["observed"]
        proof = data["evidence"][digest]
        if (spec.survey != "yes" or item.get("role") != "consensus" or attrs["item"] != "consensus"
                or proof["provider"] != "futu" or proof["command"] != "economic-calendar-list"
                or proof["retrieved"] != observed or item["retrieved"] != observed
                or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or datetime.fromisoformat(observed) > cutoff):
            raise ValueError("invalid archived survey")
        row = event_row(dict(item_type="ECONOMIC_DATA", detail_url=item["source"], timestamp=event,
                             title=spec.title, country=spec.country, consensus=attrs["provider-value"]),
                        spec, observed, digest, cutoff)
        if not row or row["value"] != item["value"] or row["attrs"] != attrs or item["metric"] != spec.metric:
            raise ValueError("late or changed survey")
        result.append(row)
    return result


def dot_counts(client):
    data, digest, retrieved = client.futu("macro-fed-watch-dot-plot")
    grids = {}
    for item in data:
        year, rate, n = str(item["year"]), rules.decimal(item["rate"]), item["vote_count"]
        grid = grids.setdefault(year, {})
        if (not re.fullmatch(r"20\d\d", year) or rate in grid or type(n) is not int or not 0 <= n <= 100):
            raise ValueError("invalid SEP grid")
        grid[rate] = n
    if not grids:
        raise ValueError("empty SEP grid")
    return [dict(horizon=y, counts={str(k): v for k, v in grid.items()},
                 statistics={k: str(v) for k, v in policy_math.dots(grid).items()},
                 source=rules.DOTS, sha256=digest, retrieved=retrieved,
                 review="补证 SEP 发布版次、人数和缺少年份，不用 current_rate 替代政策区间")
            for y, grid in grids.items()]


def leads(client, metric, cutoff):
    keyword = rules.NEWS[metric]
    data, digest, retrieved = client.futu("search", keyword, "--type", "news", "--page-size", 5,
                                          "--sort-type", "TIME")
    for item in data.get("items", []):
        url = urlsplit(item.get("url", ""))
        if not (url.netloc == "news.futunn.com" and url.scheme == "https"
                and re.fullmatch(r"/(post|flash)/\d+", url.path)):
            continue
        at = datetime.fromtimestamp(item["publish_time"]/1000, timezone.utc)
        if at <= cutoff:
            yield dict(metric=metric, title=item["title"][:180], published=at.isoformat(),
                       source="https://news.futunn.com"+url.path, retrieved=retrieved, sha256=digest)


def collect(client, wanted, cutoff, days=90, n=6, upcoming=14, news=True, event_map=None, snapshots=()):
    routes = plan(wanted)
    issues, rows, forecasts, links, policy = {}, [], [], [], {}
    def read(key, fn):
        try:
            return fn()
        except ERRORS as exc:
            issues[key] = exc.args[0] if isinstance(exc, vendor_cli.Unavailable) else "不可用或口径异常，回到原来源"
            return []

    if "US-FEDWATCH" in wanted:
        policy["US-FEDWATCH"] = read("US-FEDWATCH", lambda: fedwatch.futu_snapshot(client, cutoff))
    if "US-DOTS" in wanted:
        policy["US-DOTS"] = read("US-DOTS", lambda: dot_counts(client))
    day = cutoff.astimezone(rules.SH).date()
    events = []
    if any(v["calendar"] for v in routes.values()):
        events = read("calendar", lambda: calendar(client, wanted, day-timedelta(days=days-1),
                                                    day+timedelta(days=upcoming), cutoff, issues))
    for entry in routes.values():
        for key in entry["history"]:
            rows.extend(read(key, lambda: history(client, key, cutoff, n)))
    match_periods(events, rows)
    if event_map:
        reviewed_events(event_map, events)
    bind_panels(events, issues)
    archived_watch = []
    for path in snapshots:
        for prior in prior_surveys(path, wanted, cutoff, archived_watch):
            same = next((e for e in events if e["source"] == prior["source"]), None)
            if same:
                prior["period"] = same["period"]
            forecasts.append(prior)
            client.evidence[prior["attrs"]["evidence-sha256"]] = dict(
                command="economic-calendar-list", provider="futu", retrieved=prior["retrieved"])
    if archived_watch:
        latest = max(archived_watch, key=lambda w: datetime.fromisoformat(w["observed"]))
        if not policy.get("US-FEDWATCH") or policy["US-FEDWATCH"]["after_cutoff"]:
            policy["US-FEDWATCH"] = latest
            client.evidence[latest["evidence_sha256"]] = dict(
                provider="futu", command="macro-fed-watch-target-rate", retrieved=latest["observed"])
    for r in events:
        (forecasts if r["role"] == "consensus" else rows).append(r)
    if news:
        for m in sorted(wanted & rules.NEWS.keys()):
            links.extend(read(m, lambda: list(leads(client, m, cutoff))))
    for r in rows:
        r["priority"] = routes[r["metric"]]["futu"]
        if r["metric"] in rules.EFFECTIVE and r["period"] and r["period"] > str(cutoff.astimezone(
                rules.NY if r["metric"] == "US-IORB" else ZoneInfo("Europe/Brussels")).date()):
            r["not_yet_effective"] = True
            r["role"] = "input"
    available = {r["metric"] for r in rows if r["role"] != "input" and r["period"] and r.get("released")}
    needs_period = sorted({r["metric"] for r in rows if not r["period"]})
    fallback = sorted(wanted - available - rules.NEWS.keys() - {m for m, p in policy.items() if p})
    if policy.get("US-FEDWATCH") and policy["US-FEDWATCH"]["after_cutoff"]:
        fallback = sorted(set(fallback) | {"US-FEDWATCH"})
    return dict(candidate_only=True, routes=routes, as_of=cutoff.isoformat(), rows=rows,
                consensus_snapshots=forecasts, policy=policy, news_leads=links, fallback=fallback,
                needs_period=needs_period,
                issues=issues, evidence=client.evidence, needs_web_check=True,
                review="逐项核版本、单位和统计期。日历时间不是统计期。预期只用事前已留存快照。新闻只寻原件。")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--catalog", action="store_true")
    p.add_argument("--preflight", action="store_true", help="only probe local CLI authentication")
    p.add_argument("--manifest", type=Path)
    p.add_argument("--purpose", choices=["general", "personal-education"])
    p.add_argument("--as-of")
    p.add_argument("--metrics", nargs="+", choices=sorted(ALL))
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--upcoming", type=int, default=14)
    p.add_argument("--periods", type=int, default=6)
    p.add_argument("--no-news", action="store_true")
    p.add_argument("--event-map", type=Path, help="reviewed event-to-period CSV")
    p.add_argument("--snapshot", type=Path, action="append", default=[], help="prior survey and FedWatch evidence")
    args = p.parse_args()
    if args.catalog:
        print(json.dumps(plan(set(ALL)), ensure_ascii=False, indent=2))
        return
    if not (1 <= args.days <= 366 and 0 <= args.upcoming <= 45 and 1 <= args.periods <= 100):
        p.error("expected 1–366 days, 0–45 upcoming days and 1–100 periods")
    if args.manifest:
        if args.purpose or args.as_of:
            p.error("purpose and cutoff already frozen")
        if __package__:
            from . import codex_collect
        else:
            import codex_collect
        manifest = codex_collect._read_manifest(args.manifest)
        scope = manifest["scope"]
        allowed = set(manifest["expected_metrics"]) | set(scope.get("supplements", []))
        allowed.update(*[v for m, v in DEPENDENCIES.items() if m in allowed])
        if args.metrics and not set(args.metrics) <= allowed:
            p.error("outside frozen scope")
        wanted = set(args.metrics) if args.metrics else allowed & ALL
        purpose, cutoff = scope.get("purpose"), validate_report.timestamp(scope["asOf"])
    else:
        purpose, wanted = args.purpose, set(args.metrics or ALL)
        cutoff = validate_report.timestamp(args.as_of) if args.as_of else vendor_cli.now()
    if purpose != "personal-education" or not cutoff:
        p.error("requires personal-education and a zoned cutoff")
    client = vendor_cli.Client()
    if args.preflight:
        if not args.manifest:
            p.error("preflight requires a personal frozen manifest")
        status = client.preflight()
        print(json.dumps(dict(task=manifest["task"], lock=manifest["lock"], providers=status,
                              checked_at=vendor_cli.now().isoformat(), sandbox=collection_runtime.macos_sandbox())))
        return 0 if all(s=="ready" for s in status.values()) else 2
    if args.manifest:
        for item in manifest.get("snapshots", ()):
            if item["kind"] in {"watch","calendar"}:
                path = args.manifest.resolve().parents[1]/"evidence"/item["file"]
                if path not in args.snapshot:
                    args.snapshot.append(path)
    try:
        result = collect(client, wanted, cutoff, args.days, args.periods, args.upcoming,
                         not args.no_news, args.event_map, args.snapshot)
    except ERRORS:
        p.error("invalid event map or survey snapshot")
    result["provider_status"] = client.status
    result["sandbox"] = collection_runtime.macos_sandbox()
    if not args.manifest and not args.as_of:
        # Unfrozen diagnostics can attest only to what was seen by the end of this run.
        result["as_of"] = vendor_cli.now().isoformat()
        if result["policy"].get("US-FEDWATCH"):
            result["policy"]["US-FEDWATCH"]["after_cutoff"] = False
            result["fallback"] = [m for m in result["fallback"] if m != "US-FEDWATCH"]
        for r in result["consensus_snapshots"]:
            r["pending"] = False
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    return 2 if result["issues"] or result["fallback"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
