"""Recompute European spreads from two ordered, dated percentage levels."""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

if __package__:
    from .cn_calculate import unique
    from .policy_tables import number
else:
    from cn_calculate import unique
    from policy_tables import number


BONDS = {"EU-DE10": "BUND10", "EU-IT10": "BTP10", "EU-FR10": "OAT10"}
PAIRS = {
    "EU-CORRIDOR": ("EU-MRO", "EU-DFR"),
    "EU-ESTR-DFR": ("EU-ESTR", "EU-DFR"),
    "EU-ITSPREAD": ("EU-IT10", "EU-DE10"),
    "EU-FRSPREAD": ("EU-FR10", "EU-DE10"),
}
FORMULAS = {code: (list(pair), "%", "bp", 100) for code, pair in PAIRS.items()}


def calculate(metric, left, right):
    """Missing publication times are allowed for provisional source candidates only."""
    pair = PAIRS[metric]
    period = left["period"]
    if (period != right["period"] or date.fromisoformat(period).isoformat() != period
            or (left["metric"], right["metric"]) != pair or left["id"] == right["id"]):
        raise ValueError("expected distinct ordered levels for the same YYYY-MM-DD")
    for row in (left, right):
        if (row["unit"] != "%" or row["series"] != BONDS.get(row["metric"], "RATE")
                or not row["id"] or row.get("role", "input") not in ("current", "input", "history")
                or row.get("source_type") == "derived" or row.get("status") == "missing"):
            raise ValueError("expected raw same-day percentage levels of the designated benchmarks")
    value = (number(left["value"]) - number(right["value"])) * 100
    result = dict(metric=metric, period=period, inputs=[left["id"], right["id"]],
                  source_type="derived", value=format(value, "f"), unit="bp")
    if left.get("released") and right.get("released"):
        stamps = [datetime.fromisoformat(row["released"]) for row in (left, right)]
        if any(not stamp.tzinfo for stamp in stamps):
            raise ValueError("release times must include a UTC offset")
        result["released"] = max(stamps).isoformat()
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("metric", choices=sorted(PAIRS))
    cli.add_argument("file", type=Path, help="JSON array of two inputs, in formula order")
    args = cli.parse_args()
    try:
        a, b = json.loads(args.file.read_text(encoding="utf-8"), parse_float=Decimal, object_pairs_hook=unique)
        out = calculate(args.metric, a, b)
        if not out.get("released"):
            raise ValueError("provide ISO timestamps for both releases")
    except (OSError, ArithmeticError, KeyError, TypeError, ValueError) as exc:
        cli.error(str(exc))
    print(json.dumps(out, ensure_ascii=False))
