"""Synthetic tests for the anonymous policy-data and chart contracts. No network."""
import json
import unittest
from decimal import Decimal
from datetime import date, timedelta

from review_samples import row, scope
from test_macro_metrics import extended_sample
import test_macro_metrics as metrics
from scripts import policy_data, policy_math, policy_rules, review_record
from scripts.policy_charts import encode
from scripts.validate_report import public_source


def attrs(html, **fields):
    text = " ".join(f'data-{k}="{v}"' for k, v in fields.items())
    return html.replace("<tr ", "<tr " + text + " ")


class PolicyTests(unittest.TestCase):
    check_html = metrics.MetricTests.check_html

    def test_funding_spread(self):
        d = "2025-02-06"
        a = row("SFR", "US-SOFR", "有担保", d, "4.32", "%", "input", series="RATE",
                public_url=policy_data.NY + "secured/sofr/last/30.json")
        b = row("EFR", "US-EFFR", "无担保", d, "4.28", "%", "input", series="RATE",
                public_url=policy_data.NY + "unsecured/effr/last/30.json")
        v = row("Gap", "US-SOFR-EFFR", "资金利差", d, 4, "bp", inputs="SFR EFR")
        raw = extended_sample(["US-SOFR-EFFR"], [a, b, v])
        self.check_html(raw)
        self.check_html(raw.replace(">4bp<", ">-4bp<"), "expected 4")
        self.check_html(raw.replace(a, a.replace('series="RATE"', 'series="P99"')), "benchmark levels")
        self.check_html(raw.replace(a, a.replace(d, "2025-02-07")), "overnight fixings")
        self.check_html(raw.replace('data-access="free-anonymous"', 'data-access="trial"'), "anonymous access")

    def test_sme_bins_and_dates(self):
        def bucket(i, value):
            return attrs(row(f"B{i}", "US-SME-DIST", "调查概率", "2025-01-20", value, "%",
                             "current" if i == 1 else "input", series="PROB",
                             public_url="https://www.newyorkfed.org/medialibrary/media/markets/survey/2025/jan-2025-data.xlsx"),
                         panel="Combined", start="2025-01-15", horizon="2025-01-29", item="FFTR",
                         n="61", bins="3", bin=f"bucket{i}")
        parts = [bucket(i, v) for i, v in enumerate([0, 79, 20])]
        raw = extended_sample(["US-SME-DIST"], parts)
        self.check_html(raw)
        self.check_html(raw.replace(parts[0], ""), "source bin count")
        self.check_html(raw.replace(">20%<", ">15%<"), "published probabilities")
        self.check_html(raw.replace("2025-01-20", "2025-02-07"), "subsequent publication")
        self.check_html(raw.replace('data-bin="bucket1"', 'data-bin="bucket0"'), "duplicate policy")

    def test_sep_grid_and_stats(self):
        raw = b"""<table><tr><th>Midpoint of target range</th><th>2026</th><th>Longer run</th></tr>
        <tr><td>3.125</td><td>1</td><td>1</td></tr>
        <tr><td>3.375</td><td>1</td><td>&nbsp;</td></tr></table>"""
        one, two = policy_data.sep(raw, "2025-01-30")
        self.assertEqual(one["stats"]["P50"], Decimal("3.25"))
        self.assertEqual(one["stats"]["IQR"], Decimal("12.500"))
        self.assertEqual(two["stats"]["N"], 1)
        self.assertEqual(json.loads(encode({"value": one["stats"]["P50"]}))["value"], 3.25)

    def test_event_unit_and_missing_press(self):
        data = b"Date,Statement,Press Conference,Monetary Event\n2025-01-29,0.025,,-0.01\n"
        out = list(policy_data.shocks(data))
        self.assertEqual([r["bp"] for r in out], [Decimal("2.5"), None, -1])

    def test_personal_only_and_supplement_scope(self):
        m = "US-MPT-PATH"
        r = attrs(row("MPT", m, "季度均值", "2025-01-17", 410, "bp", "input", series="MEAN",
                      public_url=policy_data.MPT), horizon="2025-03-19", target="425-450bp")
        plan = dict(scope(), supplements=[m])
        raw = extended_sample([], [r]).replace(json.dumps(scope()), json.dumps(plan))
        self.check_html(raw, "restricted to personal")
        approved = dict(plan, purpose="personal-education")
        self.assertNotEqual(review_record.freeze("T1", "研究", plan), review_record.freeze("T1", "研究", approved))
        raw = raw.replace(json.dumps(plan), json.dumps(approved))
        self.check_html(raw, "visible personal")
        raw = raw.replace("<h2>数据与出处</h2>", "<p data-mpt-notice>仅限个人与教育用途</p>")
        self.assertIn("ALL 23/23", self.check_html(raw))
        self.check_html(raw.replace(r, r.replace('role="input"', 'role="current"')), "out-of-scope")

    def test_anon_routes_and_volatility(self):
        for url in ("https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool",
                    "https://www.newyorkfed.org/login", "https://www.newyorkfed.org/file?api_key=demo"):
            self.assertFalse(public_source("XA-US10", "current", "public", [url]))
        self.assertFalse(policy_rules.public_route("EU-ESTR", "https://data-api.ecb.europa.eu.invalid/"))
        d = date(2025, 1, 6)
        days = [(d + timedelta(days=i + 2*(i//5))).isoformat() for i in range(21)]
        prices = [Decimal(4) + Decimal(i)/100 for i in range(21)]
        self.assertEqual(policy_math.realized(days, prices, 20, True), 0)
        with self.assertRaises(ValueError):
            policy_math.realized(days[:-1], prices[:-1], 20, True)
        with self.assertRaises(ValueError):
            policy_math.realized(days, prices[:-1] + [Decimal(0)], 20, False)
