"""Capture a single approved source or import a public original and replay it without a browser."""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from . import (
        cn_markets, snapshots,
        cn_tma,
        collection_runtime,
        eu_markets,
        fedwatch, fedwatch_history,
        gl_pmi,
        gl_sources,
        jp_sources,
        validate_report,
        xa_browser,
        xa_iron,
        xa_iron_browser,
        xa_sources,
    )
    from . import evidence_store as store
else:
    import cn_markets, snapshots
    import cn_tma
    import collection_runtime
    import eu_markets
    import evidence_store as store
    import fedwatch, fedwatch_history
    import gl_pmi
    import gl_sources
    import jp_sources
    import validate_report
    import xa_browser
    import xa_iron
    import xa_iron_browser
    import xa_sources

PANELS = {
    "csi": (xa_browser.CSI, ["XA-CSI300"]),
    "hsi": (xa_browser.HSI, ["XA-HSI"]),
    "metals": (xa_browser.METALS, ["XA-GOLD", "XA-SILVER"]),
    "move": (xa_browser.MOVE, ["XA-MOVE"]),
    "eod": (xa_browser.EOD, ["XA-MOVE"]),
    "copper": (xa_browser.COPPER, ["XA-COPPER"]),
}
ROUTES = {k: v[1] for k, v in PANELS.items()} | {
    "archive": sorted(set.union(*(set(snapshots.SOURCES[k]) for k in ("watch","bonds","jgb","csi","dce")))),
    "dce": ["XA-IRON"],
    "cme": ["US-FEDWATCH"],
    "cme-history": ["US-FEDWATCH"],
    "tma": ["CN-USDCNH"],
    "tma-history": ["CN-USDCNH"],
    "gl": ["GL-KR10", "GL-KR20", "GL-KREXPORT", "GL-KRCHIP", "GL-TWORDERS", "GL-INDIA", "GL-PMI"],
    "pmi": ["CN-PRIVMFG", "CN-PRIVSVC", "EU-PMIMFG", "EU-PMISVC", "GL-PMI"],
    "xa": sorted(xa_sources.catalog()),
}
LIMIT = 32_000_000


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save(path, data):
    with path.open("xb") as stream:
        stream.write(store.encode(data))


def packet(root, name, create=False):
    if not store.NAME.fullmatch(name):
        raise ValueError("expected a unique alphanumeric capture name")
    path = root / "records" / name
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("record directory must not be a link")
    if create:
        path.mkdir(mode=0o700, parents=True)
    return path


def retain_html(raw, url):
    """Keep a data-only copy of the source. Preserve dated BOJ links even if labels repeat."""
    if url == jp_sources.ROUTES["fx"]:
        entries = []
        for target, label, context in jp_sources.anchors(raw, url):
            if not re.search(r"/fx[0-9]{6}\.pdf$", target):
                continue
            dates = re.findall(jp_sources.DAY, context[-36:])
            entries.append(
                f'{dates[-1] if dates else ""} <a href="{html.escape(target)}">{html.escape(label)}</a>'
            )
        if not entries:
            raise ValueError("missing BOJ dated PDF links")
        return "\n".join(entries).encode()
    if raw.startswith((b"%PDF-", b"PK\x03\x04")):
        return raw
    # Never save a script, form, embedded page or browser state. Store as non-executable bytes.
    if re.search(rb"<(?:html|script|form|iframe|table|body|head|div|a)\b", raw, re.I):
        raw = re.sub(
            rb"<!--.*?-->|<(script|style|form|iframe|object|noscript)\b[^>]*>.*?</\1\s*>",
            b" ",
            raw,
            flags=re.I | re.S,
        )
        raw = re.sub(rb"<(?:input|meta|embed|link|base|img|script)\b[^>]*>", b"", raw, flags=re.I)
        raw = re.sub(
            rb"""\s+(?:on\w+|src|style|action|href)\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", b"", raw, flags=re.I
        )
    return raw


def add_file(folder, cap, raw, url, *, kind="source", safe=False, method=None):
    if not 0 < len(raw) <= LIMIT:
        raise ValueError("invalid source size")
    policy_metric = "US-FEDWATCH" if cap["route"] in {"cme","cme-history"} else ""
    if url and (
        store.handoff_checks.private_url(url)
        or not validate_report.policy_rules.public_route(policy_metric, url)
    ):
        raise ValueError("invalid or private source")
    data = raw if safe or kind != "source" else retain_html(raw, url)
    if not data:
        raise ValueError("empty retained source")
    key = f"source-{len(cap['artifacts']):03d}.bin"
    with (folder / key).open("xb") as f:
        f.write(data)
    cap["artifacts"].append(
        dict(
            file=key,
            kind=kind,
            source=url,
            method=method or cap["method"],
            response_sha256=store.digest(raw),
            sha256=store.digest(data),
        )
    )


def read_artifacts(folder, cap):
    files, options = {}, {}
    for it in cap["artifacts"]:
        if not re.fullmatch(r"source-\d+\.bin", it["file"]):
            raise ValueError("unrecognized retained file")
        if store.digest(store.read(folder, it["file"], LIMIT)) != it["sha256"]:
            raise ValueError("retained file changed")
        if it["kind"] == "source":
            if it["source"] in files:
                raise ValueError("duplicate original URL")
            files[it["source"]] = folder / it["file"]
        else:
            if it["kind"] in options:
                raise ValueError("duplicate evidence option")
            options[it["kind"]] = folder / it["file"]
    return files, options


def native_args(manifest, cap):
    return [
        "--purpose",
        manifest["scope"].get("purpose", "general"),
        "--as-of",
        manifest["scope"]["asOf"],
        "--periods",
        str(cap["periods"]),
        "--metrics",
        *cap["metrics"],
    ]


def validate_route(cap, manifest):
    route = cap["route"]
    selected = set(cap["metrics"])
    if (
        not selected
        or not selected <= set(ROUTES[route]) & set(manifest["expected_metrics"])
        or len(selected) != len(cap["metrics"])
        or not 1 <= cap["periods"] <= 365
    ):
        raise ValueError("select in-scope metrics and 1–365 periods")
    licensed = set(xa_sources.GRANTS) | {
        "US-FEDWATCH",
        "CN-USDCNH",
        "CN-PRIVMFG",
        "CN-PRIVSVC",
        "EU-PMIMFG",
        "EU-PMISVC",
        "GL-PMI",
    }
    if manifest["scope"].get("purpose") != "personal-education" and selected & licensed:
        raise ValueError("source requires personal-education")
    if route == "gl" and not any(selected <= entry[1] for entry in gl_sources.DIRECTORIES.values()):
        raise ValueError("select one GL publication group per capture")


def special(route, files, opts, cap, cutoff):
    if len(files) != 1:
        raise ValueError("supply one original")
    url, path = next(iter(files.items()))
    if route=="cme-history":
        if url != fedwatch.PAGE:
            raise ValueError("expected official FedWatch page")
        result = fedwatch_history.read(path.read_bytes(),meeting=cap["meeting"],ranges=cap["ranges"],
                     scale=cap["scale"],retrieved=datetime.fromisoformat(cap["retrieved"]),cutoff=cutoff,
                     sheet=cap.get("sheet"),periods=cap["periods"])
        return [dict(r,source=url) for r in result["rows"]]
    if route == "cme":
        if url != fedwatch.PAGE:
            raise ValueError("expected official CME Current page")
        text, labels = fedwatch.read_current_file(path, cap.get("ranges"))
        data = fedwatch.parse_current(text, labels)
        quote = datetime.fromisoformat(data["quoted"])
        if quote > cutoff:
            raise ValueError("CME quote after cutoff")
        return [
            dict(
                metric="US-FEDWATCH",
                period=str(quote.date()),
                series=k,
                value=v,
                unit="%",
                meeting=data["meeting"],
                ranges=" ".join(labels),
                source=url,
                quoted=data["quoted"],
                role="current" if k == data["modal_range"] else "input",
            )
            for k, v in data["probabilities_pct"].items()
        ]
    if route.startswith("tma"):
        if not cn_tma.is_exchange(url) or (route == "tma-history" and url != cn_tma.HISTORY):
            raise ValueError("expected an exchange republication, never a direct TMA source")
        with tempfile.TemporaryDirectory() as tmp:
            report = cn_tma.collect(
                tmp,
                "personal-education",
                url=url,
                text=path,
                retrieved=datetime.fromisoformat(cap["retrieved"]),
                periods=cap["periods"],
                as_of=cutoff,
                compare_text=opts.get("compare_text"),
                fixing_times=opts.get("fixing_times"),
                compare_retrieved=datetime.fromisoformat(cap["compare_retrieved"])
                if "compare_text" in opts
                else None,
            )
        if not report["rows"]:
            raise ValueError("no eligible TMA fixing or overlap")
        return [
            dict(row, source=url, role=row.get("role", "current" if i == 0 else "history"))
            for i, row in enumerate(report["rows"])
        ]
    if not cn_markets.PRESS.fullmatch(url):
        raise ValueError("expected official PMI permalink")
    raw = path.read_bytes()
    if raw.startswith(b"%PDF"):
        gl_pmi.check_pdf(raw, url)
    text = cn_markets.pdf_text(raw) if raw.startswith(b"%PDF") else raw.decode("utf-8-sig")
    if cap["metrics"] == ["GL-PMI"]:
        rows = list(gl_sources.tables.pmi(raw))
    elif all(k.startswith("EU-") for k in cap["metrics"]):
        rows = list(eu_markets.pmi(text))
    else:
        (metric,) = cap["metrics"]
        sector = {"CN-PRIVMFG": "manufacturing", "CN-PRIVSVC": "services"}[metric]
        rows = [cn_markets.parse_pmi(sector, text, cap.get("month"))]
    return [
        dict(row, source=url, role="current")
        for row in rows
        if row["metric"] in cap["metrics"]
        and row.get("released")
        and datetime.fromisoformat(row["released"]) <= cutoff
        and (not cap.get("month") or cap["month"] == row["period"])
    ]


def parse(folder, manifest, cap):
    """All parsers below use fixed local files. No command, module or network target from a receipt."""
    validate_route(cap, manifest)
    files, opts = read_artifacts(folder, cap)
    route = cap["route"]
    if route=="archive":
        item, = [v for v in manifest.get("snapshots",[]) if v["file"]==cap.get("snapshot")]
        path = opts["snapshot"]
        if (store.digest(path.read_bytes())!=item["sha256"]
                or not set(cap["metrics"]) <= snapshots.SOURCES[item["kind"]]):
            raise ValueError("not the frozen snapshot")
        rows = snapshots.replay(path,item["kind"],validate_report.timestamp(manifest["scope"]["asOf"]),
                                set(cap["metrics"]),cap["periods"])
        present = {r["metric"] for r in rows if r["role"]=="current"}
        if item["kind"]=="bonds" and "CN-CREDIT" in cap["metrics"]:
            present.update(r["metric"] for r in rows if r["role"]=="input")
            if {"CN-MTN3","CN-CGB3"}<=present:
                present.add("CN-CREDIT")  # raw archive is complete; calculate the linked spread separately
        return dict(rows=rows,needs_web_check=bool(set(cap["metrics"]) - present))
    if route in {"cme", "cme-history", "pmi", "tma", "tma-history"}:
        rows = special(route, files, opts, cap, validate_report.timestamp(manifest["scope"]["asOf"]))
        return dict(rows=rows, needs_web_check=not rows or any(not r.get("released") for r in rows)
                    or route.startswith("tma") and all(r.get("role")=="history" for r in rows))
    sheets = [path for key, path in opts.items() if key.startswith("iron_text_")]
    if sheets and (
        route != "dce"
        or len(sheets) > cap["periods"] + 1
        or xa_iron.visible_csv(sheets) != files[xa_iron.URL].read_bytes()
    ):
        raise ValueError("DCE original sheets differ from combined table")
    module = gl_sources if route == "gl" else xa_sources
    args = native_args(manifest, cap) + ["--offline"]
    for url, p in files.items():
        args += ["--file", url, str(p)]
    for key in ("market_times", "market_calendar"):
        if key in opts:
            args += ["--" + key.replace("_", "-"), str(opts[key])]
    for key,path in opts.items():
        if key.startswith("csi_history_"):
            args += ["--csi-history", str(path)]
    try:
        cfg = module.arguments(args)
        # A time review may bind the downloaded bytes, not the sanitized table.
        # Only translate a matching original digest through the verified file record.
        by_url = {item["source"]: item for item in cap["artifacts"] if item["kind"] == "source"}
        for (_, _, _, url), point in getattr(cfg, "times", {}).items():
            if url in by_url and point.get("edition") == by_url[url]["response_sha256"]:
                point["edition"] = by_url[url]["sha256"]
        return module.Reader(cfg).collect()
    except SystemExit as exc:
        raise ValueError("invalid offline material or out-of-scope source") from exc


def capture_live(folder, manifest, cap, args):
    route = cap["route"]
    cutoff = validate_report.timestamp(manifest["scope"]["asOf"])
    if route == "xa":
        cfg = xa_sources.arguments(native_args(manifest, cap) + ["--no-browser", "--no-vendors"])
        reader = xa_sources.Reader(cfg)
        result = reader.collect()
        for url, raw in reader.cache.items():
            add_file(folder, cap, raw, url, method=reader.evidence[url]["method"])
        return result
    if route == "gl":

        class ArchiveReader(gl_sources.Reader):
            def get(self, url, render=False):
                data = super().get(url, render)
                if not any(v["source"] == url for v in cap["artifacts"]):
                    add_file(folder, cap, data, url, safe=render, method=self.evidence[url]["method"])
                return data

            def discover(self, group):
                # The same full-month metric can be listed by customs and a ministry.
                if set(cap["metrics"]) <= gl_sources.DIRECTORIES[group][1]:
                    if args.url and gl_sources.article(args.url) != group:
                        return
                    super().discover(group)

        cfg = gl_sources.arguments(
            native_args(manifest, cap) + ["--browser"] + (["--url", args.url] if args.url else [])
        )
        return ArchiveReader(cfg).collect()
    if route in PANELS:
        url = PANELS[route][0]
        raw = xa_browser.render(url, cap["periods"], cutoff)
    elif route == "dce":
        url = xa_iron.URL
        raw = store.encode(xa_iron_browser.capture(cutoff, cap["periods"]))
    elif route == "cme":
        url = fedwatch.PAGE
        text, cap["ranges"] = fedwatch.read_page()
        raw = text.encode()
    elif route == "pmi":
        url = args.url
        if not url or not cn_markets.PRESS.fullmatch(url):
            raise ValueError("PMI requires an official S&P PressRelease URL")
        with collection_runtime.isolated_chrome() as (browser, _):
            raw = gl_pmi.press(browser.new_page(accept_downloads=True, service_workers="block"), url)
    else:
        url = cn_tma.PAGE if route == "tma" else cn_tma.HISTORY
        # Do not follow a link or embedded market panel to the original administrator.
        with collection_runtime.isolated_chrome() as (browser, error):
            page = browser.new_page(accept_downloads=False,service_workers="block")
            page.route("**/*", lambda r: r.abort() if validate_report.cn_rules.tma_url(r.request.url) else r.continue_())
            response = page.goto(url, wait_until="domcontentloaded", timeout=30000)
            if not response or not response.ok or page.url.rstrip("/") != url.rstrip("/"):
                raise ValueError(
                    f"exchange fixing page unavailable (HTTP {response.status if response else '?'})"
                )
            if url == cn_tma.PAGE:
                # First page is normally five unrelated equity contracts. Keep only the CUS rows.
                selector = page.locator("select:visible").filter(has=page.get_by_role("option",name="Show All",exact=True))
                selector.first.wait_for(timeout=18000)
                selector.first.select_option(label="Show All",timeout=5000)
                rows = page.locator("tr:visible").filter(has_text=re.compile(r"USD/CNH Futures.*?CUS",re.S))
                rows.first.wait_for(timeout=25000)
                if cap["periods"]>1:
                    try:
                        rows.nth(min(cap["periods"],12)-1).wait_for(timeout=15000)
                    except error:
                        pass  # Show All builds the table incrementally. Preserve verified short history.
                headers = page.locator("tr:visible").filter(has_text="HKATS Code").first.inner_text()
                text = "\n".join([headers,*rows.all_inner_texts()])
                raw = text.encode()
            else:
                page.locator("table:visible").first.wait_for(timeout=12000)
                raw = page.locator("body").inner_text(timeout=5000).encode()
    cap["retrieved"] = now()
    add_file(folder, cap, raw, url, safe=True)
    return parse(folder, manifest, cap)


def capture(root, manifest, args):
    file_mode = bool(args.file or args.iron_text or args.snapshot)
    if bool(args.snapshot) != (args.route=="archive") or args.snapshot and (args.file or args.retrieved):
        raise ValueError("archive capture requires only a frozen --snapshot")
    if args.snapshot:
        item, = [v for v in manifest.get("snapshots",[]) if v["file"]==args.snapshot]
        args.metrics = args.metrics or sorted(snapshots.SOURCES[item["kind"]].intersection(manifest["expected_metrics"]))
        args.retrieved = item["observed"]
    if args.csi_history and (not args.file or args.route not in {"csi","xa"} or len(args.csi_history)>16):
        raise ValueError("use --csi-history with an offline CSI capture")
    if args.file and args.iron_text or args.iron_text and args.route != "dce":
        raise ValueError("use one DCE daily text per day or an official combined table")
    if (
        args.file
        and args.url
        or args.url
        and args.route not in {"pmi", "gl"}
        or args.ranges
        and (args.route not in {"cme","cme-history"} or not file_mode)
        or (args.compare_text or args.compare_retrieved)
        and (args.route != "tma-history" or not args.compare_text or not args.compare_retrieved)
        or args.fixing_times
        and not args.route.startswith("tma")
        or (args.market_times or args.market_calendar)
        and (not file_mode or args.route != "xa")
    ):
        raise ValueError("mismatched capture options")
    if args.retrieved and not file_mode:
        raise ValueError("do not override live retrieval timestamps")
    if not args.metrics and args.route in {"gl", "pmi"}:
        raise ValueError("choose --metrics for this publication")
    cap = dict(
        name=args.name,
        lock=manifest["lock"],
        route=args.route,
        metrics=args.metrics or ROUTES[args.route],
        periods=args.periods,
        month=args.month,
        artifacts=[],
        rows=[],
        retrieved=args.retrieved or now(),
        method="file" if file_mode else "direct" if args.route == "xa" else "browser",
        sandbox=collection_runtime.macos_sandbox(),
    )
    validate_route(cap, manifest)
    if args.route.startswith("tma") and file_mode and not args.retrieved:
        raise ValueError("provide exchange --retrieved timestamp")
    if args.route=="cme-history":
        if not (args.file and args.meeting and args.scale and args.retrieved):
            raise ValueError("Historical requires file, meeting, scale and retrieved")
        fedwatch_history.verify_meeting(Path(args.file[0][1]).name,args.meeting)
        cap["ranges"] = args.ranges or fedwatch_history.CME_BINS
        cap.update(meeting=args.meeting,scale=args.scale,sheet=args.sheet)
    elif args.meeting or args.scale or args.sheet:
        raise ValueError("Historical options only")
    if args.snapshot:
        cap["snapshot"] = args.snapshot
    if args.ranges:
        cap["ranges"] = args.ranges
    if args.compare_retrieved:
        cap["compare_retrieved"] = args.compare_retrieved
    folder = packet(root, args.name, True)
    try:
        for key in ("market_times", "market_calendar", "compare_text", "fixing_times", "snapshot"):
            if filename := getattr(args, key):
                add_file(folder, cap, store.read(root, filename, LIMIT), None, kind=key)
        for url, filename in args.file:
            raw = store.read(root, filename, LIMIT)
            if cn_markets.PRESS.fullmatch(url) and raw.startswith(b"%PDF"):
                gl_pmi.check_pdf(raw, url, filename)
            add_file(folder, cap, raw, url, safe=args.route=="cme-history")
        for idx, filename in enumerate(args.csi_history):
            add_file(folder,cap,store.read(root,filename,LIMIT),None,kind=f"csi_history_{idx}")
        if args.iron_text:
            if len(args.iron_text) > args.periods + 1:
                raise ValueError("too many DCE sheets")
            for idx, filename in enumerate(args.iron_text):
                add_file(
                    folder, cap, store.read(root, filename, 2_000_000), xa_iron.URL, kind=f"iron_text_{idx}"
                )
            _, opts = read_artifacts(folder, cap)
            raw = xa_iron.visible_csv([path for key, path in opts.items() if key.startswith("iron_text_")])
            add_file(folder, cap, raw, xa_iron.URL)
        result = parse(folder, manifest, cap) if file_mode else capture_live(folder, manifest, cap, args)
        if args.route == "gl" and not file_mode and args.url and gl_sources.article(args.url) == "india":
            cap["method"] = "direct"
        cap["rows"] = result["rows"]
        if not file_mode:
            cap["retrieved"] = now()
        cap["exit_code"] = 2 if result.get("needs_web_check") or not cap["rows"] else 0
        cap["missing"] = sorted(
            set(cap["metrics"]) - {r["metric"] for r in cap["rows"] if r.get("role", "current") == "current"}
        )
        cap["attempts"] = result.get("attempts", {})
        cap["issues"] = result.get("issues", {})
        cap["time_review"] = result.get("time_review", [])
        cap["excluded_tooltips"] = result.get("excluded_tooltips", [])
    except (ValueError, OSError, RuntimeError, ArithmeticError, LookupError) as exc:
        cap["error"] = (
            str(exc)[:180]
            if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError)
            else type(exc).__name__
        )
        cap["exit_code"] = 1
    save(folder / "capture.json", cap)
    return cap


def replay(root, manifest, name):
    folder = packet(root, name)
    raw = store.read(root, f"records/{name}/capture.json")
    cap = store.read_json(raw)
    if cap["name"] != name or cap["lock"] != manifest["lock"] or not cap["rows"]:
        raise ValueError("wrong task or no observations to replay")
    fresh = parse(folder, manifest, cap)
    ok = store.fingerprints(cap["rows"]) == store.fingerprints(fresh["rows"])
    result = dict(
        name=name,
        capture_sha256=store.digest(raw),
        matched=ok,
        rows=fresh["rows"],
        exit_code=(2 if fresh.get("needs_web_check") else 0) if ok else 1,
    )
    save(folder / "replay.json", result)
    return result


def main():
    if __package__:
        from . import codex_collect
    else:
        import codex_collect
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["capture", "replay"])
    cli.add_argument("--manifest", required=True, type=Path)
    cli.add_argument("--name", required=True)
    cli.add_argument("--route", choices=sorted(ROUTES))
    cli.add_argument("--metrics", nargs="+")
    cli.add_argument("--periods", type=int, default=1)
    cli.add_argument("--url")
    cli.add_argument("--snapshot")
    cli.add_argument("--month")
    cli.add_argument("--file", nargs=2, action="append", default=[], metavar=("URL", "EVIDENCE_FILE"))
    cli.add_argument("--csi-history", action="append", default=[])
    cli.add_argument("--iron-text", action="append")
    cli.add_argument("--ranges", nargs="+")
    cli.add_argument("--meeting")
    cli.add_argument("--sheet")
    cli.add_argument("--scale",choices=["percent","fraction"])
    for key in (
        "market-times",
        "market-calendar",
        "compare-text",
        "compare-retrieved",
        "fixing-times",
        "retrieved",
    ):
        cli.add_argument("--" + key)
    args = cli.parse_args()
    if args.action == "capture" and not args.route:
        cli.error("capture requires --route")
    try:
        manifest = codex_collect._read_manifest(args.manifest)
        root = store.root_for(args.manifest.resolve().parent.parent)
        result = (
            capture(root, manifest, args) if args.action == "capture" else replay(root, manifest, args.name)
        )
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return result["exit_code"]
    except (ValueError, KeyError, TypeError, OSError, ArithmeticError) as exc:
        print(
            json.dumps(
                dict(error=str(exc) if isinstance(exc, ValueError) else type(exc).__name__, exit_code=1),
                ensure_ascii=False,
            )
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
