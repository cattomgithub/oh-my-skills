"""Unit-aware statistics shared by the public data reader and the HTML audit."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from statistics import stdev


def dots(counts):
    """Unweighted participants. Compute percentiles using linear interpolation."""
    values = []
    for rate, count in sorted(counts.items()):
        if not (count == int(count) and 0 <= count <= 100):
            raise ValueError("invalid SEP participant count")
        values.extend([rate] * int(count))
    if not values:
        raise ValueError("no SEP participants for horizon")

    def quartile(q):
        index, rem = divmod((len(values) - 1) * q, 4)
        return (values[index] if rem == 0 else
                values[index] + (values[index + 1] - values[index]) * rem / 4)

    return {"N": len(values), "MIN": values[0], "MAX": values[-1],
            "P25": quartile(1), "P50": quartile(2), "P75": quartile(3),
            "IQR": (quartile(3) - quartile(1)) * 100}


def realized(days, values, window, yields):
    """Sample standard deviation of daily changes, without annualization."""
    if window not in (20, 60, 120, 252) or len(days) != window + 1 or len(values) != len(days):
        raise ValueError("realized volatility needs N+1 sessions")
    dates = [date.fromisoformat(d) for d in days]
    if dates != sorted(set(dates)) or any(d.weekday() > 4 for d in dates):
        raise ValueError("expected distinct consecutive market sessions in date order")
    if not yields and min(values) <= 0:
        raise ValueError("log returns require positive prices")
    changes = [(b - a) * 100 if yields else (b / a).ln() * 100
               for a, b in zip(values, values[1:])]
    return stdev(changes).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
