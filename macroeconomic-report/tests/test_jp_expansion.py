"""Small synthetic e-Stat cubes for optional Japanese indicators."""
from datetime import datetime
import unittest

from scripts import jp_expansion as jp, jp_rules


AS_OF = datetime.fromisoformat("2026-03-20T16:00+09:00")
MONTHS = {"2025001212": "2025年12月", "2026000101": "2026年1月", "2026000202": "2026年2月"}


class Client:
    def __init__(self):
        self.metadata, self.values_by_id, self.issues, self.queries = {}, {}, {}, {}

    def table(self, sid, code, title, **axes):
        self.metadata[sid] = {
            "TABLE_INF": {"@id": sid, "STAT_NAME": {"@code": code}, "TITLE": {"$": title},
                          "UPDATED_DATE": "2026-03-10"},
            "CLASS_INF": {"CLASS_OBJ": [
                {"@id": axis, "CLASS": [{"@code": k, "@name": name} for k, name in items.items()]}
                for axis, items in axes.items()]}}
        self.values_by_id[sid] = []

    def add(self, sid, amount, unit="", **dims):
        cell = {"$": amount, "@unit": unit, **{"@" + k: v for k, v in dims.items()}}
        self.values_by_id[sid].append(cell)
        return cell

    def meta(self, sid):
        return self.metadata[sid]

    def values(self, sid, params):
        if sid in self.queries:
            raise AssertionError("multiple requests for one table")
        self.queries[sid] = params
        return [r for r in self.values_by_id[sid] if r["@time"] in params["cdTime"].split(",")]

    def issue(self, key, message):
        self.issues[key] = message


def machinery(c, values):
    sid = "0003355222"
    c.table(sid, "00100401", "主要需要者別機械受注額(原系列・季調系列、月次)", tab={"100": "金額"},
            cat01={"160": "民間需要（船舶・電力を除く）"}, cat02={"100": "季調系列"}, time=MONTHS)
    for time, n in zip(MONTHS, values):
        c.add(sid, n, "100万円", tab="100", cat01="160", cat02="100", time=time)


class JapanExpansion(unittest.TestCase):
    def test_machinery_recomputes_adjacent_months_with_explicit_inputs(self):
        c = Client()
        machinery(c, ["2000", "2001", "2100"])
        rows = jp.collect(c, {"JP-MACH", "JP-GDP"}, 2, AS_OF)
        self.assertFalse(c.issues)
        self.assertEqual(c.queries, {"0003355222": dict(cdTab="100", cdCat01="160", cdCat02="100",
                                                        cdTime=",".join(MONTHS))})
        self.assertEqual([(r["series"], r["period"], r["value"]) for r in rows],
                         [("MACH", "2026-01", "2001"), ("MACH-MOM", "2026-01", "0.1"),
                          ("MACH", "2026-02", "2100"), ("MACH-MOM", "2026-02", "4.9")])
        self.assertEqual(rows[1]["source_type"], "derived")
        self.assertIs(rows[1]["check_only"], True)
        self.assertEqual(rows[1]["components"][0]["period"], "2025-12")
        self.assertTrue(all(r["role"] == "supplement" and "released" not in r for r in rows))
        self.assertFalse(jp.METRICS.intersection(jp_rules.SPEC))
        self.assertEqual(len(jp.METRICS), 7)

    def test_gap_never_bridged_or_backfilled_and_later_editions_excluded(self):
        c = Client()
        machinery(c, ["2", "-", "4"])
        row, = jp.collect(c, {"JP-MACH"}, 2, AS_OF)
        self.assertEqual((row["period"], row["series"]), ("2026-02", "MACH"))
        self.assertIn("2026-01", c.issues["JP-MACH"])
        self.assertIn("JP-MACH-MOM/2026-02", c.issues)
        c = Client()
        machinery(c, ["1", "2", "4"])
        self.assertFalse(jp.collect(c, jp.METRICS, 1, datetime.fromisoformat("2026-02-28T15:00+09:00")))
        self.assertFalse(c.queries)

    def test_ci_is_not_di_and_rebased_values_rejected(self):
        c = Client()
        sid = "0003446461"
        c.table(sid, "00100406", "長期系列", tab={"100": "ＣＩ指数", "120": "DI指数"},
                cat01={"100": "先行指数", "110": "一致指数"}, time=MONTHS)
        c.add(sid, "50", "%", tab="120", cat01="100", time="2026000202")
        c.add(sid, "120.1", "2020年＝100", tab="100", cat01="100", time="2026000202")
        c.add(sid, "99.1", "2015年=100", tab="100", cat01="110", time="2026000202")
        lead, = jp.collect(c, {"JP-LEAD", "JP-COINC"}, 1, AS_OF)
        self.assertEqual((lead["series"], lead["value"]), ("LEAD", "120.1"))
        self.assertEqual(c.queries[sid], dict(cdTab="100", cdCat01="100,110", cdTime="2026000202"))
        self.assertIn("JP-COINC", c.issues)

    def test_watch_directional_di_both_horizons(self):
        c = Client()
        sid = "0003348423"
        c.table(sid, "00100001", "季節調整値 全国の分野・業種別ＤＩの推移", tab={"140": "ＤＩ"},
                cat01={"100": "合計"}, cat02={"100": "景気の現状判断（方向性）",
                                            "110": "景気の先行き判断（方向性）",
                                            "120": "景気の現状判断（水準）"}, time=MONTHS)
        for k in ["100", "110", "120"]:
            c.add(sid, str(int(k) // 2), tab="140", cat01="100", cat02=k, time="2026000202")
        rows = jp.collect(c, {"JP-WATCH"}, 1, AS_OF)
        self.assertFalse(c.issues)
        self.assertEqual([(r["series"], r["value"]) for r in rows], [("WATCH", "50"), ("WATCH-OUTLOOK", "55")])

    def test_national_service_cpi_excludes_annual_and_tokyo(self):
        c = Client()
        sid = "0004052037"
        c.table(sid, "00200573", "消費者物価指数（2025年基準）", tab={"3": "前年同月比"},
                cat01={"0220": "0220 サービス"}, area={"00000": "全国", "13100": "東京都区部"},
                time={**MONTHS, "2025000000": "2025年"})
        for p, a, n in [("2025000000", "00000", "2.0"), ("2025001212", "00000", "0.2"),
                        ("2026000101", "00000", "-0.1"),
                        ("2026000202", "13100", "1.1"), ("2026000202", "00000", "-")]:
            c.add(sid, n, "％", tab="3", cat01="0220", area=a, time=p)
        before, row = jp.collect(c, {"JP-SERVICECPI"}, 2, AS_OF)
        self.assertEqual((before["base_year"], row["base_year"]), (2020, 2025))
        self.assertEqual(before["table_base_year"], 2025)
        self.assertEqual((row["period"], row["value"]), ("2026-01", "-0.1"))
        self.assertEqual(c.queries[sid]["cdArea"], "00000")

    def test_unadjusted_nonfinancial_corporates_excluding_software(self):
        c = Client()
        sid = "0003060191"
        c.table(sid, "00350600", "金融業、保険業以外の業種(原数値)",
                cat01={"086": "経常利益(当期末)", "225": "ソフトウェアを除く設備投資(当期末新設固定資産)"},
                cat02={"104": "全産業（除く金融保険業）"}, cat03={"26": "全規模"},
                time={"20254": "2025年10-12月", "20251": "2025年1 - 3 月"})
        for k in ["086", "225"]:
            c.add(sid, "2,000", "百万円", cat01=k, cat02="104", cat03="26", time="20254")
        rows = jp.collect(c, {"JP-PROFIT", "JP-ACTCAPEX"}, 1, AS_OF)
        self.assertFalse(c.issues)
        self.assertEqual(c.queries[sid], dict(cdCat01="086,225", cdCat02="104", cdCat03="26", cdTime="20254"))
        self.assertEqual([r["series"] for r in rows], ["PROFIT", "ACTCAPEX"])
        self.assertTrue(all(r["period"] == "2025Q4" and r["value"] == "2000" for r in rows))
        self.assertIn("剔除软件", rows[1]["basis"])

    def test_changed_category_or_duplicate_rejected(self):
        for mode in ["category", "duplicate"]:
            c = Client()
            machinery(c, ["2", "3", "4"])
            if mode == "category":
                c.meta("0003355222")["CLASS_INF"]["CLASS_OBJ"][2]["CLASS"][0]["@name"] = "原系列"
            else:
                cells = c.values_by_id["0003355222"]
                cells.append(cells[-1])
            self.assertFalse(jp.collect(c, {"JP-MACH"}, 1, AS_OF))
            self.assertTrue(c.issues)
