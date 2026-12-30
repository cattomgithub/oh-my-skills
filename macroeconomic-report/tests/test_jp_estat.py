"""Offline, reduced e-Stat extracts. No application ID or saved user response."""
from datetime import datetime
import unittest

from scripts import jp_estat as e


AS_OF = datetime.fromisoformat("2026-12-30T12:00:00+09:00")
QUARTER = "2026000709"
NOV, DEC = "2026001111", "2026001212"


class Client:
    def __init__(self):
        self.metadata, self.data, self.issues, self.calls = {}, {}, {}, []

    def add(self, sid, stat, title, axes, cells):
        self.metadata[sid] = {
            "TABLE_INF": {"@id": sid, "STAT_NAME": {"@code": stat}, "UPDATED_DATE": "2026-12-25",
                          "TITLE": {"$": title}},
            "CLASS_INF": {"CLASS_OBJ": [
                {"@id": axis, "CLASS": [{"@code": k, "@name": v} for k, v in items.items()]}
                for axis, items in axes.items()]}}
        self.data[sid] = [dict(zip(["@" + k for k in axes] + ["@unit", "$"], row)) for row in cells]

    def meta(self, sid):
        return self.metadata[sid]

    def values(self, sid, params):
        self.calls.append((sid, params))
        return self.data[sid]

    def issue(self, key, message):
        self.issues[key] = message

    def search(self, params):
        self.calls.append(("search", params))
        return [meta["TABLE_INF"] for meta in self.metadata.values()]


def example():
    client = Client()
    client.add(e.REAL, "00100409", "実質季節調整系列 2020暦年基準",
               {"tab": {"13": "寄与度", "14": "前期比", "15": "前期比・年率"},
                "cat01": {"11": "国内総生産(支出側)", "31": "<参考>国内需要", "21": "財貨・サービス_純輸出"},
                "time": {QUARTER: "2026年7～9月期"}},
               [("14", "11", QUARTER, "％", "0.2"), ("15", "11", QUARTER, "％", "0.7"),
                ("13", "31", QUARTER, "％", "0.5"), ("13", "21", QUARTER, "％", "-0.3")])
    client.add(e.NOMINAL, "00100409", "名目季節調整系列 2020暦年基準",
               {"tab": {"11": "金額"},
                "cat01": {"11": "国内総生産(支出側)", "12": "民間最終消費支出", "16": "民間企業設備"},
                "time": {QUARTER: "2026年7～9月期"}},
               [("11", k, QUARTER, "10億円", v) for k, v in (("11", "100.0"), ("12", "54.3"), ("16", "15"))])
    client.add(e.CPI, "00200573", "消費者物価指数（2025年基準）",
               {"tab": {"3": "前年同月比"},
                "cat01": {"0001": "0001 総合", "0161": "0161 生鮮食品を除く総合",
                          "0178": "0178 生鮮食品及びエネルギーを除く総合"},
                "area": {"00000": "全国", "13100": "13100 東京都区部"},
                "time": {NOV: "2026年11月", DEC: "2026年12月", "2026000000": "2026年"}},
               [("3", "0161", "00000", NOV, "%", "2.6"), ("3", "0178", "00000", NOV, "%", "2.1"),
                ("3", "0161", "13100", DEC, "%", "2.4"), ("3", "0001", "13100", DEC, "%", "2.7"),
                ("3", "0161", "00000", DEC, "%", "-")])
    client.add(e.HOUSEHOLD, "00200561", "家計調査 二人以上の世帯 用途分類",
               {"tab": {"01": "金額"}, "cat01": {"059": "消費支出"},
                "cat02": {"03": "二人以上の世帯（2000年～）", "04": "勤労者世帯"},
                "area": {"00000": "全国"}, "time": {NOV: "2026年11月"}},
               [("01", "059", "03", "00000", NOV, "円", "250000")])
    return client


class EstatTest(unittest.TestCase):
    def test_gdp_separate_rates_and_same_period_raw_inputs(self):
        client = example()
        rows = e.collect(client, {"JP-GDP", "JP-ANNUAL", "JP-CONS", "JP-EQUIP"}, 1, AS_OF)
        self.assertEqual(client.issues, {})
        self.assertEqual(len(rows), 8)
        self.assertEqual([r["value"] for r in rows if r["role"] == "history"], ["0.2", "0.7"])
        self.assertEqual([(r["series"], r["unit"]) for r in rows if r["role"] == "input"][:2],
                         [("DOMESTIC", "百分点"), ("NET-EXPORTS", "百分点")])
        for m in ("JP-CONS", "JP-EQUIP"):
            num, total = [r for r in rows if r["metric"] == m]
            self.assertEqual((num["role"], num["unit"], total["series"]), ("input", "十亿日元", "GDP-SA"))
        self.assertTrue(all(r["period"] == "2026Q3" and "released" not in r and "vintage" not in r for r in rows))

    def test_cpi_region_lag_and_household_selection(self):
        client = example()
        metrics = {"JP-TOKYO", "JP-TOKYOCORE", "JP-CORE", "JP-CORECORE", "JP-HHSPEND"}
        rows = e.collect(client, metrics, 1, AS_OF)
        self.assertEqual(client.issues, {})
        self.assertEqual({r["metric"]: r["value"] for r in rows},
                         {"JP-TOKYO": "2.7", "JP-TOKYOCORE": "2.4", "JP-CORE": "2.6",
                          "JP-CORECORE": "2.1", "JP-HHSPEND": "250000"})
        self.assertEqual(client.calls[0][1]["cdTime"], NOV + "," + DEC)
        self.assertEqual(client.calls[1][1]["cdCat02"], "03")
        for r in rows:
            self.assertEqual(r["period"], "2026-12" if r["metric"].startswith("JP-TOKYO") else "2026-11")
            self.assertEqual(r["source"], "https://www.e-stat.go.jp/stat-search/database?statdisp_id=" + r["statsDataId"])

    def test_bad_metadata_units_and_duplicates_are_isolated(self):
        for problem in ("title", "edition", "stat", "unit", "classification", "duplicate"):
            with self.subTest(problem):
                client = example()
                meta = client.meta(e.CPI)
                info, cells = meta["TABLE_INF"], client.data[e.CPI]
                if problem == "title":
                    info["TITLE"]["$"] = "消費者物価指数 2020年基準"
                elif problem == "edition":
                    info["UPDATED_DATE"] = "2027-01-01"
                elif problem == "stat":
                    info["STAT_NAME"]["@code"] = "00200561"
                elif problem == "unit":
                    cells[0]["@unit"] = "円"
                elif problem == "classification":
                    meta["CLASS_INF"]["CLASS_OBJ"][0]["CLASS"][0]["@name"] = "前月比"
                else:
                    cells.append(cells[0])
                rows = e.collect(client, {"JP-CORE", "JP-HHSPEND"}, 1, AS_OF)
                self.assertEqual([r["metric"] for r in rows], ["JP-HHSPEND"])
                self.assertIn("estat/" + e.CPI, client.issues)

    def test_singleton_data_and_history_gap_never_shift_the_window(self):
        client = example()
        axes = client.meta(e.HOUSEHOLD)["CLASS_INF"]["CLASS_OBJ"]
        axes[0]["CLASS"] = axes[0]["CLASS"][0]
        client.data[e.HOUSEHOLD] = client.data[e.HOUSEHOLD][0]
        row, = e.collect(client, {"JP-HHSPEND"}, 1, AS_OF)
        self.assertEqual(row["period"], "2026-11")
        axes[-1]["CLASS"].append({"@code": "2026000909", "@name": "2026年9月"})
        client.data[e.HOUSEHOLD] = [client.data[e.HOUSEHOLD],
                                    {**client.data[e.HOUSEHOLD], "@time": "2026000909"}]
        row, = e.collect(client, {"JP-HHSPEND"}, 2, AS_OF)
        self.assertEqual(row["period"], "2026-11")
        self.assertIn("2026-10", client.issues["estat/JP-HHSPEND/HOUSEHOLD-2+"])

    def test_calendar_and_explicit_code_limit(self):
        self.assertIsNone(e.period("2026000000"))
        self.assertIsNone(e.period("2026000406"))
        self.assertEqual(list(e.calendar_window("2026Q1", 2, True)), ["2025Q4", "2026Q1"])
        self.assertEqual(list(e.calendar_window("2026-01", 2, False)), ["2025-12", "2026-01"])
        client = example()
        client.data[e.HOUSEHOLD] = []
        table = e.Table(client, e.HOUSEHOLD, "00200561", ("家計調査",), AS_OF)
        times = [str(i) for i in range(201)]
        table.timed_cells({}, times)
        self.assertEqual([len(p["cdTime"].split(",")) for _, p in client.calls], [100, 100, 1])

    def test_cpi_published_changes_preserve_the_prior_benchmark_in_a_base_year(self):
        client = example()
        meta = client.meta(e.CPI)
        meta["TABLE_INF"]["OPEN_DATE"] = "2026-12-20"
        meta["CLASS_INF"]["CLASS_OBJ"][-1]["CLASS"] = [
            {"@code": "2025001212", "@name": "2025年12月"}, {"@code": "2026000101", "@name": "2026年1月"}]
        client.data[e.CPI] = [
            {**client.data[e.CPI][0], "@time": code, "$": v} for code, v in (("2025001212", "1.8"), ("2026000101", "-0.2"))]
        rows = e.collect(client, {"JP-CORE"}, 2, AS_OF)
        self.assertEqual([r["base_year"] for r in rows], [2020, 2025])
        self.assertTrue(all(r["table_base_year"] == 2025 and r["yoy_basis"] == "published_by_base" for r in rows))
        self.assertTrue(all(r["open_date"] == "2026-12-20" and r["updated"] == "2026-12-25" for r in rows))
        self.assertEqual([r["value"] for r in rows], ["1.8", "-0.2"])

    def test_trade_uses_explicit_year_and_column_from_multiyear_table(self):
        client = Client()
        for sid, title, years, month in (
            ("0000000001", "(輸出1-12月：確定) 2021年～2025年", (2024, 2025), 12),
            ("0000000002", "輸出(1月：確報) 2026年", (2026,), 1),
        ):
            column = str(120 + month * 20)
            client.add(sid, "00350300", "貿易統計_全国分 概況品別国別表 " + title,
                       {"cat01": {"70000000": "7_機械類及び輸送用機器"}, "cat02": {column: f"{month}月_金額"},
                        "area": e.PARTNERS, "time": {f"{y}000000": f"{y}年" for y in years}},
                       [("70000000", column, partner, f"{years[-1]}000000", "千円", "100") for partner in e.PARTNERS])
        rows = e.collect(client, {"JP-EXPORT"}, 2, AS_OF)
        self.assertEqual(client.calls[1][1]["cdTime"], "2025000000")
        self.assertEqual(client.calls[1][1]["cdCat02"], "360")
        self.assertEqual([(r["period"], r["edition"]) for r in rows],
                         [("2025-12", "確定")] * 2 + [("2026-01", "確報")] * 2)
        client.data["0000000001"][0]["@time"] = "2024000000"
        rows = e.collect(client, {"JP-EXPORT"}, 2, AS_OF)
        self.assertEqual([r["period"] for r in rows], ["2026-01"] * 2)
        self.assertIn("2025-12", client.issues["estat/JP-EXPORT"])

    def test_only_trade_details_with_month_specific_editions(self):
        client = Client()
        for sid, direction, scope, item, label in (
            ("0000000008", "輸出", "1-11月：確報", "70000000", "7_機械類及び輸送用機器"),
            ("0000000009", "輸入", "1-10月：確報、11月：輸入9桁速報", "30000000", "3_鉱物性燃料"),
        ):
            client.add(sid, "00350300", f"貿易統計_全国分 概況品別国別表 {direction}({scope}) 2026年",
                       {"cat01": {item: label}, "cat02": {"320": "10月_金額", "340": "11月_金額"},
                        "area": e.PARTNERS, "time": {"2026000000": "2026年"}},
                       [(item, code, partner, "2026000000", "千円", "12345")
                        for code in ("320", "340") for partner in e.PARTNERS])
        rows = e.collect(client, {"JP-TRADE"}, 2, AS_OF)
        self.assertEqual(client.calls[0], ("search", {"statsCode": "00350300"}))
        self.assertEqual(client.issues, {})
        self.assertEqual(len(rows), 8)
        for row in rows:
            self.assertEqual((row["metric"], row["role"], row["unit"]), ("JP-TRADE", "detail", "千日元"))
            self.assertTrue(row["check_only"])
            provisional = row["period"] == "2026-11" and row["series"] == "IMPORT-DETAIL"
            self.assertEqual(row["vintage"], "provisional" if provisional else "detailed")
        client.meta("0000000009")["TABLE_INF"]["TITLE"]["$"] = "貿易統計_全国分 概況品別国別表 輸入(1-11月：速報)"
        self.assertEqual(e.collect(client, {"JP-IMPORT"}, 2, AS_OF), [])
        self.assertIn("estat/trade/JP-IMPORT", client.issues)
