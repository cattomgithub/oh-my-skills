#!/usr/bin/env python3
"""Generate and recheck numeric comparisons against named observations, without model arithmetic."""
from __future__ import annotations

import argparse
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from html import escape
import json
from pathlib import Path
import re
import sys

if __package__:
    from . import handoff_checks, validate_report as vr
else:
    import handoff_checks
    import validate_report as vr

DIRECTIONS = re.compile(
    r"(?:反弹|回升|回落|下降|下滑|下跌|上涨|上升|走阔|收窄|扩大|缩小|升至|降至|上行|下行|"
    r"年内[^。，！？；]{0,16}?(?:涨|跌)|(?:持续|始终|一直)[^。，！？；]{0,16}?(?:高于|低于|超过))"
    r"[^。；，！？]{0,12}?[+-]?\d+(?:\.\d+)?\s*(?:%|％|个?基点|个?百分点|bp|点)", re.I)
PERIOD = r"\d{4}(?:-\d{2}(?:-\d{2})?|Q[1-4])"
RANGE = re.compile(rf"({PERIOD})\s*(?:至|到|—|~|～)\s*({PERIOD})")
DATE_RANGE = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:至|到|—)(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日")
GROUP_KEYS = ("series", "comparison", "basis", "horizon", "window", "panel", "bin", "contract",
              "sector", "city", "tenor", "item", "meeting", "term")


def group(row):
    return (row.metric, row.unit, tuple(row.node.get("data-"+k) for k in GROUP_KEYS),
            tuple(sorted(set(re.findall("同比|环比",row.basis)))))


def eligible(r):
    return (r.status != "missing" and r.number is not None
            and r.node.get("data-role") in ("","current","history"))


def annual_history(rows, terms):
    """Report actual support, not a second metric denominator or extrapolated months."""
    quarters = defaultdict(set)
    by_region = defaultdict(set)
    for r in rows.values():
        if not eligible(r) or not r.period.startswith(terms["start"][:4]):
            continue
        m = re.fullmatch(r"\d{4}(?:Q([1-4])|-(0[1-9]|1[012])(?:-\d\d)?)",r.period)
        if not m:
            continue
        q = int(m[1]) if m[1] else (int(m[2])-1)//3+1
        quarters[group(r)].add(q)
        by_region[q].add(r.metric)
    bridges = sorted({key[0] for key,qs in quarters.items() if min(qs)<=2<max(qs)})
    return dict(quarter_metrics={f"Q{q}":len(by_region[q]) for q in range(1,5)},
                both_halves=bridges, snapshot_only=not bridges)


def number(n, places=4):
    v = format(n.quantize(Decimal(1).scaleb(-places),rounding=ROUND_HALF_UP),"f")
    return v.rstrip("0").rstrip(".") if "." in v else v


def series(rows, row):
    by_period = {}
    target = group(row)
    for r in rows.values():
        if not eligible(r) or r.metric != row.metric or group(r) != target:
            continue
        if handoff_checks._period(r.period)[0] != handoff_checks._period(row.period)[0]:
            continue
        old = by_period.get(r.period)
        if old and old.released == r.released and old.number != r.number:
            raise ValueError(f"{r.metric}: conflicting values on {r.period}")
        if not old or old.released < r.released:
            by_period[r.period] = r
    return by_period


def comparison(rows, op, keys, terms, limit="", chart_rows=None):
    if op not in ("change","return","ytd","gap","above","below","mean") or len(keys)!=2:
        raise ValueError("need operation and two ordered evidence IDs")
    a,b = (rows.get(k) for k in keys)
    if not all(r and eligible(r) and r.released for r in (a,b)) or a.unit != b.unit:
        raise ValueError("need verified current/history values of the same unit")
    lower, upper = terms["start"],terms["end"]
    if chart_rows is not None and not set(keys)<=chart_rows:
        raise ValueError("comparison anchors must belong to the referenced chart")
    if op in ("above","below"):
        if (a.metric == b.metric or not re.fullmatch(r"[+-]?\d+(?:\.\d+)?",limit)
                or not lower<=a.period<=b.period<=upper):
            raise ValueError("use distinct series, first left and last right observation, and a threshold")
        left,right = series(rows,a),series(rows,b)
        common = sorted(d for d in left.keys() & right.keys() if lower<=d<=upper)
        if chart_rows is not None:
            common=[d for d in common if {left[d].key,right[d].key}<=chart_rows]
        if len(common)<2 or left[common[0]].key!=a.key or right[common[-1]].key!=b.key:
            raise ValueError("threshold must include all common observations in the period or chart")
        diffs = [left[d].number-right[d].number for d in common]
        threshold=Decimal(limit)
        count=sum(v > threshold if op=="above" else v < threshold for v in diffs)
        word="超过" if op=="above" else "低于"
        return (f"{common[0]}至{common[-1]}，{len(diffs)}个共同观测期中有{count}期差额{word}{limit}{a.unit}，"
                f"最小值为{number(min(diffs))}{a.unit}，最大值为{number(max(diffs))}{a.unit}")
    if limit:
        raise ValueError("only above/below use a threshold")
    if op=="gap":
        if a.period!=b.period or a.metric==b.metric:
            raise ValueError("need distinct metrics on the same date")
        return f"{a.period}相差{number(a.number-b.number)}{'个百分点' if a.unit=='%' else a.unit}"
    if not handoff_checks._comparable(b,a) or a.period>=b.period or group(a)!=group(b):
        raise ValueError("need same series, frequency and basis in chronological order")
    obs=series(rows,b)
    if chart_rows is not None:
        obs={d:r for d,r in obs.items() if r.key in chart_rows}
        if not obs or (min(obs),max(obs))!=(a.period,b.period):
            raise ValueError("chart comparison must use first and last chart points")
    if op=="ytd":
        # A chart may intentionally omit the prior close. Never use it to redefine the YTD base.
        if chart_rows is not None:
            obs=series(rows,b)
        year=b.period[:4]
        if not re.fullmatch(r"\d{4}-\d\d-\d\d",b.period) or not lower<=b.period<=upper:
            raise ValueError("YTD needs an in-window trading date")
        prior=max((d for d in obs if d.startswith(str(int(year)-1)+"-12-")),default="")
        if (not prior or prior!=a.period or b.period!=max(d for d in obs if d<=upper)
                or obs[prior].key!=a.key or obs[b.period].key!=b.key):
            raise ValueError("YTD needs last prior December and last available close, not first January")
    elif terms["kind"]!="snapshot" and not lower[:len(a.period)]<=a.period<=b.period<=upper[:len(b.period)] and not (
            "Q" in b.period and lower[:4]<=a.period[:4]<=b.period[:4]<=upper[:4]):
        raise ValueError("comparison outside frozen observation window")
    prefix=f"{a.period}至{b.period}"
    if op=="mean":
        freq=handoff_checks._period(a.period)[0]
        if freq not in ("quarter",7) or terms["kind"]!="annual":
            raise ValueError("annual mean needs complete quarterly or monthly observations")
        expected=[lower[:4]+(f"Q{i}" if freq=="quarter" else f"-{i:02}") for i in range(1,5 if freq=="quarter" else 13)]
        if (not set(expected)<=obs.keys() or a.period!=expected[0] or b.period!=expected[-1]):
            raise ValueError("incomplete annual average")
        return prefix+"平均为"+number(sum(obs[d].number for d in expected)/len(expected))+a.unit
    if op in ("ytd","return"):
        if a.number<=0 or a.unit in {"%","bp","百分点"}:
            raise ValueError("return needs positive base levels, not a rate or spread")
        delta, unit=(b.number/a.number-1)*100,"%"
    else:
        delta,unit=b.number-a.number,"个百分点" if a.unit=="%" else a.unit
    direction="上升" if delta>0 else "下降" if delta<0 else "持平"
    return prefix+direction+(number(abs(delta))+unit if delta else "")


def audit(v, charts):
    """Only v2 reports require the richer contract. Old signed files stay reproducible."""
    terms=v.scope.get("mandate")
    if not terms:
        return
    refs={}
    for spec in charts:
        if not isinstance(spec,dict) or not isinstance(spec.get("option"),dict):
            continue
        cid=spec.get("id")
        if not isinstance(cid,str):
            continue
        ids=set()
        for s in vr.as_list(spec["option"].get("series")):
            if isinstance(s,dict):
                for pt in vr.as_list(s.get("data")):
                    if isinstance(pt,dict):
                        ids.update(i for i in vr.as_list(pt.get("audit")) if isinstance(i,str) and i in v.rows)
        refs[cid]=ids
        periods=sorted({v.rows[k].period for k in ids if re.fullmatch(PERIOD,v.rows[k].period)})
        if len(periods)<2 or len({len(p) for p in periods})>1:
            continue
        descriptions=[str(spec.get(f,"")) for f in ("title","fallbackSummary")]
        slot=v.doc.ids.get(cid)
        fig=slot.ancestor("figure") if slot else None
        if fig and sum(1 for n in v.doc.by_tag["div"] if n.within(fig) and "data-chart" in n.attrs)==1:
            descriptions.append(vr.visible_text(fig))
        for text in descriptions:
            pairs=RANGE.findall(text)
            pairs.extend((f"{y}-{int(m):02}-{int(d):02}",f"{z or y}-{int(n):02}-{int(e):02}")
                         for y,m,d,z,n,e in DATE_RANGE.findall(text))
            for start,end in pairs:
                v.require(periods[0].startswith(start) and periods[-1].startswith(end),
                          "ChartWindow", f"{cid}: text {start}..{end}, data {periods[0]}..{periods[-1]}")
    sections=v.sections["abstract"],v.sections["report-body"]
    for node in v.doc.nodes:
        if node.tag not in {"p","li","td","figcaption","blockquote","h2","h3"} and "data-compare" not in node.attrs:
            continue
        if not any(node.within(s) for s in sections) or node.hidden():
            continue
        if "data-compare" in node.attrs:
            try:
                chart=node.get("data-chart-ref")
                if node.children and any(not isinstance(x,str) for x in node.children):
                    raise ValueError("comparison must contain literal text only")
                if chart and chart not in refs:
                    raise ValueError("unknown chart")
                expected=comparison(v.rows,node.get("data-compare"),node.get("data-evidence").split(),
                                    terms,node.get("data-limit"),refs.get(chart))
                v.require(node.text()==expected,"ClaimMath",f"L{node.line}: expected {expected}")
            except (ValueError,InvalidOperation,TypeError) as e:
                v.log("FAIL","ClaimMath",f"L{node.line}: {e}")
        elif node.tag in {"li","td","p","figcaption","blockquote","h2","h3"}:
            def unbound(parent):
                return "".join(part if isinstance(part,str) else
                               " " if "data-compare" in part.attrs or part.hidden() else unbound(part)
                               for part in parent.children)
            text=unbound(node)
            hit=DIRECTIONS.search(text)
            if hit:
                v.log("FAIL","ClaimMath",f"L{node.line}: bind numeric comparison {hit[0]!r} using report_claims.py")
    cited={a.get("href") for a in v.doc.by_tag["a"] if a.within(v.sections["audit-trail"])
           and any("data-research-refs" in n.attrs for n in parents(a)) and not a.hidden()}
    for url in terms["references"]:
        v.require(url in cited or any(n.get("data-reference-omitted")==url and n.within(v.sections["audit-trail"])
                                        and not n.hidden() and len(n.text())>=8 for n in v.doc.nodes),
                  "ResearchUse","cite or explain the unused supplied reference: "+url)


def parents(node):
    while node.parent:
        node=node.parent
        yield node


def main(argv=None):
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--work-dir",type=Path,required=True)
    cli.add_argument("--metric",nargs="+")
    cli.add_argument("--op",choices=["change","return","ytd","gap","above","below","mean"])
    cli.add_argument("--rows",nargs=2)
    cli.add_argument("--limit",default="")
    cli.add_argument("--chart")
    cli.add_argument("--take",type=int,default=4)
    args=cli.parse_args(argv)
    if not 1<=args.take<=1000:
        cli.error("--take must be between 1 and 1000")
    if __package__:
        from . import codex_collect as cc
    else:
        import codex_collect as cc
    try:
        folder=args.work_dir.resolve()/cc.HANDOFF_DIRNAME
        manifest=cc._read_manifest(folder/"manifest.json", published_only=True)
        handoff=cc._baseline(folder,manifest)
        if not handoff:
            raise ValueError("need a verified handoff")
        rules=manifest["scope"].get("mandate")
        rows={}
        for r in handoff["rows"]:
            if r["role"] not in ("history","current") or r["status"]=="missing":
                continue
            attrs={"data-"+i["name"]:i["value"] for i in r["extra_attrs"]}
            attrs["data-role"]=r["role"]
            rows[r["id"]]=vr.Observation(r["id"],vr.Element("tr",attrs,0),r["metric"],r["status"],r["period"],
                r["unit"],vr.numeric(r["value"],r["unit"]),vr.timestamp(r["released"]),r["basis"])
        if args.op:
            if not rules:
                raise ValueError("this legacy report has no frozen time window, create a versioned mandate")
            if not args.rows or not all(cc.report_record.ID.fullmatch(k) for k in args.rows):
                raise ValueError("--op requires --rows FIRST LAST")
            attrs={"compare":args.op,"evidence":" ".join(args.rows),"limit":args.limit,"chart-ref":args.chart}
            text=comparison(rows,args.op,args.rows,rules,args.limit)
            fields=" ".join(f'data-{k}="{escape(value)}"' for k,value in attrs.items() if value)
            print(f"<span {fields}>{escape(text)}</span>")
        else:
            results={}
            for code in args.metric or manifest["scope"].get("critical",[]):
                values=sorted((r for r in rows.values() if r.metric==code),key=lambda r:r.period)
                results[code]=[dict(id=r.key,period=r.period,value=str(r.number),unit=r.unit,
                                    series=r.node.get("data-series"),basis=r.basis) for r in values[-args.take:]]
            print(json.dumps(results,ensure_ascii=False,indent=2))
    except (ValueError,TypeError,KeyError,OSError,InvalidOperation) as exc:
        cli.error(str(exc))
    return 0


if __name__=="__main__":
    sys.exit(main())
