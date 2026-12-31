"""Read DCE's public daily futures page in isolated Chrome, without calling an API."""
from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

if __package__:
    from .xa_iron import DELAYED, SOURCES, URL, ZONE, adjacent
else:
    from xa_iron import DELAYED, SOURCES, URL, ZONE, adjacent


DATE = re.compile(r"查询日期[:：](\d{8})(?!\d)")
ORDINAL = re.compile(r"本年第(\d+)个交易日")
# Read the date and the split Ant tables in the same DOM evaluation. The fixed
# name columns and scrolling quote columns are separate tables on the live page.
SNAPSHOT = r"""body => {
  const shown = e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  const tables = Array.from(body.querySelectorAll('table'))
    .filter(t => shown(t) && !t.querySelector('table,input,select') &&
                 t.rows.length && t.rows[0].cells.length === 14)
    .map(t => Array.from(t.rows, r => Array.from(r.cells, c => c.innerText)));
  const status = (body.innerText.replace(/\s/g, '').match(/查询日期[:：]\d{8}|本年第\d+个交易日/g) || []).join(' ');
  return [status, tables, Array.from(body.querySelectorAll('.ant-spin-spinning')).some(shown)];
}"""


def _parse(status, tables):
    status = "".join(status.split())
    dates, ordinals = DATE.findall(status), ORDINAL.findall(status)
    if len(dates) != 1 or len(tables) != 4:
        raise ValueError("expected the DCE query date and four daily quote tables")
    day = datetime.strptime(dates[0], "%Y%m%d").date().isoformat()
    header, prices, fixed_header, contracts = tables
    if (len(header) != 1 or len(fixed_header) != 1 or not contracts or len(contracts) != len(prices)
            or any(len(r) != 14 for t in tables for r in t)
            or header[0][7].strip() != "结算价" or header[0][11].strip() != "持仓量"
            or [s.strip() for s in fixed_header[0][:2]] != ["品种名称", "合约"]
            or contracts[-1][0].strip() != "总计"):
        raise ValueError("daily futures header or split rows do not match")
    if not ordinals and len(contracts) == 1:
        if all(re.fullmatch(r"0(?:\.0+)?", prices[0][k].strip()) for k in (10, 11)):
            return day, None
        raise ValueError("unconfirmed empty DCE day")
    if (len(ordinals) != 1 or not 1 <= int(ordinals[0]) <= 366 or len(contracts) == 1
            or not all(r[0].strip() == "铁矿石" and re.fullmatch(r"i\d{4}", r[1].strip(), re.I)
                       for r in contracts[:-1])):
        raise ValueError("expected dated DCE iron futures and annual trading-day ordinal")
    return day, dict(date=day, ordinal=int(ordinals[0]), tables=tables)


def _snapshot(frame):
    status, tables, loading = frame.locator("body").evaluate(SNAPSHOT)
    if loading:
        raise ValueError("DCE quote table is still updating")
    return _parse(status, tables)


def extract(frame):
    """Return the visible selected day, or None only for a confirmed empty table."""
    return _snapshot(frame)[1]


def _select_date(frame, day):
    frame.get_by_placeholder("请选择日期").press("ArrowDown")
    cells = frame.locator("td[title]:visible")
    cells.first.wait_for(state="visible", timeout=5000)
    changed_from = None
    changed_at = 0
    while True:
        dates = cells.evaluate_all(r"cells => cells.map(c => c.title).filter(s => /^\d{4}-\d\d-\d\d$/.test(s))")
        if not dates:
            raise ValueError("missing DCE calendar dates")
        # The middle week belongs to the selected month even with spillover days.
        month = dates[len(dates)//2][:7]
        if month == day.isoformat()[:7]:
            frame.locator(f"td[title='{day}']:visible").click(timeout=4500)
            return
        if month == changed_from:
            if time.monotonic() - changed_at > 3:
                raise ValueError("DCE calendar did not change months")
            time.sleep(0.08)
            continue
        if (changed_from and month > changed_from) or month < day.isoformat()[:7]:
            raise ValueError("unexpected DCE calendar month")
        frame.locator(".ant-picker-header-prev-btn:visible").click(timeout=4500)
        changed_from, changed_at = month, time.monotonic()


def capture_day(frame, day):
    """Explicitly select a date. A stale panel or half-rendered response is never a holiday."""
    if isinstance(day, str):
        day = date.fromisoformat(day)
    _select_date(frame, day)
    deadline = time.monotonic() + 10
    previous = None
    while time.monotonic() < deadline:
        try:
            actual, current = _snapshot(frame)
        except ValueError:
            previous = None
        else:
            if actual == day.isoformat() and previous == (actual, current):
                return current
            previous = (actual, current)
        time.sleep(0.15)
    raise ValueError(f"DCE iron table did not settle on {day}")


def _collect(frame, day, periods):
    snapshots = []
    empty = 0
    while len(snapshots) < periods + 1:
        if day.weekday() < 5:
            snapshot = capture_day(frame, day)
            if snapshot is None:
                empty += 1
                if empty > 15:
                    raise ValueError("no DCE trading day found in three trading weeks")
            else:
                empty = 0
                if snapshots:
                    later = snapshots[-1]
                    if (not adjacent(day, date.fromisoformat(later["date"]), snapshot["ordinal"], later["ordinal"])
                            or later["tables"] == snapshot["tables"]):
                        raise ValueError("non-consecutive or stale DCE daily tables")
                snapshots.append(snapshot)
        day -= timedelta(days=1)
    return snapshots


def _dce_frame(url):
    u = urlsplit(url)
    return (u.scheme in {"http", "https"} and u.port in {None, 80, 443} and u.username is None
            and (u.hostname == "dce.com.cn" or (u.hostname or "").endswith(".dce.com.cn")))


def daily_frame(page, error):
    """Observe ordinary page navigation, including a transient 412 followed by a document reload."""
    statuses = []
    def record(response):
        if response.request.resource_type == "document" and response.url in SOURCES:
            statuses.append(str(response.status))
    page.on("response", record)
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=30000)
        iframe = page.locator("iframe#variety-iframe")
        iframe.wait_for(state="visible", timeout=12000)
        if page.url not in SOURCES + (DELAYED, DELAYED.replace("http:", "https:")):
            raise ValueError("unexpected DCE navigation")
        iframe.content_frame.get_by_placeholder("请选择日期").wait_for(state="visible")
        frame = iframe.element_handle().content_frame()
        if (not frame or not _dce_frame(frame.url)
                or "dayFuturesQuotation" not in frame.url):
            raise ValueError("expected DCE daily futures frame")
        return frame
    except error as exc:
        sequence = " → ".join(statuses[-4:]) or "unknown"
        raise ValueError(f"DCE daily panel unavailable (HTTP {sequence}). "
                         "Use normal Chrome 日行情 or Fuyao settlement fallback.") from exc


def capture(as_of, periods):
    """Collect newest first, including one predecessor for contract selection."""
    if not isinstance(as_of, datetime) or as_of.utcoffset() is None or not isinstance(periods, int) or periods < 1:
        raise ValueError("expected a zoned cutoff and a positive period count")
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise ValueError("DCE rendering needs optional Playwright and local Chrome") from exc
    cutoff = min(as_of.astimezone(ZONE), datetime.now(ZONE))
    day = cutoff.date() - timedelta(days=int(cutoff.hour < 15))
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            try:
                page = browser.new_page(locale="zh-CN", timezone_id="Asia/Shanghai", accept_downloads=False,
                                        viewport={"width": 1640, "height": 1050})
                page.set_default_timeout(12000)
                frame = daily_frame(page, Error)
                futures = frame.get_by_role("radio", name="期货", exact=True)
                if not futures.is_checked():
                    raise ValueError("DCE futures tab not selected")
                frame.get_by_text("铁矿石", exact=True).first.click()
                return _collect(frame, day, periods)
            finally:
                browser.close()
    except Error as exc:
        raise ValueError("DCE daily page or public date control unavailable in Chrome") from exc
