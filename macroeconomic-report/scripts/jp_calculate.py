"""Recompute Japanese GDP composition, general-account balance and ETF book changes."""
from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

if __package__:
    from .cn_calculate import unique
    from .policy_tables import number
else:
    from cn_calculate import unique
    from policy_tables import number

SHARES = {"JP-CONS": "CONSUMPTION-SA", "JP-EQUIP": "EQUIPMENT-SA"}
# All input codes belong to the same metric as the result.
FORMULAS = {
    **{m: (item, "GDP-SA") for m, item in SHARES.items()},
    "JP-DEFICIT": ("ADJ-REVENUE", "FISCAL-EXPENSE"),
    "JP-ETF": ("ETF-BOOK", "ETF-BOOK"),
}
OUTPUT = {"JP-CONS": "CONS-SHARE", "JP-EQUIP": "EQUIP-SHARE",
          "JP-DEFICIT": "GA-BALANCE", "JP-ETF": "ETF-BOOK-DECREASE"}
UNITS = {"JP-CONS": "十亿日元", "JP-EQUIP": "十亿日元", "JP-DEFICIT": "万亿日元", "JP-ETF": "千日元"}


def previous(period):
    return (date.fromisoformat(period + "-01") - timedelta(days=1)).isoformat()[:7]


def share(a, b):
    """One rounding rule for release-backed results and separate API checks."""
    if not 0 < a <= b:
        raise ValueError("invalid quarterly nominal amounts")
    return (a * 100 / b).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate(metric, rows):
    expected = FORMULAS[metric]
    if len(rows) != len(expected) or tuple(r["series"] for r in rows) != expected:
        raise ValueError("wrong component order or series")
    ids = [r["id"] for r in rows]
    if not all(ids) or len(set(ids)) != len(ids) or any(
        r["metric"] != metric or r["unit"] != UNITS[metric] or r.get("role", "input") != "input"
        or r.get("status") == "missing" or r.get("source_type") == "derived" for r in rows
    ):
        raise ValueError("need distinct, raw, correctly scaled input rows")
    a, b = [number(r["value"]) for r in rows]
    stamps = [datetime.fromisoformat(r["released"]) for r in rows]
    if any(t.tzinfo is None for t in stamps):
        raise ValueError("release times must be zoned")
    first, period = [r["period"] for r in rows]
    out = dict(metric=metric, series=OUTPUT[metric], period=period, source_type="derived",
               inputs=ids, released=max(stamps).isoformat(), unit=UNITS[metric])
    if metric == "JP-ETF":
        if not re.fullmatch(r"\d{4}-\d\d", period) or previous(period) != first or stamps[0] >= stamps[1]:
            raise ValueError("need consecutive ordered month-end balances")
        if any(v < 0 or v != v.to_integral_value() for v in (a, b)):
            raise ValueError("expected non-negative book balances in thousand yen")
        out["role"] = "input"
        value = a - b
    else:
        vintage = rows[0].get("vintage")
        if first != period or not vintage or rows[1].get("vintage") != vintage or stamps[0] != stamps[1]:
            raise ValueError("same period and published vintage required")
        out["vintage"] = vintage
        if metric in SHARES:
            if not re.fullmatch(r"\d{4}Q[1-4]", period):
                raise ValueError("invalid quarterly nominal amounts")
            value = share(a, b)
            out["unit"] = "%"
        else:
            if not re.fullmatch(r"FY\d{4}", period) or min(a, b) <= 0:
                raise ValueError("expected adjusted Japanese fiscal-year totals")
            value = a - b  # interest included, negative means deficit
    return dict(out, value=format(value, "f"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metric", choices=FORMULAS)
    parser.add_argument("file", type=Path, help="JSON array of ordered input rows")
    args = parser.parse_args()
    try:
        data = json.loads(args.file.read_text(encoding="utf-8"), parse_float=Decimal, object_pairs_hook=unique)
        print(json.dumps(calculate(args.metric, data), ensure_ascii=False))
    except (OSError, ValueError, ArithmeticError, KeyError, TypeError, IndexError) as exc:
        parser.error(str(exc))
