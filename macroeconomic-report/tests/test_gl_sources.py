"""Fictional public releases for global reader and cutoff tests."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import report_samples
from scripts import gl_sources as gl, gl_tables as t, validate_report


KCS = "https://www.customs.go.kr/kcs/na/ntt/selectNttInfo.do?bbsId=1362&mi=2891&nttSn=1001"
PMI = "https://www.pmi.spglobal.com/Public/Home/PressRelease/"+"a"*32
MOEA = "https://www.moea.gov.tw/MNS/English/news/News.aspx?kind=6&menu_id=176&news_id=23456"
INDIA = "https://www.mospi.gov.in/uploads/release_calendar/Q4_GDP.pdf"
CN = gl.TARIFF["CN"]+"202610/t20261001_123456.htm"
US = "https://ustr.gov/sites/default/files/notice.pdf"
MOTIR = gl.MOTIR + "/1234/view"
BDI = "2026年10月5日（月曜日） Baltic Dry Index　BDI 1200 (+6) Baltic Capesize Index BCI 880 (0)"
SCFI = """上海出口集装箱运价指数<table><tr><td>航线</td><td>单位</td><td>权重</td>
<td>上期<br>2026-09-25</td><td>本期<br>2026-10-09</td><td>与上期比涨跌</td></tr>
<tr><td>综合指数 Comprehensive Index</td><td></td><td></td><td>1400.03</td><td>1389.01</td><td>-11.02</td></tr>
<tr><td>欧洲</td><td>USD/TEU</td><td></td><td>321</td><td>246</td><td>-75</td></tr></table>"""
PMI_TXT = """News Release Embargoed until 1100 EST (1600 UTC) 2 January 2026
J.P.Morgan Global Manufacturing PMI®
The J.P.Morgan Global Manufacturing PMI® – a composite index produced by J.P.Morgan and S&P Global
Market Intelligence in association with ISM and IFPSM – rose to a three-month high of 51.0 in December,
from 50.4 in November, to remain above the neutral mark of 50.0."""
KR = """2026년 10월 1일 ~ 10월 10일 수출입 현황 [잠정치] 등록일 2026.10.11
수출은 200 억 달러 로 전년동기대비 1.2% 감소, 수입은 8.5% 증가.
조업일수[(’25)7.5 일,(’26)8.5 일]고려 시 일평균수출액 7% 증가"""
TRADE = """Registration date 2026-11-01 The ministry announced that Korea’s exports climbed
5.2 percent year-on-year to $11 billion in October 2026. Semiconductor exports fell 4.1 percent.
Non-semiconductor exports jumped 10 percent."""
IND = """MoSPI QUARTERLY ESTIMATES OF GROSS DOMESTIC PRODUCT
Posted On: 30 MAY 2026 4:00PM by PIB Delhi. Real GDP has been estimated to grow by 6.3% in FY 2025-26.
In the Q4 of FY 2025-26, Real GDP has been estimated to grow by 6.1% in FY 2025-26."""


def run(*args, data=None, cutoff="2026-12-30T12:00Z"):
    with tempfile.TemporaryDirectory() as d:
        opts = ["--as-of", cutoff, *args]
        if data is not None:
            opts.append("--offline")
            for i, (url, raw) in enumerate(data.items()):
                path = Path(d)/str(i)
                path.write_text(raw, encoding="utf-8")
                opts.extend(["--file", url, str(path)])
        return gl.Reader(gl.arguments(opts)).collect()


class GlobalTables(unittest.TestCase):
    def test_catalogue_and_default_public_boundary(self):
        self.assertEqual(set(gl.catalog()), {c for c in validate_report.read_catalogue() if c.startswith("GL-")})
        with patch.object(gl, "fetch") as fetch:
            r = run("--metrics", "GL-PMI", "GL-BDI", "GL-SCFI")
        fetch.assert_not_called()
        self.assertEqual(set(r["missing"]), {"GL-BDI", "GL-PMI", "GL-SCFI"})
        self.assertFalse(r["browser_tasks"])
        self.assertTrue(r["candidate_only"])

    def test_bdi_secondary_only_and_no_ship_types(self):
        data = {gl.BDI:BDI+" 2026年10月6日（火曜日） Baltic Dry Index BDI 1208 (+8)"}
        r = run("--metrics", "GL-BDI", "--purpose", "personal-education", data=data, cutoff="2026-10-05T18:00Z")
        row, = r["rows"]
        self.assertEqual((row["value"], row["source_type"], row["access"]), ("1200", "secondary", "personal-authorized"))
        self.assertIn("市況研究社", row["secondary_publisher"])
        self.assertEqual(len(r["evidence"][gl.BDI]["sha256"]), 64)
        self.assertNotIn("released", row)
        self.assertEqual(list(t.bdi(BDI.replace("Dry Index", "Capesize Index").encode())), [])

    def test_bdi_named_history_uses_price_not_high(self):
        page = """<h1>Baltic Dry Index historical prices</h1><table>
        <tr><th>Date</th><th>Price</th><th>Open</th><th>High</th><th>Low</th></tr>
        <tr><td>Jul 06, 2026</td><td>1,231.00</td><td>1,242</td><td>1,242</td><td>1,230</td></tr>
        </table>"""
        data = {gl.BDI_MORE:page}
        r = run("--metrics", "GL-BDI", "--purpose", "personal-education", data=data)
        row, = r["rows"]
        self.assertEqual((row["period"], row["value"]), ("2026-07-06", "1231"))
        self.assertIn("Investing.com", row["agency"])
        with self.assertRaises(ValueError):
            list(t.bdi(page.replace("Price", "High").encode(), history=True))

    def test_scfi_composite_only(self):
        rows = list(t.scfi(SCFI.encode()))
        self.assertTrue(gl.separated("GL-SCFI", "2026-10-09", "2026-09-25"))
        self.assertFalse(gl.separated("GL-INDIA", "2026Q1", "2025Q4"))
        self.assertTrue(gl.separated("GL-PMI", "2026-02", "2025-12"))
        self.assertEqual([(r["period"], r["value"]) for r in rows],
                         [("2026-09-25", "1400.03"), ("2026-10-09", "1389.01")])
        for bad in (SCFI.replace("上海", "中国"), SCFI.replace("-11.02", "11.02"),
                    SCFI.replace("综合指数", "航线"), SCFI.replace("上期", "日期")):
            with self.assertRaises(ValueError):
                list(t.scfi(bad.encode()))

    def test_pmi_publication_binding(self):
        row, = t.pmi(PMI_TXT.encode())
        self.assertEqual((row["period"], row["value"], row["released"]), ("2025-12", "51.0", "2026-01-02T16:00:00+00:00"))
        for bad in ("Composite PMI", "Manufacturing Output Index", "Services PMI"):
            with self.assertRaises(ValueError):
                list(t.pmi(PMI_TXT.replace("Manufacturing PMI", bad).encode()))
        denied = run("--purpose", "personal-education", "--metrics", "GL-PMI", data={PMI:PMI_TXT}, cutoff="2026-01-02T15:59Z")
        self.assertEqual(denied["missing"], ["GL-PMI"])

    def test_korean_windows_and_monthly_final(self):
        early, = t.kcs(KR.encode())
        self.assertEqual((early["metric"], early["value"], early["working_days"]), ("GL-KR10", "-1.2", "8.5"))
        twenty, = t.kcs(KR.replace("10일", "20일").replace("10.11", "10.21").encode())
        self.assertEqual(twenty["metric"], "GL-KR20")
        with self.assertRaises(ValueError):
            list(t.kcs(KR.replace("10일", "20일").encode()))
        final = "2026년 10월 월간 수출입 현황 [확정치] 등록일 2026.11.15 전년 동월 대비 수출 은 5.3% 증가"
        data = {KCS:final, MOTIR:TRADE}
        def read(day):
            return {r["metric"]:r["value"] for r in run("--metrics", "GL-KREXPORT", "GL-KRCHIP",
                    data=data, cutoff=f"2026-11-{day}T13:00Z")["rows"]}
        self.assertEqual(read("02"), {"GL-KREXPORT": "5.2", "GL-KRCHIP": "-4.1"})
        self.assertEqual(read("20"), {"GL-KREXPORT": "5.3", "GL-KRCHIP": "-4.1"})
        with self.assertRaises(ValueError):
            list(t.motir(TRADE.replace("Korea’s exports", "Korea’s ICT exports").encode()))

    def test_real_gdp_and_fiscal_year_conversion(self):
        row, = t.india(IND.encode())
        self.assertEqual((row["period"], row["fiscal_period"], row["value"]), ("2026Q1", "FY 2025-26 Q4", "6.1"))
        with self.assertRaises(ValueError):
            list(t.india(IND.replace("Real GDP", "Nominal GDP").encode()))

    def test_taiwan_usd_yoy_and_electronics(self):
        body = """Table 3 Export Orders Amount and Comparison—By Products (U.S. Dollars)
        2026/October Unit U.S. Million Total 12,000 11,000 9.1 10,000 20.0 91,000 80,000 13.8
        Electronic Products 5,000 5,000 0.0 4,000 25.0 23,000 20,000 15.0 Table 4"""
        row, = t.taiwan(body.encode())
        self.assertEqual((row["period"], row["value"], row["electronics_yoy"]), ("2026-10", "20.0", "25.0"))
        with self.assertRaises(ValueError):
            list(t.taiwan(body.replace("U.S. Dollars", "N.T. Dollars").encode()))
        txt = ("The export orders were US$12.9 billion in October 2026 and decreased by 4.8% "
               "compared with the same month in 2025. In NT Dollars, the export orders increased by 4.8%.")
        self.assertEqual(next(t.taiwan(txt.encode()))["value"], "-4.8")

    def test_tariffs_phase_dates_and_origin(self):
        china = ('<meta name="ArticleTitle" content="国务院关税税则委员会关于调整对原产于某国的部分进口商品加征关税措施的公告"/>'
                 '<meta name="PubDate" content="2026-10-01 10:00:00"/>自2026年11月10日13时01分起，调整税率。')
        us = ("economy,product,announced,effective,measure\nUS,example,2026-10-02,2027-01-01,raise levy\n"
              "US,example,2026-10-02,2028-01-01,raise again\n")
        r = run("--metrics", "GL-TARIFF", data={CN:china, US:us})
        self.assertEqual(len(r["rows"]), 3)
        self.assertEqual([v["role"] for v in r["rows"]], ["current", "input", "history"])
        self.assertTrue(r["rows"][0]["effective_after_cutoff_day"])
        self.assertEqual(r["rows"][-1]["effective_at"],"2026-11-10T13:01:00+08:00")
        with self.assertRaises(ValueError):
            list(t.tariff(us.encode(), "CN"))
        with self.assertRaises(ValueError):
            list(t.tariff((china+"自2028年1月1日起").encode(), "CN"))

    def test_mismatched_sources_and_unsafe_inputs(self):
        for url in (PMI, PMI+"?token=x", gl.BDI, gl.SCFI, gl.BDI+"?token=x", INDIA, "https://127.0.0.1/Baltic", MOTIR+"?secret=x"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                gl.arguments(["--metrics", "GL-BDI", "--file", url, "n/a"])
        self.assertIsNone(gl.article(PMI+"?key=x"))
        self.assertIsNone(gl.article("https://www.moea.gov.tw.evil.org/"+MOEA.split("/", 3)[-1]))
        self.assertEqual(gl.article(MOEA), "taiwan")

    def test_discovery_uses_only_expected_links(self):
        links = (f'<a href="{KCS.replace("&", "&amp;")}">2026년 10월 1일 ~ 10월 10일 수출입 현황</a>'
                 f'<a href="{MOTIR}">수출입 현황</a><a href="https://example.com">수출입 현황</a>')
        with patch.object(gl, "fetch", side_effect=lambda url: {gl.KCS:links.encode(), KCS:KR.encode()}[url]) as get:
            r = run("--metrics", "GL-KR10", "--periods", "1")
        self.assertEqual(r["rows"][0]["value"], "-1.2")
        self.assertEqual(get.call_count, 2)

    def test_known_release_directories_and_dynamic_browser(self):
        india = "https://www.mospi.gov.in/uploads/latestReleases/latest_release_123_GDP_2025-26.pdf"
        tw = "https://www.moea.gov.tw/Mns/DOS_E/Publish/wHandPublish_File.ashx?pub_id=10"
        self.assertEqual(gl.article(india), "india")
        self.assertEqual(list(gl.links(f'<a href="{tw}"><img alt="Export Orders"/></a>'.encode(), "taiwan")),
                         [(tw, "Export Orders")])
        with patch.object(gl, "rendered", return_value=f'<a href="{india}">Quarterly GDP</a>'.encode()) as render:
            with patch.object(gl, "fetch", return_value=IND.encode()) as get:
                r = run("--metrics", "GL-INDIA", "--browser", "--periods", "1")
        render.assert_called_once_with(gl.INDIA)
        get.assert_called_once_with(india)
        self.assertEqual(r["rows"][0]["period"], "2026Q1")

    def test_reviewed_release_list_uses_existing_allowlist_and_scope(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"links"
            motir = MOTIR + "?bbsCdN=2&pageIndex=1"
            path.write_text(motir+"\n"+INDIA+"#page=1\n")
            args = ["--metrics", "GL-KRCHIP","GL-INDIA","--release-list",str(path),"--periods","1"]
            with patch.object(gl, "fetch", side_effect={motir:TRADE.encode(), INDIA:IND.encode()}.__getitem__):
                data = run(*args)
            self.assertEqual(data["missing"],[])
            for bad in (INDIA+"?token=bad", PMI, "https://example.com/file", MOTIR+"?pageIndex=2&private=x"):
                path.write_text(bad)
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    gl.arguments(args)

    def test_directory_failure_does_not_discard_other_metrics(self):
        def fetch(url):
            if url == gl.SCFI:
                return SCFI.encode()
            raise OSError("/private/does-not-belong-in-output")
        with patch.object(gl, "fetch", side_effect=fetch):
            r = run("--metrics", "GL-SCFI", "GL-TWORDERS", "--purpose", "personal-education")
        self.assertEqual(r["missing"], ["GL-TWORDERS"])
        self.assertIn(gl.TAIWAN, r["attempts"])
        self.assertNotIn("/private/", str(r))

    def test_disagreement_and_file_only_no_network(self):
        data = {gl.SCFI:SCFI, gl.SCFI_HISTORY:"date,SCFI\n2026-10-09,1450\n"}
        with patch.object(gl, "fetch") as f:
            r = run("--purpose", "personal-education", "--metrics", "GL-SCFI", data=data)
        f.assert_not_called()
        self.assertIn("冲突", r["issues"]["GL-SCFI"])
        self.assertEqual(r["missing"], ["GL-SCFI"])
        self.assertEqual([x["period"] for x in r["rows"]], ["2026-09-25"])

    def test_frozen_scope_no_widening(self):
        manifest = dict(scope={"asOf": "2026-12-20T12:00Z", "purpose": "personal-education"}, expected_metrics=["GL-SCFI"])
        with patch("scripts.codex_collect._read_manifest", return_value=manifest):
            args = gl.arguments(["--manifest", "test", "--offline"])
            self.assertEqual(args.metrics, ["GL-SCFI"])
            self.assertEqual(args.purpose, "personal-education")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                gl.arguments(["--manifest", "test", "--metrics", "GL-BDI"])
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                gl.arguments(["--manifest", "test", "--as-of", "2030-01-01T00:00Z"])
