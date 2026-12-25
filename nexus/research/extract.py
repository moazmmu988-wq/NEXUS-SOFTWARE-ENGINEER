"""HTML/text extraction helpers: readable text, links, code blocks, simhash."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from html import unescape
from html.parser import HTMLParser
from typing import Dict, List, Tuple
from urllib.parse import urljoin, urlparse

SKIP_TAGS = {"script", "style", "noscript", "nav", "footer", "header", "form", "svg"}
BLOCK_TAGS = {"p", "div", "section", "article", "li", "tr", "br", "h1", "h2", "h3",
              "h4", "h5", "h6", "pre", "blockquote", "table"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.links: List[Tuple[str, str]] = []
        self.code_blocks: List[str] = []
        self.title = ""
        self._skip_depth = 0
        self._in_title = False
        self._in_code = False
        self._code_buf: List[str] = []

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag in SKIP_TAGS:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "a" and attrs_dict.get("href"):
            self.links.append((attrs_dict["href"], ""))
            if self.links:
                href, _ = self.links[-1]
                self.links[-1] = (href, "")
        elif tag == "code":
            self._in_code = True
            self._code_buf = []
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag == "title":
            self._in_title = False
        elif tag == "code" and self._in_code:
            self._in_code = False
            block = "".join(self._code_buf).strip()
            if block:
                self.code_blocks.append(block)
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip_depth:
            return
        if self._in_title:
            self.title += data.strip()
            return
        if self._in_code:
            self._code_buf.append(data)
        self.parts.append(data)


def parse_html(html: str) -> Dict:
    parser = _TextExtractor()
    try:
        parser.feed(html)
    except Exception:
        pass
    text = "".join(parser.parts)
    text = unicodedata.normalize("NFKC", unescape(text))
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return {
        "title": parser.title.strip(),
        "text": text.strip(),
        "links": [href for href, _ in parser.links],
        "code_blocks": parser.code_blocks[:50],
    }


def same_site(url: str, base: str) -> bool:
    return urlparse(url).netloc == urlparse(base).netloc


def absolute_links(links: List[str], base_url: str) -> List[str]:
    out, seen = [], set()
    for href in links:
        if not href or href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue
        url = urljoin(base_url, href.split("#")[0])
        if url not in seen and url.startswith("http"):
            seen.add(url)
            out.append(url)
    return out


def keyword_score(url: str, text: str, terms: List[str]) -> float:
    haystack = (url + " " + text[:4000]).lower()
    if not terms:
        return 0.0
    hits = sum(1 for t in terms if t and t.lower() in haystack)
    return hits / len(terms)


MASK64 = (1 << 64) - 1


def simhash_distance(a: int, b: int) -> int:
    """Hamming distance between two 64-bit SimHashes (handles signed storage)."""
    return bin((int(a) & MASK64) ^ (int(b) & MASK64)).count("1")


def simhash64(text: str, shingle: int = 4) -> int:
    """64-bit SimHash over word shingles, stored as a signed 64-bit integer."""
    words = re.findall(r"\w+", text.lower())
    if not words:
        return 0
    vector = [0] * 64
    for i in range(max(1, len(words) - shingle + 1)):
        chunk = " ".join(words[i:i + shingle])
        h = int(hashlib.blake2b(chunk.encode("utf-8"), digest_size=8).hexdigest(), 16)
        for bit in range(64):
            vector[bit] += 1 if (h >> bit) & 1 else -1
    out = 0
    for bit in range(64):
        if vector[bit] > 0:
            out |= 1 << bit
    # SQLite INTEGER is signed 64-bit, so hand back a signed value
    return out - (1 << 64) if out >= (1 << 63) else out


def detect_lang(text: str) -> str:
    arabic = sum(1 for ch in text[:2000] if "\u0600" <= ch <= "\u06ff")
    latin = sum(1 for ch in text[:2000] if ch.isascii() and ch.isalpha())
    if arabic > latin:
        return "ar"
    if latin:
        return "en"
    return "und"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
