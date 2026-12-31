"""Synthetic inputs and temporary directories only."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from zipfile import ZipFile

import test_cn_markets as bond
import test_cn_research as china
import test_gl_pmi as pmi
import test_jp_sources as japan
import test_macro_metrics as macro
import test_xa_markets as xa
from report_samples import row
from scripts import (cn_markets, cn_tma, codex_collect as cc, customs_pair, evidence_store,
                     fedwatch_history as hist, jp_sources, market_timing, pmi_import, snapshots,
                     xa_browser, xa_markets, xa_sources)

OBS = datetime.fromisoformat("2026-02-09T19:12:00+08:00")
HIST = b"Date,375-400,400-425,425-450\n2026-01-02,0,0.5,99.5\n2026-01-05,0,10,90\n"


def history(raw=HIST,**kwargs):
    opts=dict(meeting="2026-01-28",ranges=["375-400bp","400-425bp","425-450bp"],
              retrieved=OBS,cutoff=OBS,scale="percent")
    return hist.read(raw,**(opts|kwargs))


class SnapshotTests(TestCase):
    check_html=macro.MetricTests.check_html

    def setUp(self):
        self.d=Path(self.enterContext(TemporaryDirectory()))
        self.s=self.d/"source"
        self.work=self.d/"work"
        self.h=self.work/"codex-handoff"

    def prepare(self,metrics,cutoff=OBS,materials=None):
        scope=dict(mode="topic",metrics=metrics,asOf=cutoff.isoformat(),purpose="personal-education")
        return cc.prepare_handoff(task="checks",question="检查",scope=scope,
             lock=cc.report_record.freeze("checks","检查",scope),work_dir=self.work,
             snapshot_dir=self.s if self.s.exists() else None,user_materials=materials)

    def test_topic_only_all_modes(self):
        pair={"CN-TREASURY","CN-INFRAEX"}
        for plan,total in [(dict(mode="global"),239),(dict(mode="region",regions=["CN"]),99),
                           (dict(mode="topic",metrics=sorted(pair)),24)]:
            codes=cc.expected_metrics(dict(plan,asOf=OBS.isoformat()))[0]
            self.assertEqual(len(codes),total)
            self.assertEqual(pair.intersection(codes),pair if plan["mode"]=="topic" else set())
        with self.assertRaises(ValueError):
            cc.expected_metrics(dict(mode="global",asOf=OBS.isoformat(),critical=["CN-TREASURY"]))

    def test_unregistered_files_are_never_deleted(self):
        self.prepare(["CN-IP"])
        for name in ("manifest.jsonm.json","receipt.json","log.txt","unknown"):
            p=self.h/name
            p.touch()
            with self.assertRaisesRegex(ValueError,"unregistered"):
                cc._read_manifest(self.h/"manifest.json")
            self.assertTrue(p.exists())
            p.unlink()
        (self.h/"handoff.json").symlink_to(self.h/"manifest.json")
        with self.assertRaisesRegex(ValueError,"unsafe"):
            cc.check_directory(self.h)

    def test_bond_observation_not_a_schedule(self):
        with patch.object(cn_markets,"fetch",return_value=bond.curves().encode()),patch.object(
                snapshots.vendor_cli,"now",return_value=OBS):
            data=snapshots.take("bonds")
        path=snapshots.persist(self.s,"bonds",data)
        with self.assertRaises(ValueError):
            cn_markets.replay_bonds(path,OBS-timedelta(seconds=1))
        r=cn_markets.replay_bonds(path,OBS)
        self.assertEqual(len(r["rows"]),9)
        self.assertEqual(r["rows"][-1]["inputs"],["CN-MTN3","CN-CGB3"])
        self.assertEqual(r["rows"][0]["time_kind"],"observed")
        with self.assertRaises(ValueError):
            cn_markets.replay_bonds(path,OBS,"2026-02-10")
        m=self.prepare(["CN-CGB1","CN-CGB2"])
        snap,=m["snapshots"]
        p=self.work/"evidence"/snap["file"]
        path.write_bytes(b"late change")
        self.assertTrue(cc._read_manifest(self.h/"manifest.json"))
        p.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError,"snapshot changed"):
            cc._read_manifest(self.h/"manifest.json")

    def test_credit_topic_includes_two_linked_inputs(self):
        with patch.object(cn_markets,"fetch",return_value=bond.curves().encode()),patch.object(
                snapshots.vendor_cli,"now",return_value=OBS):
            data=snapshots.take("bonds")
        path=snapshots.persist(self.s,"bonds",data)
        m=self.prepare(["CN-CREDIT"])
        self.assertEqual([r["kind"] for r in m["snapshots"]],["bonds"])
        rows=snapshots.replay(path,"bonds",OBS,{"CN-CREDIT"},1)
        self.assertEqual({r["metric"] for r in rows},{"CN-CGB3","CN-MTN3"})
        self.assertTrue(all(r["role"]=="input" for r in rows))

    def test_ordinary_dce_two_day_proof_replays_without_backdating(self):
        files=[]
        when=datetime.fromisoformat("2026-12-31T16:45:00+08:00")
        for day,number,prior,settle,oi,change in [(30,241,655,650,120,10),(31,242,650,647,100,-20)]:
            p=self.d/f"day{day}.txt"
            lines=["开盘价 最高价 最低价 收盘价 前结算价 结算价 涨跌 涨跌1 成交量 持仓量 持仓量变化 成交额",
                   f"600 700 580 640 {prior} {settle} 1 2 90 {oi} {change} 990",f"90 {oi} {change} 990",
                   "品种名称 合约","铁矿石 i2701","总计"]
            p.write_text(f"查询日期：202612{day} 本年第{number}个交易日\n"+"\n".join(lines))
            files.append(p)
        with patch.object(snapshots.vendor_cli,"now",return_value=when):
            record=snapshots.iron_capture(files)
            raw=snapshots.encode(record)
            r,=snapshots.iron_rows(raw,when,1)
            self.assertEqual((r["value"],r["open_interest"],r["time_kind"]),("647",120,"observed"))
            with self.assertRaises(ValueError): snapshots.iron_rows(raw,when-timedelta(seconds=1),1)
            record["data"]["sheets"][0]+="\n查询日期：20261230"
            with self.assertRaises(ValueError): snapshots.iron_rows(snapshots.encode(record),when,1)

    def test_future_snapshots_excluded(self):
        obj=snapshots.packet("bonds",{},OBS.isoformat())
        snapshots.persist(self.s,"bonds",obj)
        m=self.prepare(["CN-MTN3"],OBS-timedelta(minutes=1))
        self.assertNotIn("snapshots",m)

    def test_named_china_b_grade_retained_no_surprise(self):
        actual=row("C1","CN-CPI","实值","2024-12",5,"%")
        survey=china.attrs(row("C2","CN-CPI","调查","2024-12",4,"%","consensus",
                           public_url="https://www.yicai.com/news/123.html",
                           released="2025-02-06 11:00 UTC"),survey_grade="B",**{"for":"C1"})
        raw=macro.extended_sample(["CN-CPI"],[actual,survey])
        self.check_html(raw)
        self.check_html(raw.replace('grade="B"','grade="C"'),"China survey")
        surprise=row("C3","CN-CPI","差值","2024-12",1,"百分点","surprise",inputs="C1 C2")
        self.check_html(macro.extended_sample(["CN-CPI"],[actual,survey,surprise]),"grade A survey")

    def test_poll_bank_grades_and_chronology(self):
        data=dict(metric="CN-CPI",period="2025-12",unit="%",value="2.2",
                  published="2026-01-04T12:00+08:00",first_release="2026-01-09T09:30+08:00",
                  source="https://www.yicai.com/news/123.html",pollster="具名调研",
                  kind="survey",excerpt="2025年12月CPI同比预测均值为2.2%。")
        self.assertEqual(snapshots.poll(data)["survey_grade"],"B")
        self.assertFalse(snapshots.poll(dict(data,kind="institution"))["eligible"])
        self.assertTrue(snapshots.poll(dict(data,sample="十家",method="均值",frozen="2026-01-03T12:00+08:00"))["allow_surprise"])
        for change in [dict(frozen="2026-01-07T12:00+08:00"),dict(published=data["first_release"]),
                       dict(unit="点"),dict(period="2025-09"),dict(value="0.1")]:
            with self.assertRaises(ValueError):
                snapshots.poll(data|change)

    def test_history_is_observed_not_quoted(self):
        result=history()
        self.assertEqual(len(result["rows"]),6)
        self.assertTrue(all(x['role']=="history" and "quoted" not in x for x in result["rows"]))
        self.assertFalse(history(cutoff=OBS-timedelta(seconds=1))["rows"])
        self.assertEqual(len(history(periods=1)["rows"]),3)

    def test_official_csv_daily_support_and_explicit_zeroes(self):
        header = "Date,"+",".join("("+r[:-2]+")" for r in hist.CME_BINS)
        cells = [""]*60
        cells[13:17] = ["0.000000","0.401200","0.598800","0.000000"]
        def sample():
            return (header+"\n2026/01/05,"+",".join(cells)).encode()
        r = history(sample(),ranges=None,scale="fraction")
        self.assertEqual(len(r["rows"]),4)
        self.assertEqual(r["omitted_empty_cells"],56)
        self.assertEqual(r["rows"][0]["value"],"0.0000")
        self.assertEqual(r["rows"][1]["value"],"40.1200")
        cells[14]=""
        self.assertRaises(ValueError,history,sample(),ranges=None,scale="fraction")
        self.assertRaises(ValueError,hist.verify_meeting,"FedMeeting_20270127.csv","2027-03-17")

    def test_history_bad_rows_and_missing_tail(self):
        for bad in [HIST.replace(b"0.5",b""),HIST.replace(b"99.5",b"90.1"),
                    HIST.replace(b"2026-01-05",b"2026-01-02"),HIST.replace(b"375-400,",b""),
                    HIST.replace(b"2026-01-02",b"2026-02-02"),b"Meeting Date,2026-01-29\n"+HIST]:
            with self.assertRaises(ValueError): history(bad)
        with self.assertRaises(ValueError): history(scale="fraction")

    def test_excel_fraction_meeting_import(self):
        stream=BytesIO()
        with ZipFile(stream,"w") as z:
            z.writestr("xl/workbook.xml",'<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Historical" r:id="r1"/></sheets></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels",'<Relationships><Relationship Id="r1" Target="worksheets/s.xml"/></Relationships>')
            text=""
            for i,values in enumerate([["Date","(375-400)","(400-425)","(425-450)"],
                                       ["1/2/2026","0","0.125","0.875"]],1):
                text+=f'<row r="{i}">'+''.join(f'<c r="{k}{i}"><v>{v}</v></c>' for k,v in zip("ABCD",values))+'</row>'
            z.writestr("xl/worksheets/s.xml",'<worksheet xmlns="urn:example"><sheetData>'+text+'</sheetData></worksheet>')
        result=history(stream.getvalue(),scale="fraction")
        self.assertEqual(result["rows"][1]["value"],"12.5")

    def test_japanese_history_archive_dates_and_holidays(self):
        raw=("国債金利情報,,(単位 : %)\n基準日,10年,30年\nS63.6.2,5,-\nH31.4.1,1,2\nR7.5.15,1,2").encode("cp932")
        rows=list(jp_sources.t.market(raw))
        self.assertEqual({r["period"]for r in rows},{"1988-06-02","2019-04-01","2025-05-15"})
        r=japan.read(["JP-JGB10"],{jp_sources.YIELD_JA_ARCHIVE:raw})
        self.assertEqual(r["jgb_editions"][jp_sources.YIELD_JA_ARCHIVE]["last"]["JP-JGB10"],"2025-05-15")
        holiday=datetime.fromisoformat("2026-12-31T15:00+09:00")
        self.assertEqual(str(market_timing.jgb_latest_possible(holiday)),"2026-12-29")
        self.assertEqual(market_timing.jgb_due(holiday,{"2026-12-30":{"state":"closed"}}),"2026-12-28")

    def test_hkex_cus_only_and_no_direct_benchmark(self):
        lines=["HKATS Code Last Trading Date / Expiry Date Final Settlement Price / Indicative Price Publish Date",
               "Currency USD/CNH Futures CUS 14-Jan-26 7.1200 14-Jan-26"]
        row_,=cn_tma.settlements(lines,None,1,OBS,OBS)
        combined = lines[1].replace("Futures CUS","Futures & Options / Mini USD/CNH Futures CUS / MCS")
        self.assertEqual(cn_tma.settlements([lines[0],combined],None,1,OBS,OBS),[row_])
        self.assertEqual((row_["role"],row_["period"]),("history","2026-01-14"))
        with self.assertRaises(ValueError):
            cn_tma.settlements([l.replace("CUS","RTF") for l in lines],None,1,OBS,OBS)
        with patch.object(cn_markets,"fetch") as get:
            for domain in ("tma.org.hk","benchmark.tma.org.hk","www.tma.org.hk"):
                with self.assertRaises(ValueError):
                    cn_tma.collect(self.d,"personal-education",url=f"https://{domain}/benchmark/marketdata")
            get.assert_not_called()
        self.assertFalse(cn_tma.is_exchange("https://www.taifex.com.tw/cht/5/fXFSP"))

    def test_chart_drops_only_confirmed_closure_and_reports_it(self):
        lines=xa.CSI+xa_browser.TOOLTIP+xa.CSI_OLD+xa_browser.TOOLTIP+xa.CSI_OLD.replace("12-29","01-01")
        excluded=[]
        rows=list(xa_markets.index_rows(lines.encode(),"XA-CSI300",excluded=excluded))
        self.assertEqual([r["period"] for r in rows],["2026-12-30","2026-12-29"])
        self.assertEqual(excluded[0]["period"],"2026-01-01")
        with self.assertRaises(ValueError):
            list(xa_markets.index_rows((lines+xa_browser.TOOLTIP+xa.CSI_OLD.replace("4025","4030")).encode(),"XA-CSI300"))

    def test_import_month_pair_preserves_both_versions_and_refuses_missing_members(self):
        def sheet(raw):
            year,amount=raw.decode().split()
            return [year+"年11月进出口商品国别（地区）总值表（美元值）","单位：千美元",
                    "国别\t进出口\t出口\t进口\t累计比去年同期±％","\t11月\t1至11月\t11月\t1至11月\t11月\t1至11月",
                    *[f"{name}\t400\t900\t{amount}\t700\t100\t200" for name in ("美国","欧盟","东盟")],
                    "欧盟包括：法国、德国。"]
        records=[]
        with patch.object(customs_pair.cn,"trade_sheet",side_effect=sheet):
            for year,amount in [(2025,110),(2024,100)]:
                path=self.d/f"{year}.xls"
                path.write_text(f"{year} {amount}")
                stamp=f"{year}-12-12T10:00:00+08:00"
                records.append(customs_pair.save(self.d,f"{year}-11",f"https://www.customs.gov.cn/{year}/exports.xls",
                                                 path,stamp,stamp))
            result=customs_pair.compare(self.d,records,OBS)
            self.assertEqual(set(result["missing"]),{"CN-ASEAN"})
            self.assertEqual([r["value"] for r in result["rows"]],[10,10])
            self.assertRaises(ValueError,customs_pair.compare,self.d,records,datetime.fromisoformat("2025-11-30T12:00Z"))
            (self.d/records[0]["artifact"]).write_bytes(b"changed")
            self.assertFalse(customs_pair.compare(self.d,records,OBS)["rows"])

    @skipUnless(find_spec("pypdf"),"optional pypdf")
    def test_pmi_user_material_import_and_replay_without_network(self):
        path=self.d/(pmi.ID+".pdf")
        path.write_bytes(pmi.pdf())
        cutoff=datetime.fromisoformat("2026-05-01T15:00Z")
        manifest=self.prepare(["GL-PMI"],cutoff,[path])
        item=pmi_import.ingest(self.h/"manifest.json","pmi","2026-04")
        self.assertTrue(item["matched"])
        pmi_import.store.run_record(self.work/"evidence",manifest,"pmi",reparse=True)
        with self.assertRaises(ValueError):
            pmi_import.choose([path],"2026-04",cutoff-timedelta(seconds=1))
        with self.assertRaises(ValueError): pmi_import.choose([path],"2026-05",cutoff)

