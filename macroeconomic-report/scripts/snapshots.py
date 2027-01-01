"""Personal STEP 2 snapshots. Capture now, select only original observations known by a later cutoff."""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import stat
import sys
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

if __package__:
    from . import cn_markets as cn, cn_rules, cn_sources, fedwatch, vendor_cli, vendor_sources, vendor_rules
    from . import cn_calculate, index_sessions, jp_tables, jp_sources, market_timing, vendor_markets, xa_iron
else:
    import cn_markets as cn
    import cn_rules, cn_sources, fedwatch, vendor_cli, vendor_sources, vendor_rules
    import cn_calculate, index_sessions, jp_tables, jp_sources, market_timing, vendor_markets, xa_iron

DEFAULT = Path.home() / "Library/Application Support/macroeconomic-report/snapshots"
SOURCES = {"bonds": cn.BOND_METRICS | {"CN-CREDIT"}, "watch": {"US-FEDWATCH"}, "calendar": cn_rules.SURVEYS,
           "poll": cn_rules.SURVEYS, "survey": cn_rules.SURVEYS, "csi": {"XA-CSI300"}, "jgb": market_timing.JGB, "dce": {xa_iron.METRIC}}
LIMIT = 16_000_000


class ArchiveAccessError(PermissionError):
    """Host must resolve access before publishing a personal snapshot selection."""

    def __init__(self, message, *, status="access_denied"):
        super().__init__(message)
        self.status = status


def encode(record):
    return (json.dumps(record, ensure_ascii=False, allow_nan=False, sort_keys=True) + "\n").encode()


def zoned(s):
    t = datetime.fromisoformat(s)
    if t.utcoffset() is None:
        raise ValueError("need a timezone")
    return t


def persist(root, kind, obj):
    """An entry is append-only. A partial write or a renamed file cannot pass selection."""
    raw = encode(obj)
    if len(raw) > LIMIT or kind not in SOURCES:
        raise ValueError("unexpected snapshot")
    folder = root / kind
    if root.is_symlink() or folder.is_symlink():
        raise ValueError("unsafe snapshot store")
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = folder / (sha256(raw).hexdigest()+".json")
    try:
        with path.open("xb") as f:
            f.write(raw)
    except FileExistsError:
        if path.is_symlink() or path.read_bytes() != raw:
            raise ValueError("snapshot collision")
    return path


def packet(kind, data, seen):
    return dict(kind=kind, observed=seen, data=data, format_version=1)


def take(kind, client=None):
    """Keep only allowlisted fields. Never write raw CLI replies or credentials."""
    now = vendor_cli.now()
    client = client or vendor_cli.Client()
    if kind == "bonds":
        url = cn.curve_url(None)
        raw = cn.fetch(url, post=True)
        seen = vendor_cli.now()
        _, _, tables = cn.chinabond(raw)
        return packet(kind, dict(source=url, response_sha256=sha256(raw).hexdigest(),
                                 tables=tables), seen.isoformat())
    if kind == "jgb":
        observations = []
        for url in (jp_sources.ROUTES["yields"], jp_sources.YIELD_JA):
            try:
                raw = cn.fetch(url)
                seen = vendor_cli.now()
                rows = list(jp_tables.market(raw))
                if rows:
                    observations.append(dict(source=url, observed=seen.isoformat(),
                                             response_sha256=sha256(raw).hexdigest(), rows=rows[-64:]))
            except cn.ERRORS:
                continue
        if not observations:
            raise ValueError("no Japanese current bulletin")
        return packet(kind, observations, vendor_cli.now().isoformat())
    if kind == "csi":
        end = now.astimezone(vendor_rules.SH).date()
        start = end - timedelta(days=440)
        sessions = vendor_markets.sessions(client, "SH", start, end)
        rows = vendor_markets.close_rows(client, "XA-CSI300", start, now, sessions)
        if not rows:
            raise ValueError("no verified CSI300 close")
        return packet(kind, dict(rows=[rows[d] for d in sorted(rows)],
                                 sessions={str(d): v for d,v in sessions.items()}), vendor_cli.now().isoformat())
    data = dict(policy={}, consensus_snapshots=[], evidence={})
    if kind == "watch":
        watch = fedwatch.futu_snapshot(client, now)
        data["policy"]["US-FEDWATCH"] = watch
        used = {watch["evidence_sha256"]}
    elif kind == "calendar":
        day = now.astimezone(vendor_rules.SH).date()
        issues = {}
        events = vendor_sources.calendar(client, cn_rules.SURVEYS, day, day+timedelta(days=30), now, issues)
        data["consensus_snapshots"] = [r for r in events if r["role"] == "consensus"]
        used = {r["attrs"]["evidence-sha256"] for r in data["consensus_snapshots"]}
        if not used:
            raise ValueError("no pre-release consensus available in this window")
    else:
        raise ValueError("unknown source")
    data["evidence"] = {digest: client.evidence[digest] for digest in used}
    return packet(kind, data, vendor_cli.now().isoformat())


def poll(record):
    """Review a public poll without converting a later retrieval into a pre-release timestamp."""
    code = record["metric"]
    release, posted = zoned(record["first_release"]), zoned(record["published"])
    cn_sources.validate_request(code, record["period"], release)
    cn_sources.public_url(record["source"], cn_sources.NBS, True, code)
    if posted >= release or posted > vendor_cli.now():
        raise ValueError("require a published poll strictly before release")
    if not record["pollster"].strip() or not record["excerpt"].strip() or len(record["excerpt"]) > 2000:
        raise ValueError("supply a named poll and short reviewed source excerpt")
    if record.get("kind") not in {"survey", "institution"}:
        raise ValueError("specify survey or institution")
    fields = {"metric", "period", "source", "pollster", "excerpt", "first_release", "published",
              "value", "unit", "sample", "method", "frozen", "kind", "exact"}
    if record.keys()-fields or record["unit"] != ("点" if code == "CN-PMI" else "%"):
        raise ValueError("check survey fields and unit")
    value = cn_sources.numeric(str(record["value"]))
    if not re.search(r"(?<![\d.])"+re.escape(value)+r"(?![\d.])", record["excerpt"]):
        raise ValueError("value not located in supplied evidence")
    if record.get("frozen") and zoned(record["frozen"]) > posted:
        raise ValueError("freeze after publication")
    if (release.astimezone(cn_sources.BJT).date() == posted.astimezone(cn_sources.BJT).date()
            and record.get("exact") is not True):
        raise ValueError("same-day survey requires verified ordering")
    review = cn_sources.survey([record["excerpt"]],code,record["period"],posted,release)
    if not review["candidates"]:
        raise ValueError("check forecast, period, measure and comparable basis")
    complete = all(str(record.get(k) or "").strip().lower() not in {"", "-", "—", "未披露", "暂无", "未知", "暂缺", "n/a", "none", "null"}
                   for k in ("sample","method","frozen"))
    grade = "C" if record["kind"]=="institution" else ("A" if complete else "B")
    return dict(record, survey_grade=grade, eligible=grade!="C", allow_surprise=grade=="A")


def accepted_surveys(work):
    """Re-use graded surveys only from the ledger and its validated, retained evidence."""
    if __package__:
        from . import codex_collect as cc
    else:
        import codex_collect as cc
    folder = work.resolve() / "codex-handoff"
    manifest = cc._read_manifest(folder/"manifest.json", published_only=True)
    if manifest["scope"].get("purpose") != "personal-education":
        raise ValueError("only personal research ledgers are eligible")
    ledger = cc._baseline(folder, manifest, reparse=True)
    if not ledger or not (folder/"validation-summary.json").is_file():
        raise ValueError("expected a sealed ledger with a verified index")
    checks = cc._read_object(folder/"browser-checks.json")
    files = {entry["metric"]:entry["files"] for entry in checks["checks"]}
    by_id = {r["id"]:r for r in ledger["rows"]}
    for row in ledger["rows"]:
        code = row["metric"]
        if code not in cn_rules.SURVEYS or row["role"]!="consensus" or row["status"]=="missing":
            continue
        attrs = {a["name"]:a["value"] for a in row["extra_attrs"]}
        actual = by_id[attrs["for"]]
        if actual["status"]=="missing" or not files[code]:
            continue
        grade = attrs.get("survey-grade","A")
        if grade not in {"A","B"} or zoned(row["released"])>=zoned(actual["released"]):
            raise ValueError("survey does not precede the original release")
        # The previous task's row identifiers and time of execution are not evidence of a new release.
        proof = dict(metric=code,period=row["period"],value=row["value"],unit=row["unit"],
                     basis=row["basis"],pollster=row["agency"],sources=row["links"],
                     published=row["released"],first_release=actual["released"],
                     first_series={a["name"]:a["value"] for a in actual["extra_attrs"]}.get("series"),
                     metadata={k:v for k,v in attrs.items() if k!="for"},
                     survey_grade=grade,allow_surprise=grade=="A",
                     ledger_sha256=checks["handoff_sha256"],
                     file_digests=sorted({checks["files"][f] for f in files[code]}))
        yield packet("survey",proof,ledger["collector"]["collected_at"])


def check_survey(data, seen):
    grade = data["survey_grade"]
    if (grade not in {"A","B"} or data["allow_surprise"]!=(grade=="A")
            or data["metric"] not in cn_rules.SURVEYS or not data["sources"] or not data["file_digests"]
            or any(not re.fullmatch("[a-f0-9]{64}",v) for v in [data["ledger_sha256"],*data["file_digests"]])
            or not zoned(data["published"])<zoned(data["first_release"])<=seen):
        raise ValueError("invalid archived survey evidence")
    return data


def unpack(raw, cutoff, expected=None):
    obj = json.loads(raw, object_pairs_hook=cn_calculate.unique)
    kind, data, seen = obj["kind"], obj["data"], zoned(obj["observed"])
    if (obj["format_version"] != 1 or kind not in SOURCES or (expected and kind!=expected)
            or seen > vendor_cli.now() or seen > cutoff):
        raise ValueError("snapshot outside retrieval or task cutoff")
    return kind, data, seen


def bond_rows(raw, cutoff):
    _, data, observed = unpack(raw, cutoff, "bonds")
    if data["source"] != cn.curve_url(None) or not re.fullmatch("[a-f0-9]{64}", data["response_sha256"]):
        raise ValueError("wrong curve evidence")
    points, _, tables = cn.bond_points(data["tables"])
    if tables["period"] > str(observed.astimezone(cn_sources.BJT).date()):
        raise ValueError("future curve")
    return [dict(r, source=data["source"], time_kind="observed", time_source=data["source"],
                 released=observed.isoformat(), access="personal-authorized", source_type="public",
                 retrieved=observed.isoformat(), basis=r["series"]+"，截止前已见同版估值，上界非首发")
            for r in points]


def jgb_rows(raw, cutoff):
    _, files, seen = unpack(raw, cutoff, "jgb")
    points = {}
    for doc in files:
        at = zoned(doc["observed"])
        if (at > seen or doc["source"] not in {jp_sources.ROUTES["yields"], jp_sources.YIELD_JA}
                or not re.fullmatch("[a-f0-9]{64}",doc["response_sha256"])):
            raise ValueError("invalid JGB snapshot metadata")
        for row in doc["rows"]:
            code, day = row["metric"], date.fromisoformat(row["period"])
            if (code not in jp_sources.rules.MARKETS or row["unit"]!="%" or row["series"]!=code[3:]
                    or row["quoted"]!=f"{day}T15:00:00+09:00" or day.weekday()>4):
                raise ValueError("invalid Japanese yield or tenor")
            if day > market_timing.jgb_latest_possible(at):
                continue
            key = code, day
            if key in points:
                if jp_tables.numeric(row["value"]) != jp_tables.numeric(points[key]["value"]):
                    raise ValueError("conflicting JGB versions")
                continue
            points[key] = dict(row, source=doc["source"], time_kind="observed", time_source=doc["source"],
                               retrieved=at.isoformat(), released=at.isoformat(),
                               role="history" if str(day)<market_timing.jgb_due(cutoff) else "candidate")
    return list(points.values())


def archive_path(directory=None):
    """Use the same location for inspection and first preparation."""
    env = os.environ.get("MACRO_SNAPSHOT_DIR")
    if directory is not None:
        return Path(directory).expanduser(), "explicit"
    return (Path(env).expanduser(), "environment") if env else (DEFAULT, "default")


def _inventory(store, wanted):
    # Path.is_dir() and glob() can both silently swallow a sandbox denial.
    try:
        mode = store.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISDIR(mode):
        raise ValueError("unsafe snapshot folder")
    folders = {p.name: p for p in store.iterdir() if p.name in SOURCES}
    files = {}
    for kind, codes in SOURCES.items():
        if not codes & wanted or kind not in folders:
            continue
        folder = folders[kind]
        if not stat.S_ISDIR(folder.lstat().st_mode):
            raise ValueError("unsafe snapshot folder")
        files[kind] = sorted(p for p in folder.iterdir() if p.suffix == ".json")
    return files


def preflight(directory=None):
    """Check listings only, without reading any personal snapshot payload."""
    store, source = archive_path(directory)
    try:
        files = _inventory(store, set().union(*SOURCES.values()))
    except PermissionError:
        return dict(status="access_denied", source=source, checked=None)
    if files is None:
        return dict(status="directory_missing", source=source, checked=0)
    count = sum(map(len, files.values()))
    return dict(status="accessible" if count else "accessible_but_empty", source=source, checked=count)


def select(store, cutoff, wanted, directory, *, audit=None):
    """Materialize a private, frozen subset in evidence. Never read the live store on replay."""
    inventory = _inventory(store, wanted)
    if audit is not None:
        audit.update(status="directory_missing", cutoff=cutoff.isoformat(), checked=0,
                     eligible=0, by_kind={}, excluded={})
    if inventory is None:
        return []
    excluded = {}

    def skip(reason, count=1):
        excluded[reason] = excluded.get(reason, 0) + count

    selected = []
    selected_names = set()
    for kind, files in inventory.items():
        candidates = []
        for file in files:
            info = file.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
                raise ValueError("unsafe snapshot file")
            raw = file.read_bytes()
            if sha256(raw).hexdigest() != file.stem:
                raise ValueError("snapshot digest mismatch")
            obj = json.loads(raw, object_pairs_hook=cn_calculate.unique)
            if zoned(obj["observed"]) > cutoff:
                skip("after_cutoff")
                continue
            _, data, seen = unpack(raw, cutoff, kind)
            if (cutoff-seen).days > (180 if kind in {"calendar", "poll", "survey"} else 45):
                skip("stale")
                continue
            if kind in {"survey","poll"} and data["metric"] not in wanted:
                skip("outside_scope")
                continue
            if kind=="watch" and data["policy"]["US-FEDWATCH"]["meeting"] < str(cutoff.astimezone(vendor_rules.NY).date()):
                skip("past_meeting")
                continue
            candidates.append((seen,file))
        # Preserve distinct survey vintages. Daily series only need recent observations here.
        limit = {"watch":1, "bonds":8, "calendar":180, "poll":500, "survey":500, "jgb":4, "csi":2, "dce":1}[kind]
        if len(candidates) > limit:
            skip("older_version", len(candidates) - limit)
        for seen,file in sorted(candidates,reverse=True)[:limit]:
            raw = file.read_bytes()
            if sha256(raw).hexdigest()!=file.stem:
                raise ValueError("snapshot changed during selection")
            _, data, _ = unpack(raw,cutoff,kind)
            if kind=="bonds":
                bond_rows(raw,cutoff)
            if kind=="jgb":
                jgb_rows(raw,cutoff)
            if kind in {"watch","calendar"}:
                raw = encode(data)  # native vendor_sources --snapshot schema
            if kind=="survey":
                raw = encode(check_survey(data, seen))
            if kind=="poll":
                raw = encode(poll({k:v for k,v in data.items() if k not in {"eligible","survey_grade","allow_surprise"}}))
            directory.mkdir(mode=0o700,parents=True,exist_ok=True)
            if directory.is_symlink():
                raise ValueError("unsafe snapshot destination")
            name = f"{kind}-{sha256(raw).hexdigest()}.json"
            dest = directory/name
            if name in selected_names:
                skip("duplicate")
                continue
            try:
                with dest.open("xb") as f:
                    f.write(raw)
            except FileExistsError:
                # A failed initial prepare may have staged valid bytes without a manifest.
                # Include those again, never skip them or overwrite an unknown file.
                info = dest.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("unsafe snapshot destination")
                if info.st_size != len(raw) or dest.read_bytes() != raw:
                    raise ValueError("different snapshot already present")
            selected_names.add(name)
            selected.append(dict(kind=kind,file="snapshots/"+name,observed=seen.isoformat(),
                                 sha256=sha256(raw).hexdigest()))
    if audit is not None:
        count = sum(map(len, inventory.values()))
        status = ("accessible_with_eligible_snapshots" if selected else
                  "no_eligible_vintage" if count else "accessible_but_empty")
        audit.update(status=status, checked=count, eligible=len(selected), excluded=excluded,
                     by_kind={k: sum(x["kind"] == k for x in selected) for k in inventory})
    return selected


def verified(root, item, manifest):
    """Do not trust paths or kinds supplied by a previously saved manifest."""
    if __package__:
        from . import evidence_store
    else:
        import evidence_store
    kind, name, sha = item["kind"], item["file"], item["sha256"]
    if (manifest["scope"].get("purpose") != "personal-education"
            or not SOURCES[kind].intersection(manifest["expected_metrics"])
            or name != f"snapshots/{kind}-{sha}.json" or not re.fullmatch("[a-f0-9]{64}",sha)):
        raise ValueError("unexpected snapshot identity or scope")
    raw = evidence_store.read(root,name,LIMIT)
    if sha256(raw).hexdigest()!=sha:
        raise ValueError("frozen snapshot changed")
    return raw


def csi_data(raw, cutoff):
    _, data, observed = unpack(raw, cutoff, "csi")
    market = "XA-CSI300"
    sessions = {date.fromisoformat(d):v for d,v in data["sessions"].items()}
    if not sessions or any(day.weekday()>4 or kind!="WHOLE" or index_sessions.session(market, day)=="CLOSED"
                           for day,kind in sessions.items()):
        raise ValueError("invalid mainland session calendar")
    rows = {}
    for r in data["rows"]:
        day = date.fromisoformat(r["period"])
        t = zoned(r["retrieved"])
        attrs = r["attrs"]
        if (day in rows or day not in sessions or day > index_sessions.expected(market, t, sessions)
                or t > observed or r["metric"] != market or r["series"]!="000300" or r["unit"]!="点"
                or r["source"]!=vendor_rules.market_url(market) or attrs["provider"]!="fuyao"
                or attrs["provider-id"]!="000300.SH" or attrs.get("session")!="WHOLE"
                or not re.fullmatch("[0-9a-f]{64}",attrs["evidence-sha256"])
                or not vendor_rules.decimal(r["value"])==vendor_rules.decimal(attrs["provider-value"])>0):
            raise ValueError("invalid archived CSI 300 close")
        rows[day] = dict(r, time_source=r["source"], time_kind="observed", released=t.isoformat())
    return rows, sessions


def iron_capture(paths):
    """Keep only the on-screen date, ordinal, price block and contract block. No HTML or profile state."""
    if not 2<=len(paths)<=32:
        raise ValueError("need 2–32 adjacent visible DCE daily sheets")
    if any(path.is_symlink() or not path.is_file() or path.stat().st_size>2_000_000 for path in paths):
        raise ValueError("invalid DCE extract")
    raw = xa_iron.visible_csv(paths)
    books = xa_iron.snapshots(raw)
    days = sorted(books)
    for prev,latest in zip(days,days[1:]):
        xa_iron.choose(prev,books[prev],latest,books[latest])
    visible = []
    for path in paths:
        txt = path.read_text(encoding="utf-8-sig")
        if re.search(r"(?i)<(?:script|form|iframe)|cookie|session|token|password|https?://", txt):
            raise ValueError("supply only the visible DCE day and two data blocks")
        block = list(xa_iron.visible_sheet(txt))
        if any(len(record)!=7 for record in block):
            raise ValueError("invalid DCE sheet")
        visible.append(txt)
    return packet("dce",dict(source=xa_iron.URL,sheets=visible,
                             csv_sha256=sha256(raw).hexdigest()),vendor_cli.now().isoformat())


def iron_rows(raw, cutoff, count):
    _, data, seen = unpack(raw, cutoff,"dce")
    if data["source"]!=xa_iron.URL or not 2<=len(data["sheets"])<=32:
        raise ValueError("invalid DCE daily source")
    csv_file=io.StringIO()
    writer=csv.writer(csv_file)
    writer.writerow(xa_iron.HEADER)
    days_seen=set()
    for text in data["sheets"]:
        rows=list(xa_iron.visible_sheet(text))
        if rows[0][0] in days_seen:
            raise ValueError("duplicate DCE date")
        days_seen.add(rows[0][0])
        writer.writerows(rows)
    table=csv_file.getvalue().encode()
    if sha256(table).hexdigest()!=data["csv_sha256"]:
        raise ValueError("visible DCE rows changed")
    books=xa_iron.snapshots(table)
    days=sorted(books)
    local=seen.astimezone(xa_iron.ZONE)
    if days[-1]>local.date() or days[-1]==local.date() and local.hour<15:
        raise ValueError("daily close could not yet be observed")
    out=[]
    for before,day in zip(days,days[1:]):
        row=xa_iron.choose(before,books[before],day,books[day])
        current=day==days[-1] and day==cutoff.astimezone(xa_iron.ZONE).date()
        out.append(dict(row,source=xa_iron.URL,time_kind="observed",time_source=xa_iron.URL,
                        role="current" if current else "history",released=seen.isoformat(),
                        retrieved=seen.isoformat(),access="free-anonymous",source_type="public"))
    return out[-count:]


def replay(path, kind, cutoff, wanted, count):
    """Rebuild rows from the immutable local file, never from a new network request."""
    if kind == "watch":
        found = []
        vendor_sources.prior_surveys(path,wanted,cutoff,found)
        if not found:
            raise ValueError("no eligible pre-cutoff meeting")
        w, = found
        return [dict(metric="US-FEDWATCH", source=w["source"], period=str(zoned(w["observed"]).astimezone(vendor_rules.NY).date()),
                     series=k, value=v, unit="%", meeting=w["meeting"], ranges=" ".join(w["ranges"]),
                     role="current" if k==w["modal_range"] else "input", released=w["observed"],
                     observed=w["observed"], evidence_sha256=w["evidence_sha256"])
                for k,v in w["probabilities_pct"].items()]
    if kind=="dce":
        return iron_rows(path.read_bytes(),cutoff,count)
    if kind=="bonds":
        # A credit-only topic still needs both original three-year points.
        points = bond_rows(path.read_bytes(),cutoff)
        codes = set(wanted)
        if "CN-CREDIT" in wanted:
            codes.update(("CN-MTN3","CN-CGB3"))
        return [dict(r,role="current" if r["metric"] in wanted else "input")
                for r in points if r["metric"] in codes]
    if kind=="csi":
        rows, sessions = csi_data(path.read_bytes(),cutoff)
        end = index_sessions.expected("XA-CSI300",cutoff,sessions)
        return [dict(rows[d],role="current" if d==end else "history") for d in sorted(rows)[-count:]]
    if kind=="jgb":
        points = jgb_rows(path.read_bytes(),cutoff)
        out = []
        for code in sorted(wanted):
            use = "JP-JGB10" if code=="XA-JP10" else code
            rs = sorted((v for v in points if v["metric"]==use),key=lambda r:r["period"])[-count:]
            for i,r in enumerate(rs):
                role = "current" if i==len(rs)-1 and r["role"]!="history" else "history"
                out.append(dict(r,metric=code,role=role))
        return out
    raise ValueError("unsupported snapshot type for numerical replay")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--personal-education", action="store_true", required=True)
    cli.add_argument("--store", type=Path, default=DEFAULT)
    cli.add_argument("--take", nargs="+", choices=sorted(SOURCES.keys()-{"poll","dce","survey"}),default=[])
    cli.add_argument("--retain-surveys",type=Path,help="verify a completed personal STEP 2 work directory before archiving its China surveys")
    cli.add_argument("--poll", action="append",type=Path,default=[])
    cli.add_argument("--iron-text",type=Path,action="append",default=[],
                     help="one verified visible official DCE daily table per date, never browser state")
    args = cli.parse_args()
    if not args.take and not args.poll and not args.iron_text and not args.retain_surveys:
        cli.error("select --take or --poll")
    status = {"saved":[], "errors":[]}
    if args.retain_surveys:
        try:
            records = list(accepted_surveys(args.retain_surveys))
            if not records:
                raise ValueError("no eligible evidenced China consensus")
            for obj in records:
                file=persist(args.store,"survey",obj)
                status["saved"].append(dict(kind="survey",metric=obj["data"]["metric"],
                                            file=str(file),observed=obj["observed"]))
        except cn.ERRORS as exc:
            cli.error(str(exc))
    if args.iron_text:
        try:
            obj=iron_capture(args.iron_text)
            iron_rows(encode(obj),zoned(obj["observed"]),31)
            status["saved"].append(dict(kind="dce",file=str(persist(args.store,"dce",obj)),observed=obj["observed"]))
        except cn.ERRORS as exc:
            cli.error(str(exc))
    for kind,path in [(k,None) for k in dict.fromkeys(args.take)]+[("poll",p) for p in args.poll]:
        try:
            if path and (path.is_symlink() or path.stat().st_size > 64000):
                raise ValueError("invalid poll file")
            obj = take(kind) if not path else packet("poll",poll(json.loads(path.read_bytes(),
                object_pairs_hook=cn_calculate.unique)),vendor_cli.now().isoformat())
            file = persist(args.store,kind,obj)
            status["saved"].append(dict(kind=kind,file=str(file),observed=obj["observed"]))
        except cn.ERRORS as err:
            status["errors"].append(dict(kind=kind,error=str(err) if isinstance(err,ValueError) else type(err).__name__))
    print(json.dumps(status,ensure_ascii=False,indent=2))
    return 2 if status["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())

