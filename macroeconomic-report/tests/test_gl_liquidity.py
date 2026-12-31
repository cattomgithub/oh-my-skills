"""Synthetic BIS, central-bank and FRED documents. No live data or credentials needed."""
from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import gl_liquidity as g


def zipped(name, content):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr(name, content)
    return buffer.getvalue()


def packet(rows, name="WS_CBTA"):
    columns = ["FREQ", "REF_AREA", "COMP_METHOD", "UNIT_MEASURE", "CURRENCY", "TRANSFORMATION",
               "TIME_PERIOD", "OBS_VALUE"] if name == "WS_CBTA" else [
                   "FREQ", "REF_AREA", "CURRENCY", "COLLECTION", "TIME_PERIOD", "OBS_VALUE"]
    buf = io.StringIO()
    writer = csv.writer(buf)
    tail = (["COLLECTION"] if name == "WS_CBTA" else []) + ["UNIT_MULT", "OBS_STATUS"]
    writer.writerow(["STRUCTURE_ID", *(c + ":Label" for c in columns + tail)])
    for row in rows:
        writer.writerow([f"BIS:{name}(1.0): Test", *row, "A: Normal"])
    return zipped(name + "_csv_flat.csv", buf.getvalue())


def assets(p, omit=()):
    units = [("US", "XDC", "USD"), ("CN", "USD", "_Z"), ("XM", "USD", "_Z"), ("JP", "USD", "_Z")]
    return [["Q" if "Q" in p else "M", country, "B", unit, ccy, "B", p, n, "E", "6"]
            for (country, unit, ccy), n in zip(units, [1001, 1001, 1001, 1002]) if country not in omit]


def fx():
    return packet([["M", country, ccy, agg, "2025-10", value, 0] for country, ccy, agg, value in [
        ("JP", "JPY", "A", "1"), ("JP", "JPY", "E", "100"), ("CN", "CNY", "E", "7"),
        ("DE", "EUR", "E", "1"), ("XM", "EUR", "E", "0.8")]], "WS_XRU")


def request(files, metric=g.ASSETS, n=1, quarterly=False, cutoff="2025-11-29T14:00:00+08:00"):
    with tempfile.TemporaryDirectory() as tmp:
        paths = {}
        for i, (url, raw) in enumerate(files.items()):
            path = Path(tmp)/str(i)
            path.write_bytes(raw if isinstance(raw, bytes) else raw.encode())
            paths[url] = path
        obj = SimpleNamespace(as_of=datetime.fromisoformat(cutoff), metrics=[metric], periods=n, files=paths,
                              allow_quarterly=quarterly, offline=True)
        with patch.object(g.policy_data, "fetch") as fetch:
            result = g.collect(obj)
            fetch.assert_not_called()
        assert tmp not in json.dumps(result)
        return result


def current(result):
    return [r for r in result["rows"] if r["role"] == "current"]


JP = json.dumps(dict(STATUS=200, PARAMETER=dict(DB="MD02"), NEXTPOSITION=None, RESULTSET=[
    dict(SERIES_CODE="MAM1NAM2M2MO", NAME_OF_TIME_SERIES="M2/Average Amounts Outstanding/Money Stock",
         FREQUENCY="MONTHLY", UNIT="100 million yen", LAST_UPDATE=20251110,
         VALUES=dict(SURVEY_DATES=[202510], VALUES=[10000]))]))
EU = ("KEY,TIME_PERIOD,OBS_VALUE,OBS_STATUS,ADJUSTMENT,DATA_TYPE,COLLECTION,UNIT,UNIT_MULT\n"
      "BSI.M.U2.N.V.M30.X.1.U2.2300.Z01.E,2025-10,8000,P,N,1,E,EUR,6\n")
CN = ('<title>2025年10月金融统计数据报告</title><span id="shijian">2025-11-10 15:30:00</span>'
      '<p>10月末，广义货币（M2）余额0.07万亿元，同比增长1%。</p>')
CN_URL = g.PBC + "116225/20251110120000/index.html"
US = "observation_date,M2NS\n2025-10-01,10\n"
SOURCES = {g.M2NS: US, g.M3: EU, g.JP_API: JP, CN_URL: CN, g.XRU: fx()}


class TestLiquidity(unittest.TestCase):
    def test_assets_and_incomplete_month_calendar_window(self):
        # Additional national EUR and unadjusted values must not enter the aggregate.
        monthly = assets("2025-07") + assets("2025-09") + assets("2025-10", {"CN"})
        monthly.extend([["M", "US", "B", "USD", "_Z", "B", "2025-09", 999, "E", 9],
                        ["M", "CN", "B", "USD", "_Z", "N", "2025-10", 999, "E", 9],
                        ["M", "DE", "B", "USD", "_Z", "B", "2025-09", 999, "E", 9]])
        body = '<a href="/static/bulk/WS_CBTA_csv_flat.zip"><time>15 Nov 2025</time></a>'
        result = request({g.CBTA: packet(monthly), g.BIS: body}, n=2)
        total, = current(result)
        self.assertEqual((total["period"], total["value"]), ("2025-09", "4.01"))
        self.assertEqual(total["inputs"], ["L1", "L2", "L3", "L4"])
        self.assertEqual(total["released"], "2025-11-15T23:59:59+01:00")
        self.assertEqual(result["rows"][0]["source_series"], "M.US.B.XDC.USD.B")
        self.assertEqual({r["period"] for r in result["rows"]}, {"2025-09", "2025-10"})
        self.assertIn("2025-08", result["issues"][g.ASSETS])
        self.assertEqual(result["evidence"][g.CBTA]["method"], "file")
        self.assertEqual(len(result["evidence"][g.CBTA]["sha256"]), 64)

    def test_pending_editions_and_stale_common_period_are_explicit(self):
        result = request({g.CBTA:packet(assets("2025-09")+assets("2025-10", {"CN"}))})
        info = result["coverage"][g.ASSETS]
        self.assertEqual((info["latest_component_period"],info["latest_common"]), ("2025-10","2025-09"))
        self.assertTrue(info["newer_incomplete"])
        self.assertIsNone(info["latest_fully_timed"])
        review, = result["time_review"]
        self.assertEqual(review["sha256"],result["evidence"][g.CBTA]["sha256"])
        self.assertEqual(review["released"],"")

    def test_quarterly_requires_explicit_permission_and_no_common_month(self):
        rows = assets("2025-Q2") + assets("2025-Q3") + assets("2025-09", {"US"})
        self.assertFalse(current(request({g.CBTA: packet(rows)})))
        result = request({g.CBTA: packet(rows)}, quarterly=True, n=2)
        self.assertEqual({r["period"] for r in result["rows"]}, {"2025Q2", "2025Q3"})
        self.assertEqual(current(result)[0]["period"], "2025Q3")
        result = request({g.CBTA: packet(rows + assets("2025-08"))}, quarterly=True)
        self.assertEqual(current(result)[0]["period"], "2025-08")

    def test_no_newer_vintage_or_incomplete_period(self):
        link = '<a href="/static/bulk/WS_CBTA_csv_flat.zip"><time>30 Nov 2025</time></a>'
        self.assertFalse(request({g.BIS: link, g.CBTA: packet(assets("2025-09"))})["rows"])
        self.assertFalse(request({g.CBTA: packet(assets("2025-11"))})["rows"])
        self.assertFalse(current(request({g.CBTA: packet(assets("2025-09")*2)})))

    def test_full_money_basket_with_missing_release_time_flagged(self):
        result = request(SOURCES, g.MONEY)
        total, = current(result)
        self.assertEqual(total["value"], "40.00")
        self.assertEqual(total["status"], "preliminary")
        self.assertNotIn("released", total)
        self.assertIn("公开日", result["issues"][g.MONEY])
        parts = result["rows"][:-1]
        self.assertEqual([r["series"] for r in parts], list(g.BASKETS[g.MONEY]))
        self.assertEqual([r["id"] for r in parts], total["inputs"])
        self.assertEqual(parts[0]["source_type"], "secondary")
        self.assertEqual([r["value"] for r in parts[-3:]], ["7", "0.8", "100"])
        self.assertTrue(all(r["access"] == "free-anonymous" for r in parts))
        for r in parts:
            r["released"] = "2025-11-11T05:00:00+00:00"
        parts[-1]["released"] = "2025-11-11T15:00:00+09:00"
        self.assertEqual(g.calculate(g.MONEY, parts)["released"], parts[-1]["released"])
        for change in (dict(value="0"),dict(unit="%"),dict(role="current"),dict(id=parts[0]["id"]),
                       dict(period="2025-09"),dict(released="2025-11-11T00:00:00")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                g.calculate(g.MONEY, parts[:-1]+[parts[-1] | change])

    def test_missing_components_preserved_without_substitution(self):
        for url, bad in ((g.M2NS, US.replace("M2NS","M2SL")), (g.JP_API, JP.replace("MAM1N","MAM1X")),
                         (g.M3, EU.replace(",N,1,",",Y,1,")), (CN_URL, CN.replace("余额","同比")),
                         (g.XRU, b"<html>Access denied</html>")):
            with self.subTest(url=url):
                result = request(SOURCES | {url: bad}, g.MONEY)
                self.assertFalse(current(result))
                self.assertIn(url, result["attempts"])
                self.assertTrue(result["rows"] and result["browser_tasks"])
        result = request(SOURCES, g.MONEY, cutoff="2025-11-10T08:00:00+08:00")
        self.assertFalse(current(result))
        self.assertFalse(any(r["series"] in ("CN-M2", "JP-M2") for r in result["rows"]))

    def test_pbc_excel_october_and_japanese_pdf_fallback(self):
        rows = [{"A":"货币供应量"}, {"H":"单位：亿元人民币"}, {"A":"项目 Item","B":"2025.01","C":"2025.1"},
                {"_row":"8","A":"货币和准货币（M2）","B":"817.1","C":"700.5"}]
        raw = zipped("xl/workbook.xml", '<workbook><sheets><sheet name="货币"/></sheets></workbook>')
        with patch.object(g.policy_tables, "excel_rows", return_value=rows):
            out = list(g.pbc_book(raw))
        self.assertEqual([(r["period"],r["value"]) for r in out], [("2025-01","81.71"),("2025-10","70.05")])
        annual = g.PBC + "116319/2025ntjsj/"
        sheet_url = "https://www.pbc.gov.cn/diaochatongjisi/attachDir/2025/11/123456.xlsx"
        money_page = annual + "hbtjgl/index.html"
        docs = {g.CHINA: f'<a href="{annual}index.html">2025年统计数据</a>'.encode(),
                annual+"index.html": f'<a href="{money_page}">货币统计概览</a>'.encode(),
                money_page: f'<tr><td>货币供应量</td><td><a href="{sheet_url}">xls</a></td></tr>'.encode(),
                sheet_url: raw}
        reader = g.Reader(SimpleNamespace(offline=False, files={}, periods=1,
                                          as_of=datetime.fromisoformat("2025-11-28T15:00:00+08:00")))
        with patch.object(g.policy_tables, "excel_rows", return_value=rows), \
             patch.object(g.policy_data, "fetch", side_effect=docs.__getitem__):
            reader.china()
        self.assertEqual(reader.parts["CN-M2"]["2025-10"]["source"], sheet_url)
        self.assertEqual(set(reader.evidence), set(docs))
        text = ("Money Stock (Preliminary Figures for October 2025) FOR RELEASE: 8:50 a.m. November 10, 2025 "
                "M2 M3 (Average amounts outstanding, trillions of yen) 2025 / 9 r 0.9 1.1 10 1.0 1.2")
        sources = {u:v for u,v in SOURCES.items() if u != g.JP_API}
        result = request(sources | {g.BOJ+"ms2510.pdf":text}, g.MONEY)
        self.assertEqual(current(result)[0]["value"], "40.00")
        self.assertEqual(result["rows"][3]["released"], "2025-11-10T08:50:00+09:00")

    def test_h6_uses_second_m2_and_safe_anchors(self):
        table = ("Release Date: November 20, 2025 Money Stock Measures. Billions of dollars "
                 "<table><tr><th>Date</th><th>Seasonally adjusted</th><th>Not seasonally adjusted</th></tr>"
                 "<tr><th>M1</th><th>M2</th><th>Monetary base</th><th>M1</th><th>M2</th></tr>"
                 "<tr><td>Oct. 2025</td>"+"".join(f"<td>{i}</td>" for i in range(1,11))+"</tr></table>")
        self.assertEqual(next(g.h6(table.encode()))["value"], "7")
        self.assertEqual(g.report_month("2025年前三季度金融统计数据报告"),"2025-09")
        for url in (g.JP_API+"&appId=private", g.JP_API.replace("https:", "http:"),
                    CN_URL.replace("gov.cn", "gov.cn.bad"), g.M2NS.replace("M2NS","M2SL")):
            self.assertFalse(g.allowed(url))

    def test_fred_dated_table_and_cutoff(self):
        pairs = {"Series ID":"M2NS", "Release":"H.6 Money Stock Measures", "Frequency":"Monthly",
                 "Seasonal Adjustment":"Not Seasonally Adjusted", "Units":"Billions of Dollars",
                 "Last Updated":"2025-11-20 12:01 PM CST"}
        table = "<table>" + "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k,v in pairs.items())
        table += ("</table><table><tr><th>DATE</th><th>VALUE</th></tr>"
                  "<tr><th>2025-10-01</th><td>10</td></tr></table>")
        result = request(SOURCES | {g.FRED_TABLE: table}, g.MONEY)
        self.assertEqual(result["rows"][0]["released"], "2025-11-20T12:01:00-06:00")
        self.assertNotIn(g.M2NS, result["evidence"])
        result = request(SOURCES | {g.FRED_TABLE: table}, g.MONEY, cutoff="2025-11-20T12:00:00-06:00")
        self.assertFalse(current(result))
        self.assertNotIn(g.M2NS, result["evidence"])

    def test_missing_or_malformed_source_does_not_attempt_other_metrics(self):
        result = request({})
        self.assertEqual(list(result["attempts"]),[g.CBTA])
        self.assertFalse(result["rows"])
        self.assertEqual(set(g.catalog()), {g.ASSETS,g.MONEY})
        self.assertTrue(all(g.allowed(url) for c in g.catalog().values() for url in c["public_pages"]))


if __name__ == "__main__":
    unittest.main()
