"""Offline end-to-end HTML tests for the China workflow. All inputs are synthetic."""
import json
import unittest

from report_samples import row, scope
from scripts import cn_calculate, cn_housing, cn_markets, cn_rules, cn_sources, cn_tma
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

    def test_routes_and_calculation_modes(self):
        routes = cn_sources.catalog()
        self.assertEqual(routes["CN-FIX"]["public_pages"][0], cn_markets.SAFE_URL)
        self.assertEqual(routes["CN-FIX"]["access"], "free-anonymous")
        self.assertEqual(routes["CN-FIX"]["fallback_source"], "cfets")
        self.assertEqual(routes["CN-USDCNH"]["handler"], "cn_tma.py")
        self.assertEqual(routes["CN-USDCNH"]["public_pages"][0], cn_tma.PAGE)
        self.assertEqual(sum(r.get("calculation_mode") == "required" for r in routes.values()), 14)
        self.assertEqual(sum(r.get("calculation_mode") == "if-needed" for r in routes.values()), 6)
        self.assertEqual({key for key, value in routes.items() if "降权" in value.get("research_use", "")},
                         {"CN-TSFSTOCK", "CN-LOANBAL", "CN-HHBAL", "CN-CORPBAL", "CN-CGB5"})
        for metric in cn_markets.PUBLIC_BOND_METRICS:
            self.assertEqual(routes[metric]["anonymous_fallback"], cn_markets.BOND_PUBLIC)
        self.assertNotIn("anonymous_fallback", routes["CN-NCD"])
        self.assertEqual(routes["CN-CGB2"]["anonymous_fallback"], cn_markets.MOF_CURVE)

    def test_public_curve_limits(self):
        def check(metric, url, error=None):
            rate = row("Bond", metric, metric, "2025-02-07", 1.25, "%", public_url=url)
            self.check_html(extended_sample([metric], [rate]), error)
        check("CN-CGB2", cn_markets.MOF_CURVE)
        check("CN-CGB2", cn_markets.mof_curve_url("2025-02-07"))
        check("CN-CGB2", cn_markets.MOF_CURVE + "?nameType=2", "China source")
        check("CN-CGB2", cn_markets.BOND_PUBLIC, "China source")
        check("CN-MTN3", cn_markets.BOND_PUBLIC)
        for bad in (cn_markets.MOF_CURVE, cn_markets.BOND_PUBLIC, cn_markets.public_bond_url("2025-02-07")):
            check("CN-NCD", bad, "China source")

    def test_public_pmi_repost_must_be_attributed_and_headline_only(self):
        for metric in cn_rules.PMI:
            item = row("PMI", metric, "民间调查", "2025-01", 50, "点",
                       public_url="https://www.cnfin.com/news/china-pmi.html")
            self.check_html(extended_sample([metric], [item]), "China source")
            repost = attrs(item, source="secondary")
            self.check_html(extended_sample([metric], [repost]))
            self.check_html(extended_sample([], [repost.replace('"current"', '"input"')]), "China source")

    def test_tma_authorized_history_and_chart(self):
        def fixing(key, day, role):
            dt = "2025-02-" + day
            r = row(key, "CN-USDCNH", "香港定盘", dt, 7.1, "人民币/美元", role,
                    series="CNHFIX", public_url=cn_tma.PAGE, released=dt+" 11:31 UTC+8")
            return attrs(r.replace("free-anonymous", "personal-authorized"),
                         quoted=dt+" 11:00 UTC+8", published=dt+" 11:30 UTC+8")
        old, now = fixing("HK0", "03", "history"), fixing("HK", "07", "current")
        html = personal(["CN-USDCNH"], [old, now])
        for day, k, n in [("03", "0", 20), ("07", "", 40)]:
            original = dict(value=n, audit="S"+k, period="2025-02-"+day, unit="bp")
            updated = dict(original, value=7.1, audit="HK"+k, unit="人民币/美元")
            self.assertIn(json.dumps(original), html)
            html = html.replace(json.dumps(original), json.dumps(updated, ensure_ascii=False))
        self.assertIn("CN 1/1", self.check_html(html))
        self.check_html(extended_sample(["CN-USDCNH"], [now]), "personal authorization")
        self.check_html(html.replace("11:30 UTC+8", "11:32 UTC+8"), "dated HK quote")
        self.check_html(html.replace("02-07 11:00", "02-06 11:00"), "dated HK quote")
        self.check_html(html.replace("11:30 UTC+8", "10:55 UTC+8"), "dated HK quote")
        self.check_html(html.replace(cn_tma.PAGE, cn_tma.PAGE + "/other"), "China source")

    def test_public_offshore_repost_and_spot(self):
        r = attrs(row("HK", "CN-USDCNH", "香港定盘", "2025-02-06", 7, "人民币/美元",
                      public_url="https://www.hkex.com.hk/markets/rmb", series="CNHFIX"),
                  source="secondary", quoted="2025-02-06 11:00 UTC+8", published="2025-02-06 11:30 UTC+8")
        html = extended_sample(["CN-USDCNH"], [r])
        self.check_html(html)
        self.check_html(html.replace('data-source="secondary"', ''), "China source")
        self.check_html(html.replace("CNHFIX", "CNH-SPOT"), "supplemental only")
        for url in [cn_tma.SPOT_PAGE, cn_tma.SPOT_PAGE + "/?lang=en", "https://finance.yahoo.com/quote/CNH%3DX/"]:
            self.check_html(html.replace("https://www.hkex.com.hk/markets/rmb", url), "China source")
        supplement = r.replace("https://www.hkex.com.hk/markets/rmb", cn_tma.SPOT_PAGE).replace(
            "CNHFIX", "CNH-SPOT").replace('data-role="current"', 'data-role="input"')
        self.check_html(extended_sample([], [supplement]))
        self.check_html(extended_sample(["CN-USDCNH"], [supplement]), "unreported: CN-USDCNH")

    def test_fixed_rate_regime_at_beijing_midnight(self):
        repo = row("Repo", "CN-REPO7", "固定利率", "2025-02-05", 2, "%")
        history = repo.replace('data-role="current"', 'data-role="history"')
        overnight = row("ON", "CN-ON", "隔夜", "2026-11-02", 1.5, "%", released="2026-11-02 09:00 UTC+8")
        def at(rows, cutoff="2026-11-02 10:00 UTC+8"):
            return extended_sample(["CN-ON", "CN-REPO7"], rows).replace(scope()["asOf"], cutoff)
        self.assertIn("CN 1/1", self.check_html(at([history, overnight])))
        self.check_html(at([repo, overnight]), "out-of-scope current metric CN-REPO7")
        self.check_html(at([overnight]), "requested history")
        self.check_html(at([history], "2026-11-01 16:00 UTC"), "unreported: CN-ON")
        self.check_html(at([repo], "2026-11-01 15:59 UTC"), "requested history")
        self.check_html(at([history, overnight]).replace('"critical": ["US-NFP"]',
                        '"critical": ["US-NFP", "CN-REPO7"]'), "invalid critical")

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
