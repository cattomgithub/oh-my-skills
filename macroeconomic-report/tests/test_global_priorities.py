"""Research notes and cross-period comparisons must not change the audit ledger."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import codex_collect, gl_liquidity as g, gl_sources, global_rules as rules
from scripts import handoff_desktop, validate_report, xa_sources
from test_gl_liquidity import assets, packet, request
from test_handoff_desktop import manifest
from test_xa_sources import read


class ResearchPriorityTests(unittest.TestCase):
    def test_groups_catalogues_and_handoffs(self):
        self.assertEqual(set(rules.LOW_PRIORITY),
                         {"GL-INDIA", "GL-KR10", "GL-CBASSETS", "GL-MONEY", "XA-NASDAQ", "XA-SILVER"})
        self.assertEqual(set(rules.TOPIC_PRIORITY), {"GL-BDI", "GL-SCFI", "XA-IRON"})
        catalogue = gl_sources.catalog() | xa_sources.catalog()
        self.assertEqual(len(catalogue), 34)
        self.assertEqual({k: v["research"] for k, v in catalogue.items() if "research" in v}, rules.CONTEXT)
        with patch("sys.argv", ["validate_report.py", "--catalog"]), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(validate_report.main(), 0)
        self.assertEqual(out.getvalue().count("〔全球研报 · 常规降权"), 6)
        self.assertEqual(out.getvalue().count("〔全球研报 · 专题优先"), 3)
        task = manifest(*[m for m in catalogue if m.startswith("GL-")])
        task.update(lock="test", relevant_refs=[])
        self.assertTrue(catalogue.keys() <= set(task["expected_metrics"]))
        for prompt in (handoff_desktop.build_prompt(task), codex_collect._build_cli_prompt(task, Path("."))):
            for term in (*rules.CONTEXT.values(), "新闻稿 PDF", "固定汇率", "中美欧公告", "前月末汇率"):
                self.assertIn(term, prompt)
        scoped = handoff_desktop.global_priorities({"GL-INDIA"})
        self.assertIn("GL-INDIA", scoped)
        self.assertNotIn("GL-SCFI", scoped)
        cli = codex_collect._build_cli_prompt(task, Path("."))
        self.assertIn("--pmi-dir", cli)
        self.assertIn("--pmi-pdf", cli)
        task["scope"]["purpose"] = "general"
        self.assertNotIn("--pmi-dir", codex_collect._build_cli_prompt(task, Path(".")))

    def test_relative_return_common_dates_and_original_ids(self):
        end = datetime.fromisoformat("2025-05-19").date()
        files = {}
        for m, values in (("XA-SP500", "2025-05-15,100\n2025-05-16,105\n"),
                          ("XA-NASDAQ", "2025-05-15,200\n2025-05-16,220\n2025-05-19,230\n")):
            url, _ = xa_sources.fred_url(m, end, 3)
            files[url] = f"DATE,{rules.FRED[m]}\n{values}".encode()
        result = read(["XA-NASDAQ", "XA-SP500"], files, n=3)
        self.assertEqual(set(result["research"]), {"XA-NASDAQ"})
        comparison = result["comparisons"]["XA-NASDAQ"]
        self.assertEqual((comparison["start"], comparison["end"]), ("2025-05-15", "2025-05-16"))
        self.assertEqual(comparison["excess_pp"], "5.0000")
        self.assertFalse(comparison["end_is_current"])
        self.assertTrue(comparison["needs_release_check"])
        self.assertTrue(set(comparison["row_ids"]) <= {r["id"] for r in result["rows"]})
        self.assertFalse(rules.market_comparisons([r for r in result["rows"] if r["period"] != "2025-05-15"]))
        self.assertFalse(read(["XA-NASDAQ", "XA-SP500"], {}, n=3, purpose="general")["comparisons"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            read(["XA-NASDAQ", "XA-SP500"], files, n=3, purpose="general")

    def test_precious_metal_returns_and_series_identity(self):
        rows = []
        for m, vals in (("XA-GOLD", ["100","99"]), ("XA-SILVER", ["10","10.1"])):
            series, unit = rules.XA_SERIES[m]
            for p, v in zip(("2026-01-05","2026-01-06"), vals):
                rows.append(dict(id=m+p, metric=m, period=p, series=series, unit=unit, value=v, role="history"))
        item = rules.market_comparisons(rows)["XA-SILVER"]
        self.assertEqual((item["benchmark"], item["excess_pp"]), ("XA-GOLD", "2.0000"))
        rows[0]["series"] = "AM"
        self.assertFalse(rules.market_comparisons(rows))


class LiquidityChangeTests(unittest.TestCase):
    def test_actual_and_fixed_fx_decomposition(self):
        reader = g.Reader(SimpleNamespace(as_of=datetime.fromisoformat("2026-02-28T10:00Z"), periods=2))
        for month, values in (("2025-12", [10, 70, 8, 1000, 7, "0.8", 100]),
                              ("2026-01", [10, 77, 8, 1000, 11, "0.8", 100])):
            for s, v in zip(g.BASKETS[g.MONEY], values):
                reader.parts[s][month] = g.component(s, month, v, "test", retrieved="2026-02-28T10:00Z")
        reader.publish(g.MONEY)
        data = reader.comparisons[g.MONEY]
        self.assertEqual((data["change_pct"], data["fixed_fx_change_pct"], data["fx_pp"]),
                         ("-7.5000", "2.5000", "-10.0000"))
        self.assertEqual(data["contributions_pp"]["CN-M2"], "2.5000")
        self.assertEqual(data["local_change_pct"]["CN-M2"], "10.0000")
        self.assertEqual(len(data["row_ids"]), 14)
        self.assertTrue(data["needs_release_check"])
        self.assertEqual(len(reader.rows), 16)
        self.assertEqual(reader.rows[-1]["value"], "37.00")
        json.dumps(data)

    def test_assets_prior_period_gap_and_missing_component(self):
        first = assets("2025-08")
        second = assets("2025-09")
        second[0][7] += 100
        result = request({g.CBTA: packet(first + second + assets("2025-10", {"CN"}))}, n=2)
        change = result["comparisons"][g.ASSETS]
        self.assertEqual(change["change_pct"], "2.4969")
        self.assertEqual(change["contributions_pp"]["US-CB"], "2.4969")
        self.assertNotIn("fx_pp", change)
        self.assertEqual(result["coverage"][g.ASSETS]["missing_inputs"], {"2025-10":["CN-CB"]})
        self.assertEqual(result["coverage"][g.ASSETS]["latest_common"], "2025-09")
        self.assertFalse(request({g.CBTA: packet(assets("2025-07")+second)}, n=3)["comparisons"])
        self.assertFalse(request({g.CBTA: packet(first+second)}, n=1)["comparisons"])

    def test_checked_file_times_do_not_relabel_other_editions_or_cross_cutoff(self):
        raw = packet(assets("2025-09"))
        digest = sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            path, info = Path(tmp)/"table", Path(tmp)/"times.csv"
            path.write_bytes(raw)
            def run(stamp, sha=digest):
                info.write_text(f"source,sha256,released\n{g.CBTA},{sha},{stamp}\n")
                args = gl_sources.arguments(["--offline", "--metrics", g.ASSETS, "--file", g.CBTA,
                                             str(path), "--liquidity-times", str(info), "--periods", "1",
                                             "--as-of", "2025-11-20T10:00Z"])
                return gl_sources.Reader(args).collect()
            result = run("2025-11-20T10:00Z")
            self.assertEqual(result["rows"][-1]["released"], "2025-11-20T10:00:00+00:00")
            self.assertEqual(result["liquidity_coverage"][g.ASSETS]["latest_common"], "2025-09")
            self.assertEqual(result["research"], {g.ASSETS:rules.CONTEXT[g.ASSETS]})
            self.assertFalse(run("2025-11-20T10:01Z")["rows"])
            self.assertFalse(run("2025-09-01T10:00Z")["rows"])
            self.assertFalse(run("2025-11-20T10:00Z", "f"*64)["rows"])
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                run("2025-11-20T10:00")
            with self.assertRaises(ValueError):
                g.edition_times(info, [g.MONEY])
