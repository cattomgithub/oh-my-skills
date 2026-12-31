"""Synthetic fixtures. No requests or credentials."""
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import cn_tma as tma


PURPOSE = "personal-education"
DATE = "2026-01-06"
WHEN = datetime.fromisoformat("2026-01-08T12:34:00+08:00")
REPOST = "https://www.hkex.com.hk/Products/FX/TMA_s-USD-CNY%28HK%29-Spot-Rate?sc_lang=en"
OFFICIAL = b"""<h2>USD/CNY(HK) Spot Rate</h2>
<table><tr><th>Date</th><th>Rate</th></tr>
<tr><td>06-Jan-2026</td><td>7.1230</td></tr>
<tr><td>05-Jan-2026</td><td>7.0001</td></tr></table>
<h2>Other data</h2><div>2026-01-07 7.9999</div>"""
SECONDARY = b"""<h2>TMA USD/CNY (HK) Spot Rate</h2>
<p>2026-01-06 7.1230 quoted=2026-01-06T11:00:00+08:00
published=2026-01-06T11:32:00+08:00 released=2026-01-07T12:12:00+08:00</p>"""
SPOT = b"""<table><tr><th>Period</th><th>US dollar against the offshore yuan traded in Hong Kong, CNH per USD</th></tr>
<tr><td>2026-01-06</td><td>7.2300 CNH per USD</td></tr></table>"""


class TmaTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        mock = patch.object(tma.markets, "fetch")
        self.fetch = mock.start()
        self.addCleanup(mock.stop)

    def test_prefer_official_exact_day_and_do_not_invent_time(self):
        self.fetch.return_value = OFFICIAL
        result = tma.collect(self.directory, PURPOSE, "2026-01-05", url=REPOST)
        self.fetch.assert_called_once_with(REPOST)
        self.assertFalse(result["errors"])
        row, = result["rows"]
        self.assertEqual((row["period"], row["value"], row["series"], row["access"]),
                         ("2026-01-05", "7.0001", "CNHFIX", "free-anonymous"))
        self.assertTrue(result["needs_web_check"])
        self.assertEqual(row["missing"], ["quoted", "published", "released"])
        self.assertNotIn("released", row)
        self.assertIn("retrieved", result["evidence"][tma.METRIC])

    def test_official_html_only_and_no_overwrite(self):
        self.fetch.return_value = OFFICIAL
        result = tma.collect(self.directory, PURPOSE)
        self.assertEqual(result["rows"][0]["value"], "7.1230")
        path = Path(result["evidence"][tma.METRIC]["artifact"])
        path.write_text("earlier")
        result = tma.collect(self.directory, PURPOSE, url=REPOST)
        self.assertFalse(result["rows"])
        self.assertEqual(path.read_text(), "earlier")
        self.assertEqual(self.fetch.call_count, 2)

    def test_official_market_table_ddmmyyyy_is_not_hkd(self):
        self.fetch.return_value = ("<h3>美元兑港元即期汇率</h3><table><tr><td>06/01/2026</td><td>7.7000</td></tr></table>"
                                   "<h3>美元兑人民币(香港)即期汇率</h3><table><tr><td>06/01/2026</td>"
                                   "<td>7.1230</td></tr></table>").encode()
        r = tma.collect(self.directory, PURPOSE, DATE)
        self.fetch.assert_called_once_with(tma.PAGE)
        row, = r["rows"]
        self.assertEqual((row["period"], row["value"], row["source"]), (DATE, "7.1230", "secondary"))
        self.assertNotIn("released", row)

    def test_historical_table_requires_named_benchmark_and_matched_columns(self):
        self.fetch.side_effect = [OSError("unavailable"), b"""<h3>USD/CNY(HK) Spot Rate</h3>
            <table><tr><th>Date</th><th>06/01/2026</th><th>05/01/2026</th></tr>
            <tr><td>Rate</td><td>7.1000</td><td>7.1200</td></tr></table>"""]
        result = tma.collect(self.directory, PURPOSE, "2026-01-05")
        row, = result["rows"]
        self.assertEqual((row["url"], row["value"]), (tma.HISTORY, "7.1200"))
        header = "美元兑人民币(香港)即期汇率"
        dates = "日期\t06/01/2026\t05/01/2026"
        rates = "汇率\t7.1000\t7.1200"
        original = self.directory / "browser.txt"
        original.write_text("\n".join([header, dates, rates]), encoding="utf8")
        with tempfile.TemporaryDirectory() as folder:
            imported = tma.collect(Path(folder), PURPOSE, DATE, url=tma.HISTORY, text=original, retrieved=WHEN)
            self.assertEqual(imported["rows"][0]["value"], "7.1000")
            self.assertEqual(imported["evidence"][tma.METRIC]["method"], "manual-text")
            self.assertTrue(imported["needs_web_check"])
        self.assertEqual(self.fetch.call_count, 2)
        for invalid in (["人民币香港银行同业拆息", dates, rates], [header, dates, "同业拆息 7.1000"],
                        [header, dates.replace("05/", "06/"), rates], [header, dates, rates.replace("7.1000", "7.00%")]):
            with self.assertRaises(ValueError):
                tma.parse(tma.history_lines(invalid))

    def test_secondary_republication_uses_own_provenance(self):
        self.fetch.side_effect = [SECONDARY]
        result = tma.collect(self.directory, PURPOSE, DATE, url=REPOST)
        self.assertEqual([call.args[0] for call in self.fetch.call_args_list], [REPOST])
        row, = result["rows"]
        self.assertEqual((row["series"], row["source"], row["access"]), ("CNHFIX", "secondary", "free-anonymous"))
        self.assertEqual(row["released"], "2026-01-07T12:12:00+08:00")
        self.assertEqual(result["attempts"], [])
        self.assertFalse(result["errors"] or result["supplements"] or result["needs_web_check"])

    def test_missing_fixing_keeps_spot_separate_and_unverified(self):
        self.fetch.side_effect = [b"<h2>Terms and Conditions</h2>", OSError("missing history"), SPOT]
        result = tma.collect(self.directory, PURPOSE, DATE)
        self.assertFalse(result["rows"])
        self.assertIn(tma.METRIC, result["errors"])
        self.assertTrue(result["needs_web_check"])
        self.assertFalse(result["supplements"])
        self.assertTrue(all(tma.is_exchange(c.args[0]) for c in self.fetch.call_args_list))
        path = self.directory/"spot.txt"
        path.write_text("USD/CNH Spot 2026-01-06 7.2300")
        result = tma.collect(self.directory, PURPOSE, DATE, text=path, retrieved=WHEN, url=tma.SPOT_PAGE)
        extra, = result["supplements"]
        self.assertEqual((extra["series"], extra["role"], extra["value"]), ("CNH-SPOT", "input", "7.2300"))
        self.assertEqual(extra["url"], tma.SPOT_PAGE)
        self.assertEqual(extra["access"], "free-anonymous")

    def test_quote_pages_are_supplementary_even_with_fixing_text(self):
        for page in (tma.SPOT_PAGE + "/", tma.SPOT_PAGE + "?lang=en",
                     "https://finance.yahoo.com/quote/CNH%3DX/history/",
                     "https://cn.investing.com/currencies/usd-cnh-historical-data"):
            self.assertTrue(tma.is_spot_url(page))
        self.assertFalse(tma.is_spot_url(REPOST))
        path = self.directory / "market.txt"
        path.write_text("CNHFIX 2026-01-06 7.1000\nUSD/CNH Spot 2026-01-06 7.1230")
        result = tma.collect(self.directory, PURPOSE, DATE, url=tma.SPOT_PAGE + "/", text=path, retrieved=WHEN)
        self.assertFalse(result["rows"])
        self.assertEqual(result["supplements"][0]["value"], "7.1230")
        self.fetch.assert_not_called()

    def test_history_batch_overlap_and_times_are_bound_to_the_saved_table(self):
        from hashlib import sha256
        path = self.directory/"history.txt"
        page = self.directory/"market.txt"
        times = self.directory/"times.csv"
        raw = "USD/CNY(HK) Spot Rate\nDate\n06/01/2026\n05/01/2026\nRate\n7.1200\n7.1240"
        path.write_text(raw)
        page.write_text("USD/CNY(HK) Spot Rate\n06/01/2026 7.1200")
        kwargs = dict(url=tma.HISTORY, text=path, retrieved=WHEN, compare_text=page,
                      compare_retrieved=WHEN, periods=2)
        digest = sha256(raw.encode()).hexdigest()
        def run(receipt=None, cutoff=None):
            with tempfile.TemporaryDirectory() as d:
                if receipt is not None:
                    times.write_text(tma.FIXING_FIELDS+"\n"+receipt+"\n")
                return tma.collect(Path(d), PURPOSE, **kwargs,
                                   fixing_times=times if receipt else None, as_of=cutoff)
        rows = run()
        self.assertEqual([r["value"] for r in rows["rows"]],["7.1200","7.1240"])
        self.assertEqual(rows["overlap"]["period"],"2026-01-06")
        self.assertEqual(rows["time_review"][0]["sha256"],digest)
        receipt = (f"{tma.HISTORY},{digest},2026-01-06,7.1200,2026-01-06T11:00+08:00,"
                   "2026-01-06T11:30+08:00,2026-01-07T11:31+08:00")
        checked = run(receipt)
        self.assertFalse(checked["rows"][0]["missing"])
        self.assertTrue(checked["rows"][1]["missing"])
        self.assertEqual(run(receipt,datetime.fromisoformat("2026-01-07T11:30+08:00"))["rows"][0]["period"],
                         "2026-01-05")
        for bad in [receipt.replace(digest,"a"*64), receipt.replace("7.1200","7.1100"),
                    receipt.replace("01-07T11:31","01-06T10:00"),receipt.replace("01-07T","01-09T")]:
            self.assertFalse(run(bad)["rows"])
        page.write_text("USD/CNY(HK) Spot Rate\n06/01/2026 7.2200")
        self.assertFalse(run()["rows"])
        self.fetch.assert_not_called()

    def test_dedicated_history_vertical_and_duplicate_dates(self):
        rows = ["USD/CNY(HK) Spot Rate", "Date | Rate", "05/01/2026 | 7.1200","06/01/2026 | 7.1300"]
        self.assertEqual(tma.parse(tma.history_lines(rows))["value"],"7.1300")
        with self.assertRaises(ValueError):
            list(tma.history_lines([rows[0],"Date 05/01/2026 5/1/2026","Rate 7.1200 7.1200"]))

    def test_history_does_not_fill_an_unpublished_day(self):
        rows = ["USD/CNY(HK) Spot Rate", "Date 06/01/2026 05/01/2026 02/01/2026", "Rate 7.2100 N/A 7.2200"]
        self.assertEqual([r["period"] for r in tma.history_rows(rows,None,3)],["2026-01-06","2026-01-02"])
        with self.assertRaises(ValueError):
            tma.history_rows(rows,"2026-01-05",2)

    def test_wrong_day_and_ambiguous_or_unrelated_rates(self):
        self.fetch.side_effect = [OFFICIAL, OFFICIAL, SPOT]
        result = tma.collect(self.directory, PURPOSE, "2026-01-09")
        self.assertFalse(result["rows"] or result["supplements"])
        self.assertEqual(len(result["attempts"]), 2)
        for body in (["USD/CNH", DATE + " 7.0001"], ["USD/CNY(HK) Spot Rate", DATE + " 7.1230"],
                     ["TMA USD/CNY(HK) Spot Rate", DATE + " 7.0001", DATE + " 7.0002"],
                     ["CNHFIX", DATE + " 7.00010"], ["CNHFIX", "2026-01-05 7.0003", DATE + " N/A"],
                     ["CNHFIX", "USD/CNH Spot", DATE + " 7.0002"], ["CNHFIX " + DATE + " -7.0001"],
                     ["CNHFIX " + DATE + " 7.0001 quoted=2026-01-07T11:00+08:00"],
                     ["CNHFIX " + DATE + " 7.0001 published=2026-01-05T12:30+08:00"],
                     ["CNHFIX " + DATE + " 7.0001 quoted=2026-01-06T11:00+08:00 quoted=2026-01-06T11:11+08:00"],
                     ["CNHFIX " + DATE + " 7.0001 quoted=2026-01-06T11:00+08:00 released=2026-01-06T09:11+08:00"]):
            with self.subTest(body=body), self.assertRaises(ValueError):
                tma.parse(body, secondary=True)

    def test_public_text_import_preserves_actual_retrieval_time(self):
        path = self.directory / "manual.txt"
        path.write_text("香港財資市場公會的美元兌人民幣（香港）即期匯率\n2026年1月6日 7.1230")
        result = tma.collect(self.directory, PURPOSE, DATE, url=REPOST, text=path, retrieved=WHEN)
        self.assertEqual(result["rows"][0]["value"], "7.1230")
        evidence = result["evidence"][tma.METRIC]
        self.assertEqual(evidence["retrieved"], WHEN.isoformat())
        self.assertEqual(evidence["method"], "manual-text")
        self.assertIn(tma.METRIC, tma.collect(self.directory, PURPOSE, DATE, url=REPOST, text=path,
                                             retrieved=WHEN.replace(day=4))["errors"])
        self.fetch.assert_not_called()

    def test_access_requires_grant_and_safe_sources(self):
        self.assertTrue(tma.is_secondary(REPOST))
        self.assertTrue(tma.is_exchange(tma.PAGE))
        for url in (REPOST + "&key=private", "http://www.hkex.com.hk/x", "https://user@www.hkex.com.hk/x",
                    "https://127.0.0.1/x", "https://www.hkex.com.hk/signin/page", "https://www.hkex.com.hk/a/../b",
                    "https://www.hkex.com.hk/%6cogin/", "https://benchmark.tma.org.hk/other"):
            self.assertFalse(tma.is_secondary(url))
            with self.assertRaises(ValueError):
                tma.collect(self.directory, PURPOSE, DATE, url=url)
        for kwargs in (dict(url="https://unlisted.org/repost"), dict(text="source.txt", url=REPOST),
                       dict(url=REPOST, text="source.txt", retrieved=WHEN.replace(tzinfo=None))):
            with self.assertRaises(ValueError):
                tma.collect(self.directory, PURPOSE, DATE, **kwargs)
        with self.assertRaises(ValueError):
            tma.collect(self.directory, "commercial")
        self.fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
