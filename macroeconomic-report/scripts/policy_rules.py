"""Offline policy checks. Anonymous access and publication vintages also need source review."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
import re
from urllib.parse import parse_qsl, unquote, urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from . import cn_rules, eu_rules, jp_rules, global_rules
    from .policy_math import dots, realized
else:
    import cn_rules
    import eu_rules
    import jp_rules
    import global_rules
    from policy_math import dots, realized


SPREADS = {
    "US-SOFR-EFFR": ("US-SOFR", "US-EFFR"),
    "US-SOFR-IORB": ("US-SOFR", "US-IORB"),
    "US-EFFR-IORB": ("US-EFFR", "US-IORB"),
}
MPT = {"US-MPT-PATH", "US-MPT-RISK"}
EXTRAS = MPT | {"US-OIS-FWD", "US-SME-GAP", "US-SOFR-DISP", "US-EFFR-DISP", "US-FOMC-REACTION",
                "EU-SMA-ESTR", "XA-US5", "XA-US30", "XA-RVOL"} | jp_rules.SUPPLEMENTS.keys()
EVENTS = {"US-FOMC-MP1", "US-FOMC-MP2", "US-FOMC-SHOCK", "US-FOMC-REACTION"}
PATHS = {"US-SME-PATH", "EU-SMA-PATH", "EU-SMA-ESTR", "US-SME-GAP"}
DISTS = {"US-SME-DIST", "EU-SMA-DIST"}
CALCULATED = {"US-DOTS", "US-SME-GAP", "US-SOFR-DISP", "US-EFFR-DISP", "XA-RVOL"}
YIELDS = {"XA-US2", "XA-US5", "XA-US10", "XA-US30"}
PRICES = {"XA-GOLD", "XA-SILVER", "XA-COPPER", "XA-OIL", "XA-USDJPY", "XA-EURUSD",
          "XA-SP500", "XA-NASDAQ", "XA-CSI300", "XA-HSI", "XA-NIKKEI"}
LEVELS = {"US-SOFR", "US-EFFR", "US-IORB", "EU-ESTR", "EU-DFR", "EU-MRO"}
SMA_BINS = {"<-75", "-75", "-50", "-25", "-10", "0", "10", "25", "50", "75", ">75"}
FED = "www.federalreserve.gov"
ECB = "www.ecb.europa.eu"
NY = "www.newyorkfed.org"
SF = "www.frbsf.org"


# Scope is checked separately from network access. A user grant is not a
# general exception for the exchange, a terminal, or a credential-bearing URL.
PERSONAL_GRANTS = ({"US-FEDWATCH", "US-ISMMFG", "US-ISMSVC", "US-MORTGAGE",
                    "XA-MOVE", "XA-IGOAS", "XA-HYOAS", jp_rules.NIKKEI}
                   | cn_rules.PERSONAL_GRANTS | eu_rules.PERSONAL_GRANTS | global_rules.PERSONAL_GRANTS)


def has_app_id(url):
    """Check nested URLs and fragments as well as ordinary query parameters."""
    decoded = unquote(unquote(url))
    return bool(re.search(r"(?:^|[?&#;/])\s*(?:estat[_-]?)?app(?:lication)?[_-]?id\s*(?:=|[&#;]|$)",
                          decoded, re.I))


def public_route(metric, url):
    u = urlsplit(url)
    host = (u.hostname or "").lower().rstrip(".")
    path = unquote(u.path).lower()
    if (has_app_id(url) or re.search(r"/(?:login|sign-in|signin|subscribe|paywall)(?:/|$)", path)
            or any(k.lower() in {"token", "apikey", "api_key", "api-key", "access_token", "signature", "password",
                                 "session_id", "thread_id", "sessionid", "threadid"}
                   for k, v in parse_qsl(u.query, keep_blank_values=True))):
        return False
    if metric == "US-FEDWATCH":
        return (u.scheme == "https" and host in {"www.cmegroup.com", "cmegroup.com"}
                and u.port in {None, 443} and not u.query and not u.fragment
                and path.rstrip("/") in {"/markets/interest-rates/cme-fedwatch-tool",
                                         "/markets/interest-rates/cme-fedwatch-tool.html"})
    if host.endswith((".cmegroup.com", ".quikstrike.net")) or host in {"cmegroup.com", "quikstrike.net"}:
        return False
    if metric in MPT:
        return host == "www.atlantafed.org" and path.endswith("/mpt_histdata.xlsx")
    if metric in EVENTS:
        file = "usmpd-chart2-time-series.csv" if metric == "US-FOMC-SHOCK" else "usmpd.xlsx"
        return host == SF and path == "/wp-content/uploads/" + file
    if metric == "US-DOTS":
        return host == FED and bool(re.fullmatch(r"/monetarypolicy/fomcprojtabl\d{8}\.htm", path))
    if metric.startswith("US-SME-"):
        return host == NY and bool(re.fullmatch(r"/medialibrary/media/markets/survey/\d{4}/[a-z]+-\d{4}-data\.xlsx", path))
    if metric.startswith("EU-SMA-"):
        return (u.scheme == "https" and host == ECB and u.port in (None, 443)
                and bool(re.fullmatch(r"/stats/ecb_surveys/sma/shared/pdf/ecb\.smar\d{6}_[a-z]+"
                                      r"(?:_\d{4}_results)?(?:\.en\.csv|(?:\.en)?\.pdf)", path)))
    if metric in ("US-SOFR", "US-EFFR"):
        endpoint = "secured/sofr" if metric == "US-SOFR" else "unsecured/effr"
        return ((host == "markets.newyorkfed.org" and path.startswith("/api/rates/" + endpoint + "/"))
                or (host == NY and path.rstrip("/") == "/markets/reference-rates/" + endpoint.split("/")[1]))
    if metric == "US-IORB":
        return host == FED and bool(re.fullmatch(r"/newsevents/pressreleases/monetary\d{8}a1\.htm", path))
    if metric in ("EU-ESTR", "EU-DFR", "EU-MRO"):
        series = {"EU-ESTR": "est/b.eu000a2x2a25.wt", "EU-DFR": "fm/d.u2.eur.4f.kr.dfr.lev",
                  "EU-MRO": "fm/d.u2.eur.4f.kr.mrr_fr.lev"}[metric]
        return ((host == "data-api.ecb.europa.eu" and path == "/service/data/" + series)
                or (host == ECB and metric == "EU-ESTR" and "euro_short-term_rate" in path)
                or (host == ECB and metric != "EU-ESTR" and
                    ("/key-ecb-interest-rates/" in path or "/key-ecb-interest-rates." in path
                     or "/key_ecb_interest_rates/" in path
                     or "/press/pr/date/" in path)))
    if metric in ("XA-US5", "XA-US30"):
        return host == "home.treasury.gov" and "/interest-rates/" in path
    return True


def full_date(s):
    try:
        return date.fromisoformat(s).isoformat() == s
    except ValueError:
        return False


def calc(r, rows, check):
    keys = r.node.get("data-inputs").split()
    src = [rows[k] for k in keys if k in rows]
    if not check(r.node.get("data-source") == "derived" and len(keys) == len(set(keys)) == len(src)
                 and src and all(s is not r and s.number is not None and s.released and s.status != "missing"
                                 and s.node.get("data-role") in {"", "current", "input", "history"} for s in src)
                 and r.released == max(s.released for s in src), "require available distinct linked inputs"):
        return
    series = r.node.get("data-series")
    if r.metric == "XA-RVOL":
        if not check(series in YIELDS | PRICES and all(s.metric == series and s.unit == src[0].unit for s in src)
                     and src[-1].period == r.period and (series not in YIELDS or src[0].unit == "%")
                     and r.node.get("data-calendar") == "complete", "verify calendar and one underlying"):
            return
        if series == "XA-USDJPY":
            check(len({s.node.get("data-series") for s in src}) == 1
                  and src[0].unit == "日元/美元", "do not mix USD/JPY fixings or cross-rate components")
        window = int(r.node.get("data-window"))
        expected = realized([s.period for s in src], [s.number for s in src], window, series in YIELDS)
        check(r.unit == ("bp/日" if series in YIELDS else "%/日") and r.number == expected,
              "incorrect realized volatility")
        return
    if r.metric == "US-DOTS" and series != "REVISION":
        grid = {Decimal(s.node.get("data-bin")): s.number for s in src}
        if not check(len(grid) == len(src) and all(s.metric == r.metric and s.period == r.period
                     and s.node.get("data-series") == "COUNT" and s.node.get("data-horizon") == r.node.get("data-horizon")
                     for s in src), "expected one horizon's complete dot counts"):
            return
        stats = dots(grid)
        check(series in stats and r.number == stats[series]
              and r.unit == {"N": "人", "IQR": "bp"}.get(series, "%"), "incorrect SEP statistic")
        return
    if not check(len(src) == 2 and all(s.unit == "%" for s in src) and r.unit == "bp"
                 and r.period == src[0].period, "expected two rates in % and spread in bp"):
        return
    a, b = src
    if r.metric in ("US-SME-GAP", "US-DOTS"):
        metric = "US-DOTS" if r.metric == "US-DOTS" else "US-SME-PATH"
        check(all(s.metric == metric and s.node.get("data-series") == "P50"
                  and s.node.get("data-horizon") == r.node.get("data-horizon") for s in src),
              "need same-horizon medians")
        if metric == "US-DOTS":
            check(a.period > b.period and a.released > b.released, "need later then earlier SEP")
        else:
            check(a.period == b.period and a.released == b.released
                  and [s.node.get("data-panel") for s in src] == ["Dealer", "Participant"],
                  "need same-round dealer then participant")
    else:
        pair = {"IQR": ["P75", "P25"], "TAIL": ["P99", "P01"]}
        check(all(s.metric == r.metric.removesuffix("-DISP") and s.period == r.period
                  and s.released == a.released for s in src)
              and [s.node.get("data-series") for s in src] == pair.get(series), "wrong funding percentiles")
    check(r.number == (a.number - b.number) * 100, "incorrect bp difference")


def audit(report, timestamp):
    grouped = defaultdict(dict)
    sma_meetings = defaultdict(set)
    sma_rates = defaultdict(set)
    seen = set()
    totals = {}
    versions = {}
    for r in report.rows.values():
        m, n = r.metric, r.node
        # JP month/quarter observations are checked in jp_rules.check_row.
        if (r.status == "missing" or m=="US-OIS-FWD" or m in jp_rules.SUPPLEMENTS
                or m not in (EXTRAS | EVENTS | PATHS | DISTS | LEVELS | {"US-DOTS"})):
            continue
        def check(ok, message):
            return report.require(ok, "PolicyData", f"{r.key}: {message}")

        current = n.get("data-role") in ("", "current")
        if not check(full_date(r.period) and r.released and r.number is not None
                     and n.get("data-role") in ("", "current", "history", "input"),
                     "need date, publication, numeric observation and correct role"):
            continue
        zone = ZoneInfo("Europe/Brussels" if m.startswith("EU-") else "America/New_York")
        published = r.released.astimezone(zone).date().isoformat()
        series, horizon, panel, bucket, window = (n.get("data-"+k) for k in ("series", "horizon", "panel", "bin", "window"))
        group = m, r.period, r.released, horizon, panel, n.get("data-item")
        identity = group, series, bucket, window
        check(identity not in seen, "duplicate policy observation")
        seen.add(identity)
        # XA-RVOL uses its last underlying observation's local trading day.
        if m not in {"US-IORB", "EU-DFR", "EU-MRO", "XA-RVOL"}:
            check(r.period <= published, "release precedes observation")
        if m in PATHS | DISTS | MPT | {"US-DOTS"}:
            check(bool(horizon.strip()), "missing forecast horizon")
        if m in DISTS | (PATHS - {"US-SME-GAP"}):
            survey = m.split("-")[1]
            version = survey, r.period, r.released
            check(versions.setdefault(version, n.get("data-start")) == n.get("data-start"),
                  "inconsistent issue date for the same survey")
        if m == "US-DOTS":
            check(horizon == "Longer run" or re.fullmatch(r"\d{4}", horizon) and horizon >= r.period[:4],
                  "SEP needs forecast year or Longer run")
            check(not current or horizon == str(int(r.period[:4]) + 1), "expected following year as current SEP")
        if m in MPT:
            check(report.scope.get("purpose") == "personal-education" and
                  any(node.within(report.sections["audit-trail"]) and not node.hidden()
                      and "data-mpt-notice" in node.attrs and "个人" in node.text() and "教育" in node.text()
                      for node in report.doc.nodes), "MPT needs a visible personal/educational use notice")
        if m in CALCULATED and not (m == "US-DOTS" and series == "COUNT"):
            try:
                calc(r, report.rows, check)
            except (ArithmeticError, ValueError, TypeError, OverflowError):
                check(False, "invalid derived inputs")
            if m == "US-DOTS":
                check(not current or series == "P50", "expected median as current SEP")
                if series != "REVISION":
                    totals.setdefault(group, []).append(r)
            continue
        check(n.get("data-source") in ("", "public") or n.get("data-provider") == "futu",
              "expected original public series or approved Futu series")
        if m == "US-DOTS":
            check(not current and re.fullmatch(r"\d+(?:\.\d+)?", bucket) and r.unit == "人"
                  and 0 <= r.number <= 100 and r.number == int(r.number), "invalid dot count")
            grouped[group][bucket] = r
        elif m in LEVELS:
            allowed = {"RATE", "P01", "P25", "P75", "P99", "VOLUME"} if m in ("US-SOFR", "US-EFFR") else {"RATE"}
            check(series in allowed and (not current or series == "RATE")
                  and (r.unit == "%" if series != "VOLUME" else r.unit == "十亿美元" and r.number >= 0),
                  "expected benchmark rate or named ancillary field")
            if m in ("US-SOFR", "US-EFFR", "EU-ESTR"):
                check(published > r.period, "overnight fixings are released after the observation day")
            elif report.as_of:
                check(r.period <= report.as_of.astimezone(zone).date().isoformat(), "policy rate not yet effective")
            if m == "US-IORB":
                effective = n.get("data-effective")
                check(full_date(effective) and effective <= r.period, "invalid IORB effective date")
                until = n.get("data-until")
                check(not until or full_date(until) and r.period < until, "IORB outside effective interval")
            grouped[group][series] = r
        elif m in EVENTS:
            check(window in {"statement", "press", "full", "minutes"} and (not current or window == "full")
                  and r.unit == "bp", "invalid FOMC event window or unit")
            if m == "US-FOMC-REACTION":
                check(series in {"UST2Y", "UST10Y", "ED1", "ED2", "ED3", "ED4"}, "unknown event instrument")
            else:
                check(series == m.split("-")[-1] and (window != "minutes" or series != "SHOCK"), "wrong event series")
            event = timestamp(n.get("data-event"))
            check(event and event <= r.released and event.astimezone(zone).date().isoformat() == r.period,
                  "event time differs from event date or follows availability")
        elif m in PATHS | DISTS:
            us = m.startswith("US-")
            check(r.unit == "%" and full_date(n.get("data-start")) and n.get("data-start") <= r.period < published,
                  "expected survey start, deadline and subsequent publication")
            if us:
                check(n.get("data-item") == "FFTR", "need target federal funds rate")
                check(panel in {"Dealer", "Participant", "Combined"} and (not current or panel == "Combined")
                      and re.fullmatch(r"[1-9]\d*", n.get("data-n")), "need SME panel and sample count")
            else:
                check(not panel, "ECB aggregate survey has no SME panel")
            if m in DISTS:
                check(bucket.strip() and 0 <= r.number <= 100 and series == "PROB", "bad probability or missing bin")
                if not us:
                    check(r.period >= "2023-10-12" and full_date(horizon) and horizon >= r.period,
                          "SMA meeting distributions need dated horizons from the October 2023 round onward")
                    check(n.get("data-item") in {"FIRST", "SEC"} and (not current or n.get("data-item") == "FIRST"),
                          "identify the meeting relative to survey close")
                    sma_meetings[r.period, r.released].add((horizon, n.get("data-item")))
                grouped[group][bucket] = r
            else:
                items = {"FFTR"} if us else {"ESTR"} if m == "EU-SMA-ESTR" else {"DFR", "MRO", "MLF"}
                check(n.get("data-item") in items and series in {"P25", "P50", "P75"}
                      and (not current or series == "P50" and n.get("data-item") in {"FFTR", "DFR"}),
                      "invalid survey path or representative value")
                if m == "EU-SMA-PATH":
                    sma_rates[r.period, r.released, horizon].add(n.get("data-item"))
                grouped[group][series] = r
        elif m in MPT:
            check(full_date(horizon) and horizon >= r.period and n.get("data-target"), "need reference start and target")
            if m == "US-MPT-PATH":
                check(r.unit == "bp" and series in {"MEAN", "MODE", "P25", "P75"}, "invalid MPT rate")
                grouped[group][series] = r
            else:
                check(r.unit == "%" and series in {"CUT", "HIKE", "BIN"} and 0 <= r.number <= 100
                      and (series != "BIN" or bucket and n.get("data-partial") == "true"),
                      "MPT bins must be marked partial, never rescaled")
        elif m in YIELDS:
            check(r.unit == "%", "Treasury rates must be %")

    for (period, _), meetings in sma_meetings.items():
        report.require(len(meetings) == 2 and {m for _, m in meetings} == {"FIRST", "SEC"}
                       and len({h for h, _ in meetings}) == 2, "PolicyGroup",
                       f"{period}: need both SMA meetings with distinct horizons")
    for (period, _, horizon), items in sma_rates.items():
        report.require(items == {"DFR", "MRO", "MLF"}, "PolicyGroup",
                       f"{period}: need all three SMA policy rates for {horizon}")
    for group, entries in grouped.items():
        metric = group[0]
        label = next(iter(entries.values())).key
        def require(ok, msg):
            return report.require(ok, "PolicyGroup", f"{label}: {msg}")

        if metric in DISTS:
            if any(s.node.get("data-role") in {"", "current"} for s in entries.values()):
                if metric == "EU-SMA-DIST":
                    require("0" in entries and entries["0"].node.get("data-role") in {"", "current"},
                            "use the no-change bucket in the first survey meeting")
                else:
                    require(any(s.node.get("data-role") in {"", "current"} and
                                s.number == max(v.number for v in entries.values()) for s in entries.values()),
                            "use a modal SME probability bin")
            if metric == "EU-SMA-DIST":
                require(set(entries) == SMA_BINS, "need all eleven DFR moves including zero-probability bins")
            else:
                require(len(entries) >= 2 and all(r.node.get("data-bins") == str(len(entries)) for r in entries.values()),
                        "check SME source bin count")
                require(len({r.node.get("data-n") for r in entries.values()}) == 1, "mixed SME bin samples")
            tolerance = sum(Decimal("0.5").scaleb(r.number.as_tuple().exponent) for r in entries.values())
            require(abs(sum(r.number for r in entries.values()) - 100) <= tolerance,
                    "published probabilities do not sum to 100% within rounding")
        elif metric == "US-DOTS":
            for stat in totals.get(group, []):
                require(set(stat.node.get("data-inputs").split()) == {s.key for s in entries.values()},
                        "SEP statistic must use all rate levels")
            require(all(r.node.get("data-bins") == str(len(entries)) for r in entries.values()),
                    "incomplete dot grid")
        else:
            ordered = ["P01", "P25", "P50", "P75", "P99"]
            levels = [entries[k].number for k in ordered if k in entries]
            require(levels == sorted(levels), "inverted percentiles")
            if metric in PATHS:
                require(set(entries) == {"P25", "P50", "P75"}, "need all three survey quantiles per horizon")
