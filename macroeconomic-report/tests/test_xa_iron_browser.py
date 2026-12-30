"""Offline checks for the public DCE calendar and split tables. No browser required."""
from datetime import date
from unittest import TestCase
from unittest.mock import MagicMock, call, patch

from scripts import xa_iron_browser as browser


def panel(d, n=None):
    empty = [""] * 14
    quotes = empty.copy()
    quotes[7], quotes[11] = "结算价", "持仓量"
    names = ["品种名称", "合约"] + empty[2:]
    total = ["总计", "　"] + empty[2:]
    amounts = empty.copy()
    amounts[10:12] = ["0", "0"]
    prices, contracts = [amounts], [total]
    label = "查询日期：" + d.replace("-", "")
    if n:
        label += f" 本月第2个交易日 本年第{n}个交易日"
        contracts.insert(0, ["铁矿石", "i2701"] + empty[2:])
        prices.insert(0, empty[:7] + [str(n + 500)] + empty[8:])
    return label, [[quotes], prices, [names], contracts], False


class IronBrowserTests(TestCase):
    def test_empty_holiday_and_ambiguity(self):
        frame = MagicMock()
        evaluate = frame.locator.return_value.evaluate
        label, tables, _ = panel("2026-12-31")
        evaluate.return_value = label, tables, False
        self.assertIsNone(browser.extract(frame))
        for bad in ((label,tables,True), (label+label,tables,False), (label,tables[:3],False)):
            evaluate.return_value = bad
            with self.assertRaises(ValueError):
                browser.extract(frame)

    def test_distinguishes_futures_and_previous_settlement(self):
        status, tables, _ = panel("2026-12-30", 241)
        for t, j, value in [(3,1,"i2701-C-780"), (3,0,"豆粕"), (0,7,"前结算价")]:
            with self.subTest(value=value):
                before = tables[t][0][j]
                tables[t][0][j] = value
                with self.assertRaises(ValueError):
                    browser._parse(status,tables)
                tables[t][0][j] = before

    @patch.object(browser.time,"sleep")
    def test_calendar_previous_month_and_stale_day(self, _):
        frame = MagicMock()
        cells = frame.locator.return_value
        cells.evaluate_all.side_effect = [["2026-12-15"], ["2026-11-30"]]
        old, new = panel("2026-12-01",229), panel("2026-11-30",228)
        cells.evaluate.side_effect = [old, (new[0],old[1],True), new, new]
        result = browser.capture_day(frame, "2026-11-30")
        frame.get_by_placeholder.return_value.press.assert_called_once_with("ArrowDown")
        self.assertIn(call(".ant-picker-header-prev-btn:visible"),frame.locator.call_args_list)
        self.assertIn(call("td[title='2026-11-30']:visible"), frame.locator.call_args_list)
        self.assertEqual(result,dict(date="2026-11-30",ordinal=228,tables=new[1]))

    @patch.object(browser,"capture_day")
    def test_requires_one_previous_session_and_skips_closures(self, capture):
        friday = browser._parse(*panel("2026-11-27",227)[:2])[1]
        monday = browser._parse(*panel("2026-11-30",228)[:2])[1]
        capture.side_effect = [None,monday,friday]
        data = browser._collect(None,date(2026,12,1),1)
        self.assertEqual(data,[monday,friday])
        self.assertEqual(capture.call_count,3)
        for bad in [dict(friday,ordinal=225),dict(friday,tables=monday["tables"])]:
            capture.side_effect = [monday,bad]
            with self.assertRaises(ValueError):
                browser._collect(None,date(2026,11,30),1)

    def test_dce_frame_host(self):
        self.assertTrue(browser._dce_frame(browser.URL))
        for bad in ["https://dce.com.cn.example.org/", "http://user@www.dce.com.cn/", "file:///dce.com.cn"]:
            self.assertFalse(browser._dce_frame(bad))
