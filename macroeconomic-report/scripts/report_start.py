#!/usr/bin/env python3
"""Start a frozen report without invoking a model. Emit short, copyable host actions."""
from __future__ import annotations

import argparse
from contextlib import suppress
from datetime import datetime
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile
import uuid

if __package__:
    from . import codex_collect as collect, collection_runtime as runtime, mandate, snapshots
else:
    import codex_collect as collect
    import collection_runtime as runtime
    import mandate
    import snapshots


def _publish_work(stage, work):
    """Expose a complete task exactly once, without replacing an existing directory."""
    if os.name == "nt":
        # Windows rename refuses an existing destination, including an empty one.
        stage.rename(work)
        return
    # POSIX rename may silently replace an empty directory. Reserve it exclusively first.
    work.mkdir(mode=0o700)
    reserved = work.lstat()
    try:
        stage.replace(work)
    except BaseException:
        # Never remove a replaced path or anything added by another process.
        with suppress(OSError):
            if os.path.samestat(reserved, work.lstat()):
                work.rmdir()
        raise


def prepare(args):
    cutoff = args.as_of or datetime.now().astimezone().replace(microsecond=0).isoformat()
    moment = collect.validate_report.timestamp(cutoff)
    if not moment:
        raise ValueError("--as-of requires date, time and zone")
    if args.year:
        start, end, kind = f"{args.year:04}-01-01", f"{args.year:04}-12-31", "annual"
    elif args.start:
        start, end, kind = args.start, args.end or str(moment.date()), "period"
        if start.endswith("-01-01") and end == start[:4]+"-12-31":
            kind = "annual"
    else:
        if args.end:
            raise ValueError("--end needs --start")
        start = end = str(moment.date())
        kind = "snapshot"
    if args.year and args.end:
        raise ValueError("--year already supplies the end date")
    scope = dict(mode="region" if args.regions else "topic" if args.metrics else "global",
                 asOf=cutoff, purpose=args.purpose)
    for key in ("regions", "metrics", "critical", "supplements"):
        if getattr(args, key):
            scope[key] = getattr(args,key)
    if mandate.jp_required(scope):
        scope["supplements"] = sorted(set(scope.get("supplements", [])) | collect.jp_rules.SUPPLEMENTS.keys())
    scope["mandate"] = mandate.create(scope, kind=kind, start=start, end=end, topics=args.topics,
                                        references=args.reference, paths=args.user_materials)
    task = uuid.uuid4().hex
    lock = collect.report_record.freeze(task,args.question,scope)
    metrics, _, surveys = collect.expected_metrics(scope)
    review = runtime.host_review()
    env = review["sandbox"]
    inventory = snapshots.preflight(args.snapshot_dir) if args.purpose == "personal-education" else None
    if inventory and (inventory["status"] == "access_denied" or
                      inventory["status"] == "directory_missing" and env in {"inside","unknown"}
                      and args.host == "antigravity"):
        return 4, dict(status="needs_host_review", phase="snapshot_preflight", snapshot_preflight=inventory,
                       message="归档不可见。仅审核本次准备命令，未创建清单。仍受限则停止并报告。")
    py, missing = runtime.collector_python()
    cli = collect.detect_codex() if args.host != "self" else {}
    if args.work_dir:
        path = args.work_dir.expanduser()
        if path.is_symlink():
            raise ValueError("choose a new directory, not a symlink")
        work = path.resolve()
        if work.is_relative_to(collect.ROOT.parent) or work.is_relative_to(Path.cwd().resolve()):
            raise ValueError("choose an exclusive staging directory outside the project")
        if work.exists():
            raise FileExistsError("work directory already exists")
        work.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    else:
        work = Path(tempfile.gettempdir()).resolve() / ("macro-report-" + task)
    window, topics = mandate.descriptions(scope["mandate"])
    # Directory listings alone cannot establish that each archived file is readable.
    # Stage on the same volume so a failed first prepare leaves the requested name free.
    with tempfile.TemporaryDirectory(prefix=".macro-prepare-", dir=work.parent) as tmp:
        stage = Path(tmp) / "task"
        stage.mkdir(mode=0o700)
        manifest = collect.prepare_handoff(task=task, question=args.question, scope=scope, lock=lock,
            work_dir=stage, window=window, topics=topics, user_materials=args.user_materials,
            snapshot_dir=args.snapshot_dir, host=args.host)
        # Snapshot paths are relative. Only the host-generated prompts need the final location.
        collect._publish(stage / collect.HANDOFF_DIRNAME, {
            "prompt-cli.md": collect._build_cli_prompt(manifest, work),
            "prompt-desktop.md": collect._desktop_prompt(manifest, work),
        })
        _publish_work(stage, work)
    folder = work / collect.HANDOFF_DIRNAME
    path = folder/"manifest.json"
    script = str(collect.ROOT/"scripts/codex_collect.py")
    def command(*params):
        return shlex.join([py, "-B", script, *map(str,params)])
    run = ["run", "--manifest", path, "--lock",lock, "--context-lock",manifest["context_sha256"]]
    if args.host == "antigravity":
        run.extend(["--host","antigravity"])
    if scope["mode"] == "global":
        run.extend(["--timeout","3600"])
    info=dict(status="prepared",task=task,question=args.question,work_dir=str(work),manifest=str(path),lock=lock,
              collector_python=py,missing_modules=missing,host_macos_sandbox=env,
              cli_found=cli.get("found"),cli_version=cli.get("version"),
              mode=scope["mode"],window=window,asOf=cutoff,expected_count=len(metrics),
              scope=scope,host_review=review,
              survey_count=len(surveys),supplements=scope.get("supplements",[]),
              critical=scope.get("critical",[]),references=args.reference,
              snapshot_preflight=manifest.get("snapshot_preflight"),
              snapshot_count=len(manifest.get("snapshots",[])),
              context_sha256=manifest["context_sha256"],
              review_run_once=args.host=="antigravity" and review["antigravity_review_required"],
              run=None if args.host=="self" else command(*run),
              status_command=command("status","--work-dir",work),
              validate=command("validate","--work-dir",work,"--replay"),
              collector_prompt=str(folder/"prompt-cli.md"),desktop_prompt=str(folder/"prompt-desktop.md"))
    return 0, info


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--question",required=True)
    p.add_argument("--purpose",choices=["personal-education","general"],default="general")
    p.add_argument("--host",choices=["antigravity","self","other"],default="antigravity")
    p.add_argument("--as-of")
    dates=p.add_mutually_exclusive_group()
    dates.add_argument("--year",type=int)
    dates.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--topics",default="")
    p.add_argument("--reference",action="append",default=[])
    p.add_argument("--user-materials",nargs="+",default=[])
    p.add_argument("--snapshot-dir",type=Path)
    p.add_argument("--work-dir",type=Path)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--regions",nargs="+")
    mode.add_argument("--metrics",nargs="+")
    p.add_argument("--critical",nargs="+")
    p.add_argument("--supplements",nargs="+")
    args=p.parse_args(argv)
    try:
        code, info=prepare(args)
    except snapshots.ArchiveAccessError as exc:
        code, info=4,dict(status="needs_host_review",phase="snapshot_preflight",
                          snapshot_preflight={"status": exc.status},
                          message="无法读取快照或暂存原件，未发布清单。仅审核本次准备命令，仍受限则停止。")
    except PermissionError:
        code, info=4,dict(status="needs_host_review",phase="prepare",message="准备时无法访问材料或暂存目录，未启动采集。")
    except (ValueError, OSError, TypeError) as exc:
        code, info=1,dict(status="error",message=str(exc))
    print(json.dumps(info,ensure_ascii=False,indent=2))
    return code


if __name__=="__main__":
    sys.exit(main())
