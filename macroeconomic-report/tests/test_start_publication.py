"""First preparation uses private staging and never occupies a retry destination on failure."""
import contextlib
from datetime import datetime
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_cn_markets as bonds
from scripts import report_start as start

OBS = datetime.fromisoformat("2026-02-09T19:12:00+08:00")


class StartPublicationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source = self.root / "archive"
        self.work = self.root / "work area"
        with patch.object(start.snapshots.cn, "fetch", return_value=bonds.curves().encode()), \
                patch.object(start.snapshots.vendor_cli, "now", return_value=OBS):
            packet = start.snapshots.take("bonds")
        self.file = start.snapshots.persist(self.source, "bonds", packet)

    def launch(self, code=0, *, auto=False):
        argv = ["--question","复核中债","--host","self","--as-of",OBS.isoformat(),
                "--metrics","CN-CGB1","--purpose","personal-education","--snapshot-dir",str(self.source)]
        if not auto:
            argv += ["--work-dir", str(self.work)]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = start.main(argv)
        self.assertEqual(rc, code, out.getvalue())
        self.assertFalse(list(self.root.glob(".macro-prepare-*")))
        return json.loads(out.getvalue())

    def test_unreadable_member_then_exact_retry_and_prompt_relocation(self):
        read = Path.read_bytes

        def access(path):
            if path == self.file:
                raise PermissionError("cannot open")
            return read(path)

        with patch.object(Path, "read_bytes", access):
            self.assertEqual(self.launch(4)["snapshot_preflight"]["status"], "access_denied")
        self.assertFalse(self.work.exists())
        result = self.launch()
        self.assertEqual(result["snapshot_count"], 1)
        manifest = start.collect._read_manifest(Path(result["manifest"]))
        self.assertEqual(manifest["context_sha256"], result["context_sha256"])
        prompt = Path(result["collector_prompt"]).read_text()
        self.assertIn(str(self.work / "evidence"), prompt)
        self.assertNotIn(".macro-prepare-", prompt)
        self.assertNotIn(str(self.work), Path(result["desktop_prompt"]).read_text())

    def test_failed_preparation_does_not_leave_automatic_directory(self):
        with patch.object(start.tempfile, "gettempdir", return_value=str(self.root)), \
             patch.object(start.collect, "_publish", side_effect=PermissionError("denied")):
            self.launch(4, auto=True)
        self.assertEqual(list(self.root.iterdir()), [self.source])
        with patch.object(start.tempfile, "gettempdir", return_value=str(self.root)):
            info = self.launch(auto=True)
        self.assertTrue(Path(info["manifest"]).is_file())

    def test_occupied_after_preflight_remains_untouched_even_when_empty(self):
        real = start._publish_work
        def concurrent(stage,work):
            work.mkdir()
            real(stage,work)
        with patch.object(start, "_publish_work", concurrent):
            self.launch(1)
        self.assertEqual(list(self.work.iterdir()), [])
        existing = self.work / "existing"
        existing.write_text("preserve")
        self.launch(1)
        self.assertEqual(existing.read_text(), "preserve")

    def test_rename_denial_releases_only_own_empty_reservation(self):
        with patch.object(Path, "replace", side_effect=PermissionError("publication denied")), \
             patch.object(Path, "rename", side_effect=PermissionError("publication denied")):
            self.launch(4)
        self.assertFalse(self.work.exists())
        self.launch()
