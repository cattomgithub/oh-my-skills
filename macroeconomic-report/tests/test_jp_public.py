"""Synthetic files for the anonymous Japan paths, scope, timing and audit contract."""
import json
import unittest
from datetime import date
from unittest.mock import patch

from report_samples import row, scope
from scripts import jp_public as p, jp_rules, jp_sources as j, jp_tables as t, validate_report
from test_cn_research import attrs
from test_macro_metrics import extended_sample
import test_macro_metrics as metrics


MACHINE = p.CAO+"juchu/2024/2412chouki-1.xlsx"
MACHINE_PAGE = MACHINE.replace("chouki-1.xlsx", "juchu.html")
INDEX = p.CAO+"di/0120ci.xlsx"
WATCH_PAGE = "https://www5.cao.go.jp/keizai3/2025/0110watcher/menu.html"
WORKBOOK = p.DOWNLOAD+"000000001234&fileKind=0"


def sheets(raw, name):
    if name == "季調・月次":
        return {2: {"D": "主要需要者別受注額(季調系列・月次)", "P": "(単位:100万円)"},
                4: {"H": "民 需"}, 5: {"J": "(船舶・電力"}, 6: {"J": "を除く)"},
                10: {"B": "2024", "C": "12", "J": "123456.12345000001", "N": "777"}}
    if name == "指数 Indexes":
        return {1: {"D": "CI指数", "E": "CI指数"}, 3: {"D": "先行指数", "E": "一致指数"},
                6: {"D": "2020=100", "E": "2020=100"},
                7: {"A": "2024001111", "B": "2024", "C": "11", "D": "101.2", "E": "99.8"}}
    if name.startswith("分野別"):
        current = "現状" in name
        kind = "現状" if current else "先行き"
        rows = {2: {"B": f"景気の{kind}判断(方向性)DI"}, 4: {"D": "合計"},
                7: {"B": "2024年ネン", "C": "1", "D": "50"},
                8: {"C": "12", "D": "49.4" if current else "52"}}
        if current:
            rows[1] = {"B": "全国の分野別DIの推移(季節調整値)"}
        return rows
    if name == "bm02-1 (3)":
        return {4: {"I": "2020年基準消費者物価指数"}, 6: {"I": "財・サービス分類指数(全国)"},
                7: {"H": "月次,前年同月比(%)"}, 9: {"X": "0220", "Y": "0242"}, 10: {"X": "サービス"},
                13: {"X": "前年同月比"}, 14: {"X": "%"},
                30: {"H": "2024001212", "J": "00000", "K": "全国", "C": "03", "X": "2.2", "Y": "4"}}
    if name.startswith("2．"):
        return {1: {"A": "2."+p.TABLES["JP-PROFIT"][1]}, 2: {"I": "(単位 百万円)"},
                3: {"D": "合計"}, 50: {"A": "経常利益", "D": "-300", "E": "85"}}
    if name.startswith("8．"):
        return {1: {"A": "8."+p.TABLES["JP-ACTCAPEX"][1]}, 2: {"I": "(単位 百万円)"},
                3: dict(zip("DEFGI", ["土地", "その他の有形固定資産", "建設仮勘定", "無形固定資産", "計"])),
                4: {"A": "合計"}, 6: {"C": "新設額", "D": "1", "E": "20", "F": "6", "G": "7", "I": "34"},
                11: {"B": "6年3月末残高"}, 53: {"A": "無形固定資産欄の新設額は、ソフトウェアのみである"}}
    raise AssertionError(name)


def portal(metric, fid):
    if metric in p.TABLES:
        name = "法人企業統計調査/四半期別調査 調査年月 2023年度1~3月期 公開(更新)日 2024-06-03 EXCEL 統計表 "
        name += " ".join(p.TABLES[metric])
    else:
        name = ("2020年基準消費者物価指数/月報 調査年月2024年12月 公開(更新)日 2025-01-16 "
                "EXCEL 統計表2-1財・サービス分類指数(全国) 月次")
    return (f'<article class="stat-resource_list-item">{name}'
            f'<a href="/stat-search/file-download?statInfId={fid}&amp;fileKind=0">EXCEL</a></article>')


def files():
    fixtures = {
        p.MACH: f'<a href="{MACHINE}">長期系列 主要需要者別機械受注額</a>',
        MACHINE_PAGE: "令和6年12月実績 令和7年1月17日",
        MACHINE: "xlsx",
        p.CI: f'令和6(2024)年11月分 改訂 系列 (令和7(2025)年1月20日) <a href="{INDEX}">長期系列(CI指数)</a>',
        INDEX: "xlsx",
        p.WATCH: f'季節調整値 <a href="{p.WATCH_FILE}">全国の分野・業種別</a>',
        p.WATCH_LIST: f'<a href="{WATCH_PAGE}">12月</a>',
        WATCH_PAGE: "令和6年12月調査(令和7年1月10日公表)",
        p.WATCH_FILE: "xlsx",
    }
    for i, metric in enumerate([*p.TABLES, "JP-SERVICECPI"]):
        fid = f"{1234+i:012}"
        fixtures[p.DIRECTORIES[metric]] = portal(metric, fid)
        fixtures[p.DOWNLOAD+fid+"&fileKind=0"] = "xlsx"
    return fixtures


def run_files(metrics, source, day="2025-02-01T10:00+09:00"):
    args = j.arguments(["--no-api", "--metrics", "JP-UR", "--periods", "1", "--as-of", day,
                        "--supplements", *metrics])
    def get(url):
        if url not in source:
            raise OSError("unavailable")
        return source[url].encode()
    with patch.object(j, "fetch", side_effect=get), patch.object(t, "sheet", side_effect=sheets), \
            patch.object(j.jp_series, "collect", side_effect=AssertionError("unexpected API")):
        return j.Reader(args).collect()


class PublicJapan(unittest.TestCase):
    check_html = metrics.MetricTests.check_html

    def test_all_seven_without_registration_and_exact_periods(self):
        result = run_files(p.DIRECTORIES, files())
        self.assertFalse(result["missing_supplements"])
        rows = {r["series"]: r for r in result["supplement_releases"]}
        self.assertEqual({s: r["value"] for s, r in rows.items()}, {
            "MACH": "123456.12345", "LEAD": "101.2", "COINC": "99.8", "SERVICECPI": "2.2",
            "WATCH": "49.4", "WATCH-OUTLOOK": "52.0", "PROFIT": "-300",
            "CAPEX-TOTAL": "34", "CAPEX-SOFTWARE": "7", "ACTCAPEX": "27"})
        self.assertEqual(rows["ACTCAPEX"]["period"], "2024Q1")
        self.assertEqual(rows["ACTCAPEX"]["inputs"], [rows[s]["id"] for s in ("CAPEX-TOTAL", "CAPEX-SOFTWARE")])
        self.assertEqual(rows["PROFIT"]["period"], "2024Q1")
        for r in rows.values():
            if r["source_type"] != "derived":
                self.assertEqual(r["access"], "free-anonymous")
                self.assertTrue(validate_report.public_source(r["metric"], r["role"], "public",
                                                              [r["source"], r["directory"]]))
        self.assertEqual(len(jp_rules.LOW_PRIORITY), 7)
        self.assertEqual(len(jp_rules.FOCUS), 7)
        self.assertNotIn("JP-COINC", jp_rules.FOCUS)
        self.assertIn("常规降权", result["research"]["JP-COINC"])
        self.assertIn("重点", result["research"]["JP-MACH"])

    def test_partial_failure_and_after_cutoff_only_block_affected_workbooks(self):
        data = files()
        data.pop(MACHINE)
        result = run_files(p.DIRECTORIES, data, "2025-01-20T12:00+09:00")
        self.assertEqual(result["missing_supplements"], ["JP-COINC", "JP-LEAD", "JP-MACH"])
        self.assertEqual({t["metrics"][0] for t in result["browser_tasks"]},
                         {*result["missing_supplements"], "JP-UR"})
        only = run_files(["JP-COINC"], files())
        self.assertEqual(set(only["evidence"]), {p.CI, INDEX})
        self.assertEqual([r["series"] for r in only["supplement_releases"]], ["COINC"])

    def test_wrong_coverage_base_edition_and_unit(self):
        for name, parse, idx, key, value in [
                ("季調・月次", lambda: p.machinery(b"", "2024-12", 1), 5, "J", "(船舶"),
                ("指数 Indexes", lambda: p.indexes(b"", "2024-11", 1, {"JP-LEAD"}), 6, "D", "2015=100"),
                ("bm02-1 (3)", lambda: p.service(b"", "2024-12", 1, 2020), 30, "J", "13100"),
                ("bm02-1 (3)", lambda: p.service(b"", "2024-12", 1, 2020), 7, "H", "月次,前月比(%)"),
                ("8．", lambda: p.corporate(b"", "2024Q1", "JP-ACTCAPEX", "4"), 6, "G", "40"),
                ("2．", lambda: p.corporate(b"", "2024Q1", "JP-PROFIT", "3"), 2, "I", "(単位 億円)"),
                ("分野別（現状）", lambda: p.watchers(b"", "2024-12", 1), 2, "B", "景気の現状判断(水準)DI")]:
            sample = sheets(b"", name)
            sample[idx][key] = value
            with self.subTest(name=name), patch.object(t, "sheet", return_value=sample), self.assertRaises(ValueError):
                list(parse())
        with patch.object(t, "sheet", side_effect=sheets), self.assertRaises(ValueError):
            list(p.watchers(b"", "2025-01", 1))

    def test_public_evidence_cannot_be_a_generic_or_mismatched_link(self):
        for m, pair in [("JP-MACH", [MACHINE, MACHINE_PAGE]), ("JP-LEAD", [INDEX, p.CI]),
                        ("JP-ACTCAPEX", [WORKBOOK, p.DIRECTORIES["JP-ACTCAPEX"]])]:
            self.assertTrue(validate_report.public_source(m, "input", "public", pair))
            for bad in [pair[:1], pair[1:], [pair[0], p.WATCH], [pair[0]+"&x=1", pair[1]], pair[::-1]]:
                self.assertFalse(validate_report.public_source(m, "input", "public", bad))

    def test_capex_handoff_recomputes_same_file_without_a_personal_grant(self):
        m = "JP-ACTCAPEX"
        def component(key, name, n):
            raw = row(key, m, key, "2024Q1", n, "百万日元", "input", series=name, public_url=WORKBOOK,
                      released="2024-06-03 14:59:59 UTC")
            return attrs(raw, vintage="000000001234").replace(
                "</a>", f'</a><a href="{p.DIRECTORIES[m]}">季度目录</a>')
        a = component("Sum", "CAPEX-TOTAL", 34)
        b = component("Software", "CAPEX-SOFTWARE", 7)
        result = attrs(row("Capex", m, "投资", "2024Q1", 27, "百万日元", "history", series="ACTCAPEX",
                           inputs="Sum Software", released="2024-06-03 14:59:59 UTC"), vintage="000000001234")
        sample = extended_sample([], [a, b, result]).replace(json.dumps(scope()), json.dumps(dict(scope(), supplements=[m])))
        self.check_html(sample)
        self.check_html(sample.replace(">27百万日元", ">28百万日元"), "incorrect Japanese")
        self.check_html(sample.replace("000000001234", "000000001239", 1), "matching edition")
        self.check_html(sample.replace("CAPEX-SOFTWARE", "ACTCAPEX"), "original inputs")
