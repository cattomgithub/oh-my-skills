"""Find and read the public J.P.Morgan global manufacturing release, without a login."""
from __future__ import annotations

from html import escape
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import urljoin

if __package__:
    from .cn_markets import PRESS
else:
    from cn_markets import PRESS


DIRECTORY = "https://www.pmi.spglobal.com/Public/Release/PressReleases?language=en"
LABEL = re.compile(r"J\.?\s*P\.?\s*Morgan Global Manufacturing PMI[®™]?", re.I)
PDF_NAME = re.compile(r"([0-9a-f]{32})(?: \(\d+\))?\.pdf", re.I)
LIMIT = 32_000_000


def permalink(path):
    """Recover only the publisher's standard ID. The directory still needs checking."""
    match = PDF_NAME.fullmatch(Path(path).name)
    if not match:
        raise ValueError("expected the original 32-hex PMI filename or --file URL FILE for renamed files")
    return urljoin(DIRECTORY, "/Public/Home/PressRelease/" + match[1])


def check_pdf(raw, url, path=None):
    if not PRESS.fullmatch(url) or not raw.startswith(b"%PDF-") or len(raw) > LIMIT:
        raise ValueError("expected a public PMI PDF")
    if path:
        match = PDF_NAME.fullmatch(Path(path).name)
        if match and match[1].lower() != url.rsplit("/", 1)[1].lower():
            raise ValueError("PMI filename and release ID disagree")
    return raw


def retain(directory, url, raw):
    """Keep a verified, eligible release for reading after Chrome closes, without replacing evidence."""
    check_pdf(raw, url)
    target = directory / (url.rsplit("/", 1)[1] + ".pdf")
    try:
        with target.open("xb") as out:
            out.write(raw)
    except FileExistsError:
        if target.is_symlink() or not target.is_file() or target.stat().st_size != len(raw) or target.read_bytes() != raw:
            raise ValueError("different file already present for this release, check the official edition")


class Directory(HTMLParser):
    """The text of the link is 'View More'. Match title and link inside one list item."""
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.pages = []
        self.reading = False

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        classes = (fields.get("class") or "").split()
        if tag == "div":
            if self.depth:
                self.depth += 1
            elif "listItem" in classes:
                self.depth = 1
                self.titles, self.hrefs = [], []
        if not self.depth:
            return
        if tag == "span" and "releaseTitle" in classes:
            self.reading = True
            self.titles.append("")
        if tag == "a" and fields.get("href"):
            href = urljoin(DIRECTORY, fields["href"])
            if PRESS.fullmatch(href):
                self.hrefs.append(href)

    def handle_data(self, data):
        if self.reading:
            self.titles[-1] += data

    def handle_endtag(self, tag):
        if tag == "span":
            self.reading = False
        if tag != "div" or not self.depth:
            return
        self.depth -= 1
        if not self.depth:
            self.reading = False
            if len(self.titles) == len(self.hrefs) == 1:
                name = " ".join(self.titles[0].split())
                if LABEL.fullmatch(name):
                    self.pages.append((self.hrefs[0], name))


def releases(raw):
    directory = Directory()
    directory.feed(raw.decode("utf-8-sig"))
    directory.close()
    yield from directory.pages


def directory(page):
    """Limit the returned browser extract to visible matching public catalogue entries."""
    items = page.locator("div.listItem:visible").filter(has_text=LABEL)
    items.first.wait_for(state="visible", timeout=10000)
    output = []
    for item in items.all():
        labels = item.locator("span.releaseTitle:visible")
        links = item.locator("a[href]:visible")
        if labels.count() != 1 or links.count() != 1:
            continue
        name = " ".join(labels.inner_text().split())
        href = urljoin(DIRECTORY, links.get_attribute("href") or "")
        if LABEL.fullmatch(name) and PRESS.fullmatch(href):
            output.append(f'<div class="listItem"><span class="releaseTitle">{escape(name)}</span>'
                          f'<a href="{escape(href)}">View More</a></div>')
    return "\n".join(output).encode()


def press(page, url):
    """Handle inline PDFs and attachment responses from one anonymous navigation."""
    from playwright.sync_api import Error

    if not PRESS.fullmatch(url):
        raise ValueError("not an official S&P PMI release")
    # Chrome can emit the download just before or just after aborting navigation.
    downloads = []
    page.on("download", downloads.append)
    try:
        response = page.goto(url, wait_until="commit", timeout=25000)
    except Error as exc:
        if not downloads and not re.search(r"Download is starting|net::ERR_ABORTED", str(exc), re.I):
            raise
        response = None
    if response is not None:
        if not response.ok or response.url != url:
            raise ValueError("PMI release unavailable or redirected")
        if not response.headers.get("content-disposition", "").lower().startswith("attachment"):
            data = response.body()
            # Some Chrome builds return the viewer shell for a successful inline PDF.
            # Only in that case request the same public resource as a file.
            if (response.headers.get("content-type", "").lower().split(";")[0] == "application/pdf"
                    and data.lstrip().lower().startswith(b"<!doctype html>") and b"application/pdf" in data):
                file = page.request.get(url, max_redirects=0, timeout=25000)
                if not file.ok or file.url != url:
                    raise ValueError("PMI PDF unavailable or redirected")
                data = file.body()
            return check_pdf(data, url)
    download = downloads[0] if downloads else page.wait_for_event("download", timeout=10000)
    if download.url != url:
        raise ValueError("unexpected PMI download source")
    # Playwright deletes this temporary download when the isolated context closes.
    with download.path().open("rb") as stream:
        return check_pdf(stream.read(LIMIT+1), url, download.suggested_filename)
