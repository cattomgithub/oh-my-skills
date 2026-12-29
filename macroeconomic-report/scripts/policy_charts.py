#!/usr/bin/env python3
"""Build JSON-only ECharts options from a report's existing audit table. Never executes HTML."""
from __future__ import annotations

import argparse
import contextlib
import json
import sys
from decimal import Decimal
from pathlib import Path

if __package__:
    from .validate_report import MacroReportParser, Validation, timestamp, policy_rules
else:
    from validate_report import MacroReportParser, Validation, timestamp, policy_rules

WINDOWS = {"statement": "声明", "press": "记者会", "full": "完整事件", "minutes": "纪要"}


def point(row):
    n = row.node
    if row.status == "missing" or row.number is None:
        raise ValueError(f"{row.key} has no number. Split the window or supply an explicit audited gap.")
    p = dict(value=row.number, audit=row.key, period=row.period, unit=row.unit)
    if n.get("data-horizon"):
        p["horizon"] = n.get("data-horizon")
    if row.metric in policy_rules.EVENTS:
        p["window"] = n.get("data-window")
    if row.metric in policy_rules.DISTS:
        p["bucket"] = n.get("data-bin")
    return p


def option(groups, axis, kind):
    """Require the caller to pick genuinely comparable observations, including common bins."""
    rows = [r for _, group in groups for r in group]
    unit, = {r.unit for r in rows}
    labels = []
    series = []
    matrix = []
    for index, (name, group) in enumerate(groups):
        values = [point(r) for r in group]
        if axis == "bin":
            if kind != "heatmap" or not all(r.metric in policy_rules.DISTS for r in group):
                raise ValueError("bin axis is limited to complete survey heatmaps")
            if len({(r.metric, r.period, r.released, r.node.get("data-horizon"), r.node.get("data-panel"),
                     r.node.get("data-item")) for r in group}) != 1:
                raise ValueError("mixed survey observations")
            keys = [r.node.get("data-bin") for r in group]
            for i, p in enumerate(values):
                p.update(value=[i, index, p["value"]], bucket=keys[i])
                matrix.append(p)
        else:
            if kind == "heatmap":
                raise ValueError("select --axis bin for distributions")
            keys = [WINDOWS[p["window"]] if axis == "window" else p[axis] for p in values]
            if axis == "horizon" and len({(r.period, r.released) for r in group}) != 1:
                raise ValueError("one forecast vintage per series")
            if axis == "window" and len({r.period for r in rows}) != 1:
                raise ValueError("one FOMC event per series")
            if axis == "period" and keys != sorted(keys):
                raise ValueError("use chronological observations")
            series.append(dict(name=name, type=kind, data=values, connectNulls=False))
        if not all(keys) or len(set(keys)) != len(keys) or (labels and keys != labels):
            raise ValueError("unaligned, duplicate or blank categories")
        labels = keys
    if len(rows) < 2:
        raise ValueError("need at least two comparable data points")
    result = dict(animation=False, tooltip={"trigger": "axis", "renderMode": "richText"},
                  grid=dict(containLabel=True, left=16, right=24, top=58, bottom=48),
                  xAxis=dict(type="category", data=labels, axisLabel={"hideOverlap": True}),
                  yAxis=dict(type="value", name=unit), series=series, legend={"type": "scroll"})
    if matrix:
        result.update(tooltip={"trigger": "item", "renderMode": "richText"},
                      yAxis=dict(type="category", data=[name for name, _ in groups]),
                      visualMap=dict(min=0, max=100, orient="horizontal", left="center", bottom=0,
                                     inRange={"color": ["#eff5f5", "#0c6262"]}),
                      series=[dict(name="平均概率 (%)", type="heatmap", data=matrix)])
    return result


def encode(x):
    # Decimal goes directly to a JSON number, with no binary-float conversion.
    if isinstance(x, Decimal):
        return format(x, "f")
    if isinstance(x, dict):
        return "{" + ",".join(encode(k) + ":" + encode(v) for k, v in x.items()) + "}"
    if isinstance(x, list):
        return "[" + ",".join(map(encode, x)) + "]"
    return json.dumps(x, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("--kind", choices=("line", "bar", "heatmap"), required=True)
    cli.add_argument("--axis", choices=("period", "horizon", "window", "bin"), required=True)
    cli.add_argument("--series", action="append", required=True, help="label=id1,id2,... in display order")
    args = cli.parse_args()
    doc = MacroReportParser()
    doc.feed(args.report.read_text(encoding="utf-8"))
    doc.close()
    v = Validation(doc)
    with contextlib.redirect_stdout(sys.stderr):
        v.sections = {n.get("data-section"): n for n in doc.nodes if n.get("data-section")}
        v.scope = v.payload("report-scope")
        v.as_of = timestamp(v.scope.get("asOf"))
        if doc.errors or not {"audit-trail", "abstract"} <= v.sections.keys():
            cli.error("expected complete HTML with scope, abstract and audit table")
        v.audit()
        v.coverage()
        if v.fails:
            cli.error("resolve audit and scope errors first")
    groups = []
    try:
        for spec in args.series:
            name, ids = spec.split("=", 1)
            groups.append((name, [v.rows[key] for key in ids.split(",")]))
        if args.axis == "bin":
            for _, group in groups:
                def bucket_key(r):
                    return (r.metric, r.period, r.released, r.node.get("data-panel"),
                            r.node.get("data-item"), r.node.get("data-horizon"))
                if not group or {r.key for r in group} != {
                    r.key for r in v.rows.values() if bucket_key(r) == bucket_key(group[0])
                }:
                    raise ValueError("select every bucket of the distribution")
        print(encode(option(groups, args.axis, args.kind)))
    except (KeyError, ValueError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
