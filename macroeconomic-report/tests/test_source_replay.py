"""Synthetic sources for the delegated capture, evidence and offline replay commands."""

import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_cn_markets as china
import test_gl_pmi as pmi
import test_xa_markets as market
from test_eu_sources import release
from test_xa_iron import DATA
from test_xa_sources import ECB, read

from scripts import cn_tma, fedwatch, xa_browser, xa_iron
from scripts import codex_collect as cc
from scripts import evidence_store as ev
from scripts import jp_sources as jp
from scripts import source_replay as sr

WATCH = """Meeting Date Contract Expires
27 Jan 2027 ZQF7 29 Jan 2027
Target Rate (bps) Probability(%)
Now * 1 Day 1 Week 1 Month
375-400 0.0% 12.1% 1.5% 8.0%
400-425 (Current) 15.3% 10.5% 1.5% 7.8%
425-450 84.7% 77.4% 97.0% 84.2%
* Data as of 29 Dec 2026 13:16:04 CT"""
BINS = ["375-400bp", "400-425bp", "425-450bp"]
HISTORY = "USD/CNY(HK) Spot Rate\nDate\t06/01/2026\t05/01/2026\nRate\t7.1000\t7.1200"


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.work / "evidence"
        self.path = self.work / "codex-handoff/manifest.json"
        scope = dict(
            mode="topic",
            asOf="2026-12-30T21:15:00+08:00",
            purpose="personal-education",
            metrics=["CN-USDCNH", "US-FEDWATCH", "EU-PMIMFG", "EU-PMISVC", "CN-PRIVSVC", "GL-PMI"],
        )
        lock = cc.report_record.freeze("test-capture", "原件核验", scope)
        self.manifest = cc.prepare_handoff(
            task="test-capture", question="原件核验", scope=scope, lock=lock, work_dir=self.work
        )
        self.enterContext(
            patch.object(sr.xa_sources.policy_data, "fetch", side_effect=AssertionError("network"))
        )
        self.enterContext(
            patch.object(sr.collection_runtime, "isolated_chrome", side_effect=AssertionError("Chrome"))
        )

    def call(self, name, *opts, rc=None):
        out = io.StringIO()
        action = "capture" if opts else "replay"
        args = ["source_replay.py", action, "--manifest", str(self.path), "--name", name, *opts]
        with patch("sys.argv", args), contextlib.redirect_stdout(out):
            status = sr.main()
        data = json.loads(out.getvalue())
        if rc is not None:
            self.assertEqual(rc, status, str(data)[:300])
        else:
            self.assertIn(status, (0, 2), str(data)[:300])
        self.assertEqual(status, data["exit_code"])
        return data

    def test_cme_history_file_replays_but_never_fills_current(self):
        raw = ("Date,375-400,400-425,425-450\n"
               "2026-12-15,0,40,60\n2026-12-16,0,42,58\n")
        (self.root/"history.csv").write_text(raw)
        opts = ["--route","cme-history","--file",fedwatch.PAGE,"history.csv",
                "--meeting","2027-01-27","--scale","percent","--ranges",*BINS,"--periods","2",
                "--retrieved","2026-12-17T12:00:00+08:00"]
        batch = self.call("fedhistory",*opts)
        self.assertEqual(batch["missing"],["US-FEDWATCH"])
        self.assertEqual(len(batch["rows"]),6)
        self.assertTrue(all(r["role"]=="history" and "quoted" not in r for r in batch["rows"]))
        self.assertTrue(self.call("fedhistory")["matched"])
        info,rows = ev.run_record(self.root,self.manifest,"fedhistory",reparse=True)
        self.assertEqual(len(rows),6)
        self.assertTrue(info["matched"])
        self.assertFalse(self.call("latehistory",*opts[:-1],"2026-12-31T12:00:00+08:00",rc=2)["rows"])

    def test_csi_multiple_files_are_retained_and_conflicts_are_excluded(self):
        (self.root/"recent.csv").write_text("series,date,close\n000300,2026-12-30,4050\n")
        (self.root/"earlier.csv").write_text("series,date,close\n000300,2026-12-29,4025\n")
        batch=self.call("csiunion","--route","csi","--file",xa_browser.CSI,"recent.csv",
                        "--csi-history","earlier.csv","--periods","2")
        self.assertEqual(len(batch["rows"]),2)
        self.assertTrue(self.call("csiunion")["matched"])
        (self.root/"earlier.csv").write_text("series,date,close\n000300,2026-12-30,4051\n")
        again=self.call("csidiff","--route","csi","--file",xa_browser.CSI,"recent.csv",
                        "--csi-history","earlier.csv","--periods","2")
        self.assertFalse(again["rows"])

    def test_current_table_needs_endpoints_and_real_stamp(self):
        (self.root / "watch.txt").write_text(WATCH)
        args = ["--route", "cme", "--file", fedwatch.PAGE, "watch.txt"]
        self.call("bad", *args, rc=1)
        self.call("nozero", *args, "--ranges", *BINS[1:], rc=1)
        a = self.call("fed", *args, "--ranges", *BINS)
        b = self.call("fed")
        self.assertTrue(b["matched"])
        self.assertEqual(a["rows"][0]["value"], "0.0")
        self.assertEqual([r["series"] for r in b["rows"]], BINS)
        self.assertEqual(b["rows"][-1]["role"], "current")
        self.assertEqual(a["method"], "file")
        self.assertEqual(self.call("fed", *args, rc=1)["exit_code"], 1)

    def test_live_browser_is_used_once_and_its_result_cannot_be_relabelled(self):
        with patch.object(sr.fedwatch, "read_page", return_value=(WATCH, BINS)) as get:
            a = self.call("watch", "--route", "cme")
            b = self.call("watch")
            self.assertEqual(get.call_count, 1)
        self.assertEqual(a["method"], "browser")
        self.assertTrue(b["matched"])
        self.assertEqual(a["ranges"], BINS)
        replay = self.root / "records/watch/replay.json"
        b["rows"][0]["series"] = "OTHER"
        replay.write_bytes(ev.encode(b))
        with self.assertRaisesRegex(ValueError, "mismatch"):
            ev.run_record(self.root, self.manifest, "watch", reparse=False)

    def test_tma_overlap_conflict_and_unavailable_time(self):
        (self.root / "fix.txt").write_text(HISTORY)
        args = [
            "--route",
            "tma-history",
            "--file",
            cn_tma.HISTORY,
            "fix.txt",
            "--periods",
            "2",
            "--retrieved",
            "2026-01-08T12:00:00+08:00",
        ]
        data = self.call("ok", *args)
        self.assertEqual(len(data["rows"]), 2)
        self.assertEqual(data["rows"][0]["missing"], ["quoted", "published", "released"])
        self.assertTrue(self.call("ok")["matched"])
        (self.root / "other.txt").write_text("USD/CNY(HK) Spot Rate\n06/01/2026 8.1000")
        self.call(
            "mismatch",
            *args,
            "--compare-text",
            "other.txt",
            "--compare-retrieved",
            "2026-01-08T11:00:00+08:00",
            rc=1,
        )

    def test_dce_daily_records_and_position_snapshot(self):
        (self.root / "dce.csv").write_text(DATA)
        result = self.call("iron", "--route", "dce", "--periods", "2", "--file", xa_iron.URL, "dce.csv")
        self.assertEqual([r["contract"] for r in result["rows"]], ["i2506", "i2509"])
        self.assertTrue(self.call("iron")["matched"])
        original = self.root / "records/iron/source-000.bin"
        original.write_text(DATA.replace("685.5", "684.5"))
        with self.assertRaisesRegex(ValueError, "changed"):
            ev.run_record(self.root, self.manifest, "iron", reparse=True)

    def test_pmi_compares_the_official_release_and_embargo(self):
        for name, content, metrics, count in [
            ("china", china.SERVICES, ["CN-PRIVSVC"], 1),
            ("europe", release(), ["EU-PMIMFG", "EU-PMISVC"], 2),
            ("world", pmi.TEXT, ["GL-PMI"], 1),
        ]:
            with self.subTest(name=name):
                (self.root / "pmi.txt").write_text(content)
                a = self.call(name, "--route", "pmi", "--metrics", *metrics, "--file", pmi.URL, "pmi.txt")
                self.assertEqual(len(a["rows"]), count)
                self.assertTrue(self.call(name)["matched"])
        self.call(
            "late",
            "--route",
            "pmi",
            "--metrics",
            "GL-PMI",
            "--file",
            pmi.URL,
            "pmi.txt",
            "--month",
            "2026-01",
            rc=2,
        )
        self.call("late", rc=1)
        self.call(
            "wrong", "--route", "pmi", "--metrics", "GL-PMI", "--file", "https://example.com", "pmi.txt", rc=1
        )

    def test_capture_and_replay_compare_period_source_series_unit_and_value(self):
        with patch.object(sr.xa_browser, "render", return_value=market.CSI.encode()):
            self.call("csi", "--route", "csi")
        result = self.call("csi")
        p = result["rows"][0]
        attrs = {"series": p["series"]}
        row = dict(
            period=p["period"],
            unit=p["unit"],
            value=p["value"] + p["unit"],
            links=[{"href": p["source"]}],
            quoted=p["quoted"],
            released=None,
        )
        self.assertTrue(ev.matching(row, attrs, p))
        for k, v in {
            "period": "2026-12-29",
            "unit": "bp",
            "series": "HSI",
            "value": "10.1",
            "source": xa_browser.HSI,
            "quoted": "2026-12-30T13:01:00+08:00",
        }.items():
            self.assertFalse(ev.matching(row, attrs, dict(p, **{k: v})), k)

    def test_replay_reparses_bytes_not_just_self_consistent_claims(self):
        with patch.object(sr.xa_browser, "render", return_value=market.GOLD):
            a = self.call("gold", "--route", "metals")
        b = self.call("gold")
        folder = self.root / "records/gold"
        for data in (a, b):
            data["rows"][0]["value"] = "1.23"
        (folder / "capture.json").write_bytes(ev.encode(a))
        b["capture_sha256"] = ev.digest(ev.encode(a))
        (folder / "replay.json").write_bytes(ev.encode(b))
        with self.assertRaisesRegex(ValueError, "offline parser"):
            ev.run_record(self.root, self.manifest, "gold", reparse=True)

    def test_blocked_browser_is_a_record_not_false_success(self):
        with patch.object(sr.xa_browser, "render", side_effect=ValueError("HTTP 403")):
            self.call("reject", "--route", "move", rc=1)
        info, rows = ev.run_record(self.root, self.manifest, "reject", reparse=True)
        self.assertFalse(info["matched"] or rows)
        self.assertIsNone(info["replay_exit"])
        self.assertEqual(info["status"], "blocked")
        self.assertEqual(info["exit_code"], 1)
        self.assertIn("403", info["error"])

    def test_original_boj_links_and_offline_switch_guard(self):
        home = jp.ROUTES["fx"]
        url = home.replace("index.htm", "fx250519.pdf")
        raw = b'May 19, 2025 <a href="fx250519.pdf">PDF</a><script>unsafe()</script>'
        pdf = b"May 19, 2025 US dollar/yen Euro/US dollar At 17:00 JST 151.33-35"
        clean = sr.retain_html(raw, home)
        self.assertNotIn(b"unsafe", clean)
        self.assertIn(url.encode(), clean)
        files = {home: clean, url: pdf, jp.ECB: ECB}
        a = read(["XA-USDJPY"], files)
        self.assertEqual(a["rows"][0]["series"], "BOJ-17-BID")
        files[home] = b"May 19, 2025 Foreign Exchange Rates"
        b = read(["XA-USDJPY"], files)
        self.assertEqual(b["missing"], ["XA-USDJPY"])
        self.assertNotIn(jp.ECB, b["evidence"])
        with self.assertRaisesRegex(ValueError, "links"):
            sr.retain_html(files[home], home)

    def test_in_scope_public_routes_only(self):
        with patch.object(sr.xa_browser, "render") as start:
            self.call("bad", "--route", "hsi", "--metrics", "GL-KR10", rc=1)
            self.call("bad2", "--route", "pmi", "--metrics", "CN-PRIVMFG", "--url", pmi.URL, rc=1)
            self.call("../parent", "--route", "hsi", rc=1)
            start.assert_not_called()

    def test_retained_snapshots_do_not_use_private_or_foreign_locations(self):
        self.call("wrong", "--route", "eod", "--file", xa_browser.EOD, "../outside.txt", rc=1)
        data = copy.deepcopy(self.manifest)
        data["scope"]["purpose"] = "general"
        with self.assertRaisesRegex(ValueError, "personal"):
            sr.validate_route(dict(route="cme", metrics=["US-FEDWATCH"], periods=1), data)

    def test_dce_keeps_each_visible_sheet_and_rebuilds_the_table(self):
        for suffix, ordinal, previous, settle, oi, change in [
            ("29", 240, 700, 699, 120, -20),
            ("30", 241, 699, 705, 150, 30),
        ]:
            rows = [
                "开盘价 最高价 最低价 收盘价 前结算价 结算价 涨跌 涨跌1 成交量 持仓量 持仓量变化 成交额",
                f"701 708 698 701 {previous} {settle} 1 -1 12 {oi} {change} 838.8",
                f"12 {oi} {change} 838.8",
                "品种名称 合约",
                "铁矿石 i2701",
                "总计",
            ]
            text = f"查询日期：202612{suffix} 本年第{ordinal}个交易日\n" + "\n".join(
                f'- row "{line}":' for line in rows
            )
            (self.root / (suffix + ".txt")).write_text(text)
        cap = self.call("dce", "--route", "dce", "--iron-text", "29.txt", "--iron-text", "30.txt")
        self.assertEqual(len(cap["artifacts"]), 3)
        self.assertEqual(cap["rows"][0]["contract"], "i2701")
        self.assertTrue(self.call("dce")["matched"])
        folder = self.root / "records/dce"
        altered = folder / cap["artifacts"][0]["file"]
        altered.write_bytes(altered.read_bytes().replace(b" 700 699 ", b" 700 698 "))
        cap["artifacts"][0]["sha256"] = ev.digest(altered.read_bytes())
        with self.assertRaisesRegex(ValueError, "DCE original"):
            sr.parse(folder, self.manifest, cap)
