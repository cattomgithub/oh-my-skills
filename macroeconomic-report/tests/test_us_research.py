"""Offline source, personal-use, calculation and report integration checks."""
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from report_samples import row
from scripts import us_sources, us_calculate
from scripts.fedwatch import PAGE
from scripts.validate_report import US_CONTEXT, public_source, read_catalogue
import test_macro_metrics as metrics
from test_macro_metrics import extended_sample


class SourceTests(unittest.TestCase):
    def test_priorities_keep_audit_ids(self):
        self.assertEqual(len(US_CONTEXT), 13)
        self.assertLessEqual(US_CONTEXT.keys(), read_catalogue().keys())

    def test_bls_and_release(self):
        response = dict(status="REQUEST_SUCCEEDED", Results={"series": [
            dict(seriesID="CIS1010000000000Q", data=[dict(year="2025", period="Q01", value="1.1")])]})
        with tempfile.TemporaryDirectory() as d, patch.object(us_sources, "fetch", side_effect=[
                json.dumps(response).encode(), b"<div>Employment Cost Index 2025</div>"]) as mock:
            result = us_sources.collect("eci", Path(d))
            request = mock.call_args_list[0].args[0]
            self.assertIn("/v1/", request.full_url)
            self.assertEqual(json.loads(request.data), {"seriesid": ["CIS1010000000000Q"]})
            self.assertFalse(result["needs_web_check"])
            self.assertEqual(result["raw_series"]["CIS1010000000000Q"]["2025Q1"]["value"], "1.1")
            self.assertIn("Employment Cost Index", Path(result["artifact"]).read_text())

    def test_script_fallback(self):
        for name in ("cpi", "housing", "h41", "fomc"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as d, patch.object(
                    us_sources, "fetch", side_effect=OSError("403")):
                result = us_sources.collect(name, Path(d), "2025-01-29" if name == "fomc" else None)
                self.assertTrue(result["needs_web_check"])
                self.assertIn(result["release"], result["public_pages"])
                self.assertNotIn("artifact", result)
                self.assertEqual("api" in result["errors"], name == "cpi")

    def test_partial_success_and_error_html(self):
        with tempfile.TemporaryDirectory() as d, patch.object(us_sources, "fetch", side_effect=[
                b'{"status":"REQUEST_FAILED"}', b"<div>Consumer Price Index 2025</div>", b"access denied"]):
            a = us_sources.collect("cpi", Path(d))
            self.assertTrue(a["needs_web_check"])
            self.assertIn("artifact", a)
            b = us_sources.collect("retail", Path(d))
            self.assertTrue(b["needs_web_check"])
            self.assertNotIn("artifact", b)

    def test_cme_route(self):
        self.assertTrue(public_source("US-FEDWATCH", "current", "public", [PAGE]))
        for url in (PAGE + "?apikey=demo", PAGE.replace("com/", "com.bad.org/"), PAGE + "/other"):
            self.assertFalse(public_source("US-FEDWATCH", "current", "public", [url]))
        self.assertFalse(public_source("US-OIS", "current", "public", [PAGE]))


class CalculationTests(unittest.TestCase):
    check_html = metrics.MetricTests.check_html

    def test_spreads_and_wednesday(self):
        levels = {"US-SOFR": 4.32, "US-EFFR": 4.28, "US-IORB": 4.4, "period": "2025-02-05"}
        for name, expected in (("SOFR-EFFR", 4), ("SOFR-IORB", -8), ("EFFR-IORB", -12)):
            self.assertEqual(us_calculate.calculate(dict(levels, metric="US-"+name))["value"], expected)
        inputs = dict(metric="US-NET", period="2025-02-05", WALCL=6600000, WDTGAL=500000,
                      RRPONTSYD=100, rrp_unit="十亿美元")
        self.assertEqual(us_calculate.calculate(inputs)["value"], 6000000)
        with self.assertRaisesRegex(ValueError, "Wednesday"):
            us_calculate.calculate(dict(inputs, period="2025-02-06"))

    def test_retail_and_dots(self):
        base = dict(TOTAL=300, AUTO=30, GAS=20, BUILDING=10, FOOD=40)
        inputs = {"metric": "US-RETAIL", "period": "2025-01", "vintage": "2025-02",
                  "2025-01": dict(base, TOTAL=310), "2024-12": base}
        self.assertEqual(us_calculate.calculate(inputs)["value"], 5)
        del base["AUTO"]
        with self.assertRaises(KeyError):
            us_calculate.calculate(inputs)
        stats = us_calculate.calculate(dict(metric="US-DOTS", counts={"3.125": 1, "3.375": 1},
                                             previous_counts={"3.125": 2}))
        self.assertEqual((stats["P50"], stats["REVISION"]), (Decimal("3.25"), Decimal("12.5")))

    def test_bounded_and_auxiliary_inputs(self):
        for record, expected in [
            (dict(metric="US-SOFR-DISP", P01=4.1, P25=4.2, P75=4.3, P99=4.5), {"IQR": 10, "TAIL": 40}),
            (dict(metric="US-SME-GAP", Dealer=4.5, Participant=4.25), {"value": 25}),
            (dict(metric="US-REV2", current=20, previous=32, unit="千人"), {"value": -12}),
            (dict(metric="surprise", first=2.4, consensus=2.3, unit="%"), {"value": Decimal(".1"), "unit": "百分点"}),
            (dict(metric="XA-HYOAS", value=3.1, unit="%"), {"value": 310}),
            (dict(metric="XA-IGOAS", value=85, unit="bp"), {"value": 85}),
            (dict(metric="XA-USDJPY", EURJPY=165, EURUSD=1.1), {"value": 150}),
            (dict(metric="US-CPI", current=102, previous=100), {"value": 2}),
        ]:
            with self.subTest(metric=record["metric"]):
                self.assertLessEqual(expected.items(), us_calculate.calculate(record).items())

    def test_auction_reopening_and_deduplication(self):
        sale = dict(auction="2025-01-31", settlement="2025-02-03", cusip="123456789",
                    type="Notes", term="2Y", total_usd=102, soma_usd=2)
        reopening = {**sale, "auction":"2025-02-05", "settlement":"2025-02-07", "total_usd":13}
        result, = us_calculate.auctions([sale, sale, reopening])
        self.assertEqual((result["period"], result["public_usd"]), ("2025-02", 111))
        with self.assertRaisesRegex(ValueError, "conflicting"):
            us_calculate.auctions([sale, dict(sale, soma_usd=3)])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            us_calculate.auctions([dict(sale, public_usd=100)])

    def test_auction_audit(self):
        def entry(key, kind, value, inputs=""):
            month = kind == "GROSS"
            r = row(key, "US-ISSUE", kind, "2025-02" if month else "2025-02-03",
                    value, "美元", "input", series=kind, inputs=inputs)
            fields = 'data-type="Notes" data-term="2Y" '
            if not month:
                fields += 'data-cusip="123456789" data-auction="2025-01-31" '
            return r.replace("<tr ", "<tr " + fields)
        entries = [entry("Tot", "TOTAL", 102), entry("Add", "SOMA", 2),
                   entry("Pub", "PUBLIC", 100, "Tot Add"), entry("Sum", "GROSS", 100, "Pub")]
        raw = extended_sample([], entries)
        self.check_html(raw)
        self.check_html(raw.replace(">102美元<", ">103美元<"), "total less SOMA")
        self.check_html(raw.replace(entries[-1], entry("Sum", "GROSS", 200, "Pub Pub")), "unique monthly")

    def test_grants_do_not_transfer(self):
        r = row("R1", "US-MORTGAGE", "房贷", "2025-02-06", "6.3", "%", public_url="https://www.freddiemac.com/pmms")
        raw = extended_sample(["US-MORTGAGE"], [r]).replace(r, r.replace("free-anonymous", "personal-authorized"))
        self.check_html(raw, "personal authorization")
        raw = raw.replace('"mode": "topic"', '"mode": "topic", "purpose": "personal-education"')
        self.check_html(raw)
        self.check_html(raw.replace("US-MORTGAGE", "US-HPI"), "personal authorization")

    def test_cross_rate_audit(self):
        day = "2025-02-07"
        def fixing(key, series, value, unit):
            raw = row(key, "XA-USDJPY", series, day, value, unit, "input", series=series)
            return raw.replace("<tr ", '<tr data-quoted="2025-02-07 16:00 UTC" ')
        jp = fixing("EURJ", "EURJPY", "165", "日元/欧元")
        us = fixing("EURU", "EURUSD", "1.10", "美元/欧元")
        fx = row("FX1", "XA-USDJPY", "交叉汇率", day, 150, "日元/美元", "history", inputs="EURJ EURU")
        raw = extended_sample([], [jp, us, fx])
        self.check_html(raw)
        self.check_html(raw.replace(us, us.replace("16:00", "15:00")), "matching FX fixings")

    def test_derived_revision(self):
        old = row("Old1", "US-REV1", "前版", "2025-01", 18, "万人", "input",
                  series="PRIOR", released="2025-01-28 22:00 UTC")
        new = row("New1", "US-REV1", "本版", "2025-01", 15, "万人", "input", series="REVISED")
        result = row("Rev", "US-REV1", "修订", "2025-01", -3, "万人", inputs="New1 Old1")
        raw = extended_sample(["US-REV1"], [old, new, result])
        self.check_html(raw)
        self.check_html(raw.replace(">-3万人<", ">3万人<"), "expected revision")
