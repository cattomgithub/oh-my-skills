#!/usr/bin/env python3
"""Reprice a forward from two nested, single-payment USD SOFR OIS par quotes.

Keep this optional model result separate from traded/quoted US-OIS observations.
No tenor interpolation, inferred dates, past fixings, or multi-coupon shortcuts.
"""
from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import hashlib
import json
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

if __package__:
    from . import handoff_checks, policy_rules, validate_report as vr
else:
    import handoff_checks, policy_rules, validate_report as vr

CODE = "US-OIS-FWD"
NY = ZoneInfo("America/New_York")
CONVENTIONS = {"currency":"USD","index":"SOFR","instrument":"OIS","kind":"par",
               "day_count":"ACT/360","compounding":"daily_compounded",
               "coupons":1,"spread_bp":0,"joint_payment":True,"unit":"%"}


def forward(spot, near, far, short_pct, long_pct):
    """Single projection curve. Par bonds recover P(spot,T) for each dated coupon."""
    s, a, b = (date.fromisoformat(x) for x in (spot,near,far))
    if not s < a < b or (b-s).days > 370:
        raise ValueError("expected nested single coupons up to one year")
    with localcontext() as ctx:
        ctx.prec=44
        def discount(rate,days):
            value=Decimal(rate)
            if not value.is_finite() or not -100 < value < 100:
                raise ValueError("invalid par percent")
            factor=1+value*days/36000
            if factor<=0:
                raise ValueError("nonpositive discount denominator")
            return 1/factor
        first=discount(short_pct,(a-s).days)
        last=discount(long_pct,(b-s).days)
        result=(first/last-1)*36000/(b-a).days
        return result.quantize(Decimal("0.00000001"),rounding=ROUND_HALF_UP)


def validate_input(r, check):
    node=r.node
    get=lambda k:node.get("data-"+k)
    quote=vr.timestamp(get("quoted"))
    start,end=get("start"),get("end")
    check(r.unit=="%" and r.number is not None and quote and r.period==str(quote.astimezone(NY).date())
          and get("source") in ("","public","secondary") and not get("inputs")
          and get("series")=="SOFR-PAR" and get("method")=="single-coupon"
          and get("basis")=="ACT/360" and get("payment-lag") in {"0","2"}
          and get("horizon")==end and policy_rules.full_date(start) and policy_rules.full_date(end)
          and r.period<=start<end and (date.fromisoformat(end)-date.fromisoformat(start)).days<=370
          and re.fullmatch("[a-f0-9]{64}",get("evidence-sha256")),
          "expected dated same-payment USD SOFR par OIS inputs")


def validate_derived(row, inputs, check):
    n=row.node
    if n.get("data-role")=="input":
        validate_input(row,check)
        return
    if not check(n.get("data-role")=="history" and n.get("data-source")=="derived" and row.unit=="%"
                 and n.get("data-method")=="single-curve" and n.get("data-series")=="SOFR-FWD"
                 and "推导" in row.basis and len(inputs)==2
                 and all(r.metric==CODE and r.node.get("data-role")=="input" and r.unit=="%"
                         and r.number is not None and r.period==row.period for r in inputs),
                 "curve forward is a separate derived history row with two inputs"):
        return
    a,b=inputs
    if not check(all(a.node.get("data-"+k)==b.node.get("data-"+k)
                     for k in ("start","payment-lag","quoted","evidence-sha256"))
                 and a.released==b.released==row.released
                 and n.get("data-start")==a.node.get("data-end")
                 and n.get("data-end")==b.node.get("data-end")
                 and not n.get("data-quoted"),"curve inputs must share a quote, source edition and payment convention"):
        return
    try:
        value=forward(a.node.get("data-start"),n.get("data-start"),n.get("data-end"),a.number,b.number)
    except (ValueError,InvalidOperation):
        check(False,"invalid forward interval or par rates")
        return
    check(row.number==value,"incorrect curve-implied forward")


def build(data,cutoff):
    if (not isinstance(data,dict) or any(data.get(k)!=v or type(data.get(k)) is not type(v)
                                         for k,v in CONVENTIONS.items())
        or type(data.get("payment_lag_bd")) is not int or data["payment_lag_bd"] not in (0,2)):
        raise ValueError("need two single-payment USD SOFR par OIS, aligned legs and explicit lag")
    if (not isinstance(data.get("agency"), str) or not data["agency"].strip()
            or handoff_checks.private_text(data["agency"],Path("/"),Path("/"))):
        raise ValueError("need a public attribution without credentials")
    url=data["source"]
    if not isinstance(url,str) or handoff_checks.private_url(url) or not policy_rules.public_route(CODE,url):
        raise ValueError("public curve URL required")
    q,r,t=[vr.timestamp(data[k]) for k in ("quoted","released","retrieved")]
    if not (q and r and t and q<=r<=cutoff and r<=t):
        raise ValueError("invalid or late release")
    day=q.astimezone(NY).date().isoformat()
    if data["spot"]<day or len(data["points"])!=2:
        raise ValueError("expected same snapshot and prospective spot")
    near,far=data["points"]
    if not all(re.fullmatch(r"[+-]?\d+(?:\.\d+)?",point["par_pct"]) for point in (near,far)):
        raise ValueError("keep original par percentages as decimal strings")
    rate=forward(data["spot"],near["end"],far["end"],near["par_pct"],far["par_pct"])
    fingerprint=hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    def make(suffix,amount,attrs,source,role,basis,links,inputs=()):
        return dict(id="OISF-"+fingerprint[:12]+"-"+suffix, economy="美国", metric=CODE,
                    name="美元 SOFR OIS " + ("平价" if role=="input" else "远期推导"),
                    period=day,value=str(amount)+"%",unit="%",basis=basis,status="verified",role=role,
                    agency=data["agency"] if role=="input" else "自行计算",source_type=source,
                    access="free-anonymous" if role=="input" else None, released=data["released"],
                    quoted=data["quoted"] if role=="input" else None,retrieved=data["retrieved"],
                    links=links,inputs=list(inputs),extra_attrs=[dict(name=k,value=v) for k,v in attrs.items()])
    rows=[]
    for i,point in enumerate([near,far]):
        attrs={"start":data["spot"],"end":point["end"],"horizon":point["end"],"series":"SOFR-PAR",
               "basis":"ACT/360","payment-lag":str(data["payment_lag_bd"]),"method":"single-coupon",
               "evidence-sha256":fingerprint}
        rows.append(make(str(i),point["par_pct"],attrs,"public","input",
            f"{data['spot']} 至 {point['end']}，单期日复利，ACT/360，两腿同付，支付滞后 {data['payment_lag_bd']} 个营业日",
            [dict(label=data["agency"],href=url)]))
    ids=[x["id"] for x in rows]
    rows.append(make("fwd",rate,{"start":near["end"],"end":far["end"],"series":"SOFR-FWD",
                     "method":"single-curve","horizon":near["end"]+"_"+far["end"]},"derived","history",
                     f"{near['end']} 至 {far['end']}，单曲线确定性推导，ACT/360，未含支付滞后凸性调整，不是成交或报价",
                     [dict(label=k,href="#audit-"+k) for k in ids],ids))
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--file",type=Path,required=True)
    args=p.parse_args()
    if __package__:
        from . import codex_collect as cc
    else:
        import codex_collect as cc
    try:
        scope=cc._read_manifest(args.manifest)["scope"]
        if CODE not in scope.get("supplements",[]):
            raise ValueError("freeze US-OIS-FWD supplement first")
        data=json.loads(args.file.read_text(),object_pairs_hook=cc.cn_calculate.unique)
        result=dict(candidate_only=True,rows=build(data,vr.timestamp(scope["asOf"])),
                    method="single-curve",counts_toward_us_ois=False)
        rc=0
    except (KeyError,ValueError,TypeError,OSError,InvalidOperation) as exc:
        result=dict(candidate_only=True,rows=[],reason="invalid_curve_inputs",detail=str(exc)[:150])
        rc=1
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return rc


if __name__=="__main__":
    sys.exit(main())
