"""Offline cross-asset integration, including frozen tasks, source boundaries and exact inputs."""
import contextlib
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from report_samples import scope
from scripts import codex_collect, global_rules, jp_sources as jp, report_record, validate_report
from scripts import xa_sources as xa, xa_tables as t


CUTOFF = "2025-05-20T11:30:00+09:00"
T = jp.TREASURY + "2025"
BONDS = b"""<feed>
<properties><NEW_DATE>2025-05-15</NEW_DATE><BC_10YEAR>4.10</BC_10YEAR><BC_2YEAR>3.80</BC_2YEAR></properties>
<properties><NEW_DATE>2025-05-16</NEW_DATE><BC_10YEAR>4.11</BC_10YEAR></properties>
<properties><NEW_DATE>2025-05-19</NEW_DATE><BC_10YEAR>4.31</BC_10YEAR><BC_2YEAR>3.81</BC_2YEAR></properties>
<properties><NEW_DATE>2025-05-20</NEW_DATE><BC_10YEAR>7.10</BC_10YEAR></properties>
</feed>"""
JGB = b"Interest Rate,,(Unit : %)\nDate,10Y,30Y\n2025/5/15,-0.1,2.4\n2025/5/16,0.8,2.5\n"
ECB = b"""<Cube><Cube time="2025-05-19"><Cube currency="USD" rate="1.1"/>
<Cube currency="JPY" rate="165"/></Cube></Cube>"""


def read(metrics, files, n=1, purpose="personal-education", end=CUTOFF):
    with tempfile.TemporaryDirectory() as tmp:
        cli = ["--offline", "--metrics", *metrics, "--as-of", end, "--purpose", purpose, "--periods", str(n)]
        for i, (url, raw) in enumerate(files.items()):
            path = Path(tmp)/str(i)
            path.write_bytes(raw)
            cli += ["--file", url, str(path)]
        with patch.object(xa.policy_data, "fetch", side_effect=AssertionError("network in offline mode")):
            result = xa.Reader(xa.arguments(cli)).collect()
        assert tmp not in json.dumps(result, ensure_ascii=False, allow_nan=False)
        return result


class CrossAssetTests(unittest.TestCase):
    def test_manifest_and_scope(self):
        codes = {m for m in validate_report.read_catalogue() if m.startswith("XA-")}
        self.assertEqual(set(xa.catalog()), codes)
        self.assertEqual(len(codes), 22)
        with tempfile.TemporaryDirectory() as tmp:
            plan = dict(scope(), metrics=["GL-PMI"], purpose="personal-education", critical=[])
            lock = report_record.freeze("World", "全球制造业", plan)
            codex_collect.prepare_handoff(task="World", question="全球制造业", scope=plan,
                                         lock=lock, work_dir=Path(tmp))
            handoff = Path(tmp)/"codex-handoff"
            manifest = ["--manifest", str(handoff/"manifest.json")]
            args = xa.arguments(manifest)
            self.assertEqual(set(args.metrics), codes)
            self.assertEqual(args.purpose, plan["purpose"])
            self.assertEqual(args.as_of, validate_report.timestamp(plan["asOf"]))
            for more in (["--purpose","general"], ["--as-of",CUTOFF], ["--metrics","GL-BDI"]):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    xa.arguments(manifest+more)
            prompt = (handoff/"prompt-cli.md").read_text()
            for term in ("xa_sources.py","gl_sources.py","global-research.md","XA-IRON 查大商所日行情"):
                self.assertIn(term, prompt)
            desktop = (handoff/"prompt-desktop.md").read_text()
            for term in ("JPM-GLOBAL-MFG", "LBMA-GOLD-PM-USD", "XA-IRON 查大商所日行情"):
                self.assertIn(term, desktop)
            self.assertNotIn(tmp, desktop)

    def test_authorization_gate_before_fetch(self):
        args = xa.arguments(["--metrics", *sorted(xa.GRANTS)])
        with patch.object(xa.policy_data, "fetch") as get, patch.object(xa.xa_markets, "collect") as markets:
            result = xa.Reader(args).collect()
        get.assert_not_called()
        markets.assert_not_called()
        self.assertEqual(result["missing"], sorted(args.metrics))
        self.assertEqual(result["deferred"], {})
        self.assertFalse(result["browser_tasks"])
        self.assertEqual(len(xa.GRANTS), 12)

    def test_common_dates_and_dependencies(self):
        result = read(["XA-SLOPE", "XA-US10", "XA-SPREAD"], {T:BONDS, jp.ROUTES["yields"]:JGB})
        self.assertFalse(result["missing"])
        current = {r["metric"]:r for r in result["rows"] if r["role"]=="current"}
        self.assertEqual(current["XA-US10"]["period"], "2025-05-19")
        self.assertEqual(current["XA-SLOPE"]["value"], "50.00")
        self.assertEqual(current["XA-SPREAD"]["value"], "331.00")
        self.assertIn("XA-SPREAD",result["issues"])
        rows = {r["id"]:r for r in result["rows"]}
        for m,pair in xa.PAIRS.items():
            r = current[m]
            self.assertEqual([rows[k]["metric"] for k in r["inputs"]],list(pair))
            self.assertTrue(all(rows[k]["period"]==r["period"] for k in r["inputs"]))
        self.assertTrue(all(r["period"] != "2025-05-20" for r in rows.values()))
        disjoint = read(["XA-SPREAD"],{T:BONDS, jp.ROUTES["yields"]:JGB.replace(b"/15",b"/12").replace(b"/16",b"/13")})
        self.assertEqual(disjoint["missing"], ["XA-SPREAD"])

    def test_real_yield_must_not_use_nominal(self):
        url = xa.REAL+"2025"
        self.assertTrue(read(["XA-TIPS"], {url:BONDS})["missing"])
        r, = read(["XA-TIPS"], {url:BONDS.replace(b"BC_10YEAR",b"TC_10YEAR")})["rows"]
        self.assertEqual(r["series"], "TIPS10")
        self.assertNotIn("released",r)

    def test_conflict_does_not_promote_an_older_close(self):
        url, _ = xa.fred_url("XA-SP500",date(2025,5,19),2)
        data = b"observation_date,SP500\n2025-05-16,100\n2025-05-19,101\n2025-05-19,103\n"
        result = read(["XA-SP500"], {url:data}, 2)
        self.assertEqual(result["missing"], ["XA-SP500"])
        self.assertEqual(result["rows"][0]["role"], "history")
        self.assertIn("XA-SP500/2025-05-19",result["issues"])

    def test_currency_components_have_distinct_ids_and_same_date(self):
        result = read(["XA-USDJPY","XA-EURUSD"], {jp.ECB:ECB})
        rows = {r["id"]:r for r in result["rows"]}
        self.assertEqual(len(rows),4)
        cross, = [r for r in rows.values() if r["series"]=="ECB-CROSS"]
        self.assertEqual(cross["value"],"150")
        self.assertEqual([rows[k]["series"] for k in cross["inputs"]],["EURJPY","EURUSD"])
        self.assertTrue(all(rows[k]["role"]=="input" for k in cross["inputs"]))
        self.assertTrue(read(["XA-EURUSD"], {jp.ECB:ECB.replace(b"JPY",b"USD")})["missing"])

    def test_oas_window_clipped_before_request_and_after_parse(self):
        end = date(2024,2,29)
        for metric in sorted(xa.audit.OAS):
            url, first = xa.fred_url(metric, end, 1200)
            self.assertEqual(first,date(2021,3,1))
            self.assertIn("cosd=2021-03-01&coed=2024-02-29",url)
            raw = ("observation_date,"+global_rules.FRED[metric]+"\n2021-02-28,6.3\n2021-03-01,1.23\n"
                   "2024-02-28,.\n2024-02-29,0.95\n2024-03-01,9.9\n").encode()
            result = read([metric], {url:raw},1200,end="2024-02-29T23:00-05:00")
            self.assertEqual([r["value"] for r in result["rows"]],["123.00","95.00"])
            self.assertTrue(all(r["unit"]=="bp" and r["access"]=="personal-authorized"
                                and r["source_type"]=="secondary" for r in result["rows"]))
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                read([metric], {url.replace("2021-03-01","2010-01-01"):raw},1200,end="2024-02-29T23:00-05:00")

    def test_named_prices_negative_oil_and_week_alignment(self):
        raw = b"""<title>Cushing, OK WTI Spot Price FOB (Dollars per Barrel)</title>
        <table><tr><td>Week Of</td><td>Mon</td><td>Tue</td><td>Wed</td><td>Thu</td><td>Fri</td></tr>
        <tr><td>2020 Apr-20 to Apr-24</td><td>-37.63</td><td></td><td>11</td><td></td><td></td></tr>
        <tr><td>2020 Dec-28 to Jan- 1</td><td></td><td></td><td>51</td><td></td><td></td></tr></table>"""
        self.assertEqual([(r["period"],r["value"]) for r in t.oil(raw)],
                         [("2020-04-20","-37.63"),("2020-04-22","11"),("2020-12-30","51")])
        for bad in (raw.replace(b"Cushing",b"Brent"),raw.replace(b"Apr-24",b"Apr-23")):
            with self.assertRaises(ValueError):
                list(t.oil(bad))

    def test_official_vix_fallback_and_series_identity(self):
        csv = b"DATE,OPEN,HIGH,LOW,CLOSE\n05/19/2025,10,11,9,10.80\n"
        r, = read(["XA-VIX"],{xa.CBOE:csv})["rows"]
        self.assertEqual((r["source_type"], r["value"]),("public","10.80"))
        url = xa.fred_url("XA-VIX",date(2025,5,19),1)[0]
        raw = b"observation_date,VIXCLS\n2025-05-19,10.8\n"
        r, = read(["XA-VIX"],{url:raw,xa.CBOE:csv.replace(b"10.80",b"12.00")})["rows"]
        self.assertEqual(r["source_type"],"secondary")
        self.assertTrue(read(["XA-VIX"],{url:raw.replace(b"VIXCLS",b"SP500")})["missing"])
