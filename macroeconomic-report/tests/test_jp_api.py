"""Transport, snapshot comparison and frozen CLI integration without live credentials."""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from scripts import (jp_api, jp_series as series, jp_sources as sources, jp_rules as rules,
                     jp_tables, codex_collect, handoff_checks, report_record)
from report_samples import scope


class JapanTransport(unittest.TestCase):
    def test_no_access_outside_personal_scope_or_in_offline_mode(self):
        with patch.object(jp_api, "keychain") as lookup, patch.object(jp_api, "_request") as network:
            with self.assertRaises(ValueError):
                jp_api.Client("general").meta("0004052037")
            for flag in ("--offline", "--no-api"):
                args = sources.arguments(["--metrics", "JP-HHSPEND", "--purpose", "personal-education", flag])
                with patch.object(sources, "fetch", side_effect=OSError):
                    self.assertIsNone(sources.Reader(args).collect()["api"])
            lookup.assert_not_called()
            network.assert_not_called()

    def test_missing_key_keeps_dashboard_and_original(self):
        args = sources.arguments(["--metrics", "JP-HHSPEND", "--purpose", "personal-education"])
        with patch.object(jp_api, "keychain", return_value=None), \
             patch.object(series.jp_dashboard, "collect", return_value=[]) as dash, \
             patch.object(sources.Reader, "read", return_value=[]) as original:
            result = sources.Reader(args).collect()
        dash.assert_called_once()
        original.assert_called_once()
        self.assertEqual(result["api"]["keychain_status"], "unavailable")
        self.assertIn("estat/keychain", result["issues"])

    def test_key_only_on_stdin_to_official_origin_and_never_in_evidence(self):
        secret = "Q" * 40
        c = jp_api.Client("personal-education")
        raw = json.dumps(dict(GET_META_INFO=dict(RESULT=dict(STATUS=0), PARAMETER=dict(APP_ID=secret),
                                                METADATA_INF={"test": 1}))).encode()
        proc = subprocess.CompletedProcess([], 0, raw)
        with patch.object(jp_api, "keychain", return_value=secret), \
             patch.object(subprocess, "run", return_value=proc) as run:
            self.assertEqual(c.meta("0004052037"), {"test": 1})
            c.meta("0004052037")
            run.assert_called_once()
            command = run.call_args.args[0]
            self.assertNotIn(secret, str(command))
            self.assertNotIn("-L", command)
            self.assertIn("--config", command)
            self.assertTrue(run.call_args.kwargs["input"].startswith(
                ('url = "' + jp_api.ESTAT + 'getMetaInfo?appId=' + secret + '&').encode()))
        self.assertNotIn(secret, str([c.evidence, c.issues, c._metadata]))
        for bad in (b"{", raw.replace(b'"test"', json.dumps(secret).encode()),
                    raw.replace(b'"STATUS": 0', b'"STATUS": 9')):
            with patch.object(jp_api, "_request", return_value=bad), self.assertRaises(ValueError) as error:
                c.meta("0000000001")
            self.assertNotIn(secret, str([c.evidence, c.issues, error.exception]))

    def test_pagination_singletons_and_edition_mismatch(self):
        c = jp_api.Client("personal-education")
        def page(start, more=None):
            info = {"TOTAL_NUMBER": 2}
            if more:
                info["NEXT_KEY"] = more
            return {"STATISTICAL_DATA": {"RESULT_INF": info, "DATA_INF": {"VALUE": {"$": start}}}}
        with patch.object(c, "_estat", side_effect=[page(1, 2), page(2)]):
            self.assertEqual(c.values("sid", {}), [{"$": 1}, {"$": 2}])
        for bad in (page(1, 10), page(1)):
            with patch.object(c, "_estat", return_value=bad), self.assertRaises(ValueError):
                c.values("sid", {})
        first = page(1, 2)
        first["STATISTICAL_DATA"]["TABLE_INF"] = {"@id": "sid", "UPDATED_DATE": "2026-03-11"}
        c._metadata["sid"] = {"TABLE_INF": {"UPDATED_DATE": "2026-03-10"}}
        with patch.object(c, "_estat", return_value=first), self.assertRaises(ValueError):
            c.values("sid", {})

    def test_no_credentials_in_task_or_handoff(self):
        for text in ("appId=private", "APP_ID:private", "ESTAT_APP_ID=private", "application id：private"):
            with self.assertRaises(ValueError):
                report_record.public_text(text)
            self.assertTrue(handoff_checks.private_text(text, Path("/tmp/fake"), Path("/tmp/synthetic")))


class JapanSnapshots(unittest.TestCase):
    def test_candidates_are_not_undated_or_future_release_evidence(self):
        item = dict(metric="JP-WATCH", series="WATCH", period="2026-03", source_type="public",
                    id="JA1", edition_available="2026-04-10T14:00:00+09:00")
        fallback = dict(item, id="JA2", metric="JP-HHSPEND", series="HOUSEHOLD-2+")
        cases = [dict(snapshot_only=True), dict(requires_review=True), dict(check_only=True),
                 dict(edition_available=None)]
        for overrides in cases + [{}]:
            api = dict(rows=[fallback | overrides], supplements=[item | overrides])
            missing = series.availability(api, [], ["JP-WATCH"])
            self.assertEqual(missing, ["JP-WATCH"] if overrides else [])
            self.assertEqual(api["fallback_ids"], [] if overrides else ["JA2"])
        api["supplements"].append(dict(item, period="2026-04", edition_available=None))
        self.assertEqual(series.availability(api, [], ["JP-WATCH"]), ["JP-WATCH"])

    def test_scope_and_supplements(self):
        self.assertEqual(len(sources.catalog()), 30)
        self.assertEqual(len(series.catalog()), 28)  # 17 national, one M2 input and 10 extras.
        frozen = dict(scope(), purpose="personal-education", metrics=["JP-UR"], critical=[],
                      supplements=["JP-MACH", "JP-FIXEDPAY"])
        with tempfile.TemporaryDirectory() as d:
            codex_collect.prepare_handoff(task="Japan", question="日本就业", scope=frozen,
                lock=report_record.freeze("Japan", "日本就业", frozen), work_dir=Path(d))
            manifest = ["--manifest", str(Path(d)/"codex-handoff"/"manifest.json")]
            self.assertEqual(sources.arguments(manifest).supplements, sorted(frozen["supplements"]))
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                sources.arguments(manifest + ["--supplements", "all"])
        self.assertEqual(set(sources.arguments(["--supplements", "all"]).supplements), set(rules.SUPPLEMENTS))

    def test_check_same_period_distinct_vintages_and_conflicts(self):
        row = dict(metric="JP-WAGE", period="2026-01", series="CASH-YOY", unit="%", value="2.0",
                   provider="dashboard", vintage="final", snapshot_only=False, id="JA1")
        initial = dict(row, id="J1", vintage="flash", released="2026-03-09T10:00+09:00")
        final = dict(row, id="J2", value="2.5", released="2026-03-20T10:00+09:00")
        report = dict(rows=[row], supplements=[], checks=[], issues={})
        series.compare(report, [initial, final])
        self.assertEqual(report["checks"][0]["result"], "conflict")
        self.assertTrue(row["requires_review"] and final["requires_review"])
        self.assertNotIn("requires_review", initial)
        self.assertEqual(series._compare(row, initial), "different_vintage")
        self.assertEqual(series._compare(row, dict(row, unit="点")), "unit_mismatch")
        report = dict(rows=[dict(row, snapshot_only=True)], supplements=[], checks=[], issues={})
        series.compare(report, [initial, final])
        self.assertEqual(report["checks"][0]["result"], "later_snapshot")

    def test_publication_binding_and_time_cutoff(self):
        sid = "0004052037"
        row = dict(provider="estat", statsDataId=sid, open_date="2026-03-13", updated="2026-03-13",
                   snapshot_only=False)
        args = sources.arguments(["--as-of", "2026-03-13T08:30+09:00", "--metrics", "JP-CORE"])
        reader = sources.Reader(args)
        reader.cache[rules.ESTAT_BASE + sid] = ("公開年月日時分 2026-03-13 08:30 統計表表示 ID "+sid).encode()
        for extra, expected in (({}, True), ({"updated": "2026-03-14"}, False),
                                ({"open_date": "2026-03-12"}, False)):
            report = dict(rows=[dict(row, **extra)], supplements=[], issues={})
            series.check_tables(report, reader)
            self.assertEqual("edition_available" in report["rows"][0], expected)
        args.as_of = datetime.fromisoformat("2026-03-13T08:29+09:00")
        series.check_tables(dict(rows=[row], supplements=[], issues={}), reader)
        self.assertTrue(row["snapshot_only"])

    def test_revised_m2_cross_year(self):
        text = ("Money Stock (Preliminary Figures for January 2026) FOR RELEASE: 8:50 a.m. February 9, 2026 "
                "M2 M3 (Average amounts outstanding, trillions of yen) 2025 / 12 r 1,278.9 1,281.7 "
                "2026 / 1 1,279.1 1,282.1 Notes")
        now, prior = jp_tables.money(text.encode())
        self.assertEqual((prior["period"], prior["status"]), ("2025-12", "revised"))
        self.assertEqual((now["period"], now["status"]), ("2026-01", "preliminary"))
        self.assertEqual(series._compare(dict(prior, value="1278903.1"), prior), "rounded_match")
        self.assertEqual(series._compare(dict(prior, value="1278930"), now), "conflict")

    def test_share_check_keeps_inputs_and_does_not_invent_availability(self):
        a = dict(id="A", period="2026Q1", metric="JP-CONS", series="CONSUMPTION-SA", value="2",
                 statsDataId="0003109785", base_year=2020, updated="2026-06-10", retrieved="2026-07-01",
                 source="db")
        b = dict(a, id="B", value="3", series="GDP-SA")
        errors = {}
        out, = series._shares([a, b], errors.update)
        self.assertEqual((out["value"], out["inputs"]), ("66.67", ["A","B"]))
        self.assertNotIn("released", out)
        self.assertFalse(list(series._shares([a, dict(b, updated="2026-06-11")], errors.__setitem__)))
        self.assertTrue(errors)
