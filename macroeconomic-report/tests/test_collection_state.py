"""Offline regression checks for host supervision, access and immutable personal snapshots."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from test_codex_collect import _make_stub, _valid_handoff, codex_collect as cc
import test_cn_markets as bonds

snapshots = cc.snapshots
AS_OF = datetime.fromisoformat("2026-02-09T19:12:00+08:00")
RESTRICTED = dict(sandbox="inside", config_access="readable", antigravity_review_required=True)
APPROVED = dict(sandbox="outside", config_access="readable", antigravity_review_required=False)


class StateTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.work = self.temp / "project"
        self.out = self.work / cc.HANDOFF_DIRNAME
        self.store = self.temp / "snapshots"
        self.scope = dict(mode="topic", metrics=["XA-US10"], asOf=AS_OF.isoformat())
        self.task, self.question = "checks", "跨资产"
        self.enterContext(patch.dict(os.environ, {"MACRO_SNAPSHOT_DIR": ""}))
        self.enterContext(patch.object(snapshots, "DEFAULT", self.store))

    def command(self, *argv, expect=0):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            rc = cc.main([str(v) for v in argv])
        self.assertEqual(rc, expect, err.getvalue() or out.getvalue())
        return json.loads(out.getvalue() or err.getvalue())

    def prepare(self, *, expect=0, args=()):
        return self.command("prepare", "--work-dir", self.work, "--task", self.task,
                            "--question", self.question, "--scope", json.dumps(self.scope),
                            "--lock", cc.report_record.freeze(self.task, self.question, self.scope),
                            *args, expect=expect)

    def snapshot(self, seen=AS_OF):
        with patch.object(snapshots.cn, "fetch", return_value=bonds.curves().encode()), \
             patch.object(snapshots.vendor_cli, "now", return_value=seen):
            return snapshots.persist(self.store, "bonds", snapshots.take("bonds"))

    def test_absent_empty_and_no_eligible_are_distinct(self):
        self.scope.update(purpose="personal-education", metrics=["CN-CGB1"])
        self.assertEqual(snapshots.preflight()["status"], "directory_missing")
        self.assertIn("not found", self.prepare(expect=1, args=("--snapshot-dir", self.store))["error"])
        self.assertFalse((self.out/"manifest.json").exists())
        self.assertEqual(self.prepare()["snapshot_preflight"]["status"], "directory_missing")
        self.store.mkdir()
        self.work = self.temp / "empty"
        self.assertEqual(self.prepare()["snapshot_preflight"]["status"], "accessible_but_empty")
        self.snapshot(AS_OF + timedelta(seconds=1))
        self.work = self.temp / "after"
        result = self.prepare()
        audit = result["snapshot_preflight"]
        self.assertEqual(audit["status"], "no_eligible_vintage")
        self.assertEqual(audit["excluded"], {"after_cutoff": 1})
        self.snapshot()
        self.assertEqual(self.prepare()["snapshot_preflight"], audit)
        self.work = self.temp / "fresh"
        result = self.prepare()
        self.assertEqual(result["snapshot_count"], 1)
        self.assertEqual(result["snapshot_preflight"]["by_kind"], {"bonds": 1})
        self.assertEqual(result["snapshot_preflight"]["checked"], 2)

    def test_denied_listing_prevents_freeze_and_no_read_on_retry(self):
        self.scope.update(purpose="personal-education", metrics=["CN-CGB1"])
        self.snapshot()
        original = Path.iterdir

        def denied(folder):
            if folder == self.store / "bonds":
                raise PermissionError("hidden by host")
            return original(folder)

        with patch.object(Path, "iterdir", denied):
            self.assertEqual(snapshots.preflight()["status"], "access_denied")
            result = self.prepare(expect=4)
            self.assertEqual(result["reason"], "snapshot_access_denied")
            self.assertFalse((self.out/"manifest.json").exists())
        self.assertEqual(self.prepare()["snapshot_count"], 1)
        with patch.object(Path, "iterdir", denied):
            self.assertEqual(self.prepare()["snapshot_count"], 1)

    def test_sandbox_missing_directory_is_ambiguous_before_first_prepare(self):
        self.scope.update(purpose="personal-education", metrics=["CN-CGB1"])
        with patch.object(cc.collection_runtime, "macos_sandbox", return_value="unknown"):
            res = self.prepare(expect=4, args=("--host", "antigravity"))
            self.assertEqual(res["snapshot_preflight"]["status"], "directory_missing")
            self.assertFalse((self.out / "manifest.json").exists())
        with patch.object(cc.collection_runtime, "macos_sandbox", return_value="outside"):
            res = self.prepare(args=("--host", "antigravity"))
        self.assertEqual(res["snapshot_preflight"]["status"], "directory_missing")
        self.assertEqual(res["snapshot_count"], 0)

    def test_staged_snapshot_from_failed_prepare_survives_retry(self):
        self.scope.update(purpose="personal-education", metrics=["CN-CGB1"])
        self.snapshot()
        with patch.object(cc, "_publish", side_effect=OSError("write interrupted")):
            self.prepare(expect=1)
        self.assertEqual(self.prepare()["snapshot_count"], 1)

    def test_sandbox_requires_once_only_review_and_preserves_approved_run(self):
        manifest = self.prepare()["manifest"]
        argv = ("run", "--manifest", manifest, "--host", "antigravity")
        with patch.object(cc.collection_runtime, "host_review", return_value=RESTRICTED), \
                patch.object(cc, "_invoke_codex_exec", side_effect=AssertionError):
            res = self.command(*argv, expect=4)
            self.assertEqual(res["status"], "needs_host_review")
            self.assertTrue(Path(res["desktop_prompt"]).is_file())
            self.assertEqual(self.command(*argv, expect=3)["status"], "needs_desktop_handoff")
        # Select the synthetic fixture's cutoff to keep this test independent of live data.
        from test_codex_collect import AS_OF as FIXTURE_DATE
        self.scope["asOf"] = FIXTURE_DATE
        self.work = self.temp / "approved"
        manifest = self.prepare()["manifest"]
        payload = _valid_handoff(self.task, self.scope)
        fake = _make_stub(self.temp, "simulate", f"""import json, sys
from pathlib import Path
if "--version" in sys.argv:
    print("stub")
    raise SystemExit()
_deliver(Path(sys.argv[sys.argv.index("-o")+1]),json.loads({json.dumps(payload)!r}))
print(json.dumps(dict(type="thread.started",thread_id="test-thread")))
""")
        argv = ("run", "--manifest", manifest, "--host", "antigravity", "--codex-bin", fake)
        with patch.object(cc.collection_runtime, "host_review", return_value=RESTRICTED):
            self.command(*argv, expect=4)
        with patch.object(cc.collection_runtime, "host_review", return_value=APPROVED):
            self.assertEqual(self.command(*argv)["status"], "completed")
        status = self.command("status", "--work-dir", self.work)
        self.assertEqual(status["attempt"], 2)
        self.assertEqual(status["failures"][0]["reason"], "host_sandbox")
        self.assertEqual(status["status"], "completed")
        self.assertEqual(status["last_verified"]["channel"], "codex-cli")
        folder = self.work/"codex-handoff"
        previous = {f:(folder/f).read_bytes() for f in ("session.json","validation-summary.json","handoff.json")}
        with patch.object(cc.collection_runtime, "host_review", return_value=RESTRICTED):
            res = self.command("supplement", "--host", "antigravity", "--work-dir", self.work,
                               "--instructions", "复核最新值", expect=4)
            self.assertEqual(res["reason"], "host_sandbox")
        self.assertEqual({f:(folder/f).read_bytes() for f in previous}, previous)
        blocked = self.command("status", "--work-dir", self.work)
        self.assertEqual(blocked["status"], "needs_host_review")
        self.assertTrue(blocked["waiting_for_approval"])
        self.assertEqual(blocked["last_verified"], status["last_verified"])

    def test_config_error_before_thread_routes_to_review_but_denial_does_not(self):
        manifest = self.prepare()["manifest"]
        argv = ("run", "--manifest", manifest)
        with patch.object(cc, "detect_codex", return_value={"found": True, "binary": "stub"}), \
             patch.object(cc.collection_runtime, "host_review", return_value=APPROVED), \
             patch.object(cc, "_invoke_codex_exec", side_effect=[
                 (1, "", "Failed to read config.toml: Operation not permitted", None),
                 (1, "", "Approval denied", "approval-test"),
             ]) as runner:
            self.assertEqual(self.command(*argv, expect=4)["reason"], "config_access_denied")
            self.assertEqual(self.command(*argv, expect=3)["reason"], "approval_denied")
            self.assertEqual(runner.call_count, 2)
        self.assertEqual(cc._failure_kind(1, "", "quota exceeded"), "quota_or_rate_limit")
        self.assertEqual(cc._failure_kind(1, "", "model unavailable"), "model_unavailable")
        self.assertEqual(cc._failure_kind(124, "", ""), "timeout")
        self.assertEqual(cc._failure_kind(1, "", "login required"), "authentication")

    def test_live_progress_and_mutual_exclusion_with_real_subprocess(self):
        manifest = self.prepare()["manifest"]
        fake = _make_stub(self.temp, "slow", """import json, sys, time
from pathlib import Path
if "--version" in sys.argv:
    print("stub")
    raise SystemExit()
prompt = sys.stdin.read()
assert len(prompt)>1000
Path("sample").touch()
print(json.dumps(dict(type="thread.started",thread_id="test-only-thread")), flush=True)
print(json.dumps(dict(type="item.completed",text="sensitive event detail")), flush=True)
for _ in range(240):
    if Path("continue").exists(): break
    time.sleep(0.05)
print("login required", file=sys.stderr)
raise SystemExit(1)
""")
        with patch.object(cc.collection_runtime, "host_review", return_value=RESTRICTED):
            self.command("run", "--manifest", manifest, "--host", "antigravity", expect=4)
        cmd = [sys.executable, "-B", str(Path(cc.__file__)), "run", "--manifest", manifest,
               "--codex-bin", str(fake)]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
            try:
                deadline = time.monotonic()+10
                while time.monotonic() < deadline:
                    state = self.command("status", "--work-dir", self.work)
                    if state.get("thread_started") and state["status"]=="running":
                        break
                    time.sleep(.1)
                self.assertEqual(state["status"], "running", state)
                self.assertGreaterEqual(state["events_seen"], 2)
                self.assertEqual(state["attempt"], 2)
                self.assertGreaterEqual(state["evidence_top_level_files"], 1)
                self.assertNotIn("sensitive event detail", str(state))
                self.assertNotIn("test-only-thread", str(state))
                events = (self.out / "events.jsonl").read_text()
                self.assertNotIn("sensitive event detail", events)
                self.assertNotIn("test-only-thread", events)
                self.assertEqual(json.loads(events.splitlines()[-1])["phase"], "collecting")
                self.assertEqual(self.command("run","--manifest",manifest,"--codex-bin",fake,expect=1)["status"],"busy")
                self.assertEqual(self.prepare(expect=1)["status"], "busy")
            finally:
                (self.work/"evidence"/"continue").touch()
                out, err = proc.communicate(timeout=6)
        self.assertEqual(proc.returncode, 3, err)
        self.assertEqual(json.loads(out)["reason"], "authentication")
        self.assertIn("reason=authentication", (self.out / "stderr.log").read_text())
        self.assertNotIn("login required", (self.out / "stderr.log").read_text())
        self.assertEqual(self.command("status","--work-dir", self.work)["status"], "needs_desktop_handoff")

    def test_stale_running_state_is_not_a_live_collection(self):
        manifest = self.prepare()["manifest"]
        cc.collection_state.Run(self.out, "run", json.loads(Path(manifest).read_text()))
        self.assertEqual(self.command("status", "--work-dir", self.work)["status"], "interrupted")
        self.assertFalse((self.out/"session.json").exists())

    @unittest.skipUnless(os.name == "posix", "POSIX lock inheritance")
    def test_collector_remains_exclusive_if_host_exits_first(self):
        manifest = self.prepare()["manifest"]
        with cc.collection_state.exclusive(self.work) as fd:
            progress = cc.collection_state.Run(self.out, "run", json.loads(Path(manifest).read_text()), fd)
            proc = subprocess.Popen([sys.executable, "-B", "-c", "import sys; sys.stdin.read()"],
                                    stdin=subprocess.PIPE, pass_fds=progress.pass_fds)
        # Only the child still owns the descriptor. A new host must not relaunch it.
        try:
            self.assertEqual(self.command("status", "--work-dir", self.work)["status"], "running")
            self.assertEqual(self.prepare(expect=1)["status"], "busy")
        finally:
            proc.communicate(timeout=4)
        self.assertEqual(self.command("status", "--work-dir", self.work)["status"], "interrupted")

    def test_timeout_and_late_stdin_do_not_lose_progress_or_replay_partial_input(self):
        manifest = self.prepare()["manifest"]
        progress = cc.collection_state.Run(self.out, "run", json.loads(Path(manifest).read_text()))
        code = """import sys,time,json
print(json.dumps(dict(type="thread.started",thread_id="test-late")),flush=True)
time.sleep(2.2)
text=sys.stdin.read()
print(len(text),flush=True)
time.sleep(10)
"""
        stub = _make_stub(self.temp, "timeout", code)
        rc, stdout, stderr, thread = cc._invoke_codex_exec(
            str(stub), self.work, self.work / "output", "prompt" * 50000, timeout=3, progress=progress)
        self.assertEqual(rc, 124)
        self.assertIn("Timed out", stderr)
        self.assertIn("300000", stdout)
        self.assertEqual(thread, "test-late")
        self.assertEqual(progress.data["events_seen"], 1)
