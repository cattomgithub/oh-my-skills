#!/usr/bin/env python3
"""Freeze scope, bind a checked report to its task, and deliver exact accepted bytes."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from graphlib import TopologicalSorter
from html import escape
from pathlib import Path

if __package__:
    from . import legacy_report
else:
    import legacy_report

# Keep the input domain and serialization stable for existing STEP 2 manifests.
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
PRIVATE = re.compile(
    r"(?i)(?:file://|https?://|/(?:Users|home|private|var|tmp)/|[a-z]:[\\/]|"
    r"\b(?:bearer\s+|sk-[\w-]{10,}|(?:api[_-]?key|(?:estat[_ -]?)?app(?:lication)?[_ -]?id|password|token)['\"]?\s*[=:：]))"
)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def public_text(value):
    require(
        isinstance(value, str) and 0 < len(value) <= 4000 and value == " ".join(value.split()),
        "use nonempty single-line normalized text",
    )
    require(
        not PRIVATE.search(value) and not re.search(r"[\x00-\x1f\u202a-\u202e]", value),
        "private locator, credentials or control characters in task text",
    )
    return value


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def freeze(task, question, scope):
    require(isinstance(task, str) and ID.fullmatch(task), "invalid task identifier")
    require(
        isinstance(scope, dict)
        and scope.get("mode") in ("topic", "region", "global")
        and isinstance(scope.get("asOf"), str),
        "missing scope mode or asOf",
    )
    public_text(question)
    plan = {k: scope.get(k) for k in ("mode", "asOf")}
    if "mandate" in scope:
        if __package__:
            from . import mandate
        else:
            import mandate
        mandate.validate(scope)
        plan["mandate"] = dict(scope["mandate"], version=2)
    if "purpose" in scope:
        require(scope["purpose"] in ("personal-education", "general"), "invalid purpose")
        plan["purpose"] = scope["purpose"]
    for k in ("regions", "metrics", "critical", "supplements"):
        values = scope.get(k, [])
        require(
            isinstance(values, list)
            and all(isinstance(x, str) and ID.fullmatch(x) for x in values)
            and len(values) == len(set(values)),
            f"invalid scope {k}",
        )
        if k != "supplements" or values:
            plan[k] = sorted(values)
    return digest(json.dumps([task, question, plan], sort_keys=True, ensure_ascii=False).encode())


@dataclass(frozen=True)
class Mandate:
    task: str
    question: str
    lock: str
    legacy: bool = False


def base_validation(raw):
    if __package__:
        from .validate_report import inspect_html
    else:
        from validate_report import inspect_html
    v = inspect_html(raw)
    require(not v.fails, "base report has static errors")
    return v


def _check_evidence(v):
    """Verify declared dependencies. The author still checks the sources and reasoning."""
    # A bound report must be portable to the STEP 2 ledger, including uncited rows.
    require(all(ID.fullmatch(k) for k in v.rows), "ledger row IDs must use 1–80 ASCII characters")
    abstract, body = v.sections["abstract"], v.sections["report-body"]
    evidence = set()
    explicit_claim = False
    for node in v.doc.nodes:
        in_abstract = node.within(abstract)
        if (not (in_abstract or node.within(body)) or node.hidden() or node.ancestor("template")
                or node.tag in {"script", "style", "template"}):
            continue
        explicit = "data-core-claim" in node.attrs
        conclusion = (in_abstract and not node.ancestor("li")
                      and (node.tag == "li" or "data-conclusion-item" in node.attrs))
        if not (explicit or conclusion or (node.tag == "h2" and node.within(body))):
            continue
        explicit_claim |= explicit
        refs = node.get("data-evidence").split()
        require(node.text() and refs and len(refs) == len(set(refs)) and all(ID.fullmatch(k) for k in refs),
                f"L{node.line} {node.tag} {node.get('id')}: expected distinct data-evidence row IDs")
        evidence.update(refs)
    if not v.payload("report-chart-data").get("charts"):
        require(explicit_claim, "no-chart report needs a data-core-claim with evidence")
    require(evidence, "no core claim with supporting evidence")

    # Critical rows must be accounted for even if not cited as support. A disclosed
    # gap limits confidence but can never supply evidence for an affirmative claim.
    critical = set(v.scope.get("critical", []))
    graph = TopologicalSorter()
    todo = list(evidence)
    todo.extend(k for k, row in v.rows.items() if row.metric in critical
                and row.node.get("data-role") in ("", "current") and row.status != "missing")
    seen = set()
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.add(key)
        row = v.rows.get(key)
        require(row and row.status != "missing", f"missing or unknown evidence: {key}")
        inputs = row.node.get("data-inputs").split()
        graph.add(key, *inputs)
        todo.extend(inputs)
    graph.prepare()  # Reject cycles, including those in indirect inputs.


def _split_at_appendix(raw, validation):
    # Parser columns count characters, whereas the digest covers the exact UTF-8
    # bytes, including CRLF and any non-ASCII characters before the opening tag.
    line, column, tag = validation.sections["audit-trail"].source_pos
    text = raw.decode()
    offset = sum(len(s) + 1 for s in text.split("\n", line - 1)[:-1]) + column + len(tag)
    return text[:offset].encode(), text[offset:].encode()


def _markup(record, version):
    return (f'<p id="report-mandate" data-task="{record.task}" data-scope="{record.lock}" '
            f'data-content-sha256="{version}">{escape(record.question)}</p>').encode()


def has_record(doc):
    return ("report-mandate" in doc.ids or any(
        "data-content-sha256" in n.attrs or {"data-task", "data-scope"} <= n.attrs.keys()
        for n in doc.nodes
    ) or legacy_report.marked(doc))


def _unpack(raw, v):
    require(not v.fails, "base report has static errors")
    old = legacy_report.marked(v.doc)
    node = v.doc.ids.get("review-mandate" if old else "report-mandate")
    require(node and node.tag == "p" and node.parent is v.sections["audit-trail"]
            and not node.hidden() and not node.ancestor("table")
            and all(isinstance(c, str) for c in node.children),
            "missing or misplaced report mandate")
    require(not old or "report-mandate" not in v.doc.ids, "mixed report formats")
    require(all(n is node or ("data-content-sha256" not in n.attrs
                              and not {"data-task", "data-scope"} <= n.attrs.keys()) for n in v.doc.nodes),
            "duplicate task metadata")
    record = Mandate(node.get("data-task"), node.raw(), node.get("data-scope"), old)
    require(freeze(record.task, record.question, v.scope) == record.lock, "scope or question changed")
    if old:
        return record, legacy_report.strip_journal(raw, v, record)

    before, tail = _split_at_appendix(raw, v)
    marker = _markup(record, node.get("data-content-sha256"))
    require(tail.startswith(marker), "invalid task metadata or placement")
    after = tail[len(marker):]
    version = digest(before + _markup(record, "") + after)
    require(version == node.get("data-content-sha256"), "report content changed")
    _check_evidence(v)
    return record, before + after


def read_record(raw, validation):
    """Require a complete task for restore and delivery, even when a bare draft validates."""
    return _unpack(raw, validation)[0]


def attach(raw, task, question, lock):
    v = base_validation(raw)
    require(not has_record(v.doc), "extract an editable copy before attaching a task")
    require(lock == freeze(task, question, v.scope), "wrong scope lock")
    record = Mandate(task, question, lock)
    before, after = _split_at_appendix(raw, v)
    version = digest(before + _markup(record, "") + after)
    candidate = before + _markup(record, version) + after
    read_record(candidate, base_validation(candidate))
    return candidate


def extract(raw):
    original = base_validation(raw)
    record, editable = _unpack(raw, original)
    if original.archived_runtime:
        # The old bytes have already passed their original digest check. Only
        # replace the known runtime on the editable copy, never the archive.
        previous = original.doc.ids["report-runtime"].raw().encode()
        require(editable.count(previous) == 1, "ambiguous archived runtime")
        current = (Path(__file__).resolve().parents[1] / "assets" / "report.js").read_bytes()
        editable = editable.replace(previous, current, 1)
    if record.legacy:
        # The original and journal are verified above. Preserve the author's old
        # citations in the editable draft. Attaching it still requires current rules.
        if __package__:
            from .validate_report import parse_html
        else:
            from validate_report import parse_html
        doc = parse_html(editable)
        require(not doc.errors, "malformed editable copy")
    else:
        doc = base_validation(editable).doc
    require(not has_record(doc), "unexpected metadata in editable copy")
    return editable


def deliver(raw, directory, name, expected_hash, *, candidate=None):
    """Verify the accepted bytes and allocate a fresh name even under concurrent delivery."""
    require(digest(raw) == expected_hash, "file changed since acceptance")
    validation = base_validation(raw)
    record = read_record(raw, validation)
    require(not record.legacy and not validation.archived_runtime,
            "extract and self-check an updated copy before delivery")
    base = Path(directory) / Path(name).name
    require(base.suffix == ".html", "expected an .html file name")
    if __package__:
        from . import report_acceptance
    else:
        import report_acceptance
    require(candidate is not None, "provide the candidate path and run report_acceptance.py first")
    for limitation in report_acceptance.verify(Path(candidate), expected_hash):
        print(f"[WARN] Limited acceptance: {limitation}", file=sys.stderr)
    n = 1
    while True:
        dest = base if n == 1 else base.with_name(f"{base.stem}-{n}.html")
        try:
            with dest.open("xb") as f:
                f.write(raw)
            require(dest.read_bytes() == raw, "delivery readback failed")
            return dest
        except FileExistsError:
            n += 1


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    freeze_cmd = commands.add_parser("freeze", help="read the agreed scope JSON from stdin")
    bind = commands.add_parser("attach", help="bind a self-checked HTML report to the frozen task")
    edit = commands.add_parser("extract", help="extract an editable copy without changing the original")
    copy = commands.add_parser("deliver", help="save a new copy of the exact accepted HTML")
    for cmd in (freeze_cmd, bind):
        cmd.add_argument("--task", required=cmd is freeze_cmd)
        cmd.add_argument("--question", required=cmd is freeze_cmd)
    bind.add_argument("--lock")
    bind.add_argument("--manifest", type=Path, help="take task, question and lock from the verified handoff")
    for cmd in (bind, edit, copy):
        cmd.add_argument("source", type=Path)
    for cmd in (bind, edit):
        cmd.add_argument("-o", "--output", required=True, type=Path)
    copy.add_argument("--sha256", required=True)
    copy.add_argument("--dest", type=Path, required=True)
    args = cli.parse_args()
    try:
        if args.action == "freeze":
            if __package__:
                from .validate_report import strict_json
            else:
                from validate_report import strict_json
            print(freeze(args.task, args.question, strict_json(sys.stdin.read())))
            return
        raw = args.source.read_bytes()
        if args.action == "deliver":
            # Keep stdout usable as the actual (possibly numbered) delivery path.
            with contextlib.redirect_stdout(sys.stderr):
                dest = deliver(raw, args.dest.parent, args.dest.name, args.sha256, candidate=args.source)
            print(dest)
            return
        if args.action == "attach":
            if args.manifest:
                if __package__:
                    from . import codex_collect as cc
                else:
                    import codex_collect as cc
                plan = cc._read_manifest(args.manifest, published_only=True)
                for key in ("task", "question", "lock"):
                    require(getattr(args, key) in (None,plan[key]), f"{key} differs from manifest")
                    setattr(args, key, plan[key])
                directory = args.manifest.resolve().parent
                has_index = (directory/"browser-checks.json").is_file()
                baseline = cc._baseline(directory,plan,reparse=has_index)
                require(has_index or (baseline or {}).get("collector",{}).get("channel")=="chatgpt-desktop",
                        "missing bound collection evidence")
                require(baseline and (directory/"validation-summary.json").is_file(),
                        "attach needs an accepted handoff, not a restored ledger")
                body = (directory/"audit-rows.html").read_bytes().strip()
                expected = "\n".join(cc._render_row_html(r) for r in baseline["rows"]).encode()
                require(body == expected and body in raw, "embed the verified audit rows unchanged")
                verified = base_validation(raw)
                require(len(verified.rows)==len(baseline["rows"]) and
                        set(verified.scope.get("flags",[])) >= set(baseline["scope_snapshot"]["flags"]),
                        "unverified audit additions or removed handoff risk flags")
                require(["低","中","高"].index(verified.scope["confidence"]) <=
                        ["低","中","高"].index(baseline["scope_snapshot"]["confidence"]),
                        "do not raise confidence above the accepted ledger")
            require(args.task and args.question and args.lock, "provide --manifest or the original task, question and lock")
            out = attach(raw, args.task, args.question, args.lock)
        else:
            out = extract(raw)
        with args.output.open("xb") as f:
            f.write(out)
        print(f"{args.output} sha256={digest(out)}")
    except (OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError, ArithmeticError) as exc:
        cli.exit(1, f"[FAIL] ReportRecord: {exc}\n")


if __name__ == "__main__":
    main()
