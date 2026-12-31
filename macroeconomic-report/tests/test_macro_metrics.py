"""Exercise the expanded catalogue and its audit rules with synthetic reports."""

import contextlib
import io
import json
import re
import unittest
from collections import Counter

from report_samples import ROOT, inspect_html, row, sample, scope
from scripts.fedwatch import PAGE
from scripts.validate_report import ECONOMIES, SURVEY_METRICS, read_catalogue


def extended_sample(metrics, rows):
    plan = scope()
    plan["metrics"].extend(metrics)
    additions = "".join(f'<option value="{v}">{v}</option>' for k, v in ECONOMIES.items()
                        if k not in {"US", "XA"})
    return (sample().decode().replace(json.dumps(scope()), json.dumps(plan))
            .replace("</select>", additions + "</select>", 1)
            .replace("</tbody>", "".join(rows) + "</tbody>"))


class MetricTests(unittest.TestCase):
    def check_html(self, html, error=None):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            report = inspect_html(html.encode())
        if error:
            self.assertGreater(report.fails, 0, out.getvalue())
            self.assertIn(error, out.getvalue())
        else:
            self.assertEqual(report.fails, 0, out.getvalue())
        return out.getvalue()

    def test_catalogue_and_source_mapping(self):
        catalog = read_catalogue()
        self.assertEqual(Counter(k.split("-")[0] for k in catalog),
                         dict(US=66, CN=80, EU=29, UK=3, JP=30, GL=12, XA=22))
        self.assertFalse({"US-SPMFG", "US-SPSVC", "CN-SHIBOR", "CN-TSFYTD"} & catalog.keys())
        self.assertLessEqual(SURVEY_METRICS, catalog.keys())
        sources = (ROOT / "references/data-sources-guide.md").read_text().split("### 7.")[1].split("#### 公布前一致预期")[0]
        codes = []
        for line in sources.splitlines():
            if re.match(r"^\| [A-Z]{2}-[A-Z0-9-]+(?: |$)", line) and re.search(r"https?://", line):
                if "https://" not in line:
                    self.assertEqual(line.split("|")[1].strip(), "XA-IRON")
                    self.assertIn("(http://www.dce.com.cn/dce/channel/list/168.html)", line)
                codes.extend(line.split("|")[1].split())
        self.assertTrue(set(codes) <= catalog.keys(), set(codes) - catalog.keys())
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(len(set(codes) - {"CN-TARGET"}), 91)

    def test_global_and_regional_coverage(self):
        # The sample predates the change to the overnight policy instrument.
        for mode, regions, size in [("global", [], 239), ("region", ["CN", "US"], 165)]:
            with self.subTest(mode=mode):
                plan = dict(scope(), mode=mode)
                del plan["metrics"]
                if regions:
                    plan["regions"] = regions
                missing = [code for code in read_catalogue()
                           if not code.startswith("XA-") and code not in {"US-NFP", "US-OIS", "CN-ON", "CN-INFRAEX", "CN-TREASURY"}
                           and (not regions or code.split("-")[0] in regions)]
                rows = [row(f"Missing{i}", code, code, "—", None, "", status="missing")
                        for i, code in enumerate(missing)]
                raw = extended_sample([], rows).replace(json.dumps(scope()), json.dumps(plan))
                raw = raw.replace(
                    '<h2>数据与出处</h2>', '<h2>数据与出处</h2><p data-excluded-metric="US-OIS">US-OIS 公开节点不足</p>')
                raw = raw.replace('data-missing-count="1"', f'data-missing-count="{1 + len(rows)}"')
                result = self.check_html(raw)
                self.assertIn(f"ALL 23/{size - 1}", result)
                self.assertIn("CN 0/77", result)
                self.check_html(raw.replace(rows[-1], ""), f"unreported: {missing[-1]}")

    def test_cross_assets_are_mandatory(self):
        raw = sample().decode()
        self.assertIn("XA 22/22", self.check_html(raw))
        self.check_html(raw.replace('data-role="current" data-status="verified" data-economy="跨资产"',
                                    'data-role="input" data-status="verified" data-economy="跨资产"', 1),
                        "unreported: XA-US2")
        self.check_html(raw.replace('data-metric="XA-MOVE" data-role="current"',
                                    'data-metric="XA-MOVE" data-role="input"'), "unreported: XA-MOVE")
        self.check_html(raw.replace('data-source="derived" data-inputs="U10 J"',
                                    'data-source="public" data-inputs="U10 J"'), "link the components")

    def test_consensus_period_and_release(self):
        raw = sample().decode()
        self.check_html(raw.replace('data-role="consensus"', 'data-role="input"'), "Consensus")
        survey = row("Q", "US-NFP", "调查", "2025-01", 11, "万人", "consensus", public_url="https://economics.td.com/",
                     released="2025-02-07 13:00 UTC").replace("<tr ", '<tr data-for="N" ')
        raw = re.sub(r'<tr id="audit-Q".*?</tr>', survey, raw).replace('data-missing-count="1"',
                                                                      'data-missing-count="0"')
        self.assertIn("ALL 23/23", self.check_html(raw))
        self.check_html(raw.replace("13:00 UTC", "14:00 UTC"), "consensus must precede")
        self.check_html(raw.replace('data-for="N"', 'data-for="Nov"'), "consensus must precede")
        history = row("First", "US-NFP", "首发", "2025-01", 10, "万人", "history",
                      released="2025-02-07 13:30 UTC")
        revised = raw.replace("</tbody>", history + "</tbody>").replace('data-for="N"', 'data-for="First"')
        self.check_html(revised, "Consensus")
        revised = revised.replace('data-status="preliminary"', 'data-status="revised"', 1)
        revised = revised.replace(">初值<", ">修订值<", 1)
        self.check_html(revised)
        self.check_html(revised.replace("合成值，时间为模拟发布与检索", "其他口径", 1), "Consensus")

    def test_policy_pricing(self):
        day = "2025-02-07"
        def fedwatch(key, target, pct, role):
            return row(key, "US-FEDWATCH", "会议区间", day, pct, "%", role, public_url=PAGE).replace(
                'data-access="free-anonymous"', 'data-access="personal-authorized" '
                'data-quoted="2025-02-07 21:50 UTC" data-ranges="400-425bp 425-450bp" '
                f'data-meeting="2025-03-19" data-series="{target}" ')

        rows = [fedwatch("W1", "400-425bp", 20, "input"), fedwatch("W2", "425-450bp", 80, "current"),
                row("O", "US-OIS", "远期", day, 4.1, "%", public_url="https://pddata.dtcc.com/").replace(
                    "<tr ", '<tr data-quoted="2025-02-07 21:50 UTC" data-series="SOFR" data-start="2025-03-20" data-end="2025-05-08" ')]
        raw = extended_sample(["US-FEDWATCH", "US-OIS"], rows)
        self.check_html(raw, "personal-education purpose")
        raw = raw.replace('"mode": "topic"', '"mode": "topic", "purpose": "personal-education"')
        note = '<p data-ois-coverage>已核实三月至五月一个节点，其他期限缺失。</p>'
        raw = raw.replace("<h2>数据与出处</h2>", note)
        self.check_html(raw)
        self.check_html(raw.replace("personal-authorized", "free-anonymous"), "personal authorization")
        self.check_html(raw.replace('data-ranges="400', 'data-ranges="375-400bp 400'), "source ranges")
        self.check_html(raw.replace(PAGE, "https://www.cmegroup.com/market-data/market-data-api/fedwatch-api.html"),
                        "specified public source")
        self.check_html(raw.replace(">20%<", ">90%<").replace(">80%<", ">10%<"), "modal range")
        self.check_html(raw.replace(">20%<", ">120%<"), "target range and probability")
        self.check_html(raw.replace("425-450bp", "400-425bp"), "target range and probability")
        self.check_html(raw.replace(rows[1], ""), "sum to 100%")
        raw = extended_sample(["US-OIS"], rows[2:])
        self.check_html(raw, "disclose OIS nodes")
        raw = raw.replace("<h2>数据与出处</h2>", note)
        tenor = raw.replace('data-start="2025-03-20" data-end="2025-05-08"', 'data-tenor="1Mx3M"')
        self.check_html(tenor)
        self.check_html(tenor.replace('data-quoted="2025-02-07 21:50 UTC"', ''), "matching quote date")
        self.check_html(tenor.replace('>2025-02-07</td><td>4.1%', '>2035-02-07</td><td>4.1%'), "matching quote date")
        self.check_html(tenor.replace('1Mx3M', '3M'), "forward dates")
        self.check_html(raw)
        self.check_html(raw.replace("2025-03-20", day), "forward dates")
        self.check_html(raw.replace("2025-05-08", "2025-03-01"), "forward dates")

    def test_daily_differences(self):
        day = "2025-02-07"
        chart = "https://yield.chinabond.com.cn/cbweb-pbc-web/pbc/more?locale=cn_ZH"
        rows = [
            row("C", "CN-CGB10", "中债", day, 2, "%", "input", public_url=chart),
            row("B", "CN-CGB3", "国债", day, 1.5, "%", "input", public_url=chart),
            row("A", "CN-MTN3", "票据", day, 1.8, "%", "input", public_url=chart),
            row("Incoming", "CN-OMOIN", "逆回购", day, 10, "亿元", "input", series="REVERSE-REPO").replace(
                "<tr ", '<tr data-id="in" data-start="2025-02-07" data-maturity="2025-02-14" '),
            row("Maturing", "CN-OMOOUT", "逆回购", "2025-01-31", 30, "亿元", "input", series="REVERSE-REPO").replace(
                "<tr ", '<tr data-id="out" data-start="2025-01-31" data-maturity="2025-02-07" '),
            row("I", "CN-OMOIN", "操作", day, 10, "亿元", "input", inputs="Incoming").replace(
                "<tr ", '<tr data-complete="true" '),
            row("O", "CN-OMOOUT", "到期", day, 30, "亿元", "input", inputs="Maturing").replace(
                "<tr ", '<tr data-complete="true" '),
            row("Z", "CN-USSPREAD", "中美", day, -240, "bp", inputs="C U10"),
            row("K", "CN-CREDIT", "信用", day, 30, "bp", inputs="A B"),
            row("T", "CN-OMO", "净投放", day, -20, "亿元", inputs="I O"),
        ]
        raw = extended_sample(["CN-USSPREAD", "CN-CREDIT", "CN-OMO"], rows)
        self.assertIn("CN 3/3", self.check_html(raw))
        self.check_html(raw.replace("-240bp", "240bp"), "expected -240")
        self.check_html(raw.replace("30bp", "31bp"), "expected 30")
        self.check_html(raw.replace("-20亿元", "20亿元"), "expected -20")
        self.check_html(raw.replace(rows[0], rows[0].replace(f">{day}<", ">2025-02-06<")), "matching period")
        self.check_html(raw.replace(">10亿元<", ">-10亿元<"), "nonnegative")

    def test_monthly_baskets(self):
        for metric, inputs, total in [
            ("GL-CBASSETS", [(s, v, "十亿美元") for s, v in zip(
                ["US-CB", "CN-CB", "EA-CB", "JP-CB"], [10, 20, 30, 40])], "100.00"),
            ("GL-MONEY", [("US-M2", 10, "十亿美元"), ("CN-M2", 70, "十亿元人民币"),
                          ("EA-M3", 9, "十亿欧元"), ("JP-M2", 100, "十亿日元"),
                          ("CNY-PER-USD", 7, "人民币/美元"), ("EUR-PER-USD", 0.9, "欧元/美元"),
                          ("JPY-PER-USD", 150, "日元/美元")], "30.67"),
        ]:
            with self.subTest(metric=metric):
                rows = [row(f"G{i}", metric, s, "2025-01", v, unit, "input").replace(
                    "<tr ", f'<tr data-series="{s}" ') for i, (s, v, unit) in enumerate(inputs)]
                rows.append(row("Total", metric, "合计", "2025-01", total, "十亿美元",
                                inputs=" ".join(f"G{i}" for i in range(len(rows)))))
                raw = extended_sample([metric], rows)
                self.assertIn("GL 1/1", self.check_html(raw))
                self.check_html(raw.replace(total + "十亿美元", "42十亿美元"), "expected " + total)
                self.check_html(raw.replace(rows[0], ""), "invalid or unavailable input")
                self.check_html(raw.replace(rows[0], rows[0].replace("2025-01", "2024-12")), "same-period")
                quarterly = raw.replace("".join(rows), "".join(rows).replace("2025-01", "2024Q4"))
                self.check_html(quarterly, None if metric == "GL-CBASSETS" else "use YYYY-MM")
                self.check_html(raw.replace('data-series="US-', 'data-series="JP-', 1), "ordered")
                if metric == "GL-MONEY":
                    self.check_html(raw.replace("150日元/美元", "0日元/美元"), "invalid basket")
                    self.check_html(raw.replace("0.9欧元/美元", "0.9美元/欧元"), "data-unit")
