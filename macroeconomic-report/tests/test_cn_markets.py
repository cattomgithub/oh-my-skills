"""Offline samples for the authorized China market and PMI readers."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import cn_markets as markets


DAY = "2026-02-09"
PDF_URL = "https://www.pmi.spglobal.com/Public/Home/PressRelease/" + "f" * 32
MFG = """新闻稿 最早发布时间 2026年2月2日
RatingDog 中国通用制造业 PMI®
2026年1月 标普全球
采购经理人指数（PMI®）在1月份录得51.2，前值为49.3。"""
SERVICES = """News Release Embargoed until 0145 UTC 4 February 2026
RatingDog China General Services PMI®
January 2026 S&P Global
The RatingDog China General Services Business Activity Index registered 52.1 in January.
Composite Output Index posted at 54.1."""


def payload(*records, **data):
    return dict(head=dict(rep_code="200"), data=data, records=records)


def curves():
    html = f'<a href="?workTime={DAY}&amp;locale=zh_CN">下载</a>'
    for name, (_, terms) in markets.CURVES.items():
        html += f"<table><tr><td>{name}</td></tr></table>"
        html += "<table><tr><td>标准期限</td><td>收益率(%)</td></tr>"
        html += "".join(f"<tr><td>{term}.0y</td><td>1.{term:02}</td></tr>" for term in terms)
        html += "</table>"
    return html


class ChinaMarketsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)

    def test_repo_full_day_weighted_only(self):
        row = dict(instrmntCd="R007", wghtdAvgRepoRate="1.4350",
                   clsngRepoRate="1.4400", wghtdAvgRepoDebtRate="1.4200")
        data = payload(row, lastDate=DAY)
        self.assertEqual(markets.cfets("CN-R007", data)["value"], "1.4350")
        for bad in ("DR007", "FR007", "FDR007"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                markets.cfets("CN-R007", payload(dict(row, instrmntCd=bad), lastDate=DAY))
        with self.assertRaises(ValueError):
            markets.cfets("CN-R007", payload(row, row, lastDate=DAY))
        with self.assertRaises(ValueError):
            markets.cfets("CN-R007", data, "2026-02-10")
        row["instrmntCd"] = "DR007"
        self.assertEqual(markets.cfets("CN-DR007", data)["period"], DAY)

    def test_shibor_and_fx(self):
        shibor = payload(dict(termCode="1M", shibor="1.10"), dict(termCode="3M", shibor="1.15"),
                         showDateCN=DAY + " 11:00")
        self.assertEqual(markets.cfets("CN-SHIBOR", shibor)["value"], "1.15")
        fixing = payload(dict(vrtEName="USD/CNY", price="7.1000"), lastDate=DAY+" 9:15")
        self.assertEqual(markets.cfets("CN-FIX", fixing)["quoted"], DAY+"T09:15:00+08:00")
        spot = payload(closeSpotPrice="7.12345", spotPriceStr="7.13", lastDate=DAY+" 22:05")
        self.assertEqual(markets.cfets("CN-USDCNY", spot)["value"], "7.12345")
        self.assertEqual(markets.cfets("CN-USDCNY", spot)["quoted"], DAY+"T16:30:00+08:00")
        for clock in ("01:15", "16:29"):
            spot["data"]["lastDate"] = DAY+" "+clock
            with self.assertRaises(ValueError):
                markets.cfets("CN-USDCNY", spot)
        basket = payload(dict(indexType="3", indexTypeCn="CFETS人民币汇率指数", indexRateStr="101.00"),
                         date=DAY, vo={"cfetsIndexRate": "101.00"})
        self.assertEqual(markets.cfets("CN-CFETS", basket)["value"], "101.00")
        basket["data"]["vo"]["cfetsIndexRate"] = "99.00"
        with self.assertRaises(ValueError):
            markets.cfets("CN-CFETS", basket)

    def test_chinabond_basis_dates_and_missing(self):
        html = curves()
        rows, missing, _ = markets.chinabond(html.encode(), DAY)
        self.assertFalse(missing)
        self.assertEqual(len(rows), 8)
        self.assertEqual({r["metric"]: r["value"] for r in rows}["CN-CGB2"], "1.02")
        wrong = html.replace("同业存单", "普通债").replace("2.0y", "2.1y")
        rows, missing, _ = markets.chinabond(wrong.encode())
        self.assertEqual(set(missing), {"CN-NCD", "CN-CGB2"})
        self.assertEqual(len(rows), 6)
        for invalid in (html.replace("workTime", "now"), html.replace(DAY, "2026-02-08"),
                        html + '?workTime=2026-02-08"', html.replace("到期", "远期")):
            with self.assertRaises(ValueError):
                markets.chinabond(invalid.encode(), DAY)

    def test_monthly_release_not_previous_or_composite(self):
        self.assertEqual(markets.parse_pmi("manufacturing", MFG, "2026-01")["value"], "51.2")
        self.assertEqual(markets.parse_pmi("services", SERVICES)["value"], "52.1")
        for invalid in (MFG, SERVICES.replace("52.1", "---"), SERVICES.replace("January", "March"),
                        SERVICES.replace("General Services", "Composite"), SERVICES.replace(
                            "Composite Output", "China General Services PMI registered 57.8. Composite Output")):
            with self.assertRaises(ValueError):
                markets.parse_pmi("services", invalid, "2026-01")

    def test_services_neutral_mark_before_current_and_prior(self):
        body = ("News Release RatingDog China General Services PMI® April 2026 "
                "The China General Services Business Activity Index posted further above "
                "the 50.0 neutral mark in April at 52.6, up from 52.1 in March. "
                "Composite Output Index posted at 53.6.\n© S&P Global.")
        row = markets.parse_pmi("services", body, "2026-04")
        self.assertEqual((row["value"], row["period"]), ("52.6", "2026-04"))
        for invalid in (body.replace("at 52.6", ""), body.replace("in April", "in March")):
            with self.assertRaises(ValueError):
                markets.parse_pmi("services", invalid, "2026-04")

    def test_survey_heading_comparison_and_wrong_month(self):
        headline = SERVICES.replace("January 2026", "Strongest since May 2023. January 2026")
        self.assertEqual(markets.parse_pmi("services", headline)["period"], "2026-01")
        for invalid in (headline.replace("in January", "in December"), MFG.replace("1月份", "2月份")):
            with self.assertRaises(ValueError):
                markets.parse_pmi("services" if "Services" in invalid else "manufacturing", invalid)

    @patch("scripts.cn_markets.fetch")
    def test_incomplete_pdf_does_not_get_saved(self, fetch):
        fetch.return_value = b"%PDF-1.4 truncated"
        result = markets.collect("pmi", self.directory, "personal-education",
                                 releases={"services": (PDF_URL, None)})
        self.assertFalse(result["rows"] or result["evidence"])
        self.assertIn("CN-PRIVSVC", result["errors"])

    @patch("scripts.cn_markets.fetch")
    def test_explicit_grant_and_release_url(self, fetch):
        with self.assertRaises(ValueError):
            markets.collect("all", self.directory, "public")
        with self.assertRaises(ValueError):
            markets.collect("tma", self.directory, "personal-education")
        for url in (PDF_URL + "?key=123", PDF_URL.replace("www.pmi", "user@www.pmi"),
                    "https://benchmark.tma.org.hk/benchmark/marketdata"):
            result = markets.collect("pmi", self.directory, "personal-education",
                                     releases={"services": (url, None)})
            self.assertTrue(result["needs_web_check"])
            self.assertFalse(result["rows"])
        text = self.directory / "manual.txt"
        text.write_text(SERVICES)
        result = markets.collect("pmi", self.directory, "personal-education",
                                 releases={"services": (PDF_URL, text)})
        self.assertEqual(set(result["errors"]), {"CN-PRIVMFG"})
        self.assertEqual(result["evidence"]["CN-PRIVSVC"]["method"], "manual-text")
        fetch.assert_not_called()

    @patch("scripts.cn_markets.fetch")
    def test_partial_success_no_overwrite(self, fetch):
        def sample(url):
            if "shibor/shibor" in url:
                return json.dumps(payload(dict(termCode="3M", shibor="1.2340"),
                                          showDateCN=DAY+" 11:00")).encode()
            raise OSError("offline")
        fetch.side_effect = sample
        result = markets.collect("cfets", self.directory, "personal-education")
        self.assertTrue(result["candidate_only"] and result["needs_web_check"])
        self.assertEqual([r["metric"] for r in result["rows"]], ["CN-SHIBOR"])
        self.assertEqual(len(result["errors"]), len(markets.FEEDS) - 1)
        saved = self.directory / "CN-SHIBOR.json"
        saved.write_text("earlier evidence")
        result = markets.collect("cfets", self.directory, "personal-education")
        self.assertIn("CN-SHIBOR", result["errors"])
        self.assertEqual(saved.read_text(), "earlier evidence")
