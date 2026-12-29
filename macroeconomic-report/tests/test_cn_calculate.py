"""Offline fixtures for Chinese source-to-report calculations."""
import json
import subprocess
import sys
import unittest
from decimal import Decimal

from review_samples import ROOT
from scripts import cn_calculate as cn


def observation(series, period, value, unit="亿元", **fields):
    return dict(series=series, period=period, value=value, unit=unit, **fields)


def replace(record, index=0, **fields):
    rows = record["inputs"].copy()
    rows[index] = dict(rows[index], **fields)
    return dict(record, inputs=rows)


class ChinaCalculations(unittest.TestCase):
    def test_pair_consumes_collector_reports_without_retyping_levels(self):
        def release(period, value):
            part = dict(series="EXPORT-EU", basis="当月货物出口美元金额", value=value,
                        unit="千美元", period=period)
            return dict(metric="CN-EU", period=period, errors=[], needs_web_check=False,
                        sources=[dict(component=part, url="https://www.customs.gov.cn/"+period,
                                      retrieved="2025-04-22T14:00:00+08:00")])

        now, base = release("2025-03", "123"), release("2024-03", "100")
        now["sources"][0].update(local_import=True, xls_sha256="a" * 64)
        base["sources"][0].update(source="secondary", url="https://www.news.cn/202404/exports.html")
        record = cn.pair(now, base, "reviewed")
        self.result(record, "23.00", "%")
        self.assertTrue(record["inputs"][0]["local_import"])
        self.assertEqual(record["inputs"][0]["xls_sha256"], "a" * 64)
        self.assertEqual(record["inputs"][1]["source"], "secondary")
        self.assertEqual(record["inputs"][1]["url"], base["sources"][0]["url"])
        for bad in (dict(base, metric="CN-US"), dict(base, period="2025-03"),
                    dict(base, needs_web_check=True), dict(base, sources=base["sources"]*2)):
            with self.assertRaises(ValueError):
                cn.pair(now, bad, "reviewed")
        self.reject(cn.pair(base, now, "reviewed"))

    def result(self, record, value, unit):
        actual = cn.calculate(record)
        self.assertIsInstance(actual["value"], Decimal)
        self.assertEqual(actual, {"value": Decimal(str(value)), "unit": unit})

    def reject(self, *records):
        for record in records:
            with self.subTest(metric=record.get("metric")), self.assertRaises(ValueError):
                cn.calculate(record)

    def test_quarter_and_export_yoy(self):
        for metric, series in cn.LEVELS.items():
            gdp = metric == "CN-NOMGDP"
            unit = "亿元" if gdp else "万美元"
            period, prior = ("2026Q1", "2025Q1") if gdp else ("2026-01", "2025-01")
            rows = [observation(series, p, v, unit, vintage="release", basis="comparable")
                    for p, v in [(period, "99.995"), (prior, "100")]]
            record = dict(metric=metric, period=period, inputs=rows)
            self.result(record, "-0.01", "%")
            self.reject(dict(record, inputs=rows[::-1]), replace(record, 1, value=0),
                        replace(record, 1, unit="美元"), replace(record, 1, period=period),
                        replace(record, 1, vintage="other"), replace(record, basis=""),
                        replace(record, 1, basis="different"), replace(record, series="EXPORT-OTHER"),
                        dict(record, period="2026Q5" if gdp else "2026-13"))

    def test_matched_infrastructure_amounts(self):
        for metric, series, change in [("CN-INFRA", "INFRA-EXCL", "10.00"),
                                        ("CN-INFRAEX", "INFRA-INCL", "-10.00")]:
            rows = [observation(s, p, v, vintage="2026", basis="comparable-ytd")
                    for p, values in [("2026-03", (102, 30)), ("2025-03", (100, 20))]
                    for s, v in zip((series, "UTILITIES"), values)]
            record = dict(metric=metric, period="2026-03", inputs=rows, comparable=True)
            self.result(record, change, "%")
            self.reject(dict(record, comparable="true"), replace(record, 1, unit="%"),
                        replace(record, 1, period="2026-01"), replace(record, 3, basis="headline"),
                        replace(record, 1, series=series), replace(record, 2, value=-1))
        self.reject(replace(record, 3, value=100), replace(record, 1, value=104))

    def test_new_and_used_housing(self):
        self.assertEqual(len(set(cn.CITIES)), 70)
        for metric in ["CN-NEW", "CN-USED"]:
            for mode in ["mom", "yoy"]:
                series = f"{metric[3:]}-{mode.upper()}"
                rows = [observation(series, "2026-03", "101.6" if city == "北京" else "99.9",
                                    "指数", vintage="NBS", city=city) for city in cn.CITIES]
                record = dict(metric=metric, comparison=mode, period="2026-03", inputs=rows)
                self.result(record, "-0.08", "%")
                self.reject(dict(record, comparison="ytd"), dict(record, inputs=rows[:-1]),
                            dict(record, inputs=rows + rows[:1]), replace(record, city="非样本"),
                            replace(record, city=cn.CITIES[1]), replace(record, period="2026-02"),
                            replace(record, vintage="different"), replace(record, value=0),
                            replace(record, unit="%"), replace(record, series="NEW-YTD"),
                            dict(record, comparison="yoy" if mode == "mom" else "mom"),
                            dict(record, metric="CN-NEW" if metric == "CN-USED" else "CN-USED"))

    def test_loan_increments_no_balances_or_rounded_ytd(self):
        for metric, series in cn.LOANS.items():
            jan, feb = [observation(series, p, v, exact=True, basis="RMB", vintage="matched")
                        for p, v in [("2026-01", "9.8"), ("2026-02", "7.4")]]
            record = dict(metric=metric, period="2026-02", inputs=[feb, jan])
            self.result(record, "-2.4", "亿元")
            self.result(dict(record, period="2026-01", inputs=[jan]), "9.8", "亿元")
            self.reject(dict(record, inputs=[feb]), dict(record, period="2026-01", inputs=[jan, feb]),
                        replace(record, 1, period="2025-12"), replace(record, 1, vintage="old"),
                        replace(record, 1, basis="other"), replace(record, exact=False),
                        replace(record, 1, exact="true"), replace(record, series="CN-LOANBAL"),
                        replace(record, unit="万亿元"), replace(record, 1, value="NaN"))

    def test_reverse_repo_actual_dates_and_unique_entries(self):
        # The two tranches need different actual start dates but mature together.
        def repo(key, start, amount):
            return observation("REVERSE-REPO", start, amount, start=start, maturity="2026-03-02", id=key)
        a, b = repo("a", "2026-02-27", 20), repo("b", "2026-02-23", 60)
        out = dict(metric="CN-OMOOUT", period="2026-03-02", inputs=[a, b], complete=True)
        incoming = dict(out, metric="CN-OMOIN", period="2026-02-27",
                        inputs=[a, dict(a, id="c", maturity="2026-03-06", value="30.1")])
        self.result(out, 80, "亿元")
        self.result(incoming, "50.1", "亿元")
        self.reject(dict(out, complete="true"), dict(out, inputs=[a, a]), replace(out, id="b"),
                    replace(out, id=" "), replace(out, maturity="2026-03-01"),
                    replace(out, period="2026-02-28"), replace(out, start="2026-02-29"),
                    replace(out, value=-10), replace(out, value=0), replace(out, series="MLF"),
                    replace(out, series="BUYOUT-REPO"), replace(out, unit="万亿元"),
                    replace(incoming, maturity=a["start"]), dict(incoming, inputs=[a, b]),
                    dict(out, verified_zero=True))

    def test_explicit_zero_operation(self):
        day = "2026-03-02"
        zero = dict(metric="CN-OMOIN", period=day, complete=True, inputs=[])
        linked = dict(zero, inputs=[observation("VERIFIED-ZERO", day, 0)])
        self.result(linked, 0, "亿元")
        self.result(dict(zero, verified_zero=True), 0, "亿元")
        self.reject(zero, dict(zero, verified_zero=1), dict(linked, complete=False),
                    replace(linked, value=2), replace(linked, period="2026-03-01"))

    def test_actual_treasury_issuance(self):
        rows = [observation("BOOK-ENTRY", "2026-03-01", "56.9", id="1"),
                observation("SAVINGS", "2026-03-31", 12, id="2")]
        record = dict(metric="CN-TREASURY", period="2026-03", complete=True, inputs=rows)
        self.result(record, "68.9", "亿元")
        self.reject(replace(record, series="LOCAL"), replace(record, series="PLANNED"),
                    replace(record, period="2026-02-28"), replace(record, id="2"),
                    dict(record, complete=False), dict(record, inputs=[]))

    def test_ordered_formulas(self):
        for metric, (codes, unit, output, scale) in cn.FORMULAS.items():
            period = "2024-02-29" if metric in cn.DAILY else "2024Q1" if metric in cn.QUARTERLY else "2024-02"
            rows = [observation(code, period, value, unit) for code, value in zip(codes, ("1.1", "1.31"))]
            record = dict(metric=metric, period=period, inputs=rows)
            self.result(record, Decimal("-0.21") * scale, output)
            self.reject(dict(record, inputs=rows[::-1]), replace(record, period="2024-03"),
                        replace(record, 1, unit="bp"), replace(record, value=True))
            if metric == "CN-OMO":
                self.reject(replace(record, value=-1))
            if metric in cn.DAILY:
                for bad in ("2024-02-30", "2024-2-9", "20240229", "2024-W09-4"):
                    self.reject(dict(record, period=bad, inputs=[dict(row, period=bad) for row in rows]))

    def test_cli_and_duplicate_keys(self):
        def cli(payload):
            return subprocess.run([sys.executable, ROOT / "scripts/cn_calculate.py"], input=payload,
                                  text=True, capture_output=True)
        rows = [observation(code, "2026-03", value, "%")
                for code, value in [("CN-PPI", "0.45"), ("CN-CPI", "0.01")]]
        data = json.dumps(dict(metric="CN-PRICEGAP", period="2026-03", inputs=rows))
        ok = cli(data)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["result"], {"value": "0.44", "unit": "百分点"})
        error = cli(data.replace('"value":', '"value":"99","value":', 1))
        self.assertNotEqual(error.returncode, 0)
        self.assertIn("duplicate JSON key", error.stderr)
