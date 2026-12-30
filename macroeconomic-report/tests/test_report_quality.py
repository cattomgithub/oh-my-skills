"""Report evidence, data consistency and graceful degradation with synthetic inputs."""

import contextlib
import io
import re
import unittest

from report_samples import QUESTION, TASK, inspect_html, report_record, sample, scope, start


class ReportQualityTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.raw = sample()
        self.lock = report_record.freeze(TASK, QUESTION, scope())

    def attach(self, raw):
        return report_record.attach(raw, TASK, QUESTION, self.lock)

    def assert_rejected(self, old, new, message, *, raw=None):
        base = self.raw if raw is None else raw
        self.assertIn(old, base)
        changed = base.replace(old, new, 1)
        with contextlib.redirect_stdout(io.StringIO()) as logs:
            validation = inspect_html(changed)
        self.assertGreater(validation.fails, 0, logs.getvalue())
        self.assertIn(message, logs.getvalue())
        with self.assertRaises(ValueError):
            self.attach(changed)

    def test_derived_dependencies_and_calculation(self):
        self.assert_rejected(b'data-inputs="U10 J"', b'data-inputs="U10 J0"', "Derivation")
        self.assert_rejected(b">310bp<", b">311bp<", "expected 310")

    def test_release_after_cutoff(self):
        self.assert_rejected(
            b'data-released="2025-02-07 14:00 UTC"', b'data-released="2025-03-07 14:00 UTC"',
            "after report cutoff",
        )

    def test_pragmatic_confidence_rules(self):
        # preliminary + secondary + partial + divergent at 100% coverage still allow 高.
        upgraded = (
            self.raw
            .replace(b'"flags": ["divergent"]', b'"flags": ["divergent", "partial"]')
            .replace(b'"confidence": "\\u4f4e"', b'"confidence": "\\u9ad8"')
            .replace('data-confidence="低">全局置信度低'.encode(), 'data-confidence="高">全局置信度高'.encode())
            .replace(b'data-access="free-anonymous"', b'data-source="secondary" data-access="free-anonymous"', 1)
        )
        self.assertEqual(inspect_html(upgraded).fails, 0)
        # estimated / stale cap at 中 (reject 高, allow 中).
        for flag in (b'"estimated"', b'"stale"'):
            with self.subTest(flag=flag):
                high_cap = upgraded.replace(b'"flags": ["divergent", "partial"]', b'"flags": [' + flag + b']')
                self.assert_rejected(b'"flags": ["divergent", "partial"]', b'"flags": [' + flag + b']',
                                     "rating cannot exceed", raw=upgraded)
                mid_ok = (high_cap.replace(b'"confidence": "\\u9ad8"', b'"confidence": "\\u4e2d"')
                          .replace('data-confidence="高">全局置信度高'.encode(), 'data-confidence="中">全局置信度中'.encode()))
                self.assertEqual(inspect_html(mid_ok).fails, 0)
        # conflict / offline-limited cap at 低 (reject 中 and 高).
        for flag in (b'"conflict"', b'"offline-limited"'):
            with self.subTest(flag=flag):
                self.assert_rejected(b'"flags": ["divergent", "partial"]', b'"flags": [' + flag + b']',
                                     "rating cannot exceed", raw=upgraded)
        # Missing 1 critical metric caps at 中; missing >=2 critical metrics caps at 低.
        one_crit_missing = (
            upgraded
            .replace(b'data-status="preliminary"', b'data-status="missing"', 1)
            .replace('<td>12万人</td><td>合成值，时间为模拟发布与检索</td><td>初值</td>'.encode(),
                     '<td>暂缺</td><td>当期就业数据尚未核实</td><td>暂缺</td>'.encode(), 1)
            .replace(b' data-released="2025-02-07 14:00 UTC"', b'', 1)
            .replace(b'data-missing-count="1"', b'data-missing-count="2"')
        )
        self.assertGreater(inspect_html(one_crit_missing).fails, 0)
        one_crit_mid = (one_crit_missing.replace(b'"confidence": "\\u9ad8"', b'"confidence": "\\u4e2d"')
                        .replace('data-confidence="高">全局置信度高'.encode(), 'data-confidence="中">全局置信度中'.encode()))
        self.assertEqual(inspect_html(one_crit_mid).fails, 0)
        two_crit = (
            one_crit_mid
            .replace(b'"critical": ["US-NFP"]', b'"critical": ["US-NFP", "XA-US2"]')
            .replace(b'id="audit-U2" data-audit-row data-metric="XA-US2" data-role="current" data-status="verified"',
                     b'id="audit-U2" data-audit-row data-metric="XA-US2" data-role="current" data-status="missing"')
            .replace('<td>4%</td><td>合成值，时间为模拟发布与检索</td><td>已核验</td>'.encode(),
                     '<td>暂缺</td><td>当期美债数据尚未核实</td><td>暂缺</td>'.encode(), 1)
        )
        with contextlib.redirect_stdout(io.StringIO()) as logs:
            v = inspect_html(two_crit)
        self.assertGreater(v.fails, 0)
        self.assertIn("rating cannot exceed 低", logs.getvalue())

    def test_no_body_footnotes_and_broken_appendix_links(self):
        # Footnote links or bracketed row IDs in abstract/body/figure are rejected.
        for old, new in [
            ("企业扩招动能边际降温。".encode(), '企业扩招动能边际降温。<a href="#audit-N">[N]</a>'.encode()),
            ("这是算术拆分。".encode(), "这是算术拆分。[US-01]".encode()),
            ("来源：美国财政部。".encode(), "来源：美国财政部。[S]".encode()),
        ]:
            with self.subTest(new=new):
                self.assert_rejected(old, new, "NoBodyFootnotes")
        # Broken derived-row link inside audit-trail is still rejected.
        self.assert_rejected(b'href="#audit-U10"', b'href="#audit-unknown"', "BrokenAuditLinks")

    def test_prose_data_density_and_public_research_refs(self):
        # Invalid URL inside [data-research-refs] fails validation.
        self.assert_rejected(b'href="https://www.bis.org/"', b'href="http://localhost/internal"', "PublicResearchRefs")
        # High numeric density across 6+ paragraphs >=800 chars triggers ProseDataDensity WARN (0 FAIL).
        stat_p = "<p>同比3.2%，环比0.4%，核心2.8%，就业18.7万，失业4.1%，利率4.5%，利差35bp。</p>" * 25
        dense = self.raw.replace(b"</section><section data-section=\"audit-trail\">",
                                 stat_p.encode() + b"</section><section data-section=\"audit-trail\">")
        with contextlib.redirect_stdout(io.StringIO()) as logs:
            v = inspect_html(dense)
        self.assertEqual(v.fails, 0, logs.getvalue())
        self.assertIn("[WARN] ProseDataDensity", logs.getvalue())

    def test_chart_points_must_match_ledger(self):
        for old, new in [
            (b'"value": 20', b'"value": 21'),
            (b'"audit": "S0"', b'"audit": "S"'),
            (b'"period": "2025-02-03"', b'"period": "2025-02-04"'),
            (b'"unit": "bp"', b'"unit": "%"'),
        ]:
            with self.subTest(field=old):
                self.assert_rejected(old, new, "ChartPoint")

    def test_missing_survey_is_logged_in_appendix_only(self):
        raw = self.attach(self.raw)
        report = report_record.base_validation(raw)
        self.assertEqual(report.rows["Q"].status, "missing")
        self.assertNotIn(b'href="#audit-Q"', raw)

    def test_each_summary_item_and_chapter_needs_evidence(self):
        positions = re.findall(rb'<(?:li|h2) id="[^"]+" data-evidence="[^"]+">', self.raw)
        self.assertEqual(len(positions), 6)
        for position in positions:
            with self.subTest(position=position):
                unbound = position.split(b" data-evidence")[0] + b">"
                with self.assertRaisesRegex(ValueError, "evidence"):
                    self.attach(self.raw.replace(position, unbound, 1))

    def test_explicit_claims_and_alternative_summary_items_need_evidence(self):
        for where, attr in [(b"</figure>", b"data-core-claim"), (b"</ol>", b"data-conclusion-item")]:
            with self.subTest(attr=attr):
                claim = f'<p id="turn" {attr.decode()}>长端收益率上行。</p>'.encode()
                raw = self.raw.replace(where, where + claim)
                with self.assertRaisesRegex(ValueError, "evidence"):
                    self.attach(raw)
                self.attach(raw.replace(attr, attr + b' data-evidence="U100 U10"'))

    def test_blank_duplicate_unknown_or_missing_evidence_rejected(self):
        for refs in [b"", b" ", b"N N", b"N unknown", b"N Q"]:
            with self.subTest(refs=refs), self.assertRaisesRegex(ValueError, "evidence"):
                self.attach(self.raw.replace(b'data-evidence="N Nov Dec"', b'data-evidence="' + refs + b'"'))

    def test_changed_binding_invalidates_saved_report(self):
        raw = self.attach(self.raw)
        changed = raw.replace(b'data-evidence="N Nov Dec"', b'data-evidence="N Dec"')
        self.assertNotEqual(raw, changed)
        validation = report_record.base_validation(changed)
        with self.assertRaises(ValueError):
            report_record.read_record(changed, validation)

    def test_circular_inputs_do_not_support_a_claim(self):
        raw = self.raw.replace(b'id="audit-D"', b'id="audit-D" data-inputs="Dprev"')
        raw = raw.replace(b'id="audit-Dprev"', b'id="audit-Dprev" data-inputs="D"')
        self.assertEqual(inspect_html(raw).fails, 0)
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.attach(raw)

    def test_uncited_row_must_remain_portable_to_step_2(self):
        for length in (80, 81):
            name = b"L" * length
            raw = self.raw.replace(b'id="audit-HSI"', b'id="audit-' + name + b'"')
            raw = raw.replace(b"<td>HSI</td>", b"<td>" + name + b"</td>")
            if length == 80:
                self.assertEqual(report_record.extract(self.attach(raw)), raw)
            else:
                with self.assertRaisesRegex(ValueError, "row IDs"):
                    self.attach(raw)

    def test_no_chart_requires_reason_and_supported_fact(self):
        raw = sample(no_chart=True)
        saved = start(no_chart=True)
        self.assertEqual(report_record.extract(saved), raw)
        self.assert_rejected(b"data-no-chart", b"data-note", "ChartDataJSON", raw=raw)
        for old, new in [
            (b'data-evidence="N"', b""),
            (b"data-core-claim", b"data-conclusion-item"),
        ]:
            with self.subTest(field=old, value=new), self.assertRaisesRegex(ValueError, "evidence"):
                self.attach(raw.replace(old, new, 1))
