"""Synthetic Japanese supplementary releases. No live requests or credentials."""
from datetime import date
import unittest
from unittest.mock import patch

from scripts import jp_rules, jp_sources, jp_supplement_releases as releases
from scripts.validate_report import public_source


CGPI = """Bank of Japan Research and Statistics Department FOR RELEASE 8:50 A.M.
 Monday, February 10, 2025 Monthly Report on the Corporate Goods Price Index
 ( Preliminary Figures for January 2025 )
 Import Price Index CY2020 = 100, %
 2024/ Dec. 0.0 1.0 2.0 3.0 4.0 5.0 6.0 7.0 r 8.0 9.0 -10.0 11.0
 2025/ Jan. Preliminary Figures 0.1 1.1 2.1 3.1 4.1 5.1 6.1 7.1 8.1 9.1 -10.1 11.1
 Notes: Yearly change Yen basis Contract currency basis Yen basis Contract currency basis"""
REPORT = releases.CGPI.replace("index.htm", "cgpi2501.pdf")
WAGE = "https://www.mhlw.go.jp/toukei/itiran/roudou/monthly/r07/2501r/"
BOOK = WAGE + "xls/2501t01r.xlsx"


def pay_rows(flash=False):
    return {3: {"A": "(事業所規模5人以上)"}, 4: {"C": "調 査 産 業 計"}, 6: {"D": "前年比"},
            7: {"D": "%"}, 8: {"A": "現 金 給 与 総 額"}, 26: {"A": "2025年1月", "D": "99"},
            27: {"A": "きまって支給する給与"}, 28: {"A": "2024年", "D": "98"},
            43: {"A": "2024年11月", "D": "2.1"}, 44: {"A": "12月", "D": "1.7"},
            45: {"A": "2025年1月" + ("(速報)" if flash else ""), "C": "105.1", "D": "1", "E": "-0.4"},
            46: {"A": "所定内給与"}, 50: {"A": "2025年1月", "D": "33"}}


def collect(selected, as_of="2025-03-28T13:00+09:00"):
    args = jp_sources.arguments(["--as-of", as_of, "--metrics", "JP-UR", "--periods", "2",
                                 *(["--supplements"] + selected if selected else [])])
    reader = jp_sources.Reader(args)
    files = {
        releases.CGPI: f'Feb. 10, 2025 January 2025 <a href="{REPORT}">PDF</a>',
        REPORT: CGPI,
        reader.routes["wages"]: f'<a href="{WAGE}2501r.html">1月確報</a>',
        WAGE + "2501r.html": f'2025(令和7)年1月分結果確報 2025(令和7)年3月5日 <a href="{BOOK}">表</a>',
        BOOK: "xlsx",
    }
    with (patch.object(jp_sources, "fetch", side_effect=lambda u: files[u].encode()),
          patch.object(releases.t, "sheet", return_value=pay_rows())):
        rows = releases.collect(reader)
    return rows, reader


class SupplementOriginals(unittest.TestCase):
    def test_wage_block_versions_and_5_employee_cutoff(self):
        with patch.object(releases.t, "sheet", return_value=pay_rows(True)):
            previous, latest = releases.fixedpay(b"", "2025-01", True, 2)
            self.assertEqual((previous["value"], previous["period"], previous["vintage"]), ("1.7", "2024-12", "final"))
            self.assertEqual((latest["value"], latest["vintage"]), ("1.0", "flash"))
            with self.assertRaises(ValueError):
                list(releases.fixedpay(b"", "2025-01", False, 2))
        for incorrect in [{3: {"A": "規模15人以上"}}, {27: {"A": "所定内給与"}}, {6: {"D": "実質前年比"}}]:
            with patch.object(releases.t, "sheet", return_value=pay_rows() | incorrect), self.assertRaises(ValueError):
                list(releases.fixedpay(b"", "2025-01", False, 2))

    def test_import_prices_use_yoy_not_mom_or_exports(self):
        rows, reader = collect(["JP-IMPORTFX", "JP-IMPORTJPY"])
        self.assertFalse(reader.rows or reader.attempts or reader.issues)
        self.assertEqual(set(reader.evidence), {releases.CGPI, REPORT})
        self.assertEqual([(r["period"], r["series"], r["value"], r["status"]) for r in rows], [
            ("2024-12", "IMPORTJPY", "8.0", "revised"), ("2024-12", "IMPORTFX", "-10.0", "verified"),
            ("2025-01", "IMPORTJPY", "8.1", "preliminary"), ("2025-01", "IMPORTFX", "-10.1", "preliminary")])
        self.assertTrue(all(r["role"] == "history" and r["base_year"] == 2020 and
                            r["released"] == "2025-02-10T08:50:00+09:00" for r in rows))
        self.assertEqual([r["series"] for r in collect(["JP-IMPORTFX"])[0]], ["IMPORTFX", "IMPORTFX"])

    def test_edition_base_and_column_mismatch(self):
        for bad in [CGPI.replace("CY2020", "CY2015"), CGPI.replace("January", "December"),
                    CGPI.replace("10, 2025", "11, 2025"), CGPI.replace("8.1 ", ""), CGPI.replace("Yen", "USD")]:
            with self.assertRaises(ValueError):
                list(releases.imports(bad.encode(), "2025-01", date(2025, 2, 10), {"JP-IMPORTJPY"}, 1))

    def test_scope_cutoffs_and_no_fetch_for_unrelated_supplements(self):
        for metrics in [[], ["JP-COINC"]]:
            rows, reader = collect(metrics)
            self.assertFalse(rows or reader.evidence or reader.attempts)
        self.assertFalse(collect(["JP-IMPORTJPY"], "2025-02-10T08:49+09:00")[0])
        self.assertTrue(collect(["JP-IMPORTJPY"], "2025-02-10T08:50+09:00")[0])
        self.assertFalse(collect(["JP-FIXEDPAY"], "2025-03-05T12:00+09:00")[0])
        rows, reader = collect(["JP-FIXEDPAY"])
        self.assertNotIn(releases.CGPI, reader.evidence)
        self.assertEqual(rows[-1]["released"], "2025-03-05T23:59:59+09:00")
        self.assertTrue(all(public_source(r["metric"], r["role"], "public", [r["source"]]) for r in rows))
        self.assertTrue(jp_rules.source_ok("JP-IMPORTFX", "history", "public", [REPORT]))
        self.assertFalse(jp_rules.source_ok("JP-IMPORTFX", "history", "public", [BOOK]))
        self.assertFalse(jp_rules.source_ok("JP-FIXEDPAY", "history", "public", [BOOK.replace("t01r", "t01p")]))
