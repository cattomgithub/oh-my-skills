"""GL/XA grant checks against real ledger and handoff code, using synthetic observations."""
import contextlib
import unittest
from unittest.mock import Mock, patch

from report_samples import row
from scripts import gl_pmi, gl_sources as gl, gl_tables, global_rules, policy_rules, xa_sources as xa
from test_cn_research import personal
from test_macro_metrics import extended_sample
import test_macro_metrics as samples


PMI = "https://www.pmi.spglobal.com/Public/Home/PressRelease/" + "a"*32
RAW = """S&P Global J.P.Morgan Global Manufacturing PMI® Global Manufacturing PMI at 51.2 in November.
The J.P.Morgan Global Manufacturing PMI® - a composite index produced by J.P.Morgan and S&P Global -
posted 51.2 in November. Embargoed until 1100 EST (1600 UTC ) 1 December 2026"""


def grant(metric, url, series, unit, secondary=False):
    period = "2025-01" if metric == "GL-PMI" else "2025-02-05"
    item = row("Evidence",metric,metric,period,51,unit,"history" if metric.startswith("XA-") else "current",
               public_url=url,series=series).replace("free-anonymous","personal-authorized")
    if secondary:
        item = item.replace("<tr ",'<tr data-source="secondary" ')
    return item


class GlobalAudit(unittest.TestCase):
    check_html = samples.MetricTests.check_html

    def test_global_specific_permission_and_sources(self):
        for metric, url, wrong in [
                ("GL-PMI",PMI,"https://www.spglobal.com/market-intelligence/en/solutions/products/pmi"),
                ("GL-BDI",gl.BDI,"https://www.balticexchange.com/en/data-services/"),
                ("GL-SCFI",gl.SCFI,gl.SCFI.replace("scfi","ccfi"))]:
            with self.subTest(metric=metric):
                item = grant(metric,url,global_rules.GL_SERIES[metric],"点",metric=="GL-BDI")
                doc = personal([metric],[item])
                self.check_html(doc)
                self.check_html(doc.replace(url,wrong),"specified public source")
                self.check_html(extended_sample([metric],[item]),"personal authorization")
                self.check_html(doc.replace("personal-authorized","free-anonymous"),"personal authorization")
                self.check_html(doc.replace('data-series="'+global_rules.GL_SERIES[metric]+'"',
                                            'data-series="other"'),"global benchmark")
                if metric=="GL-BDI":
                    self.check_html(doc.replace('data-source="secondary"','data-source="public"'),"specified public source")

    def test_every_new_authorized_market_and_measure(self):
        routes = xa.catalog()
        self.assertEqual(global_rules.PERSONAL_GRANTS & policy_rules.PERSONAL_GRANTS,
                         set(global_rules.GL_SERIES) | set(global_rules.XA_SERIES))
        self.assertNotIn("XA-IRON", policy_rules.PERSONAL_GRANTS)
        for m, (series, unit) in global_rules.XA_SERIES.items():
            with self.subTest(metric=m):
                src = routes[m]
                item = grant(m,src["source"],series,unit,src["source_type"]=="secondary")
                self.check_html(personal([], [item]))
                self.check_html(personal([], [item.replace(src["source"], "https://www.cmegroup.com/")]),
                                "specified public source")
                self.check_html(personal([], [item.replace('data-series="'+series+'"','data-series="wrong"')]),
                                "authorized benchmark")
                self.check_html(extended_sample([], [item]),"personal authorization")

    def test_reject_related_but_incorrect_series(self):
        for m, src, kind in [
            ("XA-CSI300", xa.catalog()["XA-CSI300"]["source"].replace("000300","000905"), "public"),
            ("XA-HSI", xa.catalog()["XA-HSI"]["source"].replace("=hsi","=hstech"), "public"),
            ("XA-NASDAQ","https://fred.stlouisfed.org/series/NASDAQ100","secondary"),
            ("XA-SP500","https://fred.stlouisfed.org/series/SP500","public"),
            ("XA-COPPER",xa.catalog()["XA-COPPER"]["source"].replace("_cash","_3m"), "secondary"),
            ("GL-PMI",PMI,"secondary"), ("GL-BDI",gl.BDI,"public")]:
            self.assertFalse(global_rules.source_ok(m,kind,src))

    def test_pmi_matches_only_its_own_directory_item_and_original(self):
        def block(name,url):
            return ('<div class="listItem"><span class="releaseTitle">'+name+'</span>'
                    '<div><a href="'+url+'">View More</a></div></div>')
        raw = (block("JPMorgan Global Composite PMI",PMI.replace("a"*32,"1"*32))
               +block("JPMorgan Global Manufacturing PMI",PMI)
               +block("JPMorgan Global Manufacturing PMI","https://localhost/private")).encode()
        self.assertEqual(list(gl_pmi.releases(raw)),[(PMI,"JPMorgan Global Manufacturing PMI")])
        args = gl.arguments(["--purpose","personal-education","--metrics","GL-PMI","--browser",
                             "--as-of","2026-12-01T16:00Z","--periods","1"])
        browser = Mock()
        with patch.object(gl, "isolated_chrome", return_value=contextlib.nullcontext((browser, RuntimeError))), \
                patch.object(gl, "rendered_directory", return_value=raw) as directory, \
                patch.object(gl_pmi, "press", return_value=RAW.encode()) as press:
            result = gl.Reader(args).collect()
        directory.assert_called_once_with(browser.new_page.return_value, gl_pmi.DIRECTORY, "pmi")
        press.assert_called_once_with(browser.new_page.return_value, PMI)
        r, = result["rows"]
        self.assertEqual((r["value"],r["period"],r["access"]),("51.2","2026-11","personal-authorized"))
        with self.assertRaises(ValueError):
            list(gl_tables.pmi(RAW.replace("posted 51.2","posted 52.9").encode()))
        with self.assertRaises(ValueError):
            list(gl_tables.pmi(("J.P.Morgan Global Composite PMI " + RAW).encode()))
