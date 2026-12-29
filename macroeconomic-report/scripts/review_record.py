#!/usr/bin/env python3
"""Single-file research review journal. Verify consistency, not reviewer identity."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
from pathlib import Path

# Store the journal once, as readable HTML. Its canonical rendering is also
# the allowlist for everything excluded from the research-content checksum.
STATUS = '<p id="review-status">'
TRAIL = '<div id="review-trail" data-review-trail="1">'
TITLE = "<title>【"
SLOTS = ((TITLE, "】"), (STATUS, "</p>"), (TRAIL, "</div>"))
LABELS = {
    "unstarted": "待审稿 · 独立审阅未执行",
    "pending": "待审稿 · 独立审阅未完成",
    "changes": "待审稿 · 待修订",
    "arbitration": "待审稿 · 待仲裁",
    "human": "待审稿 · 待用户裁决",
    "recheck": "待审稿 · 修订后待复审",
    "approved": "正式报告 · 独立审阅通过",
}
# role, reader label, required fields (every event also carries a public note)
KINDS = {
    "version": ("A", "研究版本", ""),
    "ask": ("A", "发起独立审阅", ""),
    "pause": ("A", "暂停", ""),
    "resume": ("A", "新证据或用户要求继续", ""),
    "evidence": ("B", "证据复核", "ref result"),
    "claim": ("B", "判断核验", "key where refs result"),
    "issue": ("B", "审阅意见", "key claim level"),
    "reply": ("A", "主笔回应", "key"),
    "refer": ("A", "提交仲裁", "key option1 option2"),
    "rule": ("C", "独立仲裁", "key result"),
    "decision": ("用户", "人工裁决", "key result"),
    "reopen": ("B", "重新核查", "key"),
    "close": ("B", "复审处理", "key"),
    "approve": ("B", "本版通过", ""),
}
RESULTS = {
    "evidence": {"verified": "已复核", "conflict": "冲突", "unavailable": "无法核实"},
    "claim": {"supported": "有依据", "withdrawn": "已撤回", "revise": "需修订"},
    "rule": {
        "first": "采纳甲",
        "second": "采纳乙",
        "bounded": "分条件综合",
        "return": "退回补证",
        "undecided": "无法判定主次",
    },
    "decision": {"first": "采用甲", "second": "采用乙", "custom": "指定表述", "research": "继续补证"},
}
FIELDS = {
    "key": "编号",
    "where": "位置",
    "refs": "依据",
    "ref": "台账",
    "result": "结论",
    "claim": "相关判断",
    "level": "级别",
    "option1": "甲",
    "option2": "乙",
    "note": "说明",
}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
HASH = re.compile("[0-9a-f]{64}")
PRIVATE = re.compile(
    r"(?i)(?:file://|https?://|/(?:Users|home|private|var|tmp)/|[a-z]:[\\/]|"
    r"\b(?:bearer\s+|sk-[\w-]{10,}|(?:api[_-]?key|password|token)\s*[=:]))"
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
        "private locator, credentials or control characters in review text",
    )
    return value


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def freeze(task, question, scope):
    require(ID.fullmatch(task), "invalid task identifier")
    require(
        isinstance(scope, dict)
        and scope.get("mode") in ("topic", "region", "global")
        and isinstance(scope.get("asOf"), str),
        "missing scope mode or asOf",
    )
    public_text(question)
    plan = {k: scope.get(k) for k in ("mode", "asOf")}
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


def split_slots(raw):
    """Use raw bytes, never reconstructed DOM, character offsets or newline translation."""
    parts, values = [], []
    tail = raw
    for opening, closing in SLOTS:
        start, end = opening.encode(), closing.encode()
        require(raw.count(start) == 1 and start in tail, f"missing, duplicate or misplaced slot {opening}")
        left, rest = tail.split(start, 1)
        require(end in rest, f"unclosed slot {opening}")
        value, tail = rest.split(end, 1)
        parts.append(left + start)
        values.append(value.decode())
        tail = end + tail
    parts.append(tail)
    return parts, values


def content_id(raw):
    return digest(b"".join(split_slots(raw)[0]))


def names(value):
    items = value.split()
    require(
        items and all(ID.fullmatch(k) for k in items) and len(set(items)) == len(items),
        "expected unique space-separated identifiers",
    )
    return items


def marked(doc):
    return any(
        k.startswith("data-review-") or n.get("id").startswith("review-") for n in doc.nodes for k in n.attrs
    ) or any(
        re.search(r"独立(?:研究)?审阅(?:已)?通过|已通过独立(?:研究)?审阅|待审稿|【正式报告", n.text())
        for n in doc.by_tag["title"] + doc.by_tag["body"]
    )


@dataclass
class Finding:
    level: str
    claim: str
    status: str = "open"
    request: str = ""
    version: str = ""


class State:
    """Replay one task in order. Superseded replies never change active work."""

    def __init__(self, task, version, rows, targets, critical):
        self.task, self.current = task, version
        self.rows, self.targets, self.critical = rows, targets, critical
        self.findings = {}
        self.round = 0
        self.version = self.ticket = ""
        self.evidence, self.claims = {}, {}
        self.requests = set()
        self.versions = set()
        self.revisions = 0
        self.approved = self.paused = False

    @property
    def status(self):
        pending = {f.status for f in self.findings.values() if f.level != "P3"}
        if "human" in pending:
            return "human"
        if "arbitration" in pending:
            return "arbitration"
        if "open" in pending or "returned" in pending:
            return "changes"
        if self.approved:
            return "approved"
        if "decided" in pending or "answered" in pending or "implemented" in pending:
            return "recheck"
        if self.paused or self.ticket:
            return "pending"
        return "recheck" if self.round > 1 else "unstarted"

    def check_event(self, event):
        kind = event["kind"]
        require(kind in KINDS, "unknown event")
        fields = KINDS[kind][2].split()
        require(
            set(event) == {"task", "version", "ticket", "kind", "at", "note", *fields},
            f"{kind}: expected {fields} and note",
        )
        require(event["task"] == self.task and HASH.fullmatch(event["version"]), "wrong task or version")
        require(ID.fullmatch(event["ticket"]), "invalid request id")
        datetime.strptime(event["at"], "%Y-%m-%dT%H:%M:%SZ")
        for k in ["note", *fields]:
            public_text(event[k])
        for k in ("key", "claim", "ref"):
            if k in event:
                require(ID.fullmatch(event[k]), f"invalid {k}")
        if kind in RESULTS:
            require(event["result"] in RESULTS[kind], f"{kind}: invalid result")

    def apply(self, e):
        self.check_event(e)
        kind, ticket, ver = e["kind"], e["ticket"], e["version"]
        key, result = e.get("key"), e.get("result")
        if kind == "version":
            require(ver not in self.versions and ticket == f"V{self.round + 1}", "bad version sequence")
            require(
                self.revisions < 2, "revision limit: retain draft, resume only on new evidence or request"
            )
            require(self.status not in ("human", "arbitration"), "resolve pending disputes before revising")
            self.revisions += bool(self.version)
            self.versions.add(ver)
            self.version, self.ticket = ver, ""
            self.round += 1
            self.claims, self.evidence = {}, {}
            self.approved = self.paused = False
            return
        require(ver == self.version, "wrong or obsolete research version")
        if kind == "ask":
            require(
                ticket not in self.requests and not re.fullmatch(r"V[0-9]+", ticket),
                "duplicate review request",
            )
            self.requests.add(ticket)
            self.ticket, self.approved, self.paused = ticket, False, False
            self.claims, self.evidence = {}, {}
            return
        if kind == "resume":
            require(
                self.revisions == 2 and self.paused and ticket == self.ticket,
                "resume only after limit and pause",
            )
            self.revisions = 0
            return
        if kind == "pause":
            require(ticket == (self.ticket or f"V{self.round}"), "wrong pause request")
            self.approved, self.paused = False, bool(self.ticket)
            return
        if kind not in ("rule", "decision", "refer"):
            require(ticket == self.ticket, "wrong or expired review request")
        if kind == "approve":
            require(not self.approved, "duplicate approval")
            self.check_approval()
            self.approved, self.paused = True, False
            return
        self.approved = self.paused = False
        if kind == "evidence":
            ref = e["ref"]
            require(ref not in self.evidence, "duplicate evidence")
            if ver == self.current:
                require(ref in self.rows, f"unknown evidence {ref}")
                require(
                    result != "verified" or self.rows[ref].status != "missing", "cannot verify missing data"
                )
            self.evidence[ref] = result
            return
        if kind == "claim":
            refs, where = names(e["refs"]), names(e["where"])
            require(
                key not in self.claims and set(refs) <= self.evidence.keys(),
                "duplicate claim or unchecked evidence",
            )
            if ver == self.current:
                require(
                    set(where) <= self.targets.keys(), "claim location does not exist in body or abstract"
                )
            self.claims[key] = (where, refs, result)
            return
        if kind == "issue":
            require(
                key not in self.findings and e["claim"] in self.claims, "duplicate issue or unknown claim"
            )
            require(e["level"] in ("P0", "P1", "P2", "P3"), "unknown severity")
            self.findings[key] = Finding(e["level"], e["claim"], version=ver)
            return
        require(key in self.findings, "unknown issue")
        f = self.findings[key]
        if kind == "reply":
            require(
                f.status in ("open", "returned", "decided"), "cannot reply before decision or after closure"
            )
            f.status = "answered" if f.status != "decided" else "implemented"
        elif kind == "refer":
            require(f.level == "P2" and f.status == "answered" and self.ticket, "need answered P2")
            require(
                ticket not in self.requests
                and not re.fullmatch(r"V[0-9]+", ticket)
                and e["option1"] != e["option2"],
                "duplicate arbitration or options",
            )
            self.requests.add(ticket)
            f.request, f.status, f.version = ticket, "arbitration", ver
        elif kind in ("rule", "decision"):
            expected = "arbitration" if kind == "rule" else "human"
            require(
                ticket == f.request and f.status == expected and ver == f.version,
                "stale, duplicate or unsolicited ruling",
            )
            f.status = {"undecided": "human", "return": "returned", "research": "returned"}.get(
                result, "decided"
            )
            if f.status == "returned":
                f.level = "P1"
        elif kind == "reopen":
            require(f.status != "open", "already open")
            if f.status in ("arbitration", "human"):
                require(e["note"].startswith("新证据："), "pending ruling requires material new evidence")
            f.status, f.request, f.version = "open", "", ver
        elif kind == "close":
            require(f.status in ("answered", "implemented"), "missing response or unresolved arbitration")
            require(f.claim in self.claims and self.claims[f.claim][2] != "revise", "reassess affected claim")
            f.status = "closed"

    def check_approval(self):
        require(self.claims, "no judgments reviewed")
        require(
            all(
                f.status == "closed" or (f.level == "P3" and f.status == "answered")
                for f in self.findings.values()
            ),
            "unresolved issues",
        )
        require(all(x[2] != "revise" for x in self.claims.values()), "judgment requires revision")
        kept = [(loc, refs) for loc, refs, result in self.claims.values() if result == "supported"]
        require(kept, "no independently supported answer")
        if self.version != self.current:
            return
        where = {item for loc, _ in kept for item in loc}
        require(
            {k for k, v in self.targets.items() if v} <= where,
            "not all core positions independently reviewed",
        )
        require(self.critical <= self.evidence.keys(), "missing review of critical observations")
        require(
            "conflict" not in self.evidence.values(),
            "source conflict requires correction or missing disclosure",
        )
        needed = {ref for _, refs in kept for ref in refs}
        todo = list(needed)
        while todo:
            ref = todo.pop()
            require(self.evidence.get(ref) == "verified", f"unverified decisive evidence {ref}")
            for dep in self.rows[ref].node.get("data-inputs").split():
                if dep not in needed:
                    needed.add(dep)
                    todo.append(dep)


def render(parts, state, events):
    """Only this renderer writes the three bounded slots. Events are read back from visible fields."""
    label = LABELS[state.status]
    status = f'{label}　<a href="#review-trail">查看研究审阅记录</a>'
    verified = sum(v == "verified" for v in state.evidence.values())
    supported = sum(x[2] == "supported" for x in state.claims.values())
    pending = [k for k, f in state.findings.items() if f.status != "closed" and f.level != "P3"]
    todo = "、".join(pending) or ("无" if state.approved else "等待独立审阅或复审确认")
    coverage = f"证据已核实 {verified} / {len(state.evidence)}" if state.evidence else "尚无证据复核记录"
    lines = [
        "<h3>独立研究审阅记录</h3>",
        f"<p>{label}　任务 {state.task}　版本 V{state.round}</p>",
        (
            f"<p>本轮已登记判断 {len(state.claims)} 项，支持 {supported} 项。"
            f"{coverage}。待解决事项：{todo}。</p>"
        ),
        "<ol>",
    ]
    for i, e in enumerate(events, 1):
        kind = e["kind"]
        role, title, fields = KINDS[kind]
        version = e["version"]
        item = (
            f'<li data-review-event="{kind}" data-review-{kind}="{e.get("key", i)}" '
            f'data-task="{e["task"]}" data-version="{version}" data-ticket="{e["ticket"]}" '
            f'data-at="{e["at"]}"><strong>{role} · {title}</strong> '
            f"<small>{e['ticket']} · {e['at']}</small>"
        )
        if kind == "version":
            item += f"<br><code>{version}</code>"
        for k in fields.split() + ["note"]:
            value = e[k]
            if k == "result":
                value = RESULTS[kind][value]
            content = escape(value)
            if k in ("refs", "ref", "where") and version == state.current:
                prefix = "" if k == "where" else "audit-"
                content = " ".join(f'<a href="#{prefix}{x}">{x}</a>' for x in names(value))
            item += f'<br>{FIELDS[k]}　<span data-field="{k}">{content}</span>'
        lines.append(item + "</li>")
    lines.append("</ol>")
    return b"".join(x + y.encode() for x, y in zip(parts, [label, status, "\n".join(lines), ""]))


def read_events(trail):
    events = []
    for child in trail.children:
        if isinstance(child, str) or child.tag != "ol":
            continue
        for node in child.children:
            if isinstance(node, str):
                continue
            kind = node.get("data-review-event")
            require(kind in KINDS, "unknown event")
            e = {k: node.get("data-" + k) for k in ("task", "version", "ticket", "at")}
            e["kind"] = kind
            for el in node.children:
                if isinstance(el, str) or el.tag != "span":
                    continue
                k = el.get("data-field")
                value = el.raw()
                if k == "result":
                    value = {v: code for code, v in RESULTS.get(kind, {}).items()}.get(value, "")
                require(k in FIELDS and k not in e, "invalid or duplicate field")
                e[k] = value
            events.append(e)
    return events


def target_nodes(doc, sections):
    for tag, section in [("abstract", sections["abstract"]), ("report-body", sections["report-body"])]:
        for n in doc.nodes:
            if not n.within(section) or n.hidden():
                continue
            required = (
                "data-core-claim" in n.attrs
                or (
                    tag == "abstract"
                    and (n.tag == "li" or "data-conclusion-item" in n.attrs)
                    and not n.ancestor("li")
                )
                or (tag == "report-body" and n.tag == "h2")
            )
            if n.get("id") != "review-status" and (
                required or (n.get("id") and n.tag in {"h1", "h3", "p", "figure", "blockquote", "tr"})
            ):
                yield n, required


def replay(raw, validation, events):
    doc, scope = validation.doc, validation.scope
    parts, _ = split_slots(raw)
    mandate = doc.ids.get("review-mandate")
    require(
        mandate
        and not mandate.hidden()
        and mandate.within(validation.sections["audit-trail"])
        and all(isinstance(c, str) for c in mandate.children),
        "missing original mandate",
    )
    task = mandate.get("data-task")
    require(mandate.get("data-scope") == freeze(task, mandate.raw(), scope), "scope or question changed")
    ver = digest(b"".join(parts))
    targets = {}
    for node, required in target_nodes(doc, validation.sections):
        name = node.get("id")
        require(ID.fullmatch(name) or not required, "core claim position needs id")
        if name:
            targets[name] = required
    require(targets, "no addressable core claim")
    critical = {
        k
        for k, row in validation.rows.items()
        if row.metric in scope.get("critical", []) and row.node.get("data-role") in ("", "current")
    }
    state = State(task, ver, validation.rows, targets, critical)
    for i, event in enumerate(events, 1):
        try:
            state.apply(event)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"event {i}: {exc}") from exc
    require(state.version == ver, "stale approval: research content changed")
    return state, render(parts, state, events)


def check(raw, validation, target=None):
    doc = validation.doc
    if not marked(doc):
        require(not target, "independent review record required")
        print("[INFO] Legacy: 仅检查原有规则，无独立审阅记录")
        return None
    trail = doc.ids.get("review-trail")
    badge = doc.ids.get("review-status")
    require(
        trail
        and trail.within(validation.sections["audit-trail"])
        and not trail.hidden()
        and trail.get("data-review-trail") == "1"
        and badge
        and not badge.hidden()
        and badge.within(validation.sections["abstract"]),
        "missing, hidden or unsupported review controls",
    )
    require(
        all(
            n.within(trail) or n is trail or n is badge or n is doc.ids.get("review-mandate")
            for n in doc.nodes
            if n.get("id").startswith("review-")
        ),
        "unexpected review controls",
    )
    require(
        all(
            n.within(trail) or n is trail
            for n in doc.nodes
            if any(k.startswith("data-review-") for k in n.attrs)
        ),
        "misplaced review attributes",
    )
    require(doc.by_tag["title"][0].raw().startswith("【"), "missing title status")
    events = read_events(trail)
    state, expected = replay(raw, validation, events)
    require(raw == expected, "review status, record markup or reference mismatch")
    final = state.status == "approved"
    require(not target or final == (target == "final"), f"wrong target: {LABELS[state.status]}")
    print(
        f"[INFO] Review: {LABELS[state.status]} task={state.task} version={state.current} "
        f"positions={' '.join(sorted(state.targets))} (offline consistency only)"
    )
    return state, events


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def prepare(raw, task, question, lock):
    """Upgrade a trusted base document in memory without rewriting its original bytes."""
    v = base_validation(raw)
    require(not marked(v.doc), "use a clean three-section base when starting or revising")
    require(lock == freeze(task, question, v.scope), "wrong scope lock")
    mandate = f'<p id="review-mandate" data-task="{task}" data-scope="{lock}">{escape(question)}</p>'
    source = raw.decode()
    starts = [0] + [m.end() for m in re.finditer("\n", source)]
    insertions = []

    def insert(node, text, after=True):
        line, col, token = node.source_pos
        at = starts[line - 1] + col + (len(token) if after else len(token) - 1)
        insertions.append((at, text))

    insert(v.doc.by_tag["title"][0], "【】")
    insert(v.sections["abstract"], STATUS + "</p>")
    insert(v.sections["audit-trail"], mandate + TRAIL + "</div>")
    for i, (node, _) in enumerate(target_nodes(v.doc, v.sections), 1):
        if not node.get("id"):
            insert(node, f' id="core-{i}"', False)
    for at, text in sorted(insertions, reverse=True):
        source = source[:at] + text + source[at:]
    return source.encode()


def base_validation(raw):
    if __package__:
        from .validate_report import inspect_html
    else:
        from validate_report import inspect_html
    v = inspect_html(raw)
    require(not v.fails, "base report has static errors")
    return v


def begin(raw, task, question, lock, previous=None, note="初稿，等待独立审阅"):
    events = []
    if previous is not None:
        old = base_validation(previous)
        _, events = check(previous, old)
        require(
            old.doc.ids["review-mandate"].get("data-scope") == lock,
            "changing the frozen task requires a new report",
        )
    prepared = prepare(raw, task, question, lock)
    index = 1 + sum(e["kind"] == "version" for e in events)
    events.append(
        {
            "task": task,
            "version": content_id(prepared),
            "ticket": f"V{index}",
            "at": now(),
            "kind": "version",
            "note": note,
        }
    )
    return replay(prepared, base_validation(prepared), events)[1]


def append(raw, packet):
    """Packet sent by the host after comparing its actual returns. No companion file."""
    v = base_validation(raw)
    state, events = check(raw, v)
    require(
        isinstance(packet, dict)
        and set(packet) == {"task", "version", "ticket", "events"}
        and packet["task"] == state.task
        and packet["version"] == state.current,
        "wrong task, version or envelope",
    )
    incoming = packet["events"]
    require(isinstance(incoming, list) and incoming, "empty event list")
    for event in incoming:
        require(
            isinstance(event, dict)
            and not {"task", "version", "ticket"} & event.keys()
            and event.get("kind") != "version",
            "bad event",
        )
        events.append(
            dict({"at": now()}, **event, task=state.task, version=state.current, ticket=packet["ticket"])
        )
    return replay(raw, v, events)[1]


def extract(raw):
    """Recover the editable base of a reviewed file without executing it."""
    v = base_validation(raw)
    check(raw, v)
    parts, _ = split_slots(raw)
    node = v.doc.ids["review-mandate"]
    mandate = (
        f'<p id="review-mandate" data-task="{node.get("data-task")}" '
        f'data-scope="{node.get("data-scope")}">{escape(node.raw())}</p>'
    )
    empty = b"".join(parts)
    for marker, value in ((TITLE + "】", "<title>"), (STATUS + "</p>", ""), (mandate + TRAIL + "</div>", "")):
        require(empty.count(marker.encode()) == 1, "noncanonical editable base")
        empty = empty.replace(marker.encode(), value.encode(), 1)
    base_validation(empty)
    return empty


def deliver(raw, directory, name, target, expected_hash, *, host_checked=False):
    """Compare with the exact bytes checked by the host. Never overwrite a previous report."""
    require(target in ("draft", "final") and digest(raw) == expected_hash, "file changed since acceptance")
    require(target != "final" or host_checked, "host must check B/C receipts and user decisions")
    check(raw, base_validation(raw), target)
    base = Path(directory) / Path(name).name
    require(base.suffix == ".html" and ("待审稿" in base.name) == (target == "draft"), "incorrect file label")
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
    cmds = cli.add_subparsers(dest="action", required=True)
    freeze_cmd = cmds.add_parser("freeze", help="read scope JSON from stdin")
    start = cmds.add_parser("start")
    for cmd in (freeze_cmd, start):
        cmd.add_argument("--task", required=True)
        cmd.add_argument("--question", required=True)
    start.add_argument("--lock", required=True)
    revise = cmds.add_parser("revise")
    revise.add_argument("--previous", required=True, type=Path)
    revise.add_argument("--note", required=True)
    add = cmds.add_parser("append", help="read one event envelope from stdin")
    recover = cmds.add_parser("extract", help="recover a clean base to edit, keep original for revise")
    for cmd in (start, revise, add, recover):
        cmd.add_argument("source", type=Path)
        cmd.add_argument("-o", "--output", type=Path, required=True)
    copy = cmds.add_parser("deliver", help="host must check actual task returns BEFORE this step")
    copy.add_argument("source", type=Path)
    copy.add_argument("--target", choices=("draft", "final"), required=True)
    copy.add_argument("--sha256", required=True)
    copy.add_argument(
        "--host-checked",
        action="store_true",
        help="host has verified actual returns and technical acceptance, not proof of identity",
    )
    copy.add_argument("--dest", type=Path, required=True)
    args = cli.parse_args()
    try:
        if __package__:
            from .validate_report import strict_json
        else:
            from validate_report import strict_json
        if args.action == "freeze":
            print(freeze(args.task, args.question, strict_json(sys.stdin.read())))
            return
        raw = args.source.read_bytes()
        if args.action == "deliver":
            print(
                deliver(
                    raw,
                    args.dest.parent,
                    args.dest.name,
                    args.target,
                    args.sha256,
                    host_checked=args.host_checked,
                )
            )
            return
        if args.action == "extract":
            base = extract(raw)
            with args.output.open("xb") as f:
                f.write(base)
            print(f"{args.output} (working copy only)")
            return
        if args.action == "start":
            out = begin(raw, args.task, args.question, args.lock)
        elif args.action == "revise":
            previous = args.previous.read_bytes()
            old = base_validation(previous)
            mandate = old.doc.ids["review-mandate"]
            out = begin(
                raw, mandate.get("data-task"), mandate.raw(), mandate.get("data-scope"), previous, args.note
            )
        else:
            out = append(raw, strict_json(sys.stdin.read()))
        check(out, base_validation(out))
        with args.output.open("xb") as f:
            f.write(out)
        print(f"{args.output} sha256={digest(out)}")
    except (OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError) as exc:
        cli.exit(1, f"[FAIL] ResearchReview: {exc}\n")


if __name__ == "__main__":
    main()
