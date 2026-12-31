"""Read the Futu target distribution first and reconcile with the CME Current table."""
import argparse
import calendar
import json
import re
import sys
import time as timer
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

if __package__:
    from .collection_runtime import isolated_chrome, page_error
else:
    from collection_runtime import isolated_chrome, page_error


DATE = r"(\d{1,2})\s+([A-Za-z]+|\d{1,2}月)\s+(\d{4})"
RANGE = re.compile(r"([0-9]+)\s*[-–]\s*([0-9]+)(?:\s*\(Current\))?\s+([0-9]+(?:\.[0-9]+)?)%")
PAGE = "https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool"


def parse_date(day, month, year):
    m = int(month[:-1]) if month.endswith("月") else list(calendar.month_abbr).index(month[:3].title())
    return date(int(year), m, int(day))


def parse_current(text, expected_ranges=None):
    text = text.replace("\u00a0", " ")
    # The date in the first data row follows the Meeting Date header. The
    # chart title can be present in an accessibility snapshot as well.
    # A browser accessibility snapshot repeats each row in its child cells.
    rows = re.findall(r'^\s*- row "([^"\n]+)"', text, re.M)
    if rows:
        text = "\n".join(rows)
    meeting = re.search(r"Meeting Date.*?" + DATE + r"\s+ZQ\w+", text, re.S | re.I)
    table = re.search(r"Target Rate\s*\(bps\)\s+Probability\s*\(%\)\s+Now\b(.*?)"
                      r"Data as of\s+" + DATE + r"\s+(\d{1,2}:\d{2}:\d{2})\s+(C[DS]?T|E[DS]?T)\b",
                      text, re.S | re.I)
    if not meeting or not table:
        raise ValueError("missing meeting, Now column or timestamp in the rendered Current view")
    day = parse_date(*meeting.groups())
    body, d, m, y, clock, zone = table.groups()
    local = datetime.combine(parse_date(d, m, y), time.fromisoformat(clock.zfill(8)))
    eastern = ZoneInfo("America/New_York")
    local = local.replace(tzinfo=ZoneInfo("America/Chicago") if zone.upper().startswith("C") else eastern)
    if len(zone) == 3 and zone.upper() != local.tzname():
        raise ValueError("time zone label and daylight saving rules disagree")
    stamp = local.astimezone(eastern)
    if day < stamp.date():
        raise ValueError("meeting predates quote")
    bins = {}
    current = []
    previous = None
    for line in body.splitlines():
        line = line.strip()
        if not re.match(r"^\d+\s*[-–]", line):
            continue
        hit = RANGE.match(line)
        if not hit:
            raise ValueError("missing Now probability")
        low, high, number = hit.groups()
        key = f"{low}-{high}bp"
        value = Decimal(number)
        if (int(high) - int(low) != 25 or previous is not None and int(low) != previous
                or key in bins or not 0 <= value <= 100):
            raise ValueError("invalid or duplicate target range or probability")
        previous = int(high)
        bins[key] = value
        if "(Current)" in hit.group():
            current.append(key)
    if expected_ranges is not None and list(bins) != list(expected_ranges):
        raise ValueError("source bin list mismatch, including zero-probability endpoints")
    tolerance = sum(Decimal("0.5").scaleb(x.as_tuple().exponent) for x in bins.values())
    if len(current) != 1 or abs(sum(bins.values()) - 100) > tolerance:
        raise ValueError("incomplete or inconsistent distribution")
    return {"source": PAGE, "meeting": day.isoformat(), "quoted": stamp.isoformat(sep=" "),
            "candidate_only": True, "ranges": list(bins),
            "policy_range": current[0], "modal_range": max(bins, key=bins.get),
            "probabilities_pct": {k: str(v) for k, v in bins.items()}}


def read_current_file(path, expected=None):
    """Use independent visible target cells from an accessibility export, or supplied labels."""
    with path.open("rb") as stream:
        data = stream.read(1_000_001)
    if len(data) > 1_000_000 or b"\0" in data:
        raise ValueError("expected bounded UTF-8 Current table")
    text = data.decode("utf-8-sig")
    cells = re.findall(r'^\s*- (?:cell|rowheader) "(\d+)\s*[-–]\s*(\d+)(?:\s*\(Current\))?"', text, re.M)
    ranges = [f"{a}-{b}bp" for a, b in cells]
    if expected and ranges and ranges != expected:
        raise ValueError("visible bins differ from expected ranges")
    if not ranges and not expected:
        raise ValueError("supply independently checked --expected-ranges for plain text")
    return text, ranges or expected


def current_grid(frame):
    # Read visible target labels separately. A total of 100% cannot detect a lost zero tail.
    body = frame.locator("body").inner_text(timeout=1500)
    if "Data as of" not in body or "Target Rate" not in body:
        return None
    cells = frame.locator("tr:visible > td:first-child, tr:visible > th:first-child").all_inner_texts()
    bins = [f"{m[1]}-{m[2]}bp" for label in cells
            if (m := re.fullmatch(r"\s*(\d+)\s*[-–]\s*(\d+)(?:\s*\(Current\))?\s*", label))]
    if not bins:
        return None
    # Read the first probability cell by position. A blank Now cell must never shift
    # a previous day's probability into the live column.
    rows = frame.locator("tr:visible").evaluate_all(r"""rows => rows.filter(r => !r.querySelector('tr'))
        .map(r => Array.from(r.cells, c => c.innerText.trim().split(/\s+/).join(' ')))""")
    visible = {}
    for row in rows:
        if not row or not (m := re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)(?:\s*\(Current\))?", row[0])):
            continue
        name = f"{m[1]}-{m[2]}bp"
        if name in visible or len(row) < 2 or not re.fullmatch(r"\d+(?:\.\d+)?%", row[1]):
            raise ValueError("CME Current: duplicate target or missing Now cell")
        visible[name] = row[1][:-1]
    for text in ("\n".join(" ".join(row) for row in rows), body):
        try:
            parsed = parse_current(text, bins)
        except ValueError:
            continue
        if parsed["probabilities_pct"] == visible:
            return text, bins
    raise ValueError("CME Current: meeting, Now, as-of time or complete range list incomplete")


def read_page():
    """Use only the official page and its public embedded tool, including lazy-loaded frames."""
    try:
        return _read_page()
    except ValueError as exc:
        # Some transports fail before receiving any HTTP response. Keep TLS verification
        # and Chrome's sandbox. Never retry an HTTP status, denial or challenge.
        if str(exc) != "CME navigation: ERR_HTTP2_PROTOCOL_ERROR":
            raise
        return _read_page(http1=True)


def _read_page(*, http1=False):
    with isolated_chrome(http1=http1) as (browser, error):
        page = browser.new_page(accept_downloads=False, locale="en-US", viewport={"width": 1440, "height": 1050})
        try:
            resp = page.goto(PAGE, wait_until="commit", timeout=35000)
        except error as exc:
            raise ValueError(page_error("CME navigation", exc)) from exc
        if not resp or not resp.ok or page.url.rstrip("/") not in {PAGE, PAGE + ".html"}:
            raise ValueError(f"official FedWatch page unavailable (HTTP {resp.status if resp else '?'})")
        page.locator("body").wait_for(timeout=14000)
        page.keyboard.press("PageDown")
        deadline = timer.monotonic() + 24
        scrolled = False
        failure = "CME Current: embedded table not rendered, check Quick links and use --expected-ranges"
        while timer.monotonic() < deadline:
            if not scrolled:
                target = page.locator('iframe[src*="quikstrike.net"]:visible, iframe[title*="FedWatch" i]:visible')
                if not target.count():
                    target = page.get_by_text(re.compile(r"^quick links$", re.I))
                if target.count():
                    try:
                        target.first.scroll_into_view_if_needed(timeout=1000)
                        scrolled = True
                    except error:
                        pass  # In-flight frame replacements are expected during lazy loading.
            for frame in page.frames:
                u = urlsplit(frame.url)
                if u.scheme != "https" or u.hostname not in {"www.cmegroup.com", "cmegroup-tools.quikstrike.net"}:
                    continue
                try:
                    if frame != page.main_frame and not frame.frame_element().is_visible():
                        continue
                    grid = current_grid(frame)
                    if grid:
                        return grid
                except error as exc:
                    failure = page_error("CME Current frame", exc)
                except ValueError as exc:
                    failure = str(exc)
            page.wait_for_timeout(400)
        raise ValueError(failure)


def futu_snapshot(client, cutoff=None):
    """Nearest meeting only. Never overwrite a CME quote clock with a CLI retrieval time."""
    records, digest, retrieved = client.futu("macro-fed-watch-target-rate")
    return distribution(records, digest, retrieved, cutoff)


def distribution(records, digest, retrieved, cutoff=None):
    if __package__:
        from . import vendor_rules as rules
    else:
        import vendor_rules as rules
    observed = datetime.fromisoformat(retrieved)
    if observed.utcoffset() is None or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid FedWatch evidence")
    if not isinstance(records, list) or not records:
        raise ValueError("empty FedWatch distribution")
    meetings = {}
    for row in records:
        day = date.fromisoformat(row["meeting_date"])
        if str(day) != row["meeting_date"] or day < observed.astimezone(rules.NY).date():
            raise ValueError("stale FedWatch meeting")
        meetings.setdefault(day, []).append(row)
    day = min(meetings)
    bins = {}
    for row in meetings[day]:
        match = re.fullmatch(r"(\d+(?:\.\d{1,2})?)-(\d+(?:\.\d{1,2})?)%", row["target_range"])
        if not match:
            raise ValueError("unknown target range")
        low, high = (int(Decimal(s)*100) for s in match.groups())
        probability = rules.decimal(row["probability"])
        if high-low != 25 or low in bins or not 0 <= probability <= 100:
            raise ValueError("invalid FedWatch range or probability")
        bins[low] = probability
    ordered = sorted(bins)
    tolerance = sum(Decimal("0.5").scaleb(v.as_tuple().exponent) for v in bins.values())
    if (any(b-a != 25 for a,b in zip(ordered,ordered[1:]))
            or abs(sum(bins.values())-100) > min(tolerance, Decimal("0.5"))):
        raise ValueError("inconsistent FedWatch distribution")
    values = {f"{low}-{low+25}bp": str(bins[low]) for low in ordered}
    return dict(source=rules.WATCH, provider="futu", provider_id="target-rate", evidence_sha256=digest,
                source_type="secondary", access="personal-authorized", candidate_only=True,
                meeting=str(day), retrieved=retrieved, observed=retrieved, quoted=None, ranges=list(values),
                modal_range=max(values, key=lambda k: Decimal(values[k])), probabilities_pct=values,
                after_cutoff=bool(cutoff and observed > cutoff),
                review="核下一次会议、报价时间、完整区间含零档。缺证用 CME Current 补证或整组回退，不混合快照。")


def live(client, expected=None, cutoff=None):
    """Prefer the Futu distribution when a matching official snapshot supplies missing metadata."""
    try:
        primary = futu_snapshot(client, cutoff)
    except (KeyError, ValueError, TypeError, OSError, ArithmeticError):
        primary = None
    try:
        text, labels = read_page()
        if expected and labels != expected:
            raise ValueError("rendered labels differ from expected ranges")
        cme = parse_current(text, labels)
        if cutoff and datetime.fromisoformat(cme["quoted"]) > cutoff:
            raise ValueError("CME quote after cutoff")
    except (ValueError, OSError):
        if not primary:
            raise
        if primary["after_cutoff"]:
            raise ValueError("Futu observation after cutoff and no eligible CME Current table")
        if expected and primary["ranges"] != expected:
            raise ValueError("Futu ranges differ from independently verified bins")
        return dict(primary, needs_web_check=True)
    if primary and not primary["after_cutoff"] and primary["meeting"] == cme["meeting"] and primary["ranges"] == cme["ranges"] and all(
            Decimal(primary["probabilities_pct"][k]) == Decimal(v)
            for k,v in cme["probabilities_pct"].items()) and (
            datetime.fromisoformat(cme["quoted"]) <= datetime.fromisoformat(primary["observed"])):
        primary.update(quote_reference=PAGE, reference_quoted=cme["quoted"], policy_range=cme["policy_range"],
                       review="同会议全档与 CME 相符。核实同一报价版本后才可引用原报价时间。")
        return primary
    return dict(cme, fallback_reason="富途缺失、晚于截止或与 CME 完整快照不符，使用 CME 全组",
                missing_vendor_ranges=[k for k in cme["ranges"] if k not in primary["ranges"]]
                if primary and primary["meeting"] == cme["meeting"] else [])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--personal-education", action="store_true", required=True)
    cli.add_argument("--live", action="store_true", help="Futu first, then CME Current for evidence or fallback")
    cli.add_argument("--cme-only", action="store_true", help="only use the official Current view")
    cli.add_argument("--as-of", help="zoned cutoff for live or saved Current table")
    cli.add_argument("--historical-file",type=Path,help="official CME Historical XLS, XLSX or CSV, history only")
    cli.add_argument("--meeting",help="verified meeting date YYYY-MM-DD")
    cli.add_argument("--scale",choices=["percent","fraction"])
    cli.add_argument("--sheet")
    cli.add_argument("--retrieved",type=datetime.fromisoformat)
    cli.add_argument("--current-file", type=Path, help="offline Current visible text or accessibility rows and cells")
    cli.add_argument("--expected-ranges", nargs="+", help="independent ordered list, e.g. 400-425bp 425-450bp")
    args = cli.parse_args()
    try:
        cutoff = datetime.fromisoformat(args.as_of) if args.as_of else None
        if cutoff and cutoff.utcoffset() is None:
            cli.error("--as-of requires a timezone")
        if args.historical_file:
            if __package__:
                from . import fedwatch_history
            else:
                import fedwatch_history
            if args.live or args.cme_only or args.current_file:
                cli.error("Historical must be imported alone")
            if not args.meeting:
                cli.error("Historical requires the meeting date")
            fedwatch_history.verify_meeting(args.historical_file.name,args.meeting)
            with args.historical_file.open("rb") as file:
                result = fedwatch_history.read(file.read(fedwatch_history.LIMIT+1),meeting=args.meeting,
                    ranges=args.expected_ranges,scale=args.scale,retrieved=args.retrieved,cutoff=cutoff,sheet=args.sheet)
            for r in result["rows"]:
                r["source"] = PAGE
            print(json.dumps(result,ensure_ascii=False,indent=2))
            sys.exit(2 if result["needs_web_check"] else 0)
        if args.scale or args.sheet or args.retrieved or args.meeting:
            cli.error("historical options require --historical-file")
        if args.current_file and (args.live or args.cme_only):
            cli.error("--current-file is offline only")
        if args.current_file:
            text, labels = read_current_file(args.current_file, args.expected_ranges)
        elif args.live and not args.cme_only:
            if __package__:
                from .vendor_cli import Client
            else:
                from vendor_cli import Client
            candidate = live(Client(), args.expected_ranges, cutoff)
        elif args.live or args.cme_only:
            text, labels = read_page()
            if args.expected_ranges and labels != args.expected_ranges:
                raise ValueError("rendered labels differ from expected ranges")
        elif args.expected_ranges:
            text, labels = sys.stdin.read(), args.expected_ranges
        else:
            cli.error("stdin requires an independent --expected-ranges list")
        if not args.live or args.cme_only:
            candidate = parse_current(text, labels)
            if cutoff and datetime.fromisoformat(candidate["quoted"]) > cutoff:
                raise ValueError("CME quote after cutoff")
        candidate["processed"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        print(json.dumps(candidate, ensure_ascii=False, indent=2))
    except OSError:
        sys.exit("FedWatch: cannot read Current extract")
    except ValueError as exc:
        sys.exit(f"FedWatch: {exc}. Use the official Current view and --current-file if needed.")
