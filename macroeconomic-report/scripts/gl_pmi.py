"""Find and read the public J.P.Morgan global manufacturing release, without a login."""
from __future__ import annotations

from html import escape
from html.parser import HTMLParser
import re
from urllib.parse import urljoin

if __package__:
    from .cn_markets import PRESS
else:
    from cn_markets import PRESS


DIRECTORY = "https://www.pmi.spglobal.com/Public/Release/PressReleases?language=en"
LABEL = re.compile(r"J\.?\s*P\.?\s*Morgan Global Manufacturing PMI[®™]?", re.I)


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
    """Use the same anonymous browser as the release directory, with no access retries."""
    if not PRESS.fullmatch(url):
        raise ValueError("not an official S&P PMI release")
    response = page.goto(url, wait_until="commit", timeout=25000)
    if not response or not response.ok or response.url != url:
        raise ValueError("PMI release unavailable or redirected")
    data = response.body()
    if not data.startswith(b"%PDF") or len(data) > 32_000_000:
        raise ValueError("expected a public PMI PDF")
    return data
