"""Versioned scope, host commands, claim verification and portable legacy context."""
import contextlib
import io
import json
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import report_samples
from scripts import codex_collect as cc, mandate, report_record as rr, report_start
from scripts import report_claims as rc, validate_report as vr
from test_codex_collect import _valid_handoff

ASOF="2027-01-01 01:40 UTC+8"
TERMS=dict(kind="annual",start="2026-01-01",end="2026-12-31")
URL="https://international.schwab.com/story/global-stock-market-outlook"


def point(key,period,value,code="EU-HICP",unit="%"):
    el=vr.Element("tr",{"data-role":"history","data-series":code},1)
    return vr.Observation(key,el,code,"verified",period,unit,Decimal(str(value)),vr.timestamp(ASOF),"同比")


class MandateTests(unittest.TestCase):
    def setUp(self):
        self.d=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.scope=dict(mode="topic",metrics=["XA-US10"],asOf=ASOF)
        self.mandate=mandate.create(self.scope,**TERMS,topics="通胀",references=[URL])
        self.scope["mandate"]=self.mandate
        self.task="task-1"
        self.question="市场回顾"

    def prepare(self,**options):
        scope=self.scope
        w,t=mandate.descriptions(scope["mandate"])
        args=dict(task=self.task,question=self.question,scope=scope,window=w,topics=t,
                  lock=rr.freeze(self.task,self.question,scope),work_dir=self.d/"work")
        return cc.prepare_handoff(**dict(args,**options))

    def test_binding_and_nested_replacement(self):
        m=self.prepare()
        self.assertEqual(rr.freeze(self.task,self.question,vr.strict_json(json.dumps(self.scope))),m["lock"])
        for k,v in [('topics','其他'),('window','12月'),('user_materials',['other']),('snapshots',[{}])]:
            with self.subTest(k=k),self.assertRaises(ValueError):
                cc._check_manifest(dict(m,**{k:v}))
        for k,v in [('topics','新主题'),('references',[]),('material_sha256',['0'*64])]:
            plan=dict(self.scope,mandate=dict(self.mandate,**{k:v}))
            self.assertNotEqual(rr.freeze(self.task,self.question,plan),m["lock"])
        with self.assertRaises(ValueError):
            self.prepare(window="仅12月")

    def test_check_local_material_before_run_but_not_during_replay(self):
        f=self.d/'local.pdf'
        f.write_bytes(b'first')
        self.scope["mandate"]=mandate.create(self.scope,**TERMS,paths=[f])
        m=self.prepare(user_materials=[f])
        self.assertNotIn(str(f),json.dumps(m["scope"]))
        self.assertNotIn(str(f),(self.d/'work/codex-handoff/prompt-desktop.md').read_text())
        f.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.prepare(user_materials=[f])
        cc._check_manifest(m)
        with self.assertRaises(ValueError):
            mandate.check_context(m,read_files=True)
        with self.assertRaisesRegex(ValueError,'reference'):
            mandate.materials([URL])

    def test_unsafe_and_inconsistent(self):
        for mx in [dict(start='2026-01-03'),dict(end='2027-12-31'),dict(topics='file:///private/tmp/foo'),
                   dict(references=['https://127.0.0.1/']),dict(references=[URL+'?token=x'])]:
            with self.subTest(mx=mx),self.assertRaises(ValueError):
                mandate.validate(dict(self.scope,mandate=dict(self.mandate,**mx)))

    def test_legacy_context_reuse_rejects_changes(self):
        scope=dict(mode='topic',metrics=['XA-US10'],asOf=ASOF)
        args=dict(scope=scope,question=self.question,task=self.task,work_dir=self.d,
                  lock=rr.freeze(self.task,self.question,scope))
        m=cc.prepare_handoff(**args,window="全年")
        self.assertEqual(m['window'],'全年')
        with self.assertRaises(ValueError):
            cc.prepare_handoff(**args,window="12月")

    def test_snapshot_cannot_prove_annual_review(self):
        m=self.prepare()
        fixture=_valid_handoff(self.task,self.scope)
        fixture['preprocessing']['coverage_notes']=[URL+" 本次资料未纳入"]
        ok,errors,_=cc.validate_and_render(fixture,m,self.d,write_outputs=False)
        self.assertFalse(ok)
        self.assertIn("AnnualCoverage",str(errors))
        fixture['scope_snapshot']["confidence"]="低"
        fixture["disclosures"]["missing_summary"]="本次仅核实年末截面，历史暂缺，置信度低。"
        ok,errors,summary=cc.validate_and_render(fixture,m,self.d,write_outputs=False)
        self.assertTrue(ok,errors)
        self.assertTrue(summary["history_coverage"]["snapshot_only"])
        fixture["preprocessing"]["coverage_notes"]=["资料未选用"]
        ok,errors,_=cc.validate_and_render(fixture,m,self.d,write_outputs=False)
        self.assertFalse(ok)
        self.assertIn("ResearchUse",str(errors))

    def test_japan_and_single_command(self):
        scope=dict(mode="global",asOf=ASOF,purpose="personal-education")
        with self.assertRaisesRegex(ValueError,"Japan"):
            cc.prepare_handoff(task="j",question="日本",work_dir=self.d,scope=scope,lock=rr.freeze("j","日本",scope))
        store=self.d/"empty"
        store.mkdir()
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf), patch.object(cc,"detect_codex",return_value={"found":True}):
            rc0=report_start.main(["--question",self.question,"--as-of",ASOF,"--year","2026",
                "--purpose","personal-education","--snapshot-dir",str(store),"--reference",URL,
                "--work-dir",str(self.d/"new")])
        s=json.loads(buf.getvalue())
        self.assertEqual(rc0,0,s)
        self.assertEqual((s["expected_count"],len(s["supplements"]),s["survey_count"]),(239,10,22))
        self.assertIn("--host antigravity",s["run"])
        self.assertIn("status",s["status_command"])
        self.assertIn("us_ois.py",Path(s["collector_prompt"]).read_text())
        self.assertIn(URL,Path(s["desktop_prompt"]).read_text())
        self.assertEqual(cc._read_manifest(Path(s["manifest"]))["scope"],s["scope"])


class ClaimsTests(unittest.TestCase):
    def test_direction_threshold_and_chart_windows(self):
        rows={"o":point("o","2026-10",4),"n":point("n","2026-11",3.7)}
        self.assertEqual(rc.comparison(rows,"change",["o","n"],TERMS),"2026-10至2026-11下降0.3个百分点")
        for key,period,amount in [('a','2026-11-27',139),('b','2026-12-07',120),('c','2026-12-30',142.4),
                                  ('d','2026-11-27',95),('e','2026-12-07',94),('f','2026-12-30',99.1)]:
            rows[key]=point(key,period,amount,'EU-FRSPREAD' if key<'d' else 'EU-ITSPREAD','bp')
        result=rc.comparison(rows,"above",["a","f"],TERMS,"40")
        self.assertIn('3个共同观测期中有2期',result)
        self.assertIn('最小值为26bp',result)
        with self.assertRaisesRegex(ValueError,'all common'):
            rc.comparison(rows,"above",["b","f"],TERMS,"40")
        with self.assertRaisesRegex(ValueError,"chart"):
            rc.comparison(rows,"change",["b","c"],TERMS,chart_rows={"a","b","c"})

    def test_price_returns_and_means(self):
        rows={k:point(k,d,v,"XA-SP500","点") for k,d,v in [
            ("prior","2025-12-31","6845.50"),("first","2026-01-02","6858.47"),("last","2026-12-30","7331.44")]}
        self.assertIn("7.098",rc.comparison(rows,"ytd",["prior","last"],TERMS))
        with self.assertRaisesRegex(ValueError,"YTD"):
            rc.comparison(rows,"ytd",["first","last"],TERMS)
        self.assertFalse(rc.annual_history(rows,TERMS)["snapshot_only"])
        quarters={str(i):point(str(i),f"2026Q{i}",i) for i in range(1,5)}
        self.assertIn("2.5%",rc.comparison(quarters,"mean",["1","4"],TERMS))
        del quarters["2"]
        with self.assertRaises(ValueError):
            rc.comparison(quarters,"mean",["1","4"],TERMS)

    def test_claim_text_and_fallback(self):
        rows={k:point(k,d,v,"XA-HYOAS","bp") for k,d,v in [
            ("a","2026-01-31",288),("b","2026-12-30",356)]}
        def errors(text,fallback=""):
            doc=vr.MacroReportParser()
            doc.feed('<section data-section="abstract"></section><section data-section="report-body">'
                     '<figure><div id="oas" data-chart></div></figure><p>'+text+'</p></section>'
                     '<section data-section="audit-trail"></section>')
            v=vr.Validation(doc)
            v.sections={n.get("data-section"):n for n in doc.nodes if n.get("data-section")}
            v.scope={"mandate":dict(TERMS,references=[])}
            v.rows=rows
            with contextlib.redirect_stdout(io.StringIO()):
                rc.audit(v,[{"id":"oas","fallbackSummary":fallback,"option":{"series":[
                    {"data":[{"audit":"a"},{"audit":"b"}]}]}}])
            return v.fails
        tag='<span data-compare="change" data-evidence="a b" data-chart-ref="oas">2026-01-31至2026-12-30上升68bp</span>'
        self.assertEqual(errors(tag),0)
        self.assertGreater(errors(tag.replace("上升","下降")),0)
        self.assertGreater(errors(tag,"2026年1月14日至12月30日"),0)
        for bad in ("反弹至3.7%","持续高于后者逾40个基点","年内收涨约6.9%"):
            self.assertGreater(errors(bad),0,bad)


class PortableReportTests(unittest.TestCase):
    def test_v2_json_numbers_recovery_and_scope(self):
        scope = report_samples.scope()
        day = scope["asOf"][:10]
        scope["mandate"] = mandate.create(scope,kind="snapshot",start=day,end=day)
        raw = report_samples.sample(no_chart=True).replace(json.dumps(report_samples.scope()).encode(),
                                                         json.dumps(scope).encode())
        lock = rr.freeze("roundtrip","检查",scope)
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            directory = Path(tmp)
            report = directory/"checked.html"
            report.write_bytes(rr.attach(raw,"roundtrip","检查",lock))
            dest = directory/"restored"
            self.assertEqual(cc.main(["restore","--work-dir",str(dest),"--report",str(report)]),0)
            handoff = dest / "codex-handoff"
            manifest = cc._read_manifest(handoff/"manifest.json")
            baseline = cc._baseline(handoff,manifest)
            self.assertEqual(manifest["scope"],scope)
            self.assertNotIn("mandate",baseline["scope_snapshot"])
            self.assertEqual(manifest["lock"],lock)
            self.assertEqual(rc.main(["--work-dir",str(dest),"--metric","US-NFP"]),0)

    def test_chart_anchors_cannot_redefine_prior_year(self):
        rows = {k:point(k,d,v,"XA-SP500","点") for k,d,v in
                [("a","2025-12-29","120"),("b","2025-12-31","110"),("c","2026-12-30","115")]}
        with self.assertRaisesRegex(ValueError,"last prior December"):
            rc.comparison(rows,"ytd",["a","c"],TERMS,chart_rows={"a","c"})


class AttachmentTests(unittest.TestCase):
    def test_attach_from_bound_handoff_including_ois(self):
        from unittest.mock import patch
        import re
        import sys
        from scripts import evidence_store, us_ois
        from test_us_ois import trade, zipped, tape, CUTOFF
        from datetime import date
        from test_codex_collect import AS_OF
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        scope = dict(mode="topic", metrics=["US-OIS"], asOf=AS_OF)
        scope["mandate"] = mandate.create(scope, kind="period", start="2026-12-01",end="2026-12-28")
        lock = rr.freeze("attach01","远期节点",scope)
        w,t = mandate.descriptions(scope["mandate"])
        m = cc.prepare_handoff(task="attach01",question="远期节点",scope=scope,lock=lock,work_dir=folder,
                               window=w,topics=t)
        root=folder/"evidence"
        out=folder/"codex-handoff"
        day = date(2026,12,24)
        archive=root/tape.archive_name(day)
        archive.write_bytes(zipped([trade(**{"Execution Timestamp":"2026-12-24T14:05:00Z"})],day))
        with patch.object(us_ois,"now",return_value=CUTOFF):
            self.assertEqual(us_ois.main(["--manifest",str(out/"manifest.json"),"--output-dir",str(root/"ois"),
                                          "--offline","--archive",str(archive)]),0)
        ois=json.loads((root/"ois/us-ois.json").read_text())
        payload=_valid_handoff(m["task"],scope,extra_rows=ois["rows"])
        payload["disclosures"]["ois_coverage"]=ois["ois_coverage"]
        review={"metrics":{"US-OIS":{"method":"direct","files":["ois/us-ois.json"],"note":"合成数据验证"}}}
        (root/"review.json").write_bytes(evidence_store.encode(review))
        (root/"ledger.json").write_bytes(evidence_store.encode(payload))
        cmd=["validate","--work-dir",str(folder)]
        self.assertEqual(cc.main(cmd+["--input",str(root/"ledger.json"),"--review","review.json","--render"]),0,sys.stderr.getvalue()[-620:]+sys.stdout.getvalue()[-600:])
        self.assertEqual(cc.main(cmd+["--replay"]),0)
        self.assertTrue(cc._baseline(out,m,reparse=True))
        rows=(out/"audit-rows.html").read_text()
        intro=(out/"audit-disclosures.html").read_text()
        s=report_samples.sample().decode()
        s=re.sub(r'<section data-section="abstract">.*?<figure>', '<section data-section="abstract">'
                 '<p data-confidence="高">全局置信度高</p><p data-core-claim data-evidence="XA-01">合成短端观测</p>'
                 '</section><section data-section="report-body"><h2 data-evidence="XA-01 XA-02">期限差异</h2><figure>',
                 s,flags=re.S)
        s=re.sub(r'<figure>.*?<div data-chart','<figure><h3>收益率对照</h3><div data-chart',s,flags=re.S)
        s=re.sub(r'</figure>.*?<div class="controls">','</figure><script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script></section><section data-section="audit-trail">'
                 '<h2>资料</h2>'+intro+'<div class="controls">',s,flags=re.S)
        s=re.sub(r'<tbody>.*?</tbody>',lambda _: '<tbody>'+rows+'</tbody>',s,flags=re.S)
        s=s.replace(json.dumps(report_samples.scope()),json.dumps(cc.build_scope_payload(scope,confidence="高")))
        spec=json.loads(re.search(r'id="report-chart-data">(.*?)</script>',s,re.S)[1])
        chart=spec["charts"][0]
        chart['option']['xAxis']['data']=["短端","长端"]
        chart['option']['series'][0]['data']=[
            dict(value=v,period="2026-12-26",unit="%",audit=k) for v,k in [(4.2,"XA-01"),(4.5,"XA-02")]]
        s=re.sub(r'id="report-chart-data">.*?</script>',lambda _:'id="report-chart-data">'+json.dumps(spec)+'</script>',s,flags=re.S)
        base=folder/'draft.html'
        candidate=folder/'candidate.html'
        base.write_text(s)
        def attach():
            with patch.object(sys,"argv",["report_record.py","attach",str(base),"--manifest",
                                         str(out/"manifest.json"),"--lock",lock,"-o",str(candidate)]):
                rr.main()
        try:
            attach()
        except SystemExit:
            self.fail(sys.stderr.getvalue()[-960:]+sys.stdout.getvalue()[-1100:])
        self.assertTrue(candidate.exists())
        candidate.rename(folder / "good.html")
        base.write_text(s.replace("4.20%","4.21%",1))
        with self.assertRaises(SystemExit):
            attach()
        (root/"ois"/archive.name).write_bytes(b"mutated")
        self.assertEqual(cc.main(cmd+["--replay"]),1)
