"""Offline CME Historical meeting export reader. A dated distribution is never a Current quote."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

if __package__:
    from . import policy_tables
else:
    import policy_tables

NY = ZoneInfo("America/New_York")
ITEM = "CME-HISTORICAL"
LIMIT = 16_000_000


def matrix(raw, sheet):
    if not 0 < len(raw) <= LIMIT:
        raise ValueError("empty or oversized meeting file")
    if raw.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as book:
                if sum(f.file_size for f in book.infolist()) > 64_000_000:
                    raise ValueError("oversized workbook")
                names = [s.get("name") for s in ET.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")]
                if any(n.endswith("vbaProject.bin") for n in book.namelist()):
                    raise ValueError("macro workbook not supported")
            if not sheet:
                sheet, = names
            for row in policy_tables.excel_rows(raw, sheet, header=False):
                row.pop("_row",None)
                if not row or any(not re.fullmatch("[A-Z]",k) for k in row):
                    raise ValueError("unexpected Historical columns")
                yield [row.get(chr(i),"") for i in range(65,ord(max(row))+1)]
        except (ET.ParseError, OSError, zipfile.BadZipFile, LookupError, AttributeError) as exc:
            raise ValueError("invalid Historical XLSX") from exc
    elif raw.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
        try:
            import xlrd
            book = xlrd.open_workbook(file_contents=raw, on_demand=True)
            try:
                if book.datemode or (not sheet and book.nsheets!=1):
                    raise ValueError("check sheet selection or Excel date epoch")
                ws = book.sheet_by_name(sheet) if sheet else book.sheet_by_index(0)
                if ws.nrows>10000 or ws.ncols>26:
                    raise ValueError("oversized historical table")
                for i in range(ws.nrows):
                    cells = [str(v).strip() for v in ws.row_values(i)]
                    while cells and not cells[-1]:
                        cells.pop()
                    if cells:
                        yield cells
            finally:
                book.release_resources()
        except Exception as exc:
            raise ValueError("invalid Historical XLS or missing xlrd") from exc
    else:
        if sheet or b"\0" in raw:
            raise ValueError("expected UTF-8 CSV or data-only Excel file")
        for row in csv.reader(io.StringIO(raw.decode("utf-8-sig")),strict=True):
            if any(row):
                yield [s.strip() for s in row]


def parseday(value):
    if re.fullmatch(r"\d{5}(?:\.0+)?",value):
        return date(1899,12,30)+timedelta(days=int(Decimal(value)))
    for fmt in ("%Y-%m-%d","%Y/%m/%d","%m/%d/%Y","%m/%d/%y","%d-%b-%Y","%d-%b-%y","%b %d, %Y"):
        try:
            return datetime.strptime(value,fmt).date()
        except ValueError:
            pass
    raise ValueError("unknown historical date format")


CME_BINS = [f"{x}-{x+25}bp" for x in range(0,1500,25)]


def verify_meeting(filename, meeting):
    matched = re.fullmatch(r"FedMeeting_(\d{8})(?: \(\d+\))?\.(?:csv|xlsx?)", filename, re.I)
    if matched and matched[1] != meeting.replace("-",""):
        raise ValueError("meeting differs from official export filename")


def read(raw, *, meeting, ranges, scale, retrieved, cutoff, sheet=None, periods=365):
    # The current CME CSV has a fixed 0–1500 header and variable, contiguous daily support.
    # Never infer missing endpoints for a user-defined or truncated set of columns.
    if not ranges:
        ranges = CME_BINS
    if not (meeting and ranges and scale in {"percent","fraction"} and retrieved and cutoff
            and retrieved.utcoffset() is not None and cutoff.utcoffset() is not None
            and retrieved <= datetime.now(timezone.utc) and 1<=periods<=365):
        raise ValueError("supply meeting, ordered ranges, scale, retrieval time and cutoff")
    target = date.fromisoformat(meeting)
    if str(target)!=meeting:
        raise ValueError("expected exact meeting date")
    bounds = [re.fullmatch(r"(\d+)-(\d+)bp",k) for k in ranges]
    if (len(bounds)<2 or not all(bounds) or any(int(b[2])-int(b[1])!=25 for b in bounds)
            or any(a[2]!=b[1] for a,b in zip(bounds,bounds[1:]))):
        raise ValueError("expected contiguous 25 bp target ranges including zero endpoints")
    heading, days = None, {}
    for i,line in enumerate(matrix(raw,sheet)):
        if i>10000:
            raise ValueError("too many observations")
        if heading is None:
            if line[0].lower() not in {"date","trade date","observation date","as of date","as of"}:
                if i>=7:
                    raise ValueError("expected a date by target-range table")
                label = " ".join(line)
                if "meeting" in label.lower():
                    stated = re.search(r"(\d{4}-\d\d-\d\d|\d{1,2}/\d{1,2}/\d{4}|\d{1,2}-[A-Za-z]{3}-\d{4})",label)
                    if not stated or parseday(stated[1])!=target:
                        raise ValueError("wrong meeting in export")
                continue
            heading = [re.sub(r"[\s()]|bps?$","",x.lower().replace("–","-"))+"bp" for x in line[1:]]
            if heading!=list(ranges):
                raise ValueError("source bin list mismatch, including zero endpoints")
            continue
        when = parseday(line[0])
        if len(line)!=1+len(ranges) or when in days or when>target:
            raise ValueError("ragged, duplicate or post-meeting observation")
        values = []
        cells = line[1:]
        left, right = 0,len(cells)
        if heading==CME_BINS:
            while left<right and not cells[left]:
                left+=1
            while right>left and not cells[right-1]:
                right-=1
        active=heading[left:right]
        if not active:
            raise ValueError("no ranges for historical date")
        for s in cells[left:right]:
            if not re.fullmatch(r"(?:\d+(?:\.\d*)?|\.\d+)%?",s) or (s.endswith("%") and scale!="percent"):
                raise ValueError("missing probability or wrong scale")
            v = Decimal(s.rstrip("%")).scaleb(2 if scale=="fraction" else 0)
            if not 0<=v<=100:
                raise ValueError("probability outside range")
            values.append(v)
        tolerance = sum(Decimal("0.5").scaleb(v.as_tuple().exponent) for v in values)
        if abs(sum(values)-100)>min(tolerance,Decimal("0.5")):
            raise ValueError("incomplete historical distribution")
        days[when] = (active,values)
    if not days:
        raise ValueError("no Historical observations")
    # A file proves visibility by the recorded observation, never retroactive publication.
    dates = [d for d in sorted(days) if d<=retrieved.astimezone(NY).date() and retrieved<=cutoff]
    rows = [dict(metric="US-FEDWATCH", item=ITEM, period=str(d), series=k, meeting=meeting,
                 unit="%", value=format(v,"f"), ranges=" ".join(days[d][0]), role="history",
                 observed=retrieved.isoformat(), released=retrieved.isoformat(),
                 basis="CME Historical 日频分布，文件观测上界，未披露原报价分钟")
            for d in dates[-periods:] for k,v in zip(*days[d],strict=True)]
    return dict(candidate_only=True,rows=rows,meeting=meeting,dates_in_file=len(days),
                column_count=len(heading),omitted_empty_cells=sum(len(heading)-len(v[0]) for v in days.values()),
                needs_web_check=not rows,history_only=True)

