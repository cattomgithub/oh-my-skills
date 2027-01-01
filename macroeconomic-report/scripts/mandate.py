"""Portable research terms and local-only preparation context. No model calls."""
from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path
import re


def _modules():
    if __package__:
        from . import handoff_checks, jp_rules, validate_report
    else:
        import handoff_checks, jp_rules, validate_report
    return handoff_checks, jp_rules, validate_report


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def materials(paths):
    """Reject URL-as-file errors. Only digests go into the portable report."""
    files, hashes = [], []
    for name in paths:
        if re.match(r"^[a-z][a-z0-9+.-]*:", str(name), re.I):
            raise ValueError("use --reference for public URLs, --user-materials accepts local files only")
        p = Path(name).expanduser().resolve()
        if not p.is_file():
            raise ValueError("user material must be an existing regular file")
        h = hashlib.sha256()
        with p.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                h.update(chunk)
        files.append(str(p))
        hashes.append(h.hexdigest())
    if len(set(files)) != len(files):
        raise ValueError("duplicate user material")
    return files, hashes


def jp_required(scope):
    return scope.get("purpose") == "personal-education" and (
        scope.get("mode") == "global" or
        scope.get("mode") == "region" and "JP" in scope.get("regions", [])
    )


def ensure_japan(scope):
    if jp_required(scope):
        _, jp, _ = _modules()
        missing = set(jp.SUPPLEMENTS) - set(scope.get("supplements", []))
        if missing:
            raise ValueError("include Japan supplements before freezing: " + ", ".join(sorted(missing)))


def create(scope, *, kind, start, end, topics="", references=(), paths=()):
    refs = list(dict.fromkeys(references))
    _, hashes = materials(paths)
    terms = dict(version=2, kind=kind, start=start, end=end, topics=topics,
                 references=refs, material_sha256=hashes)
    validate(dict(scope, mandate=terms))
    return terms


def validate(scope):
    if "mandate" not in scope:
        return
    checks, _, vr = _modules()
    terms = scope["mandate"]
    if (not isinstance(terms, dict) or set(terms) != {"version", "kind", "start", "end", "topics",
                                                     "references", "material_sha256"}
            or terms["version"] != 2 or terms["kind"] not in ("annual", "period", "snapshot")):
        raise ValueError("invalid research mandate v2")
    cutoff = vr.timestamp(scope.get("asOf", ""))
    try:
        start, end = (date.fromisoformat(terms[k]) for k in ("start", "end"))
    except (TypeError, ValueError) as exc:
        raise ValueError("mandate dates must be YYYY-MM-DD") from exc
    if (not cutoff or not start <= end <= cutoff.date()
            or str(start) != terms["start"] or str(end) != terms["end"]
            or terms["kind"] == "snapshot" and start != end
            or terms["kind"] == "annual" and (start != date(start.year, 1, 1) or end != date(start.year, 12, 31))):
        raise ValueError("window must match kind and end by the zoned cutoff")
    topics = terms["topics"]
    if (not isinstance(topics, str) or len(topics) > 4000 or topics != " ".join(topics.split())
            or re.search(r"https?://|[\x00-\x1f\u202a-\u202e]", topics, re.I)
            or checks.private_text(topics, Path("/"), Path("/"))):
        raise ValueError("use single-line topics, put public URLs in --reference")
    refs = terms["references"]
    if (not isinstance(refs,list) or any(not isinstance(v,str) or checks.private_url(v) for v in refs)
            or len(set(refs)) != len(refs)):
        raise ValueError("require distinct safe public references")
    hashes = terms["material_sha256"]
    if not isinstance(hashes,list) or any(not isinstance(d,str) or not re.fullmatch("[a-f0-9]{64}",d) for d in hashes):
        raise ValueError("invalid material digest")
    ensure_japan(scope)


def descriptions(terms):
    return (f"{terms['start']} 至 {terms['end']} ({terms['kind']})",
            " ".join(filter(None, [terms["topics"], *terms["references"]])))


def context(manifest):
    """Also protect old CLI entry points when reusing a directory or resuming."""
    return digest({key:manifest.get(key, default) for key, default in
                   (("lock", ""), ("window",""), ("topics",""), ("user_materials", []),
                    ("material_sha256", []), ("snapshots", []), ("snapshot_preflight", None))})


def check_context(manifest, *, read_files=False):
    terms = manifest["scope"].get("mandate")
    if terms:
        if (manifest["window"], manifest["topics"]) != descriptions(terms):
            raise ValueError("window, topics or references differ from the frozen mandate")
        if manifest.get("material_sha256") != terms["material_sha256"]:
            raise ValueError("material list differs from the frozen mandate")
    if terms or "context_sha256" in manifest:
        if context(manifest) != manifest.get("context_sha256"):
            raise ValueError("preparation context or selected snapshots changed")
        if read_files and "restored_sha256" not in manifest:
            _, actual = materials(manifest.get("user_materials", []))
            if actual != manifest.get("material_sha256", []):
                raise ValueError("approved material changed since preparation")
