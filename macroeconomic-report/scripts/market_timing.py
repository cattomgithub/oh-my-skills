"""Availability evidence and current-vs-history rules shared by collectors and the ledger."""

from __future__ import annotations

from datetime import time, timedelta
from zoneinfo import ZoneInfo

KINDS = {"release": "instant", "observed": "upper", "day": "day"}
JGB = {"XA-JP10", "JP-JGB10", "JP-JGB30"}
SPREADS = {
    "XA-SPREAD": ("XA-US10", "XA-JP10"),
    "XA-SLOPE": ("XA-US10", "XA-US2"),
    "EU-FRSPREAD": ("EU-FR10", "EU-DE10"),
    "EU-ITSPREAD": ("EU-IT10", "EU-DE10"),
}
TOKYO = ZoneInfo("Asia/Tokyo")


def market(metric):
    return metric.startswith("XA-") or metric in SPREADS or metric in JGB | {"EU-DE10", "EU-IT10", "EU-FR10"}


def classification(released, kind=None):
    """Date-only upper bounds are expressed in the evidence's local offset."""
    at_end = released.time() == time(23, 59, 59)
    if not kind:
        return "day" if at_end else "release"
    if kind not in KINDS or at_end != (kind == "day"):
        raise ValueError("expected release, observed or a local 23:59:59 day bound, never a schedule")
    return kind


def derived_kind(rows, parse):
    latest = max(parse(r["released"]) for r in rows)
    kinds = [
        r.get("time_kind") or classification(parse(r["released"]))
        for r in rows
        if parse(r["released"]) == latest
    ]
    return max(kinds, key=("release", "observed", "day").index)


def jgb_due(cutoff, calendar=None):
    """Use completed Tokyo publication days only. The 09:30 floor is not a publication receipt."""
    local = cutoff.astimezone(TOKYO)
    marks = calendar or {}

    def prior(d):
        for _ in range(370):
            d -= timedelta(days=1)
            if (
                d.weekday() < 5
                and d.strftime("%m%d") not in {"1231", "0101", "0102", "0103"}
                and (marks.get(str(d), {}).get("state") != "closed")
            ):
                return d
        raise ValueError("incomplete JGB calendar")

    return str(prior(prior(local.date())))


def required(metric, cutoff, calendar=None):
    """Do not treat unknown holidays as proof of a missing release. Review calendar exceptions."""
    marks = calendar or {}
    due = max((p for p, v in marks.items() if v["state"] == "due"), default=None)
    if metric in JGB:
        due = max(due or "", jgb_due(cutoff, marks))
    return due


def validate(kind, source, released, quote, exact, public):
    if not kind and not source:
        return
    if not kind or not released or not source or not public(source):
        raise ValueError("need a public time-source and time-kind")
    classification(released, kind)
    if exact == "true" and kind != "release":
        raise ValueError("an upper bound cannot prove exact publication")
    if quote and quote > released:
        raise ValueError("availability predates quote")


def preferred(candidates):
    """One rule for reviewed CSVs and independent replays of the same observation."""
    # Each item is (zoned timestamp, kind, evidence URL).
    releases = {stamp for stamp, kind, _ in candidates if kind == "release"}
    if len(releases) > 1 or releases and next(iter(releases)) > min(t[0] for t in candidates):
        raise ValueError("conflicting release or earlier observation")
    return min(candidates, key=lambda t: (t[0], ("release", "observed", "day").index(t[1]), t[2]))
