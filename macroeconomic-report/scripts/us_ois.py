#!/usr/bin/env python3
"""Collect USD SOFR OIS forward nodes. Raw capture and replay never execute source code."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from zipfile import BadZipFile
from zlib import error as ZlibError

if __package__:
    from . import policy_data, validate_report, us_ois_dtcc as dtcc, us_ois_quotes as quotes
    from .evidence_store import read, read_json
else:
    import policy_data, validate_report, us_ois_dtcc as dtcc, us_ois_quotes as quotes
    from evidence_store import read, read_json


SUMMARY = "us-ois.json"
METRIC = "US-OIS"
ORDER = {"trade": 0, "quote": 1, "estimate": 2}
LABELS = {"trade": "单笔成交", "quote": "公开报价", "estimate": "机构估值"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2)+"\n").encode()


def now():
    return datetime.now(dtcc.UTC).replace(microsecond=0)


def _schedule(stamp):
    # Ranking only. A matching pair does not establish the parties' intent or a policy rate.
    # See the two dated Fed announcements linked in references/us-ois.md.
    if stamp < datetime(2025, 9, 6, tzinfo=dtcc.NY):
        return set()
    dates = ("2026-01-28 2026-03-18 2026-04-29 2026-06-17 2026-07-29 2026-09-16 2026-10-28 "
             "2026-12-09 2027-01-27 2027-03-17 2027-04-28 2027-06-09 2027-07-28 2027-09-15 ").split()
    if stamp >= datetime(2026, 11, 12, 12, 45, tzinfo=dtcc.NY):
        dates += ["2027-11-17", "2028-01-26"]  # October 2027 is a strategy meeting.
    else:
        dates += ["2027-10-27", "2027-12-08", "2028-01-26"]
    days = [date.fromisoformat(d) for d in dates]
    return set(zip(days, days[1:]))


def _label(point):
    if point.get("tenor"):
        return point["tenor"]
    if point.get("term"):
        return f"{point['start']} 起 {point['term']}"
    return f"{point['start']} 至 {point['end']}"


def _row(node, role):
    method = node["method"]
    interval = _label(node)
    attrs = {"series":"SOFR", "method":method, "time-kind":node["time_kind"],
             "time-source":node["time_source"], "evidence-sha256":node["sha256"]}
    attrs.update({k:str(node[k]) for k in ("start","end","term","tenor") if node.get(k)})
    if not node["quoted"]:
        attrs["quote-precision"] = "day"
    notes = [interval, LABELS[method], node["basis"]]
    if method == "trade":
        notes.append("执行时刻与 UTC 披露日末上界分列，不代表收盘或政策利率")
    if not node["quoted"]:
        notes.append("仅核纽约报价日，未披露精确时刻")
    key = node.get("identifier") or node["sha256"][:24]
    return dict(id="US-OIS-"+key, economy="美国", metric=METRIC, name="美元 SOFR OIS 远期固定利率",
                period=str(node["period"]), value=format(node["rate"],"f")+"%", unit="%",
                basis="，".join(notes), status="verified", role=role, agency=node["agency"],
                source_type=node.get("source_type","public"), access="free-anonymous",
                released=node["released"].isoformat(), quoted=node["quoted"].isoformat() if node["quoted"] else None,
                retrieved=node["retrieved"].isoformat(), links=[dict(label=node["agency"], href=node["source"])],
                inputs=[], extra_attrs=[dict(name=k,value=v) for k,v in attrs.items()])


def select(nodes, replaced, cutoff, limit):
    """One latest print per forward interval per NY day. Never average heterogeneous terms."""
    days = _schedule(cutoff)
    today = cutoff.astimezone(dtcc.NY).date()
    eligible = {}
    rejected = Counter()

    def latest(p):
        return p["quoted"] or p["released"], p.get("identifier", ""), p["sha256"]

    for node in nodes:
        if node.get("identifier") in replaced:
            rejected["superseded_or_duplicate"] += 1
            continue
        key = node["period"], _label(node), node["method"]
        previous = eligible.get(key)
        if previous:
            rejected["same_interval_same_day"] += 1
            if latest(previous) >= latest(node):
                continue
        eligible[key] = node

    def expired(n):
        if (today - n["period"]).days > 7:
            return True
        if n.get("start"):
            return n["start"] <= today
        # Use a lower bound on the forward delay. Never synthesize contractual dates.
        length, unit = re.fullmatch(r"(\d+)([DWMY])",n["tenor"].split("x")[0]).groups()
        return (today-n["period"]).days >= int(length)*{"D":1,"W":7,"M":28,"Y":365}[unit]

    def rank(n):
        start, end = n.get("start"), n.get("end")
        short = (end-start).days <= 120 if end else True
        return (expired(n), n["method"]=="estimate", -n["period"].toordinal(),
                (start,end) not in days, not short, ORDER[n["method"]], start or date.max, end or date.max,
                _label(n))

    selected = sorted(eligible.values(), key=rank)[:limit]
    selected_rows, coverage = [], []
    for i, node in enumerate(selected):
        role = "history" if expired(node) or node["period"] != selected[0]["period"] else "input" if i else "current"
        selected_rows.append(_row(node, role))
        coverage.append(f"{node['period']} {LABELS[node['method']]} {_label(node)}")
    return selected_rows, coverage, rejected


def _parse(raw, fname, retrieved, cutoff):
    """Return isolated file results. Never accept a partial parse of a corrupt ZIP."""
    match = dtcc.NAME.fullmatch(fname)
    if match:
        day = datetime.strptime(match[1], "%Y_%m_%d").date()
        if dtcc.published_by(day) > min(cutoff, retrieved):
            raise ValueError("incomplete_utc_publication_day")
        nodes, replaced, counts = dtcc.parse(raw, day)
    elif re.fullmatch(r"quoted-\d+\.json",fname):
        nodes = [quotes.quoted_node(read_json(raw),cutoff,retrieved)]
        replaced, counts = set(), Counter()
    else:
        raise ValueError("unexpected_source_file")
    for node in nodes:
        if not node.get("period"):
            node["period"] = node["quoted"].astimezone(dtcc.NY).date()
        node.update(sha256=digest(raw), retrieved=retrieved)
    return nodes, replaced, counts


def _error(exc):
    if isinstance(exc,HTTPError):
        return {401:"login_required",403:"access_denied",404:"no_archive",429:"rate_limited"}.get(exc.code,"http_error")
    if isinstance(exc,TimeoutError) or isinstance(exc,URLError) and isinstance(exc.reason,TimeoutError):
        return "timeout"
    if isinstance(exc,(OSError,HTTPException)):
        return "network_or_io"
    if isinstance(exc,(BadZipFile,ZlibError,NotImplementedError,EOFError)):
        return "invalid_archive"
    return str(exc) if re.fullmatch(r"[a-z_]{3,55}",str(exc)) else "invalid_content"


ERRORS = (OSError, HTTPException, ValueError, BadZipFile, csv.Error, ZlibError, NotImplementedError, EOFError)


def capture(directory, cutoff, *, days=3, archives=(), extracts=(), offline=False, market=False):
    """Capture in a fresh directory. A failed source cannot erase another valid source."""
    directory.mkdir(parents=True,exist_ok=False)
    attempts, files, leads = [], [], []

    def save(fname, raw, retrieved):
        nodes, _, counts = _parse(raw,fname,retrieved,cutoff)
        with (directory/fname).open("xb") as stream:
            stream.write(raw)
        files.append(dict(file=fname, sha256=digest(raw), retrieved=retrieved.isoformat()))
        attempts.append(dict(source=fname, status="parsed", reason="ok" if nodes else "no_qualifying_trade",
                             candidates=len(nodes), rejected=dict(counts)))

    def failed(source, exc):
        reason = _error(exc)
        if isinstance(exc, HTTPError):
            exc.close()
        attempts.append(dict(source=source,status="failed",reason=reason,
                             **({"http_status":exc.code} if isinstance(exc,HTTPError) else {})))
        return reason

    supplied = {p.name:p for p in archives}
    if len(supplied)!=len(archives) or any(not dtcc.NAME.fullmatch(f) for f in supplied):
        raise ValueError("use distinct DTCC archive filenames CFTC_CUMULATIVE_RATES_YYYY_MM_DD.zip")
    for fname,path in supplied.items():
        try:
            save(fname,read(path.parent,fname,32_000_000),now())
        except ERRORS as exc:
            failed(fname,exc)
    if not offline:
        latest = min(cutoff,now()).astimezone(dtcc.UTC).date()-timedelta(days=1)
        for i in range(days):
            fname = dtcc.archive_name(latest-timedelta(days=i))
            if fname in supplied:
                continue
            try:
                save(fname,policy_data.fetch(dtcc.BASE+fname),now())
            except ERRORS as exc:
                if failed(fname,exc) in ("login_required","access_denied","rate_limited","network_or_io","timeout"):
                    break
    for i, path in enumerate(extracts):
        try:
            data = read_json(read(path.parent,path.name,2_000_000))
            if data == []:
                raise ValueError("empty_extract")
        except ERRORS as exc:
            failed("extract-"+str(i),exc)
            continue
        for j,item in enumerate(data if isinstance(data,list) else [data]):
            try:
                save(f"quoted-{len(files)}.json",encoded(item),now())
            except ERRORS as exc:
                failed(f"extract-{i}-{j}",exc)
    if market and not offline:
        try:
            raw = policy_data.fetch(quotes.BLUEGAMMA)
            retrieved = now()
            leads.append(dict(quotes.market_leads(raw,cutoff,retrieved), response_sha256=digest(raw),
                              retrieved=retrieved.isoformat()))
            attempts.append(dict(source=quotes.BLUEGAMMA,status="lead",reason="year_end_anchor_only"))
        except ERRORS as exc:
            failed(quotes.BLUEGAMMA,exc)
    return dict(files=files, attempts=attempts, model_leads=leads)


def rebuild(directory, records, cutoff, limit):
    """Read saved source bytes independently of the live feed."""
    nodes, replaced, rejected = [], set(), Counter()
    seen = set()
    for item in records["files"]:
        if item["file"] in seen:
            raise ValueError("duplicate_input")
        seen.add(item["file"])
        raw = read(directory,item["file"],32_000_000)
        retrieved = validate_report.timestamp(item["retrieved"])
        if not retrieved or digest(raw)!=item["sha256"]:
            raise ValueError("source_digest_or_timestamp")
        trades, removed, reasons = _parse(raw,item["file"],retrieved,cutoff)
        nodes.extend(trades)
        replaced.update(removed)
        rejected.update(reasons)
    ids = Counter(n["identifier"] for n in nodes if n.get("identifier"))
    replaced.update(k for k,count in ids.items() if count > 1)
    rows, summary, excluded = select(nodes,replaced,cutoff,limit)
    rejected.update(excluded)
    current = next((r for r in rows if r["role"]=="current"),None)
    note = ("已选节点 " + "、".join(summary) + "。") if rows else ""
    note += "仅含可核样本，未覆盖所有会议和区间。不同执行时刻不构成同步曲线。"
    if not current:
        note += "US-OIS 无当期可核远期节点，保留历史与分源失败原因。"
    flags = ["estimated"] if current and dict((a["name"],a["value"]) for a in current["extra_attrs"])["method"]=="estimate" else []
    return dict(rows=rows, ois_coverage=note, rejected=dict(rejected), required_flags=flags,
                has_current=bool(current), excluded_reason=None if current else note,
                status="sampled" if current else "history_only" if rows else "unavailable")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--manifest",type=Path)
    group.add_argument("--as-of",help="zoned cutoff for standalone diagnostics")
    p.add_argument("--output-dir",required=True,type=Path,help="new capture directory, existing for --replay")
    p.add_argument("--archive",action="append",type=Path,default=[])
    p.add_argument("--quotes",action="append",type=Path,default=[])
    p.add_argument("--days",type=int,default=3,help="completed UTC publication days to fetch (1-14)")
    p.add_argument("--limit",type=int,default=12,help="maximum selected rows (1-100)")
    p.add_argument("--market",action="store_true",help="also read public BlueGamma model leads")
    p.add_argument("--offline",action="store_true",help="use only provided files")
    p.add_argument("--replay",action="store_true",help="verify stored files, rows and disclosures without network")
    args = p.parse_args(argv)
    directory = args.output_dir
    try:
        if args.manifest:
            if __package__:
                from . import codex_collect
            else:
                import codex_collect
            manifest = codex_collect._read_manifest(args.manifest)
            evidence = args.manifest.resolve().parent.parent/"evidence"
            if METRIC not in manifest["expected_metrics"] or not directory.resolve().is_relative_to(evidence):
                raise ValueError("US-OIS requires a frozen metric and an evidence output directory")
            args.as_of = manifest["scope"]["asOf"]
        cutoff = validate_report.timestamp(args.as_of)
        if not cutoff or not 1<=args.days<=14 or not 1<=args.limit<=100 or directory.is_symlink():
            raise ValueError("check zoned cutoff, days, limit and directory")
        if args.replay:
            if args.archive or args.quotes or args.market:
                raise ValueError("replay only accepts the original directory")
            saved = read_json(read(directory,SUMMARY))
            if (validate_report.timestamp(saved["as_of"])!=cutoff or not 1<=saved["limit"]<=100
                    or saved.get("metric")!=METRIC):
                raise ValueError("replay_scope")
            result = rebuild(directory,saved,cutoff,saved["limit"])
            if any(saved[k]!=v for k,v in result.items()):
                raise ValueError("replay_mismatch")
            print(json.dumps(dict(matched=True,rows=len(result["rows"]),has_current=result["has_current"])))
        else:
            if args.offline and (args.market or not (args.archive or args.quotes)):
                raise ValueError("offline needs --archive or --quotes, without --market")
            records = capture(directory,cutoff,days=args.days,archives=args.archive,extracts=args.quotes,
                              offline=args.offline,market=args.market)
            result = rebuild(directory,records,cutoff,args.limit)
            report = dict(candidate_only=True,metric=METRIC,as_of=cutoff.isoformat(),limit=args.limit,
                          research_routes=quotes.LINKS,**records,**result)
            with (directory/SUMMARY).open("xb") as stream:
                stream.write(encoded(report))
            print(encoded(report).decode(),end="")
        return 0 if result["has_current"] else 2
    except ERRORS+(KeyError,TypeError) as exc:
        print(json.dumps(dict(status="error",reason=str(exc) if isinstance(exc, ValueError) else type(exc).__name__)))
        return 1


if __name__=="__main__":
    sys.exit(main())
