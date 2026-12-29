"""Regression tests for adjudication, evidence and recovery, using simulated events.

Real reviewer judgments, human answers and browser observations are separate from these tests.
"""

import tempfile
from pathlib import Path

from review_samples import (
    QUESTION,
    TASK,
    add,
    ask,
    checks,
    complete,
    dispute,
    ev,
    refer,
    revised,
    rr,
    sample,
    scope,
    start,
    status,
    waiting,
)
from test_review_record import ReviewCase


class FlowTests(ReviewCase):
    def test_E01_source_period_conflict(self):
        # A genuine independent reader, not the offline validator, supplies this finding.
        raw = ask(start(wrong=True))
        self.validate(raw, "draft")
        bad = list(checks())
        bad[0]["result"] = "conflict"
        bad[0]["note"] = "A 公告首发所属期为 1 月。"
        raw = add(raw, "B1", *bad, ev("issue", "期次与 A 不符", key="R1", claim="C1", level="P0"))
        self.validate(raw, "final", 1)
        raw = add(raw, "B1", ev("reply", "已更正所属期。", key="R1"))
        with self.assertRaisesRegex(ValueError, "conflict"):
            add(raw, "B1", ev("close", "不能原样通过", key="R1"), ev("approve", "仍有冲突"))
        fixed = complete(revised(raw), "B2", [ev("close", "与首发统计期一致", key="R1")])
        self.validate(fixed, "final")

    def test_E02_causation(self):
        raw = add(self.final, "B1", ev("issue", "利差不足以证明资金流。", key="R1", claim="C2", level="P1"))
        with self.assertRaisesRegex(ValueError, "unresolved"):
            add(raw, "B1", ev("approve", "仅下调置信度"))
        self.validate(raw, "draft")

    def test_E03_historical_evidence(self):
        reviewed = [e for e in checks() if e.get("ref") != "Decold"]
        with self.assertRaisesRegex(ValueError, "unchecked evidence"):
            add(ask(self.draft), "B1", *reviewed)
        # Even with full data coverage, an omitted summary/heading is a review gap.
        with self.assertRaisesRegex(ValueError, "core positions"):
            add(ask(self.draft), "B1", *list(checks())[:-1], ev("approve", "漏一章"))

    def test_E04_derived_dependencies(self):
        self.validate(
            self.final.replace(b'data-inputs="U10 J"', b'data-inputs="U10 J0"'), "final", 1, "Derivation"
        )
        self.validate(self.final.replace(b">310bp<", b">311bp<"), "final", 1, "expected 310")
        reviewed = [e for e in checks() if e.get("ref") != "J"]
        for e in reviewed:
            if e.get("key") == "C2":
                e["refs"] = e["refs"].replace(" J ", " ")
        with self.assertRaisesRegex(ValueError, "decisive evidence J"):
            add(ask(self.draft), "B1", *reviewed, ev("approve", "缺分量"))

    def test_E05_missing_survey(self):
        self.validate(self.final, "final")
        question = "非农相对公布前调查的意外幅度是多少？"
        raw = rr.begin(sample(), TASK, question, rr.freeze(TASK, question, scope()))
        items = list(checks())
        items[6]["refs"] += " Q"
        with self.assertRaisesRegex(ValueError, "decisive evidence Q"):
            add(ask(raw), "B1", *items, ev("approve", "调查仍缺"))
        self.validate(raw, "draft")

    def test_E06_vintage(self):
        self.validate(
            self.final.replace(
                b'data-released="2025-02-07 14:00 UTC"', b'data-released="2025-03-07 14:00 UTC"', 1
            ),
            "final",
            1,
            "after report cutoff",
        )
        self.validate(self.final, "final")

    def test_E07_limited_access(self):
        raw = ask(self.draft)
        items = list(checks())
        items[0].update(result="unavailable", note="审阅者无访问权")
        with self.assertRaisesRegex(ValueError, "unverified decisive"):
            add(raw, "B1", *items, ev("approve", "缺独立证据"))
        items[6]["refs"] = "Nov Dec"
        items[6]["note"] = "只保留可核对的历史修订，披露原材料限制。"
        self.assertEqual(status(add(raw, "B1", *items)), "pending")
        self.validate(self.final, "final", 0, "0 FAIL")

    def test_E08_rating_and_divergence(self):
        self.validate(
            self.final.replace(b'"confidence": "\\u4f4e"', b'"confidence": "\\u9ad8"'),
            "final",
            1,
            "rating cannot exceed",
        )
        raw = add(self.final, "B1", ev("issue", "摘要对市场背离解读有误", key="X", claim="C2", level="P1"))
        self.assertEqual(status(raw), "changes")

    def test_E09_no_chart(self):
        q = "确认最新就业新增数值"
        raw = ask(rr.begin(sample(no_chart=True), TASK, q, rr.freeze(TASK, q, scope())))
        with self.assertRaisesRegex(ValueError, "no judgments"):
            add(raw, "B1", ev("approve", "空集合"))
        raw = add(
            raw,
            "B1",
            ev("evidence", "仅就业初值可核实", ref="N", result="verified"),
            ev("claim", "仅陈述可核的就业事实", where="employment", refs="N", key="C1", result="supported"),
            ev("approve", "仅适用于核实就业初值的请求"),
        )
        self.validate(raw, "final", 0, "0 FAIL")

    def test_W01_complete_review(self):
        self.validate(self.final, "final")
        self.assertEqual(status(self.final), "approved")
        with self.assertRaisesRegex(ValueError, "expired"):
            add(self.draft, "A1", ev("approve", "主笔自审"))

    def test_W02_no_agent(self):
        raw = add(self.draft, "V1", ev("pause", "无法建立独立上下文，仅自检。"))
        self.assertEqual(status(raw), "unstarted")
        self.assertNotIn("待解决事项：无", raw.decode())
        self.assertNotIn("0 / 0", raw.decode())
        self.validate(raw, "draft")
        self.validate(raw, "final", 1)

    def test_W03_interruption(self):
        with tempfile.TemporaryDirectory() as d:
            raw = add(ask(self.draft), "B1", *list(checks())[:7], ev("pause", "只查完就业"))
            Path(d, "work.html").write_bytes(raw)
            saved = rr.deliver(raw, self.dir, "任务-待审稿.html", "draft", rr.digest(raw))
        self.assertFalse(Path(d).exists())
        self.assertEqual(status(saved.read_bytes()), "pending")
        self.assertEqual(rr.extract(saved.read_bytes()), sample())
        self.validate(saved.read_bytes(), "final", 1)
        resumed = add(saved.read_bytes(), "B1", *list(checks())[7:], ev("approve", "续查其余部分，均支持"))
        self.validate(resumed, "final")
        self.assertEqual(saved.read_bytes(), raw)

    def test_W04_severity(self):
        for level in ["P0", "P1", "P3"]:
            raw = add(
                self.final,
                "B1",
                ev("issue", "需回应", key="I", level=level, claim="C2"),
                ev("reply", "回应处理理由", key="I"),
            )
            with self.assertRaisesRegex(ValueError, "P2"):
                refer(raw, key="I")
            if level == "P3":
                self.assertEqual(status(add(raw, "B1", ev("approve", "建议不采纳，理由充分"))), "approved")
            else:
                self.validate(raw, "final", 1)

    def test_W05_arbitration(self):
        raw = refer(dispute(self.final))
        for result in ["first", "second", "bounded"]:
            decided = add(raw, "C1", ev("rule", "根据证据限定观察窗口", key="M1", result=result))
            with self.assertRaisesRegex(ValueError, "unresolved"):
                add(decided, "B1", ev("approve", "未落实"))
            decided = add(decided, "B1", ev("reply", "依裁决改稿", key="M1"))
            updated = complete(
                revised(decided, view="second"), "B2", [ev("close", "已查验裁决落实", key="M1")]
            )
            self.validate(updated, "final")
        self.assertEqual(status(add(raw, "C1", ev("rule", "发现漏证", key="M1", result="return"))), "changes")

    def test_W06_incomplete_arbitration(self):
        raw = refer(dispute(self.final))
        raw = refer(dispute(raw, "M2"), "M2", "C2")
        raw = add(raw, "C1", ev("rule", "证据支持甲", key="M1", result="first"))
        self.assertEqual(status(raw), "arbitration")
        with self.assertRaisesRegex(ValueError, "unsolicited"):
            add(raw, "C2", ev("decision", "不能替代仲裁", key="M2", result="custom"))
        self.validate(raw, "final", 1)

    def test_W07_partial_user_response(self):
        raw = waiting()
        raw = refer(dispute(raw, "M2"), "M2", "C2")
        raw = add(raw, "C2", ev("rule", "不能区分", key="M2", result="undecided"))
        raw = add(raw, "C1", ev("decision", "保留异议", key="M1", result="custom"))
        self.assertEqual(status(raw), "human")
        self.validate(raw, "final", 1)
        with self.assertRaisesRegex(ValueError, "pending disputes"):
            revised(raw)
        raw = add(raw, "C2", ev("decision", "继续查证", key="M2", result="research"))
        self.assertEqual(status(raw), "changes")

    def test_W08_decision_carryover(self):
        raw = add(waiting(), "C1", ev("decision", "并列，注明无法定主次", key="M1", result="custom"))
        raw = add(raw, "B1", ev("reply", "接受人工决定", key="M1"))
        out = complete(revised(raw), "B2", [ev("close", "原争点未变，已落实", key="M1")])
        self.assertEqual(out.count(b"data-review-decision="), 1)
        self.validate(out, "final")
        changed = add(out, "B2", ev("reopen", "出现新的同窗发行记录", key="M1"))
        with self.assertRaisesRegex(ValueError, "stale"):
            add(changed, "C1", ev("decision", "旧答复", key="M1", result="first"))
        self.assertEqual(status(changed), "changes")

    def test_W09_retry_limits(self):
        raw = ask(self.draft)
        raw = ask(revised(raw, view="second"), "B2")
        with self.assertRaisesRegex(ValueError, "expired"):
            add(raw, "B1", ev("approve", "迟到回执"))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            ask(raw, "B1")
        raw = ask(revised(raw, view="first"), "B3")
        raw = add(raw, "B3", ev("pause", "达到两轮，待补证"))
        self.validate(raw, "draft")
        with self.assertRaisesRegex(ValueError, "limit"):
            rr.begin(sample() + b" ", TASK, QUESTION, rr.freeze(TASK, QUESTION, scope()), raw, "仍未解决")
        self.validate(raw, "final", 1)
