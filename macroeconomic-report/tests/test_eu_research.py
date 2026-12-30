"""End-to-end synthetic audit, scope, calculation, and handoff checks."""
import tempfile
from html import escape
import unittest
from pathlib import Path
from unittest.mock import patch

from report_samples import row, scope
from scripts import codex_collect, eu_rules, eu_sources, policy_rules, report_record
from test_cn_research import attrs, personal
from test_macro_metrics import extended_sample
from test_codex_collect import AS_OF, _valid_handoff
import test_macro_metrics as metrics


def licensed(r):
    return r.replace('data-access="free-anonymous"', 'data-access="personal-authorized"')


class EuropeAudit(unittest.TestCase):
    check_html = metrics.MetricTests.check_html

    def test_manifest_and_portable_prompt(self):
        plan = dict(scope(), purpose="personal-education", metrics=["EU-ITSPREAD", "EU-TTF", "UK-BANK"],
                    critical=[], supplements=["EU-SMA-ESTR"])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = codex_collect.prepare_handoff(task="Euro", question="欧洲融资利差如何变化？", scope=plan,
                lock=report_record.freeze("Euro", "欧洲融资利差如何变化？", plan), work_dir=root)
            self.assertIn("references/eu-research.md", data["relevant_refs"])
            p = root / "codex-handoff"
            cli = (p / "prompt-cli.md").read_text()
            self.assertIn("eu_sources.py", cli)
            self.assertIn("browser_tasks", cli)
            desktop = (p / "prompt-desktop.md").read_text()
            for prompt in (cli, desktop):
                for word in ("Boursorama", "操作浏览器或电脑", "Aggregate Results PDF", "MNI", "LTD", "BIS"):
                    self.assertIn(word, prompt)
            for term in ("BMK0200", "prev-expiry", "BTP10", "UK-BANK", "EU-TTF", "personal-authorized"):
                self.assertIn(term, desktop)
            self.assertNotIn(tmp, desktop)
            self.assertTrue({"contract", "prev-expiry", "expiry"} <= codex_collect.EXTRA_ATTR_ALLOWLIST)
            reader = eu_sources.Reader(eu_sources.arguments(["--manifest", str(p / "manifest.json")]))
            self.assertEqual(reader.args.purpose, "personal-education")
            self.assertEqual(reader.codes, {"EU-SMA-ESTR","EU-ITSPREAD","EU-IT10","EU-DE10","EU-TTF","UK-BANK"})

    def test_pmi_authorization_and_vintage(self):
        metric = "EU-PMIMFG"
        url = "https://www.pmi.spglobal.com/Public/Home/PressRelease/" + "b"*32
        r = attrs(licensed(row("F",metric,"制造业总指数","2025-01",49.2,"点",series="MFG-PMI",public_url=url)),
                  vintage="final")
        report = personal([metric],[r])
        self.check_html(report)
        self.check_html(extended_sample([metric],[r]), "personal authorization")
        self.check_html(report.replace(url, eu_rules.ICE), "specified public source")
        self.check_html(report.replace('vintage="final"', 'vintage="flash"'), "headline PMI")
        self.check_html(report.replace('series="MFG-PMI"', 'series="OUTPUT"'), "headline PMI")
        self.check_html(report.replace('access="personal-authorized"', 'access="free-anonymous"'), "authorization")

    def test_contract_has_to_be_live_and_licensed(self):
        metric = "EU-TTF"
        r = attrs(licensed(row("Gas", metric, "TTF", "2025-02-06", 51, "欧元/MWh", series="TFM",
                               public_url=eu_rules.ICE)), contract="2025-03", prev_expiry="2025-01-30",
                  expiry="2025-02-27", quoted="2025-02-06 17:00 UTC+1")
        report = personal([metric], [r])
        self.check_html(report)
        self.check_html(report.replace(eu_rules.ICE,"https://www.ice.com/report/160"), "specified public source")
        self.check_html(report.replace(eu_rules.ICE,eu_rules.EXPIRIES), "specified public source")
        self.check_html(report.replace(eu_rules.ICE,eu_rules.ICE + '">EOD</a><a href="' + eu_rules.EXPIRIES))
        self.check_html(report.replace('contract="2025-03"', 'contract="2025-04"'), "front-month")
        self.check_html(report.replace('series="TFM"', 'series="SPOT"'), "TFM")
        self.check_html(report.replace('prev-expiry="2025-01-30"', 'prev-expiry="2025-02-06"'), "front-month")
        self.check_html(report.replace("17:00 UTC+1", "23:30 UTC"), "market observation date")
        self.check_html(report.replace("personal-authorized","free-anonymous"), "authorization")

    def test_sovereign_day_series_date_and_release(self):
        metrics = ["EU-FRSPREAD"]
        raw = []
        for key, code, series, value, url in [
            ("Fr","EU-FR10","OAT10",3.5,eu_rules.benchmark_url("EU-FR10")),
            ("De","EU-DE10","BUND10",2.625,"https://www.bundesbank.de/en/statistics/")]:
            item = attrs(row(key,code,series,"2025-02-07",value,"%","input",series=series,public_url=url),
                         quoted="2025-02-07T10:00+01:00")
            raw.append(licensed(attrs(item,source="secondary")) if key == "Fr" else item)
        diff = row("OatBund",metrics[0],"法德利差","2025-02-07",87.5,"bp",inputs="Fr De")
        report = personal(metrics,raw+[diff])
        self.check_html(report)
        self.check_html(extended_sample(metrics,raw+[diff]), "personal authorization")
        self.check_html(report.replace("personal-authorized","free-anonymous"), "personal authorization")
        self.check_html(report.replace(eu_rules.benchmark_url("EU-FR10"),"https://www.aft.gouv.fr/fr/"),
                        "personal authorization")
        self.check_html(report.replace("personal-authorized","free-anonymous").replace(
            eu_rules.benchmark_url("EU-FR10"),"https://www.aft.gouv.fr/fr/"))
        self.check_html(report.replace("87.5bp","87.6bp"), "incorrect European spread")
        self.check_html(report.replace("OAT10","TEC10"), "benchmark yield")
        self.check_html(report.replace("FRABM10A","ITABM10A"), "specified public source")
        self.check_html(report.replace(raw[0],raw[0].replace("2025-02-07","2025-02-06")), "matching period")
        self.check_html(report.replace(diff,diff.replace("22:00 UTC","23:00 UTC")), "latest availability")
        self.check_html(report.replace('data-inputs="Fr De"', 'data-inputs="De Fr"'), "input row in order")

    def test_sovereign_day_precision_is_explicit(self):
        m = "EU-DE10"
        daily = row("B",m,"德债","2025-02-06",2.8,"%",series="BUND10",public_url=eu_sources.catalog()[m]["source"])
        html = extended_sample([m],[attrs(daily,quote_precision="day")])
        self.check_html(html, "day precision")
        daily = daily.replace("合成值，时间为模拟发布与检索","日表，仅核到交易日")
        self.check_html(extended_sample([m],[daily]), "day precision")
        self.check_html(extended_sample([m],[attrs(daily,quote_precision="day")]))
        self.check_html(extended_sample([m],[attrs(daily,quote_precision="day",quoted="2025-02-06 17:00 UTC")]),
                        "day precision")

    def test_policy_rate_corridor(self):
        rates = [row(key,code,key,"2025-02-06",v,"%","input",series="RATE",
                     public_url=eu_sources.catalog()[code]["source"])
                 for key,code,v in [("Mro","EU-MRO",2.90),("Dfr","EU-DFR",2.75)]]
        diff = row("Corridor","EU-CORRIDOR","走廊","2025-02-06",15,"bp",inputs="Mro Dfr")
        html = extended_sample(["EU-CORRIDOR"], rates+[diff])
        self.check_html(html)
        self.check_html(html.replace('data-series="RATE"', 'data-series="P25"'), "benchmark rate")

    def test_hicp_consensus_binds_to_flash_not_final(self):
        m = "EU-COREHICP"
        first = attrs(row("Flash",m,"初值","2025-01",2.5,"%","history",status="preliminary",
                          series="TOT_X_NRG_FOOD",released="2025-02-03 10:00 UTC"),vintage="flash")
        actual = attrs(row("Final",m,"终值","2025-01",2.4,"%",series="TOT_X_NRG_FOOD"),vintage="final")
        forecast = attrs(row("Forecast",m,"具名预期","2025-01",2.6,"%","consensus",
                             released="2025-02-02 20:00 UTC"),**{"for":"Flash"})
        report = extended_sample([m],[first,actual,forecast])
        self.check_html(report)
        self.check_html(report.replace('data-for="Flash"','data-for="Final"'), "target the flash estimate")
        self.check_html(report.replace("2025-02-02 20:00","2025-02-04 20:00"), "must precede")
        self.check_html(report.replace("TOT_X_NRG_FOOD","TOT_X_NRG"), "headline/core")
        self.check_html(personal([m],[first,actual,licensed(forecast)]))
        self.check_html(extended_sample([m],[first,actual,licensed(forecast)]), "personal authorization")
        self.check_html(personal([m],[first,licensed(actual),forecast]), "personal authorization")
        self.check_html(personal([m],[first,actual,licensed(forecast).replace(
            "https://www.federalreserve.gov/",eu_rules.benchmark_url("EU-IT10"))]), "specified public source")

    def test_bis_level_cannot_be_a_policy_decision(self):
        m = "UK-BANK"
        actual = row("Rate",m,"利率","2025-02-06",4.5,"%",public_url=eu_sources.catalog()[m]["fallback"])
        missing = row("NoPoll",m,"调查","2025-02-06",None,"","consensus",status="missing")
        self.check_html(extended_sample([m],[actual,missing]),"specified public source")

    def test_pending_european_survey(self):
        current = row("Bank","UK-BANK","利率","2025-02-10",None,"",status="missing")
        survey = attrs(row("BankQ","UK-BANK","调查","2025-02-10",5,"%","consensus"),
                       scheduled="2025-02-10 12:00 UTC",**{"for":"Bank"})
        report = extended_sample(["UK-BANK"],[current,survey]).replace('data-missing-count="1"','data-missing-count="2"')
        self.check_html(report)
        self.check_html(report.replace('scheduled="2025-02-10','scheduled="2025-02-07'), "future release")

    def test_sma_requires_both_full_distributions(self):
        metric = "EU-SMA-DIST"
        url = "https://www.ecb.europa.eu/stats/ecb_surveys/sma/shared/pdf/ecb.smar250203_february.en.csv"
        rows = []
        for item, horizon in [("FIRST","2025-02-28"),("SEC","2025-03-31")]:
            for i, bucket in enumerate(sorted(policy_rules.SMA_BINS)):
                role = "current" if item == "FIRST" and bucket == "0" else "input"
                r = row(f"{item}{i}",metric,"调整概率","2025-01-20",100 if bucket=="0" else 0,
                        "%",role,public_url=url,series="PROB")
                rows.append(attrs(r,item=item,start="2025-01-15",horizon=horizon,bin=escape(bucket)))
        self.check_html(extended_sample([metric],rows))
        self.check_html(extended_sample([metric],rows).replace(".en.csv",".en.pdf#page=2"))
        self.check_html(extended_sample([metric],rows).replace(".en.csv",".pdf"))
        self.check_html(extended_sample([metric],rows).replace("smar250203_february.en.csv",
                                                             "sma250203_questionnaire.en.pdf"),"specified public source")
        self.check_html(extended_sample([metric],rows[:11]),"both SMA meetings")
        self.check_html(extended_sample([metric],rows[:-1]),"eleven DFR moves")

    def test_sma_path_requires_three_rates(self):
        metric = "EU-SMA-PATH"
        url = "https://www.ecb.europa.eu/stats/ecb_surveys/sma/shared/pdf/ecb.smar250203_february.en.csv"
        rows = []
        for item in ["DFR","MRO","MLF"]:
            for series in ("P25","P50","P75"):
                role = "current" if item == "DFR" and series == "P50" else "input"
                r = row(item+series,metric,"调查预测","2025-01-20",2.5,"%",role,public_url=url,series=series)
                rows.append(attrs(r,item=item,start="2025-01-15",horizon="2025-02-28"))
        self.check_html(extended_sample([metric],rows))
        self.check_html(extended_sample([metric],rows[:-3]),"three SMA policy rates")

    def test_last_common_day_even_with_one_period(self):
        def fetch(url):
            key = url.split("/data/")[1].split("?")[0].replace("/",".")
            records = ["2025-02-06,1.88"] if key.startswith("EST") else ["2025-02-06,2","2025-02-07,2"]
            return ("KEY,TIME_PERIOD,OBS_VALUE,OBS_STATUS\n" + "".join(f"{key},{r},A\n" for r in records)).encode()
        with patch.object(eu_sources,"fetch",side_effect=fetch):
            args = eu_sources.arguments(["--as-of","2025-02-07T19:00Z","--metrics","EU-ESTR-DFR","--periods","1"])
            result = eu_sources.Reader(args).collect()
        spread, = [r for r in result["rows"] if r["metric"] == "EU-ESTR-DFR"]
        self.assertEqual((spread["value"],spread["period"]),("-12.00","2025-02-06"))
        self.assertIn("EU-ESTR-DFR",result["issues"])
        self.assertEqual(len(set(spread["inputs"]) & {r["id"] for r in result["rows"]}),2)

    def test_handoff_preserves_ttf_dates_and_check_purpose(self):
        plan = dict(mode="topic", metrics=["EU-TTF"], purpose="personal-education", asOf=AS_OF)
        r = attrs(licensed(row("Ttf","EU-TTF","近月结算","2026-12-23",25.1,"欧元/MWh",series="TFM",
                               public_url=eu_rules.ICE, released="2026-12-23 19:00 UTC")),
                  contract="2027-01", prev_expiry="2026-11-27", expiry="2026-12-30",quoted="2026-12-23 17:00 UTC")
        r = r.replace("2025-02-08 00:00 UTC", "2026-12-24 00:00 UTC")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            manifest = codex_collect.prepare_handoff(task="Ttf",question="欧洲天然气价格",scope=plan,
                lock=report_record.freeze("Ttf","欧洲天然气价格",plan),work_dir=path)
            payload = _valid_handoff("Ttf", plan, extra_rows=codex_collect.handoff_desktop.rows_from_html(r))
            ok, errors, _ = codex_collect.validate_and_render(payload,manifest,path)
            self.assertTrue(ok, errors)
            html = (path / "codex-handoff" / "audit-rows.html").read_text()
            self.assertIn('data-prev-expiry="2026-11-27"', html)
            payload["rows"][-1]["access"] = "free-anonymous"
            ok, errors, _ = codex_collect.validate_and_render(payload,manifest,path,write_outputs=False)
            self.assertFalse(ok)
            self.assertIn("authorization",str(errors))
