"""Report evidence, data consistency and graceful degradation with synthetic inputs."""

import contextlib
import io
import json
import re
import unittest

from report_samples import QUESTION, TASK, inspect_html, report_record, row, sample, scope, start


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

    def assert_confidence_cap(self, maximum, *, complete=23, total=23, critical=(), flags=()):
        # The sample has 23 complete current metrics. Only change uncited,
        # non-input rows so valid ratings must also pass evidence binding.
        extra = ("US-GDP US-CPI US-CONS US-EQUIP US-NX US-GDPNOW US-SEP-GDP US-SEP-PCE "
                 "US-ISMMFG US-ISMSVC US-DURABLE US-IP US-PCE US-COREPCE US-CORECPI "
                 "US-PPI US-PRIVATE").split()[:total - 23]
        plan = scope()
        plan["metrics"].extend(extra)
        plan["critical"].extend(critical)
        plan["flags"].extend(flags)
        html = self.raw.decode().replace('data-access="free-anonymous"',
                                         'data-source="secondary" data-access="free-anonymous"', 1)
        additions = "".join(row(code, code, code, "2025-01", None, "", status="missing") for code in extra)
        html = html.replace("</tbody>", additions + "</tbody>")
        for key in ("SP500", "HSI", "IRON", "SILVER")[:23 - complete]:
            missing = row(key, "XA-" + key, key, "2025-02-07", None, "", status="missing")
            html = re.sub(rf'<tr id="audit-{key}" .*?</tr>', missing, html, count=1)

        lock = report_record.freeze(TASK, QUESTION, plan)
        constraints = {"conflict": "来源冲突尚未消解", "offline-limited": "断网限制证据核实",
                       "estimated": "部分判断依赖估算", "stale": "关键数据滞后"}
        limit = next((text for flag, text in constraints.items() if flag in flags),
                     "关键项缺失" if critical else "当期覆盖不足")
        levels = ["低", "中", "高"]
        for rating in levels:
            with self.subTest(coverage=(complete, total), critical=critical, flags=flags, rating=rating):
                plan["confidence"] = rating
                draft = html.replace(json.dumps(scope()), json.dumps(plan))
                reason = "" if rating == "高" else f"，{limit}。"
                if levels.index(rating) < levels.index(maximum):
                    reason = "，公布前调查证据不足，主动下调评级。"
                draft = re.sub(r'<p data-confidence="低">.*?</p>',
                               f'<p data-confidence="{rating}">全局置信度{rating}{reason}</p>', draft)
                gaps = total - complete + 1  # Include the missing survey in disclosure only.
                draft = re.sub(r'<p data-missing-disclosure .*?</p>',
                               f'<p data-missing-disclosure data-missing-count="{gaps}">暂缺 {gaps} 项，'
                               f'当期覆盖 {complete}/{total}，全局置信度{rating}{reason}</p>', draft)
                raw = draft.encode()
                with contextlib.redirect_stdout(io.StringIO()) as logs:
                    validation = inspect_html(raw)
                self.assertIn(f"MetricCoverage: ALL {complete}/{total} ", logs.getvalue())
                if levels.index(rating) <= levels.index(maximum):
                    self.assertEqual(validation.fails, 0, logs.getvalue())
                    bound = report_record.attach(raw, TASK, QUESTION, lock)
                    self.assertEqual(report_record.extract(bound), raw)
                else:
                    self.assertEqual(validation.fails, 1, logs.getvalue())
                    self.assertIn(f"[FAIL] Confidence: rating cannot exceed {maximum}", logs.getvalue())
                    with self.assertRaisesRegex(ValueError, "static errors"):
                        report_record.attach(raw, TASK, QUESTION, lock)

    def test_pragmatic_confidence_rules(self):
        # Preliminary, secondary and divergent are present in every case.
        for flag, maximum in (("partial", "高"), ("estimated", "中"), ("stale", "中"),
                              ("conflict", "低"), ("offline-limited", "低")):
            self.assert_confidence_cap(maximum, flags=[flag])
        self.assert_confidence_cap("中", total=24, critical=["US-GDP"])
        self.assert_confidence_cap("低", total=25, critical=["US-GDP", "US-CPI"])
        self.assert_confidence_cap("低", total=24, critical=["US-GDP"], flags=["estimated", "conflict"])

    def test_confidence_coverage_boundaries(self):
        for complete, total, maximum in ((20, 25, "高"), (19, 25, "中"), (22, 40, "中"), (21, 40, "低")):
            self.assert_confidence_cap(maximum, complete=complete, total=total)
        self.assert_confidence_cap("中", complete=20, total=25, flags=["stale"])
        self.assert_confidence_cap("低", complete=22, total=40, flags=["offline-limited"])

    def test_no_body_footnotes_and_broken_appendix_links(self):
        # Footnote links or bracketed row IDs in abstract/body/figure are rejected.
        for old, new in [
            ("企业扩招动能边际降温。".encode(), '企业扩招动能边际降温。<a href="#audit-N">[N]</a>'.encode()),
            ("这是算术拆分。".encode(), "这是算术拆分。[US-01]".encode()),
            ("来源：美国财政部。".encode(), "来源：美国财政部。[S]".encode()),
            (b'data-section="abstract">', b'data-section="abstract">[US-01]'),
            (b'data-section="report-body">', b'data-section="report-body">#audit-N'),
            (b"</figcaption>", b"<sup>[<span>S</span>]</sup></figcaption>"),
            (b"</ol>", b"<li>[N, S]</li></ol>"),
            (b"</figure>", "<span>【S、S0】</span></figure>".encode()),
            (b"</figure>", b'<a href=" #audit-S ">Source</a></figure>'),
        ]:
            with self.subTest(new=new):
                self.assert_rejected(old, new, "NoBodyFootnotes")
        # Broken derived-row link inside audit-trail is still rejected.
        self.assert_rejected(b'href="#audit-U10"', b'href="#audit-unknown"', "BrokenAuditLinks")

    def test_footnotes_ignore_permanent_hidden_content_but_check_offline_summary(self):
        inert = (b'<span hidden><a href="#audit-N">[N]</a></span>'
                 b'<template><a href="#audit-unknown">[S]</a></template>'
                 b'<span style="visibility:hidden">[S]</span>'
                 b'<span style="display:none">#audit-N</span> [baseline] [3.5, 4.5]')
        draft = self.raw.replace(b"</figure>", inert + b"</figure>")
        self.assertEqual(report_record.extract(self.attach(draft)), draft)
        # The actual HTML and the JSON summary match, so only the footnote check fails.
        end = "升至 40bp。".encode()
        self.assertEqual(self.raw.count(end), 2)
        with contextlib.redirect_stdout(io.StringIO()) as logs:
            v = inspect_html(self.raw.replace(end, end + b"[S]"))
        self.assertEqual(v.fails, 1, logs.getvalue())
        self.assertIn("NoBodyFootnotes", logs.getvalue())
        self.assert_rejected(b"</p><figcaption>", b'<a href="#audit-S"></a></p><figcaption>', "NoBodyFootnotes")

    def test_no_chart_caption_footnotes_and_no_scanning_raw_bindings(self):
        marker = b'"animation": false'
        for option in (
            b'"title":{"subtext":"[S] [S0]"}',
            b'"title":[{"text":"[S]"}]',
            b'"graphic":{"elements":[{"type":"text","style":{"text":"#audit-S"}}]}',
            b'"legend":{"data":["[S0, S]"]}',
        ):
            with self.subTest(option=option):
                self.assert_rejected(marker, option + b', ' + marker, "NoBodyFootnotes")
        draft = self.raw.replace(marker, b'"title":{"show":false,"text":"[S]"}, ' + marker)
        draft = draft.replace(b'"audit": "S"', b'"audit": "S", "metadata": "[S]"')
        self.assertEqual(report_record.extract(self.attach(draft)), draft)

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

    def test_prose_density_counts_abbreviated_readings_but_not_metric_labels(self):
        def density(text):
            chunk = ("<p>" + text * 6 + "</p>") * 15
            marker = b'</section><section data-section="audit-trail">'
            with contextlib.redirect_stdout(io.StringIO()) as logs:
                validation = inspect_html(self.raw.replace(marker, chunk.encode() + marker))
            self.assertEqual(validation.fails, 0, logs.getvalue())
            return next(line for line in logs.getvalue().splitlines() if "ProseDataDensity" in line)

        joined = density("GDP5%、CPI2%、PPI1%、PMI50、PCE3%、M2同比8%。")
        self.assertIn("[WARN]", joined)
        self.assertEqual(joined, density("GDP 5%、CPI 2%、PPI 1%、PMI 50、PCE 3%、M2同比8%。"))
        self.assertIn("[PASS]", density("M1与M2剪刀差在Q1收窄，观察G7经济体信贷传导。"))

    def test_research_entries_require_visible_links_separate_from_the_ledger(self):
        title = "BIS 季度评论示例".encode()
        for old, replacement in [
            (b"</li></ul>", b"</li><li>Missing reference</li></ul>"),
            (title, b"<span hidden>" + title + b"</span>"),
            (title, b"<template>" + title + b"</template>"),
            (b"<div data-research-refs>", b"<div hidden data-research-refs>"),
            (b"<div data-research-refs>", b"<div data-research-refs><p data-research-empty>None</p>"),
            (b"<table>", b"<table data-research-refs>"),
        ]:
            with self.subTest(replacement=replacement):
                self.assert_rejected(old, replacement, "PublicResearchRefs")
        block = re.search(rb'<div data-research-refs>.*?</div>', self.raw)[0]
        self.assert_rejected(block, b"<template>" + block + b"</template>", "PublicResearchRefs")
        no_chart = re.sub(rb'<div data-research-refs>.*?</div>', b"", sample(no_chart=True))
        self.assert_rejected(b"<table>", b"<table data-research-refs>", "PublicResearchRefs", raw=no_chart)

    def test_supplemental_research_rejects_private_urls_without_echoing_them(self):
        for suffix in (b"?access_token=demo-secret", b"?session%5Fid=demo-secret",
                       b"?a=1&amp;api_key=demo-secret", b"#/Users/example/demo-secret"):
            raw = self.raw.replace(b"https://www.bis.org/", b"https://www.bis.org/doc" + suffix)
            with self.subTest(suffix=suffix), contextlib.redirect_stdout(io.StringIO()) as logs:
                with self.assertRaisesRegex(ValueError, "static errors"):
                    self.attach(raw)
                self.assertIn("[FAIL] PublicResearchRefs", logs.getvalue())
                self.assertNotIn("demo-secret", logs.getvalue())

    def test_supplemental_research_must_have_a_matching_publication_time_by_cutoff(self):
        stamp = b'<time datetime="2025-02-06">2025-02-06</time>'
        for replacement in (b"", b"2025-02-06", stamp.replace(b"<time ", b"<time hidden "),
                            stamp.replace(b">2025-02-06", b">2025-02-05"),
                            stamp.replace(b"2025-02-06", b"2025-02-30"),
                            stamp.replace(b"2025-02-06", b"2025-02-09"),
                            stamp.replace(b"2025-02-06", b"2025-02-08"),
                            stamp.replace(b"2025-02-06", b"2025-02-08T08:01:00+08:00")):
            with self.subTest(replacement=replacement):
                self.assert_rejected(stamp, replacement, "PublicResearchRefs")
        at_cutoff = b'<time datetime="2025-02-08T08:00:00+08:00">2025-02-08 08:00 UTC+8</time>'
        draft = self.raw.replace(stamp, at_cutoff)
        self.assertEqual(report_record.extract(self.attach(draft)), draft)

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
