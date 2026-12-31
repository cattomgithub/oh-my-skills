"""Strict readers for public global indicators. No network or inferred publication times."""
from __future__ import annotations

import calendar
import html
import io
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

if __package__:
    from . import gl_tariffs, global_rules
    from .policy_tables import Tables, csv_rows
else:
    import gl_tariffs
    import global_rules
    from policy_tables import Tables, csv_rows


def clean(text):
    text = re.sub(r"<!--.*?-->|<(script|style)\b[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text)).split())


def document(raw):
    """Accept a public HTML page, UTF-8 text extract or the first pages of the original PDF."""
    if raw.startswith(b"%PDF"):
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(raw))
            if reader.is_encrypted or not 1 <= len(reader.pages) <= 100:
                raise ValueError("invalid statistical release")
            text = "\n".join(reader.pages[i].extract_text() for i in range(min(5, len(reader.pages))))
        except Exception as exc:
            raise ValueError("review the public PDF and supply its UTF-8 text") from exc
    else:
        text = raw.decode("utf-8-sig")
    return clean(text).replace("–", "-").replace("−", "-").replace("—", "-")


def obs(metric, period, series, value, unit="%", **extra):
    if not re.fullmatch(r"-?\d{1,7}(\.\d{1,8})?", str(value)):
        raise ValueError("invalid numeric observation")
    if unit == "点" and Decimal(value) <= 0:
        raise ValueError("invalid index level")
    return dict(metric=metric, period=period, series=series, unit=unit, value=str(value), **extra)


def index(metric, period, value, **extra):
    if metric != "GL-PMI":
        date.fromisoformat(period)
    return obs(metric, period, global_rules.GL_SERIES[metric], value, "点", **extra)


def bdi(raw, history=False):
    """Only the composite BDI. Neither route relies on a site update date as a quote date."""
    if history:
        text = document(raw)
        if not re.search(r"\bBaltic Dry Index\b", text, re.I):
            raise ValueError("not a Baltic Dry Index page")
        table, = [t for t in Tables(raw).tables if t and t[0][:5] == ["Date", "Price", "Open", "High", "Low"]]
        for row in table[1:]:
            if len(row) != len(table[0]) or not re.fullmatch(r"\d{1,3}(?:,\d{3})*|\d+", row[1].removesuffix(".00")):
                raise ValueError("invalid BDI closing price")
            day = datetime.strptime(row[0], "%b %d, %Y").date()
            yield index("GL-BDI", day.isoformat(), row[1].replace(",", "").removesuffix(".00"),
                        secondary_publisher="Investing.com")
    else:
        for y, m, d, v in re.findall(r"(20\d\d)年(\d{1,2})月(\d{1,2})日(?:（[^）]{1,6}）)?\s*"
                                  r"Baltic Dry Index\s+BDI\s+(\d+)\s*\(", document(raw)):
            yield index("GL-BDI", date(int(y), int(m), int(d)).isoformat(), v,
                        secondary_publisher="市況研究社（Shikyo-Kenkyusha）")


def scfi(raw, *, snapshot=False):
    # Single-issue site: dates are in the header and the actual composite is below.
    # A reviewed, same-source export may include more weeks than the visible pair.
    if not snapshot and raw.startswith((b"date,SCFI", b"\xef\xbb\xbfdate,SCFI")):
        for r in csv_rows(raw):
            if list(r) != ["date", "SCFI"] or date.fromisoformat(r["date"]).isoformat() != r["date"]:
                raise ValueError("expected date,SCFI from SSE composite history")
            yield index("GL-SCFI", r["date"], r["SCFI"], reviewed_extract=True)
        return
    if not re.search(r"上海出口集装箱运价指数\s*(?:SHANGHAI CONTAINERIZED FREIGHT INDEX\s*)?航线 单位 权重",
                     document(raw), re.I):
        raise ValueError("wrong shipping benchmark")
    table, = [t for t in Tables(raw).tables if t and t[0][:3] == ["航线", "单位", "权重"]]
    header = table[0]
    row, = [r for r in table if r and r[0] in ("综合指数 Comprehensive Index", "综合指数")]
    if len(header) != 6 or len(row) != 6 or any(row[1:3]) or "涨跌" not in header[5]:
        raise ValueError("incomplete SCFI composite table")
    days = []
    for i, label in enumerate(("上期", "本期"), 3):
        m = re.fullmatch(label+r"\s*(20\d\d-\d\d-\d\d)", header[i])
        if not m:
            raise ValueError("undated SCFI observation")
        days.append(m[1])
    if (any(date.fromisoformat(day).isoformat() != day for day in days) or days[0] >= days[1]
            or Decimal(row[4])-Decimal(row[3]) != Decimal(row[5])):
        raise ValueError("inconsistent SCFI dates or change")
    for i, when in enumerate(days, 3):
        yield index("GL-SCFI", when, row[i])


def pmi(raw):
    """The monthly headline may be embedded in prose, next to the prior reading."""
    text = document(raw).replace("®","").replace("™","")[:7000]
    sponsor = r"\bJ\.?\s*P\.?\s*Morgan Global "
    head = sponsor + r"Manufacturing PMI\b"
    embargoes = set(re.findall(r"Embargoed until [^()]{1,48}\(\s*(\d{4}) UTC\s*\)\s*(\d{1,2} \w+ 20\d\d)", text, re.I))
    title = re.search(sponsor + r"(Manufacturing|Composite|Services) PMI\b", text, re.I)
    if len(embargoes) != 1 or not title or title[1].lower() != "manufacturing" or "S&P Global" not in text:
        raise ValueError("need the J.P.Morgan global manufacturing release and embargo")
    clock, day = embargoes.pop()
    release = datetime.strptime(f"{day} {clock} +0000", "%d %B %Y %H%M %z")
    survey = release.date().replace(day=1) - timedelta(days=1)
    month = survey.strftime("%B")
    # The first-page chart heading contains the survey year even when the
    # headline itself names only a month. Do not accept a mismatched edition.
    heading = re.search(r"\b([A-Za-z]+ 20\d\d) Index, sa, >50 = improvement", text[:1500], re.I)
    if heading and heading[1].lower() != survey.strftime("%B %Y").lower():
        raise ValueError("PMI survey heading disagrees with the embargo")
    # Some PDF text layers put the highlights before the embargo. Require agreement
    # with the named manufacturing headline when both are readable.
    hits = set(re.findall(r"\bGlobal Manufacturing PMI at (\d{1,3}\.\d) in "+month+r"\b", text, re.I))
    for m in re.finditer(head, text, re.I):
        tail = text[m.end():m.end()+500]
        body = re.sub(r"^\s*-\s*a composite index [^-]{1,230}-\s*", "", tail, flags=re.I).strip()
        v = re.match(r"(?:rose|fell|edged|improved|eased|climbed|dropped|slipped|decreased|increased|"
                     r"stood|remained|held|came in|registered|was|posted|reached)\b"
                     r"[^\d.]{0,65}(\d{1,3}\.\d)\s+in\s+"+month+r"\b", body, re.I)
        if not v:
            v = re.match(month+rf"(?: {survey.year})?\s*[:\-]?\s*(\d{{1,3}}\.\d)(?!\d)", body, re.I)
        if v:
            hits.add(v[1])
    if len(hits) != 1 or Decimal(next(iter(hits))) > 100:
        raise ValueError("ambiguous global manufacturing headline or survey month")
    yield index("GL-PMI", survey.isoformat()[:7], hits.pop(), released=release.isoformat(), vintage="final")


def kcs(raw):
    """Korean Customs releases. Compare like periods, never the daily average or imports."""
    text = document(raw)
    title = re.search(r"(20\d\d)년\s*(\d{1,2})월\s*(?:1일\s*[~∼-]\s*(\d{1,2})월\s*(10|20)일\s*|"
                      r"(?:월간\s*)?)수출입\s*현황\s*\[(잠정치|확정치)\]", text)
    if not title or (title[3] and int(title[3]) != int(title[2])):
        raise ValueError("missing Korea Customs trade period")
    period = date(int(title[1]), int(title[2]), 1).isoformat()[:7]
    body = re.sub(r"\s+", "", text[title.end():title.end()+4500])
    pub = re.search(r"(20\d\d\.\d{1,2}\.\d{1,2})", body[:350])
    if not pub:
        raise ValueError("KCS publication day is missing")
    extra = dict(publication_day=datetime.strptime(pub[1], "%Y.%m.%d").date().isoformat(),
                 vintage="final" if title[5] == "확정치" else "preliminary")
    last = int(title[4]) if title[4] else calendar.monthrange(int(title[1]), int(title[2]))[1]
    if extra["publication_day"] < f"{period}-{last:02d}":
        raise ValueError("publication before the Korean export window ended")
    measure = re.search(r"(?:수출은[\d,.]+억달러로전년동기대비|전년동[월기]대비수출은?)"
                        r"(\d+(?:\.\d+)?)%(?:\([^)]{1,30}\))?(증가|감소)", body)
    if not measure:
        raise ValueError("no unadjusted Korean export growth")
    days = re.search(r"조업일수\[\([’'](\d{2})\)([\d.]+)일,\([’'](\d{2})\)([\d.]+)일\]", body)
    if days and int(days[3]) == int(title[1]) % 100 and int(days[1]) == (int(title[1])-1) % 100:
        extra.update(working_days=days[4], prior_year_working_days=days[2])
    interval = title[4] or "FULL"
    metric = "GL-KR"+interval if title[4] else "GL-KREXPORT"
    yield obs(metric, period, "KR-EXPORT-YOY-"+interval, ("-" if measure[2] == "감소" else "")+measure[1], **extra)


def motir(raw):
    """Trade ministry monthly release. Exclude ICT-only and destination-specific totals."""
    text = document(raw)
    reg = re.search(r"Registration date\s*:?\s*(20\d\d-\d\d-\d\d)", text, re.I)
    if not reg:
        raise ValueError("missing trade release registration date")
    published = date.fromisoformat(reg[1])
    month = published.replace(day=1) - timedelta(days=1)
    phrase = month.strftime("%B %Y")
    body = text[reg.end():reg.end()+3500]
    positive = "rose|surged|grew|climbed|advanced|increased|jumped|soared|expanded|gained|were up"
    negative = "fell|dropped|contracted|declined|decreased|slid|were down"
    rate = rf"\s+({positive}|{negative})\s+(?:by )?(\d+(?:\.\d+)?)\s*(?:percent|%)"
    found = re.search(r"Korea[’']s exports"+rate+r"\s+(?:year-on-year|from a year earlier)", body, re.I)
    if not found or phrase.lower() not in body[max(0, found.start()-35):found.end()+100].lower():
        raise ValueError("no monthly total exports for the corresponding release")
    extra = dict(publication_day=published.isoformat(), vintage="preliminary")
    for metric, key, m in (("GL-KREXPORT", "EXPORT", found), ("GL-KRCHIP", "CHIP",
                           re.search(r"(?<![-\w])semiconductor exports"+rate, body[found.end():], re.I))):
        if m:
            value = ("-" if re.fullmatch(negative, m[1], re.I) else "")+m[2]
            yield obs(metric, month.isoformat()[:7], "KR-"+key+"-YOY-FULL", value, **extra)


def india(raw):
    """FY Q1 is April–June. Only the quarter's real growth, excluding annual or H1 highlights."""
    text = document(raw)[:14000]
    if not re.search(r"MoSPI|Ministry of Statistics", text, re.I) or not re.search(r"quarterly estimates", text, re.I):
        raise ValueError("not a MoSPI quarterly GDP release")
    rel = re.search(r"embargoed.{0,100}?till\s+(\d+:\d+)\s*([AP]M) of (\d+)(?:st|nd|rd|th) (\w+), (20\d\d)", text, re.I)
    posted = re.search(r"Posted On:\s*(\d{1,2} \w{3} 20\d\d)\s+(\d+:\d+)\s*([AP]M) by PIB", text, re.I)
    if rel:
        stamp = datetime.strptime(f"{rel[3]} {rel[4]} {rel[5]} {rel[1]}{rel[2]}", "%d %B %Y %I:%M%p")
    elif posted:
        stamp = datetime.strptime(f"{posted[1]} {posted[2]}{posted[3]}", "%d %b %Y %I:%M%p")
    else:
        raise ValueError("missing GDP publication or embargo")
    qtr = r"Q([1-4])\s+of\s+FY\s*(20\d\d)\s*-\s*(\d\d)"
    real = r"Real GDP (?:has been estimated to grow|grew|increased|is estimated to grow) by\s*(-?\d+(?:\.\d+)?)\s*%"
    hits = {(q, y, end, v) for v, q, y, end in re.findall(real+r"\s+in (?:the )?"+qtr, text, re.I)}
    hits.update(re.findall(r"In (?:the )?"+qtr+r",\s*"+real, text, re.I))
    if len(hits) != 1:
        raise ValueError("missing or ambiguous quarterly real GDP growth")
    q, y, end, value = hits.pop()
    quarter = int(q)%4+1
    year = int(y)+(q == "4")
    quarter_end = date(year, quarter*3, calendar.monthrange(year, quarter*3)[1])
    if (int(y)+1)%100 != int(end) or quarter_end > stamp.date():
        raise ValueError("inconsistent fiscal year or quarter")
    yield obs("GL-INDIA", f"{year}Q{quarter}", "REAL-GDP-YOY", value,
              fiscal_period=f"FY {y}-{end} Q{q}", released=stamp.replace(tzinfo=ZoneInfo("Asia/Kolkata")).isoformat())


def taiwan(raw):
    """US dollar export orders. NT dollar, actual export and cumulative columns differ."""
    text = document(raw)
    table = re.search(r"Table\s*3\s*Export Orders Amount and Comparison\s*-?\s*By Products\s*"
                      r"\(U\.S\. Dollars\)(.{1,5000}?)(?:Table\s*4\b|$)", text, re.I)
    extra = {}
    if table:
        data = table[1]
        when = re.search(r"(20\d\d)\s*/\s*([A-Za-z]+)", data)
        if not when or not re.search(r"U\.S\. Million", data):
            raise ValueError("missing Taiwan USD order period or unit")
        period = datetime.strptime(when[1]+when[2], "%Y%B").strftime("%Y-%m")
        def read(label):
            m = re.search(label+r"\s+([\d,]+)\s+[\d,]+\s+[-\d.]+\s+([\d,]+)\s+(-?\d+(?:\.\d+)?)\b", data)
            if not m:
                raise ValueError("missing MOEA product line")
            now, prior = (Decimal(m[i].replace(",", "")) for i in (1, 2))
            if prior <= 0 or now <= 0 or abs((now/prior-1)*100-Decimal(m[3])) > Decimal("0.1"):
                raise ValueError("inconsistent MOEA year-on-year comparison")
            return m[3], str(now)
        value, extra["usd_millions"] = read("Total")
        if "Electronic Products" in data:
            extra["electronics_yoy"], extra["electronics_usd_millions"] = read("Electronic Products")
    else:
        m = re.search(r"export orders were US\$\s*([\d,.]+) billion in ([A-Za-z]+ 20\d\d) and "
                      r"(increased|decreased) by (\d+(?:\.\d+)?)%\s+compared with the same month in (20\d\d)", text, re.I)
        if not m or int(m[2][-4:])-1 != int(m[5]):
            raise ValueError("expected USD export order headline with prior-year comparison")
        period = datetime.strptime(m[2], "%B %Y").strftime("%Y-%m")
        value = ("-" if m[3].lower() == "decreased" else "")+m[4]
        extra["usd_billions"] = m[1]
    stamp = re.search(r"(20\d\d-\d\d-\d\d \d\d:\d\d)", text)
    if stamp and (re.search(r"(?:發布時間|Publish(?:ed)?(?: Date)?|Release Date|Date)\s*[:：]?\s*$", text[:stamp.start()], re.I)
                  or re.match(r"\s*(?:Department of Statistics\s*)?Export Orders in "+datetime.strptime(period, "%Y-%m").strftime("%B %Y")+r"\b",
                              text[stamp.end():], re.I)):
        extra["released"] = datetime.strptime(stamp[1], "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Asia/Taipei")).isoformat()
    yield obs("GL-TWORDERS", period, "TW-EXPORT-ORDERS-USD-YOY", value, **extra)


def tariff(raw, economy):
    """Extract the explicit CN implementation clause or read a reviewed official notice extract."""
    if raw.startswith((b"economy,", b"\xef\xbb\xbfeconomy,")):
        required = ["economy", "product", "announced", "effective", "measure"]
        announcement, release_time = None, None
        for row in csv_rows(raw):
            if (list(row) not in (required, required + ["released"], required + ["released", "attachment"])
                    or row["economy"] != economy or not all(row[k].strip() for k in required)):
                raise ValueError("expected named economy, product and both dates for each announced tariff")
            for key in ("announced", "effective"):
                if date.fromisoformat(row[key]).isoformat() != row[key]:
                    raise ValueError("tariff dates must be YYYY-MM-DD")
            if announcement and row["announced"] != announcement:
                raise ValueError("one announcement date per tariff source")
            announcement = row["announced"]
            if row.get("released"):
                released = gl_tariffs.publication(economy, row["released"])
                if released.date().isoformat() != row["announced"]:
                    raise ValueError("local release date does not match tariff announcement")
                if release_time and released != release_time:
                    raise ValueError("conflicting release times for one tariff source")
                release_time = released
                row["released"] = released.isoformat()
            else:
                row.pop("released", None)
            if row.get("attachment") and not gl_tariffs.attachment_ok(economy, row["attachment"]):
                raise ValueError("expected an official tariff attachment of the same economy")
            yield dict(metric="GL-TARIFF", series="TARIFF", period=row["announced"], publication_day=row["announced"],
                       unit="", value=f"{economy} {row['product']} · {row['measure']}", reviewed_extract=True, **row)
        return
    if economy != "CN":
        raise ValueError("supply reviewed tariff notice rows as CSV")
    text = raw.decode("utf-8-sig")
    title = re.search(r'<meta name="ArticleTitle" content="([^"]+)"', text, re.I)
    posted = re.search(r'<meta name="PubDate" content="(20\d\d-\d\d-\d\d \d\d:\d\d:\d\d)"', text, re.I)
    if not title or not posted or "国务院关税税则委员会" not in title[1]:
        raise ValueError("missing tariff notice title or publication time")
    product = re.search(r"关于(?:调整)?对(.{1,70}?(?:商品|货物))", title[1])
    body = clean(text)
    starts = re.findall(r"自(20\d\d)年(\d+)月(\d+)日(?:(\d+)时(?:(\d+)分)?)?起", body)
    if len(starts) != 1 or not product:
        raise ValueError("check goods, annex and phase-specific dates in the tariff notice")
    release = datetime.fromisoformat(posted[1]).replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    day = date(*map(int, starts[0][:3]))
    hour, minute = starts[0][3:]
    extra = {}
    if hour and minute:
        extra["effective_at"] = datetime(day.year, day.month, day.day, int(hour), int(minute),
                                         tzinfo=ZoneInfo("Asia/Shanghai")).isoformat()
    actions = re.findall(r"(继续暂停实施|暂停实施|保留|降低至|提高至)(\d+(?:\.\d+)?%)", body)
    measure = "、".join(verb+rate for verb,rate in actions) or title[1]
    yield dict(metric="GL-TARIFF", series="TARIFF", period=release.date().isoformat(),
               publication_day=release.date().isoformat(), announced=release.date().isoformat(),
               effective=day.isoformat(), economy=economy, product=product[1],
               unit="", value=title[1], measure=measure, released=release.isoformat(), **extra)
