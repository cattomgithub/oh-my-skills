"""Iron selection and ledger checks with fictional DCE daily sheets."""
import json
from unittest import TestCase
from unittest.mock import patch

from scripts import xa_iron as iron, xa_iron_browser as browser, xa_sources as xa
from test_xa_sources import read
import test_macro_metrics as samples
from report_samples import sample


DATA = """date,ordinal,contract,open_interest,settlement,previous_settlement,change
2025-05-15,88,i2509,103,700,701,3
2025-05-15,88,i2506,103,710,702,-1
2025-05-15,88,TOTAL,206,,,2
2025-05-16,89,i2506,95,708,710,-8
2025-05-16,89,i2509,140,678,700,37
2025-05-16,89,TOTAL,235,,,29
2025-05-19,90,i2506,144,715,708,49
2025-05-19,90,i2509,94,685.5,678,-46
2025-05-19,90,TOTAL,238,,,3
"""


def split_tables():
    header = ["","","开盘价","最高价","最低价","收盘价","前结算价","结算价",
              "涨跌","涨跌1","成交量","持仓量","持仓量变化","成交额"]
    days = {}
    for line in DATA.splitlines()[1:]:
        day, n, c, oi, settle, prev, change = line.split(",")
        sheet = days.setdefault(day, dict(date=day, ordinal=int(n), tables=[
            [header], [], [["品种名称","合约"]+[""]*12], []]))
        sheet["tables"][1].append([""]*5+["681",prev,settle,"","","",oi,change,""])
        names = ["总计",""] if c=="TOTAL" else ["铁矿石",c]
        sheet["tables"][3].append(names+[""]*12)
    return list(days.values())


def collect(data=DATA, end="2025-05-19T18:00+08:00"):
    return read(["XA-IRON"],{iron.URL:data.encode()},2,"general",end)


class IronTests(TestCase):
    check_html = samples.MetricTests.check_html

    def test_no_api_prior_interest_tie_and_roll(self):
        result = collect()
        self.assertFalse(result["deferred"] or result["missing"])
        first, second = result["rows"]
        self.assertEqual((first["contract"], first["value"]),("i2506","708"))
        self.assertEqual((second["contract"],second["value"],second["selection_day"],second["open_interest"]),
                         ("i2509","685.5","2025-05-16",140))
        self.assertTrue(second["roll"])
        self.assertEqual((second["access"],second["source_type"]),("free-anonymous","public"))
        self.assertNotIn("released",second)

    def test_dom_extract_and_browser_route(self):
        with patch.object(browser, "capture", return_value=split_tables()) as capture, \
                patch.object(xa.policy_data, "fetch", side_effect=AssertionError("unexpected GET")):
            result = xa.Reader(xa.arguments(["--metrics","XA-IRON","--periods","2"])).collect()
        capture.assert_called_once()
        self.assertEqual([r["value"] for r in result["rows"]],["708","685.5"])
        sheets = split_tables()
        sheets[-1]["tables"][3].pop()
        self.assertTrue(collect(json.dumps(sheets))["missing"])

    def test_conflict_or_gap_does_not_promote_prior_day(self):
        for bad in (DATA.replace(",90,",",92,"),DATA.replace(",678,-46",",670,-46"),
                    DATA.replace("685.5","-"),DATA.replace(",94,685.5",",96,685.5"),
                    DATA.replace("i2509,94","i2509-C-650,94"),DATA.replace(",238,,,",",240,,,")):
            with self.subTest(bad=bad[-97:]):
                r = collect(bad)
                self.assertEqual(r["missing"],["XA-IRON"])
                self.assertTrue(all(x["role"]=="history" for x in r["rows"]))

    def test_before_close_and_future_session(self):
        result = collect(end="2025-05-19T14:59:59+08:00")
        r, = result["rows"]
        self.assertEqual(r["period"],"2025-05-16")
        self.assertNotIn("roll",r)

    def test_unavailable_retains_browser_task(self):
        with patch.object(browser,"capture",side_effect=ValueError("HTTP 412")):
            result = xa.Reader(xa.arguments(["--metrics","XA-IRON"])).collect()
        self.assertEqual(result["missing"],["XA-IRON"])
        self.assertEqual(result["browser_tasks"][0]["source"],iron.URL)
        self.assertEqual(result["attempts"][iron.URL],"HTTP 412")

    def test_audit_contract_and_source(self):
        doc = sample().decode()
        self.check_html(doc)
        self.check_html(doc.replace(iron.URL,iron.DELAYED),"specified public source")
        for old,new in [('contract="i2505"','contract="i2509"'),('trade-no="20"','trade-no="21"'),
                        ('i2509=100','i2509=600'),('data-open-interest="321"','data-open-interest="99"')]:
            self.check_html(doc.replace(old,new),"expected DCE iron settlement")
