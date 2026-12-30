"""Offline Japanese scope, ledger, regional grant and recomputation regression tests."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from report_samples import row, scope
from scripts import codex_collect, jp_calculate, jp_rules, jp_sources, policy_rules, report_record, validate_report
from test_cn_research import attrs, personal
from test_macro_metrics import extended_sample
import test_macro_metrics as metrics

GDP = "https://www.esri.cao.go.jp/jp/sna/data/"
BOJ = "https://www.boj.or.jp/en/statistics/boj/other/acmai/release/"
MIC = "https://www.stat.go.jp/data/cpi/sokuhou/tsuki/index-z.html"
QUOTE = "2025-02-06T15:30:00+09:00"


def raw_value(label, metric, period, value, unit, series, url, **kwargs):
    return attrs(row(label, metric, metric, period, value, unit, role="input", public_url=url, series=series),
                 **kwargs)


class JapanAudit(unittest.TestCase):
    check_html = metrics.MetricTests.check_html

    def test_catalog_and_frozen_prompts(self):
        self.assertEqual(set(jp_sources.catalog()), {m for m in validate_report.read_catalogue() if m.startswith("JP-")})
        self.assertEqual(len(jp_sources.catalog()), 30)
        self.assertEqual({m for m in validate_report.SURVEY_METRICS if m.startswith("JP-")}, jp_rules.SURVEYS)
        self.assertEqual((jp_rules.EXTRAS | jp_rules.SPEC.keys()) & policy_rules.PERSONAL_GRANTS, {"XA-NIKKEI"})
        plan = dict(scope(), purpose="personal-education", metrics=["JP-GDP","JP-ETF"], critical=[])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            task = codex_collect.prepare_handoff(task="Japan", question="日本经济如何变化？", scope=plan,
                lock=report_record.freeze("Japan","日本经济如何变化？",plan), work_dir=path)
            self.assertIn("references/jp-research.md", task["relevant_refs"])
            handoff = path/"codex-handoff"
            cli = (handoff/"prompt-cli.md").read_text()
            desk = (handoff/"prompt-desktop.md").read_text()
            self.assertIn("jp_sources.py",cli)
            self.assertIn("jp_calculate.py",cli)
            self.assertIn("ETF-BOOK-DECREASE",desk)
            for prompt in (cli, desk):
                self.assertIn("survey-grade", prompt)
                self.assertIn("ETF-BOOK-DECREASE", prompt)
                self.assertIn("EURJPY", prompt)
            self.assertIn("NK225",desk)
            self.assertNotIn(tmp,desk)
            manifest = ["--manifest",str(handoff/"manifest.json")]
            args = jp_sources.arguments(manifest)
            self.assertTrue({"JP-GDP","JP-ETF","XA-NIKKEI"} <= set(args.metrics))
            self.assertEqual(args.purpose, "personal-education")
            for params in (["--purpose","general"], ["--as-of",QUOTE], ["--metrics","JP-PAY"]):
                with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                    jp_sources.arguments(manifest+params)

    def test_nikkei_personal_grant_is_bound_to_instrument_and_source(self):
        url = jp_rules.DAILY+"en.csv"
        level = attrs(row("K", "XA-NIKKEI", "日经", "2025-02-06", 38100, "点", "input",
                          series="NK225", public_url=url), quoted=QUOTE)
        self.check_html(extended_sample([], [level]), "Nikkei 225 authorization")
        grant = level.replace("free-anonymous","personal-authorized")
        self.check_html(extended_sample([], [grant]), "personal authorization")
        sample = personal([], [grant])
        self.check_html(sample)
        self.check_html(sample.replace(url, url.replace("average","volatility")), "specified public source")
        self.check_html(sample.replace(url, "https://www.boj.or.jp/en/"), "Nikkei 225 authorization")
        self.check_html(sample.replace('series="NK225"', 'series="TOPIX"'), "Tokyo close")
        self.check_html(sample.replace(QUOTE,QUOTE.replace("15:30","15:00")), "Tokyo close")
        self.assertFalse(validate_report.public_source("JP-GDP","consensus","secondary",[url]))
        self.assertFalse(validate_report.public_source("JP-IP","current","public",
                                                      ["https://www.e-stat.go.jp/api/1?appId=x"]))

    def test_quarterly_shares_are_computed_from_same_vintage(self):
        for m, s in jp_calculate.SHARES.items():
            inputs = [raw_value(k,m,"2024Q4",v,"十亿日元",series,GDP,vintage="revised")
                      .replace('data-status="verified"', 'data-status="revised"').replace("已核验", "修订值")
                      for k,v,series in (("Left",1,s),("Right",3,"GDP-SA"))]
            share = attrs(row("Result",m,"占比","2024Q4","33.33","%",status="revised",
                              series=jp_calculate.OUTPUT[m],inputs="Left Right"),vintage="revised")
            html = extended_sample([m],inputs+[share])
            self.check_html(html)
            self.check_html(html.replace("33.33%", "33.34%"), "incorrect Japanese derived")
            self.check_html(html.replace('vintage="revised"','vintage="second"',1), "same period")
            self.check_html(html.replace('series="GDP-SA"', 'series="GDP-NSA"'), "wrong component")
            self.check_html(html.replace(">2024Q4<", ">2024Q3<",1), "same period")
            direct = attrs(row("Direct",m,"占比","2024Q4",33,"%",series=jp_calculate.OUTPUT[m],
                               public_url=GDP),vintage="second")
            self.check_html(extended_sample([m],[direct]), "ordered recomputation")

    def test_book_decrease_is_the_main_observation_sales_only_as_input(self):
        metric = "JP-ETF"
        balances = [attrs(row(key,metric,"账面",p,v,"千日元","input",series="ETF-BOOK",public_url=BOJ,
                              released=d+" 08:00 UTC")) for key,p,v,d in [
                                  ("Book1","2024-12",121,"2025-01-06"), ("Book2","2025-01",100,"2025-02-04")]]
        diff = row("Fall",metric,"净减少","2025-01",21,"千日元","current",series="ETF-BOOK-DECREASE",
                   inputs="Book1 Book2",released="2025-02-04 08:00 UTC").replace(
                       "同交易日之差，百分数之差乘100","日银 ETF 账面净减少")
        html = extended_sample([metric],balances+[diff])
        self.check_html(html)
        self.check_html(html.replace(">21千日元",">20千日元"),"incorrect Japanese derived")
        self.check_html(html.replace(">2024-12<",">2024-11<"),"consecutive")
        self.check_html(html.replace("账面净减少","实际卖出"),"book decrease")
        invalid = row("Sale",metric,"成交额","2025-01",21,"亿日元",series="ETF-SALES",public_url=BOJ)
        self.check_html(extended_sample([metric],[invalid]),"wrong Japan main")
        self.check_html(extended_sample([metric],[invalid.replace("ETF-SALES","ETF-PLAN")]),"wrong Japan main")
        sales = row("Sale",metric,"成交额","2025-01",21,"亿日元","input",series="ETF-SALES",
                    public_url="https://www.boj.or.jp/en/statistics/release/").replace(
                        "合成值，时间为模拟发布与检索","月度实际成交额")
        self.check_html(extended_sample([metric],balances+[diff,sales]))
        self.check_html(extended_sample([], [sales.replace("/statistics/release/", "/statistics/boj/other/acmai/")]),
                        "ETF sales")
        self.check_html(html.replace(">121千日元",">79千日元").replace(">21千日元",">-21千日元"))
        self.check_html(html.replace('data-inputs="Book1 Book2"', 'data-inputs="Book2 Book1"'),"consecutive")

    def test_fiscal_sign_period_and_adjusted_inputs(self):
        m = "JP-DEFICIT"
        src = "https://www.jbaudit.go.jp/report/"
        inputs = [raw_value(key,m,"FY2023",v,"万亿日元",s,src,vintage="FY2023")
                  for key,v,s in (("Income",30,"ADJ-REVENUE"),("Cost",35,"FISCAL-EXPENSE"))]
        result = attrs(row("Balance",m,"财政收支","FY2023",-5,"万亿日元",series="GA-BALANCE",
                           inputs="Income Cost"),vintage="FY2023")
        sample = extended_sample([m],inputs+[result])
        self.check_html(sample)
        self.check_html(sample.replace(">-5万亿日元",">5万亿日元"),"incorrect Japanese")
        self.check_html(sample.replace("ADJ-REVENUE","GROSS"),"wrong component")
        self.check_html(sample.replace("FY2023","FY2024"),"after publication")

    def test_survey_link_and_freeze(self):
        metric = "JP-CORE"
        release = row("Core",metric,"核心","2025-01",2.6,"%",series="JP-EX-FRESH",public_url=MIC)
        survey = attrs(row("Survey",metric,"预期","2025-01",2.1,"%","consensus",series="JP-EX-FRESH",
                           public_url="https://www.reuters.com/markets/",released="2025-02-05 08:00 UTC"),
                       **{"for":"Core","sample":"16 人","method":"中位数","frozen":"2025-02-05 07:00 UTC"})
        surprise = row("Surprise",metric,"预期差","2025-01",0.5,"百分点","surprise",inputs="Core Survey")
        report = extended_sample([metric],[release,survey,surprise])
        self.check_html(report)
        self.check_html(report.replace("07:00 UTC","09:00 UTC"),"freeze time")
        self.check_html(report.replace("16 人","未知"),"freeze time")
        partial = attrs(survey.replace(' data-frozen="2025-02-05 07:00 UTC"', '').replace("16 人","未披露"),
                        **{"survey-grade":"B"})
        self.check_html(extended_sample([metric], [release, partial]))
        self.check_html(extended_sample([metric], [release, partial, surprise]), "grade A survey")
        self.check_html(extended_sample([metric], [release, partial.replace('grade="B"', 'grade="C"')]), "A/B")
        self.check_html(extended_sample([metric], [release, partial.replace("02-05", "02-08")]), "must precede")
        self.check_html(report.replace("0.5百分点","1.5百分点"),"invalid surprise")
        self.check_html(extended_sample([metric],[release]),"record the pre-release")
        self.check_html(report.replace("JP-EX-FRESH","TOKYO-EX-FRESH"),"wrong Japan main")
        self.check_html(report.replace(MIC,BOJ),"specified public source")
        self.check_html(personal([metric],[release,survey.replace("free-anonymous","personal-authorized")]),
                        "personal authorization")

    def test_same_day_poll_needs_exact_times_and_boj_fixing_needs_real_quote(self):
        metric = "JP-CORE"
        release = row("Core",metric,"核心","2025-01",2.6,"%",series="JP-EX-FRESH",public_url=MIC,
                      released="2025-02-07 08:30 UTC+9")
        survey = attrs(row("Survey",metric,"市场预期","2025-01",2.1,"%","consensus",series="JP-EX-FRESH",
                           public_url="https://www.reuters.com/markets/",released="2025-02-07 08:01 UTC+9"),
                       **{"for":"Core","survey-grade":"B"})
        self.check_html(extended_sample([metric],[release,survey]),"exact publication times")
        both = extended_sample([metric],[attrs(release,exact="true"),attrs(survey,exact="true")])
        self.check_html(both)
        self.check_html(both.replace("08:01","08:31"),"must precede")
        rate = attrs(row("Bid","XA-USDJPY","汇率","2025-02-07",151,"日元/美元","history",
                         series="BOJ-17-BID",public_url="https://www.boj.or.jp/en/statistics/market/forex/"),
                     quoted="2025-02-07 17:00 UTC+9")
        self.check_html(extended_sample([], [rate]))
        self.check_html(extended_sample([], [rate.replace("17:00","16:00")]), "17:00 JST")
        self.check_html(extended_sample([], [rate.replace("BOJ-17-BID","ECB-CROSS")]), "linked inputs")

    def test_ecb_cross_requires_same_ecb_snapshot(self):
        def fx(key, series, value, unit):
            return attrs(row(key, "XA-USDJPY", key, "2025-02-07", value, unit, "input", series=series,
                             public_url="https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"),
                         quoted="2025-02-07 15:00 UTC")
        result = row("Rate","XA-USDJPY","交叉汇率","2025-02-07",150,"日元/美元","history",
                     series="ECB-CROSS", inputs="Yen Dollar")
        report = extended_sample([], [fx("Yen","EURJPY",165,"日元/欧元"),
                                      fx("Dollar","EURUSD",1.1,"美元/欧元"), result])
        self.check_html(report)
        self.check_html(report.replace("www.ecb.europa.eu","www.boj.or.jp",1),"requires ECB sources")
        self.check_html(report.replace("15:00 UTC","15:01 UTC",1),"matching FX fixings")

    def test_reporting_windows_and_rounds(self):
        fx = attrs(row("Fx","JP-FXINT","干预","2025-01-29",0,"亿日元",series="INTERVENTION",
                       public_url="https://www.mof.go.jp/policy/"), start="2024-12-26",end="2025-01-29")
        sample = extended_sample(["JP-FXINT"],[fx])
        self.check_html(sample)
        self.check_html(sample.replace('end="2025-01-29"','end="2025-01-31"'),"MOF intervention")
        pay = attrs(row("Pay","JP-BASE","春斗","2024",3.2,"%",series="BASE-ONLY",
                        public_url="https://www.jtuc-rengo.or.jp/activity/"), item="7",vintage="final",sample="200")
        sample = extended_sample(["JP-BASE"],[pay])
        self.check_html(sample)
        self.check_html(sample.replace('item="7"','item="1"'),"Shunto")
        self.check_html(sample.replace("BASE-ONLY","TOTAL-INCL-STEP"),"wrong Japan main")

    def test_derivation_cli_rejects_missing_time(self):
        a = dict(metric="JP-CONS",period="2024Q1",unit="十亿日元",series="CONSUMPTION-SA",value=1,
                 id="one",vintage="first",released=QUOTE)
        b = dict(a,series="GDP-SA",value=32,id="two")
        self.assertEqual(jp_calculate.calculate("JP-CONS",[a,b])["value"],"3.13")
        for bad in [dict(b,id=a["id"]),dict(b,released=QUOTE[:16]),dict(b,value=0),
                    dict(b,value="Infinity"),dict(b,role="history"),dict(b,period="2023Q4")]:
            with self.assertRaises(ValueError):
                jp_calculate.calculate("JP-CONS",[a,bad])
