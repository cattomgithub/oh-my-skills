"""Frozen tasks, immutable single-file delivery and read-only migration of archived HTML."""
import contextlib
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from report_samples import QUESTION, ROOT, TASK, report_record as rr, sample, scope, start
from scripts import codex_collect, report_acceptance, validate_report


# Fixed value from a report made by the previous release. Collection manifests
# must remain usable even after a move or a change in mutable research flags.
ORIGINAL_LOCK = "8f7dff6bc1a39395cebc7c4717025794220b247a89247c224e4df291cc5b141f"


def archived_sample(*, footnotes=False):
    """One old-format fragment. Recompute its content digest for the current synthetic ledger."""
    base = re.sub(r' data-evidence="[^"]+"', "", sample().decode())
    if footnotes:
        base = base.replace('</li>', '<a href="#audit-N">[N]</a></li>', 1)
    masked = (base.replace("<title>", "<title>【】")
              .replace('data-section="abstract">', 'data-section="abstract"><p id="review-status"></p>')
              .replace('data-section="audit-trail">', 'data-section="audit-trail">'
                       f'<p id="review-mandate" data-task="T1" data-scope="{ORIGINAL_LOCK}">{QUESTION}</p>'
                       '<div id="review-trail" data-review-trail="1"></div>'))
    version = hashlib.sha256(masked.encode()).hexdigest()
    label = "待审稿 · 独立审阅未执行"
    journal = f"""<h3>独立研究审阅记录</h3>
<p>{label}　任务 T1　版本 V1</p>
<p>本轮已登记判断 0 项，支持 0 项。尚无证据复核记录。待解决事项：等待独立审阅或复审确认。</p>
<ol>
<li data-review-event="version" data-review-version="1" data-task="T1" data-version="{version}" data-ticket="V1" data-at="2026-12-29T16:31:46Z"><strong>A · 研究版本</strong> <small>V1 · 2026-12-29T16:31:46Z</small><br><code>{version}</code><br>说明　<span data-field="note">初稿，等待独立审阅</span></li>
</ol>"""
    archived = (masked.replace("【】", f"【{label}】")
                .replace('id="review-status"></p>', f'id="review-status">{label}　'
                         '<a href="#review-trail">查看研究审阅记录</a></p>')
                .replace('data-review-trail="1"></div>', f'data-review-trail="1">{journal}</div>'))
    return archived.encode(), base.encode()


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.base = sample()
        self.bound = start()

    def check(self, raw):
        return rr.read_record(raw, rr.base_validation(raw))

    def no_browser(self, candidate, sha):
        args = [str(candidate), "--sha256", sha]
        with contextlib.redirect_stderr(io.StringIO()), patch.object(
            report_acceptance.collection_runtime, "macos_sandbox", return_value="outside"
        ), patch.object(
            report_acceptance, "tools", return_value=(None, None, "missing-node")
        ):
            self.assertEqual(report_acceptance.main(["static", *args]), 0)
            self.assertEqual(report_acceptance.main(["unavailable", *args, "--reason", "合成离线环境"]), 2)

    def cli(self, *args, script="report_record.py", expected=0, stdin=""):
        p = subprocess.run([sys.executable, "-B", ROOT / "scripts" / script, *args],
                           input=stdin, text=True, capture_output=True, timeout=15)
        self.assertEqual(p.returncode, expected, p.stdout + p.stderr)
        return p.stdout.strip()

    def test_catalog_and_bare_html_are_still_available(self):
        path = self.directory / "bare.html"
        path.write_bytes(self.base)
        self.assertEqual(len(self.cli("--catalog", script="validate_report.py").splitlines()), 242)
        self.assertIn("0 FAIL", self.cli(path, script="validate_report.py"))
        self.assertEqual(path.read_bytes(), self.base)
        with self.assertRaises(ValueError):
            self.check(self.base)
        with self.assertRaises(ValueError):
            rr.deliver(self.base, self.directory, "out.html", rr.digest(self.base))
        self.assertFalse((self.directory / "out.html").exists())

    def test_cli_round_trip_and_non_overwrite(self):
        params = ("--task", TASK, "--question", QUESTION)
        lock = self.cli("freeze", *params, stdin=json.dumps(scope()))
        self.assertEqual(lock, ORIGINAL_LOCK)
        self.cli("freeze", *params, stdin='{"mode":"topic","mode":"region"}', expected=1)
        base = self.directory / "工作稿 A.html"
        candidate = self.directory / "candidate.html"
        editable = self.directory / "copy.html"
        dest = self.directory / "研报.html"
        base.write_bytes(self.base)
        bind = ("attach", base, *params, "--lock", lock, "-o", candidate)
        self.cli(*bind)
        self.cli(*bind, expected=1)
        self.assertEqual(candidate.read_bytes(), self.bound)
        self.assertIn("0 FAIL", self.cli(candidate, script="validate_report.py"))
        self.cli("extract", candidate, "-o", editable)
        self.assertEqual(editable.read_bytes(), self.base)
        self.cli("extract", candidate, "-o", base, expected=1)
        self.assertEqual(base.read_bytes(), self.base)
        sha = hashlib.sha256(self.bound).hexdigest()
        self.cli("deliver", candidate, "--sha256", sha, "--dest", dest, expected=1)
        self.assertFalse(dest.exists())
        self.no_browser(candidate, sha)
        self.assertEqual(self.cli("deliver", candidate, "--sha256", sha, "--dest", dest), str(dest))
        self.assertEqual(dest.read_bytes(), self.bound)
        self.assertEqual(set(self.directory.iterdir()), {base, candidate, editable, dest,
                                                         self.directory / ".report-acceptance"})

    def test_frozen_task_ignores_only_mutable_research_results(self):
        self.assertEqual(rr.freeze(TASK, QUESTION, dict(scope(), flags=[], confidence="中")), ORIGINAL_LOCK)
        for change in (dict(critical=[]), dict(asOf="2025-02-09 00:00 UTC"), dict(metrics=["US-NFP", "US-GDP"]),
                       dict(purpose="general"), dict(supplements=["XA-RVOL"]), dict(mode="global")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "scope lock"):
                rr.attach(self.base, TASK, QUESTION, rr.freeze(TASK, QUESTION, dict(scope(), **change)))
        for task, question in [("T2", QUESTION), (TASK, QUESTION + "新增")]:
            with self.assertRaisesRegex(ValueError, "scope lock"):
                rr.attach(self.base, task, question, ORIGINAL_LOCK)

    def test_exact_bytes_and_escaped_question(self):
        base = self.base.replace(b"\n", b"\r\n").replace(b"<h1>", b"<h1>&amp; ")
        question = '核验 <script> 与 "来源" & 限制'
        bound = rr.attach(base, TASK, question, rr.freeze(TASK, question, scope()))
        self.assertIn(b"&lt;script&gt;", bound)
        self.assertEqual(self.check(bound).question, question)
        self.assertEqual(rr.extract(bound), base)
        with self.assertRaisesRegex(ValueError, "content changed"):
            self.check(bound.replace(b"\r\n", b"\n", 1))

    def test_private_task_text_is_rejected(self):
        for text in ["file:///private/test", "/Users/example/raw.csv", "token=private",
                     "https://internal.example/raw", "Bearer private", r"C:\Users\example\raw.csv"]:
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "private"):
                rr.freeze(TASK, text, scope())

    def test_one_mandate_and_no_stale_labels(self):
        self.assertEqual(self.bound.count(b'id="report-mandate"'), 1)
        for marker in ("review-", "待审稿", "独立审阅", "data-ticket"):
            self.assertNotIn(marker.encode(), self.bound)
        with self.assertRaises(ValueError):
            rr.attach(self.bound, TASK, QUESTION, ORIGINAL_LOCK)
        for before, after in [
            (b'id="report-mandate"', b'id="gone"'), (b'data-task="T1"', b'data-task="T2"'),
            (b'id="report-mandate"', b'hidden id="report-mandate"'),
            (b'data-content-sha256=', b'data-other='),
            (b"<ol>", b'<ol id="report-mandate">'),
            (b'<ol>', b'<ol data-review-event="obsolete">'),
            (b"<ol>", b'<ol data-task="T1" data-scope="foreign">'),
        ]:
            with self.subTest(after=after):
                path = self.directory / "damaged.html"
                path.write_bytes(self.bound.replace(before, after, 1))
                self.assertEqual(validate_report.validate_report(path), 1)

    def test_editing_requires_reattachment(self):
        for token in ("就业增量", "source.txt", "置信度低", "免责声明", "</style>", '"slope"', "2 月 3 日到"):
            with self.subTest(token=token), self.assertRaisesRegex(ValueError, "content changed"):
                self.check(self.bound.replace(token.encode(), token.encode() + b" ", 1))
        editable = rr.extract(self.bound).replace(b"<h1>", "<h1>新增".encode())
        updated = rr.attach(editable, TASK, QUESTION, ORIGINAL_LOCK)
        self.assertEqual(self.check(updated), self.check(self.bound))
        self.assertNotEqual(rr.digest(updated), rr.digest(self.bound))
        self.assertEqual(rr.extract(updated), editable)

    def test_delivery_is_exclusive_and_checks_both_digests(self):
        dest = self.directory / "report.html"
        dest.write_bytes(b"old report")
        sha = rr.digest(self.bound)
        changed = self.bound + b"\n"
        with self.assertRaisesRegex(ValueError, "since acceptance"):
            rr.deliver(changed, self.directory, dest.name, sha)
        with self.assertRaisesRegex(ValueError, "content changed"):
            rr.deliver(changed, self.directory, dest.name, rr.digest(changed))
        with self.assertRaises(ValueError):
            rr.deliver(self.bound, self.directory, "report.txt", sha)
        self.assertEqual(list(self.directory.iterdir()), [dest])
        candidate = self.directory / "accepted.html"
        candidate.write_bytes(self.bound)
        with self.assertRaisesRegex(ValueError, "report_acceptance"):
            rr.deliver(self.bound, self.directory, dest.name, sha)
        self.no_browser(candidate, sha)
        with contextlib.redirect_stderr(io.StringIO()):
            new = rr.deliver(self.bound, self.directory, dest.name, sha, candidate=candidate)
        self.assertEqual(new.name, "report-2.html")
        self.assertEqual(new.read_bytes(), self.bound)
        self.assertEqual(dest.read_bytes(), b"old report")

    def test_legacy_is_read_only_and_supports_restoring_a_ledger(self):
        archived, base = archived_sample()
        record = self.check(archived)
        self.assertTrue(record.legacy)
        self.assertEqual((record.task, record.lock, record.question), (TASK, ORIGINAL_LOCK, QUESTION))
        self.assertEqual(rr.extract(archived), base)
        with self.assertRaises(ValueError):
            rr.deliver(archived, self.directory, "new.html", rr.digest(archived))
        with self.assertRaisesRegex(ValueError, "evidence"):
            rr.attach(base, TASK, QUESTION, ORIGINAL_LOCK)
        self.assertFalse(list(self.directory.iterdir()))
        source = self.directory / "old.html"
        source.write_bytes(archived)
        work = self.directory / "work"
        self.assertEqual(codex_collect.main(["restore", "--report", str(source), "--work-dir", str(work)]), 0)
        out = work / codex_collect.HANDOFF_DIRNAME
        self.assertEqual(json.loads((out / "manifest.json").read_text())["lock"], ORIGINAL_LOCK)
        rows = json.loads((out / "restored.json").read_text())["rows"]
        self.assertEqual([r["id"] for r in rows], list(rr.base_validation(base).rows))
        self.assertEqual(source.read_bytes(), archived)

    def test_extract_verified_legacy_with_footnotes_without_exempting_drafts(self):
        original, base = archived_sample(footnotes=True)
        source, draft = self.directory / "archive.html", self.directory / "draft.html"
        source.write_bytes(original)
        self.assertTrue(self.check(original).legacy)
        self.cli("extract", source, "-o", draft)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(draft.read_bytes(), base)
        self.assertIn(b'href="#audit-N"', base)
        self.assertIn("NoBodyFootnotes", self.cli(draft, script="validate_report.py", expected=1))
        with self.assertRaises(ValueError):
            rr.attach(base, TASK, QUESTION, ORIGINAL_LOCK)
        with self.assertRaises(ValueError):
            rr.extract(original.replace(b'href="#audit-N"', b'href="#audit-Q"', 1))

    def test_broken_legacy_and_mixed_formats_are_rejected(self):
        archived, _ = archived_sample()
        for old, new in [
            (b'data-review-trail="1"', b'data-review-trail="2"'),
            (b'id="review-mandate"', b'id="report-mandate"'),
            (b'data-review-event="version"', b'data-review-event="gone"'),
            (b'data-task="T1" data-version=', b'data-task="T2" data-version='),
            (b'data-field="note"', b'onclick="void 0"'),
            (b"</ol></div>", b"</ol><script>void 0</script></div>"),
            (b"<h1>", b"<h1> "), (b"<ol>", b'<ol id="report-mandate">'),
            ("待审稿".encode(), "正式报告".encode()),
        ]:
            with self.subTest(old=old):
                self.assertIn(old, archived)
                damaged = archived.replace(old, new, 1)
                with self.assertRaises(ValueError):
                    rr.extract(damaged)
