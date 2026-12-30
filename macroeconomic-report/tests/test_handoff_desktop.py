"""Offline portability checks for Desktop handoff and single-file recovery."""
import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from report_samples import QUESTION, TASK, sample, scope, start
from test_codex_collect import AS_OF, _valid_handoff, codex_collect as collect

desktop = collect.handoff_desktop


def manifest(*metrics, supplements=()):
    scope = {
        "mode": "topic", "asOf": AS_OF, "metrics": list(metrics),
        "supplements": list(supplements), "purpose": "personal-education",
    }
    codes, inactive, surveys = collect.expected_metrics(scope)
    return {
        "task": "T-PORTABLE", "scope": scope, "question": "近期变化如何？",
        "expected_metrics": codes, "inactive_cn_policy": inactive, "required_surveys": surveys,
        "window": "近一个月", "topics": "近期变化", "user_materials": ["/Users/private/secret-ledger.xlsx"],
    }


def blocks(prompt):
    return [json.loads(raw) for raw in re.findall(r"```json\n(.*?)\n```", prompt, re.S)]


class DesktopPromptTests(unittest.TestCase):
    def test_collection_channels_share_cutoffs_and_research_rules(self):
        task = manifest("US-CPI")
        task.update(lock="test-lock", relevant_refs=["references/data-sources-guide.md"])
        for prompt in (desktop.build_prompt(task), collect._build_cli_prompt(task, Path("."))):
            for wording in ("完备率 ≥ 80% 默认高", "55% ≤ 完备率 < 80%", "完备率 < 55%",
                            "截止日当天", "公布前调查", "consensus", "机构自身预测", "具名转引", "secondary"):
                self.assertIn(wording, prompt)
            self.assertNotIn("55%–80%", prompt)

    def test_dependency_contract_and_manual_attachments(self):
        task = manifest("US-NET", "US-RETAIL", "CN-GDPGAP", "GL-MONEY")
        text = desktop.build_prompt(task)
        frozen, schema = blocks(text)
        self.assertEqual(frozen["scope"], task["scope"])
        self.assertEqual(schema, json.loads(collect.SCHEMA_PATH.read_text(encoding="utf-8")))
        for word in ("US-WALCL", "US-TGA", "US-RRP", "WALCL", "WDTGAL", "RRPONTSYD", "百万美元", "十亿美元",
                     "1,000", "NOMINAL-GDP", "CN-NOMGDP", "CNY-PER-USD", "extra_attrs", "手动附上",
                     "1 份用户材料", "chatgpt-desktop", collect.TARGET_MODEL, collect.TARGET_EFFORT,
                     *collect.validate_report.RETAIL_COMPONENTS):
            self.assertIn(word, text)
        self.assertNotIn("secret-ledger", text)
        self.assertNotIn("/Users/", text)
        self.assertNotIn("NEW-MOM", text)

    def test_policy_supplements_and_chinese_history(self):
        task = manifest("CN-REPO7", "CN-NEW", "CN-CPI", "US-DOTS", supplements=["US-MPT-RISK", "XA-RVOL"])
        text = desktop.build_prompt(task)
        for word in ("history", "CN-REPO7", "CN-ON", "NEW-MOM", "NEW-YOY", "vintage", "comparison=mom",
                     "mpt_notice", "CUT", "HIKE", "partial=true", "calendar=complete", "P50", "COUNT",
                     "consensus", "sample", "method", "frozen", "scheduled", "置信度", "data_risks",
                     "public_research", "55%", "80%"):
            self.assertIn(word, text)
        self.assertNotIn("CN-REPO7", task["expected_metrics"])

    def test_global_prompt_does_not_repeat_catalogue_or_expose_local_state(self):
        task = manifest("XA-SLOPE")
        scope = dict(mode="global", asOf=AS_OF, purpose="personal-education",
                     supplements=sorted(collect.policy_rules.EXTRAS))
        task.update(scope=scope, expected_metrics=collect.expected_metrics(scope)[0])
        text = desktop.build_prompt(task)
        self.assertTrue(all(code in text for code in task["expected_metrics"]))
        self.assertEqual(text.count("标普全球中国 PMI 查"), 1)
        self.assertIn("/Public/Home/PressRelease/", text)
        self.assertIn("mpt_histdata.xlsx", text)
        self.assertNotIn("secret-ledger", text)
        self.assertNotIn(str(collect.ROOT), text)

    def test_supplement_carries_checked_baseline_and_schema(self):
        task = manifest("XA-SLOPE")
        baseline = _valid_handoff(task["task"], task["scope"])
        baseline["rows"][0]["basis"] = "材料中的符号 ``` 保持原样"
        instructions = "只补查收益率历史"
        prompt = desktop.build_prompt(task, instructions=instructions, baseline=baseline)
        frozen, previous, schema = blocks(prompt)
        self.assertEqual(frozen["instructions"], instructions)
        self.assertEqual(frozen["scope"], task["scope"])
        self.assertEqual(previous, baseline)
        self.assertIn("rows", schema["properties"])
        self.assertIn("保留所有旧行", prompt)
        self.assertIn("完整更新后的 JSON", prompt)
        self.assertNotIn("secret-ledger", prompt)
        for key in ("schema_version", "collector", "preprocessing"):
            del baseline[key]
        recovered = desktop.build_prompt(task, instructions=instructions, baseline=baseline)
        self.assertIn("从单文件报告恢复", recovered)
        self.assertEqual(blocks(recovered)[1], baseline)

    def test_supplement_rejects_missing_foreign_or_local_baselines(self):
        task = manifest("XA-SLOPE")
        for baseline in (None, {"task_id": "wrong", "housing_imports": []},
                         {"task_id": task["task"], "housing_imports": [{"file": "/tmp/house.json"}]}):
            with self.subTest(baseline=baseline), self.assertRaises(ValueError):
                desktop.build_prompt(task, instructions="重查", baseline=baseline)


class DesktopRecoveryTests(unittest.TestCase):
    def test_escaped_fragments_round_trip(self):
        rows = _valid_handoff("test", manifest("XA-SLOPE")["scope"])["rows"]
        rows[0]["links"][0].update(label="债券 & 利率", href="https://home.treasury.gov/data?a=b&c=d")
        rows[0]["extra_attrs"] = [{"name": "series", "value": 'A&B<"RATE">'}]
        html = "\n".join(collect._render_row_html(row) for row in rows)
        self.assertEqual(desktop.rows_from_html(html), rows)

    def test_existing_report_restores_attributes_and_missing_rows(self):
        rows = {row["id"]: row for row in desktop.rows_from_html(sample(long=True).decode("utf-8"))}
        self.assertEqual(len(rows), 299)
        self.assertEqual(rows["Q"]["links"], [])
        self.assertIsNone(rows["Q"]["released"])
        self.assertEqual(rows["Q"]["role"], "consensus")
        self.assertEqual(rows["P"]["extra_attrs"], [{"name": "input-kind", "value": "forward-pricing"}])
        self.assertEqual(rows["S"]["inputs"], ["U10", "U2"])
        self.assertEqual([a["href"] for a in rows["S"]["links"]], ["#audit-U10", "#audit-U2"])

    def test_restore_requires_task_metadata_and_matching_original_lock(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            report = Path(tmp) / "report.html"
            work = Path(tmp) / "recovery"
            args = ["restore", "--work-dir", str(work), "--report", str(report)]
            original = start()
            for case, content, extra in (
                ("no task", sample(), []),
                ("changed question", original.replace(QUESTION.encode(), b"Another question"), []),
                ("wrong lock", original, ["--lock", "0" * 64]),
                ("empty lock", original, ["--lock", ""]),
            ):
                with self.subTest(case=case), contextlib.redirect_stderr(io.StringIO()) as err:
                    report.write_bytes(content)
                    self.assertEqual(collect.main(args + extra), 1)
                    self.assertTrue(json.loads(err.getvalue())["error"])
                    self.assertFalse((work / collect.HANDOFF_DIRNAME).exists())
                    self.assertEqual(report.read_bytes(), content)

    def test_restore_rolls_back_partial_writes_and_protects_the_baseline(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            report = Path(tmp) / "report.html"
            original = start()
            report.write_bytes(original)
            work = Path(tmp) / "recovery"
            out = work / collect.HANDOFF_DIRNAME
            args = ["restore", "--report", str(report), "--work-dir", str(work)]
            replace = collect.os.replace

            def interrupt(src, dest):
                if Path(src).name == "restored.json":
                    raise OSError("simulated write failure")
                replace(src, dest)

            with patch.object(collect.os, "replace", side_effect=interrupt):
                self.assertEqual(collect.main(args), 1)
            self.assertFalse(list(out.iterdir()))
            self.assertEqual(collect.main(args), 0)
            saved = {file.name: file.read_bytes() for file in out.iterdir()}
            self.assertEqual(collect.main(args), 1)
            self.assertEqual(saved, {file.name: file.read_bytes() for file in out.iterdir()})
            ledger = out / "restored.json"
            ledger.write_text("{}")
            supplement = ["supplement", "--work-dir", str(work), "--instructions", "核查就业", "--prepare-only"]
            self.assertEqual(collect.main(supplement), 1)
            ledger.unlink()
            self.assertEqual(collect.main(supplement), 1)
            with patch.object(collect, "detect_codex") as probe:
                self.assertEqual(collect.main(["run", "--manifest", str(out / "manifest.json")]), 1)
                probe.assert_not_called()
            self.assertEqual((out / "manifest.json").read_bytes(), saved["manifest.json"])
            self.assertFalse((out / "supplement-request.json").exists())
            self.assertEqual(report.read_bytes(), original)

    def test_report_to_desktop_and_back_with_299_rows(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.redirect_stdout(io.StringIO()),
            patch.object(collect, "detect_codex", side_effect=AssertionError("offline only")),
        ):
            report = Path(tmp) / "report.html"
            original = start(long=True)
            report.write_bytes(original)
            work = Path(tmp) / "recovery"
            out = work / collect.HANDOFF_DIRNAME
            args = ["--work-dir", str(work)]
            lock = collect.report_record.freeze(TASK, QUESTION, scope(long=True))
            self.assertEqual(collect.main(["restore", *args, "--report", str(report), "--lock", lock]), 0)
            restored = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual((restored["task"], restored["question"], restored["lock"]), (TASK, QUESTION, lock))
            self.assertEqual(restored["scope"], scope(long=True))
            self.assertEqual(collect.main(["supplement", *args, "--prepare-only", "--update-row", "N",
                                           "--instructions", "核查就业来源"]), 0)
            task, reply, schema = blocks((out / "prompt-desktop-supplement.md").read_text(encoding="utf-8"))
            self.assertIn("核查就业来源", task["instructions"])
            self.assertNotIn("collector", reply)
            self.assertEqual(len(reply["rows"]), 299)
            # Simulate a fresh Desktop response. HTML does not assert a past collector.
            reply["collector"] = dict(model=collect.TARGET_MODEL, effort=collect.TARGET_EFFORT,
                                      channel="chatgpt-desktop", collected_at=AS_OF)
            reply["schema_version"] = "1.0"
            reply["preprocessing"] = {k: [] for k in schema["properties"]["preprocessing"]["required"]}
            for key in ("regions", "metrics", "critical", "supplements", "flags"):
                reply["scope_snapshot"].setdefault(key, [])
            reply["scope_snapshot"].setdefault("purpose", None)
            next(row for row in reply["rows"] if row["id"] == "N")["agency"] = "合成材料（复核版）"
            with patch("sys.stdin", io.StringIO(json.dumps(reply))):
                self.assertEqual(collect.main(["import-desktop", *args, "--input", "-"]), 0)
            published = json.loads((out / "handoff.json").read_text(encoding="utf-8"))
            self.assertEqual(published, reply)
            self.assertEqual(report.read_bytes(), original)

    def test_housing_expansion_is_independent_of_local_files(self):
        metric, period = "CN-NEW", "2026-11"
        inputs = {
            kind: {
                "metric": metric, "period": period, "comparison": kind,
                "inputs": [dict(series="NEW-" + kind.upper(), period=period, unit="指数",
                                city=city, vintage="one", value="99.9") for city in collect.cn_calculate.CITIES],
            }
            for kind in ("mom", "yoy")
        }
        report = {
            "metric": metric, "period": period, "needs_web_check": False, "errors": [],
            "sources": [{"calculator_inputs": inputs, "published": "2026-12-15 09:30 UTC+8", "retrieved": AS_OF,
                         "url": "https://www.stats.gov.cn/sj/zxfb/202612/t20261215_1966077.html"}],
        }
        rows = desktop.rows_from_html(collect.cn_housing.ledger(report, "verified"))
        self.assertEqual(len(rows), 142)
        self.assertEqual(rows[70]["role"], "current")
        self.assertEqual(rows[-1]["role"], "input")
        self.assertEqual(rows[-1]["extra_attrs"], [{"name": "comparison", "value": "yoy"}])
        self.assertEqual(rows[-1]["inputs"], [row["id"] for row in rows[71:-1]])
        self.assertEqual(len(rows[-1]["links"]), 70)
        task = manifest(metric)
        baseline = _valid_handoff(task["task"], task["scope"], extra_rows=rows)
        self.assertEqual(collect.handoff_checks.schema_errors(baseline, collect.SCHEMA_PATH), [])

    def test_bad_row_rejected(self):
        row = _valid_handoff("test", manifest("XA-SLOPE")["scope"])["rows"][0]
        html = collect._render_row_html(row)
        for broken in ("", html + html, html.replace("audit-XA-01", "audit-XA-02"),
                       html.replace("<td>", '<td colspan="2">', 1), html.replace("已核验", "暂缺")):
            with self.assertRaises(ValueError):
                desktop.rows_from_html(broken)
