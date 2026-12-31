#!/usr/bin/env python3
"""Collect public and authorized private-study cross-asset candidates, never publication attestations."""
from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

if __package__:
    from . import global_rules as rules, jp_sources as jp, policy_data, policy_rules, us_calculate
    from . import collection_runtime, index_sessions, vendor_cli, vendor_rules, vendor_markets
    from . import validate_report as audit, xa_iron, xa_markets, xa_review, xa_tables as tables
else:
    import collection_runtime
    import index_sessions
    import vendor_cli
    import vendor_rules
    import vendor_markets
    import global_rules as rules
    import jp_sources as jp
    import policy_data
    import policy_rules
    import us_calculate
    import validate_report as audit
    import xa_iron
    import xa_markets
    import xa_review
    import xa_tables as tables


REAL = jp.TREASURY.replace("daily_treasury_yield", "daily_treasury_real_yield")
ECB_HISTORY = jp.ECB.replace("-90d", "")
CBOE = "https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
EIA = "https://www.eia.gov/dnav/pet/hist/rwtcd.htm"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
PAIRS = {m: pair for m, pair in us_calculate.PAIRS.items() if m.startswith("XA-")}
NY = ZoneInfo("America/New_York")
JAPAN = {"XA-JP10": "yields", "XA-NIKKEI": "nikkei", "XA-USDJPY": "fx"}
GRANTS = {m for m in policy_rules.PERSONAL_GRANTS if m.startswith("XA-")}
LIMIT = 32_000_000


def fred_url(metric, end, count):
    first = end - timedelta(days=count * 2 + 14)
    if metric in audit.OAS:
        first = max(first, rules.oas_first(end))
    return FRED + rules.FRED[metric] + f"&cosd={first}&coed={end}", first


def catalog(end=None, count=3):
    end = end or datetime.now(NY).date()
    result = {m: dict(inputs=list(pair), unit="bp") for m, pair in PAIRS.items()}
    for m in ("XA-US2", "XA-US10", "XA-TIPS"):
        result[m] = dict(source=(REAL if m == "XA-TIPS" else jp.TREASURY)+str(end.year), unit="%")
    for m, group in JAPAN.items():
        result[m] = dict(source=jp.ROUTES[group], fallback=jp.FALLBACK[group])
    result["XA-EURUSD"] = dict(source=jp.ECB, fallback=ECB_HISTORY, unit="美元/欧元")
    result["XA-OIL"] = dict(source=EIA, series="RWTCD", unit="美元/桶")
    result[xa_iron.METRIC] = dict(source=xa_iron.URL, cross_check=xa_iron.DELAYED,
                                  series=xa_iron.SERIES, unit="元/吨", action=xa_iron.REVIEW)
    for m, series in rules.FRED.items():
        url, _ = fred_url(m, end, count)
        result[m] = dict(source=url, series=series, unit="bp" if m in audit.OAS else "点", source_type="secondary")
    result["XA-VIX"].update(source=CBOE, source_type="public", fallback=fred_url("XA-VIX", end, count)[0])
    result.update(xa_markets.catalog())
    for m in GRANTS:
        result[m]["access"] = "personal-authorized"
    for m, entry in result.items():
        if m in rules.CONTEXT:
            entry["research"] = rules.CONTEXT[m]
        if m in PAIRS:
            entry["source_type"] = "derived"
        else:
            entry.setdefault("access", "free-anonymous")
            entry.setdefault("source_type", "public")
    for m, (symbol, *_) in vendor_rules.MARKETS.items():
        result[m]["personal_primary"] = dict(symbol=symbol, source=vendor_rules.market_url(m),
                                             provider="fuyao" if m == "XA-CSI300" else "futu")
    result["XA-IRON"]["personal_fallback"] = "fuyao"
    return result


class Reader:
    def __init__(self, args):
        self.args = args
        self.wanted = set(args.metrics)
        self.end = args.as_of.astimezone(NY).date()
        self.n = args.periods
        self.routes = catalog(self.end, self.n)
        for m,(url,_) in args.fred_windows.items():
            self.routes[m]["fallback" if m == "XA-VIX" else "source"] = url
        self.blocked = (self.wanted & GRANTS if args.purpose != "personal-education" else set())
        self.codes = self.wanted - self.blocked
        for m in self.wanted & PAIRS.keys():
            self.codes.update(PAIRS[m])
        self.issues = {m: "本次未启用个人研究授权，不自动下载或导入" for m in self.blocked}
        self.cache, self.evidence, self.attempts = {}, {}, {}
        self.vendor = (vendor_cli.Client() if args.purpose == "personal-education"
                       and not args.offline and not args.no_vendors else None)
        self.sessions, self.covered = {}, set()
        self.input_last, self.expected_closes = {}, {}
        self.browser_tasks, self.rows = [], []

    def target(self, metric):
        if metric in vendor_markets.EQUITIES and self.args.rvol:
            return max(self.n, max(self.args.rvol)+1)
        return self.n

    def record(self, url, raw_bytes, method="browser"):
        if not 0 < len(raw_bytes) <= LIMIT:
            raise ValueError("empty or oversized quote document")
        self.evidence[url] = dict(method=method, sha256=sha256(raw_bytes).hexdigest(),
                                  retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        self.cache[url] = raw_bytes
        return raw_bytes

    def get(self, url):
        if url in self.cache:
            return self.cache[url]
        if url in self.args.files:
            with self.args.files[url].open("rb") as stream:
                return self.record(url, stream.read(LIMIT+1), "file")
        if self.args.offline:
            raise ValueError("not supplied offline")
        return self.record(url, policy_data.fetch(url), "GET")

    def fail(self, url, exc):
        self.attempts[url] = (f"HTTP {exc.code}" if hasattr(exc, "code") else
                              str(exc)[:140] if isinstance(exc, ValueError) else type(exc).__name__)

    def eligible(self, row):
        m, p = row["metric"], row["period"]
        if m not in self.codes:
            return False
        day = date.fromisoformat(p)
        if day.isoformat() != p:
            raise ValueError("non-canonical observation day")
        zone = ZoneInfo("Europe/Berlin") if m in {"XA-USDJPY", "XA-EURUSD"} else NY
        if row["series"] == "BOJ-17-BID":
            zone = jp.rules.JST
        elif m in audit.MARKET_ZONES:
            zone = ZoneInfo(audit.MARKET_ZONES[m])
        cutoff = self.args.as_of.astimezone(zone)
        if day > cutoff.date():
            return False
        if m in audit.OAS and day < rules.oas_first(self.end):
            return False
        quote, release = (audit.timestamp(row.get(k)) for k in ("quoted", "released"))
        if ((row.get("quoted") and not quote) or (row.get("released") and not release)
                or quote and quote.astimezone(zone).date() != day
                or release and release.astimezone(zone).date() < day or quote and release and quote > release):
            raise ValueError("invalid market timestamp")
        if day == cutoff.date() and not (quote or release):
            # Never infer an exact timestamp from the usual market calendar.
            self.issues.setdefault(m+"/cutoff", "同日缺少精确时间，核对收盘及版本可得时刻后方可入账")
        return not any(x and x > self.args.as_of for x in (quote, release))

    def add(self, url, rows, *, secondary=False):
        batch = []
        for row in rows:
            if not self.eligible(row):
                continue
            m = row["metric"]
            candidate = dict(row, source=url, retrieved=self.evidence[url]["retrieved"],
                             source_type="secondary" if secondary else "public",
                             access="personal-authorized" if m in GRANTS else "free-anonymous")
            if (m in rules.XA_SERIES or m in audit.OAS) and not rules.source_ok(m, candidate["source_type"], url):
                raise ValueError("unmatched authorized series source")
            batch.append(candidate)
        self.rows.extend(batch)
        return len(batch)

    def read(self, url, parser, secondary=False):
        try:
            added = self.add(url, parser(self.get(url)), secondary=secondary)
            if added:
                return added
            raise ValueError("no eligible observations")
        except jp.ERRORS as exc:
            self.fail(url, exc)
            return 0

    def treasury(self, real):
        prefix = REAL if real else jp.TREASURY
        codes = self.codes & ({"XA-TIPS"} if real else {"XA-US2", "XA-US10"})
        target = self.n + (10 if self.wanted & PAIRS.keys() else 0)
        for year in range(self.end.year, self.end.year - 2 - target // 240, -1):
            self.read(prefix+str(year), lambda data: tables.treasury(data, real))
            if all(sum(r["metric"] == m for r in self.rows) >= target for m in codes):
                break

    def fred(self, m):
        if m == "XA-VIX" and self.read(CBOE, tables.vix):
            return
        url, first = self.args.fred_windows.get(m, fred_url(m, self.end, self.n))
        self.read(url, lambda raw: tables.fred(raw, m, first, self.end), secondary=True)

    def japan(self):
        # Only the public market readers. Do not start e-Stat, regional reports or surveys.
        subset = (self.codes - self.covered) & JAPAN.keys()
        config = argparse.Namespace(**(vars(self.args) | {"metrics": sorted(subset)}))
        reader = xa_review.JapanReader(config)
        for m in sorted(subset):
            group = JAPAN[m]
            try:
                getattr(reader, group)()
            except jp.ERRORS as exc:
                reader.fail(reader.routes[group], exc)
        self.jgb_editions = reader.jgb_editions
        self.issues.update(reader.issues)
        self.attempts.update(reader.attempts)
        self.evidence.update(reader.evidence)
        self.cache.update(reader.cache)
        for r in reader.rows:
            if self.eligible(r):
                self.rows.append(r)

    def euro(self):
        if self.read(jp.ECB, tables.ecb) < self.n:
            self.read(ECB_HISTORY, tables.ecb)

    def csi_history(self):
        """Combine compatible daily observations; select() quarantines conflicting closes."""
        code = "XA-CSI300"
        if code not in self.codes:
            return
        if __package__:
            from . import snapshots
        else:
            import snapshots
        for path in self.args.csi_snapshots:
            rows, sessions = snapshots.csi_data(path.read_bytes(), self.args.as_of)
            current = self.sessions.setdefault(code, {})
            overlap = current.keys() & sessions.keys()
            if overlap:
                first, last = min(overlap), max(overlap)
                if ({d: v for d,v in current.items() if first<=d<=last} !=
                        {d: v for d,v in sessions.items() if first<=d<=last}):
                    raise ValueError("conflicting CSI 300 trading calendars")
            current.update(sessions)
            # Prefer the already evidenced observation over a later unclocked price.
            self.rows[:0] = list(rows.values())
        url = xa_markets.SOURCES[code]
        for path in self.args.csi_history:
            if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= LIMIT:
                raise ValueError("invalid CSI 300 original")
            raw = path.read_bytes()
            if url not in self.evidence:
                self.record(url,raw,"file")
            dropped = []
            points = xa_markets.index_rows(raw,code,self.sessions.get(code),self.args.as_of,dropped)
            self.add(url, xa_markets.by_cutoff(points,self.args.as_of,self.sessions.get(code)))
            self.excluded_tooltips = getattr(self,"excluded_tooltips",[])+dropped
            self.csi_files.append(sha256(raw).hexdigest())
        if code not in self.sessions or not self.sessions[code]:
            # Use only years with an explicit holiday list. Do not infer sessions from prices.
            days = [date.fromisoformat(r["period"]) for r in self.rows if r["metric"]==code]
            if days and all(y in index_sessions.CLOSED[code] for y in range(min(days).year,max(days).year+1)):
                first = min(days)
                known = (first+timedelta(days=i) for i in range((max(days)-first).days+1))
                self.sessions[code] = {d:"WHOLE" for d in known if index_sessions.session(code,d)=="WHOLE"}

    def fetch_all(self):
        if self.vendor:
            self.covered = vendor_markets.collect(self)
        remaining = self.codes - self.covered
        jobs = []
        if self.codes & {"XA-US2", "XA-US10"}:
            jobs.append((self.treasury, False))
        if "XA-TIPS" in self.codes:
            jobs.append((self.treasury, True))
        if "XA-OIL" in self.codes:
            jobs.append((self.read, EIA, tables.oil))
        if remaining & JAPAN.keys():
            jobs.append((self.japan,))
        jobs.extend((self.fred, m) for m in sorted(remaining & rules.FRED.keys()))
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(func, *args) for func, *args in jobs]
            if remaining & xa_markets.catalog().keys():
                xa_markets.collect(self)
            if xa_iron.METRIC in self.codes:
                xa_iron.collect(self)
            for future in futures:
                future.result()
        # Reuse the exact FX snapshot if the Japanese reader needed ECB crosses.
        if "XA-EURUSD" in self.codes:
            self.euro()

    def check_calendar(self, levels, latest):
        """Demote stale observations and dependent spreads without discarding history."""
        for m in self.codes & xa_markets.INDEXES:
            calendar = self.sessions.get(m)
            expected = index_sessions.expected(m, self.args.as_of, calendar)
            marks = self.args.calendar.get(m,{})
            while marks.get(str(expected),{}).get("state") == "closed":
                before = datetime.combine(expected, datetime.min.time(), audit.market_zone(m, [], self.args.as_of))
                expected = index_sessions.expected(m, before, calendar)
            self.expected_closes[m] = str(expected)
            if index_sessions.session(m, expected, calendar) == "UNKNOWN":
                self.issues[m+"/sessions"] = "缺交易日历，按工作日检查可能的缺期，须核实休市和特殊收盘"
            if m in latest and latest[m] < str(expected):
                self.issues[m+"/lag"] = f"应核收盘 {expected}，候选仅至 {latest[m]}，只作历史"
                latest[m] = None
        for m in self.codes:
            required = xa_review.market_timing.required(m, self.args.as_of, self.args.calendar.get(m, {}))
            if m in self.sessions and self.sessions[m] and m not in xa_markets.INDEXES:
                local = self.args.as_of.astimezone(vendor_rules.MARKETS[m][3])
                traded = [str(d) for d, state in self.sessions[m].items() if d < local.date() or
                          d == local.date() and local.strftime("%H:%M") >= vendor_rules.close_floor(m, d, state)]
                required = max([required or "", *traded])
            if required:
                self.expected_closes[m] = max(required, self.expected_closes.get(m, ""))
                if levels[m] and max(levels[m]) < required:
                    self.issues[m+"/lag"] = f"末期早于应有观测 {required}，仅作历史"
                    latest[m] = None
        for m in self.wanted & PAIRS.keys():
            if any(code in latest and latest[code] is None for code in PAIRS[m]):
                latest[m] = None
                self.issues[m+"/lag"] = "原始分量存在已确认的滞后，利差只作历史"

    def select(self):
        """Keep N observations plus the exact input closure of every derived row."""
        levels = defaultdict(dict)
        conflicts = set()
        components = {}
        for r in self.rows:
            m, p = r["metric"], r["period"]
            if self.args.calendar.get(m, {}).get(p, {}).get("state") == "closed":
                self.issues[m+"/calendar/"+p] = "观测与已核休市记录冲突，排除该日"
                conflicts.add((m,p))
                continue
            if r.get("role") == "input":
                components[r["id"]] = r
                continue
            previous = levels[m].get(p)
            if previous and (previous["series"] != r["series"] or previous["unit"] != r["unit"]
                             or jp.t.numeric(previous["value"]) != jp.t.numeric(r["value"])):
                conflicts.add((m, p))
            elif not previous or not previous.get("attrs") and not previous.get("released") and r.get("released"):
                levels[m][p] = r
        latest = {m: max(days) for m, days in levels.items() if days}
        # If the newest common day conflicts, older spreads are history only.
        for m in self.wanted & PAIRS.keys():
            left, right = PAIRS[m]
            latest[m] = max(levels[left].keys() & levels[right].keys(), default=None)
        for m, p in sorted(conflicts):
            levels[m].pop(p, None)
            self.issues[m+"/"+p] = "同日观测冲突，已跳过，需复核原件"

        def ident(r):
            return r["metric"] + "-" + r["period"] + "-" + r["series"]

        for p, row in list(levels["XA-USDJPY"].items()):
            if row["series"] != "ECB-CROSS":
                continue
            parts = [components.get(i) for i in row["inputs"]]
            if not all(parts):
                del levels["XA-USDJPY"][p]
                self.issues["XA-USDJPY/"+p] = "ECB 交叉汇率分量未在截止前同时可得"
                continue
            quotes = [audit.timestamp(part.get("quoted")) for part in parts]
            if all(quotes) and quotes[0] != quotes[1]:
                del levels["XA-USDJPY"][p]
                self.issues["XA-USDJPY/"+p] = "两条 ECB 汇率报价时点不一致，停止交叉复算"
            elif all(quotes) and all(part.get("released") for part in parts):
                row["released"] = max((part["released"] for part in parts), key=audit.timestamp)
                row["time_kind"] = xa_review.market_timing.derived_kind(parts, audit.timestamp)
                row["quoted"] = parts[0]["quoted"]

        for m in sorted(self.wanted & PAIRS.keys()):
            left, right = PAIRS[m]
            a, b = levels[left], levels[right]
            self.input_last[m] = {left: max(a, default=None), right: max(b, default=None)}
            if a and b and max(a) != max(b):
                self.issues[m] = "最新交易日不一致，仅保留共同日，不跨日补值"
            for p in sorted(a.keys() & b.keys())[-self.n:]:
                result = us_calculate.calculate({"metric": m, "period": p, left: a[p]["value"], right: b[p]["value"]})
                out = jp.t.obs(m, p, result["value"], "US-JP" if m == "XA-SPREAD" else "10Y-2Y",
                               result["unit"], source_type="derived", inputs=[ident(a[p]), ident(b[p])])
                for k in ("released", "retrieved"):
                    if a[p].get(k) and b[p].get(k):
                        out[k] = max(a[p][k], b[p][k], key=audit.timestamp)
                if out.get("released"):
                    out["time_kind"] = xa_review.market_timing.derived_kind([a[p], b[p]], audit.timestamp)
                levels[m][p] = out
                components[ident(a[p])] = a[p]
                components[ident(b[p])] = b[p]

        self.check_calendar(levels, latest)
        keep = {}
        for m in sorted(self.codes & self.wanted):
            periods = sorted(levels[m])[-self.target(m):]
            for p in periods:
                row = levels[m][p]
                linked = [components.get(i) for i in row.get("inputs", [])]
                if not all(linked):
                    self.issues[m+"/"+p] = "复算分量不全，须回查原始快照"
                    continue
                for r in linked:
                    keep.setdefault(ident(r), dict(r, id=ident(r), role="input"))
                current = p == latest.get(m, periods[-1]) and row.get("role") != "history"
                row = dict(row, id=ident(row), role="current" if current else "history")
                if linked:
                    row["inputs"] = [ident(r) for r in linked]
                keep[row["id"]] = row
            if 0 < len(periods) < self.target(m):
                self.issues[m+"/history"] = f"取得 {len(periods)}/{self.target(m)} 期，核对历史范围与市场日历"
            if not periods:
                continue
            last = levels[m][periods[-1]]
            zone = audit.market_zone(m, [last.get("source", jp.ECB)], self.args.as_of)
            if (self.args.as_of.astimezone(zone).date() - date.fromisoformat(periods[-1])).days > 4:
                self.issues.setdefault(m+"/lag", f"候选止于 {periods[-1]}，核查假期、发布滞后及该时点是否已有更新")
        return list(keep.values())

    def reconcile_times(self):
        """Supplement only existing raw records, before matching dates and computing spreads."""
        matched, kept = set(), []
        for row in self.rows:
            r = xa_review.annotate(row, self.args.times, matched, xa_review.edition(row, self.evidence))
            if "edition_day" in r and not r.get("released"):
                # Latest EIA table vintage only, never infer the first publication of an old quote.
                upper = datetime.fromisoformat(r["edition_day"]+"T23:59:59").replace(tzinfo=NY)
                if upper > self.args.as_of:
                    self.issues["XA-OIL/edition"] = "本版日表在截止后或同日时刻待核，请补截止前版本或实际公开时间"
                    continue
                r = dict(r, released=upper.isoformat(), precision="day", time_kind="day", time_source=r["source"])
            if r.get("released") and audit.timestamp(r["released"]) > self.args.as_of:
                self.issues[r["metric"]+"/"+r["period"]] = "该版本实际公开晚于截止时间，已排除"
                continue
            if r.get("time_review_sha256"):
                zone = audit.market_zone(r["metric"], [r["source"]], self.args.as_of)
                if str(self.args.as_of.astimezone(zone).date()) == r["period"]:
                    self.issues.pop(r["metric"]+"/cutoff", None)
            kept.append(r)
        self.rows = kept
        for m, _, day, _ in self.args.times.keys()-matched:
            self.issues[m+"/time/"+day] = "时间补证未匹配原件、数值、单位、日期或报价时刻，未采纳"

    def collect(self):
        self.fetch_all()
        self.csi_files = []
        self.csi_history()
        if self.args.times or "XA-OIL" in self.codes:
            self.reconcile_times()
        rows = self.select()
        missing = sorted(self.wanted - {r["metric"] for r in rows if r["role"] == "current"})
        for m in set(missing) & PAIRS.keys():
            self.issues.setdefault(m, "缺少可核实的同日当期观测，检查 " + "、".join(PAIRS[m]))
        for r in rows:
            if not r.get("released"):
                self.issues.setdefault(r["metric"]+"/time", "查证报价日、报价时刻与实际可得时刻，检索时间不可代填")
        volatility = vendor_markets.volatility(rows, self.sessions, self.args.rvol, self.issues)
        coverage = xa_review.coverage(self, rows)
        return dict(candidate_only=True, requested=sorted(self.wanted), as_of=self.args.as_of.isoformat(),
                    csi_history_sha256=self.csi_files, excluded_tooltips=getattr(self,"excluded_tooltips",[]),
                    jgb_editions=getattr(self,"jgb_editions",{}), coverage=coverage, realized_volatility=volatility, time_review=xa_review.time_review(rows, self.evidence),
                    provider_status=getattr(self.vendor, "status", {}),
                    sandbox=collection_runtime.macos_sandbox() if self.vendor else None,
                    vendor_evidence=self.vendor.evidence if self.vendor else {},
                    research=rules.research(self.wanted), comparisons=rules.market_comparisons(rows),
                    purpose=self.args.purpose, rows=rows, missing=missing, deferred={},
                    evidence=self.evidence, attempts=self.attempts, issues=self.issues,
                    browser_tasks=self.browser_tasks,
                    needs_web_check=bool(missing or self.issues or self.browser_tasks or self.attempts))


def arguments(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--catalog", action="store_true")
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--purpose", choices=["general", "personal-education"])
    cli.add_argument("--as-of")
    cli.add_argument("--metrics", nargs="+", choices=sorted(catalog()))
    cli.add_argument("--periods", type=int, default=3)
    cli.add_argument("--offline", action="store_true")
    cli.add_argument("--no-browser", action="store_true")
    cli.add_argument("--no-vendors", action="store_true", help="original routes only")
    cli.add_argument("--rvol", nargs="+", type=int, choices=[20, 60, 120, 252])
    cli.add_argument("--file", nargs=2, action="append", default=[], metavar=("URL", "FILE"))
    cli.add_argument("--csi-history", action="append", type=Path, default=[], help="additional CSI 300 dated public chart or verified close CSV")
    cli.add_argument("--iron-text", type=Path, action="append", default=[],
                     help="one visible DCE daily table or accessibility snapshot per date, repeat in offline mode")
    cli.add_argument("--iron-previous", type=date.fromisoformat,
                     help="independently confirmed previous session for a single complete DCE daily sheet")
    cli.add_argument("--market-calendar", type=Path, help="reviewed metric,period,state,source (closed or due)")
    cli.add_argument("--market-times", type=Path, metavar="FILE",
                     help="reviewed UTF-8 CSV linked to raw observations: "+xa_review.TIME_FIELDS)
    args = cli.parse_args(argv)
    args.csi_snapshots = []
    args.jgb_snapshots = []
    if args.manifest:
        if args.purpose or args.as_of is not None:
            cli.error("manifest already freezes purpose and cutoff")
        if __package__:
            from . import codex_collect
        else:
            import codex_collect
        manifest = codex_collect._read_manifest(args.manifest)
        allowed = set(manifest["expected_metrics"]) & catalog().keys()
        if not allowed or args.metrics and not set(args.metrics) <= allowed:
            cli.error("expected metrics within frozen scope")
        rvol = "XA-RVOL" in manifest["scope"].get("supplements", [])
        if args.rvol and not rvol:
            cli.error("XA-RVOL must be frozen")
        if rvol and manifest["scope"].get("purpose") == "personal-education":
            args.rvol = args.rvol or [20, 60, 120, 252]
        args.metrics = args.metrics or sorted(allowed)
        for item in manifest.get("snapshots", []):
            path = args.manifest.resolve().parents[1]/"evidence"/item["file"]
            if item["kind"]=="csi" and "XA-CSI300" in args.metrics:
                args.csi_snapshots.append(path)
            if item["kind"]=="jgb":
                args.jgb_snapshots.append(path)
        args.purpose = manifest["scope"].get("purpose")
        args.as_of = manifest["scope"]["asOf"]
    args.rvol = sorted(set(args.rvol or []))
    args.metrics = args.metrics or sorted(catalog())
    args.purpose = args.purpose or "general"
    args.as_of = audit.timestamp(args.as_of) if args.as_of is not None else datetime.now(timezone.utc).replace(microsecond=0)
    if not args.as_of or not 1 <= args.periods <= 1200 or args.as_of.year < 1900:
        cli.error("expected zoned cutoff since 1900 and 1–1200 periods")
    try:
        selected = set(args.metrics)
        for metric in selected & PAIRS.keys():
            selected.update(PAIRS[metric])
        if args.purpose != "personal-education":
            selected -= GRANTS
        args.calendar = xa_review.calendar(args.market_calendar, selected - PAIRS.keys(), args.as_of)
    except (ValueError, OSError, csv.Error):
        cli.error("invalid --market-calendar, expected metric,period,state,source")
    args.times = {}
    if args.market_times:
        raw = selected - PAIRS.keys()
        try:
            args.times = xa_review.read_times(args.market_times, raw, args.as_of)
        except jp.ERRORS:
            cli.error("invalid or out-of-scope --market-times CSV, expected "+xa_review.TIME_FIELDS)
    # Shrinking --periods must not silently change the URL bound to a verified
    # edition. Reuse only a canonical, same-end, sufficiently wide original query.
    args.fred_windows = {}
    end = args.as_of.astimezone(NY).date()
    for m, series, p, url in args.times:
        if m not in rules.FRED or series != rules.FRED[m] or not url.startswith(FRED):
            continue
        match = re.fullmatch(re.escape(FRED + series) + r"&cosd=(\d{4}-\d\d-\d\d)&coed=" + str(end), url)
        if not match:
            continue
        try:
            start = date.fromisoformat(match[1])
        except ValueError:
            continue
        if (fred_url(m, end, 1200)[1] <= start <= fred_url(m, end, args.periods)[1]
                and str(start) <= p <= str(end) and (end-start).days % 2 == 0):
            if m in args.fred_windows and args.fred_windows[m][0] != url:
                cli.error("conflicting market-time windows for one FRED series")
            args.fred_windows[m] = url, start
    if args.csi_history and ("XA-CSI300" not in selected or len(args.csi_history)>16):
        cli.error("CSI 300 history requires a personal, in-scope selection and at most 16 files")
    args.files = {url: Path(path) for url, path in args.file}
    if len(args.files) != len(args.file):
        cli.error("duplicate source URL")
    iron = set(args.files) & set(xa_iron.SOURCES)
    if args.iron_text and (not args.offline or iron or xa_iron.METRIC not in args.metrics
                           or len(args.iron_text) > args.periods + 1):
        cli.error("use --offline --metrics XA-IRON with up to N+1 --iron-text files instead of a DCE --file")
    if args.iron_previous and not (iron or args.iron_text):
        cli.error("--iron-previous requires an official daily sheet via --file")
    if len(iron) > 1 or iron and xa_iron.METRIC not in args.metrics:
        cli.error("use one combined daily extract with XA-IRON")
    for url in args.files:
        if not audit.is_valid_public_url(url)[0] or not policy_rules.public_route("", url):
            cli.error("only anonymous public evidence URLs allowed")
        if args.metrics == [xa_iron.METRIC] and url not in iron:
            cli.error("XA-IRON needs the official DCE daily futures page")
        if url.startswith(FRED):
            permitted = {args.fred_windows.get(m, fred_url(m, end, args.periods))[0]
                         for m in set(args.metrics) & rules.FRED.keys()}
            if url not in permitted or args.purpose != "personal-education":
                cli.error("FRED input must use the exact requested series and bounded dates")
    return args


if __name__ == "__main__":
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    config = arguments()
    result = catalog(config.as_of.astimezone(NY).date(), config.periods) if config.catalog else Reader(config).collect()
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
    sys.exit(2 if result.get("needs_web_check") else 0)
