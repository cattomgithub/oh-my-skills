"""Check the JP API evidence rules using only synthetic observations."""
import json
import unittest

from report_samples import row, scope
from scripts import codex_collect, jp_api, jp_dashboard, jp_estat, jp_expansion, jp_rules, policy_rules
from scripts import validate_report as validate
from test_cn_research import attrs, personal
from test_macro_metrics import extended_sample
import test_macro_metrics as metrics


def dashboard(metric):
    return jp_api.Client.dashboard_url("getData", jp_dashboard.params(metric))


def supplement_sample(rows, codes):
    plan = dict(scope(), purpose="personal-education", supplements=sorted(codes))
    return extended_sample([], rows).replace(json.dumps(scope()), json.dumps(plan))


class JapanAPIRules(unittest.TestCase):
    check_html = metrics.MetricTests.check_html

    def test_frozen_supplements_keep_denominator_and_access_separate(self):
        codes = jp_expansion.METRICS | jp_dashboard.SUPPLEMENTS.keys()
        self.assertEqual(set(jp_rules.SUPPLEMENTS), codes)
        self.assertEqual(len(codes), 10)
        self.assertFalse(codes & policy_rules.PERSONAL_GRANTS)
        self.assertFalse(jp_rules.SPEC.keys() & policy_rules.PERSONAL_GRANTS)
        self.assertEqual(codex_collect.expected_metrics(scope()),
                         codex_collect.expected_metrics(dict(scope(), supplements=sorted(codes))))
        inputs = []
        for i, metric in enumerate(sorted(codes)):
            series, unit, kind, _ = jp_rules.SUPPLEMENTS[metric]
            period = "2024Q4" if kind == "Q" else "2025-01"
            if metric in jp_expansion.METRICS:
                sid, = [k for k, (_, _, entries) in jp_expansion.TABLES.items()
                        if any(s.metric == metric for s in entries)]
                url = jp_rules.ESTAT_BASE + sid
            else:
                url = dashboard(metric)
            html = row(f"Supp{i}", metric, metric, period, "20", unit, "input", series=series, public_url=url)
            if metric in jp_expansion.METRICS:
                html = html.replace("free-anonymous", "personal-authorized")
            inputs.append(html)
        report = supplement_sample(inputs, codes)
        self.assertIn("ALL 23/23", self.check_html(report))
        self.check_html(report.replace('series="ACTCAPEX"', 'series="MACH-MOM"'), "wrong Japan main")
        self.check_html(report.replace(inputs[0], inputs[0].replace("2024Q4", "2024-12")), "invalid Japan period")
        self.check_html(report.replace(inputs[0], inputs[0].replace("百万日元", "日元")), "invalid Japan period")
        self.check_html(report.replace(inputs[0], ""), "unreported supplement")
        self.check_html(report.replace(inputs[0], inputs[0].replace('role="input"', 'role="current"')), "out-of-scope")
        self.check_html(extended_sample([], inputs), "unknown metric")

    def test_only_matching_tables_receive_the_registered_access_tag(self):
        for sid, measures in jp_estat.FIELDS.items():
            for metric in measures:
                url = jp_rules.ESTAT_BASE + sid
                self.assertTrue(validate.public_source(metric, "input", "public", [url]))
                self.assertFalse(validate.public_source(metric, "consensus", "public", [url]))
                self.assertFalse(validate.public_source(metric, "input", "secondary", [url]))
                self.assertFalse(validate.public_source(metric, "input", "public", [url, url]))
        url = jp_rules.ESTAT_BASE + jp_estat.HOUSEHOLD
        item = row("HH", "JP-HHSPEND", "消费", "2025-01", 100, "日元", "history",
                   public_url=url, series="HOUSEHOLD-2+")
        self.check_html(personal([], [item]), "e-Stat database requires personal")
        grant = item.replace("free-anonymous", "personal-authorized")
        self.check_html(extended_sample([], [grant]), "personal authorization")
        report = personal([], [grant])
        self.check_html(report)
        self.check_html(report.replace(url, jp_rules.ESTAT_BASE + jp_estat.CPI), "specified public source")
        self.check_html(report.replace(url, "https://www.stat.go.jp/english/data/kakei/156.htm"),
                        "matching personal authorization")
        for invalid in (url + "&bad=x", url + "#x", url.replace("www.", "api."), dashboard("JP-UR")):
            self.assertFalse(validate.public_source("JP-HHSPEND", "input", "public", [invalid]))
        self.assertFalse(validate.public_source("JP-IMPORT", "current", "public",
                                                [jp_rules.ESTAT_BASE + "0004049328"]))

    def test_dashboard_query_and_measure_match(self):
        url = dashboard("JP-UR")
        item = row("UR", "JP-UR", "失业率", "2025-01", "2.4", "%", "input", public_url=url, series="UR-SA")
        self.check_html(extended_sample([], [item]))
        self.check_html(personal([], [item.replace("free-anonymous", "personal-authorized")]),
                        "Dashboard must use free-anonymous")
        for bad in [url.replace("Adjustment=2", "Adjustment=1"), url.replace("Rank=2", "Rank=3"),
                    url.replace("/Json/", "/Csv/"), url.replace("dashboard.", "other."), url + "&Cycle=1",
                    url + "#note", url + "&another=parameter", dashboard("JP-WAGE")]:
            self.assertFalse(validate.public_source("JP-UR", "current", "public", [bad]))
        self.assertFalse(validate.public_source("JP-IP", "current", "public", [dashboard("JP-IP")]))
        self.assertTrue(validate.public_source("JP-IP", "current", "public",
                                               ["https://www.e-stat.go.jp/stat-search/file-download?statInfId=1"]))
        money = row("Money", "GL-MONEY", "日本 M2", "2025-01", "20", "十亿日元", "input",
                    series="JP-M2", public_url=dashboard("GL-MONEY"))
        self.check_html(extended_sample([], [money]))
        self.check_html(extended_sample([], [money.replace("JP-M2", "EA-M3")]), "matching Japanese series")

    def test_watch_outlook_kept_within_watch_metric(self):
        url = jp_rules.ESTAT_BASE + "0003348423"
        item = row("Watch", "JP-WATCH", "前景 DI", "2025-01", 42, "点", "history",
                   series="WATCH-OUTLOOK", public_url=url).replace("free-anonymous", "personal-authorized")
        report = supplement_sample([item], ["JP-WATCH"])
        self.check_html(report)
        self.check_html(report.replace("42点", "101点"), "invalid Economy Watchers")
        self.check_html(report.replace("WATCH-OUTLOOK", "WATCH-LEVEL"), "wrong Japan main")

    def test_dated_original_supplements_are_free_with_matching_vintages(self):
        wage = "https://www.mhlw.go.jp/toukei/itiran/roudou/monthly/r06/2412r/xls/2412t01r.xlsx"
        cgpi = "https://www.boj.or.jp/en/statistics/pi/cgpi_release/cgpi2501.pdf"
        rows = [
            attrs(row("Pay", "JP-FIXEDPAY", "固定工资", "2024-12", 2, "%", "history", status="revised",
                      series="FIXEDPAY", public_url=wage), vintage="final"),
            attrs(row("Price", "JP-IMPORTJPY", "进口物价", "2025-01", 2, "%", "history", status="preliminary",
                      series="IMPORTJPY", public_url=cgpi), vintage="flash"),
        ]
        report = supplement_sample(rows, ["JP-FIXEDPAY", "JP-IMPORTJPY"])
        self.check_html(report)
        self.check_html(report.replace("2412t01r.xlsx", "2412t01p.xlsx"), "specified public source")
        self.check_html(report.replace("cgpi2501.pdf", "cgpi2412.pdf"), "release month and vintage")
        self.check_html(report.replace('vintage="flash"', 'vintage="final"'), "release month and vintage")

    def test_credentials_rejected_outside_japan_and_outside_the_ledger(self):
        for suffix in ["?appId=x", "?APP_ID=x", "?ESTAT_APP_ID=x", "?one=1&app%49d=x", "#appId=x",
                       "?app_id=", "?next=https%3A%2F%2Fexample.com%2F%3FappId%3Dtest"]:
            url = "https://www.federalreserve.gov/" + suffix
            self.assertFalse(validate.is_valid_public_url(url)[0])
            self.assertFalse(policy_rules.public_route("US-CPI", url))
            self.assertFalse(validate.public_source("US-CPI", "history", "public", [url]))
        body = extended_sample([], []).replace("</header>", '<a href="https://www.stat.go.jp/?appId=x">查阅</a></header>')
        self.check_html(body, "application credential in report link")
