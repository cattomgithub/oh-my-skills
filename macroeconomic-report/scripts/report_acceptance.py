#!/usr/bin/env python3
"""Run checks against one trusted candidate and retain local, digest-bound receipts."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from . import collection_runtime, report_record
else:
    import collection_runtime, report_record

HERE = Path(__file__).resolve().parent
TRACKS = ("static", "interactive", "visual")
require = report_record.require


def digest(path):
    require(path.is_file() and not path.is_symlink(), f"missing or unsafe file: {path.name}")
    h = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def location(candidate, expected, *, create=False):
    require(digest(candidate) == expected, "candidate changed since acceptance")
    base = candidate.parent / ".report-acceptance"
    directory = base / expected
    for path in (base, directory):
        require(not path.is_symlink(), "unsafe acceptance directory")
        if create:
            path.mkdir(mode=0o700, exist_ok=True)
        require(path.is_dir(), "missing acceptance receipts. Run report_acceptance.py static first")
    return directory


def write(directory, track, state, **fields):
    record = dict(version=1, sha256=directory.name, track=track, status=state,
                  checked_at=datetime.now(timezone.utc).isoformat(), **fields)
    with tempfile.NamedTemporaryFile("w", dir=directory, encoding="utf-8", delete=False) as tmp:
        json.dump(record, tmp, indent=2, ensure_ascii=False)
    os.replace(tmp.name, directory / (track + ".json"))
    return record


def marker(directory, track):
    return f"report-acceptance {track} sha256={directory.name}\n"


def unattempted(directory, track):
    # Deleting an interrupted or failed status does not erase that attempt.
    require(not any(directory.glob(track + "-*")), f"{track} was attempted. Retest instead of skipping")


def receipt(directory, track):
    path = directory / (track + ".json")
    require(path.is_file() and not path.is_symlink(), f"missing {track} acceptance receipt")
    data = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(data, dict) and data.get("version") == 1 and data.get("track") == track
            and data.get("sha256") == directory.name, f"invalid {track} acceptance receipt")
    return data


def check(directory, track):
    data = receipt(directory, track)
    state = data.get("status")
    if state == "unavailable" and track in ("interactive", "visual"):
        unattempted(directory, track)
        require(data.get("reason") and data.get("cause") in
                {"missing-node", "missing-skill", "missing-browser", "sandbox-denied"},
                f"{track} needs a specific environment limitation")
        return data
    code = data.get("exit_code")
    require((state == "passed" and type(code) is int and code == 0) or
            (track == "interactive" and state == "offline-only" and code == 2),
            f"{track} acceptance {state}, fix the candidate and recheck before delivery")
    folder = data.get("folder", "")
    require(isinstance(folder, str) and re.fullmatch(track + r"-[A-Za-z0-9_-]+", folder)
            and not (directory / folder).is_symlink(), "invalid evidence directory")
    evidence = data.get("files")
    require(isinstance(evidence, dict) and "check.log" in evidence, "missing verification log")
    if track == "visual":
        require(all(".taste-skill/look/" + name in evidence for name in
                    ("desktop.jpg", "phone.jpg", "1024x768.jpg", "768x1024.jpg", "320x720.jpg",
                     "overview.jpg", "story.jpg", "report.json")),
                "missing visual evidence")
    for name, sha in evidence.items():
        path = directory / folder / name
        require(path.resolve().is_relative_to((directory / folder).resolve()) and digest(path) == sha,
                f"{track} evidence changed")
    log = (directory / folder / "check.log").read_text(encoding="utf-8", errors="replace")
    require(log.startswith(marker(directory, track)), "wrong candidate or stage in check log")
    if track == "static":
        require("Summary: 0 FAIL," in log, "missing static pass")
    if track == "interactive":
        require(all(line in log for line in ("[PASS] 390 offline ", "[PASS] 1440 normal ")),
                "incomplete interactive verification")
        require(("Live charts unverified" in log) == (state == "offline-only"),
                "interactive status and CDN evidence differ")
    if track == "visual":
        results = json.loads((directory / folder / ".taste-skill/look/report.json").read_bytes())
        require({320, 390, 768, 1024, 1440} <= {v["width"] for v in results["views"]},
                "incomplete visual viewport coverage")
    return data


def verify(candidate, expected):
    """Return mandatory disclosures, or reject an incomplete/failed acceptance."""
    directory = location(candidate, expected)
    checks = {track: check(directory, track) for track in TRACKS}
    if checks["visual"]["status"] == "passed":
        review = receipt(directory, "review")
        require(review.get("status") == "passed" and review.get("note")
                and review.get("visual_sha256") == digest(directory / "visual.json"),
                "review the latest visual screenshots before delivery")
    return [f"{track}: {result['reason']}" for track, result in checks.items() if result["status"] != "passed"]


def tools(skill_dir):
    node = shutil.which("node")
    if not node:
        return None, None, "missing-node"
    version = subprocess.run([node, "--version"], text=True, capture_output=True, timeout=15, check=True)
    if int(version.stdout.lstrip("v").split(".")[0]) < 22:
        return None, None, "missing-node"
    locations = [Path.home() / base / "design-taste-frontend" for base in
                 (".gemini/config/skills", ".agents/skills", ".codex/skills")]
    if skill_dir:
        locations.insert(0, skill_dir)
    skill = next((d.resolve() for d in locations if (d / "scripts/lib/browser.mjs").is_file()), None)
    if not skill:
        return node, None, "missing-skill"
    # This only discovers the executable. It does not launch or attach to a browser.
    probe = subprocess.run([node, "--input-type=module", "-e",
                            "import {findBrowser} from " + json.dumps((skill / "scripts/lib/browser.mjs").as_uri())
                            + "; console.log(Boolean(findBrowser()))"], capture_output=True,
                           timeout=15, text=True, check=True)
    return node, skill, "missing-browser" if probe.stdout.strip() == "false" else None


def unavailable(directory, args):
    """Record a missing prerequisite only for tracks that have never started."""
    check(directory, "static")
    require(args.reason and args.reason.strip(), "explain which checks could not run")
    skill = None
    if args.review_denied:
        require(collection_runtime.macos_sandbox() in ("inside", "unknown"),
                "a sandbox denial requires a restricted host")
        cause = "sandbox-denied"
    else:
        # An outer sandbox can hide a fully installed tool. Do not call this
        # missing software just because the inner host could not resolve it.
        collection_runtime.require_chrome_access()
        _, skill, cause = tools(args.skill_dir)
    selected = []
    for track in TRACKS[1:]:
        if (directory / (track + ".json")).exists():
            check(directory, track)  # A failed test can never become an environment skip.
        elif cause or (track == "visual" and not (skill / "scripts/look.mjs").is_file()):
            unattempted(directory, track)
            selected.append(track)
    require(selected, "no missing prerequisite, run each available check")
    for track in selected:
        write(directory, track, "unavailable", reason=args.reason.strip(), cause=cause or "missing-skill")
    print(json.dumps({"unavailable": selected, "reason": args.reason}, ensure_ascii=False))
    return 2


def run_check(directory, candidate, args):
    track = args.action
    if track != "static":
        check(directory, "static")
        collection_runtime.require_chrome_access()
        node, skill, cause = tools(args.skill_dir)
        require(not cause and (track != "visual" or (skill / "scripts/look.mjs").is_file()),
                f"{cause or 'missing-skill'}: use unavailable to disclose the missing prerequisite")
    # Invalidate any previous pass before running, including on interruption.
    write(directory, track, "running")
    folder = Path(tempfile.mkdtemp(prefix=track + "-", dir=directory))
    log = folder / "check.log"
    code = None
    try:
        log.write_text(marker(directory, track), encoding="utf-8")
        if track == "static":
            raw = candidate.read_bytes()
            require(report_record.digest(raw) == directory.name, "candidate changed")
            with log.open("a", encoding="utf-8") as fp, contextlib.redirect_stdout(fp):
                validation = report_record.base_validation(raw)
                record = report_record.read_record(raw, validation)
                require(not record.legacy and not validation.archived_runtime,
                        "extract and attach the current runtime before acceptance")
                print(f"Summary: 0 FAIL, {validation.warns} WARN")
            code = 0
        else:
            # Only the exact candidate is exposed to look.mjs' loopback server.
            with tempfile.TemporaryDirectory(dir=folder) as web:
                copy = Path(web) / "candidate.html"
                copy.write_bytes(candidate.read_bytes())
                require(digest(copy) == directory.name, "candidate changed")
                command = ([node, HERE / "verify_report.mjs", copy, skill] if track == "interactive"
                           else [node, skill / "scripts/look.mjs", copy, "--kind", "site"])
                with log.open("ab") as fp:
                    code = subprocess.run(command, cwd=folder, stdout=fp, stderr=subprocess.STDOUT,
                                          timeout=900, check=False).returncode
                require(digest(copy) == directory.name, "candidate modified during verification")
        require(digest(candidate) == directory.name, "candidate changed during verification")
        output = log.read_text(encoding="utf-8", errors="replace")
        print(output[-3500:], file=sys.stderr)
        files = {"check.log": digest(log)}
        state, fields = "passed", {}
        if track == "interactive" and code == 2 and "Live charts unverified" in output:
            state = "offline-only"
            fields["reason"] = "CDN unavailable, live charts not verified"
        else:
            require(code == 0, f"{track} exited {code}, retain {log}")
        if track == "visual":
            images = folder / ".taste-skill/look"
            for p in images.glob("*"):
                if p.suffix in (".json", ".jpg"):
                    files[str(p.relative_to(folder))] = digest(p)
            fields["screenshots"] = str(images)
        record = write(directory, track, state, exit_code=code, folder=folder.name, files=files, **fields)
        check(directory, track)
        print(json.dumps(record, ensure_ascii=False))
        return code
    except Exception as exc:
        if track == "static" and log.is_file():
            print(log.read_text(encoding="utf-8", errors="replace")[-3500:], file=sys.stderr)
        print(f"Retain the failed candidate and log at {log}", file=sys.stderr)
        write(directory, track, "failed", error=str(exc), exit_code=code, folder=folder.name)
        raise


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="action", required=True)
    for action in (*TRACKS, "review", "unavailable", "status"):
        sub = subs.add_parser(action)
        sub.add_argument("candidate", type=Path)
        sub.add_argument("--sha256", required=True)
        if action in ("interactive", "visual", "unavailable"):
            sub.add_argument("--skill-dir", type=Path)
        if action == "review":
            sub.add_argument("--note", required=True)
            sub.add_argument("--reject", action="store_true")
        if action == "unavailable":
            sub.add_argument("--reason", required=True)
            sub.add_argument("--review-denied", action="store_true")
    args = cli.parse_args(argv)
    try:
        directory = location(args.candidate, args.sha256, create=args.action == "static")
        if args.action == "unavailable":
            return unavailable(directory, args)
        if args.action == "review":
            require(check(directory, "visual")["status"] == "passed" and args.note.strip(),
                    "review the actual screenshots and include a note")
            version = digest(directory / "visual.json")
            if not args.reject and (directory / "review.json").exists():
                previous = receipt(directory, "review")
                require(previous.get("status") != "failed" or previous.get("visual_sha256") != version,
                        "visual review rejected. Capture fresh screenshots before accepting")
            result = write(directory, "review", "failed" if args.reject else "passed",
                           note=args.note.strip(), visual_sha256=version)
            print(json.dumps(result, ensure_ascii=False))
            return int(args.reject)
        if args.action == "status":
            details = {k: receipt(directory, k)["status"] for k in (*TRACKS, "review")
                       if (directory / (k + ".json")).exists()}
            try:
                disclosures = verify(args.candidate, args.sha256)
            except (OSError, ValueError) as exc:
                print(json.dumps({"ready": False, "checks": details, "error": str(exc)}, ensure_ascii=False))
                return 1
            print(json.dumps({"ready": True, "checks": details, "disclosures": disclosures}, ensure_ascii=False))
            return 0
        return run_check(directory, args.candidate, args)
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, AttributeError, RecursionError,
            subprocess.SubprocessError, collection_runtime.BrowserUnavailable) as exc:
        print(f"[FAIL] ReportAcceptance: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
