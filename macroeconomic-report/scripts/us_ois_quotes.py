"""Named USD SOFR OIS forward quotations and separate public model leads."""
from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import Decimal

if __package__:
    from . import handoff_checks, policy_tables, validate_report
    from .us_ois_dtcc import NY, spot_guard
else:
    import handoff_checks, policy_tables, validate_report
    from us_ois_dtcc import NY, spot_guard


BLUEGAMMA = "https://www.bluegamma.io/sofr-forward-curve"
LINKS = [
    dict(kind="market_curve", url=BLUEGAMMA, limitation="公开年末 SOFR 估值表，不能据年末标签猜起息和到期日"),
    dict(kind="policy_path", url="https://www.bluegamma.io/central-banks/central-bank-interest-rate-forecasts/"
         "federal-reserve-interest-rate-forecast", limitation="SOFR OIS 推导的联邦基金利率路径，不作为 SOFR OIS 成交"),
    dict(kind="central_bank", url="https://www.federalreserve.gov/monetarypolicy/2026-07-mpr-part1.htm",
         limitation="图 35 为 EFFR OIS 隐含政策路径，基准与 SOFR 不同"),
    dict(kind="central_bank", url="https://www.bankofengland.co.uk/speech/2026/october/"
         "catherine-mann-nomura-investor-conference",
         limitation="图 2 区分美国 SOFR OIS 与调查，2026-07-20 曲线未列可核精确节点，不从图形猜数"),
    dict(kind="bank_research", url="https://www.bankfab.com/-/media/fab-uds/investment-banking/market-insights/"
         "daily-market-chatter/2026/august/20260821.pdf?view=1", limitation="第 3 页为单一期限报价，缺远期起息"),
]
PERIOD = r"[1-9][0-9]{0,3}[DWMY]"
FIELDS = {"currency", "instrument", "benchmark", "method", "source_type", "url", "time_source", "agency",
          "excerpt", "rate", "unit", "quoted", "quote_date", "released", "time_kind", "published_date",
          "start", "end", "term", "tenor"}


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d",value):
        raise ValueError("invalid_date")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("invalid_date") from exc


def _source(url, source_type):
    if (not isinstance(url, str) or not url.startswith("https://") or handoff_checks.private_url(url)
            or not validate_report.public_source("US-OIS", "input", source_type, [url])):
        raise ValueError("unapproved_source")
    return url


def quoted_node(item, cutoff, retrieved):
    """Read one reviewed extract. Does not infer an execution or publication clock."""
    if (not isinstance(item, dict) or item.keys() - FIELDS
            or any(value is not None and not isinstance(value, str) for value in item.values())):
        raise ValueError("invalid_extract")
    if (item.get("currency") != "USD" or item.get("benchmark") not in ("SOFR", "USD-SOFR")
            or item.get("instrument") != "OIS" or item.get("method") not in ("quote","estimate")):
        raise ValueError("not_sofr_ois_quote")
    source_type = item.get("source_type", "secondary")
    if source_type not in ("public", "secondary"):
        raise ValueError("invalid_source_type")
    url = _source(item.get("url"), source_type)
    time_source = _source(item.get("time_source", url), source_type)
    issuer, evidence = item.get("agency"), item.get("excerpt")
    if not all(isinstance(x,str) and x.strip() and len(x)<=n for x,n in ((issuer,120),(evidence,600))):
        raise ValueError("missing_attribution")
    if handoff_checks.privacy_errors({"agency":issuer,"excerpt":evidence}, validate_report.ROOT,
                                      validate_report.ROOT):
        raise ValueError("unsafe_excerpt")
    rate = item.get("rate")
    if (not isinstance(rate,str) or not re.fullmatch(r"[+-]?\d{1,6}(?:\.\d{1,10})?",rate)
            or item.get("unit") not in ("%", "bp", "decimal")):
        raise ValueError("invalid_rate_or_unit")
    suffix = {"%":r"\s*%", "bp":r"\s*bps?\b", "decimal":r"(?!\s*(?:%|bp))"}[item["unit"]]
    if (not re.search(r"(?<![.\d+-])"+re.escape(rate)+r"(?![.\d])"+suffix, evidence, re.I)
            or not all(x in evidence.upper() for x in ("SOFR", "OIS", "USD"))
            or re.search(r"(?i)\b(?:term[- ]sofr|effr|futures?|fedwatch|sofr[- ]term)\b", evidence)):
        raise ValueError("quote_not_in_excerpt")
    rate = Decimal(rate) * {"%":Decimal(1),"bp":Decimal(".01"),"decimal":Decimal(100)}[item["unit"]]
    if abs(rate) >= 100:
        raise ValueError("scale_review")
    q = validate_report.timestamp(item.get("quoted"))
    if item.get("quoted") and not q:
        raise ValueError("invalid_quote_time")
    day = q.astimezone(NY).date() if q else _date(item.get("quote_date"))
    if item.get("quote_date") and _date(item["quote_date"]) != day:
        raise ValueError("quote_date_mismatch")
    released = validate_report.timestamp(item.get("released"))
    kind = item.get("time_kind")
    if item.get("released") and not released:
        raise ValueError("invalid_release_or_quote")
    if kind == "day" and not released:
        released = datetime.combine(_date(item.get("published_date")),time(23,59,59),NY)
    if (not released or kind not in ("day","observed","release")
            or (kind=="day") != (released.time()==time(23,59,59))
            or day > released.astimezone(NY).date() or (q and q > released)
            or (item.get("published_date") and _date(item["published_date"]) != released.date())):
        raise ValueError("invalid_release_or_quote")
    if released > cutoff or released > retrieved:
        raise ValueError("after_cutoff_or_retrieval")
    start, end, term, tenor = (item.get(k) for k in ("start","end","term","tenor"))
    if tenor and not any((start,end,term)):
        if not isinstance(tenor,str) or not re.fullmatch(PERIOD+"x"+PERIOD,tenor):
            raise ValueError("not_forward_tenor")
    elif start and not tenor and bool(term) != bool(end):
        start = _date(start)
        end = _date(end) if end else None
        if start <= spot_guard(day) or (end and end <= start) or (term and not re.fullmatch(PERIOD,term)):
            raise ValueError("invalid_forward_interval")
    else:
        raise ValueError("missing_or_ambiguous_interval")
    if not all(re.search(r"(?<![A-Za-z0-9])"+re.escape(str(x))+r"(?![A-Za-z0-9])",evidence,re.I)
               for x in (start,end,term,tenor) if x):
        raise ValueError("interval_not_in_excerpt")
    return dict(quoted=q, period=day, start=start, end=end, term=term, tenor=tenor, rate=rate,
                basis="具名公开原文摘录，计息约定以原稿为准", source=url, agency=issuer,
                source_type=source_type, method=item["method"], released=released, time_kind=kind,
                time_source=time_source)


def market_leads(raw, cutoff, retrieved):
    """Read only the publicly visible dated table, never the trial-only curve or scripts."""
    html = re.sub(r"<script\b[^>]*>.*?</script>", "", raw.decode("utf-8"), flags=re.I|re.S)
    stamp = re.search(r"Last update:.{0,80}?<time\s+datetime=[\"']([^\"']+)",html,re.I|re.S)
    updated = validate_report.timestamp(stamp[1]) if stamp else None
    if not updated or "3M SOFR forward curve" not in html:
        raise ValueError("unverified_model_clock_or_term")
    if updated > min(cutoff, retrieved):
        raise ValueError("after_cutoff_or_retrieval")
    tables = policy_tables.Tables(html.encode()).tables
    candidates = [table for table in tables if table and table[0] == ["Date", "Forward Rate"]]
    if len(candidates) != 1:
        raise ValueError("missing_model_table")
    points = []
    for row in candidates[0][1:]:
        if len(row)==2 and re.fullmatch(r"31 Dec \d{4}",row[0]) and re.fullmatch(r"-?\d+(?:\.\d+)?%",row[1]):
            points.append(dict(year_end=row[0][-4:]+"-12-31", rate=row[1]))
    if not points:
        raise ValueError("no_visible_model_points")
    return dict(source=BLUEGAMMA, term="3M", updated=updated.isoformat(), points=points,
                reason="year_end_anchor_only", method="published_model", eligible_as_trade=False)
