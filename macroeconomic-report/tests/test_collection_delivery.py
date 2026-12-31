"""End-to-end file delivery invariants. No live CLI or network."""

import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_codex_collect import AS_OF, _valid_handoff, report_record
from test_codex_collect import codex_collect as cc

from scripts import collection_delivery as delivery
from scripts import evidence_store as ev
from scripts import market_timing, vendor_cli


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.work / "evidence"
        self.out = self.work / cc.HANDOFF_DIRNAME
        scope = dict(mode="topic", metrics=["XA-HSI"], asOf=AS_OF)
        lock = report_record.freeze("delivery", "验收", scope)
        self.manifest = cc.prepare_handoff(
            task="delivery", question="验收", scope=scope, lock=lock, work_dir=self.work
        )
        self.data = _valid_handoff("delivery", scope)
        self.attempt = "delivery-round-1"
        self.slot = self.root / self.attempt
        self.slot.mkdir()
        (self.root / "review.json").write_text("{}")

    def cli(self, *args, expected=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cc.main([*args, "--work-dir", str(self.work)])
        self.assertEqual(code, expected, err.getvalue() + out.getvalue())
        return json.loads(out.getvalue() or err.getvalue())

    def seal(self, expected=0):
        (self.root / "draft.json").write_bytes(ev.encode(self.data))
        return self.cli(
            "seal",
            "--attempt",
            self.attempt,
            "--input",
            "draft.json",
            "--review",
            "review.json",
            expected=expected,
        )

    def publish(self):
        receipt = self.seal()
        candidate, checks = delivery.accept(self.work, self.manifest, self.attempt, receipt)
        ok, errors, summary = cc.validate_and_render(
            candidate, self.manifest, self.work, session={"receipt": receipt}, checks=checks
        )
        self.assertTrue(ok, errors)
        return summary

    def test_large_ledger_and_formal_checklist_have_exactly_the_same_rows(self):
        # Complete candidate is larger than the delegated answer should ever be.
        for i in range(315):
            self.data["rows"].append(
                dict(self.data["rows"][0], id=f"part-{i}", role="input", name=f"分量{i}")
            )
        result = self.publish()
        self.assertGreater(result["row_count"], 323)
        for draft, final in [
            ("candidate.json", "handoff.json"),
            ("browser-checks.json", "browser-checks.json"),
        ]:
            self.assertEqual((self.slot / draft).read_bytes(), (self.out / final).read_bytes())
        ids = {row["id"]: row["metric"] for row in self.data["rows"]}
        index = cc._read_object(self.out / "browser-checks.json")
        self.assertEqual(index["handoff_sha256"], result["handoff_sha256"])
        self.assertEqual(
            {row_id: item["metric"] for item in index["checks"] for row_id in item["row_ids"]}, ids
        )
        self.assertEqual(self.cli("validate", "--replay")["row_count"], len(ids))
        self.assertEqual(
            self.cli("validate", "--render")["browser_checks_sha256"], result["browser_checks_sha256"]
        )

    def test_read_only_validation_detects_even_a_still_valid_level_change(self):
        self.publish()
        changed = copy.deepcopy(self.data)
        changed["rows"][10]["value"] = "4000.7点"
        self.assertTrue(cc.validate_and_render(changed, self.manifest, self.work, write_outputs=False)[0])
        (self.out / "handoff.json").write_bytes(ev.encode(changed))
        for flags in ([], ["--replay"], ["--render"], ["--input", str(self.out / "handoff.json")]):
            self.assertIn("changed", self.cli("validate", *flags, expected=1)["error"])

    def test_wrong_attempt_truncation_raw_answer_or_forged_hash_is_rejected(self):
        receipt = self.seal()
        for bad in (
            self.data,
            dict(receipt, attempt="delivery-other"),
            dict(receipt, handoff_sha256="f" * 64),
            dict(receipt, browser_checks_sha256="0" * 64),
            dict(receipt, file="/tmp/other"),
        ):
            with self.assertRaises(ValueError):
                delivery.accept(self.work, self.manifest, self.attempt, bad)
        (self.slot / "candidate.json").write_bytes(ev.encode(dict(self.data, rows=self.data["rows"][:-1])))
        with self.assertRaisesRegex(ValueError, "digest"):
            delivery.accept(self.work, self.manifest, self.attempt, receipt)
        self.assertFalse((self.out / "handoff.json").exists())

    def test_invalid_checklist_ids_or_ownership_never_publish(self):
        for key in ["XA-09", "not-a-row"]:
            bad = dict(metrics={"XA-HSI": {"row_ids": [key]}})
            (self.root / "review.json").write_bytes(ev.encode(bad))
            self.assertIn("reference list", self.seal(expected=1)["error"])
        self.assertFalse((self.slot / "candidate.json").exists())

    def test_index_and_original_tamper_block_validation_and_supplement(self):
        p = self.root / "visible.txt"
        p.write_text("official excerpt")
        (self.root / "review.json").write_bytes(ev.encode({"metrics": {"XA-HSI": {"files": [p.name]}}}))
        self.publish()
        p.write_text("different edition")
        self.cli("validate", expected=1)
        self.cli("supplement", "--prepare-only", "--instructions", "复核", expected=1)
        p.write_text("official excerpt")
        (self.out / "browser-checks.json").write_text("{}")
        self.cli("validate", expected=1)
        self.cli("validate", "--render", expected=1)

    def test_disallow_external_file_hardlink_and_oversize(self):
        f = self.root / "a"
        f.write_text("abc")
        (self.root / "alias").symlink_to(f)
        for name in ["../codex-handoff/manifest.json", str(f), "alias"]:
            with self.assertRaises(ValueError):
                ev.read(self.root, name)
        with self.assertRaises(ValueError):
            ev.read(self.root, "a", 1)
        (self.root / "hard").hardlink_to(f)
        with self.assertRaises(ValueError):
            ev.read(self.root, "a")

    def test_an_invalid_output_does_not_alter_a_verified_snapshot(self):
        self.publish()
        before = (self.out / "handoff.json").read_bytes()
        before_index = (self.out / "browser-checks.json").read_bytes()

        def broken(binary, cwd, target, prompt, **kw):
            target.write_bytes(ev.encode(self.data))
            return 0, "", "", "thread-test"

        with patch.object(cc, "_invoke_codex_exec", side_effect=broken):
            rc, res = cc._run_with_single_resume(
                binary="stub",
                manifest=self.manifest,
                work_dir=self.work,
                prompt_text="supplement",
                baseline=self.data,
            )
        self.assertEqual(rc, 3)
        self.assertIn("receipt", str(res["errors"]))
        self.assertEqual((self.out / "handoff.json").read_bytes(), before)
        self.assertEqual((self.out / "browser-checks.json").read_bytes(), before_index)

    def test_vendor_probe_returns_categories_not_raw_auth_data(self):
        client = vendor_cli.Client()
        with patch.object(
            vendor_cli,
            "_run",
            side_effect=[
                vendor_cli.Unavailable("sensitive provider output"),
                dict(connected=True, user="sensitive account"),
            ],
        ) as probe:
            self.assertEqual(client.preflight(), {"futu": "probe_failed", "hithink-finance": "ready"})
            with self.assertRaisesRegex(vendor_cli.Unavailable, "probe failed"):
                client.futu("history-kline")
            self.assertEqual(probe.call_count, 2)
            self.assertNotIn("sensitive", str(client.__dict__))

    def test_conflicting_ownership_checks_rebuilt_even_if_summary_changed(self):
        self.publish()
        p = self.out / "browser-checks.json"
        idx = cc._read_object(p)
        next(item for item in idx["checks"] if item["metric"] == "XA-HSI")["row_ids"] = ["XA-11"]
        p.write_bytes(ev.encode(idx))
        f = self.out / "validation-summary.json"
        f.write_bytes(ev.encode(dict(cc._read_object(f), browser_checks_sha256=ev.digest(p.read_bytes()))))
        self.cli("validate", expected=1)
        (self.out / "session.json").unlink()
        self.cli("validate", expected=1)

    def test_new_personal_collection_requires_preflight_and_time_kind(self):
        self.manifest["scope"]["purpose"] = "personal-education"
        with self.assertRaisesRegex(ValueError, "preflight"):
            ev.bind(self.manifest, self.data, self.root, {}, strict=True)
        p = self.root / "auth.json"
        p.write_bytes(
            ev.encode(
                dict(
                    task="delivery",
                    lock=self.manifest["lock"],
                    checked_at=AS_OF,
                    sandbox="inside",
                    providers={"futu": "ready", "hithink-finance": "not_logged_in"},
                )
            )
        )
        notes = {k: {"note": "no browser"} for k in ev.DYNAMIC if k in self.manifest["expected_metrics"]}
        review = dict(preflight=p.name, metrics=notes)
        with self.assertRaisesRegex(ValueError, "time-kind"):
            ev.bind(self.manifest, self.data, self.root, review, strict=True)
        p.write_bytes(ev.encode(dict(cc._read_object(p), lock="f" * 64)))
        with self.assertRaisesRegex(ValueError, "invalid local preflight"):
            ev.bind(self.manifest, self.data, self.root, review, strict=True)

    def test_due_date_and_missing_input_disallow_current_spread(self):
        data = copy.deepcopy(self.data)
        next(r for r in data["rows"] if r["metric"] == "XA-JP10")["status"] = "missing"
        with self.assertRaisesRegex(ValueError, "keep spread"):
            ev.bind(self.manifest, data, self.root, {}, strict=True)
        self.assertEqual(
            market_timing.jgb_due(cc.validate_report.timestamp("2026-12-31T17:02:44+08:00")), "2026-12-29"
        )

    def test_changed_render_raises_then_can_be_rebuilt_from_valid_baseline(self):
        self.publish()
        path = self.out / "audit-rows.html"
        before = path.read_bytes()
        path.write_text("altered")
        self.cli("validate", expected=1)
        self.cli("validate", "--replay", expected=1)
        self.cli("validate", "--render")
        self.assertEqual(before, path.read_bytes())
        self.assertTrue(self.cli("validate", "--replay")["replay"]["verified_outputs"])

    def test_summary_cannot_change_missing_count(self):
        self.publish()
        f = self.out / "validation-summary.json"
        f.write_bytes(ev.encode(dict(cc._read_object(f), missing_count=999)))
        self.cli("validate", expected=1)

    def test_323_rows_go_through_cli_as_receipt_only(self):
        original = self.data
        for index in range(323 - len(original["rows"])):
            original["rows"].append(
                dict(original["rows"][0], id=f"H-{index}", role="input", name=f"历史分量 {index}")
            )

        def run(binary, cwd, target, prompt, **kwargs):
            self.assertIn("--attempt " + target.parent.name, prompt)
            receipt = delivery.seal(self.work, target.parent.name, self.manifest, original, {})
            target.write_bytes(ev.encode(receipt))
            self.assertLess(target.stat().st_size, 400)
            self.assertGreater((target.parent / "candidate.json").stat().st_size, 100000)
            return 0, '{"type":"turn.completed"}', "", "thread-synthetic"

        with patch.object(cc, "_invoke_codex_exec", side_effect=run):
            code, result = cc._run_with_single_resume(
                binary="fake", manifest=self.manifest, work_dir=self.work, prompt_text="test"
            )
        self.assertEqual(code, 0)
        self.assertEqual(result["row_count"], 323)
        self.assertEqual(ev.encode(original), (self.out / "handoff.json").read_bytes())
        indices = cc._read_object(self.out / "browser-checks.json")["checks"]
        self.assertEqual(sum(len(c["row_ids"]) for c in indices), 323)
        self.assertEqual(self.cli("validate", "--replay")["handoff_sha256"], result["handoff_sha256"])

    def test_summary_and_file_receipt_cannot_mask_missing_index(self):
        self.publish()
        (self.out / "browser-checks.json").unlink()
        self.cli("validate", expected=1)
        self.cli("validate", "--replay", expected=1)

    def test_timing_conflict_rejects_relabelled_day_precision(self):
        point = {
            "source": "https://www.eia.gov/",
            "series": "RWTCD",
            "period": "2026-12-25",
            "value": "61.25",
            "unit": "美元/桶",
            "time_kind": "day",
            "released": "2026-12-26T23:59:59-05:00",
        }
        row = {
            "links": [{"href": point["source"]}],
            "period": point["period"],
            "value": "61.25美元/桶",
            "unit": point["unit"],
            "released": point["released"],
        }
        self.assertTrue(ev.matching(row, {"series": "RWTCD", "time-kind": "day"}, point))
        self.assertFalse(ev.matching(row, {"series": "RWTCD", "time-kind": "release"}, point))

    def test_supplied_older_clock_must_not_hide_an_earlier_bound(self):
        point = dict(
            source="https://www.mof.go.jp/",
            series="JGB10",
            unit="%",
            value="1.5",
            time_kind="observed",
            time_source="https://www.mof.go.jp/",
            released="2026-12-28T10:30:59+09:00",
        )
        late = dict(point, time_kind="day", released="2026-12-28T23:59:59+09:00")
        related = [("initial", dict(point, released=None)), ("early", point), ("late", late)]
        attrs = {"series": "JGB10", "time-kind": "day", "time-source": point["time_source"]}
        row = dict(id="K", unit="%", value="1.5%", released=late["released"])
        with self.assertRaisesRegex(ValueError, "strongest"):
            ev.require_preferred_time(row, attrs, related)
        row.update(released=point["released"])
        attrs["time-kind"] = "observed"
        ev.require_preferred_time(row, attrs, related)
        attrs["time-source"] = "https://example.com/"
        with self.assertRaisesRegex(ValueError, "strongest"):
            ev.require_preferred_time(row, attrs, related)

    def test_supplement_preserves_replay_and_file_references_of_protected_rows(self):
        prior = dict(
            runs=[dict(name="x", capture_sha256="aaa")],
            files={"example.txt": "bbb"},
            checks=[dict(metric="XA-HSI", row_ids=["HK"], matched_rows={"HK": ["x"]}, files=["example.txt"])],
        )
        for change in ("changed", "orphan", "files", "binding"):
            current = copy.deepcopy(prior)
            if change == "changed":
                current["runs"][0]["capture_sha256"] = "different"
            elif change == "orphan":
                current["checks"][0]["matched_rows"].clear()
            elif change == "files":
                current["checks"][0]["files"].clear()
            else:
                current["files"]["example.txt"] = "different"
            with self.assertRaisesRegex(ValueError, "supplement|source file"):
                delivery.protect_evidence(prior, current, set())
        delivery.protect_evidence(prior, copy.deepcopy(prior), set())
