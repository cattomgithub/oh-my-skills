"""Session bounds for public index panels. They do not attest publication times."""
from datetime import timedelta
from zoneinfo import ZoneInfo

# Weekday closures and short sessions. See global-research.md for annual notices.
CLOSED = {
    "XA-HSI": {
        2025: "0101 0129 0130 0131 0404 0418 0421 0501 0505 0701 1001 1007 1029 1225 1226",
        2026: "0101 0217 0218 0219 0403 0406 0407 0501 0525 0619 0701 1001 1019 1225",
        2027: "0101 0208 0209 0326 0329 0405 0513 0609 0701 0916 1001 1008 1227",
    },
    "XA-CSI300": {
        2026: "0101 0102 0216 0217 0218 0219 0220 0223 0406 0501 0504 0505 0619 0925 1001 1002 1005 1006 1007",
        2027: "0101 0205 0208 0209 0210 0211 0212 0405 0503 0504 0505 0609 0915 1001 1004 1005 1006 1007",
    },
}
SHORT = {2025: "0128 1224 1231", 2026: "0216 1224 1231", 2027: "0205 1224 1231"}


def session(metric, day, calendar=None):
    if day.weekday() >= 5:
        return "CLOSED"
    if calendar and min(calendar) <= day <= max(calendar):
        return calendar.get(day, "CLOSED")
    code = day.strftime("%m%d")
    if code in CLOSED[metric].get(day.year, "").split():
        return "CLOSED"
    if metric == "XA-HSI" and code in SHORT.get(day.year, "").split():
        return "MORNING"
    return "WHOLE" if day.year in CLOSED[metric] else "UNKNOWN"


def floor(metric, day, calendar=None):
    if metric == "XA-CSI300":
        return "15:00"
    return "12:08" if session(metric, day, calendar) == "MORNING" else "16:08"


def expected(metric, cutoff, calendar=None):
    """Return the last closed session, never infer a holiday from absent price data."""
    local = cutoff.astimezone(ZoneInfo("Asia/Hong_Kong" if metric == "XA-HSI" else "Asia/Shanghai"))
    day = local.date()
    if local.strftime("%H:%M") < floor(metric, day, calendar):
        day -= timedelta(days=1)
    for _ in range(31):
        if session(metric, day, calendar) != "CLOSED":
            return day
        day -= timedelta(days=1)
    raise ValueError("missing trading calendar")
