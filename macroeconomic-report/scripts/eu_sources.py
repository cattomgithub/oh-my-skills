"""Collect European research candidates. Recheck releases and rights before ledger use."""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from zoneinfo import ZoneInfo

if __package__:
    from . import cn_markets, eu_calculate, eu_markets, eu_rules, eu_surveys, eu_tables, policy_data, policy_rules
    from .policy_tables import csv_rows, day
else:
    import cn_markets
    import eu_calculate
    import eu_markets
    import eu_rules
    import eu_surveys
    import eu_tables
    import policy_data
    import policy_rules
    from policy_tables import csv_rows, day


fetch = policy_data.fetch
SMA_CALENDAR = policy_data.SMA + "list_of_sma_survey_round_dates.csv"
SMA = {"EU-SMA-PATH", "EU-SMA-DIST", "EU-SMA-ESTR"}
RATES = {"EU-" + name.upper(): name for name in policy_data.ECB_KEYS}
ERRORS = (OSError, HTTPException, ValueError, TypeError, LookupError, ArithmeticError,
          zipfile.BadZipFile, AttributeError, OverflowError, csv.Error)


def catalog():
    result = {}
    for table, (_, _, labels) in eu_tables.TABLES.items():
        for metric in labels.values():
            result[metric] = dict(table=table, source=eu_tables.ESTAT + table)
    for code, name in RATES.items():
        result[code] = dict(source=policy_data.ECB + policy_data.ECB_KEYS[name].replace(".", "/", 1))
    for code in SMA - {"EU-SMA-ESTR"}:
        result[code] = dict(source=SMA_CALENDAR)
    result["EU-WAGE"] = dict(source=policy_data.ECB + eu_rules.INW.replace(".", "/", 1))
    result["EU-FORECAST"] = dict(source=eu_tables.PROJECTIONS)
    result["EU-DE10"] = dict(source=eu_markets.BUND_API)
    for code, primary in (("EU-IT10", eu_rules.BDS), ("EU-FR10", eu_rules.FR)):
        result[code] = dict(source=primary, secondary=eu_rules.benchmark_url(code),
                            history=eu_rules.benchmark_url(code, True))
    result["UK-BANK"] = dict(source=eu_tables.MPC, history=eu_tables.BOE, fallback=eu_tables.BIS)
    for code, path in eu_tables.UK.items():
        result[code] = dict(source=eu_tables.ONS + path)
    for code in eu_rules.PMI:
        result[code] = dict(source=cn_markets.PMI_HOME, access="personal-authorized",
                            options=["--pmi-url", "--pmi-file"])
    result["EU-TTF"] = dict(source=eu_rules.ICE, expiry=eu_rules.TFM + "/expiry",
                            access="personal-authorized", options=["--ttf-csv", "--ttf-strip", "--ttf-expiries"])
    for code, pair in eu_calculate.PAIRS.items():
        result[code] = dict(inputs=pair, unit="bp", scale=100)
    for code, query in eu_surveys.SOURCES.items():
        result[code]["survey"] = query
    return result


def surveys(raw, entry):
    """Convert the existing ECB reader to audit fields, keeping both meeting distributions."""
    bins = defaultdict(list)
    paths = defaultdict(list)
    expected = day(entry["govc_date"])[:7]
    for r in policy_data.sma(raw, entry):
        if r["value"] is None:
            continue
        metric, item = r["metric"], r["series"]
        if r["vintage"].lower() != datetime.strptime(expected, "%Y-%m").strftime("%b-%y").lower():
            raise ValueError("wrong SMA round")
        common = dict(horizon=r["horizon"], start=r["survey_start"], publication_day=r["publication_day"],
                      vintage=r["vintage"], meeting=day(entry["govc_date"]))
        if metric == "EU-SMA-DIST":
            item = item.split("_")[-1]
            bucket = r["bucket"].removesuffix(" bps")
            bins[item].append(bucket)
            yield eu_tables.observation(metric, r["period"], "PROB", r["value"], item=item, bin=bucket, **common)
        else:
            series = "P50" if r["stat"] == "MEDIAN" else r["stat"]
            paths[item, r["horizon"]].append(series)
            yield eu_tables.observation(metric, r["period"], series, r["value"], item=item, **common)
    if any(len(group) != 11 or set(group) != policy_rules.SMA_BINS for group in bins.values()):
        raise ValueError("incomplete SMA meeting bins")
    if bins and set(bins) != {"FIRST", "SEC"}:
        raise ValueError("missing second SMA meeting")
    if any(sorted(group) != ["P25", "P50", "P75"] for group in paths.values()):
        raise ValueError("incomplete SMA path")


def bounded_file(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(cn_markets.LIMIT + 1)
    if not 0 < len(raw) <= cn_markets.LIMIT:
        raise ValueError("empty or oversized source file")
    return raw


def recent(rows, count):
    periods = defaultdict(set)
    for row in rows:
        periods[row["metric"]].add(row["period"])
    keep = {k: set(sorted(v)[-count:]) for k, v in periods.items()}
    return [r for r in rows if r["period"] in keep[r["metric"]]]


class Reader:
    def __init__(self, args):
        self.args = args
        self.routes = catalog()
        self.wanted = set(args.metrics)
        self.codes = set(self.wanted)
        for code in self.wanted:
            self.codes.update(eu_calculate.PAIRS.get(code, ()))
        self.cutoff = args.as_of
        self.end = self.cutoff.astimezone(ZoneInfo("Europe/Brussels")).date()
        self.start = self.end - timedelta(days=args.periods * 2 + 10)
        self.rows = []
        self.attempts = {}
        self.issues = {}
        self.evidence = {}

    def read(self, key, url, parser, path=None):
        """A failed table must not discard other sources. Never log private paths."""
        try:
            raw = bounded_file(path) if path else fetch(url)
            retrieved = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.evidence[key] = dict(source=url, retrieved=retrieved, sha256=sha256(raw).hexdigest(),
                                      method="local-extract" if path else "GET")
            result = list(parser(raw))
            if not result:
                raise ValueError("no matching observations")
            return result
        except ERRORS as exc:
            detail = type(exc).__name__ if path and isinstance(exc, OSError) else str(exc)[:180]
            self.attempts[key] = dict(source=url, error=detail)
            return []

    def eligible(self, r):
        if r.get("released") and datetime.fromisoformat(r["released"]) > self.cutoff:
            return False
        if r.get("publication_day", "") > self.end.isoformat():
            return False
        if r.get("table_updated") and datetime.fromisoformat(r["table_updated"]) > self.cutoff:
            return False
        if r["metric"] in SMA:
            return True
        zone = "Europe/London" if r["metric"].startswith("UK-") else "Europe/Brussels"
        end = self.cutoff.astimezone(ZoneInfo(zone)).date()
        if "Q" in r["period"]:
            return r["period"] <= f"{end.year}Q{(end.month-1)//3+1}"
        return r["period"] <= end.isoformat()

    def add(self, key, rows, *, secondary=False):
        try:
            selected = [r for r in rows if r["metric"] in self.codes and self.eligible(r)]
        except ERRORS:
            self.issues[key] = "unverifiable statistical period or release date"
            return
        # Keep a longer input window until the common trading dates have been
        # selected. Even --periods 1 needs yesterday's DFR for a lagged €STR.
        for row in recent(selected, self.args.periods + (10 if key in RATES or key == "bund" else 0)):
            code = row["metric"]
            if row.get("publication_day") == self.end.isoformat() and not row.get("released"):
                self.issues[code] = "same-day publication, confirm exact release time against cutoff"
            if code in eu_calculate.BONDS:
                self.issues[code] = "verify the exact quote time and time zone before use in the ledger"
            self.rows.append(dict(row, id=f"E{len(self.rows)+1}", evidence=key,
                                  source=self.evidence[key]["source"], retrieved=self.evidence[key]["retrieved"],
                                  source_type="secondary" if secondary else "public",
                                  access="personal-authorized" if code in eu_rules.PERSONAL_GRANTS else "free-anonymous"))

    def stats(self):
        def request(table):
            series = list(eu_tables.observations(table, self.codes, self.args.area))
            if not series:
                return []
            url = eu_tables.euro_url(table, series, self.args.periods + 2)
            return self.read(table, url, lambda raw: eu_tables.eurostat(raw, table, series))

        with ThreadPoolExecutor(max_workers=3) as pool:
            for name, rows in zip(eu_tables.TABLES, pool.map(request, eu_tables.TABLES)):
                self.add(name, rows)
        for code, parser in [("EU-FORECAST", eu_tables.forecasts), ("EU-WAGE", eu_tables.wages)]:
            if code in self.codes:
                url = self.routes[code]["source"]
                if code == "EU-WAGE":
                    url += f"?lastNObservations={self.args.periods}&format=csvdata"
                self.add(code, self.read(code, url, parser))
        if self.codes & set(eu_tables.HICP.values()):
            self.inflation()

    def inflation(self):
        ids = self.args.hicp_release or self.read("hicp-news", eu_tables.NEWS, eu_tables.inflation_links)
        pending = list(dict.fromkeys(ids))
        done = set()
        while pending:
            key = pending.pop(0)
            if key in done or datetime.strptime(key, "2-%d%m%Y-ap").date() > self.end:
                continue
            done.add(key)

            def parse(raw):
                for prev in re.findall(rb'LinkPrevFlash[^>]*>.*?/w/(2-\d{8}-ap)"', raw, re.S):
                    if len(done) < 12:
                        pending.append(prev.decode())
                return eu_tables.inflation(raw, key)

            self.add(key, self.read(key, eu_tables.RELEASE + key, parse))

    def policy(self):
        for code, name in RATES.items():
            if code not in self.codes:
                continue
            url = (self.routes[code]["source"] + f"?startPeriod={self.start}&endPeriod={self.end}&format=csvdata")
            rates = self.read(code, url, lambda raw: policy_data.rates(name, raw))
            self.add(code, [eu_tables.observation(code, r["period"], "RATE", r["rate"], flags=r["status"])
                            for r in rates if r["rate"] is not None and not (
                                name == "estr" and r["period"] >= self.end.isoformat())])
        if not self.codes & SMA:
            return
        entries = self.read("sma-calendar", SMA_CALENDAR, csv_rows)
        available = {}
        for r in entries:
            if r.get("results_publication") in (None, "", "NULL"):
                continue
            published = day(r["results_publication"])
            if published <= self.end.isoformat():
                available[day(r["govc_date"])[:7]] = (published, r)
        rounds = self.args.sma_round or sorted(available)[-1:]
        for month in dict.fromkeys(rounds):
            if month not in available:
                self.issues[month] = "SMA results not available by cutoff"
                continue
            published, entry = available[month]
            when = date.fromisoformat(published)
            label = policy_data.FULL[int(month[-2:]) - 1]
            url = policy_data.SMA + f"ecb.smar{when:%y%m%d}_{label}.en.csv"
            rows = self.read(month, url, lambda raw: surveys(raw, entry))
            for code, required in [("EU-SMA-DIST", {"FIRST", "SEC"}), ("EU-SMA-PATH", {"DFR", "MRO", "MLF"}),
                                   ("EU-SMA-ESTR", {"ESTR"})]:
                if code in self.codes and {r["item"] for r in rows if r["metric"] == code} != required:
                    self.issues[code + "/" + month] = "check missing SMA questions"
            self.add(month, rows)

    def uk(self):
        for code, path in eu_tables.UK.items():
            if code not in self.codes:
                continue
            url = eu_tables.ONS + (path if code in self.args.ons_csv else "/generator?format=csv&uri=" + path)
            self.add(code, self.read(code, url, lambda raw: eu_tables.ons(raw, code),
                                     self.args.ons_csv.get(code)))
        if "UK-BANK" in self.codes:
            month = self.args.mpc_month or self.end.strftime("%Y-%m")
            year = month[:4]
            label = policy_data.FULL[int(month[-2:]) - 1]
            url = f"{eu_tables.MPC}{year}/{label}-{year}"
            decision = self.read("mpc", url, lambda raw: eu_tables.decision(raw, month), self.args.mpc_file)
            if decision and self.eligible(decision[0]):
                self.add("mpc", decision)
                return
            rates = self.read("boe", eu_tables.BOE, eu_tables.bank_rate)
            if rates:
                self.add("boe", rates)
                self.issues["UK-BANK"] = "changes only, check for later no-change decisions"
            else:
                self.add("bis", self.read("bis", eu_tables.BIS, eu_tables.bis_rate), secondary=True)
                self.issues["UK-BANK"] = "confirm latest MPC decision, D:GB is a daily level only"

    def bonds(self):
        if "EU-DE10" in self.codes:
            url = eu_markets.BUND_API + f"?format=csv&lang=en&startPeriod={self.start}&endPeriod={self.end}"
            self.add("bund", self.read("bund", url, eu_markets.bund))
        for code in sorted(self.codes & eu_rules.SYMBOLS.keys()):
            primary = {}
            conflicts = set()
            if code == "EU-IT10" and self.args.btp_csv:
                for r in self.read("BMK0200", eu_rules.BDS, eu_markets.official_btp, self.args.btp_csv):
                    if r["period"] in primary:
                        conflicts.add(r["period"])
                        self.issues[code + "/" + r["period"]] = "duplicate BMK0200 observation"
                    primary[r["period"]] = r
            quotes = {}
            for history in (False, True):
                key = code + ("-history" if history else "-snapshot")
                data = self.read(key, eu_rules.benchmark_url(code, history),
                                 lambda raw: eu_markets.benchmark(raw, code, history))
                for r in data:
                    period = r["period"]
                    if period in quotes:
                        old = quotes[period][1]
                        # Two-decimal history may round the three-decimal snapshot.
                        if abs(eu_tables.number(old["value"]) - eu_tables.number(r["value"])) > eu_tables.number("0.005"):
                            self.issues[code + "/" + period] = "conflicting secondary observations"
                            quotes[period] = (None, old)
                        continue
                    quotes[period] = (key, r)
            # Join first. A fresher OAT/BTP than Bund must not evict the last
            # common trading day, even when the requested series length is one.
            dates = sorted(d for d in primary.keys() | quotes.keys() if d <= self.end.isoformat() and d not in conflicts)
            for period in dates[-(self.args.periods + 10):]:
                if period in primary:
                    self.add("BMK0200", [primary[period]])
                elif quotes[period][0]:
                    key, r = quotes[period]
                    self.add(key, [r], secondary=True)

    def licensed(self):
        wanted = self.codes & eu_rules.PERSONAL_GRANTS
        if not wanted:
            return
        if self.args.purpose != "personal-education":
            for code in wanted:
                self.issues[code] = "personal authorization not enabled for this scope"
            return
        if "EU-TTF" in wanted:
            if self.args.ttf_csv:
                self.add("TFM", self.read("TFM", eu_rules.ICE, eu_markets.ttf, self.args.ttf_csv))
            elif self.args.ttf_strip:
                pairs = self.read("TFM-LTD", eu_rules.EXPIRIES, eu_markets.ice_expiries, self.args.ttf_expiries)
                if len(dict(pairs)) != len(pairs):
                    self.issues["EU-TTF"] = "duplicate ICE contract months"
                elif pairs:
                    calendar = dict(pairs)
                    rows = self.read("TFM", eu_rules.ICE, lambda raw: eu_markets.ttf(raw, calendar),
                                     self.args.ttf_strip)
                    self.add("TFM", rows)
            else:
                self.issues["EU-TTF"] = "check ICE Endex EOD and adjacent expiry dates, supply --ttf-csv"
        if not wanted & eu_rules.PMI.keys():
            return

        def parse(raw):
            text = cn_markets.pdf_text(raw) if raw.startswith(b"%PDF-") else raw.decode("utf-8-sig")
            return eu_markets.pmi(text)

        releases = {url: None for url in self.args.pmi_url}
        releases.update(self.args.pmi_file)
        for i, (url, path) in enumerate(releases.items()):
            key = f"pmi-{i+1}"
            self.add(key, self.read(key, url, parse, path))

    def consensus(self):
        wanted = self.wanted & eu_rules.SURVEYS
        if not wanted:
            return []
        issues = {date.fromisoformat(d) for d in self.args.week}
        # Look for the dated issue preceding a known event, not the report after it.
        if not issues:
            events = {date.fromisoformat(r["publication_day"]) for r in self.rows
                      if r["metric"] in wanted and r.get("vintage") == "flash"}
            rates = sorted((r for r in self.rows if r["metric"] == "UK-BANK"), key=lambda r: r["period"])
            if rates and not rates[-1].get("level_only"):
                events.add(date.fromisoformat(rates[-1]["period"]))
            events.update(date.fromisoformat(b["period"]) for a, b in zip(rates, rates[1:])
                          if a["value"] != b["value"])
            for event in events:
                issues.add(event - timedelta(days=(event.weekday() - 4) % 7 or 7))
        result = []
        for issued in sorted(issues):
            if eu_surveys.issue_stamp(issued) > self.cutoff:
                continue
            key = "week-" + issued.isoformat()
            survey = self.read(key, eu_surveys.issue_url(issued), lambda raw: eu_surveys.read_week(raw, issued))
            for r in survey:
                if r["metric"] in wanted:
                    result.append(dict(r, evidence=key, retrieved=self.evidence[key]["retrieved"]))
        return result

    def derive(self):
        grouped = defaultdict(list)
        for row in self.rows:
            if row["metric"] in RATES or row["metric"] in eu_calculate.BONDS:
                grouped[row["metric"], row["period"]].append(row)
        levels = {}
        for (metric, period), matches in grouped.items():
            if len(matches) != 1:
                self.issues[metric + "/" + period] = "ambiguous rate or benchmark date"
            else:
                levels[metric, period] = matches[0]
        needed = set()
        for code in sorted(self.wanted & eu_calculate.PAIRS.keys()):
            a, b = eu_calculate.PAIRS[code]
            days_a, days_b = ({d for m, d in levels if m == k} for k in (a, b))
            if days_a and days_b and max(days_a) != max(days_b):
                self.issues[code] = f"latest component dates differ: {max(days_a)} / {max(days_b)}"
            for when in sorted(days_a & days_b)[-self.args.periods:]:
                out = eu_calculate.calculate(code, levels[a, when], levels[b, when])
                needed.update(out["inputs"])
                self.rows.append(dict(out, id=f"E{len(self.rows)+1}"))
        latest = {r["id"] for r in recent(list(levels.values()), self.args.periods)}
        self.rows = [r for r in self.rows if (r["metric"], r["period"]) not in grouped
                     or r["id"] in needed or r["id"] in latest]

    def collect(self):
        for method in (self.stats, self.policy, self.uk, self.bonds, self.licensed):
            try:
                method()
            except ERRORS as exc:
                self.issues[method.__name__] = str(exc)[:180]
        self.derive()
        surveys = self.consensus()
        covered = {r["metric"] for r in self.rows if not r.get("component")}
        missing = sorted(self.codes - covered)
        for metric in self.wanted & (eu_rules.PMI.keys() | set(eu_tables.HICP.values())):
            versions = defaultdict(set)
            for r in self.rows:
                if r["metric"] == metric and not r.get("component"):
                    versions[r["period"]].add(r.get("vintage"))
            if versions and not {"flash", "final"} <= versions[max(versions)]:
                self.issues[metric] = "check flash/final availability for " + max(versions)
        lookups = {}
        for metric in sorted(self.wanted & eu_rules.SURVEYS):
            period = max((r["period"] for r in self.rows if r["metric"] == metric and not r.get("component")), default=None)
            if not period or not any((s["metric"], s["period"]) == (metric, period) for s in surveys):
                lookups[metric] = dict(period=period, query=eu_surveys.SOURCES[metric])
        return dict(candidate_only=True, purpose=self.args.purpose, as_of=self.cutoff.isoformat(),
                    requested=sorted(self.wanted), rows=self.rows, evidence=self.evidence,
                    missing=missing, issues=self.issues, attempts=self.attempts,
                    surveys=surveys, survey_search=lookups,
                    needs_web_check=bool(missing or self.issues or self.attempts or lookups))

def arguments(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--catalog", action="store_true")
    cli.add_argument("--manifest", type=Path, help="frozen STEP 2 manifest supplies purpose, scope and cutoff")
    cli.add_argument("--purpose", choices=["personal-education", "general"])
    cli.add_argument("--metrics", nargs="+", choices=sorted(set(catalog()) | SMA))
    cli.add_argument("--as-of", help="report cutoff with offset, defaults to now in standalone probes")
    cli.add_argument("--area", choices=["EA19", "EA20", "EA21"])
    cli.add_argument("--mpc-month", help="BoE decision YYYY-MM")
    cli.add_argument("--mpc-file", type=Path, help="BoE public statement HTML or text for that month")
    cli.add_argument("--periods", type=int, default=12, help="up to N dates per metric per source, 1–365")
    cli.add_argument("--sma-round", action="append", help="meeting YYYY-MM, repeatable")
    cli.add_argument("--hicp-release", action="append", help="Eurostat release identifier, e.g. 2-17122026-ap")
    cli.add_argument("--week", action="append", default=[], help="Scotiabank issue YYYY-MM-DD, repeatable")
    cli.add_argument("--ons-csv", nargs=2, metavar=("METRIC", "FILE"), action="append", default=[])
    cli.add_argument("--pmi-url", action="append", default=[], help="official S&P Global release PDF")
    cli.add_argument("--pmi-file", nargs=2, metavar=("URL", "FILE"), action="append", default=[])
    cli.add_argument("--btp-csv", type=Path, help="normalized BMK0200 extract")
    ttf = cli.add_mutually_exclusive_group()
    ttf.add_argument("--ttf-csv", type=Path, help="normalized ICE Endex settlement extract including adjacent LTDs")
    ttf.add_argument("--ttf-strip", type=Path, help="normalized ICE Endex monthly settlements, before roll selection")
    cli.add_argument("--ttf-expiries", type=Path, help="ICE TFM expiry CSV for --ttf-strip, otherwise fetch official CSV")
    args = cli.parse_args(argv)
    if args.catalog:
        return args
    if __package__:
        from . import codex_collect, validate_report
    else:
        import codex_collect
        import validate_report
    if args.manifest:
        if args.purpose or args.as_of:
            cli.error("manifest already specifies the purpose and cutoff")
        manifest = codex_collect._read_manifest(args.manifest)
        scope = manifest["scope"]
        allowed = (set(manifest["expected_metrics"]) | set(scope.get("supplements", []))) & (catalog().keys() | SMA)
        if not allowed or args.metrics and not set(args.metrics) <= allowed:
            cli.error("expected European metrics within the frozen scope")
        args.metrics = args.metrics or sorted(allowed)
        args.purpose = scope.get("purpose") or "general"
        args.as_of = scope["asOf"]
    else:
        args.metrics = args.metrics or sorted(catalog())
        args.purpose = args.purpose or "general"
    args.as_of = (validate_report.timestamp(args.as_of) if args.as_of is not None
                  else datetime.now(timezone.utc).replace(microsecond=0))
    if not args.as_of or not 1 <= args.periods <= 365:
        cli.error("need a zoned cutoff and 1–365 periods")
    cutoff_day = args.as_of.astimezone(ZoneInfo("Europe/Brussels")).date()
    args.area = args.area or ("EA21" if cutoff_day.year >= 2026 else "EA20" if cutoff_day.year >= 2023 else "EA19")
    if args.mpc_month and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", args.mpc_month):
        cli.error("expected MPC publication YYYY-MM")
    args.ons_csv = dict(args.ons_csv)
    if not args.ons_csv.keys() <= eu_tables.UK.keys():
        cli.error("use UK-SERVICE or UK-WAGE with --ons-csv")
    if args.ttf_expiries and not args.ttf_strip:
        cli.error("--ttf-expiries requires --ttf-strip")
    if args.purpose != "personal-education" and (args.pmi_file or args.pmi_url or args.ttf_csv or args.ttf_strip):
        cli.error("licensed sources require personal-education")
    for url in args.pmi_url + [u for u, _ in args.pmi_file]:
        if not cn_markets.PRESS.fullmatch(url):
            cli.error("expected an S&P Global PressRelease URL without query or credentials")
    for key in args.hicp_release or []:
        if not re.fullmatch(r"2-\d{8}-ap", key):
            cli.error("invalid HICP release identifier")
        datetime.strptime(key, "2-%d%m%Y-ap")
    for period in args.sma_round or []:
        if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", period):
            cli.error("expected SMA meeting YYYY-MM")
    for issued in args.week:
        if date.fromisoformat(issued).isoformat() != issued:
            cli.error("expected survey publication YYYY-MM-DD")
    return args


if __name__ == "__main__":
    try:
        config = arguments()
        if config.catalog:
            print(json.dumps(catalog(), ensure_ascii=False, sort_keys=True, indent=2))
            sys.exit(0)
        result = Reader(config).collect()
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        sys.exit(2 if result["needs_web_check"] else 0)
    except ERRORS as error:
        sys.exit(f"European collection failed: {error}")
