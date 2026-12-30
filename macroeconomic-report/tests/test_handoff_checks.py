"""Offline regression tests for STEP 2 handoff integrity."""
import copy
import tempfile
import unittest
from pathlib import Path

from test_codex_collect import AS_OF, _valid_handoff, codex_collect as cc, report_record
import handoff_checks as checks


class HandoffChecks(unittest.TestCase):
    def setUp(self):
        self.scope = {"mode": "topic", "metrics": ["XA-SLOPE"], "asOf": AS_OF}
        self.payload = _valid_handoff("CHECKS", self.scope)
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def validate(self, payload, expected=None):
        task, question = "CHECKS", "核对台账与预处理结果"
        manifest = cc.prepare_handoff(
            task=task, question=question, scope=self.scope, work_dir=self.work,
            lock=report_record.freeze(task, question, self.scope),
        )
        ok, errors, _ = cc.validate_and_render(payload, manifest, self.work, write_outputs=False)
        self.assertEqual(ok, expected is None, errors)
        if expected:
            self.assertIn(expected, "\n".join(errors))

    def test_japan_signed_etf_reduction_and_grade_b_poll_survive_handoff(self):
        self.scope.update(metrics=["JP-ETF", "JP-CORE"])
        p = _valid_handoff("CHECKS", self.scope)
        def add(key, metric, period, value, unit, role, series, date_, url, **extra):
            p["rows"].append(dict(
                p["rows"][0], id=key, economy="日本", metric=metric, name=metric,
                period=period, value=value+unit, unit=unit, role=role, agency="公开机构",
                basis="信托账面净减少" if metric == "JP-ETF" else "全国剔生鲜同比",
                released=date_+" 08:00 UTC", links=[dict(href=url, label="公开原件")],
                extra_attrs=[dict(name=k,value=v) for k,v in dict(series=series, **extra).items()]))
        url = "https://www.boj.or.jp/en/statistics/boj/other/acmai/"
        add("Before","JP-ETF","2026-10","108","千日元","input","ETF-BOOK","2026-11-04",url)
        add("After","JP-ETF","2026-11","100","千日元","input","ETF-BOOK","2026-12-03",url)
        add("Change","JP-ETF","2026-11","8","千日元","current","ETF-BOOK-DECREASE","2026-12-03",url)
        p["rows"][-1].update(source_type="derived", access=None, agency="自行计算", inputs=["Before","After"],
                             links=[dict(href="#audit-"+k,label=k) for k in ("Before","After")])
        add("Core","JP-CORE","2026-11","2.2","%","current","JP-EX-FRESH","2026-12-18",
            "https://www.stat.go.jp/data/cpi/sokuhou/tsuki/index-z.html")
        add("Poll","JP-CORE","2026-11","2.3","%","consensus","JP-EX-FRESH","2026-12-17",
            "https://www.reuters.com/markets/", **{"for":"Core","survey-grade":"B"})
        p["rows"][-1].update(source_type="secondary",agency="具名调查，B 级，样本和冻结时刻未披露")
        p["preprocessing"]["marginal_changes"].append(dict(
            metric="JP-ETF",row_id="Change",compare_row_id=None,latest="8千日元",prior=None,
            change="+8千日元",direction="up",note="账面净减少额"))
        self.validate(p)
        p["preprocessing"]["marginal_changes"][-1].update(change="-8千日元",direction="down")
        self.validate(p,"direction differs")

    def test_schema_rejects_wrong_types_keys_and_enums_before_rendering(self):
        self.assertEqual(checks.schema_errors(self.payload, cc.SCHEMA_PATH), [])
        for corrupt in (
            lambda p: p.update(preprocessing={}),
            lambda p: p["rows"][0].update(source_type="unsupported"),
            lambda p: p["rows"][0]["links"][0].update(extra="sensitive"),
            lambda p: p["rows"][0].pop("metric"),
            lambda p: p["rows"][0].update(links=[None]),
            lambda p: p["preprocessing"]["marginal_changes"][0].pop("latest"),
            lambda p: p.update(housing_imports=[dict(file="a", status="verified", released=None, history=1)]),
            lambda p: p.update(collector=["sensitive"]),
            lambda p: p.update(unexpected=True),
        ):
            payload = copy.deepcopy(self.payload)
            corrupt(payload)
            errors = checks.schema_errors(payload, cc.SCHEMA_PATH)
            self.assertTrue(errors)
            self.assertNotIn("sensitive", str(errors))
            self.validate(payload, "Schema")

    def test_authorized_pmi_public_home_route_and_relative_work_paths(self):
        self.scope.update(metrics=["CN-PRIVMFG", "CN-PRIVSVC"], purpose="personal-education")
        payload = _valid_handoff("CHECKS", self.scope)
        for i, metric in enumerate(self.scope["metrics"]):
            url = "https://www.pmi.spglobal.com/Public/Home/PressRelease/" + str(i) * 32
            payload["rows"].append(dict(
                payload["rows"][8], id=metric, economy="中国", metric=metric, name="民间 PMI",
                period="2026-11", value="50.9点", basis="月度指数", agency="S&P Global",
                access="personal-authorized", links=[{"href": url, "label": url}],
            ))
            self.assertFalse(checks.private_text(f"核对 {url}。", self.work, cc.ROOT))
        for path in (Path("."), Path("data")):
            self.assertEqual(checks.privacy_errors(payload, path, cc.ROOT), [])
        self.validate(payload)

    def test_private_fields_and_missing_links_are_checked_without_echoing(self):
        payload = self.payload
        payload["housing_imports"] = [{"file": "/tmp/sensitive.json"}]
        self.assertEqual(checks.privacy_errors(payload, self.work, cc.ROOT), [])
        payload["rows"][8].update(period="/Users/demo/sensitive.csv", basis="session_id=sensitive")
        payload["preprocessing"]["chart_candidates"][0].update(title_hint="C:\\private\\sensitive.xlsx")
        payload["preprocessing"]["marginal_changes"][0]["latest"] = "thread_id=sensitive"
        errors = checks.privacy_errors(payload, self.work, cc.ROOT)
        self.assertEqual(len(errors), 4)
        self.assertNotIn("sensitive", str(errors))
        for href in ("file:///tmp/sensitive", "https://localhost/sensitive", "mailto:test@example.org",
                     "https://www.cboe.com/?session%5Fid=sensitive", "https://www.cboe.com/?a=%2Ftmp%2Fsensitive",
                     "https://user:sensitive@www.cboe.com/data", "https://www.cboe.com/?access_token=sensitive",
                     "#audit-XA-03"):
            with self.subTest(href=href):
                p = _valid_handoff("CHECKS", self.scope)
                p["rows"][8].update(status="missing", value="暂缺", basis="当期尚未披露", released=None,
                                    links=[dict(label="原始来源", href=href)])
                p["disclosures"]["missing_summary"] = "标普数据暂缺，置信度受到一定影响。"
                self.validate(p, "Privacy")

    def test_outgoing_prompt_text_does_not_disclose_sessions_or_credentials(self):
        for text in ("会话 ID：0123456789", "thread id demo12345", "API key: mock",
                     "https://www.cboe.com/history?thread_id=mock", "材料在 ../account.xlsx",
                     "file:///private/sample.xlsx", "Bearer mock", "https://127.0.0.1/api"):
            with self.subTest(text=text):
                self.assertTrue(checks.private_text(text, self.work, cc.ROOT))
        self.assertFalse(checks.private_text("美债 10Y 本月变动，参考 https://home.treasury.gov/。",
                                             self.work, cc.ROOT))

    def test_row_id_length_boundary(self):
        self.scope.update(critical=["XA-CSI300"])
        payload = _valid_handoff("CHECKS", self.scope)
        payload["rows"][10].update(id="X" * 80)
        self.validate(payload)
        payload["rows"][10].update(id="X" * 81)
        self.validate(payload, "id")

    def test_derived_amount_without_prior_still_requires_exact_value_and_sign(self):
        self.validate(self.payload)
        for bad in (dict(metric="US-CPI"), dict(latest="999%"), dict(change="31bp"),
                    dict(change="+30bp 99%"), dict(direction="down"), dict(prior="10bp")):
            with self.subTest(bad=bad):
                p = copy.deepcopy(self.payload)
                p["preprocessing"]["marginal_changes"][0].update(bad)
                self.validate(p, "Preprocessing")

    def test_historical_delta_unit_sign_and_comparability(self):
        p = self.payload
        p["rows"].append(dict(p["rows"][0], id="H-1", role="history", period="2026-12-23", value="4.40%"))
        change = p["preprocessing"]["marginal_changes"][0]
        change.update(metric="XA-US2", row_id="XA-01", latest="4.20%", compare_row_id="H-1",
                      prior="4.40%", change="-20bp", direction="down")
        self.validate(p)
        change["change"] = "−0.20百分点"
        self.validate(p)
        for bad in (dict(compare_row_id="XA-02"), dict(compare_row_id="XA-01"), dict(prior="4.10%"),
                    dict(change="-20百分点"), dict(change="-0.21百分点"), dict(direction="flat")):
            with self.subTest(bad=bad):
                invalid = copy.deepcopy(p)
                invalid["preprocessing"]["marginal_changes"][0].update(bad)
                self.validate(invalid, "Preprocessing")
        p["rows"][-1]["period"] = "2026-12-27"
        self.validate(p, "Preprocessing")
        change.update(compare_row_id=None, prior=None, change="—", direction="mixed")
        self.validate(p)
        change.update(change="420bp", direction="up")
        self.validate(p, "Preprocessing")

    def test_same_period_earlier_vintage_and_matching_series(self):
        p = self.payload
        p["rows"].append(dict(p["rows"][0], id="H-1", role="history", released="2026-12-27 18:00 UTC"))
        p["preprocessing"]["marginal_changes"][0].update(
            metric="XA-US2", row_id="XA-01", latest="4.20%", compare_row_id="H-1",
            prior="4.20%", change="0bp", direction="flat",
        )
        self.validate(p)
        p["rows"][-1]["extra_attrs"] = [{"name": "series", "value": "DIFFERENT"}]
        self.validate(p, "Preprocessing")
        p["rows"][-1]["extra_attrs"] = []
        p["rows"][-1]["basis"], p["rows"][0]["basis"] = "同比", "季调环比"
        self.validate(p, "Preprocessing")

    def test_no_missing_or_incompatible_chart_and_spread_points(self):
        p = self.payload
        series = p["preprocessing"]["chart_candidates"][0]["series"][0]
        series["row_ids"].append("XA-09")
        self.validate(p, "chart unit")
        p["rows"][8].update(status="missing", value="暂缺", basis="当期尚未披露", released=None, links=[])
        p["disclosures"]["missing_summary"] = "标普数据暂缺，置信度受到一定影响。"
        self.validate(p, "non-missing")
        series["row_ids"].pop()
        p["preprocessing"]["spreads_and_divergences"][0]["row_ids"].append("XA-09")
        self.validate(p, "non-missing")

    def test_conflict_flag_and_confidence_must_agree(self):
        self.scope.update(critical=["XA-SLOPE"])
        p = _valid_handoff("CHECKS", self.scope)
        p["preprocessing"]["data_risks"].append(dict(
            severity="high", flag="conflict", detail="公开版本存在冲突", row_ids=["XA-04"],
        ))
        self.validate(p, "scope_snapshot.flags")
        p["scope_snapshot"]["flags"] = ["conflict"]
        self.validate(p, "Confidence")
        p["scope_snapshot"]["confidence"] = "低"
        self.validate(p)

    def test_public_research_validation_and_relaxed_confidence(self):
        p = _valid_handoff("CHECKS", self.scope)
        # preliminary + partial + divergent still allow 高 confidence.
        p["rows"][0]["status"] = "preliminary"
        p["scope_snapshot"]["flags"] = ["partial", "divergent"]
        p["scope_snapshot"]["confidence"] = "高"
        self.validate(p)
        # Invalid URL or empty required text in public_research is rejected.
        bad_url = copy.deepcopy(p)
        bad_url["preprocessing"]["public_research"][0]["url"] = "http://localhost/report.pdf"
        self.validate(bad_url, "Privacy")
        bad_title = copy.deepcopy(p)
        bad_title["preprocessing"]["public_research"][0]["title"] = "   "
        self.validate(bad_title, "Preprocessing")

    def test_public_research_uses_the_frozen_cutoff_and_explicit_timezone(self):
        ref = self.payload["preprocessing"]["public_research"][0]
        # The fixture's cutoff is 2026-12-28 18:00 UTC+8, i.e. 10:00 UTC.
        for value in ("2024-02-29", "2026-12-27", "2026-12-28 18:00 UTC+8",
                      "2026-12-28T05:00:00-05:00", "2026-12-28T10:00:00Z"):
            with self.subTest(published=value):
                ref["published_date"] = value
                self.validate(self.payload)
        for value in ("", "2026-02-29", "2026-13-01", "2026-12", "2026-12-28",
                      "2026-12-28 17:30", "2026-12-29", "2026-12-28T10:00:01Z",
                      "2026-12-28 05:01 UTC-5", "2026-12-27T12:00:00+20:00"):
            with self.subTest(published=value):
                ref["published_date"] = value
                self.validate(self.payload, "public_research[0].published_date")

    def test_public_research_checks_complete_metadata_before_rendering(self):
        refs = self.payload["preprocessing"]["public_research"]
        refs[0].update(topic="", debate_or_framework="")
        self.validate(self.payload)
        for key in ("key_viewpoint", "institution", "title"):
            with self.subTest(key=key):
                original = refs[0][key]
                refs[0][key] = "  "
                self.validate(self.payload, "must be non-empty")
                refs[0][key] = original
        for key, value in (("title", "{{title}}"), ("key_viewpoint", "观点 TODO"),
                           ("topic", "TBD"), ("debate_or_framework", "PLACEHOLDER"),
                           ("url", "https://www.bis.org/publ/TODO.html")):
            with self.subTest(key=key, value=value):
                original = refs[0][key]
                refs[0][key] = value
                self.validate(self.payload, "placeholder")
                refs[0][key] = original
        refs.append(dict(refs[0], title="同一篇报告的另一标题"))
        self.validate(self.payload, "duplicate public research URL")

    def test_research_links_apply_the_same_url_privacy_rules_as_the_ledger(self):
        ref = self.payload["preprocessing"]["public_research"][0]
        self.assertFalse(checks.private_url(ref["url"]))
        for url in ("https://www.bis.org/doc?access_token=demo", "https://www.bis.org/doc#%2Ftmp%2Ffile",
                    "https://www.bis.org/doc?api%5Fkey=demo", "http://localhost/doc", "#audit-XA-01"):
            with self.subTest(url=url):
                ref["url"] = url
                self.assertTrue(checks.private_url(url))
                self.validate(self.payload, "public_research[0].url")


if __name__ == "__main__":
    unittest.main()
