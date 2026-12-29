"""Cross-asset observation days and missing-source checks, using only synthetic rows."""
import contextlib
import io
import unittest
from datetime import date, timedelta

from report_samples import AS_OF, inspect_html, row, sample
from scripts import policy_rules
from scripts.validate_report import MacroReportParser, Validation, timestamp


class MarketDateTests(unittest.TestCase):
    def check_rows(self, *rows, as_of=AS_OF, error=None):
        doc = MacroReportParser()
        doc.feed('<section data-section="audit-trail"><table><tbody>' + "".join(rows)
                 + '</tbody></table><p data-missing-disclosure data-missing-count="1">'
                   '该项数据暂缺，本次下调置信度。</p></section>')
        doc.close()
        check = Validation(doc)
        check.sections = {"audit-trail": doc.by_tag["section"][0]}
        check.as_of = timestamp(as_of)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            check.audit()
            policy_rules.audit(check, timestamp)
        if error:
            self.assertIn(error, out.getvalue())
            self.assertGreater(check.fails, 0)
        else:
            self.assertEqual(check.fails, 0, out.getvalue())

    def test_future_stock_close_rejected_in_report(self):
        raw = sample().decode().replace("标普500</td><td>2025-02-07", "标普500</td><td>2027-12-25")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            check = inspect_html(raw.encode())
        self.assertGreater(check.fails, 0)
        self.assertIn("audit-SP500: check market observation date", out.getvalue())

    def test_all_roles_use_market_date_at_publication(self):
        for role in ("current", "history", "input"):
            for bad in ("2025-02-07", "2025-02-30", "20250206", "2025-02"):
                with self.subTest(role=role, period=bad):
                    self.check_rows(row("N", "XA-NASDAQ", "纳指", bad, 100, "点", role,
                                        released="2025-02-07 01:30 UTC"), error="market observation date")
        # The same UTC timestamp is already Feb 7 in Tokyo, and still Feb 6 in New York.
        for metric, period in (("XA-NIKKEI", "2025-02-07"), ("XA-SP500", "2025-02-06")):
            self.check_rows(row("S", metric, "指数", period, 100, "点", released="2025-02-07 01:30 UTC"),
                            as_of="2025-02-07 02:00 UTC")

    def test_quote_day_and_later_publication(self):
        item = row("C", "XA-CSI300", "沪深300", "2025-02-06", 3000, "点").replace(
            "<tr ", '<tr data-quoted="2025-02-06 15:00 UTC+8" ')
        self.check_rows(item)
        self.check_rows(item.replace(">2025-02-06<", ">2025-02-07<"), error="market observation date")
        # The same FX pair can be observed on different calendars.
        fixing = row("E", "XA-USDJPY", "汇率", "2024-07-10", 160, "日元/美元",
                     public_url="https://www.ecb.europa.eu/stats/", released="2024-07-09 22:30 UTC")
        self.check_rows(fixing)
        self.check_rows(fixing.replace("www.ecb.europa.eu", "fred.stlouisfed.org"), error="market observation date")

    def test_volatility_uses_underlying_calendar(self):
        # The last Japanese quote is already available while New York is one day behind.
        end = date(2025, 2, 7)
        dates = [end - timedelta(days=i) for i in range(28, -1, -1)]
        days = [day.isoformat() for day in dates if day.weekday() < 5]
        levels = [row(f"J{i}", "XA-NIKKEI", "日经225", day, 100, "点", "input",
                      released=day + " 00:30 UTC") for i, day in enumerate(days)]
        result = row("V", "XA-RVOL", "波动率", days[-1], 0, "%/日", "input", series="XA-NIKKEI",
                     released=days[-1] + " 00:30 UTC", inputs=" ".join(f"J{i}" for i in range(len(levels))))
        result = result.replace("<tr ", '<tr data-calendar="complete" data-window="20" ')
        self.check_rows(*levels, result)
        self.check_rows(*levels, result.replace(">2025-02-07<", ">2025-02-08<"), error="verify calendar")

    def test_missing_row_source_is_optional_and_public(self):
        missing = row("G", "XA-GOLD", "黄金", "2025-02-07", None, "", status="missing")
        self.check_rows(missing)
        link = '<td><a href="{}">来源</a></td>'
        self.check_rows(missing.replace("<td>—</td>", link.format("https://www.lbma.org.uk/prices/")))
        for url in ("https://localhost/data", "file:///private/material", "https://lbma.org.uk/?session_id=private"):
            with self.subTest(url=url):
                self.check_rows(missing.replace("<td>—</td>", link.format(url)), error="invalid missing-row")


if __name__ == "__main__":
    unittest.main()
