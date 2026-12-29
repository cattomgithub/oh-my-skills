"""Read-only migration of pre-existing HTML. Never execute, continue or endorse its journal."""

import hashlib
import re
from html import escape


def marked(doc):
    return any(n.get("id").startswith("review-") or any(k.startswith("data-review-") for k in n.attrs)
               for n in doc.nodes) or any(
        re.search(r"独立(?:研究)?审阅(?:已)?通过|已通过独立(?:研究)?审阅|待审稿|【正式报告", n.text())
        for n in doc.by_tag["title"] + doc.by_tag["body"]
    )


# These three values alone were excluded from the original UTF-8 content digest.
TITLE = "<title>【"
BADGE = '<p id="review-status">'
TRAIL = '<div id="review-trail" data-review-trail="1">'
ENTRY = re.compile(
    r'<li data-review-event="(?P<kind>version|ask|pause|resume|evidence|claim|issue|reply|refer|rule|decision|reopen|close|approve)"'
    r' data-review-(?P=kind)="[a-zA-Z0-9_-]+" data-task="(?P<task>[a-zA-Z0-9_-]+)"'
    r' data-version="(?P<version>[a-f0-9]{64})" data-ticket="(?P<ticket>[a-zA-Z0-9_-]+)"'
    r' data-at="(?P<at>[\dT:Z-]+)"><strong>[^<>]+</strong> <small>(?P=ticket) · (?P=at)</small>'
    r'(?P<code><br><code>(?P=version)</code>)?(?P<fields>.+)</li>'
)
FIELD = re.compile(
    r'<br>[^<>]+<span data-field="(key|where|refs|ref|result|claim|level|option1|option2|note)">'
    r'((?:[^<>]|<a href="#[a-zA-Z0-9_-]+">[a-zA-Z0-9_-]+</a>)+)</span>'
)


def _require(ok):
    if not ok:
        raise ValueError("incomplete or inconsistent legacy report")


def _check_lines(journal, label, task, digest, doc):
    """Only trust the task and version. Allow inert old text and local links, then discard them."""
    lines = journal.split("\n")
    _require(len(lines) >= 6 and lines[0] == "<h3>独立研究审阅记录</h3>"
             and re.fullmatch(r"<p>[^<>]+</p>", lines[2])
             and lines[3] == "<ol>" and lines[-1] == "</ol>")
    count = 0
    version = None
    for line in lines[4:-1]:
        entry = ENTRY.fullmatch(line)
        _require(entry and entry["task"] == task)
        is_version = entry["kind"] == "version"
        _require(is_version == bool(entry["code"]))
        if is_version:
            count += 1
            _require(entry["ticket"] == f"V{count}")
            version = entry["version"]
        _require(entry["version"] == version)
        fields = entry["fields"]
        pos = 0
        names = []
        while pos < len(fields):
            field = FIELD.match(fields, pos)
            _require(field)
            pos = field.end()
            name, value = field.groups()
            _require(name not in names)
            names.append(name)
            for target, text in re.findall(r'<a href="#([^"]+)">([^<]+)</a>', value):
                _require(name in ("where", "refs", "ref"))
                prefix = "" if name == "where" else "audit-"
                _require(version == digest and target == prefix + text and target in doc.ids)
        _require(names and names[-1] == "note")
    _require(version == digest and lines[1] == f"<p>{label}　任务 {task}　版本 V{count}</p>")


def strip_journal(raw, validation, record):
    doc = validation.doc
    trail, badge = doc.ids.get("review-trail"), doc.ids.get("review-status")
    _require(trail and trail.parent is validation.sections["audit-trail"] and not trail.hidden()
             and badge and badge.parent is validation.sections["abstract"] and not badge.hidden())
    parts, slots = [], []
    tail = raw.decode()
    for start, end in ((TITLE, "】"), (BADGE, "</p>"), (TRAIL, "</div>")):
        left, found, rest = tail.partition(start)
        value, closed, rest = rest.partition(end)
        _require(found and closed)
        parts.append(left + start)
        slots.append(value)
        tail = end + rest
    masked = "".join(parts) + tail
    label, status, journal = slots
    _require(re.fullmatch(r"待审稿 · (?:独立审阅未执行|独立审阅未完成|待修订|待仲裁|待用户裁决|修订后待复审)"
                          r"|正式报告 · 独立审阅通过", label)
             and status == f'{label}　<a href="#review-trail">查看研究审阅记录</a>')
    _check_lines(journal, label, record.task, hashlib.sha256(masked.encode()).hexdigest(), doc)
    mandate = (f'<p id="review-mandate" data-task="{record.task}" data-scope="{record.lock}">'
               f'{escape(record.question)}</p>')
    for marker, replacement in ((TITLE + "】", "<title>"), (BADGE + "</p>", ""),
                                (mandate + TRAIL + "</div>", "")):
        _require(masked.count(marker) == 1)
        masked = masked.replace(marker, replacement, 1)
    return masked.encode()
