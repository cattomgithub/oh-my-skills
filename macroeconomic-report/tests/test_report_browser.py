"""Browser integration: set MACRO_BROWSER_SKILL to a trusted design-taste-frontend directory."""

import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from report_samples import QUESTION, ROOT, inspect_html, report_record, sample, start

SKILL = os.environ.get("MACRO_BROWSER_SKILL")


class SingleFileTests(unittest.TestCase):
    def setUp(self):
        self.log = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.log))

    def test_single_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "only.html")
            path.write_bytes(start())
            self.assertEqual(list(path.parent.iterdir()), [path])
            raw = path.read_bytes()
        report = report_record.base_validation(raw)
        self.assertEqual(list(report.sections), ["abstract", "report-body", "audit-trail"])
        mandate = report.doc.ids["report-mandate"]
        self.assertFalse(mandate.hidden())
        self.assertIn(QUESTION, mandate.text())
        self.assertEqual(report_record.extract(raw), sample())

    def test_large_ledger(self):
        original = inspect_html(sample(long=True))
        self.assertEqual(original.fails, 0, self.log.getvalue())
        self.log.truncate(0)
        self.log.seek(0)
        raw = start(long=True)
        after = report_record.base_validation(raw)
        report_record.read_record(raw, after)
        self.assertEqual(len(after.rows), 299)
        self.assertEqual(sum(r.status == "missing" for r in after.rows.values()), 6)
        self.assertEqual(sum(r.node.get("data-role") == "current" for r in after.rows.values()), 37)
        self.assertEqual(original.scope, after.scope)
        self.assertEqual(list(original.rows), list(after.rows))
        self.assertEqual(original.payload("report-chart-data"), after.payload("report-chart-data"))
        self.assertIn("ALL 37/37", self.log.getvalue())


@unittest.skipUnless(SKILL, "set MACRO_BROWSER_SKILL for real Chrome checks")
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.html = cls.root / "test.html"
        with contextlib.redirect_stdout(io.StringIO()):
            cls.html.write_bytes(start())
        cls.output = cls.run_browser(cls.html, cls.root)

    @classmethod
    def run_browser(cls, html, *args):
        return subprocess.run(
            ["node", ROOT / "scripts/verify_report.mjs", html, SKILL, *args],
            capture_output=True,
            check=False,
            text=True,
            timeout=120,
        )

    def test_search_and_link(self):
        self.assertEqual(self.output.stdout.count("report mandate visible"), 2, self.output.stderr)
        self.assertIn("filters, print and citation", self.output.stdout)

    def test_rejects_unclickable_links_and_css_hidden_references(self):
        path = self.root / "styles.html"
        for rule, reason in [
            (b'a[href^="#audit-"]{pointer-events:none}', "citation not clickable"),
            (b'[data-research-refs] li{display:none}', "public research reference"),
            (b'[data-research-refs] time{visibility:hidden}', "public research reference"),
            (b'[data-research-refs] a{opacity:0}', "public research reference"),
        ]:
            with self.subTest(rule=rule):
                path.write_bytes(sample().replace(b"</style>", rule + b"</style>"))
                result = self.run_browser(path, "--block-cdn")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(reason, result.stderr)

    def test_footnotes_follow_rendered_visibility(self):
        path = self.root / "visibility.html"
        hidden = b'<a hidden href="#audit-N">[N]</a>'
        path.write_bytes(sample().replace(b"</figure>", hidden + b"</figure>"))
        result = self.run_browser(path, "--block-cdn")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout.count("filters, print and citation"), 2)
        path.write_bytes(sample().replace(b"</figure>", b"<sup>[<span>N</span>]</sup></figure>"))
        result = self.run_browser(path, "--block-cdn")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("unexpected footnote", result.stderr)

    def test_online_chart_rejects_rendered_caption_footnotes(self):
        path = self.root / "chart-caption.html"
        path.write_bytes(sample().replace(b'"animation": false',
                                          b'"title":{"text":"Slope","subtext":"[S] [S0]"}, "animation": false'))
        result = self.run_browser(path)
        self.assertIn("[PASS] 390 offline", result.stdout, result.stderr)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("unexpected footnote", result.stderr)

    def test_offline_mobile(self):
        self.assertIn("[PASS] 390 offline 1 charts", self.output.stdout, self.output.stderr)

    def test_live_and_outage(self):
        self.assertEqual(self.output.returncode, 0, self.output.stderr)
        self.assertIn("[PASS] 1440 normal 1 charts", self.output.stdout)
        # Working copies without a task record must support the same interactions.
        base = self.root / "base.html"
        base.write_bytes(sample())
        outage = self.run_browser(base, "--block-cdn")
        self.assertEqual(outage.returncode, 2, outage.stderr)
        self.assertIn("Live charts unverified", outage.stderr)
        self.assertEqual(outage.stdout.count("filters, print and citation"), 2)
        self.assertNotIn("report mandate visible", outage.stdout)

    def test_print(self):
        for width in [390, 1440]:
            self.assertTrue((self.root / f"{width}.pdf").read_bytes().startswith(b"%PDF"))
        self.assertEqual(self.output.stdout.count("filters, print and citation"), 2)
