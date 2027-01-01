"""Fetch the text of a news article so a long video has real facts to work from.

Only the visible paragraphs are kept. Failures return "" and the headline + summary are used instead."""
import html
import re
from html.parser import HTMLParser

from .common import HTTP, log

SKIP_TAGS = {"script", "style", "noscript", "figure", "figcaption", "aside", "nav", "footer", "header", "form"}
JUNK = re.compile(r"(cookie|newsletter|sign up|subscribe|read more|click here|follow us|advertisement|"
                  r"all rights reserved|terms and conditions|privacy policy|^related:|^more:|^watch:)", re.I)


class _Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip, self.in_p, self.buf, self.out = 0, False, [], []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.skip += 1
        elif tag == "p" and not self.skip:
            self.in_p, self.buf = True, []

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self.skip:
            self.skip -= 1
        elif tag == "p" and self.in_p:
            self.in_p = False
            text = " ".join("".join(self.buf).split())
            if text:
                self.out.append(text)

    def handle_data(self, data):
        if self.in_p and not self.skip:
            self.buf.append(data)


def extract(page: str, limit: int = 3000) -> str:
    p = _Paragraphs()
    try:
        p.feed(page)
    except Exception:  # noqa: BLE001 - broken HTML: keep what was parsed
        pass
    keep, total = [], 0
    for para in p.out:
        para = html.unescape(para)
        if len(para) < 60 or JUNK.search(para):
            continue
        keep.append(para)
        total += len(para)
        if total >= limit:
            break
    return "\n".join(keep)[:limit]


def fetch(url: str, limit: int = 3000) -> str:
    if not url.startswith("http"):
        return ""
    try:
        r = HTTP.get(url, timeout=20, headers={"Accept": "text/html"})
        r.raise_for_status()
        text = extract(r.text, limit)
        log.info("article: %d chars from %s", len(text), url[:90])
        return text
    except Exception as e:  # noqa: BLE001
        log.warning("article: %s failed: %s", url[:90], str(e)[:150])
        return ""
