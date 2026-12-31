"""Contract, timing, fallback and ledger integration tests. No external process or network."""
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

from report_samples import row, scope
import test_macro_metrics as reports
from test_macro_metrics import extended_sample
from scripts import codex_collect, fedwatch, report_record, validate_report as audit
from scripts import vendor_rules as rules, vendor_sources as src, vendor_cli as cli
from scripts.handoff_desktop import rows_from_html


HASH = "a"*64
NOW = datetime(2026, 12, 31, 10, tzinfo=timezone.utc)
STAMP = NOW.isoformat()
PERSONAL = 'personal-education'


def item(key, value="1", **changes):
    spec = rules.CALENDAR[key]
    t = int(spec.verified_event)
    return dict(detail_url=rules.calendar_url(key,t), timestamp=t, country=spec.country,
                item_type="ECONOMIC_DATA", title=spec.title, actual=value) | changes


def parse(key, value="1", **kw):
    return src.event_row(item(key,value,**kw), rules.CALENDAR[key], STAMP, HASH, NOW)


def personal(html):
    return html.replace('"mode": "topic"', '"mode": "topic", "purpose": "personal-education"')


def auth(html, key, raw, provider="futu", digest=HASH):
    attrs = (f'data-provider="{provider}" data-provider-id="{key}" data-provider-value="{raw}" '
             f'data-evidence-sha256="{digest}" data-access="personal-authorized" data-source="secondary"')
    return html.replace('data-access="free-anonymous"',attrs).replace("模拟来源","富途" if provider=="futu" else "同花顺")


class VendorTests(unittest.TestCase):
    check_html = reports.MetricTests.check_html

    def test_all_identities(self):
        self.assertEqual(len(rules.CALENDAR), 125)
        self.assertEqual({s.metric for s in rules.CALENDAR.values() if s.survey == "yes"},audit.SURVEY_METRICS)
        self.assertTrue(rules.GRANTS <= audit.read_catalogue().keys() | src.EXTRAS)
        for key, spec in rules.CALENDAR.items():
            self.assertTrue(spec.verified_label)
            self.assertEqual(parse(key)["metric"],spec.metric)
            self.assertEqual(parse(key)["series"],spec.series)
        self.assertIn("初請",rules.CALENDAR["79"].verified_label)
        self.assertIn("续请",rules.CALENDAR["96"].verified_label)
        self.assertNotIn("536",rules.CALENDAR)
        self.assertNotIn("200",rules.CALENDAR)
        self.assertNotIn("1003000081",rules.HISTORY)
        self.assertNotIn("1003000063",rules.HISTORY)
        self.assertFalse({"CN-TSF","CN-LOANS","CN-CGB10","CN-USDCNH","CN-FIX","CN-ON","CN-NCD"} & rules.GRANTS)

    def test_priority(self):
        routes = src.plan(src.ALL)
        for code in ("US-CPI","US-NFP","EU-GDP","UK-WAGE","JP-GDP","CN-M1","US-FEDWATCH"):
            self.assertEqual(routes[code]["futu"],"primary")
        for code in ("US-HPI","US-DEFICIT","GL-TWORDERS","US-WALCL","JP-CORE"):
            self.assertEqual(routes[code]["futu"],"supplement")
        self.assertEqual(routes["GL-BDI"]["futu"],"lead")

    def test_scale_missing_and_wrong_country(self):
        self.assertEqual(parse("75","-0.6")["value"],"-6.0")
        self.assertEqual(parse("336","-12166")["value"],"-1216600")
        self.assertEqual(parse("79","0")["value"],"0")
        self.assertEqual(parse("96")["metric"],"US-CC")
        self.assertEqual(parse("328")["role"],"input")
        self.assertIsNone(parse("79",None))
        self.assertIsNone(parse("75")["period"])
        for changes in [dict(title="CPI"),dict(country="China"),dict(timestamp=1),dict(item_type="OTHER"),
                        dict(detail_url=item("75")["detail_url"]+"&token=X")]:
            with self.assertRaises(ValueError):
                parse("75",**changes)

    def test_pages_and_conflict(self):
        client = Mock()
        def page(items, done):
            return dict(data=dict(items=items),pagination=dict(page_flag="1234",completed=done)),HASH,STAMP
        client.futu.side_effect = [page([item("75"),item("76")],False),page([item("75","4")],True)]
        issues = {}
        rows = src.calendar(client,{"US-NFP","US-UR"},date(2026,12,1),NOW.date(),NOW,issues)
        self.assertEqual([r["metric"] for r in rows],["US-UR"])
        self.assertTrue(issues)
        self.assertIn("--page-flag",client.futu.call_args.args)
        client.futu.side_effect = [page([],False),page([],False)]
        with self.assertRaises(ValueError):
            src.calendar(client,{"US-NFP"},NOW.date(),NOW.date(),NOW,{})

    def test_history_scale_and_no_automatic_month_subtraction(self):
        client = Mock()
        entry = dict(unit_type="PERCENT",value="0.006",data_time="2026-11-01",release_time="2026-12-09 09:30:00")
        client.futu.return_value = ([entry,dict(entry,value=None)],HASH,STAMP)
        records = src.history(client,"1003000036",NOW,3)
        self.assertEqual(len(records),1)
        self.assertEqual(Decimal(records[0]["value"]),Decimal("0.6"))
        events = [parse("531","0.6"),parse("531","0.7")]
        src.match_periods(events,records)
        self.assertEqual(events[0]["period"],"2026-11")
        self.assertIsNone(events[1]["period"])
        self.assertIn("discrepancy",events[1])
        self.assertFalse(src.history(client,"1003000036",NOW-timedelta(days=30),3))
        with self.assertRaises(ValueError):
            src.history(client,"1003000006",NOW,3)

    def test_binding_requires_same_event(self):
        events = [parse("75","0.6")]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"binding.csv"
            v = "indicator_id,event_time,metric,series,unit,period\n75,1796391000,US-NFP,SA-CHANGE,千人,2026-11"
            for bad in (v.replace("1796391000","1796391001"),v.replace("千人","万人"),
                        v.replace("2026-11","2027-01"),v.replace("NFP","PRIVATE")):
                path.write_text(bad)
                with self.assertRaises(ValueError):
                    src.reviewed_events(path,events)
            path.write_text(v)
            src.reviewed_events(path,events)
            self.assertEqual(events[0]["period"],"2026-11")

    def test_predictions_before_only(self):
        spec = rules.CALENDAR["75"]
        observed = "2026-12-03T12:00:00+00:00"
        data = item("75",None,consensus="9")
        self.assertIsNone(parse("75",None,consensus="9"))
        snap = src.event_row(data,spec,observed,HASH,NOW)
        self.assertEqual(snap["role"],"consensus")
        self.assertEqual(snap["value"],"90")
        actual = src.event_row(dict(data,actual="0"),spec,STAMP,HASH,NOW)
        self.assertNotIn("consensus",actual)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"poll.json"
            saved = dict(consensus_snapshots=[snap],evidence={HASH:dict(provider="futu",
                         command="economic-calendar-list",retrieved=observed)})
            path.write_text(json.dumps(saved))
            self.assertEqual(src.prior_surveys(path,{"US-NFP"},NOW),[snap])
            self.assertEqual(src.prior_surveys(path,{"US-CPI"},NOW),[])
            snap["value"] = "99"
            path.write_text(json.dumps(saved))
            with self.assertRaises(ValueError):
                src.prior_surveys(path,{"US-NFP"},NOW)

    def test_source_approval_and_rejection_end_to_end(self):
        url = rules.history_url("1003000006")
        html = auth(row("H","US-NFP","私人新增","2024-10",12,"千人","history",public_url=url,
                        series="SA-CHANGE"),"1003000006","12000").replace("<tr ",'<tr data-item="value" ')
        full = extended_sample([], [html])
        self.check_html(personal(full))
        self.check_html(full,"invalid provider")
        restored, = rows_from_html(html)
        self.assertTrue({a["name"] for a in restored["extra_attrs"]} <= codex_collect.EXTRA_ATTR_ALLOWLIST)
        self.check_html(personal(extended_sample([], [codex_collect._render_row_html(restored)])))
        for a,b in [("provider-id=\"1003000006","provider-id=\"1003000007"),("12000","12001"),
                    ("personal-authorized","free-anonymous"),("SA-CHANGE","YOY"),
                    ("?indicator_id=", "?secret=bad&indicator_id="),("webapi.futunn.com","webapi.futunn.com.bad.net"),
                    ("data-provider=\"futu\"","data-provider=\"fuyao\"")]:
            self.check_html(personal(extended_sample([], [html.replace(a,b)])),"invalid provider")
        self.assertFalse(audit.public_source("US-NFP","current","secondary",[url]))

    def test_calendar_source_and_auth_eligibility(self):
        event = int(datetime(2025,2,7,13,30,tzinfo=timezone.utc).timestamp())
        html = auth(row("C","US-PRIVATE","私营","2025-01","6.0","千人",public_url=rules.calendar_url("91",event),
                         series="SA-CHANGE"),"91","0.6").replace("<tr ",'<tr data-item="actual" ')
        doc = personal(extended_sample(["US-PRIVATE"],[html]))
        self.check_html(doc)
        self.check_html(doc.replace("indicatorId=91","indicatorId=75"),"invalid provider")
        self.check_html(doc.replace('data-item="actual"','data-item="consensus"'),"invalid provider")

    def test_prompt_and_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            for purpose in ("personal-education","general"):
                plan = dict(scope(),purpose=purpose)
                path = Path(folder)/purpose
                codex_collect.prepare_handoff(task="QA",question="经济",scope=plan,
                    lock=report_record.freeze("QA","经济",plan),work_dir=path)
                prompt = (path/"codex-handoff/prompt-cli.md").read_text()
                self.assertEqual("vendor_sources.py" in prompt,purpose == PERSONAL)

    def test_review_is_scoped_to_the_affected_personal_metric(self):
        def recovery(purpose, *metrics):
            manifest = dict(scope=dict(purpose=purpose),expected_metrics=metrics)
            return codex_collect._vendor_recovery(manifest,Path("/research job/manifest.json"),"/env/bin/python")
        self.assertFalse(recovery("general","US-FEDWATCH","XA-IRON"))
        self.assertFalse(recovery(PERSONAL,"XA-CSI300","US-CPI"))
        watch = recovery(PERSONAL,"US-FEDWATCH")
        iron = recovery(PERSONAL,"XA-IRON")
        self.assertIn('--manifest "/research job/manifest.json" --metrics US-FEDWATCH --no-news', watch)
        self.assertNotIn('xa_sources.py',watch)
        self.assertIn('--metrics XA-IRON --no-browser --periods',iron)
        self.assertNotIn('vendor_sources.py',iron)
        for text in [watch, iron]:
            self.assertIn("probe_failed",text)
            self.assertIn("require_escalated",text)
            self.assertIn("review.preflight",text)
            self.assertNotIn("--no-vendors",text)

    def test_nonzero_probe_classifies_both_streams_without_leaking_them(self):
        for provider, out, err, expected in [
            ("futu", b'{"token":{"status":"not logged in","user":"private"}}', b"", "not_logged_in"),
            ("futu", b"", b"dial tcp: no such host private", "network_error"),
            ("futu", b"", b"Operation not permitted: private", "launch_error"),
            ("futu", b"", b"PERMISSION_DENIED: private", "permission_denied"),
            ("futu", b"", b"unrecognized private details", "probe_failed"),
            ("hithink-finance", b"", b'{"error":{"code":"UPSTREAM_NETWORK_FAILURE","hint":"private"}}',
             "network_error"),
            ("hithink-finance", b'{"error":{"code":"FUYAO_2004","hint":"private"}}', b"", "permission_denied"),
            ("hithink-finance", b'{"error":{"code":"FUYAO_4001","hint":"private"}}', b"", "rate_limited"),
        ]:
            client = cli.Client()
            proc = Mock(returncode=1,stdout=out,stderr=err)
            with self.subTest(expected=expected), patch.object(cli.shutil,"which",return_value="/cli"), \
                 patch.object(cli.os,"access",return_value=True), patch.object(cli.subprocess,"run",return_value=proc) as run:
                self.assertEqual(client.probe(provider),expected)
                op = "macro-fed-watch-target-rate" if provider=="futu" else "symbol search"
                with self.assertRaises(cli.Unavailable) as blocked:
                    client.get(provider,op)
                self.assertEqual(run.call_count,1)
                self.assertNotIn("private",str(client.__dict__)+str(blocked.exception))

    def test_fresh_business_probe_after_sandbox_failure_and_frozen_clock(self):
        restricted = cli.Client()
        fresh = cli.Client()
        reply = [dict(meeting_date="2027-01-27",target_range="4.00-4.25%",probability=100)]
        with patch.object(cli, "now", return_value=NOW), patch.object(cli,"_run",side_effect=[
                cli.Unavailable("futu request failed"),{"token":{"status":"logged in"}},reply]) as run:
            failed = src.collect(restricted, {"US-FEDWATCH"}, NOW)
            self.assertEqual(failed["issues"],{"US-FEDWATCH":"futu probe failed"})
            self.assertEqual(failed["fallback"],["US-FEDWATCH"])
            late = src.collect(fresh, {"US-FEDWATCH"}, NOW-timedelta(seconds=1))
            self.assertEqual(run.call_count,3)
            self.assertEqual(restricted.status["futu"],"probe_failed")
            self.assertEqual(fresh.status["futu"],"ready")
            self.assertTrue(late["policy"]["US-FEDWATCH"]["after_cutoff"])
            self.assertEqual(late["fallback"],["US-FEDWATCH"])

    def test_ready_does_not_mask_business_network_failure(self):
        client = cli.Client()
        with patch.object(cli,"_run",side_effect=[dict(connected=True),
                                                  cli.Unavailable("hithink-finance network error")]):
            with self.assertRaisesRegex(cli.Unavailable,"symbol search: hithink-finance network error"):
                client.fuyao("symbol search","--q","铁矿石")
            self.assertEqual(client.status,{"hithink-finance":"ready"})
            self.assertFalse(client.evidence)

    def test_client_auth_and_retry(self):
        client = cli.Client()
        with patch.object(cli,"_run",return_value={"token":{"status":"not logged in"}}) as run:
            with self.assertRaises(cli.Unavailable):
                client.futu("macro-fed-watch-target-rate")
            self.assertEqual(run.call_count,1)
        with patch.object(cli,"_run",side_effect=[dict(connected=True),cli.Unavailable("RATE_LIMIT",1),{"ok":1}]), \
                patch.object(cli.time,"sleep") as pause:
            data,_,_ = client.fuyao("index history")
            self.assertEqual(data,{"ok":1})
            pause.assert_called_once_with(2)
        with self.assertRaises(ValueError):
            client.futu("order")

    def test_fedwatch_modal_and_malformed_ranges(self):
        client = Mock()
        def grid(a,b):
            return [dict(meeting_date="2027-01-27",target_range=k,probability=v)
                    for k,v in [("4.25-4.50%",b),("4.00-4.25%",a)]]
        client.futu.return_value = grid("50","50"),HASH,STAMP
        r = fedwatch.futu_snapshot(client,NOW)
        self.assertEqual(r["modal_range"],"400-425bp")
        self.assertIsNone(r["quoted"])
        for bad in (grid("49","49"),grid("50","50")*2,[],grid(100,0)[:1],
                    [dict(x,target_range="4.00-4.50%") for x in grid("50","50")]):
            client.futu.return_value = bad,HASH,STAMP
            with self.assertRaises(ValueError):
                fedwatch.futu_snapshot(client,NOW)

    def test_vendor_missing_zero_tail_selects_entire_cme_grid(self):
        client = Mock()
        snapshot = [dict(meeting_date="2027-01-27", target_range="4.00-4.25%", probability="100")]
        client.futu.return_value = snapshot,HASH,STAMP
        text = """Meeting Date Contract Expires
27 Jan 2027 ZQF7 29 Jan 2027
Target Rate (bps) Probability(%)
Now * 1 Day 1 Week 1 Month
400-425 (Current) 100.0% 100.0% 100.0% 99.0%
425-450 0.0% 0.0% 0.0% 1.0%
* Data as of 22 Dec 2026 13:16:04 CT"""
        with patch.object(fedwatch, "read_page", return_value=(text,["400-425bp","425-450bp"])):
            result = fedwatch.live(client,cutoff=NOW)
        self.assertEqual(result["source"],fedwatch.PAGE)
        self.assertEqual(result["missing_vendor_ranges"],["425-450bp"])
        self.assertEqual(result["probabilities_pct"]["425-450bp"],"0.0")
        with patch.object(fedwatch,"read_page",side_effect=ValueError("offline")):
            with self.assertRaisesRegex(ValueError,"after cutoff"):
                fedwatch.live(client,cutoff=NOW-timedelta(days=1))

    def test_fedwatch_formal_and_clock(self):
        rows = []
        for key,series,value,role in [("W1","400-425bp",20,"input"),("W2","425-450bp",80,"current")]:
            raw = row(key,"US-FEDWATCH","会议区间","2025-02-07",value,"%",role,
                      public_url=rules.WATCH,series=series)
            rows.append(auth(raw,"target-rate",value).replace("合成值","富途观测").replace(
                "<tr ",'<tr data-complete="true" data-observed="2025-02-07 22:00 UTC" '
                'data-ranges="400-425bp 425-450bp" data-meeting="2025-03-19" '))
        doc = personal(extended_sample(["US-FEDWATCH"],rows))
        self.check_html(doc)
        self.check_html(doc.replace("富途观测","平台数据"),"observation time")
        self.check_html(doc.replace(HASH,"b"*64,1),"different FedWatch snapshots")
        self.check_html(doc.replace('data-complete="true"','data-complete="false"'),"invalid provider")

    def test_frozen_task_render_and_restore(self):
        from test_codex_collect import _valid_handoff, AS_OF
        params = dict(mode="topic", metrics=["XA-SLOPE","US-PRIVATE"], purpose=PERSONAL, asOf=AS_OF)
        with tempfile.TemporaryDirectory() as tmp:
            wd = Path(tmp)
            lock = report_record.freeze("TEST", "双源", params)
            manifest = codex_collect.prepare_handoff(task="TEST", question="双源", scope=params,
                                                     lock=lock,work_dir=wd)
            payload = _valid_handoff("TEST",params)
            raw = auth(row("C","US-PRIVATE","私营","2026-11","6.0","千人",public_url=item("91")["detail_url"],
                            series="SA-CHANGE",released="2026-12-04 21:30 UTC+8"),"91","0.6")
            payroll, = rows_from_html(raw.replace("<tr ",'<tr data-item="actual" '))
            payroll["retrieved"] = "2026-12-28 12:00 UTC+8"
            payload["rows"].append(payroll)
            for r in payload["rows"]:
                m = r["metric"]
                if m not in {"XA-CSI300","XA-HSI","XA-IRON"}:
                    continue
                ths = m != "XA-HSI"
                attrs = {"provider":"fuyao" if ths else "futu","evidence-sha256":HASH,
                         "provider-value":r["value"].removesuffix(r["unit"])}
                if m == "XA-IRON":
                    url = rules.iron_url("i2705")
                    attrs.update({"item":"settle_price","provider-id":"I2705.DCE","position-total":"380",
                                  "calendar":"complete","calendar-sha256":HASH})
                    r["extra_attrs"] = [a for a in r["extra_attrs"] if not a["name"].endswith("-no")]
                else:
                    url = rules.market_url(m)
                    r["period"]="2026-12-23"
                    attrs.update({"provider-id":rules.MARKETS[m][0],"series":rules.MARKETS[m][1]})
                r.update(access="personal-authorized",source_type="secondary",
                         links=[dict(label="同花顺金融数据 API" if ths else "富途",href=url)])
                r["extra_attrs"].extend({"name":k,"value":v} for k,v in attrs.items())
            ok, errors, _ = codex_collect.validate_and_render(payload,manifest,wd)
            self.assertTrue(ok,errors)
            restored = rows_from_html((wd/"codex-handoff/audit-rows.html").read_text())
            self.assertEqual(restored[-1],payroll)
            payroll["value"]="7千人"
            self.assertFalse(codex_collect.validate_and_render(payload,manifest,wd,write_outputs=False)[0])

    def test_watch_archive_and_official_fallback(self):
        client = Mock()
        response = [dict(meeting_date="2027-01-27",target_range="4.00-4.25%",probability=100)]
        client.futu.return_value = response,HASH,STAMP
        saved = fedwatch.futu_snapshot(client)
        watch=[]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"past.json"
            path.write_text(json.dumps(dict(consensus_snapshots=[],policy={"US-FEDWATCH":saved},
                evidence={HASH:dict(command="macro-fed-watch-target-rate",provider="futu",retrieved=STAMP)})))
            for cutoff in [NOW-timedelta(seconds=1),NOW+timedelta(days=29)]:
                src.prior_surveys(path,{"US-FEDWATCH"},cutoff,watch)
                self.assertFalse(watch)
            src.prior_surveys(path,{"US-FEDWATCH"},NOW,watch)
            self.assertEqual(watch[0]["probabilities_pct"],saved["probabilities_pct"])
        cme = dict(quoted="2026-12-31T09:00:00Z",meeting="2027-01-27",ranges=["400-425bp"],
                   source=fedwatch.PAGE,policy_range="400-425bp",probabilities_pct={"400-425bp":"100"})
        with patch.object(fedwatch,"read_page",return_value=("sample",["400-425bp"])), \
                patch.object(fedwatch,"parse_current",return_value=cme):
            self.assertEqual(fedwatch.live(client,cutoff=NOW)["source"],rules.WATCH)
            self.assertEqual(fedwatch.live(client,cutoff=NOW-timedelta(minutes=1))["source"],fedwatch.PAGE)
            client.futu.side_effect = ValueError("denied")
            self.assertEqual(fedwatch.live(client)["source"],fedwatch.PAGE)

    def test_policy_source_dots_and_routing(self):
        client = Mock()
        client.futu.return_value = ([{"year":2027,"rate":"4.125","vote_count":2},
                                     {"year":2027,"rate":"4.375","vote_count":2}],HASH,STAMP)
        y, = src.dot_counts(client)
        self.assertEqual(Decimal(y["statistics"]["P50"]),Decimal("4.25"))
        client.futu.return_value = ([{"year":2027,"rate":"4.125","vote_count":2}]*2,HASH,STAMP)
        with self.assertRaises(ValueError):
            src.dot_counts(client)

    def test_panel_matching_requires_exact_release_and_unambiguous_period(self):
        jobs = [parse("75"),parse("91"),parse("76")]
        jobs[0]["period"] = "2026-11"
        jobs[2]["event_time"] = "2026-12-04T21:31:00+08:00"
        src.bind_panels(jobs,{})
        self.assertEqual(jobs[1]["period"],"2026-11")
        self.assertIsNone(jobs[2]["period"])
        jobs[1]["period"]="2026-10"
        jobs[2]["event_time"] = jobs[0]["event_time"]
        issues={}
        src.bind_panels(jobs,issues)
        self.assertTrue(issues)
        self.assertIsNone(jobs[2]["period"])
