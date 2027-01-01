"""Single-coupon model and collector-to-ledger evidence boundary tests."""
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

import report_samples
from scripts import ois_curve as curve, us_ois, evidence_store as evidence, codex_collect as cc
from test_us_ois import DAY, CUTOFF, trade, zipped, tape
import test_macro_metrics


def model():
    return dict(curve.CONVENTIONS,agency="示例机构",source="https://www.bis.org/statistics/",
        quoted="2025-02-06T15:00:00-05:00",released="2025-02-06T16:00:00-05:00",
        retrieved="2025-02-07T09:00:00-05:00",spot="2025-02-10",payment_lag_bd=2,
        points=[dict(end="2025-03-12",par_pct="4.00"),dict(end="2025-05-11",par_pct="4.20")])


class CurveTests(unittest.TestCase):
    check_html=test_macro_metrics.MetricTests.check_html

    def setUp(self):
        self.cutoff=datetime.fromisoformat("2025-02-08T00:00:00+00:00")

    def test_repricing_linked_supplement(self):
        rows=curve.build(model(),self.cutoff)
        self.assertEqual([r["role"] for r in rows],["input","input","history"])
        x=Decimal(rows[-1]["value"][:-1])/100
        self.assertLess(abs((1+Decimal(".04")*30/360)*(1+x*60/360)-(1+Decimal(".042")*90/360)),Decimal("1e-10"))
        frozen=report_samples.scope()
        frozen["supplements"]=[curve.CODE]
        sample=(report_samples.sample().decode().replace(json.dumps(report_samples.scope()),json.dumps(frozen))
                .replace("</tbody>","".join(cc._render_row_html(r) for r in rows)+"</tbody>"))
        self.check_html(sample)
        self.check_html(sample.replace(rows[-1]["value"],"4.5%"),"incorrect curve-implied forward")
        self.check_html(sample.replace('data-payment-lag="2"','data-payment-lag="0"',1),"payment convention")

    def test_guard_bad_conventions_and_expired_proof(self):
        for changes in (dict(index="EFFR"),dict(kind="futures"),dict(coupons=2),dict(unit="bp"),
                        dict(day_count="ACT/365"),dict(payment_lag_bd=1),dict(joint_payment=False),
                        dict(released="2025-03-01T00:00:00Z"),dict(source="http://localhost/")):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                curve.build(dict(model(),**changes),self.cutoff)
        with self.assertRaises(ValueError):
            curve.forward("2025-01-02","2025-06-30","2027-03-30","3","4")

    def test_bind_ois_requires_matching_tape_and_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=root/tape.archive_name(DAY)
            path.write_bytes(zipped([trade()]))
            output=root/'quotes'
            records=us_ois.capture(output,CUTOFF,offline=True,archives=[path])
            result=us_ois.rebuild(output,records,CUTOFF,3)
            saved=dict(records,**result,as_of=CUTOFF.isoformat(),metric="US-OIS",limit=3)
            (output/us_ois.SUMMARY).write_bytes(us_ois.encoded(saved))
            def verify(rows):
                return evidence.ois_checks(root,["quotes/us-ois.json"],rows,CUTOFF,{},reparse=True)
            self.assertEqual(len(verify(result["rows"])),1)
            with self.assertRaisesRegex(ValueError,"silently exclude"):
                verify([])
            with self.assertRaisesRegex(ValueError,"ledger node"):
                verify([dict(result["rows"][0],value="3%")])
            (output/path.name).write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError,"source file changed"):
                verify(result["rows"])
