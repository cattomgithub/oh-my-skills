"""Browser integration: set MACRO_BROWSER_SKILL to a trusted design-taste-frontend directory."""

import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from review_samples import (
    ROOT,
    add,
    ask,
    complete,
    ev,
    inspect_html,
    revised,
    rr,
    sample,
    start,
    status,
    waiting,
)
from test_review_record import ReviewCase

SKILL = os.environ.get("MACRO_BROWSER_SKILL")


class SingleFileTests(ReviewCase):
    def test_H01_single_file(self):
        path = self.dir / "only.html"
        path.write_bytes(self.final)
        self.assertEqual(list(self.dir.iterdir()), [path])
        raw = path.read_bytes()
        v = inspect_html(raw)
        self.assertEqual(len(v.sections), 3)
        self.assertIn("本版通过", v.doc.ids["review-trail"].text())
        self.assertEqual(status(raw), "approved")
        self.assertNotIn(b".review.json", raw)

    def test_H02_large_ledger(self):
        original = inspect_html(sample(long=True))
        raw = complete(start(long=True))
        after = inspect_html(raw)
        self.assertEqual(len(after.rows), 299)
        self.assertEqual(sum(r.status == "missing" for r in after.rows.values()), 6)
        self.assertEqual(sum(r.node.get("data-role") == "current" for r in after.rows.values()), 23)
        self.assertEqual(original.scope, after.scope)
        self.assertEqual(list(original.rows), list(after.rows))
        self.assertEqual(original.payload("report-chart-data"), after.payload("report-chart-data"))
        self.validate(raw, "final", 0, "ALL 23/23")

    def test_H07_disclosure(self):
        for text in [
            "file:///private/test",
            "/Users/example/raw.csv",
            "token=test-secret",
            "https://internal.example/raw",
            "Bearer sample",
            "C:\\Users\\example\\test.csv",
        ]:
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "private"):
                add(self.draft, "V1", ev("pause", text))
        raw = add(self.draft, "V1", ev("pause", "别名 A <script> & 材料未获授权"))
        self.assertIn(b"&lt;script&gt;", raw)
        self.validate(raw, "draft")

    def test_H08_resume(self):
        pending = waiting()
        first = rr.deliver(pending, self.dir, "T1-待审稿.html", "draft", rr.digest(pending))
        raw = add(first.read_bytes(), "C1", ev("decision", "并列两种机制", key="M1", result="custom"))
        raw = add(raw, "B1", ev("reply", "落实意见", key="M1"))
        final = complete(revised(raw), "B2", [ev("close", "两案均已列出", key="M1")])
        last = rr.deliver(final, self.dir, "T1.html", "final", rr.digest(final), host_checked=True)
        self.assertEqual(first.read_bytes(), pending)
        self.assertEqual(status(first.read_bytes()), "human")
        self.assertEqual(status(last.read_bytes()), "approved")
        self.assertIn("并列两种机制", last.read_text())

    def test_H09_mixed_receipts(self):
        other = start(task="T2")
        self.assertNotEqual(rr.content_id(self.draft), rr.content_id(other))
        with self.assertRaisesRegex(ValueError, "wrong task"):
            ask(other)
        with self.assertRaisesRegex(ValueError, "wrong task"):
            rr.append(
                self.draft,
                {
                    "task": "T1",
                    "version": rr.content_id(other),
                    "ticket": "B1",
                    "events": [ev("ask", "任务二")],
                },
            )
        self.validate(
            self.final.replace(b'data-task="T1" data-version', b'data-task="T2" data-version', 1), "final", 1
        )


@unittest.skipUnless(SKILL, "set MACRO_BROWSER_SKILL for real Chrome checks")
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.html = cls.root / "test.html"
        with contextlib.redirect_stdout(io.StringIO()):
            cls.html.write_bytes(complete(start()))
        cls.output = cls.run_browser(cls.root)

    @classmethod
    def run_browser(cls, *args):
        return subprocess.run(
            ["node", ROOT / "scripts/verify_report.mjs", cls.html, SKILL, *args],
            capture_output=True,
            check=False,
            text=True,
            timeout=120,
        )

    def test_H03_search_and_link(self):
        self.assertIn("and review evidence link", self.output.stdout, self.output.stderr)
        self.assertIn("filters, print and citation", self.output.stdout)

    def test_H04_offline_mobile(self):
        self.assertIn("[PASS] 390 offline 1 charts", self.output.stdout, self.output.stderr)

    def test_H05_live_and_outage(self):
        self.assertEqual(self.output.returncode, 0, self.output.stderr)
        self.assertIn("[PASS] 1440 normal 1 charts", self.output.stdout)
        outage = self.run_browser("--block-cdn")
        self.assertEqual(outage.returncode, 2, outage.stderr)
        self.assertIn("Live charts unverified", outage.stderr)
        self.assertIn("review evidence link", outage.stdout)

    def test_H06_print(self):
        for width in [390, 1440]:
            self.assertTrue((self.root / f"{width}.pdf").read_bytes().startswith(b"%PDF"))
        self.assertEqual(self.output.stdout.count("filters, print and citation"), 2)
