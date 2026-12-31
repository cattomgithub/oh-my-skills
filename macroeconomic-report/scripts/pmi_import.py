"""Match explicitly supplied official PMI downloads to their edition, then capture and reparse offline."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__:
    from . import codex_collect, evidence_store as store, gl_pmi, gl_tables, source_replay, validate_report
else:
    import codex_collect, evidence_store as store, gl_pmi, gl_tables, source_replay, validate_report


def choose(paths, month, cutoff, *, url=None, listing=None):
    """Do not use file mtime or directory order to infer the latest eligible edition."""
    links = None
    if listing:
        if listing.is_symlink() or listing.stat().st_size > 4_000_000:
            raise ValueError("invalid PMI listing")
        links = {href for href,_ in gl_pmi.releases(listing.read_bytes())}
    if url and len(paths)!=1:
        raise ValueError("an explicit permalink requires a single supplied PDF")
    eligible = {}
    for path in paths:
        if (path.is_symlink() or not path.is_file() or path.suffix.lower()!=".pdf"
                or not 0 < path.stat().st_size <= gl_pmi.LIMIT):
            continue
        if not url and not gl_pmi.PDF_NAME.fullmatch(path.name):
            continue
        link = url or gl_pmi.permalink(path)
        if links is not None and link not in links:
            continue
        raw = gl_pmi.check_pdf(path.read_bytes(),link,path)
        try:
            row, = gl_tables.pmi(raw)
        except (ValueError,IndexError):
            continue  # Other official releases have the same type of filename.
        if row["period"]!=month or validate_report.timestamp(row["released"])>cutoff:
            continue
        eligible[link,store.digest(raw)]=raw
    if len(eligible)!=1:
        raise ValueError("need exactly one distinct, eligible official global manufacturing PDF for the survey month")
    (link,digest),raw=next(iter(eligible.items()))
    return link,digest,raw


def ingest(manifest_path,name,month,paths=None,*,url=None,listing=None):
    manifest=codex_collect._read_manifest(manifest_path)
    if "GL-PMI" not in manifest["expected_metrics"] or manifest["scope"].get("purpose")!="personal-education":
        raise ValueError("requires frozen, personal GL-PMI scope")
    root=store.root_for(manifest_path.resolve().parents[1])
    paths=paths or [Path(s) for s in manifest.get("user_materials",[])]
    allowed=set(manifest.get("user_materials",[]))
    for p in [*paths]+([listing] if listing else []):
        if p.is_symlink() or (str(p.resolve()) not in allowed and not p.resolve().is_relative_to(root)):
            raise ValueError("use only approved materials or a download retained in this task")
    link,digest,raw=choose(paths,month,validate_report.timestamp(manifest["scope"]["asOf"]),url=url,listing=listing)
    gl_pmi.retain(root,link,raw)
    pdf=link.rsplit("/",1)[1]+".pdf"
    cap=source_replay.capture(root,manifest,argparse.Namespace(
        route="pmi",file=[(link,pdf)],metrics=["GL-PMI"],name=name,month=month,periods=1,url=None,iron_text=[],
        snapshot=None,ranges=None,market_times=None,market_calendar=None,fixing_times=None,csi_history=[],
        compare_text=None,compare_retrieved=None,retrieved=None,meeting=None,scale=None,sheet=None))
    if not cap["rows"] or cap["artifacts"][0]["sha256"]!=digest:
        raise ValueError("failed to retain the selected edition")
    replay=source_replay.replay(root,manifest,name)
    if not replay["matched"]:
        raise ValueError("PMI reparse mismatch")
    return dict(name=name,source=link,pdf=pdf,sha256=digest,rows=replay["rows"],matched=True,
                method="file",review="include name in review.runs and retained PDF in GL-PMI files")


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--manifest",type=Path,required=True)
    cli.add_argument("--name",required=True)
    cli.add_argument("--month",required=True)
    cli.add_argument("--pdf",action="append",type=Path)
    cli.add_argument("--url",help="original permalink for one renamed file")
    cli.add_argument("--listing",type=Path,help="optional saved official directory to cross-check title and link")
    a=cli.parse_args()
    try:
        print(json.dumps(ingest(a.manifest,a.name,a.month,a.pdf,url=a.url,listing=a.listing),ensure_ascii=False))
    except (ValueError,OSError,KeyError) as e:
        sys.exit(f"PMI import: {e}")

