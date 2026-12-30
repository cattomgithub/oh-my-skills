"""Offline exercises of the European browser handoff and public result directories."""
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_eu_sources import eu, eu_rules, eu_surveys, mk, release, run, snapshot, table, tables
from scripts import policy_data


def paths(vintage="JUL26", period="2026-07"):
    head = "vintage,vintage_date,measure,item,time_stamp,date_descr,bin_descr,value\n"
    return (head + "".join(
        f"{vintage},{period}-01,{stat},{item},2026-07-31,NULL,NULL,2.1\n"
        for item in ("DFR", "MRO", "MLF", "ESTR") for stat in ("P25", "MEDIAN", "P75"))).encode()


class Fallbacks(unittest.TestCase):
    def test_sma_directory_calendar_and_round(self):
        row = dict(govc_date="23/07/2026", survey_sent="06/07/2026", survey_deadline="08/07/2026",
                   results_publication="24/07/2026")
        index = (b'<dt isoDate="2026-07-24">24 July</dt><dd><a href="/stats/ecb_surveys/sma/shared/pdf/'
                 b'ecb.smar260727_july.en.csv">CSV</a></dd>')
        url, entry = policy_data.sma_release(row, list(policy_data.sma_directory(index)))
        self.assertTrue(url.endswith("260727_july.en.csv"))
        for label in ("Jul-26", "JUL26"):
            rows = list(eu.surveys(paths(label), entry))
            self.assertEqual(len(rows), 12)
            self.assertEqual({r["publication_day"] for r in rows}, {"2026-07-24"})
        for raw in (paths("JUN26"), paths("Jul--26"), paths(period="2026-06")):
            with self.assertRaisesRegex(ValueError, "wrong SMA round"):
                list(eu.surveys(raw, row))
        moved = list(policy_data.sma_directory(index.replace(b"07-24", b"07-25")))
        self.assertEqual(policy_data.sma_release(row, moved)[1]["results_publication"], "2026-07-25")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            policy_data.sma_release(row, moved + [("2026-07-24","july",url)])

    def test_sma_excludes_next_changes_and_preserves_fieldwork_label(self):
        entry = dict(govc_date="03/02/2022", survey_sent="17/01/2022", survey_deadline="20/01/2022",
                     results_publication="11/02/2022")
        raw = paths("JAN22", "2022-01").replace(b"2026-07-31", b"2022-01-31")
        self.assertEqual(len(list(eu.surveys(raw, entry))), 12)
        with self.assertRaises(ValueError):
            list(eu.surveys(raw, dict(entry, survey_deadline="19/01/2022")))
        dist = (b"vintage,measure,item,time_stamp,date_descr,bin_descr,value\n"
                b"SEP23,MEAN,DFR_SIZE_DIST_SEC,,NULL,0 bps,67\n")
        rows = policy_data.sma(dist, dict(govc_date="14/09/2023", survey_sent="28/08/2023",
                                          survey_deadline="31/08/2023", results_publication="18/09/2023"))
        self.assertEqual(list(rows), [])

    @patch.object(eu, "fetch", side_effect=OSError("offline"))
    def test_sma_saved_files_and_directory_cutoff(self, get):
        with tempfile.TemporaryDirectory() as folder:
            calendar, index, csv = [Path(folder) / n for n in ("dates", "index", "results")]
            calendar.write_text("govc_date,survey_sent,survey_deadline,results_publication\n"
                                "23/07/2026,06/07/2026,08/07/2026,24/07/2026\n")
            index.write_text('<dt isoDate="2026-07-25">25 July</dt><dd><a href="/stats/ecb_surveys/sma/shared/pdf/'
                             'ecb.smar260727_july.en.csv">CSV</a></dd>')
            csv.write_bytes(paths())
            args = ["--metrics","EU-SMA-PATH","EU-SMA-ESTR","EU-SMA-DIST","--sma-calendar",str(calendar),
                    "--sma-index",str(index),"--sma-file","2026-07",str(csv)]
            result = run(*args)
            self.assertEqual(result["missing"], ["EU-SMA-DIST"])
            self.assertEqual(result["browser_tasks"][0]["metrics"], ["EU-SMA-DIST"])
            self.assertIn("260727_july", result["rows"][0]["source"])
            self.assertEqual(result["rows"][0]["publication_day"], "2026-07-25")
            early = eu.Reader(eu.arguments(["--as-of","2026-07-24T17:00Z",*args])).collect()
            self.assertFalse(early["rows"])
            get.assert_not_called()

    def test_boursorama_grant_is_conditional_and_secondary(self):
        with patch.object(eu, "fetch", return_value=snapshot()) as get:
            result = run("--metrics","EU-IT10","EU-FR10")
            get.assert_not_called()
            self.assertEqual(set(result["missing"]), {"EU-IT10","EU-FR10"})
            result = run("--purpose","personal-education","--metrics","EU-IT10")
            r, = result["rows"]
            self.assertEqual((r["source_type"],r["access"]), ("secondary","personal-authorized"))
            self.assertNotIn("quoted",r)
            get.reset_mock()
            with tempfile.TemporaryDirectory() as folder:
                f = Path(folder) / "btp.csv"
                f.write_text("table,benchmark,unit,date,gross_yield\nBMK0200,BTP10,%,2026-12-30,3.25\n")
                result = run("--purpose","personal-education","--metrics","EU-IT10","--periods","1","--btp-csv",str(f))
                self.assertEqual(result["rows"][0]["access"], "free-anonymous")
                get.assert_not_called()

    @patch.object(eu, "fetch", side_effect=OSError("offline"))
    def test_pmi_and_ttf_browser_tasks_do_not_leak_to_general(self, get):
        codes = ("--metrics","EU-PMIMFG","EU-PMISVC","EU-TTF")
        self.assertEqual(run(*codes)["browser_tasks"], [])
        link = "https://www.pmi.spglobal.com/Public/Home/PressRelease/" + "7"*32
        result = run(*codes,"--purpose","personal-education","--pmi-url",link)
        jobs = {j["metrics"][0]: j for j in result["browser_tasks"]}
        self.assertEqual(jobs["EU-PMISVC"]["retry"],[link])
        self.assertIn("LTD",jobs["EU-TTF"]["action"])
        text = release()
        split = text.index("March 2026 Flash")
        reordered = (text[split:] + " " + "detail "*500 + text[:split]).replace(
            "Manufacturing PMI:","Manufacturing PMI(3) at")
        self.assertEqual({r["metric"] for r in mk.pmi(reordered)},set(eu_rules.PMI))
        with self.assertRaises(ValueError):
            list(mk.pmi(reordered.replace("Eurozone Manufacturing PMI(3)", "Eurozone Manufacturing Output Index")))

    def test_ttf_cross_checks_both_dates_from_exchange_table(self):
        data = [["Contract Symbol", "LTD (Last Trade Date)", "FSD"],
                ["Jan27","12/30/2026","12/31/2026"],["Feb27","1/28/2027","1/29/2027"]]
        cal = dict(mk.ice_expiries(table(data)))
        self.assertEqual(cal,dict(mk.ice_expiries("\n".join(" | ".join(r) for r in data).encode())))
        raw = (b"exchange,symbol,unit,date,contract,settlement,prev_expiry,expiry,quoted,released\n"
               b"ICE Endex,TFM,EUR/MWh,2026-12-31,2027-02,42,2026-12-30,2027-01-28,"
               b"2026-12-31T17:00+01:00,2026-12-31T18:00+01:00\n")
        self.assertTrue(list(mk.ttf(raw,cal))[0]["expiry_checked"])
        for old, new in ((b"2026-12-30",b"2026-12-29"),(b"2027-01-28",b"2027-01-29")):
            with self.assertRaisesRegex(ValueError,"disagrees"):
                list(mk.ttf(raw.replace(old,new),cal))
        with self.assertRaises(ValueError):
            list(mk.ice_expiries(table(data+[data[-1]])))

    def test_ons_csv_to_html_and_browser(self):
        raw = b"<div>Series ID: <strong>D7NN</strong></div>" + table([["2026 NOV","3.2"],["2026 Q3","3.9"]])
        with patch.object(eu,"fetch",side_effect=[OSError("403"),raw]):
            d = run("--metrics","UK-SERVICE")
        self.assertEqual([r["period"] for r in d["rows"]],["2026-11"])
        self.assertFalse(d["browser_tasks"])
        with patch.object(eu,"fetch",return_value=raw):
            d = run("--metrics","UK-WAGE")
        self.assertEqual(d["browser_tasks"][0]["series"], "KAI9")
        self.assertEqual(d["missing"], ["UK-WAGE"])

    @patch.object(eu, "fetch", side_effect=OSError("offline"))
    def test_ttf_and_calendar_import_does_not_accept_last_trade_as_settlement(self, get):
        with tempfile.TemporaryDirectory() as folder:
            eod, calendar = Path(folder)/"settlements", Path(folder)/"expiry"
            eod.write_text("exchange,symbol,unit,date,contract,settlement,prev_expiry,expiry,quoted,released\n"
                           "ICE Endex,TFM,EUR/MWh,2026-12-29,2027-01,33.1,2026-11-27,2026-12-30,"
                           "2026-12-29T17:15+01:00,2026-12-29T18:00+01:00\n")
            calendar.write_text("Contract Symbol,LTD,FSD\nDec26,11/27/2026,11/30/2026\nJan27,12/30/2026,12/31/2026\n")
            args = ["--purpose","personal-education","--metrics","EU-TTF","--ttf-csv",str(eod)]
            checked = run(*args,"--ttf-expiries",str(calendar))
            self.assertTrue(checked["rows"][0]["expiry_checked"])
            self.assertEqual(checked["browser_tasks"], [])
            get.assert_not_called()
            pending = run(*args)
            self.assertFalse(pending["rows"][0]["expiry_checked"])
            self.assertTrue(pending["browser_tasks"])
            eod.write_text(eod.read_text().replace("settlement","last"))
            rejected = run(*args,"--ttf-expiries",str(calendar))
            self.assertEqual(rejected["missing"], ["EU-TTF"])

    @patch.object(eu, "fetch", side_effect=OSError("offline"))
    def test_mpc_decision_matches_report_week_and_skips_late_issue(self, get):
        with tempfile.TemporaryDirectory() as folder:
            decision = Path(folder) / "mpc"
            decision.write_text("Published on 17 December 2026 Monetary Policy Summary, December 2026 "
                                "At its meeting ending on 16 December 2026, the Monetary Policy Committee (MPC) "
                                "voted unanimously to maintain Bank Rate at 4%.")
            run("--metrics","UK-BANK","--mpc-month","2026-12","--mpc-file",str(decision))
            get.assert_called_once_with(eu_surveys.issue_url(date(2026,12,11)))
            get.reset_mock()
            run("--metrics","UK-BANK","--mpc-file",str(decision),"--week","2027-01-08")
            get.assert_not_called()

    def test_bank_changes_do_not_count_as_mpc_or_trigger_wrong_poll(self):
        changes = table([["Date Changed","Rate"],["01 Jan 26","4.2"]])
        with patch.object(eu,"fetch",return_value=changes), patch.object(eu_surveys,"read_week",return_value=[]):
            d = run("--metrics","UK-BANK")
        self.assertEqual(d["missing"],["UK-BANK"])
        self.assertTrue(d["rows"][0]["level_only"])
        self.assertIsNone(d["survey_search"]["UK-BANK"]["period"])
        self.assertIn("--mpc-file",d["browser_tasks"][0]["option"])

    def test_additional_pre_release_sources(self):
        self.assertIn(date(2026,10,23),eu_surveys.gdp_issues("2026Q3"))
        self.assertIn(date(2027,1,22),eu_surveys.gdp_issues("2026Q4"))
        data = ("MNI Eurozone Inflation Preview – November 2025\nNovember 26, 2025\n"
                "Eurozone – 1000 GMT Dec 2\nEurozone MNI Consensus:\n"
                "• HICP : 3.9% Y/Y (vs 2.1% prior)\n• Core: HICP 3.4% Y/Y (vs 2.2% prior)\n")
        url = "https://media.marketnews.com/Sample_EZCPI_Preview_test.pdf"
        r = list(eu_surveys.mni_preview(data.encode(),url))
        self.assertEqual([(v["metric"], v["value"]) for v in r],[("EU-HICP","3.9"),("EU-COREHICP","3.4")])
        for bad in ("December 2, 2025","December 3, 2025"):
            with self.assertRaises(ValueError):
                list(eu_surveys.mni_preview(data.replace("November 26, 2025",bad).encode(),url))
        with self.assertRaises(ValueError):
            list(eu_surveys.mni_preview(data.replace("Consensus", "Estimates").encode(),url))
        with self.assertRaises(ValueError):
            list(eu_surveys.mni_preview(data.encode(),url+"?private=1"))
