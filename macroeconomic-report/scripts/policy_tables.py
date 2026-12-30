"""Read public central-bank tables without importing Excel, formulas or external links."""
from __future__ import annotations

import csv
import io
import posixpath
import re
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from html.parser import HTMLParser
from xml.etree import ElementTree as ET


def number(value):
    n = Decimal(str(value).strip())
    if not n.is_finite():
        raise ValueError("non-finite observation")
    return n


def day(value):
    value = str(value).strip()
    if re.fullmatch(r"\d{5}(?:\.\d+)?", value):
        return (date(1899, 12, 30) + timedelta(days=int(float(value)))).isoformat()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%y", "%d-%b-%Y"):
        try:
            return datetime.strptime(value.split(" ")[0], fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unrecognized date {value!r}")


def csv_rows(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("absent or duplicate CSV headers")
    for row in reader:
        if None in row or None in row.values():
            raise ValueError("ragged CSV row")
        yield row


def excel_rows(raw, name, *, header=True):
    """Stream a named sheet. Use column letters for multi-level official tables."""
    with zipfile.ZipFile(io.BytesIO(raw)) as book:
        if sum(f.file_size for f in book.infolist()) > 320_000_000:
            raise ValueError("unexpected workbook size")
        wb = ET.fromstring(book.read("xl/workbook.xml"))
        props = wb.find("{*}workbookPr")
        if props is not None and props.get("date1904") in {"1", "true"}:
            raise ValueError("unsupported Excel date epoch")
        targets = {e.get("Id"): e.get("Target") for e in
                   ET.fromstring(book.read("xl/_rels/workbook.xml.rels")) if not e.get("TargetMode") == "External"}
        sheets = {s.get("name"): targets.get(s.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"))
                  for s in wb.findall(".//{*}sheet")}
        target = sheets.get(name)
        if not target:
            raise ValueError(f"expected worksheet {name}")
        path = posixpath.normpath(posixpath.join("xl", target)).lstrip("/")
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            strings = ["".join(t.text or "" for t in s.findall(".//{*}t"))
                       for s in ET.fromstring(book.read("xl/sharedStrings.xml"))]
        headers = {}
        with book.open(path) as stream:
            for _, row in ET.iterparse(stream):
                if not row.tag.endswith("}row"):
                    continue
                fields = {}
                for cell in row.findall("{*}c"):
                    col = re.match("[A-Z]+", cell.attrib["r"])[0]
                    kind = cell.get("t")
                    value = cell.findtext("{*}v", "")
                    if kind == "s" and value:
                        value = strings[int(value)]
                    elif kind == "inlineStr":
                        value = "".join(cell.itertext())
                    elif kind == "e":
                        value = ""
                    if value.strip():
                        fields[col] = value.strip()
                position = row.get("r")
                row.clear()
                if not fields:
                    continue
                if not header:
                    yield {"_row": position, **fields}
                    continue
                if not headers:
                    if len(fields) != len(set(fields.values())):
                        raise ValueError(f"duplicate headers in {name}")
                    headers = fields
                    continue
                yield {"_row": position, **{key: fields.get(col, "") for col, key in headers.items()}}


class Tables(HTMLParser):
    def __init__(self, raw):
        super().__init__()
        self.tables = []
        self.words = []
        self.cell = None
        self.feed(raw.decode("utf-8-sig"))
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.tables[-1].append([])
        elif tag in ("th", "td"):
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self.cell is not None:
            self.tables[-1][-1].append(" ".join("".join(self.cell).split()))
            self.cell = None

    def handle_data(self, text):
        self.words.append(text)
        if self.cell is not None:
            self.cell.append(text)
