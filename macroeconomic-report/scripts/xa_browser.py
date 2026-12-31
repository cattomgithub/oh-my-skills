"""Read rendered public quote panels and tables in an isolated Chrome context."""
from __future__ import annotations

import re
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

if __package__:
    from .collection_runtime import BrowserUnavailable as Unavailable, isolated_chrome
else:
    from collection_runtime import BrowserUnavailable as Unavailable, isolated_chrome


CSI = "https://www.csindex.com.cn/#/indices/family/detail?indexCode=000300"
HSI = "https://www.hsi.com.hk/en-hk/indexes/all-indexes/index-details/?seriesCode=hsi"
METALS = "https://goldsilver.com/price-charts/historical-london-fix/"
MOVE = "https://www.investing.com/indices/ice-bofaml-move-historical-data"
EOD = "https://www.eoddata.com/stockquote/INDEX/MOVE.htm"
COPPER = "https://www.westmetall.com/en/markdaten.php?action=table&field=LME_Cu_cash"
TOOLTIP = "\n--- daily chart ---\n"


def chart_points(page, url, count, cutoff):
    """Read labelled, dated tooltips only. Never use chart pixels as prices."""
    if url == CSI:
        longer = page.get_by_text("三年", exact=True)
        if count > 245 and longer.count() == 1 and longer.is_visible():
            longer.click()
        else:
            page.get_by_text("一年", exact=True).click()
        page.locator("button:enabled").filter(has_text="导出行情").first.wait_for()
        plot, tooltip = ".indices-quotes-chart canvas", ".indices-quotes-chart .tooltip"
        fmt = "%Y-%m-%d"
    else:
        page.locator(".highcharts-button-pressed").filter(has_text="1Y").first.wait_for()
        plot, tooltip = ".highcharts-plot-background", ".highcharts-custom-tooltip"
        fmt = "%d-%m-%Y"
    canvas = page.locator(plot + ":visible").first
    canvas.scroll_into_view_if_needed()
    area = canvas.bounding_box()
    if not area:
        return
    found = set()
    # Sample at finer resolution than the 262 weekdays of a year.
    # A label must include its own date. Never infer a missing trading day.
    width = int(area["width"])
    tips = page.locator(tooltip + ":visible")
    for offset in range(width - 1, 0, -max(1, width // max(540, count*4))):
        page.mouse.move(area["x"] + offset, area["y"] + area["height"] * 0.2)
        text = tips.evaluate_all("nodes => nodes.length ? nodes[0].innerText : ''")
        label = re.search(r"\b(?:\d{4}-\d\d-\d\d|\d{1,2}-\d{1,2}-\d{4})\b", text)
        if not label:
            continue
        day = datetime.strptime(label[0], fmt).date()
        if day > cutoff or day in found:
            continue
        yield text.strip()
        found.add(day)
        if len(found) >= count:
            break


def capture(page, url, periods, as_of, error):
    """Keep only visible text or table cells. Never save cookies or entire JS documents."""
    if url not in (CSI, HSI, METALS, MOVE, COPPER, EOD):
        raise ValueError("unknown browser source")
    page.set_default_timeout(25000)
    response = page.goto(url, wait_until="domcontentloaded", timeout=35000)
    if not response or not response.ok or page.url.rstrip("/") != url.rstrip("/"):
        raise ValueError(f"public quote page unavailable or redirected (HTTP {response.status if response else '?'})")
    if url in (CSI, HSI):
        label = (r"更新日期\s*[:：]\s*\d{4}-\d\d-\d\d\s+\d\d:\d\d" if url == CSI
                 else r"Updated:\s*\d{1,2} \w+ \d{4} \d\d:\d\d HKT")
        page.get_by_text(re.compile(label)).first.wait_for(state="visible")
        body = page.locator("body").inner_text()
        panel = body.partition("指数比较" if url == CSI else "Performance")[0]
        if url == CSI:
            # innerText concatenates adjacent inline spans. Preserve only visible quote cells.
            cells = page.locator("li:visible").filter(has_text="%").evaluate_all("""nodes =>
                nodes.map(n => [...n.children].filter(c => c.getClientRects().length)
                     .map(c => c.innerText.trim()).join(' '))""")
            matches = [v for v in cells if re.fullmatch(r"[\d,.]+\s+[+-]?[\d,.]+\s*\([+-]?[\d.]+%\)", v)]
            if len(matches) == 1:
                joined = matches[0].replace(" ", "")
                panel = panel.replace(joined, matches[0], 1)
        cutoff = as_of.astimezone(ZoneInfo("Asia/Shanghai" if url == CSI else "Asia/Hong_Kong")).date()
        try:
            page.set_default_timeout(6000)
            for tip in chart_points(page, url, periods + 1, cutoff):
                panel += TOOLTIP + tip
        except (error, ValueError):
            # Preserve the independent daily snapshot even if a chart is unavailable.
            pass
        return panel.encode()
    tables = page.locator("table:visible").filter(has_text=re.compile(
        {MOVE: "Change", METALS: "Gold PM", COPPER: "Cash-Settlement", EOD: "Volume"}[url], re.I))
    tables.first.wait_for(state="visible")
    tables = tables.evaluate_all(
        "tables => tables.map(t => Array.from(t.rows, r => Array.from(r.cells, c => c.innerText)))")
    result = "<title>" + escape(page.title()) + "</title>"
    for table in tables:
        result += "<table>" + "".join(
            "<tr>" + "".join("<td>" + escape(c) + "</td>" for c in row) + "</tr>"
            for row in table) + "</table>"
    return result.encode()


def render(url, periods, as_of):
    if url not in (CSI, HSI, METALS, MOVE, COPPER, EOD):
        raise ValueError("unknown browser source")
    with isolated_chrome() as (browser, Error):
        page = browser.new_page(accept_downloads=False, locale="zh-CN" if url == CSI else "en-US",
                                viewport={"width": 1640, "height": 1050})
        return capture(page, url, periods, as_of, Error)
