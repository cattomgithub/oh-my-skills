"""Current Japanese API snapshots and comparisons with dated original releases.

API results are separately addressable candidates. In particular neither a
table update nor a Dashboard retrieval date proves a historical release time.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from http.client import HTTPException

if __package__:
    from . import jp_api, jp_calculate as calc, jp_dashboard, jp_estat, jp_expansion, jp_rules as rules, jp_tables
else:
    import jp_api
    import jp_calculate as calc
    import jp_dashboard
    import jp_estat
    import jp_expansion
    import jp_rules as rules
    import jp_tables

TRADE = {"JP-TRADE", "JP-EXPORT", "JP-IMPORT"}
ESTAT = set().union(*jp_estat.FIELDS.values()) | TRADE | jp_expansion.METRICS
AVAILABLE = ESTAT | jp_dashboard.SPEC.keys()


def catalog():
    result = {}
    for m in sorted(AVAILABLE):
        tables = [sid for sid, metrics in rules.ESTAT_TABLES.items() if m in metrics]
        if m in TRADE:
            tables = ["00350300 (annual search)"]
        result[m] = dict(tables=tables, dashboard=jp_dashboard.SPEC[m].code if m in jp_dashboard.SPEC else None,
                         supplement=m in rules.SUPPLEMENTS, research=rules.CONTEXT.get(m, ""),
                         public_files=rules.jp_public.DIRECTORIES.get(m),
                         check_only=m in TRADE | {"JP-IP", "GL-MONEY"})
    return result


def _shares(rows, issue):
    groups = defaultdict(dict)
    for r in rows:
        if r["metric"] in calc.SHARES:
            key = (r["metric"], r["period"], r["statsDataId"], r["updated"], r["base_year"])
            groups[key][r["series"]] = r
    for (metric, period, sid, updated, base), group in groups.items():
        try:
            a, b = (group[k] for k in calc.FORMULAS[metric])
            value = calc.share(Decimal(a["value"]), Decimal(b["value"]))
        except (ValueError, KeyError, ArithmeticError):
            issue(metric + "/" + period, "同版名义季调分量不足，未计算占比")
            continue
        yield dict(metric=metric, series=calc.OUTPUT[metric], period=period, value=format(value, "f"),
                   unit="%", role="history", status="candidate", source_type="derived", provider="estat",
                   statsDataId=sid, updated=updated, open_date=a.get("open_date"), base_year=base,
                   retrieved=max(a["retrieved"], b["retrieved"]),
                   inputs=[a["id"], b["id"]], formula="100 * numerator / GDP-SA", source=a["source"])


def _key(row):
    return row["metric"], row["series"], row["period"]


def check_tables(report, reader):
    """Bind a public table timestamp to its ID. It is never a first-release timestamp."""
    tables = defaultdict(list)
    for row in report["rows"] + report["supplements"]:
        if row["provider"] == "estat":
            tables[row["statsDataId"]].append(row)
    for sid, rows in tables.items():
        url = rules.ESTAT_BASE + sid
        try:
            text = jp_tables.page(reader.get(url))
            match = re.search(r"公開年月日時分\s+(\d{4}-\d\d-\d\d \d\d:\d\d)\s+統計表表示\s*ID\s+(\d+)", text)
            if not match or match[2] != sid:
                raise ValueError("table ID or publication time missing")
            opened = datetime.fromisoformat(match[1]).replace(tzinfo=rules.JST)
            if any(r.get("open_date") != opened.date().isoformat() for r in rows):
                raise ValueError("inconsistent publication dates")
        except (ValueError, OSError, HTTPException):
            report["issues"]["table/" + sid] = "未能绑定统计表公开时刻，请复核表号与版本"
            continue
        for row in rows:
            row["table_opened"] = opened.isoformat()
            if opened > reader.args.as_of:
                report["issues"]["table/" + sid] = "统计表尚未在截止时刻开放，禁用该版"
                row["snapshot_only"] = True
            elif row["updated"] == row["open_date"] and not row["snapshot_only"]:
                # Marks availability of this whole file, including any revised
                # history, without substituting it for an initial announcement.
                row["edition_available"] = opened.isoformat()


def _compare(a, b):
    """A source's newer vintage must not invalidate its own earlier publication."""
    if a.get("vintage") and b.get("vintage") and a["vintage"] != b["vintage"]:
        return "different_vintage"
    if a["unit"] != b["unit"]:
        return "unit_mismatch"
    if a.get("base_year") and b.get("base_year") and a["base_year"] != b["base_year"]:
        return "different_base"
    x, y = Decimal(a["value"]), Decimal(b["value"])
    if x == y:
        return "match"
    # BOJ money stock releases report trillions to one decimal place.
    if a["series"] == "JP-M2" and x.quantize(Decimal("1E2"), ROUND_HALF_UP) == y:
        return "rounded_match"
    if a["metric"] == "JP-IP":
        return "check_unrounded_levels"
    return "conflict"


def compare(report, originals):
    by_key = defaultdict(list)
    for r in originals:
        if r.get("released"):
            by_key[_key(r)].append(r)
    peers = {}
    issues = report["issues"]
    candidates = report["rows"] + report["supplements"]
    for row in candidates:
        key = _key(row)
        releases = by_key[key]
        # The same quarter can have both first and second estimates. Select
        # the latest available version independently of which value agrees.
        other = max(releases, key=lambda r: datetime.fromisoformat(r["released"]), default=None)
        if other is None:
            other = peers.get(key)
        peers[key] = row
        if not other:
            continue
        result = _compare(row, other)
        if row["snapshot_only"] and "released" in other:
            result = "later_snapshot"
        report["checks"].append(dict(metric=key[0], series=key[1], period=key[2],
                                     api=row["id"], against=other["id"], result=result))
        if result in {"conflict", "unit_mismatch", "different_base", "check_unrounded_levels"}:
            issues["compare/" + "/".join(key)] = "数值或口径不一致，请核实原件、版本和精度。禁止自动覆盖"
            row["requires_review"] = other["requires_review"] = True
        if result in {"match", "rounded_match"} and releases:
            row["original_id"] = other["id"]
            other.setdefault("api_checks", []).append(row["id"])
    # Flag lag in either direction. Do not assume a universal release delay.
    def endpoints(rows):
        last = {}
        for r in rows:
            k = _key(r)[:2]
            last[k] = max(last.get(k, ""), r["period"])
        return last
    latest = endpoints(originals)
    for provider in ("estat", "dashboard"):
        api = endpoints(r for r in candidates if r["provider"] == provider and not r["snapshot_only"])
        for key in sorted(latest.keys() & api.keys()):
            if api[key] != latest[key]:
                issues["latest/" + provider + "/" + "/".join(key)] = (
                    f"API 末期 {api[key]}，原件末期 {latest[key]}，核对后续发布与滞后")
    return report


def availability(report, originals, supplements):
    """Report retrieval separately from evidence that is usable by the cutoff."""
    api_rows = report["rows"] + report["supplements"] if report else []
    dated = [r for r in originals if r.get("released") and not r.get("requires_review")]
    raw_keys = {_key(r) for r in originals}
    eligible = [r for r in api_rows if r.get("edition_available") and not r.get("snapshot_only")
                and not r.get("requires_review") and not r.get("check_only") and r["source_type"] == "public"]
    if report is not None:
        # Tokyo flash/final, GDP vintage and other first releases still require
        # an original publication. Only use an identified table edition here.
        report["fallback_ids"] = [r["id"] for r in eligible if _key(r) not in raw_keys
                                  and r["metric"] in {"JP-HHSPEND", "JP-CORE", "JP-CORECORE"}]
    missing = []
    for m in supplements:
        main = rules.SUPPLEMENTS[m][0]
        def latest(rows):
            return max((r["period"] for r in rows if r["metric"] == m and r["series"] == main), default="")
        period = latest(dated + eligible)
        if not period or period < latest(originals + api_rows):
            missing.append(m)
    return sorted(missing)


def collect(args, client=None):
    requested = (set(args.metrics) | set(args.supplements)) & AVAILABLE
    client = client or jp_api.Client(args.purpose)
    candidates = []
    if requested & ESTAT and client.ready():
        candidates += jp_estat.collect(client, requested, args.periods, args.as_of)
        candidates += jp_expansion.collect(client, requested, args.periods, args.as_of)
    elif requested & ESTAT and client.personal:
        client.issue("estat/keychain", "无法读取本机 e-Stat 钥匙串项目，保留公开接口及发布原件")
    candidates += jp_dashboard.collect(client, requested, args.periods, args.as_of)
    now = datetime.now(timezone.utc)
    historical = args.as_of.astimezone(rules.JST).date() < now.astimezone(rules.JST).date()
    if historical and candidates:
        client.issue("snapshot", "历史截止。当前接口快照仅供定位，不据此补写当时已知值")
    rows, supplements, details = [], [], []
    for n, r in enumerate(candidates, 1):
        dashboard = "indicator" in r
        r.update(id=f"JA{n}", provider="dashboard" if dashboard else "estat",
                 snapshot_only=historical, needs_release_check=True)
        r.setdefault("source_type", "public")
        if r["source_type"] != "derived":
            r["access"] = "free-anonymous" if dashboard else "personal-authorized"
        sid = r.get("statsDataId") or r["source"].rsplit("=", 1)[-1]
        evidence = [k for k in client.evidence if k == r["source"] or
                    (not dashboard and "statsDataId=" + sid + "&" in k + "&")]
        r["retrieved"] = max((client.evidence[k]["retrieved"] for k in evidence),
                             default=now.isoformat(timespec="seconds"))
        if r["role"] == "detail":
            details.append(r)
        elif r["metric"] in rules.SUPPLEMENTS:
            r.update(role="history", supplement=True)
            supplements.append(r)
        else:
            rows.append(r)
    for n, r in enumerate(list(_shares(rows, client.issue)), len(candidates) + 1):
        r.update(id=f"JA{n}", snapshot_only=historical, needs_release_check=True)
        rows.append(r)
    series = {k: v[0] for k, v in (rules.SPEC | rules.SUPPLEMENTS).items()}
    series["GL-MONEY"] = "JP-M2"
    present = {r["metric"] for r in rows + supplements if r["series"] == series[r["metric"]]}
    missing = sorted(requested - TRADE - present)
    if requested & TRADE and not details and args.api_only:
        client.issue("estat/trade", "未采得贸易明细，仅海关月报可作总额依据")
    return dict(candidate_only=True, as_of=args.as_of.isoformat(), keychain_status=client.keychain_status,
                requested=sorted(requested), rows=rows, supplements=supplements, trade_details=details,
                checks=[], issues=client.issues, evidence=client.evidence, missing=missing,
                snapshot_only=historical, needs_release_check=True)
