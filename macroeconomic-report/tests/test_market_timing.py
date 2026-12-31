"""Regression checks for availability, observer upper bounds and cross-market staleness."""

import tempfile
import unittest
from pathlib import Path

from test_xa_sources import T, jp, read

from scripts import market_timing as clock
from scripts import validate_report as audit
from scripts import xa_review


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cutoff = audit.timestamp("2026-12-31T17:02:44+08:00")
        self.file = self.temporary / "times.csv"
        self.prefix = f"XA-US10,CMT10,2025-05-19,4.31,%,{T},2025-05-19T15:30:00-04:00,"
        self.sample = dict(
            metric="XA-US10", series="CMT10", source=T, period="2025-05-19", value="4.31", unit="%"
        )

    def evidence(self, *points):
        rows = [xa_review.TIME_FIELDS + ",time_kind,time_source"]
        for stamp, kind, source in points:
            rows.append(self.prefix + "2025-05-19T" + stamp + "-04:00," + kind + "," + source)
        self.file.write_text("\n".join(rows))
        return xa_review.read_times(self.file, {"XA-US10"}, self.cutoff)

    def test_preferred_time_is_deterministic_across_order(self):
        points = [
            ("23:59:59", "day", T),
            ("16:55:00", "observed", T),
            ("16:30:00", "observed", T),
            ("16:00:00", "release", T),
        ]
        for inputs in (points, list(reversed(points))):
            row = xa_review.annotate(self.sample, self.evidence(*inputs), set())
            self.assertEqual(row["released"], "2025-05-19T16:00:00-04:00")
            self.assertEqual(row["time_kind"], "release")
            self.assertEqual(xa_review.time_review([row], {}), [])
        row = xa_review.annotate(self.sample, self.evidence(*points[:-1]), set())
        self.assertEqual((row["precision"], row["released"]), ("upper", "2025-05-19T16:30:00-04:00"))
        self.assertEqual(xa_review.time_review([row], {})[0]["released"], "")

    def test_no_schedule_or_later_publication_after_observation(self):
        for events in [
            [("16:10:00", "scheduled", T)],
            [("23:59:59", "release", T)],
            [("16:10:00", "day", T)],
            [("16:10:00", "observed", T), ("17:10:00", "release", T)],
            [("16:10:00", "release", T), ("17:10:00", "release", T)],
            [("16:10:00", "release", T + "&token=private")],
        ]:
            with self.subTest(events=events), self.assertRaises(ValueError):
                self.evidence(*events)

    def test_day_upper_bound_never_promotes_to_instant(self):
        for legacy in [True, False]:
            times = self.evidence(("23:59:59", "day", T))
            if legacy:
                self.file.write_text(xa_review.TIME_FIELDS + "\n" + self.prefix + "2025-05-19T23:59:59-04:00")
                times = xa_review.read_times(self.file, {"XA-US10"}, self.cutoff)
            row = xa_review.annotate(self.sample, times, set())
            self.assertEqual((row["precision"], row["time_kind"]), ("day", "day"))
            self.assertEqual(len(xa_review.time_review([row], {})), 1)

    def test_strict_time_attributes_are_checked_by_html_validator(self):
        from test_codex_collect import AS_OF, _valid_handoff
        from test_codex_collect import codex_collect as cc

        scope = dict(mode="topic", metrics=["XA-US10"], asOf=AS_OF)
        m = cc.prepare_handoff(
            task="time",
            question="利率",
            scope=scope,
            lock=cc.report_record.freeze("time", "利率", scope),
            work_dir=self.temporary,
        )
        for kind, expected in [("day", False), ("release", True), ("observed", True), ("scheduled", False)]:
            payload = _valid_handoff("time", scope)
            payload["rows"][0]["extra_attrs"] = [
                {"name": "time-kind", "value": kind},
                {"name": "time-source", "value": T},
            ]
            ok, errors, _ = cc.validate_and_render(payload, m, self.temporary, write_outputs=False)
            self.assertEqual(ok, expected, str(errors))

    def test_stale_jgb_demotes_dependent_spread_and_keeps_history(self):
        us = b"<feed><properties><NEW_DATE>2026-12-25</NEW_DATE><BC_10YEAR>3.15</BC_10YEAR></properties></feed>"
        japan = b"Interest Rate,,(Unit : %)\nDate,10Y,30Y\n2026/12/25,1.1,2.2\n"
        r = read(
            ["XA-JP10", "XA-SPREAD"],
            {jp.ROUTES["yields"]: japan, jp.TREASURY + "2026": us},
            end=self.cutoff.isoformat(),
        )
        self.assertEqual(r["missing"], ["XA-JP10", "XA-SPREAD"])
        self.assertEqual(r["coverage"]["XA-JP10"]["expected_last"], "2026-12-29")
        self.assertEqual({v["metric"] for v in r["rows"] if v["role"] == "history"}, {"XA-JP10", "XA-SPREAD"})
        marks = {"2026-12-29": {"state": "closed"}, "2026-12-28": {"state": "closed"}}
        self.assertEqual(clock.required("XA-JP10", self.cutoff, marks), "2026-12-25")

    def test_derived_time_uses_least_precise_of_latest_tied_inputs(self):
        records = [
            dict(released="2026-12-31T15:00+08:00", time_kind="observed"),
            dict(released="2026-12-31T07:00Z", time_kind="release"),
        ]
        self.assertEqual(clock.derived_kind(records, audit.timestamp), "observed")
        records[1]["released"] = "2026-12-31T08:00Z"
        self.assertEqual(clock.derived_kind(records, audit.timestamp), "release")
