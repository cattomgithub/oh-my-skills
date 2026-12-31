"""Transactional STEP 2 workflows. The synthetic runners never call a live model."""
import contextlib
import copy
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_codex_collect import AS_OF, _deliver, _valid_handoff, _make_stub, codex_collect as cc, report_record


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.out = self.work / cc.HANDOFF_DIRNAME
        self.scope = {"mode": "topic", "asOf": AS_OF, "metrics": ["XA-US10", "XA-US2"]}
        self.task = "T-workflow"
        self.question = "美债期限结构"
        self.lock = report_record.freeze(self.task, self.question, self.scope)
        self.manifest = cc.prepare_handoff(task=self.task, question=self.question, scope=self.scope,
                                           lock=self.lock, work_dir=self.work)
        self.payload = _valid_handoff(self.task, self.scope)
        self.payload["collector"]["channel"] = "chatgpt-desktop"
        self.payload["rows"].append(dict(self.payload["rows"][8], id="H-1", role="history",
                                         period="2026-12-22", value="5823点"))

    def cli(self, *args, data=None, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                patch("sys.stdin", io.StringIO(json.dumps(data))):
            code = cc.main(list(map(str, args)))
        self.assertEqual(code, expect, err.getvalue() or out.getvalue())
        return json.loads(out.getvalue() or err.getvalue())

    def desktop(self, payload=None, *, expect=0):
        return self.cli("import-desktop", "--input", "-", "--work-dir", self.work,
                        data=payload or self.payload, expect=expect)

    def files(self):
        return {name: (self.out / name).read_bytes() for name in (
            "handoff.json", "audit-rows.html", "audit-disclosures.html", "research-refs.html", "preprocessing.md",
            "validation-summary.json", "session.json")}

    def test_reject_missing_or_inconsistent_collector_without_fabricating_fields(self):
        for change in (None, {"effort": "low"}, {"model": "other"}, {"collected_at": "?"},
                       {"channel": "codex-cli"}, {"collected_at": "2026-12-20 10:10"}):
            data = copy.deepcopy(self.payload)
            if change:
                data["collector"].update(change)
            else:
                del data["collector"]
            self.desktop(data, expect=1)
            self.assertFalse((self.out / "handoff.json").exists())
        data = self.payload
        ok, _, _ = cc.validate_and_render(data, self.manifest, self.work, channel="codex-cli")
        self.assertFalse(ok)

    def test_bad_import_and_interrupted_publish_preserve_every_verified_artifact(self):
        self.desktop()
        original = self.files()
        bad = copy.deepcopy(self.payload)
        bad["rows"][3]["value"] = "99bp"
        self.desktop(bad, expect=1)
        self.assertEqual(self.files(), original)
        real_replace = os.replace

        def replace(src, dst):
            if Path(src).name == "preprocessing.md":
                raise OSError("simulated write failure")
            real_replace(src, dst)

        self.payload["rows"].append(dict(self.payload["rows"][-1], id="H-2", period="2026-11-30"))
        self.payload["preprocessing"]["public_research"][0]["key_viewpoint"] = "待发布的新摘要"
        with patch.object(cc.os, "replace", side_effect=replace):
            self.desktop(expect=1)
        self.assertEqual(self.files(), original)

    def test_research_dates_render_with_machine_readable_cutoffs_and_escaped_text(self):
        refs = self.payload["preprocessing"]["public_research"]
        refs.append(dict(refs[0], title="风险与收益 <研究>", url="https://www.bis.org/publ/study?a=1&b=2",
                         published_date="2026-12-28 18:00 UTC+8"))
        result = self.desktop()
        rendered = Path(result["outputs"]["research_refs"]).read_text()
        self.assertIn('<time datetime="2026-12-15">2026-12-15</time>', rendered)
        self.assertIn('<time datetime="2026-12-28T18:00:00+08:00">2026-12-28 18:00 UTC+8</time>', rendered)
        self.assertIn("风险与收益 &lt;研究&gt;", rendered)
        self.assertIn("study?a=1&amp;b=2", rendered)
        self.assertNotIn("data-research-empty", rendered)
        # The generated fragment is copied verbatim into the report appendix.
        doc = cc.validate_report.MacroReportParser()
        doc.feed(f'<section data-section="audit-trail">{rendered}</section>')
        doc.close()
        self.assertFalse(doc.errors or doc.tokens)
        validation = cc.validate_report.Validation(doc)
        validation.as_of = cc.validate_report.timestamp(AS_OF)
        validation.sections = {"audit-trail": doc.by_tag["section"][0]}
        with contextlib.redirect_stdout(io.StringIO()) as logs:
            validation.research_references()
        self.assertEqual((validation.fails, validation.warns), (0, 0), logs.getvalue())

    def test_empty_research_appendix_has_no_author_instructions(self):
        self.payload["preprocessing"]["public_research"] = []
        self.desktop()
        rendered = (self.out / "research-refs.html").read_text()
        self.assertIn("<p data-research-empty>本期未引用公开研报或机构文献。</p>", rendered)
        self.assertNotIn("STEP", rendered)
        self.assertNotIn("主笔", rendered)

    def test_supplements_protect_prior_references_and_record_changes_separately(self):
        self.desktop()
        prior = self.files()
        old_ref = self.payload["preprocessing"]["public_research"][0]
        new_ref = dict(old_ref, title="利率传导专题", url="https://www.bis.org/publ/study.htm")
        self.cli("supplement", "--work-dir", self.work, "--instructions", "修订并补充研究", "--prepare-only")
        self.assertIn("require_escalated", (self.out / "prompt-supplement.md").read_text())
        self.assertNotIn("require_escalated", (self.out / "prompt-desktop-supplement.md").read_text())
        for filename in ("prompt-supplement.md", "prompt-desktop-supplement.md"):
            self.assertIn("保留基线 public_research", (self.out / filename).read_text())
        for refs, error in (([], "dropped"), ([new_ref], "dropped"),
                            ([dict(old_ref, key_viewpoint="TODO")], "placeholder"),
                            ([dict(old_ref, published_date="2030-01-01")], "cutoff")):
            with self.subTest(error=error, count=len(refs)):
                bad = copy.deepcopy(self.payload)
                bad["preprocessing"]["public_research"] = refs
                bad["collector"]["collected_at"] = "2026-12-28T17:45:00Z"
                self.assertIn(error, str(self.desktop(bad, expect=1)))
                self.assertEqual(self.files(), prior)
        self.payload["preprocessing"]["public_research"] = [new_ref, dict(old_ref, key_viewpoint="已订正的摘要")]
        self.payload["collector"]["collected_at"] = "2026-12-28T17:45:00Z"
        changes = self.desktop()["changes"]
        self.assertFalse(changes["ledger_changed"])
        self.assertEqual(changes["research"], {"added": [new_ref["url"]], "updated": [old_ref["url"]]})
        self.assertEqual(self.cli("validate", "--work-dir", self.work, "--render")["changes"], changes)
        for filename in ("research-refs.html", "preprocessing.md", "handoff.json"):
            published = (self.out / filename).read_text()
            self.assertIn("已订正的摘要", published)
            self.assertIn(new_ref["title"], published)

    def test_supplement_no_output_cannot_reuse_previous_or_first_attempt(self):
        self.desktop()
        prior = self.files()
        targets = []

        def runner(binary, cwd, target, prompt, **kwargs):
            self.assertFalse(target.exists())
            targets.append(target)
            return 0, "", "", "thread-for-test"

        with patch.object(cc, "detect_codex", return_value={"found": True, "binary": "fake"}), \
                patch.object(cc, "_invoke_codex_exec", side_effect=runner):
            result = self.cli("supplement", "--work-dir", self.work, "--instructions", "补采日本国债", expect=3)
        self.assertEqual(len(set(targets)), 2)
        self.assertIn("not created", str(result["errors"]))
        self.assertIn("H-1", Path(result["desktop_prompt"]).read_text())
        self.assertEqual(self.files(), prior)

    def test_protect_previous_rows_across_cli_desktop_and_rerender(self):
        self.desktop()
        prior = self.files()
        args = ["supplement", "--work-dir", self.work, "--instructions", "复查并修正标普500"]
        self.cli(*args, "--update-row", "XA-09", "--prepare-only")
        request = (self.out / "supplement-request.json").read_bytes()
        self.cli(*args, "--update-row", "XA-01", "--session-id", "wrong", expect=1)
        self.assertIn("Duplicate handoff", str(self.desktop(expect=1)))
        self.assertEqual((self.out / "supplement-request.json").read_bytes(), request)
        for action in ("drop", "edit", "remap"):
            bad = copy.deepcopy(self.payload)
            if action == "drop":
                bad["rows"].pop()
            elif action == "edit":
                bad["rows"][-1]["value"] = "1点"
            else:
                bad["rows"][8]["role"] = "history"
            self.desktop(bad, expect=1)
            self.assertEqual(self.files(), prior)
        corrected = copy.deepcopy(self.payload)
        corrected["rows"][8]["value"] = "6021点"
        corrected["rows"].append(dict(corrected["rows"][-1], id="H-2", period="2026-12-21"))
        self.cli("validate", "--input", "-", "--work-dir", self.work, data=corrected)
        result = self.desktop(corrected)
        self.assertEqual(result["changes"], {"added": ["H-2"], "updated": ["XA-09"], "ledger_changed": True})
        self.assertEqual(self.cli("validate", "--work-dir", self.work, "--render")["changes"], result["changes"])
        self.assertIn("6021点", (self.out / "audit-rows.html").read_text())
        self.desktop(expect=1)

    def test_freeze_rechecked_on_all_reentry_paths_before_running_tools(self):
        file = self.out / "manifest.json"
        self.manifest["scope"]["asOf"] = "2026-12-30 18:00 UTC+8"
        file.write_text(json.dumps(self.manifest))
        self.payload["scope_snapshot"]["asOf"] = self.manifest["scope"]["asOf"]
        with patch.object(cc, "detect_codex") as probe:
            for args in (["run", "--manifest", file], ["supplement", "--instructions", "复核"],
                         ["validate", "--input", "-"], ["import-desktop", "--input", "-"]):
                result = self.cli(*args, "--work-dir", self.work, data=self.payload, expect=1)
                self.assertIn("lock mismatch", result["error"])
            probe.assert_not_called()

    def test_scope_uses_frozen_set_semantics_and_rejects_inconsistent_subsets(self):
        self.payload["scope_snapshot"]["metrics"].reverse()
        self.desktop()
        self.payload["scope_snapshot"]["metrics"].append("XA-US10")
        self.desktop(expect=1)
        for scope in (dict(self.scope, regions=["CN"]), dict(self.scope, mode="global"),
                      dict(self.scope, mode="region", regions=["US"]), dict(self.scope, metrics=[])):
            with self.assertRaises(ValueError):
                cc.expected_metrics(scope)

    def test_bad_schema_with_unrelated_auth_words_still_retries(self):
        calls = []

        def runner(binary, cwd, target, prompt, **kw):
            calls.append(prompt)
            data = copy.deepcopy(self.payload)
            data["collector"]["channel"] = "codex-cli"
            if len(calls) == 1:
                del data["rows"][0]["metric"]
            if len(calls) == 1:
                # Invalid payload deliberately bypasses the producer, testing receiver validation.
                from scripts import evidence_store as ev, collection_delivery as delivery
                raw, index = ev.encode(data), ev.encode({"review":{}})
                (target.parent/"candidate.json").write_bytes(raw)
                (target.parent/"browser-checks.json").write_bytes(index)
                target.write_text(json.dumps(delivery.receipt(target.parent.name,raw,index)))
            else:
                _deliver(target,data)
            return (0, '{"type":"item.completed","item":{"aggregated_output":"source authentication quota"}}',
                    "WARNING: Operation not permitted", "thread-A")

        with patch.object(cc, "_invoke_codex_exec", side_effect=runner):
            code, result = cc._run_with_single_resume(binary="mock", manifest=self.manifest, work_dir=self.work,
                                                     prompt_text="query")
        self.assertEqual(code, 0)
        self.assertTrue(result["resumed"])
        self.assertIn("metric", calls[1])
        self.assertFalse(cc._fatal_execution(1, '{"type":"item.completed","text":"quota"}',
                                             "WARNING: Operation not permitted"))
        self.assertTrue(cc._fatal_execution(1, '{"type":"turn.failed","error":{"message":"quota exceeded"}}', ""))

    def test_old_cli_falls_back_and_relative_paths_work_in_real_subprocess(self):
        old = self.work / "codex"
        old.write_text("#!/bin/sh\necho old-cli\n")
        old.chmod(0o700)
        self.payload["collector"]["channel"] = "codex-cli"
        fake = _make_stub(self.work, "app", f"""import json,sys
from pathlib import Path
if "--version" in sys.argv:
    print("mock-app")
    raise SystemExit
assert Path.cwd() == Path(sys.argv[sys.argv.index("-C")+1]) == Path({str(self.work / 'evidence')!r})
target = Path(sys.argv[sys.argv.index("-o")+1])
assert target.is_absolute() and not target.exists()
_deliver(target,json.loads({json.dumps(self.payload)!r}))
""")
        with patch.dict(os.environ, {"MACRO_CODEX_BIN": ""}):
            result = cc.detect_codex(path_env=str(self.work), bundled_path=fake)
            self.assertEqual(result["source"], "chatgpt-desktop-bundled")
        with contextlib.chdir(self.work.parent):
            self.cli("run", "--manifest", self.out / "manifest.json", "--work-dir", self.work.name,
                     "--codex-bin", fake)
        with contextlib.chdir(self.work):
            self.assertTrue(self.cli("validate", "--work-dir", ".")["valid"])

    def test_installed_cli_accepts_exec_and_resume_options_before_stdin(self):
        # --help stops before Clap checks incompatible options. An empty stdin
        # exercises the real parser without a prompt, credentials or model turn.
        binaries = {path for path in (shutil.which("codex"), str(cc.BUNDLED_CODEX))
                    if path and os.access(path, os.X_OK)}
        if not binaries:
            self.skipTest("no installed CLI")
        for binary in binaries:
            with self.subTest(binary=binary), patch.dict(os.environ, {
                "PATH": os.environ["PATH"], "HOME": str(self.work), "CODEX_HOME": str(self.work),
            }, clear=True):
                if not cc._probe_binary(binary)[0]:
                    continue
                for session in (None, "00000000-0000-0000-0000-000000000000"):
                    code, _, err, _ = cc._invoke_codex_exec(
                        binary, self.work, self.work / "no-output.json", "", session_id=session, timeout=8,
                    )
                    self.assertIn("no prompt", err.lower(), (code, err))
                    self.assertFalse((self.work / "no-output.json").exists())

    def test_runtime_argument_rejection_uses_compatible_bundle_without_duplicate_turn(self):
        calls = []

        def run(binary, cwd, target, prompt, **kw):
            calls.append(binary)
            if binary == "old":
                return 2, "", "error: unexpected argument --effort", None
            self.payload["collector"]["channel"] = "codex-cli"
            _deliver(target,self.payload)
            return 0, "", "", "thread-test"

        with patch.object(cc, "_probe_binary", return_value=(True, "new", "")), \
                patch.object(cc, "_invoke_codex_exec", side_effect=run):
            code, _ = cc._run_with_single_resume(binary="old", fallback=Path("app"), manifest=self.manifest,
                                                work_dir=self.work, prompt_text="test")
        self.assertEqual(calls, ["old", "app"])
        self.assertEqual(code, 0)

    def test_self_host_prepare_validate_and_rejected_tampered_baseline(self):
        candidate = self.work / "candidate.json"
        self.payload["collector"]["channel"] = "codex-cli"
        candidate.write_text(json.dumps(self.payload))
        result = self.cli("validate", "--input", candidate, "--render", "--work-dir", self.work)
        self.assertTrue(result["valid"])
        (self.out / "handoff.json").write_text("{}")
        self.cli("supplement", "--work-dir", self.work, "--instructions", "重查", "--prepare-only", expect=1)
