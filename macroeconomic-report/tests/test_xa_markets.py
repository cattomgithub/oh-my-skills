"""Offline extracts of public close panels, London fixings and MOVE tables."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import xa_browser as browser, xa_markets as market, xa_sources as xa


CSI = """沪深300指数 (000300)
更新日期: 2026-12-30 15:00
4050.0025.00(0.62%)
昨收：4025.00
今开：4020.00"""
HANG = """Hang Seng Index
21,234.00
1.11%
+234.00
Previous Close
21,000.00
Today High
21,300.00
Today Low
20,500.00
Updated: 30 Dec 2026 16:09 HKT"""
HSI = HANG + browser.TOOLTIP + "9-12-2026\nHang Seng Index\n20,020.00"
CSI_OLD = "沪深300(000300)\n2026-12-29\n开：4010.00 高：4040.00 低：4000.00 收：4025.00"


def page(title, *rows):
    return ("<title>" + title + "</title><table>" + "".join(
        "<tr>" + "".join("<td>" + x + "</td>" for x in r.split("/")) + "</tr>"
        for r in rows) + "</table>").encode()


GOLD = page("London Fix Prices", "Date/Gold AM/Gold PM/Silver (Noon)",
            "29 Dec 2026/1,020.00/1,023.50/21.345", "30 Dec 2026/1,030.00/-/22.123")
COPPER = page("Westmetall", "date/LME Copper Cash-Settlement/LME Copper 3-month/LME Copper stock",
              "29. December 2026/8,945.50/9,876.50/88,323")
INV = page("ICE BofAML MOVE Historical Data", "Date/Price/Open/High/Low/Change %",
           "Dec 29, 2026/80.00/79.70/80.55/79.05/+0.2%")
EOD = page("INDEX, MOVE End of Day and Historical Quotes", "Date/Open/High/Low/Close/Volume",
           "29 Dec 26/79.70/80.55/79.05/80.00/0")


def run(*codes, files=None, asof="2026-12-30T21:15:00+08:00", purpose="personal-education", flags=()):
    with TemporaryDirectory() as folder:
        argv = ["--no-vendors", "--purpose", purpose, "--metrics", *codes, "--periods", "2", "--as-of", asof, *flags]
        for i, (url, raw) in enumerate((files or {}).items()):
            path = Path(folder) / str(i)
            path.write_bytes(raw)
            argv.extend(["--file", url, str(path)])
        return xa.Reader(xa.arguments(argv)).collect()


class MarketTests(TestCase):
    def test_csi_rendered_quote_and_history(self):
        raw = CSI + browser.TOOLTIP + CSI_OLD
        close, history = market.index_rows(raw.encode(), "XA-CSI300")
        self.assertEqual((close["value"], close["quoted"]), ("4050.00", "2026-12-30T15:00:00+08:00"))
        self.assertEqual((history["period"], history["value"]), ("2026-12-29", "4025.00"))
        self.assertNotIn("released", history)
        self.assertNotIn("quoted", history)
        for bad in [raw.replace("000300", "000301"), raw.replace("25.00(", "25.01("),
                    raw.replace("4040.00", "4012.00"), raw.replace("2026-12-29", "2026-12-30")]:
            with self.assertRaises(ValueError):
                list(market.index_rows(bad.encode(), "XA-CSI300"))
        intraday = raw.replace("15:00", "14:59")
        old, = market.index_rows(intraday.encode(), "XA-CSI300")
        self.assertEqual(old, history)

    def test_csi_variable_precision_and_joined_fields(self):
        for quote in ("4050.525.50", "4,050.5 +25.5", "4050.5025.50", "4050.5 25.50"):
            data = CSI.replace("4050.0025.00", quote)
            close, = market.index_rows(data.encode(), "XA-CSI300")
            self.assertEqual(float(close["value"]), 4050.5)
        for bad in ("4050.5 25.20", "4050.5 -25.5", "4050.5 25.5 12"):
            with self.assertRaises(ValueError):
                market.panel("XA-CSI300", CSI.replace("4050.0025.00", bad))

    def test_short_session_is_date_bound_and_does_not_promote_stale_close(self):
        early = HANG.replace("16:09", "12:08")
        self.assertFalse(list(market.index_rows(early.encode(), "XA-HSI")))
        raw = early.replace("30 Dec", "31 Dec").encode()
        r, = market.index_rows(raw, "XA-HSI")
        self.assertEqual(r["quoted"], "2026-12-31T12:08:00+08:00")
        old = b"series,date,close\nHSI,2026-12-29,21100\nHSI,2026-12-30,21200\n"
        def report(blob, cutoff):
            return run("XA-HSI", files={browser.HSI:blob}, flags=["--offline"], asof=cutoff)
        stale = report(old, "2026-12-31T12:15+08:00")
        self.assertEqual(stale["missing"], ["XA-HSI"])
        self.assertTrue(all(row["role"] == "history" for row in stale["rows"]))
        self.assertEqual(stale["coverage"]["XA-HSI"]["expected_last"], "2026-12-31")
        self.assertEqual(report(raw, "2027-01-01T16:31+08:00")["missing"], [])
        self.assertFalse(report(raw, "2026-12-31T12:07+08:00")["rows"])
        self.assertEqual(report(old, "2026-12-30T13:45+08:00")["rows"][-1]["period"], "2026-12-29")

    def test_hsi_panel_previous_close_requires_completed_session(self):
        raw = HANG.replace("30 Dec 2026 16:09", "31 Dec 2026 12:09").encode()
        result = run("XA-HSI", files={browser.HSI:raw}, flags=["--offline"], asof="2026-12-31T12:10+08:00")
        history, close = result["rows"]
        self.assertEqual((history["period"], history["value"]), ("2026-12-30","21000.00"))
        self.assertNotIn("released", history)
        self.assertEqual(close["role"], "current")
        earlier = run("XA-HSI", files={browser.HSI:raw}, flags=["--offline"], asof="2026-12-31T10:00+08:00")
        self.assertFalse(earlier["rows"])

    def test_confirmed_previous_close_must_agree_with_tooltip(self):
        cutoff = datetime.fromisoformat("2026-12-30T17:00:00+08:00")
        raw = (HANG + browser.TOOLTIP + "29-12-2026\nHang Seng Index\n20,999.00").encode()
        with self.assertRaisesRegex(ValueError, "Previous Close"):
            list(market.index_rows(raw, "XA-HSI", as_of=cutoff))

    def test_hsi_excludes_total_return_and_rejects_intraday(self):
        close, history = market.index_rows(HSI.encode(), "XA-HSI")
        self.assertEqual((close["value"], close["series"]), ("21234.00", "HSI"))
        self.assertEqual(history["period"], "2026-12-09")
        self.assertFalse(list(market.index_rows(HANG.replace("16:09", "12:00").encode(), "XA-HSI")))
        for bad in [HANG.replace("Index", "Index (Total Return)"), HANG.replace("HKT", "JST"),
                    HANG.replace("21,300", "21,200"), HSI.replace("20,020", "2,20,020")]:
            with self.assertRaises(ValueError):
                list(market.index_rows(bad.encode(), "XA-HSI"))

    @patch.object(browser, "render")
    def test_cli_dynamic_and_asof(self, render):
        render.side_effect = lambda u, *_: (HSI if u == browser.HSI else CSI + browser.TOOLTIP + CSI_OLD).encode()
        result = run(*market.INDEXES, asof="2026-12-30T15:45:00+08:00")
        self.assertEqual(render.call_count, 2)
        self.assertEqual(len(result["rows"]), 3)
        self.assertTrue(all(r["access"] == "personal-authorized" and r["source_type"] == "public"
                            for r in result["rows"]))
        self.assertEqual([r["period"] for r in result["rows"] if r["metric"] == "XA-HSI"], ["2026-12-09"])
        self.assertEqual(result["evidence"][browser.CSI]["method"], "browser")
        self.assertEqual(result["browser_tasks"][0]["metrics"], ["XA-HSI"])

    @patch.object(browser, "render", side_effect=AssertionError("no browser"))
    @patch.object(xa.policy_data, "fetch", side_effect=AssertionError("no GET"))
    def test_offline_and_private_scope(self, get, render):
        self.assertEqual(len(run(*market.SOURCES, purpose="general")["missing"]), 6)
        self.assertFalse(run(*market.INDEXES, flags=["--no-browser"])["rows"])
        files = {browser.HSI: b"series,date,close\nHSI,2026-12-30,22342.10\n",
                 browser.CSI: CSI.encode(), browser.METALS: GOLD, browser.COPPER: COPPER, browser.EOD: EOD}
        result = run(*market.SOURCES, files=files, flags=["--offline"])
        self.assertEqual(result["missing"], [])
        self.assertEqual(len(result["rows"]), 7)
        self.assertEqual([r["source"] for r in result["rows"] if r["metric"] == "XA-MOVE"], [browser.EOD])
        self.assertTrue(all(r["source_type"] == "secondary" for r in result["rows"]
                            if r["metric"] not in market.INDEXES))
        with self.assertRaises(ValueError):
            list(market.index_rows(files[browser.HSI], "XA-CSI300"))

    def test_london_pm_only_and_independent_unpublished_session(self):
        rows = list(market.precious(GOLD.replace(b">-<", b">N/A<"), {"XA-SILVER","XA-GOLD"}))
        self.assertEqual([r["value"] for r in rows], ["1023.50","21.345","22.123"])
        self.assertEqual([r["auction_local"] for r in rows], ["15:00","12:00","12:00"])
        for bad in (GOLD.replace(b"Gold PM", b"Gold AM"), GOLD.replace(b"1,023.50", b"1,02"),
                    GOLD.replace(b"30 Dec", b"29 Dec"), GOLD.replace(b"London Fix", b"Spot")):
            with self.assertRaises(ValueError):
                list(market.precious(bad, {"XA-GOLD"}))

    def test_cutoff_before_london_fix_excludes_same_day_later_prices(self):
        result = run("XA-GOLD", "XA-SILVER", files={browser.METALS: GOLD}, flags=["--offline"],
                     asof="2026-12-29T13:00:00+00:00")
        row, = result["rows"]
        self.assertEqual((row["metric"], row["period"]), ("XA-SILVER", "2026-12-29"))
        self.assertNotIn("released", row)

    def test_westmetall_cash_and_historical_year(self):
        row, = market.copper(COPPER, 2026)
        self.assertEqual((row["value"], row["unit"]), ("8945.50","美元/公吨"))
        with self.assertRaises(ValueError):
            list(market.copper(COPPER, 2025))
        with self.assertRaises(ValueError):
            list(market.copper(COPPER.replace(b"Cash-Settlement", b"3-month")))
        url = browser.COPPER + "&year=2025"
        result = run("XA-COPPER", files={browser.COPPER: COPPER, url: COPPER.replace(b"2026", b"2025")},
                     flags=["--offline"])
        self.assertEqual([r["period"] for r in result["rows"]], ["2025-12-29", "2026-12-29"])

    def test_move_series_and_column_identity(self):
        for raw, eod in ((INV,False),(EOD,True)):
            row, = market.move(raw,eod)
            self.assertEqual((row["value"],row["period"]), ("80.00","2026-12-29"))
            for bad in (raw.replace(b"MOVE", b"VIX"), raw.replace(b"80.00", b"88.00")):
                with self.assertRaises(ValueError):
                    list(market.move(bad, eod))

    @patch.object(browser,"render", side_effect=browser.Unavailable("missing optional dependency"))
    @patch.object(xa.policy_data,"fetch")
    def test_optional_dependency_fallback(self, get, render):
        get.side_effect = {browser.METALS:GOLD, browser.MOVE:INV, browser.EOD:EOD}.__getitem__
        result = run("XA-GOLD", "XA-MOVE", "XA-CSI300")
        self.assertEqual(get.call_count, 3)
        self.assertEqual(result["missing"], ["XA-CSI300"])
        self.assertEqual(len(result["rows"]), 2)

    @patch.object(browser,"render", side_effect=ValueError("HTTP 403"))
    @patch.object(xa.policy_data,"fetch", side_effect=AssertionError("no retry"))
    def test_access_denied_and_public_route_guard(self, get, render):
        self.assertFalse(run("XA-GOLD")["rows"])
        with self.assertRaises(ValueError):
            browser.capture(None, browser.HSI+"&token=private", 1, datetime.now(timezone.utc), Exception)
