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

    def test_compact_dce_columns_preserve_settlement_and_totals(self):
        from scripts import xa_iron
        import json
        prices = "开盘价 最高价 最低价 收盘价 前结算价 结算价 涨跌 涨跌1 成交量 持仓量 持仓量变化 成交额".split()
        values = "701 702 698 701 700 699 1 -1 12 120 -20 838.8".split()
        tables = [[prices+[""]],[values,values[-4:]],[["品种名称","合约"]],[["铁矿石","i2701"],["总计",""]]]
        status = "查询日期：20261230 本年第241个交易日"
        _, record = browser._parse(status,tables)
        data = xa_iron.snapshots(json.dumps([record]).encode())[date(2026,12,30)]
        self.assertEqual(data["contracts"]["i2701"]["settle"], 699)
        self.assertEqual(data["total"],120)
        tables[0][0][5] = "收盘价"
        with self.assertRaises(ValueError):
            browser._parse(status,tables)

    def test_sidebar_route_and_challenge_stop(self):
        page = MagicMock()
        page.url = browser.URL
        page.goto.return_value.status = 400
        page.get_by_text.return_value.count.return_value = 0
        locator = page.locator.return_value
        locator.wait_for.side_effect = [TimeoutError(), None]
        frame = locator.element_handle.return_value.content_frame.return_value
        frame.url = "https://www.dce.com.cn/frontend/dcereport/#/zh/dayFuturesQuotation"
        self.assertIs(browser.daily_frame(page, TimeoutError), frame)
        self.assertEqual([c.args[0] for c in page.goto.call_args_list], [browser.URL, browser.DELAYED])
        self.assertEqual([c.kwargs["name"] for c in page.get_by_role.call_args_list], ["行情统计","日行情"])
        page.goto.reset_mock()
        page.goto.return_value.status = 403
        with self.assertRaisesRegex(ValueError, "restricted"):
            browser.daily_frame(page, TimeoutError)
        self.assertEqual(page.goto.call_count, 1)

    def test_visible_iron_table_to_original_book(self):
        from scripts import xa_iron
        import tempfile
        from pathlib import Path
        rows = ["开盘价 最高价 最低价 收盘价 前结算价 结算价 涨跌 涨跌1 成交量 持仓量 持仓量变化 成交额",
                "701 702 698 701 700 699 1 -1 12 120 -20 838.8", "12 120 -20 838.8",
                "品种名称 合约", "铁矿石 i2701", "总计"]
        text = "查询日期：20261230 本年第241个交易日\n" + "\n".join(f'- row "{line}":' for line in rows)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"day"
            path.write_text(text)
            book = xa_iron.snapshots(xa_iron.visible_csv([path]))
            self.assertEqual(book[date(2026,12,30)]["contracts"]["i2701"]["settle"],699)
            for bad in ("前结算价", "持仓量变化", "铁矿石", "总计"):
                path.write_text(text.replace(bad,"???"))
                with self.assertRaises(ValueError):
                    xa_iron.visible_csv([path])

    def test_dce_frame_host(self):
        self.assertTrue(browser._dce_frame(browser.URL))
        for bad in ["https://dce.com.cn.example.org/", "http://user@www.dce.com.cn/", "file:///dce.com.cn"]:
            self.assertFalse(browser._dce_frame(bad))
