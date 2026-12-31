"""Time annotations and intentionally incomplete public market fixtures."""
import contextlib
import io
import tempfile
import unittest
from datetime import date
from pathlib import Path

from scripts import jp_sources as jp, xa_markets as metals, xa_sources as xa, xa_review
from test_xa_markets import EOD, GOLD, INV, browser
from test_xa_sources import BONDS, CUTOFF, ECB, JGB, T, read


def timed(metrics, files, annotations, end=CUTOFF, n=1, purpose="personal-education"):
    with tempfile.TemporaryDirectory() as folder:
        times = Path(folder)/"times.csv"
        times.write_text(xa_review.TIME_FIELDS+"\n"+"\n".join(annotations), encoding="utf8")
        args = ["--offline", "--metrics", *metrics, "--as-of", end, "--purpose", purpose,
                "--periods", str(n), "--market-times", str(times)]
        for i, (url, raw) in enumerate(files.items()):
            path = Path(folder)/str(i)
            path.write_bytes(raw)
            args += ["--file", url, str(path)]
        result = xa.Reader(xa.arguments(args)).collect()
        assert folder not in str(result)
        return result


class MarketTimingTests(unittest.TestCase):
    def test_spread_does_not_promote_prior_date_when_common_input_conflicts(self):
        conflict = b"<properties><NEW_DATE>2025-05-16</NEW_DATE><BC_10YEAR>8.00</BC_10YEAR></properties>"
        files = {T:BONDS.replace(b"</feed>",conflict+b"</feed>"), jp.ROUTES["yields"]:JGB}
        result = read(["XA-SPREAD"], files)
        self.assertEqual(result["missing"], ["XA-SPREAD"])
        self.assertEqual(result["coverage"]["XA-SPREAD"]["last"], "2025-05-15")
        self.assertIsNone(result["coverage"]["XA-SPREAD"]["current"])
        self.assertFalse(any(row["role"] == "current" for row in result["rows"]))

    def test_spread_uses_common_day_and_latest_verified_input_time(self):
        files = {T:BONDS, jp.ROUTES["yields"]:JGB}
        notes = [f"XA-US10,CMT10,2025-05-16,4.11,%,{T},2025-05-16T15:30-04:00,2025-05-16T18:00-04:00",
                 f"XA-JP10,JGB10,2025-05-16,0.80,%,{jp.ROUTES['yields']},,2025-05-19T09:32+09:00"]
        result = timed(["XA-SPREAD"], files, notes)
        row, = [r for r in result["rows"] if r["role"] == "current"]
        self.assertEqual(row["released"], "2025-05-19T09:32:00+09:00")
        self.assertEqual(row["period"], "2025-05-16")
        self.assertEqual(result["coverage"]["XA-SPREAD"]["input_last"],
                         {"XA-US10": "2025-05-19", "XA-JP10": "2025-05-16"})
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            timed(["XA-SPREAD"], files, [notes[1].replace("09:32","09:20")])
        wrong = timed(["XA-SPREAD"], files, [notes[0], notes[1].replace("0.80","0.90")])
        self.assertNotIn("released", next(r for r in wrong["rows"] if r["metric"]=="XA-SPREAD"))

    def test_review_does_not_add_observations_or_bypass_purpose(self):
        time = f"XA-US10,CMT10,2025-05-19,4.31,%,{T},,2025-05-19T18:00-04:00"
        self.assertFalse(timed(["XA-US10"], {}, [time])["rows"])
        for wrong in (time.replace("4.31","4.32"), time.replace("CMT10","CMT2"),
                      time.replace("2025-05-19,","2025-05-18,"), time.replace("%","点"),
                      time.replace(T,jp.ECB)):
            data = timed(["XA-US10"], {T:BONDS}, [wrong])
            self.assertNotIn("released", data["rows"][0])
            self.assertIn("--market-times", data["browser_tasks"][0]["action"])
        for notes in ([time, time], [time.replace("18:00-04:00","18:00")], [time.replace(T,T+"&token=private")],
                      [time.replace("XA-US10","XA-SP500")]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                timed(["XA-US10","XA-SP500"], {T:BONDS}, notes, purpose="general")
        future = timed(["XA-US10"], {T:BONDS}, [time.replace("2025-05-19T","2025-05-20T")])
        self.assertEqual(future["rows"][0]["period"], "2025-05-16")

    def test_boj_same_day_bound_needs_a_matched_precise_release(self):
        directory = jp.ROUTES["fx"]
        pdf = directory.replace("index.htm","fx250519.pdf")
        files = {directory:b'May 19, 2025 <a href="fx250519.pdf">PDF</a>',
                 pdf:b"May 19, 2025 US dollar/yen Euro/US dollar At 17:00 JST 151.33-35"}
        note = f"XA-USDJPY,BOJ-17-BID,2025-05-19,151.33,日元/美元,{pdf},2025-05-19T17:00+09:00,2025-05-19T18:30+09:00"
        flags = ["XA-USDJPY"]
        end = "2025-05-19T18:45+09:00"
        self.assertFalse(read(flags, files, end=end)["rows"])
        matched = timed(flags, files, [note], end=end)
        self.assertEqual(matched["rows"][0]["released"],"2025-05-19T18:30:00+09:00")
        for bad in [note.replace("17:00","17:05"), note.replace("151.33","151.32"),
                    note.replace("18:30","18:59"), note.replace("19T18:30","20T18:30")]:
            self.assertFalse(timed(flags, files, [bad], end=end)["rows"])
        self.assertEqual(read(flags, files)["coverage"]["XA-USDJPY"]["day_bounds"],["2025-05-19"])

    def test_ecb_cross_requires_synchronous_and_available_inputs(self):
        notes = [f"XA-USDJPY,{code},2025-05-19,{price},{unit}/欧元,{jp.ECB},2025-05-19T14:15+02:00,2025-05-19T16:{mm}+02:00"
                 for code, price, unit, mm in [("EURJPY",165,"日元","02"),("EURUSD",1.1,"美元","01")]]
        def check(last):
            return timed(["XA-USDJPY"], {jp.ECB:ECB}, [notes[0],last])
        good = check(notes[1])
        cross, = [r for r in good["rows"] if r["role"]=="current"]
        self.assertEqual(cross["released"], "2025-05-19T16:02:00+02:00")
        for bad in [notes[1].replace("14:15","14:16"), notes[1].replace("19T16:01","20T16:01")]:
            self.assertFalse(check(bad)["rows"])

    def test_eia_edition_is_not_a_quote_or_a_scheduled_release(self):
        raw = b"""<title>Cushing, OK WTI Spot Price FOB (Dollars per Barrel)</title>
        <table><tr><td>Week Of</td><td>Mon</td><td>Tue</td><td>Wed</td><td>Thu</td><td>Fri</td></tr>
        <tr><td>2025 May-12 to May-16</td><td>45</td><td>44</td><td></td><td></td><td></td></tr></table>
        Release Date: 05/14/2025 Next Release Date: 05/21/2025"""
        files = {xa.EIA:raw}
        current = read(["XA-OIL"], files)
        r, = current["rows"]
        self.assertEqual((r["period"],r["edition_day"],r["next_edition"],r["precision"]),
                         ("2025-05-13","2025-05-14","2025-05-21","day"))
        self.assertNotIn("quoted",r)
        note = f"XA-OIL,RWTCD,2025-05-13,44,美元/桶,{xa.EIA},,2025-05-14T11:45-04:00"
        end = "2025-05-14T12:00-04:00"
        self.assertFalse(read(["XA-OIL"], files, end=end)["rows"])
        self.assertFalse(timed(["XA-OIL"], files, [note.replace("14T","13T")],end)["rows"])
        self.assertEqual(timed(["XA-OIL"], files, [note],end)["rows"][0]["precision"], "instant")
        self.assertFalse(read(["XA-OIL"], {xa.EIA:raw.replace(b"05/14", b"05/12")})["rows"])

    def test_only_matching_reviewed_metal_benchmarks_can_fill_gaps(self):
        end = "2026-12-30T18:00Z"
        raw = b"series,date,value\nLBMA-GOLD-PM-USD,2026-12-30,1025\n"
        for url, source in [(metals.LBMA,"public"),(metals.WGC,"secondary")]:
            result = read(["XA-GOLD"], {url:raw, browser.METALS:GOLD}, n=2, end=end)
            close = result["rows"][-1]
            self.assertEqual((close["period"], close["source_type"]),("2026-12-30",source))
            self.assertFalse(read(["XA-GOLD"], {url:raw}, purpose="general", end=end)["rows"])
            self.assertFalse(read(["XA-GOLD"], {url:raw.replace(b"-PM",b"-AM")}, end=end)["rows"])
        silver = raw.replace(b"GOLD-PM", b"SILVER")
        self.assertFalse(read(["XA-SILVER"], {metals.WGC:silver}, end=end)["rows"])
        self.assertTrue(read(["XA-SILVER"], {metals.LBMA:silver}, end=end)["rows"])

    def test_same_edition_time_import_and_bounded_fred_window_reuse(self):
        from hashlib import sha256
        url, _ = xa.fred_url("XA-IGOAS",date(2025,5,19),2)
        raw = b"DATE,BAMLC0A0CM\n2025-05-16,0.99\n2025-05-19,1.01\n"
        with tempfile.TemporaryDirectory() as root:
            sheet, receipt = Path(root)/"sheet", Path(root)/"time"
            sheet.write_bytes(raw)
            records = xa_review.TIME_FIELDS+",sha256\n"+f"XA-IGOAS,BAMLC0A0CM,2025-05-19,101,bp,{url},,2025-05-19T17:00-04:00,"
            def check(digest):
                receipt.write_text(records+digest)
                argv = ["--purpose","personal-education","--offline","--as-of",CUTOFF,"--file",url,str(sheet),
                        "--periods","1","--metrics","XA-IGOAS","--market-times",str(receipt)]
                return xa.Reader(xa.arguments(argv)).collect()
            data = check(sha256(raw).hexdigest())
            self.assertEqual(data["rows"][0]["source"],url)
            self.assertFalse(data["time_review"])
            self.assertTrue(check("f"*64)["time_review"])
            self.assertNotIn("released",check("f"*64)["rows"][0])

    def test_closure_and_later_due_date_apply_before_current_selection(self):
        with tempfile.TemporaryDirectory() as root:
            rate, cal = Path(root)/"file",Path(root)/"calendar"
            rate.write_bytes(BONDS)
            argv = ["--offline","--metrics","XA-US10","--file",T,str(rate),"--market-calendar",str(cal),
                    "--as-of",CUTOFF]
            cal.write_text(f"metric,period,state,source\nXA-US10,2025-05-19,closed,{T}\n")
            result = xa.Reader(xa.arguments(argv)).collect()
            self.assertNotIn("2025-05-19",[r["period"] for r in result["rows"]])
            cal.write_text(f"metric,period,state,source\nXA-US10,2025-05-19,due,{T}\n")
            rate.write_bytes(BONDS.replace(b"2025-05-19",b"2025-05-14"))
            result = xa.Reader(xa.arguments(argv)).collect()
            self.assertEqual(result["missing"],["XA-US10"])
            self.assertTrue(all(r["role"]=="history" for r in result["rows"]))

    def test_gold_time_cannot_precede_the_pm_auction(self):
        note = f"XA-GOLD,LBMA-GOLD-PM-USD,2026-12-29,1023.50,美元/金衡盎司,{browser.METALS},,2026-12-29T14:59Z"
        files = {browser.METALS:GOLD}
        result = timed(["XA-GOLD"], files, [note], end="2026-12-30T18:00Z")
        self.assertIn(metals.LBMA, result["browser_tasks"][0]["public_pages"])
        self.assertNotIn("released", result["rows"][0])

    def test_move_stale_complete_page_still_checks_backup(self):
        files = {browser.MOVE:INV.replace(b"29, 2026",b"22, 2026"), browser.EOD:EOD}
        result = read(["XA-MOVE"],files,end="2026-12-30T18:00Z")
        self.assertEqual(result["rows"][0]["source"], browser.EOD)
        history = read(["XA-MOVE"],files,n=2,end="2026-12-30T18:00Z")
        self.assertEqual(history["coverage"]["XA-MOVE"]["gaps"],[("2026-12-22","2026-12-29")])

    def test_oas_reports_window_and_actual_noncontiguous_history(self):
        url, first = xa.fred_url("XA-IGOAS",date(2025,5,19),1200)
        self.assertEqual(first, date(2022,5,20))
        raw = b"DATE,BAMLC0A0CM\n2022-05-19,4\n2025-05-14,1\n2025-05-16,1.01\n"
        result = read(["XA-IGOAS"], {url:raw},n=1200)
        info = result["coverage"]["XA-IGOAS"]
        self.assertEqual((info["allowed_first"],info["first"],info["last"],info["count"]),
                         ("2022-05-20","2025-05-14","2025-05-16",2))
        self.assertEqual(info["gaps"], [("2025-05-14","2025-05-16")])
        self.assertIn(url,result["browser_tasks"][0]["public_pages"])
