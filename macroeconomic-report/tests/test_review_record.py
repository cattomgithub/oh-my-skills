"""Offline checks. A structurally valid synthetic receipt is not proof of delegation."""

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from review_samples import (
    QUESTION,
    ROOT,
    TASK,
    add,
    ask,
    checks,
    complete,
    ev,
    rr,
    sample,
    scope,
    start,
    status,
    waiting,
)

from scripts.validate_report import validate_report


class ReviewCase(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.draft = start()
        self.final = complete(self.draft)

    def validate(self, raw, target=None, expected=0, contains=""):
        path = self.dir / "check.html"
        path.write_bytes(raw)
        with contextlib.redirect_stdout(io.StringIO()) as captured:
            code = validate_report(path, target)
        self.assertEqual(code, expected, captured.getvalue())
        self.assertIn(contains, captured.getvalue())


class RecordTests(ReviewCase):
    def test_V01_compatibility(self):
        path = self.dir / "legacy.html"
        path.write_bytes(sample())

        def cli(*args):
            return subprocess.run(
                [sys.executable, "-B", ROOT / "scripts/validate_report.py", *args],
                capture_output=True,
                check=False,
                text=True,
            )

        old = cli(path)
        self.assertEqual(old.returncode, 0)
        self.assertIn("无独立审阅记录", old.stdout)
        self.assertEqual(cli("--target", "final", path).returncode, 1)
        self.assertEqual(cli("--target", "invalid", path).returncode, 2)
        self.assertEqual(len(cli("--catalog").stdout.splitlines()), 245)
        self.assertEqual(path.read_bytes(), sample())
        self.validate(self.draft, "draft")
        self.validate(self.final, "final")
        self.validate(self.final, "draft", 1)

    def test_V02_relabel_does_not_approve(self):
        self.validate(self.draft.replace("待审稿".encode(), "正式报告".encode()), "final", 1)
        self.validate(sample().replace(b"<title>", "<title>【正式报告】".encode()), None, 1)
        with self.assertRaisesRegex(ValueError, "host"):
            rr.deliver(self.final, self.dir, "report.html", "final", rr.digest(self.final))
        self.assertFalse((self.dir / "report.html").exists())

    def test_V03_malformed_fails_closed(self):
        for old, new in [
            (b'data-review-trail="1"', b'data-review-trail="2"'),
            (b'data-task="T1"', b'data-task="T2"'),
            (b"<ol>", b'<ol id="review-status">'),
            (b'data-field="key"', b'data-field="z"'),
            (rr.STATUS.encode(), (rr.STATUS * 2).encode()),
            (rr.TRAIL.encode(), rr.TRAIL.encode() + b"<style>p{display:none}</style>"),
            (rr.TRAIL.encode(), rr.TRAIL.encode() + b"<script>void 0</script>"),
            (b'id="review-mandate"', b'id="review-gone"'),
        ]:
            with self.subTest(old=old, new=new):
                self.assertIn(old, self.final)
                self.validate(self.final.replace(old, new, 1), None, 1)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            add(ask(self.draft), "B1", *checks(), *checks())

    def test_V04_reference_and_revision(self):
        with self.assertRaisesRegex(ValueError, "unknown evidence"):
            add(ask(self.draft), "B1", ev("evidence", "无法定位", ref="GONE", result="verified"))
        raw = rr.begin(
            sample(view="first"),
            TASK,
            QUESTION,
            rr.freeze(TASK, QUESTION, scope()),
            self.final,
            "表述变化，需重审",
        )
        trail = raw.split(rr.TRAIL.encode())[1].split(b"</div>")[0]
        self.assertNotIn(b"#audit-", trail)
        self.assertIn(b"data-review-evidence", trail)
        self.validate(raw, "final", 1)
        self.validate(raw, "draft")
        self.validate(
            self.final.replace(b'<a href="#audit-N">N</a>', b'<a href="#audit-J">N</a>'), "final", 1
        )

    def test_V05_new_findings_override_approval(self):
        event = ev("issue", "新证据，需重查。", key="R", level="P1", claim="C1")
        raw = add(self.final, "B1", event)
        self.assertEqual(status(raw), "changes")
        self.validate(raw, "final", 1)
        with self.assertRaisesRegex(ValueError, "unresolved"):
            add(raw, "B1", ev("approve", "先前已经通过"))
        with self.assertRaisesRegex(ValueError, "duplicate approval"):
            add(self.final, "B1", ev("approve", "重复"))
        raw = waiting()
        self.validate(raw.replace(b'data-review-event="refer"', b'data-review-event="gone"'), "final", 1)

    def test_V06_exact_bytes(self):
        base = sample().replace(b"\n", b"\r\n").replace(b"<h1>", b"<h1>&amp; ")
        raw = rr.begin(base, TASK, QUESTION, rr.freeze(TASK, QUESTION, scope()))
        more = add(ask(raw), "B1", ev("pause", '测量 1 < 3 & 4 > 2，保留 "原文"。'))
        self.assertIn(b"&lt;", more)
        self.assertEqual(rr.content_id(raw), rr.content_id(more))
        self.validate(more, "draft")
        self.validate(more.replace(b"\r\n", b"\n", 1), "draft", 1, "stale approval")
        self.assertNotEqual(rr.content_id(raw), rr.content_id(self.draft))

    def test_V07_changes_invalidate(self):
        for token in (
            "就业增量",
            "2025-02-07",
            "source.txt",
            '"critical":',
            '"slope"',
            "2 月 3 日到",
            "置信度低",
            "</style>",
            'data-unit="%"',
            "免责声明",
        ):
            with self.subTest(token=token):
                self.assertIn(token.encode(), self.final)
                changed = self.final.replace(token.encode(), token.encode() + b" ", 1)
                self.assertNotEqual(rr.content_id(self.final), rr.content_id(changed))
                self.validate(changed, "final", 1)
        self.validate(self.final.replace(b"</style>", b"#review-status{display:none}</style>"), "final", 1)

    def test_V08_lock(self):
        lock = rr.freeze(TASK, QUESTION, scope())
        for plan in (
            dict(scope(), critical=[]),
            dict(scope(), asOf="2025-02-09 00:00 UTC"),
            dict(scope(), metrics=["US-NFP", "US-GDP"]),
        ):
            with self.assertRaisesRegex(ValueError, "scope lock"):
                rr.begin(sample(), TASK, QUESTION, rr.freeze(TASK, QUESTION, plan))
        changed = self.final.replace(b'["US-NFP"], "asOf"', b'[], "asOf"')
        self.validate(changed, "final", 1, "scope")
        with self.assertRaisesRegex(ValueError, "scope lock"):
            rr.begin(sample(), TASK, QUESTION + "新增", lock)

    def test_V09_exclusive_delivery(self):
        name = "report.html"
        dest = self.dir / name
        old = sample().replace(b'"use strict"', b'"old runtime"')
        dest.write_bytes(old)
        self.assertEqual(validate_report(dest), 1)
        accepted = rr.digest(self.final)
        with self.assertRaisesRegex(ValueError, "changed"):
            rr.deliver(self.final + b"\n", self.dir, name, "final", accepted, host_checked=True)
        self.assertEqual(list(self.dir.iterdir()), [dest])
        new = rr.deliver(self.final, self.dir, name, "final", accepted, host_checked=True)
        self.assertEqual(new.name, "report-2.html")
        self.assertEqual(dest.read_bytes(), old)
        self.assertEqual(new.read_bytes(), self.final)
        self.validate(new.read_bytes(), "final")
