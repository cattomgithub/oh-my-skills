"""Synthetic official-format extracts. No network or live market values required."""
from __future__ import annotations

import csv
import io
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from scripts import jp_sources as j, jp_tables as t, jp_surveys as surveys

AS_OF = "2025-05-20T11:30+09:00"
JGB = b"Interest Rate,,(Unit : %)\nDate,10Y,30Y\n2025/5/14,-0.1,2.4\n2025/5/15,0,2.5\n"
NK = b'Date of Data,Close,Open,High,Low\n"2025/05/19",100,101,105,99\n"2025/05/20",103,101,106,99\n'


def read(metrics, files, *options):
    reader = j.Reader(j.arguments(["--no-api","--as-of",AS_OF,"--metrics",*metrics,*options]))
    def get(url):
        if url not in files:
            raise OSError("not supplied")
        data = files[url]
        return data if isinstance(data,bytes) else data.encode()
    with patch.object(j,"fetch",side_effect=get), patch.object(j,"daily_file",side_effect=get):
        return reader.collect()


def gdp(kind, amount):
    table = [[kind,"単位:10億円"],[],["","国内総生産(支出側)","民間最終消費支出","","","","民間企業設備"],
             [],[],[],[],["2025/ 1- 3.",amount,35,"","","",16]]
    s = io.StringIO()
    csv.writer(s).writerows(table)
    return s.getvalue().encode("cp932")


class JapanSources(unittest.TestCase):
    def test_gdp_actual_and_shares_and_day_cutoff(self):
        base = j.ESRI+"2025/"
        entry = base+"qe251/gdemenuja.html"
        url = base+"toukei_2025.html"
        data = {url:'2025年5月16日 <a href="qe251/gdemenuja.html">統計</a>',
                entry:'<a href="tables/gaku-mk2511.csv">名目</a><a href="tables/ritu-jk2511.csv">実質</a>',
                base+"qe251/tables/gaku-mk2511.csv":gdp("名目季節調整系列","80"),
                base+"qe251/tables/ritu-jk2511.csv":gdp("実質季節調整系列(前期比)","-0.1")}
        wanted = ["JP-GDP","JP-CONS","JP-EQUIP"]
        result = read(wanted,data)
        self.assertEqual(result["missing"],[])
        rows = {r["series"]:r for r in result["rows"]}
        self.assertEqual(rows["CONS-SHARE"]["value"],"43.75")
        self.assertEqual(rows["EQUIP-SHARE"]["value"],"20.00")
        self.assertEqual(rows["REAL-QOQ"]["vintage"],"first")
        self.assertIn("JP-GDP",result["survey_search"])
        data[url] = data[url].replace("16日","20日")
        self.assertEqual(read(wanted,data)["missing"],sorted(wanted))
        with self.assertRaises(ValueError):
            list(t.gdp(gdp("実質季節調整系列(前期比)",1),"nritu-jk","2025Q1",1))

    def test_jgb_history_and_same_day_spread(self):
        usd = """<feed><properties><NEW_DATE>2025-05-14T00:00:00</NEW_DATE><BC_10YEAR>3.0</BC_10YEAR>
        </properties><properties><NEW_DATE>2025-05-16T00:00:00</NEW_DATE><BC_10YEAR>4.0</BC_10YEAR>
        </properties></feed>"""
        data = {j.FALLBACK["yields"]:JGB, j.TREASURY+"2025":usd}
        result = read(["JP-JGB10","JP-JGB30","XA-SPREAD"],data)
        self.assertFalse(result["missing"])
        spread, = [r for r in result["rows"] if r["metric"]=="XA-SPREAD"]
        self.assertEqual((spread["period"],spread["value"]),("2025-05-14","310.0"))
        self.assertIn("XA-SPREAD",result["issues"])
        self.assertIn(j.ROUTES["yields"],result["attempts"])
        data[j.ROUTES["yields"]] = JGB.replace(b"-0.1",b"0.1")
        self.assertIn("XA-SPREAD",read(["XA-SPREAD"],data)["missing"])

    def test_unauthorized_never_fetches_nikkei(self):
        args = j.arguments(["--metrics","XA-NIKKEI"])
        with patch.object(j,"fetch") as fetch:
            result = j.Reader(args).collect()
        fetch.assert_not_called()
        self.assertEqual(result["missing"],["XA-NIKKEI"])
        self.assertEqual(result["browser_tasks"],[])
        rows = read(["XA-NIKKEI"],{j.ROUTES["nikkei"]:NK},"--purpose","personal-education")["rows"]
        self.assertEqual([(r["period"],r["value"],r["access"]) for r in rows],
                         [("2025-05-19","100","personal-authorized")])
        html = "Historical Data (Nikkei 225) Date Open High Low Close May/19/2025 100 105 99 101"
        fallback = read(["XA-NIKKEI"],{j.rules.ARCHIVE:html},"--purpose","personal-education")
        self.assertEqual(fallback["rows"][0]["value"],"101")
        with self.assertRaises(ValueError):
            list(t.market(NK.replace(b"Close",b"Adjusted Close"),True))

    def test_partial_failure_offline_import_and_file_privacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/"copy.csv"
            file.write_bytes(NK)
            args = j.arguments(["--offline","--metrics","XA-NIKKEI","JP-IP","--as-of",AS_OF,
                                "--file",j.ROUTES["nikkei"],str(file),"--purpose","personal-education"])
            with patch.object(j,"fetch") as fetch:
                result=j.Reader(args).collect()
            fetch.assert_not_called()
            self.assertEqual(result["missing"],["JP-IP"])
            self.assertNotIn(tmp,str(result))
            self.assertTrue(result["needs_web_check"])
            self.assertEqual(result["evidence"][j.ROUTES["nikkei"]]["method"],"file")

    def test_cpi_labor_and_consumption(self):
        month = "2025年(令和7年)4月分 2025年5月16日公表 "
        raw = "全国 "+month+"(2) 生鮮食品を除く総合指数は101 前年同月比は1.1%の上昇 (3) 生鮮食品及びエネルギーを除く総合指数は99 前年同月比は0.1%の下落"
        self.assertEqual([r["value"] for r in t.price(raw.encode())],["1.1","-0.1"])
        with self.assertRaises(ValueError):
            list(t.price(raw.replace("全国","東京都区部").encode()))
        tokyo = "(1) 総合指数は100 前年同月比は0.1%の 上昇 "+raw.split("公表 ")[1]
        self.assertEqual([r["metric"] for r in t.price(tokyo.encode(),True,"東京都区部"+month)],
                         ["JP-TOKYO","JP-TOKYOCORE"])
        self.assertEqual(next(t.labor((month+"完全失業率(季節調整値)は2.5%").encode()))["value"],"2.5")
        text = ("Released on 15 May 2025 Expenditures for Two-or-more-person Households The average of monthly "
                "consumption expenditures per household for March 2025 was 105,000 yen, up 1.5% in nominal terms "
                "but down 0.2% in real terms from the previous year. (2) Workers 98,000 yen")
        self.assertEqual([r["value"] for r in t.household(text.encode())],["105000","-0.2"])

    def test_wage_and_production_sheet_columns(self):
        rows = {3:{"A":"5人以上"},4:{"C":"調 査 産 業 計"},6:{"D":"前年比","E":"実質前年比"},
                8:{"A":"現金給与総額"},9:{"A":"2024年12月","D":"2","E":"0.1"},
                10:{"A":"2025年1月","D":"2.2999999999999998","E":"-0.8"}}
        with patch.object(t,"sheet",return_value=rows):
            self.assertEqual([r["value"] for r in t.wages(b"","2025-01")],["2.0","0.1","2.3","-0.8"])
            rows[6]["E"]="前年比"
            with self.assertRaises(ValueError):
                list(t.wages(b"","2025-01"))
        rows={1:{"A":"速報"},4:{"C":"Production"},6:{"C":"Seasonally Adjusted Index"},
              8:{"C":"%Change From Previous Month(Quarter)"},10:{"A":"2025000103","C":"99"},
              11:{"A":"2025000303","C":"-0.5"}}
        with patch.object(t,"sheet",return_value=rows):
            self.assertEqual(next(t.production(b"","2025-03",True))["value"],"-0.5")
            with self.assertRaises(ValueError):
                next(t.production(b"","2025-03",False))

    def test_rengo_ocr_and_sample_separation(self):
        body = ("2025春季生活闘争 第1回 平均賃金方式で回答を引き出した 1,120 組合の加重平均（規模計）は "
                "16,030 円・5.00％、賃上げ分が明確にわかる 913 組合の賃上げ分（規模計）は12,200円・3.45％")
        with patch.object(t,"pdf",return_value="Press Release"), patch.object(t,"native_pdf",return_value=body):
            rows = list(t.shunto(b"%PDF",2025,1))
        self.assertEqual([(r["metric"],r["value"],r["sample"],r["scan"]) for r in rows],
                         [("JP-PAY","5.00","1120",True),("JP-BASE","3.45","913",True)])
        with self.assertRaises(ValueError):
            list(t.shunto(body.encode(),2025,2))

    def test_quarterly_intervention_and_zero_notice(self):
        zero = "English 令和7年5月9日 令和7年3月29日～令和7年4月26日における外国為替平衡操作額 0円"
        self.assertEqual(next(t.fxintervention(zero.encode()))["start"],"2025-03-29")
        q = ("English 令和7年5月9日 令和7年1月～令和7年3月期における外国為替平衡操作額 1兆500億円 "
             "実施日 金額 売買通貨 令和7年2月13日 1兆500億円 米ドル売り 日本円買い")
        rows = list(t.fxintervention(q.encode()))
        self.assertEqual([(r["series"],r["value"]) for r in rows],[("QUARTER","10500"),("DAILY","10500")])
        with self.assertRaises(ValueError):
            list(t.fxintervention(q.replace("500","400",1).encode()))

    def test_policy_and_fund_plan_do_not_replace_sales(self):
        text = ("March 18, 2025 Bank of Japan The Bank will encourage the uncollateralized overnight call rate "
                "to remain at around 0.75 percent. The sales of ETFs set the pace of sales at about 100 billion yen "
                "per year (on a book value basis). at the MPM held today, the Bank decided to sell its ETF holdings, "
                "and set the pace of sales at about 200 billion yen per year (on a book value basis). "
                "The change will be implemented in April 2025.")
        rate,plan = t.policy(text.encode())
        self.assertEqual(rate["value"],"0.75")
        self.assertEqual((plan["role"],plan["value"],plan["effective"]),("input","200","2025-04"))
        bal = ("Bank of Japan Accounts (April 30, 2025) May 2, 2025 Bank of Japan Assets (thousand yen) "
               "Pecuniary trusts (index-linked exchange-traded funds held as trust property) 3 103,000")
        self.assertEqual(next(t.holdings(bal.encode()))["value"],"103000")
        with self.assertRaises(ValueError):
            next(t.holdings(bal.replace("April 30","April 20").encode()))

    def test_trade_individual_status_and_balance(self):
        text = ("December 25, 2024 Release Ministry of Finance Trade Statistics Value of Exports and Imports "
                "November 2024 (Exports:Detailed Data;Imports:Provisional(HS-code Basis)) "
                "Total ( Census, not seasonally adjusted ) (Unit: millions of YEN, % ) "
                "Exports 100 80 25.0 Imports 150 200 △25.0 Balance △50")
        rows=list(t.trade(text.encode()))
        self.assertEqual([r["value"] for r in rows],["25.0","-25.0","-50"])
        self.assertEqual([r["status"] for r in rows],["verified","preliminary","preliminary"])
        with self.assertRaises(ValueError):
            list(t.trade(text.replace("△50","50").encode()))

    def test_survey_eastern_day_and_no_headline_substitution(self):
        text = """THE GLOBAL WEEK AHEAD
May 9, 2025
Country Date Time Indicator Period Consensus Latest
JN 05-15 19:50 GDP (q/q) 1Q P -0.1 0.4
JN 05-15 19:30 National CPI (y/y) Apr 2.6 2.2
JN 05-15 19:30 National CPI Ex Fresh Food (y/y) Apr 2.1 2.0
Rate Current Rate Next Meeting Scotia's Forecasts Consensus Forecasts
Bank of Japan – Policy Rate 0.25 May 14, 2025 0.75 0.50"""
        leads = list(surveys.week(text.encode(),date(2025,5,9)))
        self.assertEqual([(r["metric"],r["period"],r["value"]) for r in leads],
                         [("JP-GDP","2025Q1","-0.1"),("JP-CORE","2025-04","2.1"),("JP-RATE","2025-05-14","0.50")])
        self.assertEqual(leads[0]["scheduled_day"],"2025-05-16")
        self.assertIn("frozen",leads[0]["requires_check"])

    def test_checked_public_survey(self):
        s = ("metric,period,series,value,unit,agency,source,sample,method,frozen,released,first_release\n"
             "JP-CORE,2025-04,JP-EX-FRESH,2.1,%,Public poll,https://www.reuters.com/markets/,16,median,"
             "2025-05-11T12:00+09:00,2025-05-12T17:00+09:00,2025-05-16T08:30+09:00\n")
        first = {("JP-CORE","2025-04"):dict(id="A",publication_day="2025-05-16",value="2.3")}
        def check(text):
            return next(surveys.checked(text.encode(),first,datetime.fromisoformat(AS_OF),lambda _:True))
        self.assertEqual(check(s)["surprise_pp"],"0.2")
        for bad in [s.replace("05-11","05-13"),s.replace("05-12","05-16"),s.replace("JP-EX-FRESH","HEADLINE"),
                    s.replace("median","unknown")]:
            with self.assertRaises(ValueError):
                check(bad)

    def test_tankan_large_di_only_and_capex_revision_column(self):
        data = """Tankan Summary (March 2025)
April 1, 2025
Large Enterprises
Actual result Forecast Actual result Forecast
Changes Changes Changes Changes Changes Changes
Manufacturing 11 9 10 -1 14 4 20 18 26 6 24 -2 1234
Nonmanufacturing 13 15 12 -1 11 -1 30 28 34 4 29 -5 1234
All industries
Fixed Investment including Land Purchasing Expenses
FY 2024 FY 2025
Large Manufacturing 1.0 -2.0 4.5 -
Enterprises Nonmanufacturing 2.0 1.0 6.5 -
All industries 2.0 -1.0 5.1 -"""
        rows = list(t.tankan(data.encode()))
        self.assertEqual([r["value"] for r in rows],["10","14","12","11","5.1"])
        self.assertEqual(rows[-1]["horizon"],"FY2025")
        with self.assertRaises(ValueError):
            list(t.tankan(data.replace("10 -1 14","10 -2 14").encode()))

    def test_fiscal_and_forecast_distinguish_raw_measures(self):
        text = ("一般会計財政収支 5年度においては、GDP成長率はプラス1.2%であり、税収等は、前年度から"
                "2.1兆円増加して71.4兆円となっている。また、財政経費は、前年度から2.0兆円増加して99.7兆円となっている。")
        rows=list(t.fiscal(text.encode(),2023))
        self.assertEqual([r["value"] for r in rows],["71.4","99.7"])
        with self.assertRaises(ValueError):
            list(t.fiscal(text.encode(),2022))
        text = ("January 31, 2025 Bank of Japan Outlook for Economic Activity and Prices "
                "Real GDP CPI Fiscal 2024 +0.1 to +0.6 [+0.4] +1.9 to +2.1 [+2.0] "
                "Fiscal 2025 +1.0 to +1.9 [+1.7]")
        rows=list(t.forecast(text.encode()))
        self.assertEqual([(r["horizon"],r["value"]) for r in rows],[("FY2024","0.4"),("FY2025","1.7")])

    def test_plan_and_actual_are_separate(self):
        body = ("Quarterly Schedule of Outright Purchases of Japanese Government Bonds (Competitive Auction Method) "
                "(January-March 2025) Monthly purchase size (100 million yen) 計 22,000 end")
        plans = list(t.bond_plan(body.encode()))
        self.assertEqual([r["period"] for r in plans],["2025-01","2025-02","2025-03"])
        self.assertTrue(all(r["role"]=="input" for r in plans))
        sheet = {9:{"B":"(March, 2025)"},11:{"F":"(100 million yen)"},12:{"E":"Figures","F":"Previous year"},
                 24:{"D":"Outright purchases of JGBs4","E":"21500","F":"30500"}}
        with patch.object(t,"sheet",return_value=sheet):
            self.assertEqual(next(t.bonds(b"","2025-03"))["value"],"21500")
            with self.assertRaises(ValueError):
                next(t.bonds(b"","2025-04"))

    def test_spring_round_survives_scan_failure(self):
        url = j.ROUTES["rengo"].format(year=2025)
        index = ('第2回回答集計（2025年3月25日集計、3月26日公表）<a href="kaito/press_no2.pdf">総括表</a>'
                 '第1回回答集計（2025年3月11日集計、3月12日公表）<a href="kaito/press_no1.pdf">総括表</a>')
        body = ("2025春季生活闘争 第2回 平均賃金方式で回答を引き出した 1,120 組合の加重平均（規模計）は "
                "16,030 円・5.00％、賃上げ分が明確にわかる 913 組合の賃上げ分は12,200円・3.45％")
        result = read(["JP-BASE","JP-PAY"],{url:index, url+"kaito/press_no2.pdf":body})
        self.assertEqual(result["missing"],[])
        self.assertEqual(len(result["rows"]),2)
        self.assertIn("press_no1.pdf",result["browser_tasks"][0]["source"])
        self.assertEqual(result["rows"][0]["publication_day"],"2025-03-26")


    def test_ecb_fallback_keeps_order_and_requires_quote_verification(self):
        xml = '<Cube><Cube time="2025-05-19"><Cube currency="USD" rate="1.1"/><Cube currency="JPY" rate="165"/></Cube></Cube>'
        output = read(["XA-USDJPY"],{j.ECB:xml})
        a,b,c = output["rows"]
        self.assertEqual((a["series"],b["series"],c["value"]),("EURJPY","EURUSD","150"))
        self.assertEqual(c["inputs"],[a["id"],b["id"]])
        self.assertIn("XA-USDJPY",output["issues"])
        self.assertNotIn("released",c)
        self.assertEqual(read(["XA-USDJPY"],{j.ECB:xml.replace("JPY","USD")})["missing"],["XA-USDJPY"])

    def test_daily_csv_uses_no_login_and_no_redirect(self):
        with patch.object(j.subprocess,"run") as command:
            command.return_value.stdout = NK
            self.assertEqual(j.daily_file(j.rules.DAILY+"en.csv"),NK)
            params = command.call_args.args[0]
            self.assertIn("-q",params)
            self.assertNotIn("-L",params)
            with self.assertRaises(ValueError):
                j.daily_file(j.rules.DAILY+"jp.csv?token=private")
            self.assertEqual(command.call_count,1)

