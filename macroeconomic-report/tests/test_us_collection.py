"""Synthetic reports for the public-source and calculation rules."""
import re
import unittest

from report_samples import row, sample
import test_macro_metrics as metrics
from scripts.fedwatch import parse_current
from scripts.validate_report import public_source, timestamp


class USCollectionTests(unittest.TestCase):
    check_html = metrics.MetricTests.check_html

    def test_fedwatch_rendered_table(self):
        text = """Meeting Date Contract Expires
18 Jun 2025 ZQM5 30 Jun 2025
Target Rate (bps) Probability(%)
Now * 1 Day 1 Week 1 Month
375-400 0.0% 12.1% 1.5% 8.0%
400-425 (Current) 15.3% 10.5% 1.5% 7.8%
425-450 84.7% 77.4% 97.0% 84.2%
* Data as of 9 6月 2025 13:16:04 CT"""
        data = parse_current(text)
        self.assertEqual(data["meeting"], "2025-06-18")
        self.assertEqual(data["probabilities_pct"], {"375-400bp":"0.0","400-425bp":"15.3","425-450bp":"84.7"})
        self.assertEqual(data["policy_range"], "400-425bp")
        self.assertEqual(data["modal_range"], "425-450bp")
        self.assertEqual(timestamp(data["quoted"]), timestamp("2025-06-09 18:16:04 UTC"))
        snapshot = "\n".join(f'  - row "{s}"' for s in text.splitlines())
        self.assertEqual(parse_current(snapshot), data)
        with self.assertRaisesRegex(ValueError, "bin list"):
            parse_current(text.replace("375-400 0.0% 12.1% 1.5% 8.0%", ""), data["probabilities_pct"])
        for bad in ("Now", "84.7%", "Current", "Data as of"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_current(text.replace(bad, "—"))

    def test_current_file_checks_independent_tail(self):
        import tempfile
        from pathlib import Path
        from scripts.fedwatch import read_current_file
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/"current.txt"
            file.write_text('  - row "400-425 (Current) 100%":\n    - cell "400-425 (Current)"\n'
                            '  - row "425-450 0%":\n    - cell "425-450"\n')
            self.assertEqual(read_current_file(file)[1],["400-425bp","425-450bp"])
            with self.assertRaises(ValueError):
                read_current_file(file,["400-425bp"])
            file.write_text("400-425 (Current) 100%")
            with self.assertRaises(ValueError):
                read_current_file(file)

    def test_cme_missing_now_cannot_fall_through_to_yesterday(self):
        from unittest.mock import Mock
        from scripts.fedwatch import current_grid
        frame = Mock()
        visible = frame.locator.return_value
        visible.inner_text.return_value = "Target Rate (bps) Probability(%) Now Data as of"
        visible.all_inner_texts.return_value = ["400-425 (Current)"]
        visible.evaluate_all.return_value = [["400-425 (Current)","","100%"]]
        with self.assertRaisesRegex(ValueError, "Now cell"):
            current_grid(frame)

    def test_press_releases_and_public_only(self):
        self.assertFalse(public_source("US-EXISTING", "current", "", ["https://fred.stlouisfed.org/"]))
        for m in ("US-EXISTING", "US-MORTGAGE", "XA-SILVER", "XA-GOLD", "XA-COPPER",
                  "XA-IGOAS", "XA-HYOAS", "XA-MOVE"):
            self.assertTrue(public_source(m, "current", "secondary", ["https://fred.stlouisfed.org/"]))
        for m in ("US-OIS", "XA-MOVE", "US-FEDWATCH"):
            self.assertFalse(public_source(m, "current", "private", []))
        self.assertTrue(public_source("US-EXISTING", "current", "", ["https://www.nar.realtor/newsroom/"]))
        self.assertFalse(public_source("US-EXISTING", "current", "private", []))
        self.assertFalse(public_source("US-EXISTING", "history", "private", []))
        for m in metrics.SURVEY_METRICS:
            if m.startswith("US-"):
                self.assertFalse(public_source(m, "consensus", "private", []))

    def test_disclosed_exclusion_does_not_hide_other_metrics(self):
        raw = sample().decode()
        note = '<p data-excluded-metric="XA-MOVE">XA-MOVE 已查公开日表，缺少当期记录</p>'
        self.check_html(raw.replace("<h2>数据与出处</h2>", note), "invalid public source exclusion")
        raw = re.sub(r'<tr id="audit-MOVE".*?</tr>', "", raw)
        self.check_html(raw, "unreported: XA-MOVE")
        raw = raw.replace("<h2>数据与出处</h2>", note)
        self.assertIn("ALL 22/22", self.check_html(raw))
        self.check_html(raw.replace("XA-MOVE", "XA-VIX"), "invalid public source exclusion")
        self.check_html(raw.replace("<p data-excluded", "<p hidden data-excluded"), "invalid public source exclusion")

    def test_oas_rolling_window(self):
        for code in ("XA-HYOAS", "XA-IGOAS"):
            # Cutoff is 2025-02-07 in New York.
            old = row("old", code, "信用利差", "2022-02-08", 180, "bp", "history")
            raw = metrics.extended_sample([], [old])
            self.check_html(raw)
            self.check_html(raw.replace("2022-02-08", "2022-02-07"), "OAS window")
            self.check_html(raw.replace("2022-02-08", "2025-02-08"), "OAS window")

    def test_retail_same_vintage_and_year_boundary(self):
        rows = []
        for pos, month in enumerate(["2025-01", "2024-12"]):
            for i, (code, value) in enumerate(zip(["TOTAL","AUTO","GAS","BUILDING","FOOD"],
                                                  [310 if not pos else 300, 30, 20, 10, 40])):
                rows.append(row(f"C{pos}{i}", "US-RETAIL", code, month, value, "百万美元",
                                "input", series=code))
        keys = " ".join(f"C{p}{i}" for p in range(2) for i in range(5))
        result = row("RC", "US-RETAIL", "控制组环比", "2025-01", 5, "%", inputs=keys)
        raw = metrics.extended_sample(["US-RETAIL"], rows + [result])
        self.check_html(raw)
        self.check_html(raw.replace(">5%<", ">4%<"), "expected retail control")
        self.check_html(raw.replace(rows[0], rows[0].replace("22:00 UTC","21:00 UTC")), "one retail release")
        self.check_html(raw.replace(rows[6], rows[6].replace("2024-12","2024-11")), "one retail release")
        self.check_html(raw.replace('data-series="GAS"', 'data-series="AUTO"'), "one retail release")

    def test_wednesday_liquidity(self):
        rows = [row("A", "US-WALCL", "资产", "2025-02-05", 6600000, "百万美元", "input", series="WALCL"),
                row("T", "US-TGA", "TGA", "2025-02-05", 500000, "百万美元", "input", series="WDTGAL"),
                row("B", "US-RRP", "RRP", "2025-02-05", 100, "十亿美元", "input", series="RRPONTSYD"),
                row("Net", "US-NET", "净流动性", "2025-02-05", 6000000, "百万美元", inputs="A T B")]
        raw = metrics.extended_sample(["US-NET"], rows)
        self.check_html(raw)
        self.check_html(raw.replace("2025-02-05","2025-02-06"), "Wednesday")
        self.check_html(raw.replace("WDTGAL","WTREGEN"), "Wednesday")
        self.check_html(raw.replace("6000000百万美元","6099900百万美元"), "expected 6000000")

    def test_multiple_public_forecasts(self):
        surveys = [row(k, "US-NFP", "调查", "2025-01", v, "万人", "consensus",
                       public_url=u, released="2025-02-06 13:00 UTC").replace("<tr ", '<tr data-for="N" ')
                   for k,v,u in [("Q", 8, "https://economics.td.com/"), ("Q2", 10, "https://www.scotiabank.com/")]]
        raw = re.sub(r'<tr id="audit-Q".*?</tr>', "".join(surveys), sample().decode())
        self.assertIn("ALL 23/23", self.check_html(raw))
        self.check_html(raw.replace("2025-02-06 13:00 UTC", "2025-02-07 15:00 UTC"), "consensus must precede")

    def test_future_release_forecast(self):
        missing = row("Pending", "US-CPI", "CPI", "2025-01", None, "", status="missing")
        forecast = row("Forecast", "US-CPI", "预期", "2025-01", 2, "%", "consensus",
                       public_url="https://www.scotiabank.com/").replace(
                           "<tr ", '<tr data-for="Pending" data-scheduled="2025-02-12 13:30 UTC" ')
        raw = metrics.extended_sample(["US-CPI"], [missing,forecast]).replace(
            'data-missing-count="1"', 'data-missing-count="2"')
        self.check_html(raw)
        self.check_html(raw.replace("2025-02-12", "2025-02-06"), "future release time")

    def test_treasury_quarter(self):
        raw = sample(long=True).decode()
        self.check_html(raw)
        self.check_html(raw.replace("NET-MARKETABLE-PRIVATE","GROSS"), "privately held")
        self.check_html(raw.replace("2024Q3", "2024-09"), "privately held")
