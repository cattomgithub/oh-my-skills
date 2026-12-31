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


def public_table(*rows):
    return ("<table>" + "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row)
                                + "</tr>" for row in rows) + "</table>").encode()


SAFE = public_table(["日期", "美元", "欧元"], ["2026-02-06", "700.0", "810.77"], [DAY, "695.20", "800.21"])
PUBLIC = public_table([DAY + "(%)", "3月", "6月", "1年", "3年", "5年", "7年", "10年", "30年"],
                      ["中债国债收益率曲线", "0.8", "0.96", "1.1", "1.2", "1.3", "1.4", "1.5", "1.6"],
                      ["中债商业银行普通债收益率曲线(AAA)", "1.4", "1.5", "1.6", "1.7", "1.8", "1.9", "2", "2.1"],
                      ["中债中短期票据收益率曲线(AAA)", "1.5", "1.6", "1.7", "1.8", "1.9", "2", "2.1", ""])
MOF = ('{"ycDefId":"' + markets.GOV_CURVE_ID + '","ycDefName":"中债国债收益率曲线",'
       '"worktime":"' + DAY + '","seriesData":[[1.0,1.0100],[2.0,1.1020],[3.0,1.3000]]}').encode()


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

    def test_fx(self):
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

    def test_safe_fix_select_exact_date_and_normalize_once(self):
        result = markets.safe_fix(SAFE)
        self.assertEqual((result["period"], result["value"], result["unit"]), (DAY, "6.9520", "人民币/美元"))
        self.assertEqual(markets.safe_fix(SAFE, "2026-02-06")["value"], "7.000")
        for raw in (SAFE.replace(b"695.20", b"--"), SAFE.replace(b"695.20", b"0"),
                    SAFE.replace(b"2026-02-06", DAY.encode()), SAFE.replace("美元".encode(), b"EUR")):
            with self.assertRaises(ValueError):
                markets.safe_fix(raw)
        with self.assertRaises(ValueError):
            markets.safe_fix(SAFE, "2026-02-08")

    @patch("scripts.cn_markets.fetch")
    def test_safe_only_uses_public_table_and_exact_request(self, fetch):
        fetch.return_value = SAFE
        r = markets.collect("safe", self.directory, "public", day=DAY)
        fetch.assert_called_once_with(markets.SAFE_URL, post={"startDate": DAY, "endDate": DAY})
        self.assertFalse(r["errors"])
        self.assertEqual(r["access"], "free-anonymous")
        self.assertEqual(r["rows"][0]["original_value"], "695.20")
        self.assertEqual(r["evidence"]["CN-FIX"]["url"], markets.SAFE_URL)

    @patch("scripts.cn_markets.fetch")
    def test_fix_only_fallback_respects_access(self, fetch):
        fetch.side_effect = [OSError("offline"), OSError("offline"),
                             json.dumps(payload(dict(vrtEName="USD/CNY", price="6.9520"), lastDate=DAY)).encode()]
        public = markets.collect("safe", self.directory, "public")
        fetch.assert_called_once_with(markets.SAFE_URL)
        self.assertIn("CN-FIX", public["errors"])
        private = markets.collect("safe", self.directory, "personal-education")
        self.assertEqual(fetch.call_count, 3)
        self.assertFalse(private["errors"])
        self.assertEqual(private["access"], "personal-authorized")
        self.assertEqual(private["rows"][0]["value"], "6.9520")

    @patch("scripts.cn_markets.fetch")
    def test_safe_priority_then_cfets_only_on_failure(self, fetch):
        def data(url):
            if url == markets.SAFE_URL:
                return SAFE
            if "currency/pr-dly-bltn-mark" in url:
                return json.dumps(payload(dict(instrmntCd="R007", wghtdAvgRepoRate="1.32"), lastDate=DAY)).encode()
            raise OSError("not provided")
        fetch.side_effect = data
        r = markets.collect("cfets", self.directory, "personal-education")
        self.assertEqual(fetch.call_args_list[0].args, (markets.SAFE_URL,))
        self.assertFalse(any("/fx/ccpr" in c.args[0] for c in fetch.call_args_list))
        self.assertEqual(r["access"], "mixed")
        self.assertEqual({x["metric"]: x["access"] for x in r["rows"]},
                         {"CN-FIX": "free-anonymous", "CN-R007": "personal-authorized"})
        def backup(url):
            if "/fx/ccpr" in url:
                return json.dumps(payload(dict(vrtEName="USD/CNY", price="6.9520"), lastDate=DAY)).encode()
            raise OSError("offline")
        fetch.side_effect = backup
        with tempfile.TemporaryDirectory() as folder:
            r = markets.collect("cfets", Path(folder), "personal-education")
        self.assertEqual(r["attempts"]["safe"], "offline")
        self.assertEqual(r["access"], "personal-authorized")
        self.assertEqual(r["rows"][0]["value"], "6.9520")
        self.assertNotIn("CN-FIX", r["errors"])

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

    def test_public_bonds_only_matching_curves_and_dates(self):
        rows = markets.public_bonds(PUBLIC)
        self.assertEqual({r["metric"] for r in rows}, markets.PUBLIC_BOND_METRICS)
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[-1]["value"], "1.8")
        self.assertEqual(markets.mof_cgb2(b"["+MOF+b"]", DAY)["value"], "1.1020")
        for parse, raw in ((markets.public_bonds, PUBLIC), (markets.mof_cgb2, MOF)):
            with self.assertRaises(ValueError):
                parse(raw, "2026-02-06")
        for bad in (MOF.replace(b"2.0", b"2.1"), MOF.replace(b"1.0,", b"2.0,"),
                    MOF.replace("国债".encode(), "地方债".encode())):
            with self.assertRaises(ValueError):
                markets.mof_cgb2(bad)

    @patch("scripts.cn_markets.fetch")
    def test_bond_primary_success_does_not_call_backups(self, fetch):
        fetch.return_value = curves().encode()
        r = markets.collect("chinabond", self.directory, "personal-education")
        self.assertFalse(r["errors"])
        self.assertEqual(len(r["rows"]), 8)
        fetch.assert_called_once_with(markets.curve_url(None), post=True)

    @patch("scripts.cn_markets.fetch")
    def test_supplement_only_missing_points_on_same_date(self, fetch):
        fetch.side_effect = [curves().replace("2.0y", "2.1y").replace("5.0y", "5.1y").encode(), PUBLIC, MOF]
        r = markets.collect("chinabond", self.directory, "personal-education")
        self.assertFalse(r["errors"])
        self.assertEqual([c.args[0] for c in fetch.call_args_list],
                         [markets.curve_url(None), markets.public_bond_url(DAY), markets.mof_curve_url(DAY)])
        self.assertEqual(len(r["rows"]), 8)
        index = {x["metric"]: x for x in r["rows"]}
        self.assertEqual(index["CN-CGB1"]["value"], "1.01")
        self.assertEqual(index["CN-CGB2"]["value"], "1.1020")
        self.assertEqual(index["CN-CGB5"]["value"], "1.3")
        self.assertEqual(index["CN-CGB5"]["access"], "free-anonymous")
        self.assertEqual(index["CN-NCD"]["access"], "personal-authorized")

    @patch("scripts.cn_markets.fetch")
    def test_no_cross_day_fallback_or_loss_of_valid_ncd(self, fetch):
        broken = curves().replace("标准期限", "错误期限", 1).encode()
        stale = b"2026-02-06"
        fetch.side_effect = [broken, PUBLIC.replace(DAY.encode(), stale), MOF.replace(DAY.encode(), stale)]
        r = markets.collect("chinabond", self.directory, "personal-education")
        self.assertEqual({row["metric"] for row in r["rows"]}, {"CN-MTN3", "CN-NCD"})
        self.assertEqual(set(r["errors"]), {f"CN-CGB{year}" for year in (1, 2, 3, 5, 10, 30)})
        self.assertTrue(r["needs_web_check"])
        self.assertEqual(set(r["evidence"]), {"chinabond"})

    @patch("scripts.cn_markets.fetch")
    def test_missing_primary_does_not_substitute_bank_bonds(self, fetch):
        fetch.side_effect = [OSError("offline"), PUBLIC, MOF]
        r = markets.collect("chinabond", self.directory, "personal-education")
        self.assertEqual(set(r["errors"]), {"CN-NCD"})
        self.assertEqual(len(r["rows"]), 7)
        self.assertEqual(r["access"], "free-anonymous")
        self.assertEqual(r["attempts"]["chinabond"], "offline")

    @patch("scripts.cn_markets.fetch", side_effect=AssertionError("no network for local release"))
    def test_offline_pmi_time_and_id(self, fetch):
        path = self.directory / "release.txt"
        path.write_text(SERVICES)
        def read(at):
            return markets.collect("pmi", self.directory, "personal-education", month="2026-01",
                                   releases={"services":(PDF_URL,path)}, offline=True,
                                   as_of=markets.datetime.fromisoformat(at))
        self.assertFalse(read("2026-02-04T01:44Z")["rows"])
        r, = read("2026-02-04T01:45Z")["rows"]
        self.assertEqual(r["released"], "2026-02-04T01:45:00+00:00")
        self.assertEqual(r["period"], "2026-01")
        fetch.assert_not_called()

    def test_monthly_release_not_previous_or_composite(self):
        self.assertEqual(markets.parse_pmi("manufacturing", MFG, "2026-01")["value"], "51.2")
        self.assertEqual(markets.parse_pmi("services", SERVICES)["value"], "52.1")
        for invalid in (MFG, SERVICES.replace("52.1", "---"), SERVICES.replace("January", "March"),
                        SERVICES.replace("General Services", "Composite"), SERVICES.replace(
                            "Composite Output", "China General Services PMI registered 57.8. Composite Output")):
            with self.assertRaises(ValueError):
                markets.parse_pmi("services", invalid, "2026-01")

    def test_china_pdf_order_and_embargo_cross_month(self):
        for sector in ("services", "manufacturing"):
            name = f"RatingDog China General {sector.title()} PMI"
            notice = "News Release Embargoed until 0945 CST 3 January 2027 / 0145 UTC 3 January 2027"
            title = "December 2026"
            body = f"© S&P Global {name} {notice} {title} {name} registered 51.2 in December."
            for s in [body, body.replace(name+" "+notice, notice+" "+name)]:
                data = markets.parse_pmi(sector, s)
                self.assertEqual((data["period"], data["released"]), ("2026-12","2027-01-03T01:45:00+00:00"))
            for bad in [body.replace(title, ""), body.replace(title, "January 2027"),
                        body.replace("UTC 3 January", "UTC 2 January")]:
                with self.assertRaises(ValueError):
                    markets.parse_pmi(sector, bad)
            with self.assertRaises(ValueError):
                markets.parse_pmi(sector, body, "2027-01")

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
        fetch.assert_not_called()
        fetch.side_effect = OSError("offline")
        result = markets.collect("pmi", self.directory, "personal-education",
                                 releases={"services": (PDF_URL, text)})
        self.assertEqual(set(result["errors"]), {"CN-PRIVMFG"})
        self.assertEqual(result["evidence"]["CN-PRIVSVC"]["method"], "manual-text")
        self.assertEqual(result["attempts"]["CN-PRIVSVC"], "offline")
        fetch.assert_called_once_with(PDF_URL)

    @patch("scripts.cn_markets.pdf_text", return_value=SERVICES)
    @patch("scripts.cn_markets.fetch", return_value=b"%PDF-1.4\n%%EOF")
    def test_pmi_direct_release_before_manual_text(self, fetch, pdf_text):
        result = markets.collect("pmi", self.directory, "personal-education",
                                 releases={"services": (PDF_URL, self.directory / "unneeded.txt")})
        self.assertEqual(result["rows"][0]["value"], "52.1")
        self.assertEqual(result["evidence"]["CN-PRIVSVC"]["method"], "GET")
        self.assertNotIn("CN-PRIVSVC", result["attempts"])
        fetch.assert_called_once_with(PDF_URL)

    @patch("scripts.cn_markets.fetch")
    def test_partial_success_no_overwrite(self, fetch):
        def sample(url):
            if "currency/pr-dly-bltn-mark" in url:
                return json.dumps(payload(dict(instrmntCd="R007", wghtdAvgRepoRate="1.2340"),
                                          lastDate=DAY)).encode()
            raise OSError("offline")
        fetch.side_effect = sample
        result = markets.collect("cfets", self.directory, "personal-education")
        self.assertTrue(result["candidate_only"] and result["needs_web_check"])
        self.assertEqual([r["metric"] for r in result["rows"]], ["CN-R007"])
        self.assertEqual(len(result["errors"]), len(markets.FEEDS) - 1)
        saved = self.directory / "CN-R007.json"
        saved.write_text("earlier evidence")
        result = markets.collect("cfets", self.directory, "personal-education")
        self.assertIn("CN-R007", result["errors"])
        self.assertEqual(saved.read_text(), "earlier evidence")
