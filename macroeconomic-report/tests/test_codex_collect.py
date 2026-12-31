"""Offline unit tests for scripts/codex_collect.py using mocked codex CLI stubs."""
from __future__ import annotations

import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import cn_calculate
import codex_collect
import report_record


AS_OF = "2026-12-28 18:00 UTC+8"
RELEASED = "2026-12-28 08:00 UTC"
RETRIEVED = "2026-12-28 17:30 UTC+8"
DAY = "2026-12-26"


def _xa_rows() -> list[dict]:
    """Build a valid full XA-* row set (with XA-MOVE excluded via disclosures)."""
    rows = [
        {
            "id": "XA-01", "economy": "跨资产", "metric": "XA-US2", "name": "美债 2Y",
            "period": DAY, "value": "4.20%", "unit": "%", "basis": "CMT 日终收盘",
            "status": "verified", "role": "current", "agency": "U.S. Treasury",
            "source_type": "public", "access": "free-anonymous",
            "released": RELEASED, "quoted": None, "retrieved": RETRIEVED,
            "links": [{"label": "Treasury CMT", "href": "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve"}],
            "inputs": [], "extra_attrs": [],
        },
        {
            "id": "XA-02", "economy": "跨资产", "metric": "XA-US10", "name": "美债 10Y",
            "period": DAY, "value": "4.50%", "unit": "%", "basis": "CMT 日终收盘",
            "status": "verified", "role": "current", "agency": "U.S. Treasury",
            "source_type": "public", "access": "free-anonymous",
            "released": RELEASED, "quoted": None, "retrieved": RETRIEVED,
            "links": [{"label": "Treasury CMT", "href": "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve"}],
            "inputs": [], "extra_attrs": [],
        },
        {
            "id": "XA-03", "economy": "跨资产", "metric": "XA-TIPS", "name": "10Y TIPS 实际利率",
            "period": DAY, "value": "2.10%", "unit": "%", "basis": "CMT 日终收盘",
            "status": "verified", "role": "current", "agency": "U.S. Treasury",
            "source_type": "public", "access": "free-anonymous",
            "released": RELEASED, "quoted": None, "retrieved": RETRIEVED,
            "links": [{"label": "Treasury TIPS", "href": "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_real_yield_curve"}],
            "inputs": [], "extra_attrs": [],
        },
        {
            "id": "XA-04", "economy": "跨资产", "metric": "XA-SLOPE", "name": "美债 10Y-2Y 斜率",
            "period": DAY, "value": "30bp", "unit": "bp", "basis": "同日 10Y 减 2Y",
            "status": "verified", "role": "current", "agency": "自行计算（U.S. Treasury）",
            "source_type": "derived", "access": None,
            "released": RELEASED, "quoted": None, "retrieved": RETRIEVED,
            "links": [{"label": "[XA-02]", "href": "#audit-XA-02"}, {"label": "[XA-01]", "href": "#audit-XA-01"}],
            "inputs": ["XA-02", "XA-01"], "extra_attrs": [],
        },
        {
            "id": "XA-05", "economy": "跨资产", "metric": "XA-JP10", "name": "日债 10Y",
            "period": DAY, "value": "1.10%", "unit": "%", "basis": "日本财务省日终",
            "status": "verified", "role": "current", "agency": "MOF Japan",
            "source_type": "public", "access": "free-anonymous",
            "released": RELEASED, "quoted": None, "retrieved": RETRIEVED,
            "links": [{"label": "MOF JGB", "href": "https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/"}],
            "inputs": [], "extra_attrs": [],
        },
        {
            "id": "XA-06", "economy": "跨资产", "metric": "XA-SPREAD", "name": "美日 10Y 利差",
            "period": DAY, "value": "340bp", "unit": "bp", "basis": "同日美债 10Y 减日债 10Y",
            "status": "verified", "role": "current", "agency": "自行计算（Treasury / MOF）",
            "source_type": "derived", "access": None,
            "released": RELEASED, "quoted": None, "retrieved": RETRIEVED,
            "links": [{"label": "[XA-02]", "href": "#audit-XA-02"}, {"label": "[XA-05]", "href": "#audit-XA-05"}],
            "inputs": ["XA-02", "XA-05"], "extra_attrs": [],
        },
    ]
    simple_xa = [
        ("XA-07", "XA-USDJPY", "美元兑日元", "156.20日元/美元", "日元/美元", "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html"),
        ("XA-08", "XA-EURUSD", "欧元兑美元", "1.0520美元/欧元", "美元/欧元", "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html"),
        ("XA-09", "XA-SP500", "标普 500", "6020.5点", "点", "https://www.spglobal.com/spdji/en/indices/equity/sp-500/"),
        ("XA-10", "XA-NASDAQ", "纳斯达克综合", "19850.2点", "点", "https://indexes.nasdaqomx.com/Index/Overview/COMP"),
        ("XA-11", "XA-CSI300", "沪深 300", "3980.1点", "点", "https://www.csindex.com.cn/zh-CN/indices/index-detail/000300"),
        ("XA-12", "XA-HSI", "恒生指数", "20120.4点", "点", "https://www.hsi.com.hk/eng/indexes/all-indexes/hsi"),
        ("XA-13", "XA-NIKKEI", "日经 225", "39450.0点", "点", "https://indexes.nikkei.co.jp/en/nkave/index/profile?idx=nk225"),
        ("XA-14", "XA-GOLD", "LBMA 黄金 PM", "2640.0美元/盎司", "美元/盎司", "https://www.lbma.org.uk/prices-and-data/lbma-precious-metal-prices"),
        ("XA-15", "XA-SILVER", "LBMA 白银", "30.20美元/盎司", "美元/盎司", "https://www.lbma.org.uk/prices-and-data/lbma-precious-metal-prices"),
        ("XA-16", "XA-COPPER", "LME 铜 Cash", "8920.0美元/吨", "美元/吨", "https://www.lme.com/en/market-data/reports-and-data/lme-official-prices"),
        ("XA-17", "XA-OIL", "WTI 现货", "70.10美元/桶", "美元/桶", "https://www.eia.gov/dnav/pet/hist/rwtcd.htm"),
        ("XA-18", "XA-IRON", "大商所铁矿石结算价", "780.5元/吨", "元/吨", "http://www.dce.com.cn/dce/channel/list/168.html"),
        ("XA-19", "XA-VIX", "Cboe VIX", "15.20点", "点", "https://www.cboe.com/tradable-products/vix/vix-historical-data"),
        ("XA-20", "XA-IGOAS", "美国投资级 OAS", "85bp", "bp", "https://fred.stlouisfed.org/series/BAMLC0A0CM"),
        ("XA-21", "XA-HYOAS", "美国高收益 OAS", "290bp", "bp", "https://fred.stlouisfed.org/series/BAMLH0A0HYM2"),
    ]
    for rid, metric, name, value, unit, url in simple_xa:
        rows.append({
            "id": rid, "economy": "跨资产", "metric": metric, "name": name,
            "period": DAY, "value": value, "unit": unit, "basis": "公开日终收盘",
            "status": "verified", "role": "current", "agency": "Official Source",
            "source_type": "public", "access": "free-anonymous",
            "released": RELEASED, "quoted": None, "retrieved": RETRIEVED,
            "links": [{"label": metric, "href": url}],
            "inputs": [], "extra_attrs": [],
        })
        if metric == "XA-IRON":
            attrs = {"series":"DCE-I-SETTLE", "contract":"i2705", "selection-day":"2026-12-24",
                     "selection-no":"237", "trade-no":"238", "open-interest":"200", "positions":"i2705=200 i2709=180"}
            rows[-1].update(period="2026-12-25", basis="前一交易日持仓最大合约结算价",
                            extra_attrs=[{"name": k, "value": v} for k,v in attrs.items()])
    return rows


def _valid_handoff(task: str, scope: dict, *, extra_rows: list[dict] | None = None, housing_imports: list[dict] | None = None) -> dict:
    rows = _xa_rows() + list(extra_rows or [])
    return {
        "schema_version": "1.0",
        "task_id": task,
        "scope_snapshot": {
            "mode": scope["mode"],
            "asOf": scope["asOf"],
            "purpose": scope.get("purpose"),
            "regions": list(scope.get("regions", [])),
            "metrics": list(scope.get("metrics", [])),
            "critical": list(scope.get("critical", [])),
            "supplements": list(scope.get("supplements", [])),
            "flags": [],
            "confidence": "高",
        },
        "collector": {
            "model": "gpt-6.3-astra",
            "effort": "xhigh",
            "channel": "codex-cli",
            "collected_at": "2026-12-28T17:35:00Z",
        },
        "rows": rows,
        "housing_imports": list(housing_imports or []),
        "disclosures": {
            "missing_summary": "本次覆盖范围内暂无缺失指标行，未因缺项下调置信度。",
            "excluded_metrics": [
                {"metric": "XA-MOVE", "reason": "XA-MOVE 当期公开日表未更新，按公开可得性规则剔除当期项。"}
            ],
            "ois_coverage": None,
            "mpt_notice": None,
            "policy_regime_notes": [],
        },
        "preprocessing": {
            "coverage_notes": ["全部必选跨资产项已核验，XA-MOVE 按规则披露剔除。"],
            "marginal_changes": [
                {
                    "metric": "XA-SLOPE",
                    "row_id": "XA-04",
                    "compare_row_id": None,
                    "latest": "30bp",
                    "prior": None,
                    "change": "+30bp 正常正斜率",
                    "direction": "up",
                    "note": "美债 10Y 高于 2Y 共 30bp。",
                }
            ],
            "spreads_and_divergences": [
                {
                    "name": "美日 10Y 利差维持高位",
                    "row_ids": ["XA-02", "XA-05", "XA-06"],
                    "category": "yield-spread",
                    "summary": "美债 10Y 4.50% 与日债 10Y 1.10% 形成 340bp 利差。",
                }
            ],
            "chart_candidates": [
                {
                    "id": "rates-snapshot",
                    "suggested_kind": "bar",
                    "title_hint": "美债与日债关键期限收益率对照",
                    "axis": "category",
                    "unit": "%",
                    "series": [{"name": "10Y/2Y", "row_ids": ["XA-01", "XA-02", "XA-05"]}],
                    "note": "截面对比。",
                }
            ],
            "data_risks": [],
            "public_research": [
                {
                    "title": "Global Financial Stability Overview",
                    "institution": "BIS",
                    "published_date": "2026-12-15",
                    "url": "https://www.bis.org/publ/qtrpdf/r_qt2612.htm",
                    "topic": "美债期限溢价与套息交易",
                    "key_viewpoint": "长端美债收益率上行主要由期限溢价而非短端预期驱动。",
                    "debate_or_framework": "用于对照市场对中性利率重估与财政供给冲击的分歧。",
                }
            ],
        },
    }


def _deliver(target, data):
    """Emulate the two files plus tiny receipt produced by a delegated model."""
    import collection_delivery
    work = target.parent.parent.parent
    manifest = codex_collect._read_manifest(work / "codex-handoff/manifest.json")
    receipt = collection_delivery.seal(work, target.parent.name, manifest, data, {})
    target.write_text(json.dumps(receipt))


def _make_stub(directory: Path, name: str, script_body: str) -> Path:
    path = directory / name
    help_stub = """import sys
if "--help" in sys.argv:
    print("--web-search --effort --output-schema --json --output-last-message --approve-for-me --subagents --approvals-reviewer")
    raise SystemExit(0)
"""
    loader = f"sys.path[:0] = [{str(SCRIPTS)!r}, {str(ROOT / 'tests')!r}]\nfrom test_codex_collect import _deliver\n"
    path.write_text("#!/usr/bin/env python3\n" + help_stub + loader + script_body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class CodexCollectTests(unittest.TestCase):
    def test_schema_is_openai_strict_structured_output_compatible(self):
        schema = json.loads(codex_collect.SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema.get("type"), "object")

        def walk(node, path="root"):
            if not isinstance(node, dict):
                return
            if node.get("type") == "object":
                self.assertIs(node.get("additionalProperties"), False, f"{path} must set additionalProperties=false")
                props = node.get("properties", {})
                req = node.get("required", [])
                self.assertEqual(set(req), set(props.keys()), f"{path} required must match all properties")
                for k, v in props.items():
                    walk(v, f"{path}.{k}")
            if "items" in node:
                walk(node["items"], f"{path}[]")

        walk(schema)

    def test_detect_priority_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            explicit = _make_stub(td, "codex-explicit", "import sys\nprint('codex-cli 0.180.0-explicit')\n")
            bundled = _make_stub(td, "codex-bundled", "import sys\nprint('codex-cli 0.180.0-bundled')\n")
            path_dir = td / "bin"
            path_dir.mkdir()
            _make_stub(path_dir, "codex", "import sys\nprint('codex-cli 0.180.0-path')\n")

            res1 = codex_collect.detect_codex(str(explicit), path_env=str(path_dir), bundled_path=bundled)
            self.assertTrue(res1["found"])
            self.assertEqual(res1["source"], "explicit")

            res2 = codex_collect.detect_codex(None, path_env=str(path_dir), bundled_path=bundled)
            self.assertTrue(res2["found"])
            self.assertEqual(res2["source"], "path")

            res3 = codex_collect.detect_codex(None, path_env="", bundled_path=bundled)
            self.assertTrue(res3["found"])
            self.assertEqual(res3["source"], "chatgpt-desktop-bundled")

            res4 = codex_collect.detect_codex(None, path_env="", bundled_path=td / "nonexistent")
            self.assertFalse(res4["found"])

    def test_prepare_verifies_freeze_lock_and_cn_regime(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            scope_after = {"mode": "region", "regions": ["CN"], "asOf": "2026-12-28 18:00 UTC+8"}
            lock = report_record.freeze("T1", "中国宏观分析", scope_after)
            with self.assertRaises(ValueError):
                codex_collect.prepare_handoff(
                    task="T1", question="中国宏观分析", scope=scope_after, lock="0" * 64, work_dir=work
                )
            manifest = codex_collect.prepare_handoff(
                task="T1", question="中国宏观分析", scope=scope_after, lock=lock, work_dir=work
            )
            self.assertEqual(manifest["inactive_cn_policy"], "CN-REPO7")
            self.assertIn("CN-ON", manifest["expected_metrics"])
            self.assertNotIn("CN-REPO7", manifest["expected_metrics"])
            self.assertTrue((work / "codex-handoff" / "prompt-cli.md").is_file())
            self.assertTrue((work / "codex-handoff" / "prompt-desktop.md").is_file())

            scope_before = {"mode": "region", "regions": ["CN"], "asOf": "2026-10-15 18:00 UTC+8"}
            codes_b, inactive_b, _ = codex_collect.expected_metrics(scope_before)
            self.assertEqual(inactive_b, "CN-ON")
            self.assertIn("CN-REPO7", codes_b)
            self.assertNotIn("CN-ON", codes_b)

    def test_run_happy_path_with_mock_codex(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            scope = {"mode": "topic", "metrics": ["XA-US2", "XA-US10", "XA-SLOPE"], "asOf": AS_OF}
            lock = report_record.freeze("T-HAPPY", "美债曲线分析", scope)
            payload = _valid_handoff("T-HAPPY", scope)
            payload_file = work / "fixture.json"
            payload_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            args_log = work / "args.json"

            stub = _make_stub(
                work,
                "mock-codex",
                f"""import json, sys
from pathlib import Path
if "--version" in sys.argv:
    print("codex-cli 0.180.0-mock")
    raise SystemExit(0)
Path({str(args_log)!r}).write_text(json.dumps(sys.argv[1:]), encoding="utf-8")
out_idx = sys.argv.index("-o") + 1
_deliver(Path(sys.argv[out_idx]),json.loads(Path({str(payload_file)!r}).read_text(encoding="utf-8")))
print(json.dumps({{"type": "thread.started", "thread_id": "thr-12345"}}))
""",
            )
            rc = codex_collect.main([
                "run", "--task", "T-HAPPY", "--question", "美债曲线分析",
                "--scope", json.dumps(scope), "--lock", lock,
                "--work-dir", str(work), "--codex-bin", str(stub),
            ])
            self.assertEqual(rc, 0)
            captured = json.loads(args_log.read_text(encoding="utf-8"))
            self.assertEqual(captured[0], "exec")
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", captured)
            for flag in ("-m", "gpt-6.3-astra", "--effort", "xhigh", "--web-search", "live",
                         "--subagents", "--approve-for-me", "sandbox_workspace_write.network_access=true",
                         "--skip-git-repo-check", "--output-schema", "--json", "-o"):
                self.assertIn(flag, captured)
            session = json.loads((work / "codex-handoff" / "session.json").read_text(encoding="utf-8"))
            self.assertEqual(session["thread_id"], "thr-12345")
            info = json.loads((work/"codex-handoff"/"validation-summary.json").read_bytes())
            self.assertEqual(info["cli"],dict(binary=str(stub),version="codex-cli 0.180.0-mock",source="explicit"))
            self.assertEqual(info["cli"],session["cli"])
            self.assertEqual(session["status"], "completed")
            self.assertTrue((work / "codex-handoff" / "audit-rows.html").is_file())
            self.assertTrue((work / "codex-handoff" / "audit-disclosures.html").is_file())
            prep_md = (work / "codex-handoff" / "preprocessing.md").read_text(encoding="utf-8")
            self.assertIn("美日 10Y 利差维持高位", prep_md)

    def test_run_transient_failure_resumes_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            scope = {"mode": "topic", "metrics": ["XA-SLOPE"], "asOf": AS_OF}
            lock = report_record.freeze("T-RETRY", "重试测试", scope)
            payload = _valid_handoff("T-RETRY", scope)
            payload_file = work / "fixture.json"
            payload_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            calls_log = work / "calls.jsonl"

            stub = _make_stub(
                work,
                "mock-codex",
                f"""import json, sys
from pathlib import Path
if "--version" in sys.argv:
    print("codex-cli 0.180.0-mock")
    raise SystemExit(0)
log = Path({str(calls_log)!r})
with log.open("a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if "resume" not in sys.argv:
    print(json.dumps({{"type": "thread.started", "thread_id": "thr-transient"}}))
    print("temporary network reset", file=sys.stderr)
    raise SystemExit(1)
out_idx = sys.argv.index("-o") + 1
_deliver(Path(sys.argv[out_idx]),json.loads(Path({str(payload_file)!r}).read_text(encoding="utf-8")))
print(json.dumps({{"type": "turn.completed"}}))
""",
            )
            rc = codex_collect.main([
                "run", "--task", "T-RETRY", "--question", "重试测试",
                "--scope", json.dumps(scope), "--lock", lock,
                "--work-dir", str(work), "--codex-bin", str(stub),
            ])
            self.assertEqual(rc, 0)
            calls = [json.loads(line) for line in calls_log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(calls), 2)
            resume = calls[1].index("resume")
            self.assertEqual(calls[1][resume + 1], "thr-transient")
            self.assertIn("--approve-for-me", calls[1][:resume])
            self.assertNotIn("--subagents", calls[1])
            self.assertNotIn("--approvals-reviewer", calls[1])
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", calls[1])
            self.assertNotIn("-C", calls[1])

    def test_run_validation_failure_auto_repairs_via_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            scope = {"mode": "topic", "metrics": ["XA-SLOPE"], "asOf": AS_OF}
            lock = report_record.freeze("T-FIX", "校验修复测试", scope)
            bad = _valid_handoff("T-FIX", scope)
            bad["rows"][3]["value"] = "99bp"  # wrong XA-SLOPE (should be 30bp)
            good = _valid_handoff("T-FIX", scope)
            bad_file = work / "bad.json"
            good_file = work / "good.json"
            bad_file.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
            good_file.write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
            prompts_log = work / "prompts.txt"

            stub = _make_stub(
                work,
                "mock-codex",
                f"""import json, sys
from pathlib import Path
if "--version" in sys.argv:
    print("codex-cli 0.180.0-mock")
    raise SystemExit(0)
stdin_text = sys.stdin.read()
out_idx = sys.argv.index("-o") + 1
if "resume" not in sys.argv:
    _deliver(Path(sys.argv[out_idx]),json.loads(Path({str(bad_file)!r}).read_text(encoding="utf-8")))
    print(json.dumps({{"type": "thread.started", "thread_id": "thr-repair"}}))
else:
    Path({str(prompts_log)!r}).write_text(stdin_text, encoding="utf-8")
    _deliver(Path(sys.argv[out_idx]),json.loads(Path({str(good_file)!r}).read_text(encoding="utf-8")))
    print(json.dumps({{"type": "turn.completed"}}))
""",
            )
            rc = codex_collect.main([
                "run", "--task", "T-FIX", "--question", "校验修复测试",
                "--scope", json.dumps(scope), "--lock", lock,
                "--work-dir", str(work), "--codex-bin", str(stub),
            ])
            self.assertEqual(rc, 0)
            self.assertIn("[FAIL]", prompts_log.read_text(encoding="utf-8"))

    def test_run_fatal_auth_exits_3_without_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            scope = {"mode": "topic", "metrics": ["XA-SLOPE"], "asOf": AS_OF}
            lock = report_record.freeze("T-AUTH", "鉴权失败测试", scope)
            calls_log = work / "calls.txt"

            stub = _make_stub(
                work,
                "mock-codex",
                f"""import json, sys
from pathlib import Path
if "--version" in sys.argv:
    print("codex-cli 0.180.0-mock")
    raise SystemExit(0)
with Path({str(calls_log)!r}).open("a", encoding="utf-8") as f:
    f.write("call\\n")
print(json.dumps({{"type": "thread.started", "thread_id": "thr-auth"}}))
print("Error: authentication failed / login required", file=sys.stderr)
raise SystemExit(1)
""",
            )
            rc = codex_collect.main([
                "run", "--task", "T-AUTH", "--question", "鉴权失败测试",
                "--scope", json.dumps(scope), "--lock", lock,
                "--work-dir", str(work), "--codex-bin", str(stub),
            ])
            self.assertEqual(rc, codex_collect.EXIT_DESKTOP_HANDOFF)
            self.assertEqual(len(calls_log.read_text(encoding="utf-8").splitlines()), 1)
            self.assertTrue((work / "codex-handoff" / "prompt-desktop.md").is_file())

    def test_supplement_resumes_existing_session_and_fallback_without_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            scope = {"mode": "topic", "metrics": ["XA-SLOPE"], "asOf": AS_OF}
            lock = report_record.freeze("T-SUP", "补采测试", scope)
            codex_collect.prepare_handoff(
                task="T-SUP", question="补采测试", scope=scope, lock=lock, work_dir=work
            )
            payload = _valid_handoff("T-SUP", scope)
            payload_file = work / "fixture.json"
            payload_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            manifest = json.loads((work / "codex-handoff" / "manifest.json").read_text())
            valid, errors, _ = codex_collect.validate_and_render(
                payload, manifest, work, session={"thread_id": "thr-existing", "approval": "approve-for-me"})
            self.assertTrue(valid, errors)
            payload["rows"].append(dict(payload["rows"][1], id="Y-H", role="history", period="2026-12-23"))
            payload_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            calls_log = work / "sup-calls.jsonl"
            stub = _make_stub(
                work,
                "mock-codex",
                f"""import json, sys
from pathlib import Path
if "--version" in sys.argv:
    print("codex-cli 0.180.0-mock")
    raise SystemExit(0)
with Path({str(calls_log)!r}).open("a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
out_idx = sys.argv.index("-o") + 1
_deliver(Path(sys.argv[out_idx]),json.loads(Path({str(payload_file)!r}).read_text(encoding="utf-8")))
print(json.dumps({{"type": "turn.completed"}}))
""",
            )
            rc = codex_collect.main([
                "supplement", "--work-dir", str(work),
                "--instructions", "补采美债 10Y 历史修订",
                "--codex-bin", str(stub),
            ])
            self.assertEqual(rc, 0)
            calls = [json.loads(line) for line in calls_log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(calls[0][calls[0].index("resume") + 1], "thr-existing")

            # Without session_id -> falls back to incremental exec
            (work / "codex-handoff" / "session.json").unlink()
            payload["collector"]["collected_at"] = "2026-12-28T17:45:00Z"
            payload_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            rc2 = codex_collect.main([
                "supplement", "--work-dir", str(work),
                "--instructions", "无会话增量补采",
                "--codex-bin", str(stub),
            ])
            self.assertEqual(rc2, 0)
            calls = [json.loads(line) for line in calls_log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(calls[1][0], "exec")
            self.assertNotIn("resume", calls[1])

    def test_import_desktop_strips_fences_and_validates(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            scope = {"mode": "topic", "metrics": ["XA-SLOPE"], "asOf": AS_OF}
            lock = report_record.freeze("T-DESK", "桌面回导测试", scope)
            codex_collect.prepare_handoff(
                task="T-DESK", question="桌面回导测试", scope=scope, lock=lock, work_dir=work
            )
            payload = _valid_handoff("T-DESK", scope)
            payload["collector"]["channel"] = "chatgpt-desktop"
            fenced = work / "desktop_reply.txt"
            fenced.write_text("```json\n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n```\n", encoding="utf-8")
            rc = codex_collect.main(["import-desktop", "--work-dir", str(work), "--input", str(fenced)])
            self.assertEqual(rc, 0)
            imported = json.loads((work / "codex-handoff" / "handoff.json").read_text(encoding="utf-8"))
            self.assertEqual(imported["collector"]["channel"], "chatgpt-desktop")
            self.assertTrue((work / "codex-handoff" / "audit-rows.html").is_file())

    def test_validation_rejects_privacy_leaks_bad_attrs_and_broken_chart_refs(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            scope = {"mode": "topic", "metrics": ["XA-SLOPE"], "asOf": AS_OF}
            lock = report_record.freeze("T-VAL", "校验拦截测试", scope)
            manifest = codex_collect.prepare_handoff(
                task="T-VAL", question="校验拦截测试", scope=scope, lock=lock, work_dir=work
            )

            # 1. Local path leak
            p1 = _valid_handoff("T-VAL", scope)
            p1["rows"][0]["basis"] = "读取自 /Users/cattom/secret.csv"
            ok, errs, _ = codex_collect.validate_and_render(p1, manifest, work, write_outputs=False)
            self.assertFalse(ok)
            self.assertTrue(any("Privacy" in e for e in errs))

            # 2. Unknown extra_attrs name
            p2 = _valid_handoff("T-VAL", scope)
            p2["rows"][0]["extra_attrs"] = [{"name": "evil-attr", "value": "1"}]
            ok, errs, _ = codex_collect.validate_and_render(p2, manifest, work, write_outputs=False)
            self.assertFalse(ok)
            self.assertTrue(any("disallowed extra_attrs" in e for e in errs))

            # 3. Broken chart_candidates row_id
            p3 = _valid_handoff("T-VAL", scope)
            p3["preprocessing"]["chart_candidates"][0]["series"][0]["row_ids"].append("NO-SUCH-ROW")
            ok, errs, _ = codex_collect.validate_and_render(p3, manifest, work, write_outputs=False)
            self.assertFalse(ok)
            self.assertTrue(any("unknown row_id" in e for e in errs))

            # 4. Future released timestamp > asOf
            p4 = _valid_handoff("T-VAL", scope)
            p4["rows"][0]["released"] = "2026-12-29 12:00 UTC+8"
            ok, errs, _ = codex_collect.validate_and_render(p4, manifest, work, write_outputs=False)
            self.assertFalse(ok)

    def test_housing_imports_expands_70_city_rows_and_blocks_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            scope = {"mode": "topic", "metrics": ["CN-NEW"], "asOf": AS_OF}
            lock = report_record.freeze("T-HOUSE", "70城房价测试", scope)
            manifest = codex_collect.prepare_handoff(
                task="T-HOUSE", question="70城房价测试", scope=scope, lock=lock, work_dir=work
            )
            month = "2026-11"
            inputs = {
                d: {
                    "metric": "CN-NEW",
                    "period": month,
                    "comparison": d,
                    "inputs": [
                        {
                            "city": city, "period": month,
                            "value": "99.9" if d == "mom" else "101.4",
                            "unit": "指数", "vintage": "nbs-2026-12",
                            "series": "NEW-" + d.upper(),
                        }
                        for city in cn_calculate.CITIES
                    ],
                }
                for d in ("mom", "yoy")
            }
            housing_json = work / "evidence" / "cn_new.json"
            housing_json.write_text(json.dumps({
                "metric": "CN-NEW",
                "period": month,
                "needs_web_check": False,
                "errors": [],
                "sources": [{
                    "calculator_inputs": inputs,
                    "published": "2026-12-15 09:30 UTC+8",
                    "retrieved": "2026-12-28 17:00 UTC+8",
                    "url": "https://www.stats.gov.cn/sj/zxfb/202612/t20261215_1966077.html",
                }],
            }, ensure_ascii=False), encoding="utf-8")

            payload = _valid_handoff("T-HOUSE", scope, housing_imports=[{
                "file": "evidence/cn_new.json",
                "status": "verified",
                "history": False,
                "released": None,
            }])
            ok, errs, summary = codex_collect.validate_and_render(payload, manifest, work, write_outputs=True)
            self.assertTrue(ok, f"expected valid housing import, got: {errs}")
            # 21 XA rows + 142 CN-NEW rows (70 mom + 1 mom avg + 70 yoy + 1 yoy avg)
            self.assertEqual(summary["row_count"], 21 + 142)

            # Path traversal rejected
            bad = _valid_handoff("T-HOUSE", scope, housing_imports=[{
                "file": "../../etc/passwd",
                "status": "verified",
                "history": False,
                "released": None,
            }])
            ok2, errs2, _ = codex_collect.validate_and_render(bad, manifest, work, write_outputs=False)
            self.assertFalse(ok2)
            self.assertTrue(any("escapes work_dir" in e for e in errs2))


if __name__ == "__main__":
    unittest.main()
