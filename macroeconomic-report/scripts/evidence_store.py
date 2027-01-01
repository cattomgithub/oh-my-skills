"""Local STEP 2 evidence index. Only the collector parses external files, never the CLI receipt."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

if __package__:
    from . import cn_calculate, handoff_checks, market_timing, xa_review
    from . import validate_report as audit
else:
    import cn_calculate
    import handoff_checks
    import market_timing
    import validate_report as audit
    import xa_review

DYNAMIC = frozenset(
    """
US-FEDWATCH CN-USDCNH CN-PRIVMFG CN-PRIVSVC EU-PMIMFG EU-PMISVC
GL-KR10 GL-KR20 GL-KREXPORT GL-KRCHIP GL-INDIA GL-TWORDERS GL-PMI
XA-IRON XA-CSI300 XA-HSI XA-MOVE XA-GOLD XA-SILVER
""".split()
)
METHODS = {"direct", "web", "secondary", "vendor", "file", "blocked", "derived"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
ROOT = Path(__file__).resolve().parents[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(data):
    return (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def read_json(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=cn_calculate.unique)


def root_for(work):
    root = work.resolve() / "evidence"
    if root.is_symlink() or not root.is_dir():
        raise ValueError("expected an isolated evidence directory")
    return root


def local(root, name):
    """Resolve controlled, regular evidence files, never a device, link or path outside the task."""
    path = Path(name)
    if (
        path.is_absolute()
        or not path.parts
        or ".." in path.parts
        or "\\" in str(name)
        or str(path) != str(name)
        or any(part.startswith(".") for part in path.parts)
    ):
        raise ValueError("expected an evidence-relative name")
    p = root
    for part in path.parts:
        p = p / part
        if p.is_symlink():
            raise ValueError("symlinks are not evidence")
    if not p.is_file() or p.stat().st_nlink != 1:
        raise ValueError(f"missing or invalid evidence file: {name}")
    return p


def read(root, name, maximum=64_000_000):
    with local(root, name).open("rb") as stream:
        raw = stream.read(maximum + 1)
    if not raw or len(raw) > maximum:
        raise ValueError(f"empty or oversized evidence: {name}")
    return raw


def fingerprints(rows):
    """A changed series, original URL or release version is not a successful replay."""
    fields = (
        "metric",
        "series",
        "period",
        "value",
        "unit",
        "source",
        "role",
        "vintage",
        "quoted",
        "released",
        "time_kind",
        "time_source",
        "contract",
        "selection_day",
        "positions",
        "open_interest",
        "meeting",
        "ranges",
        "published",
        "inputs",
    )
    result = [{k: r[k] for k in fields if r.get(k) is not None} for r in rows]
    return sorted(result, key=lambda r: json.dumps(r, sort_keys=True, ensure_ascii=False))


def run_record(root, manifest, name, *, reparse):
    if not NAME.fullmatch(name):
        raise ValueError("invalid capture name")
    prefix = f"records/{name}/"
    raw = read(root, prefix + "capture.json")
    cap = read_json(raw)
    if (
        cap["lock"] != manifest["lock"]
        or cap["name"] != name
        or not cap["metrics"]
        or not set(cap["metrics"]) <= set(manifest["expected_metrics"])
    ):
        raise ValueError(f"capture {name} outside frozen task")
    files = {}
    for item in cap["artifacts"]:
        path = prefix + item["file"]
        if digest(read(root, path)) != item["sha256"] or path in files:
            raise ValueError(f"changed or duplicate source in {name}")
        files[path] = item["sha256"]
    if cap["method"] not in {"file", "browser", "direct"} or cap["exit_code"] not in {0, 1, 2}:
        raise ValueError("unknown acquisition method")
    info = dict(
        name=name,
        route=cap["route"],
        method=cap["method"],
        metrics=cap["metrics"],
        sandbox=cap["sandbox"],
        observed=cap["retrieved"],
        row_count=len(cap["rows"]),
        missing=cap.get("missing", cap["metrics"]),
        exit_code=cap["exit_code"],
        capture_sha256=digest(raw),
        files=files,
        error=cap.get("error"),
        replay_exit=None,
        matched=False,
    )
    if not cap["rows"]:
        if cap["exit_code"] == 0:
            raise ValueError("empty capture cannot be successful")
        info["status"] = "blocked" if cap.get("error") or cap.get("attempts") else "empty"
        return info, []
    replay_bytes = read(root, prefix + "replay.json")
    replay = read_json(replay_bytes)
    if (
        not files
        or replay.get("name") != name
        or replay.get("capture_sha256") != digest(raw)
        or replay["matched"] is not True
        or replay["exit_code"] not in (0, 2)
        or cap["exit_code"] not in (0, 2)
        or fingerprints(cap["rows"]) != fingerprints(replay["rows"])
    ):
        raise ValueError(f"capture/replay mismatch for {name}")
    if reparse:
        if __package__:
            from . import source_replay
        else:
            import source_replay
        fresh = source_replay.parse(root / prefix, manifest, cap)
        if fingerprints(fresh["rows"]) != fingerprints(replay["rows"]):
            raise ValueError(f"offline parser disagrees with {name}")
    info.update(
        replay_exit=replay["exit_code"],
        matched=True,
        replay_sha256=digest(replay_bytes),
        status="replayed" if not replay["exit_code"] else "replayed_needs_review",
    )
    return info, replay["rows"]


def preflight(root, manifest, name):
    raw = read(root, name, 5000)
    obj = read_json(raw)
    statuses = obj.get("providers", {})
    if (
        manifest["scope"].get("purpose") != "personal-education"
        or obj.get("lock") != manifest["lock"]
        or obj["task"] != manifest["task"]
        or not audit.timestamp(obj["checked_at"])
        or obj["sandbox"] not in {"inside", "outside", "unknown", "not-applicable"}
        or set(statuses) != {"futu", "hithink-finance"}
        or set(statuses.values())
        - {
            "ready",
            "not_logged_in",
            "probe_failed",
            "network_error",
            "permission_denied",
            "rate_limited",
            "launch_error",
            "unknown_response",
            "unavailable",
        }
    ):
        raise ValueError("invalid local preflight")
    return dict(providers=statuses, sandbox=obj["sandbox"], checked_at=obj["checked_at"], sha256=digest(raw))


def matching(row, attrs, point):
    urls = [x["href"] for x in row["links"]]
    if (
        point.get("source") not in urls
        or point.get("series") != attrs.get("series")
        or point["period"] != row["period"]
        or row["unit"] != point["unit"]
        or audit.numeric(row["value"], row["unit"]) != Decimal(str(point["value"]))
    ):
        return False
    if point.get("item")=="CME-HISTORICAL" and (attrs.get("item")!=point["item"] or row["role"]!="history"):
        return False
    if point.get("meeting") and point.get("ranges") != attrs.get("ranges"):
        return False
    for key in ("vintage", "meeting", "contract", "positions", "selection_day", "open_interest", "published"):
        if point.get(key) is not None and str(point[key]) != attrs.get(key.replace("_", "-")):
            return False
    if point.get("evidence_sha256") and point["evidence_sha256"] != attrs.get("evidence-sha256"):
        return False
    if point.get("time_kind") and attrs.get("time-kind") and point["time_kind"] != attrs["time-kind"]:
        return False
    for key in ("quoted", "released"):
        if point.get(key) and audit.timestamp(point[key]) != audit.timestamp(row[key]):
            return False
    return True


def require_preferred_time(row, attrs, related):
    """A retained untimed draft cannot override the checked version in a later run."""
    proofs = [
        (audit.timestamp(pt["released"]), pt["time_kind"], pt["time_source"])
        for _, pt in related
        if pt.get("released")
        and pt.get("time_kind")
        and pt.get("time_source")
        and attrs.get("series") == pt.get("series")
        and pt.get("unit") == row["unit"]
        and Decimal(str(pt["value"])) == audit.numeric(row["value"], row["unit"])
    ]
    if not proofs:
        return
    chosen = market_timing.preferred(proofs)
    if (audit.timestamp(row["released"]), attrs.get("time-kind"), attrs.get("time-source")) != chosen:
        raise ValueError(f"{row['id']}: use the strongest matching clock and its exact source")


def ois_checks(root, paths, rows, cutoff, files, *, reparse):
    """Bind the dedicated collector's index, every raw input, and the actual selected node."""
    if __package__:
        from . import us_ois
    else:
        import us_ois
    sources = [p for p in paths if Path(p).name == us_ois.SUMMARY]
    if not sources:
        raise ValueError("US-OIS: include the collector us-ois.json in review.metrics files, even on failure")
    observed, matches = [], {}
    for source in sources:
        record = read_json(read(root,source))
        directory = local(root,source).parent
        if (record.get("metric") != "US-OIS" or audit.timestamp(record.get("as_of")) != cutoff
                or not record.get("attempts") or not 1 <= record.get("limit",0) <= 100):
            raise ValueError("US-OIS: missing attempt or wrong collector cutoff")
        for spec in record["files"]:
            name = str(Path(source).parent / spec["file"])
            files[name] = digest(read(root,name,32_000_000))
            if files[name] != spec["sha256"]:
                raise ValueError("US-OIS: source file changed")
        if reparse:
            rebuilt = us_ois.rebuild(directory,record,cutoff,record["limit"])
            if any(record.get(k)!=v for k,v in rebuilt.items()):
                raise ValueError("US-OIS: source replay mismatch")
        observed.extend((source,r) for r in record["rows"])
    if any(r["role"]=="current" for _,r in observed) and not any(r["role"]=="current" for r in rows):
        raise ValueError("US-OIS: cannot silently exclude an available current node")
    def core(r):
        return {k:(sorted(v,key=lambda x:x["name"]) if k=="extra_attrs" else v)
                for k,v in r.items() if k not in {"id","role"}}
    for row in rows:
        found=[src for src,pt in observed if (row["role"]!="current" or pt["role"]=="current")
               and core(pt)==core(row)]
        if not found:
            raise ValueError("US-OIS: ledger node does not match saved source: "+row["id"])
        matches[row["id"]]=sorted(found)
    return matches


def bind(manifest, handoff, root, review, *, strict=False, reparse=False):
    """Compile checks from the exact expanded rows, never transcribe the final row IDs."""
    if (
        not isinstance(review, dict)
        or not isinstance(review.get("runs", []), list)
        or review.keys() - {"preflight", "runs", "metrics", "calendar"}
    ):
        raise ValueError("invalid review fields")
    personal = manifest["scope"].get("purpose") == "personal-education"
    if strict and personal and not review.get("preflight"):
        raise ValueError("record vendor_sources.py --preflight in the delegated sandbox")
    auth = preflight(root, manifest, review["preflight"]) if review.get("preflight") else None
    cutoff = audit.timestamp(manifest["scope"]["asOf"])
    codes = set(manifest["expected_metrics"]) | set(manifest["scope"].get("supplements", []))
    rows = defaultdict(list)
    for r in handoff["rows"]:
        rows[r["metric"]].append(r)
    codes.update(rows)
    files, runs, checks = {}, [], []
    for item in manifest.get("snapshots", []):
        if digest(read(root,item["file"]))!=item["sha256"]:
            raise ValueError("snapshot changed")
        files[item["file"]] = item["sha256"]
    calendar = {}
    if review.get("calendar"):
        path = local(root, review["calendar"])
        files[review["calendar"]] = digest(read(root, review["calendar"]))
        calendar = xa_review.calendar(path, codes, cutoff)
    by_code, points = defaultdict(list), defaultdict(list)
    for name in review.get("runs", []):
        if name in {v["name"] for v in runs}:
            raise ValueError("duplicate capture")
        info, observations = run_record(root, manifest, name, reparse=reparse)
        runs.append(info)
        for code in info["metrics"]:
            by_code[code].append(name)
        for p in observations:
            if p.get("source") and p["metric"] in codes:
                points[p["metric"]].append((name, p))
    notes = review.get("metrics", {})
    if not isinstance(notes, dict) or notes.keys() - codes:
        raise ValueError("review metrics outside frozen scope")
    current = {
        m: next((r for r in group if r["role"] == "current" and r["status"] != "missing"), None)
        for m, group in rows.items()
    }
    for code in sorted(codes):
        item = notes.get(code, {})
        if (
            not isinstance(item, dict)
            or item.keys() - {"method", "files", "note", "row_ids"}
            or "method" in item
            and item["method"] not in METHODS
            or not isinstance(item.get("note", ""), str)
            or len(item.get("note", "")) > 1000
            or not isinstance(item.get("files", []), list)
            or not all(isinstance(path, str) for path in item.get("files", []))
        ):
            raise ValueError(f"{code}: invalid review entry")
        ids = [r["id"] for r in rows[code]]
        if item.get("row_ids", ids) != ids:
            raise ValueError(f"{code}: reference list differs from actual ledger IDs")
        for path in item.get("files", []):
            if path not in files:
                files[path] = digest(read(root, path))
        if strict and personal and code in DYNAMIC and not by_code[code] and not item.get("note"):
            raise ValueError(f"{code}: missing evidence run or documented fallback")
        matches, clocks = {}, {}
        if code=="US-OIS" and strict and manifest["scope"].get("mandate") and not manifest.get("restored_sha256"):
            matches=ois_checks(root,item.get("files",[]),rows[code],cutoff,files,reparse=reparse)
        for r in rows[code]:
            rid = r["id"]
            if r["status"] == "missing":
                continue
            attrs = {x["name"]: x["value"] for x in r["extra_attrs"]}
            if strict and r["role"] == "current" and market_timing.market(code):
                required = market_timing.required(code, cutoff, calendar.get(code))
                if calendar.get(code, {}).get(r["period"], {}).get("state") == "closed":
                    raise ValueError(f"{rid} falls on a confirmed closure")
                if code in market_timing.SPREADS:
                    for part in market_timing.SPREADS[code]:
                        if part in codes and not current.get(part):
                            raise ValueError(f"{rid}: {part} has no current value, keep spread as history")
                if required and r["period"] < required:
                    raise ValueError(f"{rid} stale before {required}, keep history only")
            if (
                code == "XA-USDJPY"
                and r["source_type"] == "derived"
                and any(
                    pt["period"] == r["period"] and pt.get("series") == "BOJ-17-BID" for _, pt in points[code]
                )
            ):
                raise ValueError(
                    f"{rid}: replay found a BOJ bid for this date, cannot silently switch series"
                )
            if r["source_type"] == "derived" or r["role"] in {"consensus", "surprise"}:
                continue
            if strict and personal and market_timing.market(code):
                if not attrs.get("time-kind") or not attrs.get("time-source"):
                    raise ValueError(f"{rid}: set extra_attrs time-kind and time-source")
                clocks[rid] = dict(
                    kind=attrs["time-kind"], source=attrs["time-source"], released=r["released"]
                )
            urls = {x["href"] for x in r["links"]}
            related = [
                (n, p) for n, p in points[code] if p.get("source") in urls and p["period"] == r["period"]
                and (code!="US-FEDWATCH" or ((p.get("item")=="CME-HISTORICAL") ==
                     (attrs.get("item")=="CME-HISTORICAL") and p.get("meeting")==attrs.get("meeting")))
            ]
            if strict and personal and market_timing.market(code):
                require_preferred_time(r, attrs, related)
            selected = [(n, p) for n, p in related if matching(r, attrs, p)]
            if related and not selected:
                raise ValueError(f"{rid} {code}: version, series, value, unit or clock differs from replay")
            if strict and attrs.get("item")=="CME-HISTORICAL" and not selected:
                raise ValueError(f"{rid}: CME Historical needs a matching file replay")
            if selected:
                if code == "CN-USDCNH" and r["role"] == "current" and all(
                    any(not p.get(k) for k in ("quoted", "published", "released")) for _, p in selected
                ):
                    raise ValueError(f"{rid}: bind all three fixing times before publication")
                if r["role"] == "current" and all(p.get("role") == "history" for _, p in selected):
                    raise ValueError(f"{rid}: replay permits historical use only")
                matches[rid] = sorted({n for n, _ in selected})
            elif (
                strict
                and r["role"] == "current"
                and not attrs.get("provider")
                and (points[code] or personal and code in DYNAMIC)
            ):
                if not (
                    item.get("method") in {"web", "secondary", "direct", "file"}
                    and item.get("note")
                    and item.get("files")
                ):
                    raise ValueError(
                        f"{rid} {code}: need matching replay or documented, retained alternate source"
                    )
        checks.append(
            dict(
                metric=code,
                row_ids=ids,
                runs=by_code[code],
                matched_rows=matches,
                clocks=clocks,
                current_status=current[code]["status"]
                if current.get(code)
                else ("missing" if any(r["role"] == "current" for r in rows[code]) else "no_current"),
                method=item.get("method"),
                files=item.get("files", []),
                note=item.get("note", ""),
            )
        )
    if len({i for r in checks for i in r["row_ids"]}) != len(handoff["rows"]):
        raise ValueError("checklist must cover every row exactly once")
    result = dict(
        version=1,
        task_id=manifest["task"],
        lock=manifest["lock"],
        handoff_sha256=digest(encode(handoff)),
        row_count=len(handoff["rows"]),
        strict=strict,
        review=review,
        preflight=auth,
        files=files,
        runs=runs,
        checks=checks,
    )
    errors = handoff_checks.privacy_errors(result, root.parent, ROOT)
    if errors:
        raise ValueError(errors[0])
    return result
