"""Keep separate release editions within one reference-period window."""
from datetime import datetime
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import quote

from scripts import jp_sources as jp, jp_tables as t


def reader(files, periods=2, cutoff="2025-12-30T15:00+09:00"):
    result = jp.Reader(SimpleNamespace(as_of=datetime.fromisoformat(cutoff), metrics=list(jp.rules.SPEC),
                                       periods=periods, offline=False, files={}))

    def fetch(url):
        if url not in files:
            raise OSError("no fixture")
        return files[url].encode()

    result.get = fetch
    # Use the real read() release-time checks without storing files.
    result.evidence = {u: {"retrieved": cutoff} for u in files}
    return result


class VintageTests(unittest.TestCase):
    def test_original_wage_final_does_not_erase_a_later_revision(self):
        root = "https://www.mhlw.go.jp/toukei/itiran/roudou/monthly/r07/"
        files = {jp.ROUTES["wages"]: ""}
        for month in ("09", "10"):
            path = root + f"25{month}r/"
            files[jp.ROUTES["wages"]] += f'<a href="{path}index.html">月報</a>'
            files[path+"index.html"] = (f'2025(令和7)年{int(month)+1}月20日 '
                                        f'<a href="25{month}t01r.xlsx">表</a>')
            files[path+f"25{month}t01r.xlsx"] = month

        def wages(raw, period, flash):
            yield t.obs("JP-WAGE", period, "2.2", "CASH-YOY")
            if period == "2025-10":
                yield t.obs("JP-WAGE", "2025-09", "2.3", "CASH-YOY")
        with patch.object(t, "wages", side_effect=wages):
            r = reader(files)
            r.wages()
            self.assertEqual({(x["release_period"], x["value"]) for x in r.rows
                              if x["period"] == "2025-09"}, {("2025-09", "2.2"), ("2025-10", "2.3")})

    def test_wages_each_release_and_cutoff(self):
        root = "https://www.mhlw.go.jp/toukei/itiran/roudou/monthly/r07/"
        files = {jp.ROUTES["wages"]: ""}
        for suffix, day in (("r", 22), ("p", 8)):
            path = root + f"2510{suffix}/"
            files[jp.ROUTES["wages"]] += f'<a href="{path}index.html">月報</a>' * 2
            files[path+"index.html"] = f'2025(令和7)年11月{day}日 <a href="2510t01{suffix}.xlsx">表</a>'
            files[path+f"2510t01{suffix}.xlsx"] = suffix

        def sheet(raw, name):
            flash = raw == b"p"
            return {3: {"A": "5人以上"}, 4: {"C": "調査産業計"}, 6: {"D": "前年比", "E": "実質前年比"},
                    8: {"A": "現金給与総額"}, 9: {"A": "2025年9月", "D": "1", "E": "-0.5"},
                    10: {"A": "10月(速報)" if flash else "10月", "D": "2" if flash else "3", "E": "0"}}

        with patch.object(t, "sheet", side_effect=sheet):
            r = reader(files, 1)
            r.wages()
            self.assertEqual({(x["vintage"], x["value"]) for x in r.rows if x["metric"] == "JP-WAGE"},
                             {("final", "3.0"), ("flash", "2.0")})
            self.assertEqual(len(r.rows), 4)
            early = reader(files, 1, "2025-11-22T11:00+09:00")
            early.wages()
            self.assertEqual([x["vintage"] for x in early.rows], ["flash", "flash"])
            with self.assertRaises(ValueError):
                list(t.wages(b"p", "2025-10", False))

    def test_esri_first_second_and_comparable_revised_history(self):
        root = jp.ESRI+"2025/"
        files = {root+"toukei_2025.html": ""}
        for quarter, stage, day in ((1, 1, 10), (1, 2, 20), (2, 1, 10), (2, 2, 20)):
            path = root + f"qe25{quarter}" + ("_2/" if stage == 2 else "/")
            files[root+"toukei_2025.html"] += f'2025年{quarter*3+2}月{day}日<a href="{path}gdemenuja.html">GDP</a>'
            table = f"tables/ritu-jk25{quarter}{stage}.csv"
            files[path+"gdemenuja.html"] = f'<a href="{table}">GDP</a>' * 2
            files[path+table] = ("実質季節調整系列(前期比)\n\n,国内総生産(支出側)\n\n\n\n\n"
                                 f"2025/1-3.,{quarter}{stage}\n" + (f"4-6.,{stage}\n" if quarter == 2 else ""))
        r = reader(files)
        r.esri()
        self.assertEqual(len(r.rows), 5)
        self.assertEqual({(x["vintage"], x["value"]) for x in r.rows if x["period"] == "2025Q1"},
                         {("first", "11"), ("second", "12"), ("revised", "22")})
        early = reader(files, 2, "2025-08-20T10:00+09:00")
        early.esri()
        self.assertEqual([x["value"] for x in early.rows if x["vintage"] == "revised"], ["21"])
        self.assertTrue(early.issues)

    def test_tokyo_archive_months_and_prior_base(self):
        listing = jp.STAT + "files?layout=dataset&toukei=00200573&cycle=1&query=" + quote("中分類指数 東京都区部 月次")
        files = {listing: ""}
        for month in (10, 11):
            files[listing] += (f'<article class="stat-resource_list-item">調査年月2025年{month}月'
                               f'公開（更新）日2025-{month+1}-25 中分類指数(東京都区部) 月次 '
                               f'<a href="file-download?statInfId={month}&fileKind=0"></a></article>')
            files[jp.STAT+f"file-download?statInfId={month}&fileKind=0"] = str(month)

        def sheet(raw, name):
            self.assertEqual(name, "bm01-2 (3)")
            n = int(raw)
            rows = {4: {"I": "2025年基準消費者物価指数"}, 6: {"I": "中分類指数(東京都区部)"},
                    7: {"H": "月次,前年同月比(%)"}, 8: {"H": "注) 最新月の数値は速報値である。"},
                    10: {"M": "0001", "N": "0161"}, 11: {"M": "総合", "N": "生鮮食品を除く総合"},
                    14: {"M": "前年同月比", "N": "前年同月比"}, 15: {"M": "%", "N": "%"}}
            for i in [n, n+1]:
                rows[100+i] = {"H": f"202500{i}{i}", "J": "13100", "K": "東京都区部",
                               "M": "2.1", "N": "1.5" if i == n else "1.8"}
            return rows

        with patch.object(t, "sheet", side_effect=sheet):
            r = reader(files)
            r.prices(True)
            self.assertEqual(len(r.rows), 6)
            self.assertEqual({(x["vintage"], x["value"]) for x in r.rows
                              if x["metric"] == "JP-TOKYOCORE" and x["period"] == "2025-11"},
                             {("flash", "1.8"), ("final", "1.5")})
            self.assertEqual({x["base_year"] for x in r.rows}, {2020})
            early = reader(files, 1, "2025-12-25T11:00+09:00")
            early.prices(True)
            self.assertEqual({x["period"] for x in early.rows}, {"2025-11"})
            with self.assertRaises(ValueError):
                list(t.tokyo_history(b"11", "2025-10", 2))

    def test_trade_months_partial_exclusion_and_distinct_publications(self):
        root = "https://www.customs.go.jp/toukei/shinbun/trade-st_e/2025/"
        files = {jp.ROUTES["trade"]: "".join(f'<a href="{root}2025{x}e.html">release</a>'
                                            for x in ("112", "115", "115", "106", "111"))}
        titles = {"4": "Provisional", "5": "Exports:Detailed Data;Imports:Provisional(HS-code Basis)",
                  "6": "Detailed Data", "7": "Fixed Annual"}
        template = ("December {day}, 2025 Release Ministry of Finance Value of Exports and Imports {month} 2025 ({title}) "
                    "Total ( Census, not seasonally adjusted ) (Unit: millions of YEN, % ) "
                    "Exports 100 80 25.0 Imports 150 200 △25.0 Balance △50")
        for mo, month, ids in (("11", "November", "45"), ("10", "October", "456")):
            for edition in ids:
                files[root+"2025"+mo+edition+"e.xml"] = template.format(
                    day=int(edition)*4, month=month, title=titles[edition])
        r = reader(files)
        r.trade()
        self.assertEqual(len(r.rows), 15)
        self.assertEqual({(x["period"], x["edition"]) for x in r.rows if x["metric"] == "JP-TRADE"},
                         {("2025-11", "4"), ("2025-11", "5"), ("2025-10", "4"), ("2025-10", "5"), ("2025-10", "6")})
        self.assertFalse(r.attempts)
        early = reader(files, 1, "2025-12-19T10:00+09:00")
        early.trade()
        self.assertEqual([x["edition"] for x in early.rows], ["4"] * 3)

        def observed(title):
            return list(t.trade(template.format(day=20, month="October", title=title).encode()))

        self.assertEqual({x["vintage"] for x in observed("Fixed Annual")}, {"revised"})
        with self.assertRaises(ValueError):
            observed("First 20 days Provisional")

    def test_industrial_output_deduplicates_by_month_and_vintage(self):
        files = {jp.ROUTES["production"]: ""}
        for doc, label, day in (("1", "確報", 21), ("1", "確報", 21), ("2", "速報", 8)):
            files[jp.ROUTES["production"]] += (f"公開（更新）日&nbsp;</span>2025-12-{day:02} "
                                               f"statInfId={doc}&fileKind=0 鉱工業（生産・出荷・在庫）指数 2025年11月分{label}")
            files[jp.STAT+f"file-download?statInfId={doc}&fileKind=0"] = label

        def sheet(raw, name):
            return {1: {"A": raw.decode()}, 4: {"C": "Production"}, 6: {"C": "Seasonally Adjusted Index"},
                    8: {"C": "%Change From Previous Month"}, 15: {"A": "2025001111", "C": "1.2"}}

        with patch.object(t, "sheet", side_effect=sheet):
            r = reader(files, 1)
            r.production()
            self.assertEqual([x["vintage"] for x in r.rows], ["final", "flash"])
            early = reader(files, 1, "2025-12-18T11:00+09:00")
            early.production()
            self.assertEqual([x["vintage"] for x in early.rows], ["flash"])
