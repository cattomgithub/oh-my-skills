"""Offline end-to-end HTML tests for the China workflow. All inputs are synthetic."""
import json
import unittest

from review_samples import row, scope
from scripts import cn_calculate, cn_housing, cn_rules
import test_macro_metrics as metrics
from test_macro_metrics import extended_sample


def attrs(html, **values):
    tags = "".join(f' data-{k.replace("_", "-")}="{v}"' for k, v in values.items())
    return html.replace("<tr ", "<tr" + tags + " ")


def personal(metrics, rows):
    plan = scope()
    plan["metrics"].extend(metrics)
    return extended_sample(metrics, rows).replace(json.dumps(plan), json.dumps(dict(plan, purpose="personal-education")))


def grant(metric, url, key="C", day="2025-02-06", unit="%"):
    return row(key, metric, metric, day, 1, unit, public_url=url).replace("free-anonymous", "personal-authorized")


class ChinaAudit(unittest.TestCase):
    check_html = metrics.MetricTests.check_html

    def test_scoped_grants(self):
        sources = {
            "CN-DR007": "https://www.chinamoney.com.cn/chinese/market/",
            "CN-NCD": "https://yield.chinabond.com.cn/cbweb-mn/yield_main",
            "CN-PRIVMFG": "https://www.pmi.spglobal.com/Public/Home/PressRelease/" + "a"*32,
        }
        for metric, url in sources.items():
            with self.subTest(metric=metric):
                r = grant(metric, url)
                raw = personal([metric], [r])
                self.check_html(raw)
                self.check_html(extended_sample([metric], [r]), "personal authorization")
                self.check_html(raw.replace(url, "https://www.chinamoney.com.cn.invalid.org/data"), "China source")
                self.check_html(raw.replace(url, url + "?api_key=x"), "specified public source")
                self.check_html(raw.replace("personal-authorized", "free-anonymous"), "China source")
        wrong = grant("CN-PRIVSVC", sources["CN-NCD"])
        self.check_html(personal(["CN-PRIVSVC"], [wrong]), "China source")
        fix = row("Fix", "CN-FIX", "中间价", "2025-02-07", 7, "人民币/美元",
                  public_url="https://www.safe.gov.cn/AppStructured/hlw/RMBQuery.do")
        self.check_html(extended_sample(["CN-FIX"], [fix]))
        self.check_html(extended_sample(["CN-FIX"], [fix.replace("www.safe.gov.cn", "www.chinamoney.com.cn")]),
                        "China source")
        spot = attrs(grant("CN-USDCNY", "https://www.chinamoney.com.cn/english/mdtqapspt/",
                           unit="人民币/美元"), quoted="2025-02-06 16:30 UTC+8")
        raw = personal(["CN-USDCNY"], [spot])
        self.check_html(raw)
        self.check_html(raw.replace("16:30", "16:29"), "16:30 onshore")

    def test_tma_delay_and_non_systematic_use(self):
        r = attrs(grant("CN-USDCNH", "https://benchmark.tma.org.hk/benchmark/marketdata",
                        unit="人民币/美元"), quoted="2025-02-06 11:00 UTC+8",
                  published="2025-02-06 11:15 UTC+8", use="one-off")
        html = personal(["CN-USDCNH"], [r])
        self.check_html(html)
        for invalid in [r.replace('data-use="one-off"', ''), r.replace("11:15", "11:16").replace(
                "2025-02-07 22:00 UTC", "2025-02-07 11:15 UTC+8"),
                        r.replace("02-06 11:00", "02-05 11:00"), r.replace("11:15", "10:59")]:
            self.check_html(html.replace(r, invalid), "TMA needs")
        history = r.replace("audit-C", "audit-HK2").replace(">C<", ">HK2<").replace(
            'data-role="current"', 'data-role="history"')
        self.check_html(html.replace(r, r + history), "occasional delayed")

    def test_all_seven_public_surveys(self):
        self.assertEqual(len(cn_rules.SURVEYS), 7)
        for metric in cn_rules.SURVEYS:
            period = "2024Q4" if metric == "CN-GDP" else "2024-12"
            unit = "点" if metric == "CN-PMI" else "%"
            actual = row("CN1", metric, "公布", period, 5, unit)
            survey = attrs(row("CN2", metric, "调查", period, 4, unit, "consensus",
                               public_url="https://www.yicai.com/news/123.html",
                               released="2025-02-06 11:00 UTC"), frozen="2025-02-06 10:00 UTC",
                           sample="12家机构", method="中位数", **{"for": "CN1"})
            diff_unit = "点" if unit == "点" else "百分点"
            diff = row("CN3", metric, "预期差", period, 1, diff_unit,
                       "surprise", inputs="CN1 CN2")
            raw = extended_sample([metric], [actual, survey, diff])
            with self.subTest(metric=metric):
                self.check_html(raw)
                self.check_html(raw.replace("12家机构", ""), "China survey")
                self.check_html(raw.replace("12家机构", "—"), "China survey")
                self.check_html(raw.replace("www.yicai.com/news/123.html", "benchmark.tma.org.hk/benchmark/marketdata"),
                                "specified public source")
                self.check_html(raw.replace("02-06 10:00", "02-06 11:01"), "China survey")
                self.check_html(raw.replace("02-06 11:00", "02-07 22:00"), "consensus must precede")
                self.check_html(raw.replace(survey + diff, ""), "record the pre-release")
                self.check_html(raw.replace(diff, diff.replace(">1" + diff_unit, ">2" + diff_unit)),
                                "invalid surprise")

    def test_derived_yoy_and_loan(self):
        for metric, series in {**cn_calculate.LEVELS, **cn_calculate.LOANS}.items():
            loan = metric in cn_calculate.LOANS
            dates = (("2024Q4", "2023Q4") if metric == "CN-NOMGDP" else
                     ("2024-12", "2024-11" if loan else "2023-12"))
            unit = "亿元" if loan or metric == "CN-NOMGDP" else "千美元"
            rows = [attrs(row(key, metric, "分量", dt, n, unit, "input", series=series),
                          vintage="v1", basis="confirmed", exact="true")
                    for key, dt, n in zip(("L1", "L2"), dates, (210, 200))]
            rows.append(row("L3", metric, "结果", dates[0], 10 if loan else 5, "亿元" if loan else "%",
                            inputs="L1 L2"))
            raw = extended_sample([metric], rows)
            if metric == "CN-CORP":
                raw = raw.replace('data-metric="CN-CORP"', 'data-metric="CN-CORP" data-sector="enterprise-institution"')
                self.check_html(raw.replace('data-sector="enterprise-institution"', '', 1), "loan sector")
            with self.subTest(metric=metric):
                self.check_html(raw)
                self.check_html(raw.replace(">210" + unit, ">211" + unit), "expected ")
                self.check_html(raw.replace('data-vintage="v1"', 'data-vintage="v2"', 1), "common vintage")
                if loan:
                    self.check_html(raw.replace('data-exact="true"', ''), "exact cumulative")
                    self.check_html(raw.replace(series, "LOANBAL"), "invalid China calculation")

    def test_operation_totals_and_dates(self):
        for metric, day in [("CN-OMOIN", "2025-01-27"), ("CN-OMOOUT", "2025-02-05")]:
            obs = attrs(row("Tx", metric, "逆回购", "2025-01-27", 120, "亿元", "input",
                            series="REVERSE-REPO"), start="2025-01-27", maturity="2025-02-05", id="A1")
            total = attrs(row("Sum", metric, "合计", day, 120, "亿元", inputs="Tx"), complete="true")
            raw = extended_sample([metric], [obs, total])
            self.check_html(raw)
            self.check_html(raw.replace('data-complete="true"', ''), "complete coverage")
            self.check_html(raw.replace(total, total.replace(day, "2025-01-28")), "operation day")
            self.check_html(raw.replace("REVERSE-REPO", "MLF"), "invalid China calculation")
            if metric == "CN-OMOOUT":
                self.check_html(raw.replace("2025-02-05", "2025-02-12"), "future reverse repo")

    def test_formula_cannot_skip_calculations(self):
        for metric, labels, values, period, unit, output in [
                ("CN-OMO", ["CN-OMOIN", "CN-OMOOUT"], [2, 0], "2025-02-07", "亿元", "亿元"),
                ("CN-GDPGAP", ["CN-NOMGDP", "CN-GDP"], [5, 3], "2024Q4", "%", "百分点")]:
            rows = [row("Raw"+str(i), code, "汇总", period, value, unit, "input")
                    for i, (code, value) in enumerate(zip(labels, values))]
            rows.append(row("Out", metric, "结果", period, 2, output, inputs="Raw0 Raw1"))
            self.check_html(extended_sample([metric], rows), "recomputed components")

    def test_calendar(self):
        raw = row("I", "CN-PROFIT", "利润", "2024-02", 4, "%")
        full = extended_sample(["CN-PROFIT"], [attrs(raw, window="jan-feb")])
        self.check_html(full)
        self.check_html(full.replace("2024-02", "2024-01"), "standalone January")
        self.check_html(extended_sample(["CN-PROFIT"], [raw]), "combined January-February")
        stock = row("Stock", "CN-INVENTORY", "库存", "2024-02", 5, "%")
        self.check_html(extended_sample(["CN-INVENTORY"], [stock]))
        repo = row("Repo", "CN-REPO7", "逆回购", "2025-02-05", 2, "%")
        base = extended_sample(["CN-REPO7"], [repo])
        self.check_html(base)
        self.check_html(base.replace("CN-REPO7", "CN-ON"), "fixed-rate regime")

    def test_housing_from_structured_inputs_to_audit(self):
        for m in cn_calculate.HOUSING:
            p = "2024-12"
            inputs = {d: dict(metric=m, period=p, comparison=d, inputs=[
                dict(city=city, period=p, value="99.9" if d == "mom" else "101.4", unit="指数",
                     vintage="one", series=m[3:]+"-"+d.upper()) for city in cn_calculate.CITIES])
                for d in ("mom", "yoy")}
            src = dict(calculator_inputs=inputs, published="2025-01-16T09:30:00+08:00",
                       retrieved="2025-01-16T10:00:00+08:00", url="https://www.stats.gov.cn/sj/zxfb/123.html")
            data = dict(metric=m, period=p, sources=[src], needs_web_check=False, errors=[])
            rows = cn_housing.ledger(data, "verified")
            self.assertEqual(rows.count("<tr "), 142)
            raw = extended_sample([m], [rows])
            self.assertIn("CN 1/1", self.check_html(raw))
            self.check_html(raw.replace(">-0.10%", ">-0.11%"), "expected -0.10")
            self.check_html(raw.replace('data-city="北京"', 'data-city="天津"', 1), "70 cities")
            self.check_html(raw.replace(">1.40%", ">1.41%"), "expected 1.40")
            self.check_html(raw.replace('data-series="'+m[3:]+'-YOY" data-vintage="one"',
                                        'data-series="'+m[3:]+'-YOY" data-vintage="two"'), "mixed housing vintages")
            self.check_html(raw.replace(rows, "\n".join(rows.splitlines()[:71])), "matching 70-city YoY")
            with self.assertRaises(ValueError):
                cn_housing.ledger(dict(data, needs_web_check=True), "verified")
            inputs["yoy"]["inputs"].pop()
            with self.assertRaises(ValueError):
                cn_housing.ledger(data, "verified")
