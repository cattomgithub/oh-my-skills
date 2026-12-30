"""Trace public tariff documents without interpreting schedules or following annex links."""
from __future__ import annotations

import html
import re
from datetime import date, datetime
from urllib.parse import urljoin
from zoneinfo import ZoneInfo


ZONES = {"US": "America/New_York", "EU": "Europe/Brussels", "CN": "Asia/Shanghai"}
EU_LEGAL = (r"https://eur-lex\.europa\.eu/(?:legal-content/[A-Z]{2}/TXT/(?:PDF/)?"
            r"\?uri=(?:OJ|CELEX):[A-Za-z0-9._-]+|eli/[A-Za-z0-9._/-]+)")
FILES = {
    "CN": r"https://gss\.mof\.gov\.cn/gzdt/zhengcefabu/\d{6}/[A-Za-z0-9_-]+\.(?:pdf|xlsx?)",
    "US": r"https://(?:www\.whitehouse\.gov/wp-content/uploads/|(?:www\.)?ustr\.gov/sites/default/files/)"
          r"[A-Za-z0-9_./()%~-]+\.(?:pdf|xlsx?)",
    "EU": EU_LEGAL + r"|https://policy\.trade\.ec\.europa\.eu/document/download/[a-f0-9-]+_en",
}


def attachment_ok(country, url):
    return bool(".." not in url and not re.search(r"%(?!20)", url) and
                re.fullmatch(FILES[country], url, re.I))


def publication(country, value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not stamp.tzinfo or not re.fullmatch(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:?\d\d)", value):
        raise ValueError("tariff release needs a time zone")
    return stamp.astimezone(ZoneInfo(ZONES[country]))


def bind_extract(rows, original):
    """Check a reviewed extract against the original announcement, never its signature date."""
    attachments = {entry["source"] for entry in original["attachments"]}
    for row in rows:
        if row.get("attachment") and row["attachment"] not in attachments:
            raise ValueError("attachment not linked from the supplied announcement")
        if original.get("announced") and row["announced"] != original["announced"]:
            raise ValueError("announcement date disagrees with the original")
        if original.get("released"):
            if row.get("released") and row["released"] != original["released"]:
                raise ValueError("announcement time disagrees with the original")
            row["released"] = original["released"]
        if original.get("effective") and row["effective"] != original["effective"]:
            raise ValueError("effective date disagrees with the original")


def notice(raw, country, url, title, cutoff):
    """Return only checkable leads. Unknown time or applicability requires review."""
    result = dict(source=url, title=title, economy=country, attachments=[])
    if not raw or raw.startswith((b"%PDF", b"economy,", b"\xef\xbb\xbfeconomy,")):
        return result
    text = raw.decode("utf-8-sig", errors="replace")
    if country == "CN":
        heading = re.search(r'<meta name="ArticleTitle" content="([^"]+)"', text, re.I)
        if heading:
            result["title"] = html.unescape(heading[1])[:175]
        stamp = re.search(r'<meta name="PubDate" content="(20\d\d-\d\d-\d\d \d\d:\d\d:\d\d)"', text, re.I)
    elif country == "US":
        stamp = re.search(r'<meta property="article:published_time" content="([^"]+)"', text, re.I)
    else:
        stamp = re.search(r'"datePublished"\s*:\s*"([^"]+)"', text)
    if stamp:
        try:
            released = publication(country, stamp[1] + ("+08:00" if country == "CN" else ""))
        except (ValueError, OverflowError):
            pass
        else:
            if released > cutoff:
                return None
            result.update(released=released.isoformat(), announced=released.date().isoformat())
    text = re.sub(r"<!--.*?-->|<(script|style)\b[^>]*>.*?</\1>", "", text, flags=re.I | re.S)
    if country == "CN":
        starts = re.findall(r"自(20\d\d)年(\d+)月(\d+)日(?:\d+时(?:\d+分)?)?起", text)
        if len(starts) == 1:
            try:
                day = date(*map(int, starts[0]))
                result.update(effective=day.isoformat(), effective_after_cutoff_day=(
                    day > cutoff.astimezone(ZoneInfo(ZONES[country])).date()))
            except ValueError:
                pass
    seen = set()
    for item in re.finditer(r"""<a\b[^>]*?\shref\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""", text, re.I | re.S):
        try:
            href = urljoin(url, html.unescape(item[1]))
        except ValueError:
            continue
        if attachment_ok(country, href) and href not in seen:
            name = " ".join(html.unescape(re.sub(r"<[^>]+>", "", item[2])).split())
            result["attachments"].append(dict(source=href, title=name[:175]))
            seen.add(href)
    return result
