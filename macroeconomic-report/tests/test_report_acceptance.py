"""Real static validation and synthetic browser outcomes for the delivery gate."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from report_samples import RAW, ROOT, start, sample, row
from scripts import report_acceptance as gate, report_record as rr, validate_report


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.candidate = self.work / "candidate.html"
        self.raw = start()
        self.sha = rr.digest(self.raw)
        self.candidate.write_bytes(self.raw)
        self.directory = self.work / ".report-acceptance" / self.sha
        self.enterContext(patch.object(gate.collection_runtime, "require_chrome_access"))
        self.enterContext(patch.object(gate, "tools", return_value=("node", self.work, None)))
        (self.work / "scripts").mkdir()
        (self.work / "scripts/look.mjs").touch()
        self.command("static")

    def command(self, stage, *args, code=0):
        self.assertEqual(gate.main([stage, str(self.candidate), "--sha256", self.sha, *args]), code)

    def simulate(self, track, rc=0, *, expect=None, truncated=False):
        def run(cmd, *, cwd, stdout, **options):
            self.assertEqual((cwd / cmd[2]).read_bytes(), self.raw)
            if track == "interactive":
                stdout.write(b"[PASS] 390 offline 1 charts\n")
                if rc == 2:
                    stdout.write(b"Live charts unverified\n")
                if not truncated:
                    stdout.write(b"[PASS] 1440 normal 1 charts\n")
            else:
                screens = cwd / ".taste-skill/look"
                screens.mkdir(parents=True)
                for name in ("desktop.jpg", "phone.jpg", "1024x768.jpg", "768x1024.jpg",
                             "320x720.jpg", "overview.jpg", "story.jpg", "report.json"):
                    if not truncated or name != "desktop.jpg":
                        (screens / name).write_bytes(b"test")
                (screens / "report.json").write_text(json.dumps(
                    {"views": [{"width": w} for w in [320, 390, 768, 1024, 1440]]}))
            return SimpleNamespace(returncode=rc)
        with patch.object(gate.subprocess, "run", side_effect=run):
            self.command(track, code=rc if expect is None else expect)

    def deliver(self):
        return rr.deliver(self.raw, self.work, "signed.html", self.sha, candidate=self.candidate)

    def test_requires_success_on_identical_candidate_and_current_screenshots(self):
        self.simulate("interactive")
        self.simulate("visual")
        with self.assertRaisesRegex(ValueError, "review"):
            self.deliver()
        self.command("review", "--note", "标题裁切", "--reject", code=1)
        with self.assertRaisesRegex(ValueError, "review"):
            self.deliver()
        self.command("review", "--note", "不可复用同一批已拒截图", code=1)
        self.simulate("visual")
        self.command("review", "--note", "复核后确认标题完整")
        self.simulate("visual")
        with self.assertRaisesRegex(ValueError, "latest visual"):
            self.deliver()
        self.command("review", "--note", "复核全部视口")
        self.command("status")
        self.assertEqual(self.deliver().read_bytes(), self.raw)

    def test_browser_failure_blocks_delivery_and_cannot_be_declared_unavailable(self):
        self.simulate("interactive")
        self.simulate("visual")
        self.command("review", "--note", "核对移动端与桌面显示")
        self.simulate("interactive", 1)
        with patch.object(gate, "tools", return_value=(None, None, "missing-node")):
            self.command("unavailable", "--reason", "当前环境缺少 Node", code=1)
        self.command("status", code=1)
        with self.assertRaisesRegex(ValueError, "interactive acceptance failed"):
            self.deliver()
        (self.directory / "interactive.json").unlink()
        with patch.object(gate, "tools", return_value=(None, None, "missing-node")):
            self.command("unavailable", "--reason", "旧尝试仍存在", code=1)
        self.assertFalse((self.work / "signed.html").exists())

    def test_sandbox_invisibility_is_not_a_missing_browser(self):
        with patch.object(gate.collection_runtime, "require_chrome_access",
                          side_effect=gate.collection_runtime.BrowserUnavailable("inside")), \
                patch.object(gate, "tools", return_value=(None, None, "missing-node")) as detect:
            self.command("unavailable", "--reason", "无法探测", code=1)
            self.command("interactive", code=1)
            detect.assert_not_called()
        self.assertFalse((self.directory / "interactive.json").exists())

    def test_outage_requires_completed_offline_checks(self):
        self.simulate("interactive", 2, truncated=True, expect=1)
        self.simulate("interactive", 2)
        self.simulate("visual")
        self.command("review", "--note", "已复核截图")
        self.assertIn("CDN", gate.verify(self.candidate, self.sha)[0])
        self.assertTrue(self.deliver().exists())

    def test_visual_exit_two_is_incomplete_and_missing_evidence_is_rejected(self):
        self.simulate("interactive")
        self.simulate("visual", 2, expect=1)
        self.command("review", "--note", "不应通过", code=1)
        self.simulate("visual", truncated=True, expect=1)
        with self.assertRaises(ValueError):
            self.deliver()
        self.simulate("visual")
        self.command("review", "--note", "已复核截图")
        image = Path(gate.receipt(self.directory, "visual")["screenshots"]) / "phone.jpg"
        image.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            self.deliver()

    def test_no_skip_if_browser_available_and_no_reuse_for_changed_bytes(self):
        self.command("unavailable", "--reason", "未尝试", code=1)
        with patch.object(gate.collection_runtime, "macos_sandbox", return_value="outside"):
            self.command("unavailable", "--review-denied", "--reason", "误报", code=1)
        with patch.object(gate.collection_runtime, "macos_sandbox", return_value="inside"):
            self.command("unavailable", "--review-denied", "--reason", "宿主明确拒绝", code=2)
        self.assertEqual(len(gate.verify(self.candidate, self.sha)), 2)
        self.candidate.write_bytes(self.raw + b"\n")
        with self.assertRaisesRegex(ValueError, "candidate changed"):
            self.deliver()
        self.candidate.write_bytes(self.raw)
        self.sha = "0"*64
        self.command("static", code=1)

    def test_receipts_cannot_be_transplanted_or_aliased(self):
        with patch.object(gate, "tools", return_value=(None, None, "missing-node")):
            self.command("unavailable", "--reason", "缺少 Node", code=2)
        path = self.directory / "static.json"
        valid = json.loads(path.read_text())
        path.write_text(json.dumps(dict(valid, sha256="0"*64)))
        with self.assertRaisesRegex(ValueError, "invalid static"):
            self.deliver()
        path.rename(self.directory / "redirect.json")
        path.symlink_to("redirect.json")
        with self.assertRaisesRegex(ValueError, "missing static"):
            self.deliver()

    def test_archived_runtime_can_be_verified_and_upgraded_only_on_editable_copy(self):
        # Stand in for the previous pinned script without duplicating that
        # entire implementation in a fixture. The content digest remains real.
        old = b"void 0;"
        data = self.raw.replace(RAW.encode(), old)
        blank = re.sub(rb'data-content-sha256="[a-f0-9]+"', b'data-content-sha256=""', data)
        archived = blank.replace(b'data-content-sha256=""',
                                 b'data-content-sha256="' + rr.digest(blank).encode() + b'"')
        with patch.object(validate_report, "ARCHIVED_RUNTIME", rr.digest(old)):
            original = rr.base_validation(archived)
            self.assertTrue(original.archived_runtime)
            rr.read_record(archived, original)
            self.assertEqual(rr.extract(archived), sample())
            with self.assertRaisesRegex(ValueError, "extract"):
                rr.deliver(archived, self.work, "old.html", rr.digest(archived))
            with self.assertRaisesRegex(ValueError, "static"):
                rr.base_validation(sample().replace(RAW.encode(), old))
            with self.assertRaisesRegex(ValueError, "static"):
                rr.base_validation(archived.replace(old, b"void 1;"))


def stress_report():
    """Synthetic annual-sized table with mixed units, long sources and nine charts."""
    html = sample().decode()
    src = re.search(r'<figure>.*?</figure>', html, re.S)[0]
    spec = re.search(r'<script type="application/json" id="report-chart-data">(.*?)</script>', html, re.S)[1]
    chart = json.loads(spec)["charts"][0]
    extra = 15000 - html.count('<tr id="audit-')
    more = "".join(row(f"TEST-ANNUAL-SOURCE-{i:05}", "US-NFP", "仅用于大表打印测试的合成计算分量",
                       "2025-01", i, "万人", role="input", source="年度报告压力测试") for i in range(extra))
    html = html.replace("</tbody>", more + "</tbody>")
    html = html.replace(src, "".join(src.replace("slope", f"slope{i}") for i in range(9)))
    html = html.replace(spec, json.dumps({"charts": [dict(chart, id=f"slope{i}") for i in range(9)]}))
    return html.encode()


@unittest.skipUnless(os.getenv("MACRO_BROWSER_SKILL") and os.getenv("MACRO_LARGE_PRINT"),
                     "opt in to two annual-scale PDF print tests")
class AnnualPrintTests(unittest.TestCase):
    def test_full_appendix_large_charts_and_actual_pdf_markers(self):
        from pypdf import PdfReader
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / "stress.html"
            html.write_bytes(stress_report())
            ids = re.findall(r'<tr id="audit-([^"]+)" data-audit-row', html.read_text())
            self.assertEqual(len(ids), 15000)
            check = subprocess.run(["node", ROOT / "scripts/verify_report.mjs", html,
                                    os.environ["MACRO_BROWSER_SKILL"], tmp], capture_output=True,
                                   text=True, timeout=480, check=False)
            self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
            self.assertEqual(check.stdout.count("9 charts, filters, print and citation 15000"), 2)
            for width in (390, 1440):
                reader = PdfReader(Path(tmp) / f"{width}.pdf")
                self.assertGreater(reader.pages[0].mediabox.width, reader.pages[0].mediabox.height)
                text = "".join("".join(page.extract_text().split()) for page in reader.pages)
                start_at = 0
                for key in ids:
                    found = text.find(key, start_at)
                    self.assertNotEqual(found, -1, f"{width}px missing {key}")
                    start_at = found + len(key)
