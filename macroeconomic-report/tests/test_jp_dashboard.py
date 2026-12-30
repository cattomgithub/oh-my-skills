"""Synthetic Dashboard responses, including monthly cell and metadata failures."""
from __future__ import annotations

from datetime import datetime
from urllib.parse import urlencode
import unittest

from scripts import jp_dashboard as d, jp_rules


AS_OF = datetime.fromisoformat("2025-02-28T15:05:00+00:00")  # March 1 in Japan.


def payload(metric, points=(("20250100", "3", "0"),)):
    spec = d.SPEC[metric]
    classes = []
    for axis, code, value in (("indicator", spec.code, spec.title), ("regionCode", "00000", "全国"),
                              ("regionalRank", "2", "全国（日本）"), ("cycle", "1", "月"),
                              ("isSeasonal", spec.seasonal, "季調値" if spec.seasonal == "2" else "原数値"),
                              ("unit", spec.raw_unit, d.UNITS[spec.raw_unit])):
        field = "@name" if axis in {"indicator", "regionCode"} else "$"
        classes.append({"@id": axis, "CLASS": [{"@code": code, field: value}]})
    if metric == "JP-REALWAGE":
        classes[0]["CLASS"][0]["TERM_DETAILS"] = {"TERM_DETAIL": [
            {"@name": "実質賃金指数", "$": "名目賃金指数を消費者物価指数（持ち家の帰属家賃を除く総合）で除したもの"}]}
    classes.append({"@id": "isProvisional", "CLASS": [{"@code": "0", "$": "確報"}, {"@code": "1", "$": "速報"}]})
    classes.append({"@id": "time", "CLASS": [{"@code": p} for p in sorted(set(p for p, _, _ in points))]})
    cells = [{"VALUE": {"@time": p, "@stat": spec.stat, "@indicator": spec.code, "@unit": spec.raw_unit,
                        "@regionCode": "00000", "@regionRank": "2", "@cycle": "1", "@isSeasonal": spec.seasonal,
                        "@isProvisional": v, "$": x}} for p, x, v in points]
    data = {"TABLE_INF": {"STAT_NAME": [{"@code": spec.stat}]}, "CLASS_INF": {"CLASS_OBJ": classes},
            "RESULT_INF": {"TOTAL_NUMBER": str(len(cells))}, "DATA_INF": {"DATA_OBJ": cells}}
    return {"GET_STATS": {"RESULT": {"status": "0", "date": "2025-04-24"}, "STATISTICAL_DATA": data}}


class Client:
    def __init__(self, samples):
        self.issues = {}
        self.samples = {d.SPEC[m].code: v for m, v in samples.items()}

    def dashboard(self, endpoint, params):
        return self.samples[params["IndicatorCode"]]

    def dashboard_url(self, endpoint, params):
        return "https://dashboard.e-stat.go.jp/api/1.0/Json/" + endpoint + "?" + urlencode(params)

    def issue(self, key, message):
        self.issues[key] = message


class Dashboard(unittest.TestCase):
    def run_collect(self, samples, periods=1):
        client = Client(samples)
        rows = d.collect(client, set(samples) | {"JP-ETF"}, periods, AS_OF)
        return rows, client.issues

    def test_codes_and_japan_contract(self):
        metrics = set(d.SPEC) - {"JP-IP"}
        rows, issues = self.run_collect({m: payload(m) for m in metrics})
        self.assertFalse(issues)
        self.assertEqual(len(rows), 9)
        by_metric = {r["metric"]: r for r in rows}
        for m in metrics & jp_rules.SPEC.keys():
            r = by_metric[m]
            self.assertEqual((r["series"], r["unit"]), jp_rules.SPEC[m][:2])
            self.assertNotIn("released", r)
            self.assertIn("MetaGetFlg=Y", r["source"])
        self.assertIn("IsSeasonalAdjustment=2", by_metric["JP-UR"]["source"])
        self.assertEqual(by_metric["JP-FIXEDPAY"]["indicator"], "0302020001000030000")
        self.assertEqual(by_metric["JP-IMPORTJPY"]["indicator"], "0703060401000030010")
        self.assertEqual(by_metric["JP-IMPORTFX"]["indicator"], "0703060402000030010")
        self.assertEqual({r["metric"] for r in rows if r["role"] == "supplement"},
                         {"JP-FIXEDPAY", "JP-IMPORTJPY", "JP-IMPORTFX"})
        r = by_metric["GL-MONEY"]
        self.assertEqual((r["series"], r["unit"], r["value"], r["role"]), ("JP-M2", "十亿日元", "0.3", "input"))

    def test_same_response_ip_only_checks_adjacent_months(self):
        months = [("20250100", "100.1", "1"), ("20241200", "100", "0"), ("20250300", "110", "1")]
        rows, issues = self.run_collect({"JP-IP": payload("JP-IP", months)}, 3)
        self.assertIn("2025-02", issues["dashboard/JP-IP"])
        row, = rows
        self.assertEqual((row["period"], row["value"], row["status"]), ("2025-01", "0.1", "preliminary"))
        self.assertTrue(row["check_only"])
        self.assertEqual([p["value"] for p in row["components"]], ["100", "100.1"])
        self.assertEqual(row["base_year"], 2020)

    def test_calendar_cutoff_and_gaps(self):
        months = [("20241200", "9", "0"), ("20250100", "0", "0"), ("20250200", "***", "0"),
                  ("20250300", "-0.8", "1"), ("20250400", "-1.4", "1")]
        rows, issues = self.run_collect({"JP-WAGE": payload("JP-WAGE", months)}, 3)
        self.assertIn("2025-02", issues["dashboard/JP-WAGE"])
        self.assertEqual([(r["period"], r["value"], r["vintage"]) for r in rows],
                         [("2025-01", "0", "final"), ("2025-03", "-0.8", "flash")])

    def test_bad_cell_rejected_in_isolation(self):
        for key, value in (("@unit", "000"), ("@stat", "00450071"), ("@regionCode", "13100"),
                           ("@cycle", "2"), ("@regionRank", "3"), ("@isSeasonal", "1"), ("@time", "20251300"),
                           ("@isProvisional", "2"), ("@indicator", d.SPEC["JP-HHSPEND"].code),
                           ("$", "101"), ("$", "NaN")):
            with self.subTest(field=key, value=value):
                bad = payload("JP-UR")
                bad["GET_STATS"]["STATISTICAL_DATA"]["DATA_INF"]["DATA_OBJ"][0]["VALUE"][key] = value
                rows, issues = self.run_collect({"JP-UR": bad, "JP-HHSPEND": payload("JP-HHSPEND")})
                self.assertEqual([r["metric"] for r in rows], ["JP-HHSPEND"])
                self.assertIn("dashboard/JP-UR", issues)

    def test_metadata_drift_and_ambiguous_history(self):
        samples = {m: payload(m) for m in ("JP-IMPORTJPY", "JP-IMPORTFX", "JP-REALWAGE", "JP-REALCONS")}
        tables = {m: r["GET_STATS"]["STATISTICAL_DATA"] for m, r in samples.items()}

        def field(metric):
            return tables[metric]["CLASS_INF"]["CLASS_OBJ"][0]["CLASS"][0]

        field("JP-IMPORTJPY")["@name"] = d.SPEC["JP-IMPORTFX"].title
        field("JP-IMPORTFX")["@name"] = field("JP-IMPORTFX")["@name"].replace("2020", "2025")
        field("JP-REALWAGE")["TERM_DETAILS"]["TERM_DETAIL"][0]["$"] = "総合"
        tables["JP-REALCONS"]["RESULT_INF"]["TOTAL_NUMBER"] = "2"
        samples["JP-WAGE"] = payload("JP-WAGE", [("20250100", "1", "1"), ("20250100", "2", "0")])
        rows, issues = self.run_collect(samples)
        self.assertFalse(rows)
        self.assertEqual(len(issues), len(samples))
