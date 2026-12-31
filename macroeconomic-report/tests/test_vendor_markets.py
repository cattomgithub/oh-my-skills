"""Synthetic exchange data with no credentials. Test production selection and offline audit paths."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import vendor_markets as vm, vendor_rules as rules, xa_iron, xa_fuyao, xa_sources as xa
from scripts import xa_iron_browser as browser
from test_vendor_sources import HASH, NOW, STAMP, auth, personal
from test_macro_metrics import extended_sample
from report_samples import row
import test_macro_metrics as reports


def day_bar(day, price=100):
    return dict(date=int(day.strftime("%Y%m%d")), close=price, low=99, high=103, sc_name="恒生指数")


def futu(rows):
    return dict(data=dict(kline_list=rows),pagination=dict(has_more=False)),HASH,STAMP


class MarketTests(TestCase):
    check_html = reports.MetricTests.check_html

    def test_history_identity_cutoff_and_partial_session(self):
        d = date(2025,12,24)
        client = Mock()
        client.futu.return_value = futu([day_bar(d)])
        cutoff = datetime.fromisoformat("2025-12-24T14:00:00+08:00")
        def get(session):
            return vm.close_rows(client,"XA-HSI",d,cutoff,{d:session})
        self.assertFalse(get("WHOLE"))
        self.assertEqual(get("MORNING")[d]["value"],"100")
        self.assertNotIn("released",get("MORNING")[d])
        for rows in [[day_bar(d,104)],[day_bar(d)]*2,[dict(day_bar(d),sc_name="恒生全收益")]]:
            client.futu.return_value = futu(rows)
            with self.assertRaises(ValueError):
                get("MORNING")

    def test_primary_routes_skip_originals(self):
        reader = xa.Reader(xa.arguments(["--metrics","XA-HSI","XA-CSI300","--purpose","personal-education",
            "--periods","1","--as-of","2025-02-07T22:00:00+08:00"]))
        d = date(2025,2,7)
        client = reader.vendor = Mock(evidence={})
        client.futu.side_effect = lambda op,*args: ((dict(trading_days=[
            dict(time=str(d),trade_date_type="WHOLE")]), HASH, STAMP) if op == "trading-days" else futu([day_bar(d)]))
        client.fuyao.return_value = (dict(thscode="000300.SH",interval="1d",item=[
            dict(date_ms=vm.milliseconds(d),close_price=101,low_price=100,high_price=102)]),HASH,STAMP)
        with patch.object(xa.xa_markets,"collect",side_effect=AssertionError("unexpected fallback")):
            report = reader.collect()
        self.assertEqual(report["missing"],[])
        self.assertEqual({r["attrs"]["provider"] for r in report["rows"]},{"fuyao","futu"})
        self.assertTrue(all(r["source_type"] == "secondary" for r in report["rows"]))

    def test_error_reverts_to_originals(self):
        args = xa.arguments(["--metrics","XA-SP500","--purpose","personal-education"])
        reader = xa.Reader(args)
        reader.vendor = Mock(evidence={})
        reader.vendor.futu.side_effect = ValueError("denied")
        with patch.object(reader,"fred") as fallback:
            out = reader.collect()
            fallback.assert_called_once_with("XA-SP500")
        self.assertTrue(out["missing"])
        self.assertIsNone(xa.Reader(xa.arguments(["--offline","--purpose","personal-education"])).vendor)
        self.assertIsNone(xa.Reader(xa.arguments([])).vendor)

    def test_volatility_calendar_and_id_chain(self):
        d = date(2025,1,1)
        sessions = {d+timedelta(days=n):"WHOLE" for n in range(29) if (d+timedelta(days=n)).weekday()<5}
        series = [dict(metric="XA-HSI",period=str(day),value=str(i+101),role="history",id=str(i))
                  for i,day in enumerate(sessions)]
        series[-1]["role"]="current"
        issues = {}
        r, = vm.volatility(series,{"XA-HSI":sessions},[20],issues)
        self.assertEqual(len(r["inputs"]),21)
        self.assertEqual(r["series"],"XA-HSI")
        self.assertEqual(r["unit"],"%/日")
        self.assertNotIn("released",r)
        del sessions[d]
        self.assertFalse(vm.volatility(series,{"XA-HSI":sessions},[20],issues))
        self.assertTrue(issues)

    def test_approved_market_ledger(self):
        for code in rules.MARKETS:
            symbol,series,*_ = rules.MARKETS[code]
            raw = row("Z",code,code,"2025-02-06",100,"点","history",series=series,
                      public_url=rules.market_url(code))
            if code == "XA-NIKKEI":
                raw = raw.replace("<tr ", '<tr data-quoted="2025-02-06 15:30 UTC+9" ')
            html = auth(raw,symbol,100,"fuyao" if code=="XA-CSI300" else "futu")
            self.check_html(personal(extended_sample([],[html])))
            self.check_html(personal(extended_sample([],[html.replace("provider-value=\"100","provider-value=\"101")])),
                            "invalid provider")

    def test_http_412_can_finish_rendering(self):
        page, frame = Mock(), Mock()
        page.url = xa_iron.URL
        page.goto.return_value.status=412
        page.locator.return_value.element_handle.return_value.content_frame.return_value=frame
        frame.url="http://www.dce.com.cn/frontend/dcereport/#/zh/dayFuturesQuotation?variety=i&tradeType=1"
        self.assertIs(browser.daily_frame(page,TimeoutError), frame)
        frame.url=frame.url.replace("dayFuturesQuotation","nightQuotes")
        with self.assertRaises(ValueError):
            browser.daily_frame(page,TimeoutError)
        page.locator.return_value.wait_for.side_effect = TimeoutError()
        with self.assertRaisesRegex(ValueError,"normal Chrome"):
            browser.daily_frame(page,TimeoutError)

    def test_single_official_sheet(self):
        book = {f"i25{i:02d}":dict(oi=i,change=0,settle=Decimal(700+i)) for i in range(1,13)}
        book["i2512"].update(change=11)
        current = dict(contracts=book,total=78,change=11)
        before, now = date(2025,1,8),date(2025,1,9)
        r = xa_iron.from_changes(before,now,current)
        self.assertEqual((r["contract"],r["value"]),("i2511","711"))
        for bad in (dict(current,change=12),dict(current,total=79),dict(current,contracts={})):
            with self.assertRaises(ValueError):
                xa_iron.from_changes(before,now,bad)

    def test_iron_prior_not_continuous(self):
        before, today = date(2026,12,29),date(2026,12,30)
        client = Mock()
        data = [dict(thscode=f"I270{i}.DCE",exchange="DCE",name=f"铁矿石270{i}",
                     list_date="2026-06-01", last_trade_date=f"2027-0{i}-15") for i in (1,2)]
        def invoke(op,*args):
            if op=="symbol search":
                return dict(item=data+[dict(thscode="IZL.DCE")]),HASH,STAMP
            code=args[1]
            if op=="futures daily":
                oi={"I2701.DCE":[101,120],"I2702.DCE":[110,93],"I8888.DCE":[211,213]}[code]
                return dict(thscode=code,interval="1d",item=[
                    dict(timestamp=vm.milliseconds(d),open_interest=n,close_price=700,volume=10,turnover=687000)
                    for d,n in zip([before,today],oi)]),HASH,STAMP
            self.assertEqual(code,"I2702.DCE")
            return dict(item=[dict(date="2020-01-01",settle_price=10,close_price=700),
                              dict(date=str(today),settle_price=687,close_price=700)]),HASH,STAMP
        client.fuyao.side_effect=invoke
        reader=xa.Reader(xa.arguments(["--purpose","personal-education","--metrics","XA-IRON","--periods","1"]))
        reader.vendor=client
        client.evidence={}
        with patch.object(browser,"capture",side_effect=ValueError("HTTP 412")):
            out=reader.collect()
        r,=out["rows"]
        self.assertEqual((r["contract"],r["value"],r["open_interest"]),("i2702","687",110))
        self.assertFalse(out["missing"])
        self.assertEqual(r["attrs"]["position-total"],"211")
        self.assertEqual(r["source"],rules.iron_url("i2702"))

    def test_iron_lag_and_price_mismatch(self):
        d, d2 = date(2026,12,29),date(2026,12,30)
        book = {"i2701":(90,{}),"i2705":(110,dict(close_price=605,volume=10,turnover=606000))}
        reader = Mock(rows=[],n=1,issues={},args=Mock(as_of=NOW))
        with patch.object(xa_fuyao,"positions",return_value=([d,d2],{d:book,d2:book},HASH)), \
             patch.object(xa_fuyao,"settlements") as quotes:
            quotes.return_value = ({d:dict(settle_price=600,close_price=605)}, HASH,STAMP)
            self.assertEqual(xa_fuyao.collect(reader),0)
            self.assertIn("XA-IRON",reader.issues)
            quotes.return_value = ({d2:dict(settle_price=606,close_price=601)}, HASH,STAMP)
            self.assertEqual(xa_fuyao.collect(reader),0)
            self.assertIn("unmatched contract close",reader.issues[f"XA-IRON/{d2}"])
            self.assertFalse(reader.rows)

    def test_iron_integer_display_only_with_independent_tick_check(self):
        bar = dict(close_price="606.5", volume=313522, turnover=19042249000)
        quote = dict(close_price=607, settle_price=607)
        self.assertEqual(xa_fuyao.checked_price(quote, bar), (Decimal("607"), True))
        exact = dict(bar, volume=10, turnover=606500)
        self.assertEqual(xa_fuyao.checked_price(dict(close_price="606.5", settle_price="606.5"), exact),
                         (Decimal("606.5"), False))
        for bad, daily in [(dict(quote,close_price=c),bar) for c in [0,606,608,"607.5"]] + [
            (quote,exact), (dict(quote,settle_price="607.25"),bar), (quote,dict(bar,volume=0)),
            (quote,dict(bar,turnover=None)), (quote,dict(bar,turnover=19042249001)),
            (quote,dict(bar,volume=10,turnover=607500))]:
            with self.subTest(bad=bad,daily=daily), self.assertRaises(ValueError):
                xa_fuyao.checked_price(bad,daily)

    def test_iron_disagreement_is_local_and_never_promotes_history(self):
        days = [date(2026,12,d) for d in (28,29,30,31)]
        bars = {"i2701":(90,{}),"i2705":(110,dict(close_price="606.5",volume=10,turnover=605000))}
        reader = Mock(rows=[],n=3,issues={},args=Mock(as_of=NOW))
        good = dict(close_price=607,settle_price=605)
        quotes = {days[1]:good,days[2]:dict(good,settle_price=606),days[3]:good}
        with patch.object(xa_fuyao.vendor_cli, "now", return_value=NOW), \
             patch.object(xa_fuyao, "positions",return_value=(days,dict.fromkeys(days,bars),HASH)), \
             patch.object(xa_fuyao,"settlements",return_value=(quotes,HASH,STAMP)):
            self.assertEqual(xa_fuyao.collect(reader),2)
            self.assertEqual([r["period"] for r in reader.rows], ["2026-12-29","2026-12-31"])
            self.assertNotIn("roll",reader.rows[-1])
            self.assertIn("XA-IRON/2026-12-30",reader.issues)
            for original in [None, {days[3]:dict(contracts={"i2705":dict(settle=Decimal(610))})}]:
                reader.rows.clear()
                if original is None:
                    quotes.pop(days[3])
                else:
                    quotes[days[3]] = good
                self.assertEqual(xa_fuyao.collect(reader,original),1)
                self.assertEqual(reader.rows[0]["role"],"history")
                self.assertIn("XA-IRON",reader.issues)
