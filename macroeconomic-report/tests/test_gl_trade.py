"""Public tariff review and licensed SCFI snapshot workflows with synthetic sources."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import gl_sources as gl, gl_tables as tables
from test_gl_sources import run, CN, SCFI


NEW = gl.TARIFF["CN"] + "202612/t20261218_11111.htm"
US = "https://www.whitehouse.gov/presidential-actions/2026/12/new-duty/"
EU = "https://policy.trade.ec.europa.eu/news/new-duty-2026-12-21_en"
ELI = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=OJ:L_202612345"
ANNEX = "https://www.whitehouse.gov/wp-content/uploads/2026/12/annex.pdf"
SIMPLE = ('<meta name="ArticleTitle" content="国务院关税税则委员会关于对某类进口商品调整税率的公告"/>'
          '<meta name="PubDate" content="2026-10-01 09:00:00"/>自2026年11月10日起，降低至5%。')
PLAN = ('<meta name="ArticleTitle" content="国务院关税税则委员会关于下一年关税调整方案的公告"/>'
        '<meta name="PubDate" content="2026-12-18 10:00:00"/>自2027年1月1日起，具体见附件。'
        '<a href="./schedule.pdf">税则表</a><a href="//example.net/other.pdf">其他</a>'
        '<a href="./secret.pdf?token=abc">私有文档</a>')
SCFI_OPTS = ("--metrics", "GL-SCFI", "--purpose", "personal-education")


class TariffReview(unittest.TestCase):
    def test_online_review_checks_for_newer_notices_and_binds_source(self):
        data = {gl.TARIFF["CN"]:f'<a href="{NEW}">国务院关税税则委员会调整</a><a href="{CN}">关税税则委员会税目</a>',
                CN:SIMPLE, NEW:PLAN}
        base = ("economy,product,announced,effective,measure,released,attachment\n"
                "CN,example,2026-10-01,2026-11-10,lower,,")
        with tempfile.TemporaryDirectory() as folder:
            csv = Path(folder)/"checked.csv"
            def review(body):
                csv.write_text(body, encoding="utf-8")
                with patch.object(gl, "fetch", side_effect=lambda url:data[url].encode()):
                    return run("--metrics", "GL-TARIFF", "--file", CN, str(csv))
            r = review(base)
            row, = r["rows"]
            self.assertEqual((row["released"], row["role"]), ("2026-10-01T09:00:00+08:00", "history"))
            self.assertIn(row["notice_evidence"], r["evidence"])
            self.assertEqual(r["tariff_review"]["pending"][0]["source"], NEW)
            self.assertEqual(r["tariff_review"]["unscanned"], ["EU", "US"])
            for bad in (base+gl.TARIFF["CN"]+"202612/unrelated.pdf",
                        base.replace("2026-10-01", "2026-10-02"), base.replace("2026-11-10", "2026-11-11")):
                self.assertFalse(review(bad)["rows"])

    def test_same_day_conflict_keeps_uncontested_goods_only_as_history(self):
        text = ("economy,product,announced,effective,measure\n"
                "CN,product1,2026-10-01,2026-11-10,lower\n"
                "CN,product1,2026-10-01,2026-11-10,raise\n"
                "CN,product2,2026-10-01,2026-11-10,exempt\n")
        r = run("--metrics", "GL-TARIFF", data={CN:text})
        self.assertIn("冲突", r["issues"]["GL-TARIFF"])
        self.assertEqual(r["tariff_review"]["mode"], "offline")
        self.assertEqual(r["missing"], ["GL-TARIFF"])
        self.assertEqual([x["role"] for x in r["rows"]], ["history"])

    def test_unreviewed_annex_never_promotes_stale_notice(self):
        data = {CN:SIMPLE, NEW:PLAN}
        r = run("--metrics", "GL-TARIFF", data=data)
        review = r["tariff_review"]
        self.assertEqual((r["missing"], r["rows"][0]["role"]), (["GL-TARIFF"], "history"))
        self.assertTrue(review["blocked_current"])
        lead, = review["pending"]
        self.assertEqual((lead["announced"], lead["effective"]), ("2026-12-18", "2027-01-01"))
        self.assertTrue(lead["effective_after_cutoff_day"])
        self.assertEqual(lead["attachments"], [dict(source=gl.TARIFF["CN"]+"202612/schedule.pdf", title="税则表")])
        self.assertNotIn("secret.pdf", str(r))
        before = run("--metrics", "GL-TARIFF", data=data, cutoff="2026-12-18T01:59Z")
        self.assertFalse(before["tariff_review"]["pending"])
        self.assertEqual(before["rows"][0]["role"], "current")

    def test_american_and_european_documents_discovered_without_fetching_attachments(self):
        data = {gl.TARIFF["US"]:f'<a href="{US}">Tariff update</a>',
                gl.TARIFF["EU"]:f'<a href="{EU}">New duty on a product</a>',
                US:('<meta property="article:published_time" content="2026-12-22T01:00:00+00:00">'
                    f'<a href="{ANNEX}">Annex</a>'),
                EU:'{"datePublished": "2026-12-21T08:30:00+01:00"}'+f'<a href="{ELI}">Regulation</a>'}
        with patch.object(gl, "fetch", side_effect=lambda url: data[url].encode()) as get:
            r = run("--metrics", "GL-TARIFF")
        us, eu = r["tariff_review"]["pending"]
        self.assertEqual((us["announced"], eu["announced"]), ("2026-12-21", "2026-12-21"))
        self.assertEqual((us["attachments"][0]["source"], eu["attachments"][0]["source"]), (ANNEX, ELI))
        self.assertFalse({ANNEX, ELI}.intersection(call.args[0] for call in get.call_args_list))
        self.assertEqual(gl.article(ELI), "EU")
        self.assertIsNone(gl.article(ELI+"&token=abc"))

    def test_reviewed_product_rows_bind_to_economy_date_and_annex(self):
        data = ("economy,product,announced,effective,measure,released,attachment\n"
                f"US,example,2026-12-21,2027-01-02,adjust,2026-12-22T01:00:00Z,{ANNEX}\n")
        result = run("--metrics", "GL-TARIFF", data={US:data})
        row, = result["rows"]
        self.assertTrue(row["reviewed_extract"] and row["effective_after_cutoff_day"])
        self.assertEqual(row["released"], "2026-12-21T20:00:00-05:00")
        self.assertEqual(result["tariff_review"]["economies_without_rows"], ["CN", "EU"])
        self.assertFalse(run("--metrics", "GL-TARIFF", data={US:data}, cutoff="2026-12-22T00:59Z")["rows"])
        for bad in (data.replace(ANNEX, ELI), data.replace(ANNEX, ANNEX+"?session=x"),
                    data.replace("2026-12-21", "2026-12-22"), data.replace("00Z", "00")):
            with self.assertRaises(ValueError):
                list(tables.tariff(bad.encode(), "US"))
        with self.assertRaises(ValueError):
            list(tables.tariff((data + data.splitlines()[1].replace("01:00", "02:00")).encode(), "US"))


class FreightHistory(unittest.TestCase):
    def test_public_pair_merged_with_checked_history(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"history"
            path.write_text("date,SCFI\n2026-09-18,1300.00\n2026-09-25,1400.03\n", encoding="utf-8")
            with patch.object(gl, "fetch", return_value=SCFI.encode()) as get:
                r = run(*SCFI_OPTS, "--file", gl.SCFI_HISTORY, str(path))
            get.assert_called_once_with(gl.SCFI)
        self.assertEqual(r["scfi_history"]["periods"], ["2026-09-18", "2026-09-25", "2026-10-09"])
        self.assertEqual(r["scfi_history"]["gaps"], [["2026-09-25", "2026-10-09"]])
        self.assertTrue(r["rows"][-1]["reviewed_extract"])
        self.assertTrue(r["browser_tasks"])

    def test_repeated_snapshots_evidence_cutoff_and_authorization(self):
        older = SCFI.replace("2026-10-09", "2026-09-25").replace("2026-09-25", "2026-09-18", 1)
        older = older.replace("1400.03", "1411.05").replace("1389.01", "1400.03")
        with tempfile.TemporaryDirectory() as temp:
            args = []
            for i, html in enumerate((older, SCFI)):
                p = Path(temp)/str(i)
                p.write_text(html, encoding="utf-8")
                args.extend(["--scfi-snapshot", str(p)])
            with patch.object(gl, "fetch") as get:
                result = run(*SCFI_OPTS, *args, data={})
                earlier = run(*SCFI_OPTS, *args, data={}, cutoff="2026-09-30T14:00Z")
            get.assert_not_called()
            self.assertEqual(len(result["evidence"]), 2)
            self.assertEqual(len(result["rows"]), 3)
            self.assertTrue(all(r["source"] == gl.SCFI and r["evidence"] in result["evidence"]
                                and r["access"] == "personal-authorized" for r in result["rows"]))
            self.assertEqual(earlier["scfi_history"]["periods"], ["2026-09-18", "2026-09-25"])
            self.assertNotIn(temp, str(result))
            for opts in (["--metrics", "GL-SCFI"], ["--metrics", "GL-BDI", "--purpose", "personal-education"]):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    gl.arguments(opts+args)

    def test_snapshot_must_be_dated_scfi_table(self):
        for bad in ("date,SCFI\n2026-09-18,100", "上海出口集装箱运价指数 "+SCFI.replace("上海", "中国"),
                    SCFI.replace("2026-09-25", "2026-09-31")):
            with self.assertRaises(ValueError):
                list(tables.scfi(bad.encode(), snapshot=True))
