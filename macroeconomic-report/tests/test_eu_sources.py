"""Synthetic source and boundary tests. These tests require no browser or network."""
import json
import tempfile
import unittest
from datetime import date
from html import escape
from pathlib import Path
from unittest.mock import patch

import report_samples  # set the import root for discovery from either directory
from scripts import eu_calculate as calc, eu_markets as mk, eu_rules, eu_sources as eu
from scripts import eu_surveys, eu_tables as tables, validate_report


def run(*args):
    return eu.Reader(eu.arguments(["--as-of", "2026-12-30T12:00Z", *args])).collect()


def table(rows):
    cells = "".join("<tr>" + "".join(f"<td>{s}</td>" for s in row) + "</tr>" for row in rows)
    return f"<table>{cells}</table>".encode()


def release(version="Flash ", kind=""):
    return (f"News Release Embargoed until 1000 CET (0900 UTC) 12 March 2026 S&P Global "
            f"{version}Eurozone {kind}PMI® March 2026 Flash Eurozone Composite PMI: 72.0 "
            "Flash Eurozone Manufacturing Output Index: 66.6 "
            "Flash Eurozone Services PMI Business Activity Index: 51.1 "
            "Flash Eurozone Manufacturing PMI: 49.1 (Feb: 50.8)")


def snapshot(country="ITA", rate=3.214):
    code = country + "BM10A"
    data = {"symbol": "2x"+code, "tradeDate": "2026-12-28 05:00:00", "last": rate,
            "category": "RTE", "exchangeCode": "RTS"}
    return (f'<h1>{country} BENCHMARK 10A</h1><div data-faceplate-symbol="2x{code}" '
            f'data-ist="2x{code}" data-ist-init="{escape(json.dumps(data))}"></div>').encode()


class Readers(unittest.TestCase):
    def test_full_routes(self):
        codes = {c for c in validate_report.read_catalogue() if c.startswith(("EU-", "UK-"))}
        self.assertEqual(set(eu.catalog()), codes)
        self.assertEqual({k for k, v in eu.catalog().items() if "survey" in v}, codes & validate_report.SURVEY_METRICS)
        self.assertEqual({k for k, v in eu.catalog().items() if "access" in v}, eu_rules.LICENSED_ORIGINALS)
        self.assertEqual({k for k, v in eu.catalog().items() if v.get("secondary_access")=="personal-authorized"},
                         {"EU-FR10", "EU-IT10"})
        self.assertNotIn("EU-SMA-ESTR", codes)

    def test_sparse_jsonstat_uses_axis_codes_not_object_order(self):
        table_id = "namq_10_gdp"
        dims = {"geo": {"DE": 1, "FR": 0}, "na_item": {"B1GQ": 0}, "unit": {"CLV_PCH_PRE": 0},
                "s_adj": {"SCA": 0}, "freq": {"Q": 0}, "time": {"2026-Q1": 0, "2026-Q2": 1}}
        payload = dict(source="ESTAT", updated="2026-09-01T10:00+02:00", id=list(dims),
                       size=list(map(len, dims.values())), value={"0": -0.5, "3": 0},
                       dimension={k: {"category": {"index": d}} for k, d in dims.items()})
        payload["class"] = "dataset"
        wanted = list(tables.observations(table_id, {"EU-DEGDP", "EU-FRGDP"}, "EA21"))
        rows = list(tables.eurostat(json.dumps(payload), table_id, wanted))
        self.assertEqual([(r["metric"], r["period"], r["value"]) for r in rows],
                         [("EU-FRGDP", "2026Q1", "-0.5"), ("EU-DEGDP", "2026Q2", "0")])
        dims["geo"]["DE"] = 0
        with self.assertRaises(ValueError):
            list(tables.eurostat(json.dumps(payload), table_id, wanted))
        ip = list(tables.observations("sts_inpr_m", {"EU-IP", "EU-DEIP"}, "EA20"))
        self.assertEqual([(p["geo"], p["nace_r2"]) for _, p in ip], [("EA20", "B-D"), ("DE", "C")])

    def test_vintage_preserves_hicp_components(self):
        data = [["Euro area annual inflation and its components (%)"], ["", "Annual rate", "Monthly rate"],
                ["", "Oct 26", "Nov 26", "Nov 26"]]
        data.extend([[label, "2.5", value+"e", "0.1e"] for label, value in
                     zip(["All-items HICP", "energy, food, alcohol & tobacco", "Services", "Energy"],
                         ["2.7", "2.2", "2.9", "-3.2"])])
        rows = list(tables.inflation(table(data), "2-01122026-ap"))
        self.assertEqual([(r["value"], r["vintage"]) for r in rows[:2]], [("2.7","flash"), ("2.2","flash")])
        self.assertEqual({r["series"] for r in rows if r["component"]}, {"NRG", "SERV"})
        with self.assertRaises(ValueError):
            list(tables.inflation(table(data).replace(b"2.2e", b"2.2"), "2-01122026-ap"))

    def test_inw_and_projection(self):
        raw = f"KEY,TIME_PERIOD,OBS_VALUE,OBS_STATUS\n{eu_rules.INW},2026-Q2,2.60,A\n".encode()
        self.assertEqual(list(tables.wages(raw))[0]["value"], "2.60")
        with self.assertRaises(ValueError):
            list(tables.wages(raw.replace(b"INWR", b"INWX")))
        data = table([["", "2025", "2026", "2027"], ["Real GDP", "2.2", "1.2", "0.5"]])
        data = data.replace(b"<table>", b"<table><caption>March 2026 (annual percentage changes)</caption>")
        self.assertEqual([r["horizon"] for r in tables.forecasts(data)], ["2026", "2027"])

    def test_ons_and_bank_rate(self):
        raw = b'Title,Regular pay\nCDID,KAI9\n2025,0.1\n2026 JAN,2.5\n2026 FEB,..\n'
        self.assertEqual(list(tables.ons(raw, "UK-WAGE"))[0]["period"], "2026-01")
        with self.assertRaises(ValueError):
            list(tables.ons(raw, "UK-SERVICE"))
        rate = table([["Date Changed","Rate"],["01 Feb 24","4.50"]])
        self.assertEqual(list(tables.bank_rate(rate))[0]["period"], "2024-02-01")

    def test_pmi_sector_and_version(self):
        self.assertEqual({r["metric"]:r["value"] for r in mk.pmi(release())},
                         {"EU-PMIMFG":"49.1", "EU-PMISVC":"51.1"})
        text = release("", "Composite ").replace("PMI® March", "PMI® February").replace(
            "Flash Eurozone Services PMI Business Activity Index:", "Eurozone Services PMI Business Activity Index at")
        r, = mk.pmi(text)
        self.assertEqual((r["vintage"],r["period"],r["value"]), ("final","2026-02","51.1"))
        with self.assertRaises(ValueError):
            list(mk.pmi(text.replace("Eurozone Services PMI", "Flash Eurozone Services PMI")))
        for bad in (release().replace("Eurozone", "Germany"), release().replace("March 2026 Flash", "May 2026 Flash"),
                    release().replace("Manufacturing PMI:", "Manufacturing Output Index:")):
            with self.assertRaises(ValueError):
                list(mk.pmi(bad))

    def test_ttf_with_adjacent_contract_dates(self):
        csv = ("exchange,symbol,unit,date,contract,settlement,prev_expiry,expiry,quoted,released\n"
               "ICE Endex,TFM,EUR/MWh,2026-12-30,2027-01,31.570,2026-11-27,2026-12-30,"
               "2026-12-30T16:00+01:00,2026-12-30T17:00+01:00\n")
        self.assertEqual(list(mk.ttf(csv.encode()))[0]["value"], "31.570")
        for old, new in [("TFM","TTF"), ("EUR/MWh","USD/MWh"), ("2027-01","2027-02"),
                         ("2026-12-30,2027", "2026-12-31,2027"), ("17:00", "15:00")]:
            with self.assertRaises(ValueError):
                list(mk.ttf(csv.replace(old,new).encode()))
        self.assertTrue(eu_rules.ttf_window("2026-12-31","2027-02","2026-12-30","2027-01-28"))

    def test_benchmark_strict_country_and_frequency(self):
        self.assertEqual(list(mk.benchmark(snapshot(), "EU-IT10", False))[0]["period"], "2026-12-28")
        for bad in [snapshot("FRA"), snapshot().replace(b'RTE', b'FUT')]:
            with self.assertRaises(ValueError):
                list(mk.benchmark(bad, "EU-IT10", False))
        raw = b"table,benchmark,unit,date,gross_yield\nBMK0200,BTP10,%,2026-11-09,2.9\n"
        self.assertEqual(list(mk.official_btp(raw))[0]["series"], "BTP10")
        with self.assertRaises(ValueError):
            list(mk.official_btp(raw.replace(b"BMK0200", b"BMK0100")))

    def test_contract_strip_selects_exact_month_after_ltd(self):
        dates = (b"Contract Symbol,FTD,LTD (Last Trade Date),FSD\n"
                 b"Dec26,,11/27/2026,11/30/2026\nJan27,,12/30/2026,12/31/2026\nFeb27,,01/28/2027,01/29/2027\n")
        strip = "exchange,symbol,unit,date,contract,settlement,quoted,released\n"
        for when in ["2026-12-30", "2026-12-31"]:
            for month, price in [("2027-01", 25), ("2027-02", 27)]:
                strip += f"ICE Endex,TFM,EUR/MWh,{when},{month},{price},{when}T17:00+01:00,{when}T18:00+01:00\n"
        calendar = dict(mk.ice_expiries(dates))
        rows = list(mk.ttf(strip.encode(), calendar))
        self.assertEqual([(r["contract"], r["value"]) for r in rows], [("2027-01","25"),("2027-02","27")])
        del calendar["2027-01"]
        with self.assertRaises(ValueError):
            list(mk.ttf(strip.encode(), calendar))

    def test_italian_conflict_and_latest_common_date(self):
        def fetch(url):
            if "bundesbank" in url:
                return (f",{eu_rules.BUND},{eu_rules.BUND}_FLAGS\nunit,PROZENT,\n2026-12-23,2.500,\n").encode()
            if "historique" in url:
                return b"Historique Taux ITA BENCHMARK 10A ITABM10A" + table([
                    ["Date","Dernier","Var. BP"], ["28/12/2026","3,21","0"], ["23/12/2026","3,15","1"]])
            return snapshot()

        with tempfile.TemporaryDirectory() as tmp, patch.object(eu,"fetch",side_effect=fetch):
            f = Path(tmp) / "btp.csv"
            f.write_text("table,benchmark,unit,date,gross_yield\nBMK0200,BTP10,%,2026-12-23,3.154\n")
            args = ["--purpose","personal-education","--periods","1","--btp-csv",str(f),"--metrics","EU-ITSPREAD"]
            r = run(*args)
            spread, = [row for row in r["rows"] if row["metric"] == "EU-ITSPREAD"]
            self.assertEqual((spread["value"],spread["period"]), ("65.400","2026-12-23"))
            f.write_text(f.read_text() + "BMK0200,BTP10,%,2026-12-23,4.500\n")
            conflict = run(*args)
            self.assertIn("EU-ITSPREAD",conflict["missing"])
            self.assertIn("EU-IT10/2026-12-23",conflict["issues"])

    def test_mpc_decision_not_dissent_and_ons_text(self):
        raw = (b"Published on 17 December 2026 Monetary Policy Summary, December 2026 "
               b"At its meeting ending on 16 December 2026, the Monetary Policy Committee (MPC) "
               b"voted by a majority of 7-2 to maintain Bank Rate at 3.25%. Two members voted to increase to 3.5%.")
        item, = tables.decision(raw,"2026-12")
        self.assertEqual((item["period"], item["value"]), ("2026-12-17","3.25"))
        with self.assertRaises(ValueError):
            list(tables.decision(raw,"2026-11"))
        data = b"Series ID: D7NN\n2026 SEP | 2.3\n2026 Q3 | 2.4\n"
        self.assertEqual(len(list(tables.ons(data,"UK-SERVICE"))), 1)
        with self.assertRaises(ValueError):
            list(tables.ons(data,"UK-WAGE"))

    def test_scotia_forecasts_and_preceding_periods(self):
        text = """THE GLOBAL WEEK AHEAD
December 29, 2023
Country Date Time Indicator Period Consensus Latest
EC 01-04 05:00 Euro zone CPI Estimate (y/y) Dec P 1.8 1.9
EC 01-04 05:00 Euro zone Core CPI Estimate (y/y) Dec P -- 1.3
Rate Current Rate Next Meeting Scotia's Forecasts Consensus Forecasts
Bank of England – Bank Rate 4.00 January 5, 2024 4.25 4.50"""
        rows = list(eu_surveys.parse_page(text, date(2023,12,29)))
        self.assertEqual([(r["metric"],r["period"],r["value"]) for r in rows],
                         [("EU-HICP","2023-12","1.8"), ("UK-BANK","2024-01-05","4.50")])
        self.assertFalse(list(eu_surveys.parse_page(text, date(2024,1,5))))

    @patch.object(eu, "fetch", side_effect=OSError("offline"))
    def test_subscope_failures_and_cutoff(self, get):
        r = run("--metrics", "EU-ESTR-DFR", "EU-TTF", "EU-PMIMFG")
        self.assertEqual(get.call_count, 2)
        self.assertEqual(set(r["missing"]), {"EU-ESTR-DFR","EU-ESTR","EU-DFR","EU-TTF","EU-PMIMFG"})
        self.assertTrue(r["needs_web_check"])
        self.assertNotIn("EU-SMA-ESTR", r["requested"])

    def test_derived_four_and_mismatch(self):
        for code,pair in calc.PAIRS.items():
            a,b = [dict(id=metric, metric=metric, value=value, unit="%", period="2026-02-02",
                        series=calc.BONDS.get(metric, "RATE"), released=stamp)
                   for metric,value,stamp in zip(pair, ["2.01","2.145"], ["2026-02-03T11:00+02:00","2026-02-03T10:00Z"])]
            out = calc.calculate(code,a,b)
            self.assertEqual((out["value"], out["released"]), ("-13.500","2026-02-03T10:00:00+00:00"))
            for other in (dict(b,unit="bp"),dict(b,period="2026-02-01"),dict(b,series="TEC10"),dict(b,role="consensus")):
                with self.assertRaises(ValueError):
                    calc.calculate(code,a,other)
