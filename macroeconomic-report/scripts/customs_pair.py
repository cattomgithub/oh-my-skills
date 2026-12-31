"""Retain two Customs USD XLS releases and verify monthly export pairs independently by region."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tempfile

if __package__:
    from . import cn_calculate as calc, cn_sources as cn, cn_rules, cn_markets
else:
    import cn_calculate as calc
    import cn_sources as cn
    import cn_rules, cn_markets


def official(url):
    cn.public_url(url,cn.GACC)
    if not cn.customs_url(url) or not re.search(r"\.(?:xls|html?)(?:\?|$)",url,re.I):
        raise ValueError("require the public Customs bulletin or original XLS URL")
    return url


def download(url):
    raw = cn_markets.fetch(official(url))
    if not raw.startswith(b"\xd0\xcf"):
        page = cn.Release(raw)
        link, = {official(cn.urljoin(url,v)) for v in page.attachments}
        if not cn.urlsplit(link).path.lower().endswith(".xls"):
            raise ValueError("expected an official XLS attachment")
        url = link
        raw = cn_markets.fetch(url)
    return raw, url, datetime.now(timezone.utc)


def save(directory,period,url,file,retrieved,published):
    """A download proves an upper bound only. A retrospectively imported file needs release evidence."""
    cn.validate_request("CN-US",period,None)
    official(url)
    if file=="-":
        if retrieved!="-":
            raise ValueError("do not override live retrieval")
        raw,url,seen = download(url)
    else:
        path = Path(file)
        if path.is_symlink() or not path.is_file() or path.stat().st_size>cn.XLS_LIMIT:
            raise ValueError("invalid local XLS")
        raw,seen = path.read_bytes(),datetime.fromisoformat(retrieved)
    at = seen if published=="-" else datetime.fromisoformat(published)
    if (not seen.tzinfo or not at.tzinfo or not at<=seen<=datetime.now(timezone.utc)
            or at.astimezone(cn.BJT).strftime("%Y-%m") <= period):
        raise ValueError("invalid release or retrieval chronology")
    lines = cn.trade_sheet(raw)
    caption = cn.compact(" ".join(lines[:6]))
    if not re.search(cn.period_pattern(period),caption) or "美元" not in caption or "人民币" in caption:
        raise ValueError("need the stated monthly dollar table")
    digest = sha256(raw).hexdigest()
    name = f"gacc-{period}-{digest}.xls"
    with (directory/name).open("xb") as out:
        out.write(raw)
    return dict(period=period,url=url,artifact=name,sha256=digest,retrieved=seen.isoformat(),
                released=at.isoformat(),time_kind="observed" if published=="-" else "release")


def component(folder,source,metric,members):
    period=source["period"]
    name=f"gacc-{period}-{source['sha256']}.xls"
    if (not re.fullmatch(r"[0-9a-f]{64}",source["sha256"]) or name!=source["artifact"]
            or not re.fullmatch(r"\d{4}-\d\d",period)):
        raise ValueError("unexpected Customs record")
    path=folder/name
    if path.is_symlink() or path.stat().st_size>cn.XLS_LIMIT or sha256(path.read_bytes()).hexdigest()!=source["sha256"]:
        raise ValueError("Customs workbook changed")
    seen=datetime.fromisoformat(source["retrieved"])
    with tempfile.TemporaryDirectory() as scratch:
        doc=cn.collect(metric,period,[official(source["url"])],scratch,xls_file=path,retrieved=seen)
    if doc["errors"]:
        raise ValueError(doc["errors"][0])
    src, = doc["sources"]
    if src.get("xls_sha256")!=source["sha256"] or "component" not in src:
        raise ValueError("no unique monthly USD export amount")
    src["published"]=source["released"]
    src["artifact"]=name
    if metric!="CN-US" and doc["needs_web_check"]:
        # Reviewed group definitions are required for both editions when notes are absent.
        proof=members.get(period,{}).get(metric,{})
        ids=proof.get("members",[])
        if (not ids or not isinstance(ids,list) or any(not re.fullmatch("[A-Z]{2}",i) for i in ids)
                or len(set(ids))!=len(ids) or not proof.get("note","").strip()):
            raise ValueError("need an explicit member list from the corresponding table note")
        src["member_source"]=official(proof["source"])
        src["member_note"]=proof["note"]
        src["component"]["basis"]="当月货物出口美元金额，成员为"+",".join(sorted(ids))
        src.pop("missing",None)
        doc["needs_web_check"]=False
    return doc


def compare(directory,records,cutoff,members=None):
    current, prior=sorted(records,key=lambda r:r["period"],reverse=True)
    if (prior["period"]!=f"{int(current['period'][:4])-1}{current['period'][4:]}"
            or current["sha256"]==prior["sha256"] or not cutoff.tzinfo):
        raise ValueError("two distinct same-month releases one year apart required")
    for r in (current,prior):
        seen,at=map(datetime.fromisoformat,(r["retrieved"],r["released"]))
        if (not seen.tzinfo or not at.tzinfo or not at<=seen<=datetime.now(timezone.utc) or at>cutoff
                or at.astimezone(cn.BJT).strftime("%Y-%m")<=r["period"]
                or r["time_kind"] not in {"release","observed"} or r["time_kind"]=="observed" and at!=seen):
            raise ValueError("check Customs release evidence and cutoff")
    out=dict(candidate_only=True,records=records,rows=[],missing={},members=members or {})
    for metric in sorted(cn_rules.TRADE):
        try:
            inputs=[component(directory,r,metric,members or {}) for r in (current,prior)]
            vintage="pair-"+current["sha256"][:12]+"-"+prior["sha256"][:12]
            payload=calc.pair(*inputs,vintage)
            result=calc.calculate(payload)
            for dest,doc in zip(payload["inputs"],inputs):
                src=doc["sources"][0]
                if "member_source" in src:
                    dest["member_source"]=src["member_source"]
            out["rows"].append(dict(payload,**result,source_type="derived",
                                    released=max(datetime.fromisoformat(r["released"]) for r in records).isoformat()))
        except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
            out["missing"][metric]=str(exc)
    return out


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--table", nargs=5, action="append", metavar=("MONTH","URL","XLS_OR_DASH","RETRIEVED","RELEASED"))
    cli.add_argument("--members", type=Path)
    cli.add_argument("--output-dir", type=Path)
    cli.add_argument("--replay", type=Path)
    cli.add_argument("--as-of",type=datetime.fromisoformat,required=True)
    args=cli.parse_args()
    if not args.as_of.tzinfo:
        cli.error("zoned cutoff required")
    try:
        if args.replay:
            if args.table or args.members or args.output_dir:
                cli.error("replay reads the saved packet only")
            packet=json.loads(args.replay.read_bytes(),object_pairs_hook=calc.unique)
            result=compare(args.replay.parent,packet["records"],args.as_of,packet["members"])
            if json.loads(json.dumps(result,default=str))!=packet:
                raise ValueError("recalculated amounts differ from the original")
        else:
            if not args.output_dir or not args.table or len(args.table)!=2:
                cli.error("provide a new output directory and two --table groups")
            args.output_dir.mkdir(mode=0o700,parents=True,exist_ok=False)
            records=[save(args.output_dir,*row) for row in args.table]
            members=json.loads(args.members.read_bytes(),object_pairs_hook=calc.unique) if args.members else {}
            result=compare(args.output_dir,records,args.as_of,members)
            (args.output_dir/"pair.json").write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str),encoding="utf8")
        print(json.dumps(result,ensure_ascii=False,default=str))
        return 2 if result["missing"] else 0
    except cn_markets.ERRORS as exc:
        print(json.dumps({"error":str(exc) if isinstance(exc,ValueError) else type(exc).__name__},ensure_ascii=False))
        return 1


if __name__=="__main__":
    sys.exit(main())

