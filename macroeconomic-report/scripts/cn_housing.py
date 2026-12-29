"""Generate the 70-city audit rows for one reviewed NBS new or used housing table."""
from __future__ import annotations

import argparse
from html import escape
import json
import sys
from urllib.parse import urlsplit

if __package__:
    from . import cn_calculate, validate_report
else:
    import cn_calculate
    import validate_report


def ledger(report, status, *, history=False, released=None):
    """Validate both comparisons before emitting any HTML. Never use the retrieval date as release."""
    if (report.get("needs_web_check") is not False or report.get("errors")
            or report.get("metric") not in cn_calculate.HOUSING or len(report["sources"]) != 1):
        raise ValueError("select one complete NBS housing release")
    src = report["sources"][0]
    published = src.get("published")
    if published and released and validate_report.timestamp(released) != validate_report.timestamp(published):
        raise ValueError("conflicting publication times")
    released = released or published
    retrieved = src["retrieved"]
    start, end = map(validate_report.timestamp, (released, retrieved))
    if not start or not end or start > end:
        raise ValueError("confirm release and retrieval times, including timezone")
    metric, period, url = report["metric"], report["period"], src["url"]
    if (not validate_report.public_source(metric, "input", "public", [url])
            or urlsplit(url).hostname not in ("www.stats.gov.cn", "stats.gov.cn")
            or status not in {"verified", "preliminary", "revised"}):
        raise ValueError("expected NBS source and reviewed status")
    kind = "新建商品住宅" if metric == "CN-NEW" else "二手住宅"
    rows, vintages = [], set()

    def append(key, name, value, unit, basis, role, attrs, agency, links):
        tags = {"metric": metric, "status": status, "economy": "中国", "unit": unit,
                "released": released, "role": role, **attrs}
        attributes = " ".join(f'data-{k}="{escape(v)}"' for k, v in tags.items())
        cells = [key, "中国", name, period, f"{value}{unit}", basis,
                 validate_report.STATUS[status], agency]
        columns = "".join(f"<td>{escape(x)}</td>" for x in cells)
        rows.append(f'<tr id="audit-{key}" data-audit-row {attributes}>{columns}'
                    f'<td>{links}</td><td>{escape(retrieved)}</td></tr>')

    for direction, label in [("mom", "环比"), ("yoy", "同比")]:
        record = src["calculator_inputs"][direction]
        if (record["metric"], record["period"], record["comparison"]) != (metric, period, direction):
            raise ValueError("housing table, month or comparison mismatch")
        result = cn_calculate.calculate(record)
        prefix = f"{metric}-{period}-{direction}"
        keys = []
        for i, city in enumerate(record["inputs"], 1):
            key = f"{prefix}-{i}"
            keys.append(key)
            vintages.add(city["vintage"])
            attrs = {k: city[k] for k in ("city", "series", "vintage")}
            base = "上月" if direction == "mom" else "上年同月"
            append(key, city["city"] + kind, city["value"], city["unit"], f"{label}，{base}=100",
                   "input", dict(attrs, access="free-anonymous"), "国家统计局",
                   f'<a href="{escape(url)}">住宅价格表 · {city["city"]}</a>')
        role = "history" if history else ("current" if direction == "mom" else "input")
        append(prefix, f"70 城{kind}价格{label}", result["value"], result["unit"],
               f"{label}，每城权重 1/70，样本城市平均涨幅", role,
               dict(source="derived", comparison=direction, inputs=" ".join(keys)),
               "自行计算（国家统计局）", " ".join(f'<a href="#audit-{k}">[{k}]</a>' for k in keys))
    if len(vintages) != 1:
        raise ValueError("the two city tables must use the same publication")
    return "\n".join(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", choices=["verified", "preliminary", "revised"], required=True)
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--released", help="Verified availability if not present in the source record")
    args = parser.parse_args()
    try:
        print(ledger(json.load(sys.stdin, object_pairs_hook=cn_calculate.unique), **vars(args)))
    except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError) as error:
        sys.exit(f"Cannot prepare housing audit rows: {error}")
