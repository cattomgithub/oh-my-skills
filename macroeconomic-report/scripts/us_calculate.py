"""Compute US report candidates from normalized JSON on stdin, without fetching data."""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

if __package__:
    from .policy_math import dots, realized
    from .policy_rules import PRICES, SPREADS, YIELDS
else:
    from policy_math import dots, realized
    from policy_rules import PRICES, SPREADS, YIELDS


COMPONENTS = ["TOTAL", "AUTO", "GAS", "BUILDING", "FOOD"]
PAIRS = {k: v for k, v in SPREADS.items() if k.startswith("US-")}
PAIRS.update({"XA-SLOPE": ("XA-US10", "XA-US2"), "XA-SPREAD": ("XA-US10", "XA-JP10")})


def num(x):
    n = Decimal(str(x))
    if not n.is_finite():
        raise ValueError("expected a finite number")
    return n


def pct(current, previous):
    if previous <= 0:
        raise ValueError("previous level must be positive")
    return ((current - previous) * 100 / previous).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def control(amounts):
    if len(amounts) != 5 or min(amounts) < 0:
        raise ValueError("need five nonnegative retail amounts")
    result = amounts[0] - sum(amounts[1:])
    if result <= 0:
        raise ValueError("retail control levels must be positive")
    return result


def net(day, assets, tga, reverse, unit):
    if date.fromisoformat(day).weekday() != 2:
        raise ValueError("net liquidity must use Wednesday levels")
    if unit not in ("百万美元", "十亿美元"):
        raise ValueError("unknown RRP unit")
    return assets - tga - reverse * (1000 if unit == "十亿美元" else 1)


def auctions(rows):
    """Group public allotments by settlement month, security and original tenor."""
    seen, totals = {}, defaultdict(Decimal)
    for row in rows:
        day = date.fromisoformat(row["settlement"])
        sale = date.fromisoformat(row["auction"])
        key = sale, row["cusip"].strip().upper()
        group = day.isoformat()[:7], row["type"], row["term"].strip()
        if (sale > day or not re.fullmatch(r"[A-Z0-9]{9}", key[1]) or not group[2]
                or group[1] not in {"Bills", "Notes", "Bonds", "TIPS", "FRN"}):
            raise ValueError("invalid auction identity, settlement, type or tenor")
        # Never subtract SOMA a second time from an already public-only result.
        if "public_usd" in row and not ({"total_usd", "soma_usd"} & row.keys()):
            amount = num(row["public_usd"])
        elif "public_usd" not in row:
            total, soma = num(row["total_usd"]), num(row["soma_usd"])
            if soma < 0:
                raise ValueError("negative SOMA")
            amount = total - soma
        else:
            raise ValueError("ambiguous gross and public allotments")
        if amount < 0:
            raise ValueError("negative public allotment")
        entry = day, group, amount
        if key in seen:
            if seen[key] != entry:
                raise ValueError("conflicting duplicate auction")
            continue
        seen[key] = entry
        totals[group] += amount
    if not seen:
        raise ValueError("no auctions supplied")
    return [dict(period=m, type=k, term=t, public_usd=v) for (m, k, t), v in sorted(totals.items())]


def calculate(r):
    metric = r["metric"]
    def get(key):
        return num(r[key])

    def result(value, unit):
        return dict(value=value, unit=unit)

    if metric == "US-RETAIL":
        current = date.fromisoformat(r["period"] + "-01")
        prior = (current - timedelta(days=1)).isoformat()[:7]
        if not r["vintage"].strip():
            raise ValueError("specify the common release")
        a, b = [control([num(r[m][key]) for key in COMPONENTS]) for m in (r["period"], prior)]
        return dict(current_million=a, previous_million=b, **result(pct(a, b), "%"))
    if metric == "US-NET":
        return result(net(r["period"], get("WALCL"), get("WDTGAL"), get("RRPONTSYD"), r["rrp_unit"]), "百万美元")
    if metric in PAIRS:
        date.fromisoformat(r["period"])
        a, b = PAIRS[metric]
        return result((get(a) - get(b)) * 100, "bp")
    if metric == "US-DOTS":
        counts = {num(k): num(v) for k, v in r["counts"].items()}
        if len(counts) != len(r["counts"]):
            raise ValueError("duplicate rate bin")
        stats = dots(counts)
        if "previous_counts" in r:
            prior = calculate(dict(metric=metric, counts=r["previous_counts"]))
            stats["REVISION"] = (stats["P50"] - prior["P50"]) * 100
        return stats
    if metric == "US-ISSUE":
        return {"gross_supply": auctions(r["auctions"])}
    if metric in {"US-SOFR-DISP", "US-EFFR-DISP"}:
        rates = [get(k) for k in ("P01", "P25", "P75", "P99")]
        if rates != sorted(rates):
            raise ValueError("inverted funding percentiles")
        return dict(IQR=(rates[2]-rates[1])*100, TAIL=(rates[3]-rates[0])*100, unit="bp")
    if metric == "US-SME-GAP":
        return result((get("Dealer") - get("Participant")) * 100, "bp")
    if metric == "XA-RVOL":
        series = r["series"]
        if series not in YIELDS | PRICES or r["calendar"] != "complete":
            raise ValueError("verify underlying and full trading calendar")
        rates = series in YIELDS
        return result(realized(r["days"], [num(x) for x in r["values"]], int(r["window"]), rates),
                      "bp/日" if rates else "%/日")
    if metric == "XA-USDJPY":
        if min(get("EURJPY"), get("EURUSD")) <= 0:
            raise ValueError("FX rates must be positive")
        return result(get("EURJPY") / get("EURUSD"), "日元/美元")
    if metric in {"XA-IGOAS", "XA-HYOAS"}:
        if r["unit"] not in {"bp", "%"}:
            raise ValueError("unknown OAS unit")
        return result(get("value") * (100 if r["unit"] == "%" else 1), "bp")
    if metric in {"US-REV1", "US-REV2", "US-PRIVATE", "US-NFP", "US-GDPNOW", "US-SEP-GDP", "US-SEP-PCE"}:
        return result(get("current") - get("previous"), "百分点" if r["unit"] == "%" else r["unit"])
    if metric in {"US-CPI", "US-CORECPI", "US-PPI", "US-HPI", "US-AHE", "US-M2", "US-REALPCE",
                  "US-PCE", "US-COREPCE", "US-IP", "US-DURABLE", "US-ECI"}:
        return result(pct(get("current"), get("previous")), "%")
    if metric == "surprise":
        return result(get("first") - get("consensus"), "百分点" if r["unit"] == "%" else r["unit"])
    raise ValueError(f"unknown calculation {metric}")


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


if __name__ == "__main__":
    try:
        record = json.load(sys.stdin, parse_float=Decimal, object_pairs_hook=unique)
        output = calculate(record)
        print(json.dumps(dict(metric=record["metric"], candidate_only=True, result=output),
                         default=str, ensure_ascii=False, allow_nan=False))
    except (ArithmeticError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as error:
        sys.exit(f"Cannot calculate: {error}")
