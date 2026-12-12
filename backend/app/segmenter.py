"""Turn a page into numbered text segments and numbered links, deterministically.

Gemini never rewrites the page. It only picks segment IDs (what to read, in what order)
and one link ID (the next page). The words read aloud always come from here, from the
page itself, so the narrator cannot invent or change content.

Privacy: values of inputs, textareas and selects are never collected, and any form that
holds a password field is dropped whole.

Anchors: a block element may carry data-sutradhar-id (our sample pages get it from
tag_blocks(); the extension tags the live page before sending it). Each segment records the
id of the block it came from, so the overlay can light up the real text on the page.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser, LexborNode

SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "canvas", "iframe", "object",
             "embed", "video", "audio", "img", "picture", "source", "input", "textarea",
             "select", "option", "button", "head", "meta", "link", "map", "math", "dialog"}
BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "figcaption",
              "dd", "dt", "td", "th", "caption", "summary", "div", "section", "article", "main",
              "header", "footer", "nav", "aside", "ul", "ol", "table", "tr", "figure", "details",
              "hr", "body", "html", "center", "address", "form", "fieldset", "legend", "dl",
              "tbody", "thead", "tfoot"}
ZONE_TAGS = {"nav": "nav", "header": "header", "footer": "footer", "aside": "aside", "form": "form"}
ZONE_ROLES = {"navigation": "nav", "banner": "header", "contentinfo": "footer",
              "complementary": "aside", "search": "form", "dialog": "popup", "alert": "popup"}
_ZONE_WORDS = ("nav", "navbar", "menu", "footer", "header", "sidebar", "comment", "comments",
               "ad", "ads", "advert", "advertisement", "sponsored", "promo", "related", "recommended",
               "share", "social", "cookie", "consent", "newsletter", "subscribe", "breadcrumb",
               "breadcrumbs", "pagination", "pager", "popup", "modal", "banner", "trending", "tags")
_ZONE_RE = re.compile(r"(?:^|[\s_\-])(" + "|".join(_ZONE_WORDS) + r")(?:[\s_\-]|$)", re.I)
_HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)
_WS = re.compile(r"\s+")
_HAS_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)
_BRACKET_LINK = re.compile(r"^\[[^\]]{0,24}\]$")  # [edit], [1], [citation needed]
_SENTENCE_END = re.compile(r"(?<=[.!?।॥])\s+")
MAX_SEGMENT_CHARS = 1_200
MAX_DEPTH = 400
ANCHOR_ATTR = "data-sutradhar-id"
_ANCHOR_OK = re.compile(r"^[A-Za-z0-9_\-]{1,16}$")
MAX_TAGGED = 20_000  # tag_blocks stops tagging after this many elements (bounded work)


@dataclass
class Segment:
    id: str
    tag: str
    text: str
    zone: str = ""
    link_ratio: float = 0.0
    anchor: str = ""


@dataclass
class Link:
    id: str
    text: str
    url: str
    rel: str = ""
    zone: str = ""


@dataclass
class PageParts:
    title: str = ""
    lang_attr: str = ""
    segments: list[Segment] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    truncated: bool = False

    @property
    def total_chars(self) -> int:
        return sum(len(s.text) for s in self.segments)


def norm(text: str) -> str:
    return _WS.sub(" ", text.replace("​", "").replace("\xa0", " ")).strip()


def _zone_of(node: LexborNode) -> str:
    attrs = node.attributes
    if node.tag in ZONE_TAGS:
        return ZONE_TAGS[node.tag]
    role = (attrs.get("role") or "").lower()
    if role in ZONE_ROLES:
        return ZONE_ROLES[role]
    marker = f"{attrs.get('class') or ''} {attrs.get('id') or ''}"
    m = _ZONE_RE.search(marker)
    return m.group(1).lower() if m else ""


def _is_hidden(node: LexborNode) -> bool:
    attrs = node.attributes
    if "hidden" in attrs or (attrs.get("aria-hidden") or "").lower() == "true":
        return True
    return bool(_HIDDEN_STYLE.search(attrs.get("style") or ""))


def _has_password(node: LexborNode) -> bool:
    return node.css_first("input[type=password i]") is not None


def split_long(text: str, limit: int = MAX_SEGMENT_CHARS) -> list[str]:
    if len(text) <= limit:
        return [text]
    out: list[str] = []
    buf = ""
    for sentence in _SENTENCE_END.split(text):
        while len(sentence) > limit:  # a single giant "sentence": hard cut at a space
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > limit // 2 else limit
            if buf:
                out.append(buf)
                buf = ""
            out.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if buf and len(buf) + 1 + len(sentence) > limit:
            out.append(buf)
            buf = sentence
        else:
            buf = f"{buf} {sentence}".strip()
    if buf:
        out.append(buf)
    return [p for p in out if p]


class _Builder:
    def __init__(self, base_url: str, max_segments: int, max_links: int):
        self.base_url = base_url
        self.max_segments = max_segments
        self.max_links = max_links
        self.parts = PageParts()
        self.buf: list[str] = []
        self.link_chars = 0
        self.seen_links: set[str] = set()

    def add_text(self, text: str, in_link: bool) -> None:
        self.buf.append(text)
        if in_link:
            self.link_chars += len(norm(text))

    def flush(self, tag: str, zone: str, anchor: str = "") -> None:
        text = norm("".join(self.buf))
        link_chars = self.link_chars
        self.buf, self.link_chars = [], 0
        if not text or not _HAS_LETTER.search(text):
            return
        ratio = min(1.0, link_chars / max(1, len(text)))
        for piece in split_long(text):
            if len(self.parts.segments) >= self.max_segments:
                self.parts.truncated = True
                return
            self.parts.segments.append(Segment(id=f"s{len(self.parts.segments) + 1}", tag=tag,
                                               text=piece, zone=zone, link_ratio=round(ratio, 2),
                                               anchor=anchor))

    def add_link(self, href: str, text: str, rel: str, zone: str) -> None:
        if len(self.parts.links) >= self.max_links:
            return
        url = urljoin(self.base_url, href.strip()) if self.base_url else href.strip()
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            return
        url = url.split("#", 1)[0]
        key = f"{url}|{text}"
        if not url or key in self.seen_links:
            return
        self.seen_links.add(key)
        self.parts.links.append(Link(id=f"l{len(self.parts.links) + 1}", text=text[:120], url=url,
                                     rel=rel, zone=zone))


def segment_html(html: str, base_url: str = "", *, max_segments: int = 1_200,
                 max_links: int = 300) -> PageParts:
    tree = LexborHTMLParser(html)
    b = _Builder(base_url, max_segments, max_links)
    root = tree.css_first("html")
    if root is not None:
        b.parts.lang_attr = (root.attributes.get("lang") or "").lower()[:16]
    base_tag = tree.css_first("base[href]")
    if base_tag is not None and base_url:
        b.base_url = urljoin(base_url, base_tag.attributes.get("href") or "")
    t = tree.css_first("title")
    og = tree.css_first("meta[property='og:title']")
    b.parts.title = norm((t.text() if t else "") or (og.attributes.get("content") if og else "") or "")[:300]
    for rel_link in tree.css("link[rel]"):
        if "next" in (rel_link.attributes.get("rel") or "").lower().split() and rel_link.attributes.get("href"):
            b.add_link(rel_link.attributes["href"], "rel=next (page header)", "next", "head")

    body = tree.body
    if body is None:
        return b.parts
    # Iterative walk (no recursion limit issues). Stack items: (node, depth) or exit markers.
    stack: list[tuple] = [("enter", body, 0)]
    block_stack: list[str] = ["body"]
    zone_stack: list[str] = [""]
    anchor_stack: list[str] = [""]
    link_depth = 0
    while stack:
        item = stack.pop()
        if item[0] == "exit":
            _, tag, pushed_block, pushed_zone, was_link, pushed_anchor = item
            if pushed_block:
                b.flush(block_stack[-1], zone_stack[-1], anchor_stack[-1])
                block_stack.pop()
            if pushed_anchor:
                anchor_stack.pop()
            if was_link:
                link_depth -= 1
            if pushed_zone:
                zone_stack.pop()
            continue
        _, node, depth = item
        tag = node.tag
        if tag == "-text":
            b.add_text(node.text_content or "", link_depth > 0)
            continue
        if tag.startswith("-") or tag in SKIP_TAGS or depth > MAX_DEPTH or _is_hidden(node):
            continue
        if tag == "form" and _has_password(node):
            continue
        if tag in ("a", "sup") and _BRACKET_LINK.match(norm(node.text() or "")):
            continue  # edit links and footnote markers are never read aloud
        if tag == "br":
            b.add_text(" ", link_depth > 0)
            continue
        zone = _zone_of(node)
        # A real heading inside a header zone (the article title) is not clutter.
        pushed_zone = bool(zone) and not (tag == "h1")
        if pushed_zone:
            zone_stack.append(zone)
        is_block = tag in BLOCK_TAGS
        pushed_anchor = False
        if is_block:
            b.flush(block_stack[-1], zone_stack[-1], anchor_stack[-1])
            block_stack.append(tag)
            anchor = node.attributes.get(ANCHOR_ATTR) or ""
            if anchor and _ANCHOR_OK.match(anchor):
                anchor_stack.append(anchor)
                pushed_anchor = True
        is_link = tag == "a"
        if is_link:
            href = node.attributes.get("href") or ""
            if href and not href.startswith(("javascript:", "mailto:", "tel:")):
                label = norm(node.text() or "") or norm(node.attributes.get("aria-label") or node.attributes.get("title") or "")
                if label:
                    b.add_link(href, label, (node.attributes.get("rel") or "").lower(), zone_stack[-1])
            link_depth += 1
        stack.append(("exit", tag, is_block, pushed_zone, is_link, pushed_anchor))
        children = list(node.iter(include_text=True))
        for child in reversed(children):
            stack.append(("enter", child, depth + 1))
    b.flush(block_stack[-1] if block_stack else "body", "", anchor_stack[-1] if anchor_stack else "")
    return b.parts


def tag_blocks(html: str) -> str:
    """Give every block element a stable data-sutradhar-id ("b1", "b2", ... in document order).

    Used for our own sample pages: the page the browser shows and the page the server reads are
    the same tagged string, so each segment's anchor names a real element on screen. Existing
    ids are kept (idempotent). Bounded: at most MAX_TAGGED elements are tagged."""
    tree = LexborHTMLParser(html)
    body = tree.body
    if body is None:
        return html
    n = 0
    for node in body.traverse():
        if node.tag not in BLOCK_TAGS or node.tag in ("html", "body"):
            continue
        n += 1
        if n > MAX_TAGGED:
            break
        if not _ANCHOR_OK.match(node.attributes.get(ANCHOR_ATTR) or ""):
            node.attrs[ANCHOR_ATTR] = f"b{n}"
    return tree.html or html


def segment_text(text: str, *, max_segments: int = 1_200) -> PageParts:
    """Pasted plain text: paragraphs are separated by blank lines."""
    parts = PageParts()
    paragraphs = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    for para in paragraphs:
        clean = norm(para)
        if not clean or not _HAS_LETTER.search(clean):
            continue
        for piece in split_long(clean):
            if len(parts.segments) >= max_segments:
                parts.truncated = True
                return parts
            parts.segments.append(Segment(id=f"s{len(parts.segments) + 1}", tag="p", text=piece))
    return parts
