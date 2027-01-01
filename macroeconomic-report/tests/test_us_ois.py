"""Synthetic public tape, named quote, proposal and replay checks. No external requests."""
import contextlib
import csv
import io
import json
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import report_samples
from scripts import codex_collect, evidence_store, report_record, us_ois as ois
from scripts import us_ois_dtcc as tape, us_ois_quotes as quotes
from test_macro_metrics import extended_sample


DAY = date(2026, 12, 30)
CUTOFF = datetime(2026, 12, 31, 17, 40, tzinfo=timezone.utc)


def trade(key="100", **changes):
    row = {
        tape.ID:key, "Action type":"NEWT", "Event type":"TRAD", "Asset Class":"IR",
        "Execution Timestamp":"2026-12-30T20:45:00Z", "Fixed rate-Leg 1":"0.042555",
        "Effective Date":"2027-01-27", "Expiration Date":"2027-03-17", "UPI FISN":"NA/Swap OIS USD",
        "UPI Underlier Name":"USD-SOFR-OIS Compound", "Fixed rate day count convention-leg 1":"A004",
        "Floating rate day count convention-leg 2":"A004", "Package indicator":"FALSE",
        "Notional currency-Leg 1":"USD", "Notional currency-Leg 2":"USD",
    }
    return {**row, **changes}


def zipped(rows, day=DAY, *, omit=(), name=None):
    body = io.StringIO()
    keys = sorted(tape.REQUIRED.union(*(row.keys() for row in rows)) - set(omit))
    w = csv.DictWriter(body, keys, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    raw = io.BytesIO()
    with zipfile.ZipFile(raw,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr(name or tape.archive_name(day)[:-4]+".csv",body.getvalue().encode("utf-8-sig"))
    return raw.getvalue()


def named(**fields):
    node = dict(currency="USD", instrument="OIS", benchmark="SOFR", method="quote",
                agency="Synthetic Research", url="https://www.bis.org/research/study.pdf",
                quote_date="2026-12-29", published_date="2026-12-30", time_kind="day",
                rate="425", unit="bp", tenor="1Mx3M", excerpt="USD SOFR OIS 1Mx3M 425bp")
    return {**node, **fields}


class TapeTests(unittest.TestCase):
    def test_filters_spot_nonstandard_packages_and_both_fixed_legs(self):
        invalid = [
            {"Effective Date":"2027-01-04"}, {"UPI Underlier Name":"USD-SOFR CME Term"},
            {"UPI FISN":"NA/Swap Flt Flt EUR USD"}, {"Notional currency-Leg 2":"JPY"},
            {"Package indicator":"TRUE"}, {"Package indicator":""}, {"Package transaction price":"82"},
            {"Non-standardized term indicator":"TRUE"}, {"Embedded Option type":"CANC"},
            {"Post-priced swap indicator":"TRUE"}, {"Other payment amount":"110"},
            {"Spread-Leg 2":"0.002"}, {"Fixed rate-Leg 2":"0.03"}, {"Fixed rate-Leg 1":"4.2"},
            {"Action type":"MODI"}, {"Event type":"NOVA"}, {"Amendment indicator":"TRUE"},
            {"Expiration Date":"2027-01-02"}, {"Execution Timestamp":"2026-12-31T00:01:00Z"},
        ]
        raw = zipped([trade(),trade("101",**{"Fixed rate-Leg 1":"", "Fixed rate-Leg 2":"-0.00010",
                                              "UPI Underlier Name":"USD-SOFR-COMPOUND","Spread-Leg 1":"0"})]
                     + [trade(str(i),**v) for i,v in enumerate(invalid)])
        nodes, replaced, counts = tape.parse(raw,DAY)
        self.assertFalse(replaced)
        self.assertEqual(sum(counts.values()),len(invalid))
        self.assertEqual([str(n["rate"]) for n in nodes],["4.255500","-0.01000"])
        self.assertIn("固定腿 2",nodes[1]["basis"])

    def test_invalid_schema_archive_identity_and_expiry(self):
        with self.assertRaisesRegex(ValueError,"schema"):
            tape.parse(zipped([trade()],omit={"UPI FISN"}),DAY)
        with self.assertRaisesRegex(ValueError,"archive_identity"):
            tape.parse(zipped([trade()],name="../source.csv"),DAY)
        self.assertEqual(tape.spot_guard(DAY),date(2027,1,4))
        self.assertEqual(tape.spot_guard(date(2027,2,12)),date(2027,2,17))
        self.assertEqual(tape.spot_guard(date(2028,2,27)),date(2028,3,5))

    def test_changes_across_publication_days_even_for_a_changed_benchmark(self):
        now = date(2026,12,31)
        previous = zipped([trade(str(i)) for i in range(1,7)]+[trade("6")])
        changes = zipped([trade(str(i+20),**{tape.OLD:str(i),"Action type":kind,"UPI FISN":""})
                          for i,kind in enumerate(["EROR","CORR","TERM","MODI"],1)],now)
        cutoff = datetime(2027,1,1,0,1,tzinfo=timezone.utc)
        nodes, old_ids, _ = ois._parse(previous,tape.archive_name(DAY),cutoff,cutoff)
        _, replaced, _ = ois._parse(changes,tape.archive_name(now),cutoff,cutoff)
        rows,_,reject = ois.select(nodes,old_ids|replaced,cutoff,12)
        self.assertEqual([r["id"] for r in rows],["US-OIS-5"])
        self.assertEqual(reject["superseded_or_duplicate"],6)
        with self.assertRaisesRegex(ValueError,"publication_day"):
            ois._parse(changes,tape.archive_name(now),cutoff,CUTOFF)

    def test_latest_exact_interval_and_ny_execution_day(self):
        rows = [
            trade("10",**{"Effective Date":"2027-01-08"}),
            trade("11",**{"Execution Timestamp":"2026-12-30T19:30:00Z"}),
            trade("12"),trade("13",**{"Execution Timestamp":"2026-12-30T01:00:00Z"}),
        ]
        nodes, replaced, _ = ois._parse(zipped(rows),tape.archive_name(DAY),CUTOFF,CUTOFF)
        picked, _, _ = ois.select(nodes,replaced,CUTOFF,10)
        self.assertEqual([r["id"] for r in picked],["US-OIS-12","US-OIS-10","US-OIS-13"])
        self.assertEqual([r["role"] for r in picked],["current","input","history"])
        self.assertEqual(picked[-1]["period"],"2026-12-29")
        self.assertEqual(picked[-1]["released"],"2026-12-30T23:59:59+00:00")
        self.assertEqual(picked[-1]["quoted"],"2026-12-30T01:00:00+00:00")
        later = datetime(2027,1,28,tzinfo=timezone.utc)
        self.assertTrue(all(r["role"]=="history" for r in ois.select(nodes,replaced,later,10)[0]))

    def test_revised_schedule_is_not_used_before_publication(self):
        oct_pair = (date(2027,9,15),date(2027,10,27))
        nov_pair = (date(2027,9,15),date(2027,11,17))
        self.assertIn(oct_pair,ois._schedule(datetime(2026,11,12,17,44,tzinfo=timezone.utc)))
        self.assertNotIn(oct_pair,ois._schedule(CUTOFF))
        self.assertIn(nov_pair,ois._schedule(CUTOFF))


class NamedTests(unittest.TestCase):
    def test_day_precision_alternatives_are_not_fabricated_trade_timestamps(self):
        n = quotes.quoted_node(named(),CUTOFF,CUTOFF)
        self.assertEqual(str(n["rate"]),"4.25")
        self.assertIsNone(n["quoted"])
        self.assertEqual(n["released"].isoformat(),"2026-12-30T23:59:59-05:00")
        n = quotes.quoted_node(named(tenor=None,start="2027-04-01",term="3M",
                    excerpt="USD SOFR OIS 2027-04-01 3M 425 bp"),CUTOFF,CUTOFF)
        self.assertEqual(n["term"], "3M")
        self.assertIsNone(n["end"])
        n = quotes.quoted_node(named(tenor=None,start="2027-04-01",end="2027-07-01",method="estimate",
                    quoted="2026-12-29T16:30:00-05:00",unit="%",rate="4.25",
                    excerpt="USD SOFR OIS 2027-04-01 2027-07-01 4.25%"),CUTOFF,CUTOFF)
        self.assertEqual(n["method"], "estimate")

    def test_rejects_wrong_benchmark_ambiguous_tenor_private_or_future_source(self):
        for changed in [dict(method="trade"),dict(benchmark="EFFR"),dict(tenor="3M"),
                        dict(tenor="2Mx3M"),dict(start="2027-01-01"),dict(quote_date="2026-12-31"),
                        dict(published_date="2026-12-31"),dict(quoted="2026-12-28T12:00Z"),
                        dict(url="https://localhost/private"),dict(url="https://www.bis.org/x?token=abc"),
                        dict(agency=""),dict(excerpt="USD TERM SOFR OIS 1Mx3M 425bp"),dict(rate="25"),
                        dict(unit="%"),dict(unit="USD"),dict(rate="NaN"),dict(secret="do-not-copy"),
                        dict(tenor=None,start="2026-12-31",end="2027-03-31",
                             excerpt="USD SOFR OIS 2026-12-31 2027-03-31 425bp")]:
            with self.subTest(fields=changed),self.assertRaises(ValueError):
                quotes.quoted_node(named(**changed),CUTOFF,CUTOFF)

    def test_visible_market_model_is_separate_and_time_bounded(self):
        html = b'''Last update:</strong> <time dateTime="2026-12-30T20:00:00Z">30 December</time>
            <table><caption>3M SOFR forward curve</caption><tr><th>Date</th><th>Forward Rate</th></tr>
            <tr><td>31 Dec 2027</td><td>3.91%</td></tr><tr><td>31 Dec 2028</td><td></td></tr></table>
            <script><tr><td>31 Dec 2029</td><td>4.12%</td></tr></script>'''
        model = quotes.market_leads(html,CUTOFF,CUTOFF)
        self.assertFalse(model["eligible_as_trade"])
        self.assertEqual(len(model["points"]),1)
        with self.assertRaisesRegex(ValueError,"after_cutoff"):
            quotes.market_leads(html.replace(b"12-30",b"12-31"),CUTOFF,CUTOFF)


class OisCliTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(ois, "now", return_value=CUTOFF))
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.out = self.work/"capture"
        self.zip = self.work/tape.archive_name(DAY)
        self.zip.write_bytes(zipped([trade()]))

    def cli(self,*args,rc=0):
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            code=ois.main(["--as-of",CUTOFF.isoformat(),"--output-dir",str(self.out),*map(str,args)])
        self.assertEqual(code,rc,buf.getvalue()[:300])
        return json.loads(buf.getvalue())

    def test_import_replay_and_original_binding(self):
        path = self.work/"bank.json"
        path.write_bytes(ois.encoded([named(),named(benchmark="EFFR")]))
        with patch.object(ois.policy_data,"fetch",side_effect=AssertionError):
            result = self.cli("--archive",self.zip,"--quotes",path,"--offline")
            self.assertEqual(len(result["rows"]),2)
            self.assertEqual(result["attempts"][-1]["reason"],"not_sofr_ois_quote")
            self.assertTrue(self.cli("--replay")["matched"])
            self.cli("--archive",self.zip,"--offline",rc=1)
            summary = self.out/ois.SUMMARY
            raw = summary.read_bytes()
            result["rows"][0]["value"]="9.88%"
            summary.write_bytes(ois.encoded(result))
            self.assertEqual(self.cli("--replay",rc=1)["reason"],"replay_mismatch")
            summary.write_bytes(raw)
            (self.out/self.zip.name).write_bytes(zipped([trade("200")]))
            self.assertEqual(self.cli("--replay",rc=1)["reason"],"source_digest_or_timestamp")

    def test_rejection_no_retry_and_no_fake_current(self):
        denied=HTTPError("https://pddata.dtcc.com/",403,"forbidden",{},None)
        with patch.object(ois.policy_data,"fetch",side_effect=denied) as f:
            result=self.cli(rc=2)
        self.assertEqual(f.call_count,1)
        self.assertEqual(result["attempts"][0]["reason"],"access_denied")
        self.assertFalse(result["rows"])
        self.assertIn("US-OIS",result["excluded_reason"])

    def test_empty_extract_is_a_recorded_failure(self):
        src=self.work/"bank.json"
        src.write_text("[]")
        result=self.cli("--offline","--quotes",src,rc=2)
        self.assertEqual(result["attempts"][0]["reason"],"empty_extract")

    def test_frozen_scope_and_evidence_replay(self):
        scope=dict(mode="topic",asOf=CUTOFF.isoformat(),metrics=["US-OIS"])
        lock=report_record.freeze("test-ois","SOFR 复核",scope)
        codex_collect.prepare_handoff(task="test-ois",question="SOFR 复核",scope=scope,lock=lock,
                                      work_dir=self.work)
        manifest=self.work/"codex-handoff"/"manifest.json"
        folder=self.work/"evidence"
        options=["--manifest",str(manifest),"--offline","--archive",str(self.zip),"--output-dir"]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ois.main(options+[str(self.out)]),1)
            self.assertEqual(ois.main(options+[str(folder/"ois")]),0)
        name="ois/"+ois.SUMMARY
        rows=json.loads((folder/name).read_bytes())["rows"]
        files={}
        matched=evidence_store.ois_checks(folder,[name],rows,CUTOFF,files,reparse=True)
        self.assertEqual(set(matched),{rows[0]["id"]})
        self.assertIn("ois/"+self.zip.name,files)
        with self.assertRaises(ValueError):
            evidence_store.ois_checks(folder,[name],[],CUTOFF,{},reparse=True)
        rows[0]["value"]="0%"
        with self.assertRaises(ValueError):
            evidence_store.ois_checks(folder,[name],rows,CUTOFF,{},reparse=True)

    def test_missing_tape_does_not_discard_named_estimate_or_relabel_it_as_trade(self):
        src = self.work/"bank.json"
        src.write_bytes(ois.encoded(named(method="estimate")))
        with patch.object(ois.policy_data,"fetch",side_effect=[b"<html>unavailable</html>",TimeoutError()]):
            result=self.cli("--quotes",src)
        self.assertEqual(result["required_flags"],["estimated"])
        self.assertEqual([i["reason"] for i in result["attempts"]],["invalid_archive","timeout","ok"])
        self.assertIn("机构估值",result["rows"][0]["basis"])

    def test_rows_can_be_rendered_and_accepted_without_synthetic_quote(self):
        src = self.work/"quotes.json"
        src.write_bytes(ois.encoded(named()))
        result=self.cli("--archive",self.zip,"--offline","--quotes",src)
        html = extended_sample(["US-OIS"],[codex_collect._render_row_html(r) for r in result["rows"]])
        html = html.replace(report_samples.scope()["asOf"],CUTOFF.isoformat())
        html = html.replace("<h2>数据与出处</h2>",'<p data-ois-coverage>'+result["ois_coverage"]+'</p>')
        with contextlib.redirect_stdout(io.StringIO()) as output:
            report = report_samples.inspect_html(html.encode())
        self.assertEqual(report.fails,0,output.getvalue())


if __name__ == "__main__":
    unittest.main()
