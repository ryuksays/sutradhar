"""Page map: what to read, in what order, what it's about, and where the next page is.

Flow: segments -> (cache?) -> Gemini picks ids -> strict validation -> blocks.
If Gemini is over budget, failing, or returns something that doesn't check out, a
deterministic basic mode takes over and the response says so in plain words.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from . import guide
from .config import PROMPT_VERSION
from .gemini import FOCUS_SCHEMA, FOCUS_SYSTEM, SUMMARY_SCHEMA, SUMMARY_SYSTEM
from .segmenter import Link, PageParts, Segment

log = logging.getLogger("sutradhar.pagemap")

HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCK_TARGET = 900
FIRST_BLOCK_TARGET = 320  # short first block: the voice starts fast, the rest loads while it speaks
CHARS_PER_MINUTE = 900
SAMPLE_HOST = "sample.sutradhar"

_ID_RE = re.compile(r"^s(\d+)$")
_RANGE_RE = re.compile(r"^s(\d+)\s*[-–]\s*s?(\d+)$")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN = re.compile(r"[A-Za-z]")
_MR_WORDS = re.compile(r"(?:^|\s)(आहे|आहेत|आणि|होते|होता|मध्ये|आपण|त्या|करून|नाही|पण)(?=\s|[,.।]|$)")
_HI_WORDS = re.compile(r"(?:^|\s)(है|हैं|और|था|थी|में|की|के|नहीं|लेकिन|यह)(?=\s|[,.।]|$)")
_NEXT_TEXT = re.compile(
    r"^(next|next page|next chapter|next part|older posts|continue( reading)?|आगे|अगला( पृष्ठ| पेज| भाग)?|"
    r"अगले( पृष्ठ| पेज)?|पुढे|पुढील( पान| भाग)?|पुढचा( भाग)?|›|»|→|>)\s*[›»>→]*$", re.I)
_NOT_SAME_PIECE = re.compile(r"story|article|post\b|news|episode|recipe|question|लेख|कहानी|खबर|बातमी|कथा|पाककृती|प्रश्न", re.I)
# "Next article", "अगला लेख", "पुढील लेख" lead to a DIFFERENT piece. Never follow them as the next page.
_OTHER_PIECE = re.compile(r"(next|previous|older|newer|अगला|अगली|अगले|पिछला|पुढील|पुढचा|पुढची|पुढे|मागील)\s*:?\s*"
                          r"(story|article|post|news|episode|recipe|question|लेख|कहानी|खबर|बातमी|कथा|पाककृती|प्रश्न)", re.I)
_END_SECTIONS = re.compile(r"^(references|see also|external links|further reading|notes and references|sources|"
                           r"bibliography|संदर्भ|यह भी देखें|बाहरी कड़ियाँ|हे सुद्धा पहा)\b", re.I)
_CLUTTER_ZONES = {"nav", "navbar", "menu", "footer", "sidebar", "aside", "comment", "comments", "ad",
                  "ads", "advert", "advertisement", "sponsored", "promo", "related", "recommended",
                  "share", "social", "cookie", "consent", "newsletter", "subscribe", "breadcrumb",
                  "breadcrumbs", "pagination", "pager", "popup", "modal", "banner", "trending", "tags",
                  "form", "header", "head"}

_DURATION = re.compile(r"(\d+(?:\.\d+)?)\s*(?:(?:to|-|–)\s*\d+(?:\.\d+)?\s*)?"
                       r"(seconds?|secs?|minutes?|mins?|hours?|hrs?|सेकंड|मिनट|मिनिटे|मिनिटां|मिनिट|तास|घंटे|घंटा)", re.I)
_UNIT_S = {"sec": 1, "min": 60, "hou": 3600, "hrs": 3600, "hr": 3600, "से": 1, "मि": 60, "ता": 3600, "घं": 3600}
_CHECK = re.compile(r"((?:until|till|जब तक|पर्यंत)\b[^.;।]*|[^.;।]*\b(?:should|look for|check)\b[^.।]*[.।]?)", re.I)
_METHOD_HEAD = re.compile(r"method|steps|instructions|directions|procedure|how to make|how to do|how to practi[cs]e|"
                          r"the practice|the routine|the exercise|preparation|विधि|बनाने|करने का तरीका|कैसे करें|अभ्यास|"
                          r"कृती|पद्धत|कसे करावे|सराव", re.I)
_MATERIAL_HEAD = re.compile(r"ingredients|you will need|what you need|materials|सामग्री|साहित्य", re.I)
MAX_TIMER_S = 7_200


def parse_seconds(text: str) -> int:
    m = _DURATION.search(text)
    if not m:
        return 0
    unit = m.group(2).lower()
    mult = next((v for k, v in _UNIT_S.items() if unit.startswith(k)), 0)
    return int(min(MAX_TIMER_S, float(m.group(1)) * mult))


def find_check(text: str) -> str:
    m = _CHECK.search(text)
    return m.group(1).strip(" ;,") if m else ""


CONFIRM = {
    "en": ("This is about {topic}. About {n} minute{s}. Shall I read it?"),
    "hi": ("विषय: {topic}। लगभग {n} मिनट। क्या मैं पढ़ूँ?"),
    "mr": ("विषय: {topic}. सुमारे {n} मिनिटे. वाचू का?"),
}


@dataclass
class Selection:
    content_ids: list[str]
    next_link: Link | None
    next_confidence: float
    language: str
    topic: str
    summary: str
    page_kind: str
    sections: list[tuple[str, str]] = field(default_factory=list)   # (title, first segment id)
    steps: list[dict] = field(default_factory=list)                 # {"id", "seconds", "check"}
    materials_ids: list[str] = field(default_factory=list)


def cache_key(parts: PageParts, model: str) -> str:
    h = hashlib.sha256()
    h.update(f"{PROMPT_VERSION}|{model}|".encode())
    for s in parts.segments:
        h.update(f"{s.id}\x1f{s.tag}\x1f{s.zone}\x1f{s.text}\x1e".encode())
    for link in parts.links:
        h.update(f"{link.id}\x1f{link.text}\x1f{link.url}\x1f{link.zone}\x1e".encode())
    return h.hexdigest()


def build_prompt(parts: PageParts, page_url: str) -> str:
    preview = 280
    lines: list[str] = []
    for _ in range(3):  # shrink previews until the prompt fits the budget
        lines = [f"PAGE URL: {page_url[:200] or '(pasted text)'}", f"PAGE TITLE: {parts.title[:200]}",
                 f"HTML LANG: {parts.lang_attr or '-'}", "", "SEGMENTS:"]
        for s in parts.segments:
            text = s.text if len(s.text) <= preview else s.text[:preview] + "…"
            lines.append(f"{s.id} [{s.tag}|{s.zone or '-'}|links={s.link_ratio}|len={len(s.text)}] {text}")
        lines += ["", "LINKS:"]
        for link in parts.links:
            lines.append(f"{link.id} [{link.zone or '-'}|rel={link.rel or '-'}] \"{link.text[:80]}\" -> {link.url[:160]}")
        prompt = "\n".join(lines)
        if len(prompt) <= 60_000:
            return prompt
        preview = max(60, preview // 2)
    return "\n".join(lines)[:80_000]


def _expand_ids(raw_ids: list, known: dict[str, int]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in raw_ids[:5_000]:
        if not isinstance(raw, str):
            continue
        token = raw.strip().lower()
        m, r = _ID_RE.match(token), _RANGE_RE.match(token)
        ids: list[str] = []
        if m:
            ids = [token]
        elif r:
            a, b = int(r.group(1)), int(r.group(2))
            if a <= b:  # clip to the page; bounded by the number of real segments
                ids = [f"s{i}" for i in range(a, min(b, a + len(known)) + 1)]
        for i in ids:
            if i in known and i not in seen:
                seen.add(i)
                out.append(i)
    return out


def validate_selection(data: dict, parts: PageParts, page_url: str) -> Selection | None:
    """Return a checked Selection, or None if the model output can't be trusted."""
    known = {s.id: n for n, s in enumerate(parts.segments)}
    ids = _expand_ids(data.get("content_ids") or [], known)
    if not ids:
        return None
    by_id = {s.id: s for s in parts.segments}
    chosen_chars = sum(len(by_id[i].text) for i in ids)
    if chosen_chars < min(120, parts.total_chars * 0.5):
        return None
    lang = data.get("language") if data.get("language") in ("en", "hi", "mr", "other") else "other"
    links = {link.id: link for link in parts.links}
    nid = str(data.get("next_link_id") or "").strip().lower()
    try:
        conf = float(data.get("next_confidence") or 0)
    except (TypeError, ValueError):
        conf = 0.0
    conf = max(0.0, min(1.0, conf))
    nxt = links.get(nid) if conf >= 0.5 else None
    if nxt and (_same_page(nxt.url, page_url) or _OTHER_PIECE.search(nxt.text)):
        nxt = None
    topic = _clean_phrase(data.get("topic"), 120) or parts.title[:120] or "this page"
    summary = _clean_phrase(data.get("summary"), 300)
    kind = str(data.get("page_kind") or "other")[:40]
    content = set(ids)
    sections: list[tuple[str, str]] = []
    for sec in (data.get("sections") or [])[:12]:
        if not isinstance(sec, dict):
            continue
        title, first = _clean_phrase(sec.get("title"), 60), str(sec.get("first_id") or "").strip().lower()
        if title and first in content and first not in [f for _, f in sections]:
            sections.append((title, first))
    sections.sort(key=lambda t: known[t[1]])
    steps: list[dict] = []
    for st in (data.get("steps") or [])[:40]:
        if not isinstance(st, dict):
            continue
        sid = str(st.get("id") or "").strip().lower()
        if sid not in content or any(x["id"] == sid for x in steps):
            continue
        try:
            secs = max(0, min(MAX_TIMER_S, int(st.get("seconds") or 0)))
        except (TypeError, ValueError):
            secs = 0
        check = _clean_phrase(st.get("check"), 240)
        if check and check.lower() not in by_id[sid].text.lower():
            check = ""  # must be the page's own words
        steps.append({"id": sid, "seconds": secs, "check": check})
    steps.sort(key=lambda x: known[x["id"]])
    materials = [m for m in _expand_ids(data.get("materials_ids") or [], known) if m in content]
    # If the model left out structure, fill it from the rules over the same chosen content.
    if len(sections) < 2 or len(steps) < 2:
        h_sections, h_steps, h_materials = _heuristic_structure([by_id[i] for i in ids])
        if len(sections) < 2:
            sections = h_sections
        if len(steps) < 2:
            steps, materials = h_steps, materials or h_materials
    return Selection(ids, nxt, conf if nxt else 0.0, lang, topic, summary, kind,
                     sections if len(sections) >= 2 else [], steps if len(steps) >= 2 else [], materials)


def _clean_phrase(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip().strip('"').strip()[:limit]


def _same_page(a: str, b: str) -> bool:
    if not a or not b:
        return False
    pa, pb = urlsplit(a), urlsplit(b)
    return (pa.netloc.lower(), pa.path.rstrip("/"), pa.query) == (pb.netloc.lower(), pb.path.rstrip("/"), pb.query)


def guess_language(text: str, lang_attr: str = "") -> str:
    sample = text[:4000]
    dev, lat = len(_DEVANAGARI.findall(sample)), len(_LATIN.findall(sample))
    if dev > lat:
        mr, hi = len(_MR_WORDS.findall(sample)), len(_HI_WORDS.findall(sample))
        if mr > hi:
            return "mr"
        if hi > mr:
            return "hi"
        return "mr" if lang_attr.startswith("mr") else "hi"
    if lat:
        return "en" if not lang_attr or lang_attr.startswith("en") else "other"
    return "other"


def heuristic_selection(parts: PageParts, page_url: str) -> Selection:
    """Basic mode: deterministic rules, no AI. Used when Gemini can't be used."""
    segs = parts.segments
    n = len(segs)

    def clean(s: Segment) -> bool:
        return s.zone not in _CLUTTER_ZONES and s.link_ratio < 0.3

    # Sections like "References" or "See also" end the readable content until the next main heading.
    excluded: set[int] = set()
    i = 0
    while i < n:
        if segs[i].tag in ("h2", "h3") and _END_SECTIONS.match(segs[i].text):
            level = segs[i].tag
            j = i + 1
            while j < n and not (segs[j].tag in HEADING_TAGS and segs[j].tag <= level):
                j += 1
            excluded.update(range(i, j))
            i = j
        else:
            i += 1
    keep_set = {i for i, s in enumerate(segs) if i not in excluded and clean(s) and len(s.text) >= 50}
    # Runs of 3+ short list items (ingredients, steps, key points) are content.
    i = 0
    while i < n:
        j = i
        while j < n and segs[j].tag == "li" and clean(segs[j]) and j not in excluded:
            j += 1
        if j - i >= 3:
            keep_set.update(range(i, j))
        i = max(j, i + 1)
    for i, s in enumerate(segs):  # headings right before kept text, and the page's h1
        if s.tag in HEADING_TAGS and i not in excluded and s.zone not in _CLUTTER_ZONES - {"header"}:
            if s.tag == "h1" or any(j in keep_set for j in range(i + 1, min(i + 3, n))):
                keep_set.add(i)
    # Short lines that follow kept text (dialogue, "The End.", a one-line paragraph) belong to it.
    for i in range(1, n):
        s = segs[i]
        if i not in keep_set and (i - 1) in keep_set and i not in excluded and clean(s) and s.tag not in HEADING_TAGS:
            keep_set.add(i)
    # Discussion pages: when the post itself is short and most text sits in comments, the comments are the content.
    kept_chars = sum(len(segs[i].text) for i in keep_set)
    comment_ids = [i for i, s in enumerate(segs) if s.zone in ("comment", "comments") and s.link_ratio < 0.3 and len(s.text) >= 40]
    if kept_chars < 400 and sum(len(segs[i].text) for i in comment_ids) > 1000:
        keep_set.update(comment_ids)
    if not keep_set:  # tiny pages: read everything that isn't obvious clutter
        keep_set = {i for i, s in enumerate(segs) if s.zone not in _CLUTTER_ZONES} or set(range(len(segs)))
    ids = [segs[i].id for i in sorted(keep_set)]
    body = " ".join(segs[i].text for i in sorted(keep_set))
    lang = guess_language(body, parts.lang_attr)
    topic = re.split(r"\s+[|\-–—:]\s+", parts.title)[0][:120] if parts.title else ""
    first_text = next((segs[i].text for i in sorted(keep_set) if segs[i].tag not in HEADING_TAGS), "")
    summary = re.split(r"(?<=[.!?।])\s", first_text)[0][:200] if first_text else ""
    nxt = _heuristic_next(parts.links, page_url)
    sections, steps, materials = _heuristic_structure([segs[i] for i in sorted(keep_set)])
    return Selection(ids, nxt, 0.6 if nxt else 0.0, lang, topic or (segs[0].text[:80] if segs else ""), summary,
                     "how_to" if steps else "other", sections, steps, materials)


def _heuristic_structure(content: list[Segment]) -> tuple[list[tuple[str, str]], list[dict], list[str]]:
    sections: list[tuple[str, str]] = []
    steps: list[dict] = []
    materials: list[str] = []
    zone = ""
    for i, s in enumerate(content):
        if s.tag in ("h2", "h3"):
            nxt = content[i + 1].id if i + 1 < len(content) else s.id
            sections.append((s.text[:60], s.id if nxt else s.id))
            zone = "method" if _METHOD_HEAD.search(s.text) else "materials" if _MATERIAL_HEAD.search(s.text) else ""
            continue
        if s.tag in HEADING_TAGS:
            zone = ""
            continue
        if zone == "method" and s.tag in ("li", "p"):
            steps.append({"id": s.id, "seconds": parse_seconds(s.text), "check": find_check(s.text)})
        elif zone == "materials" and s.tag == "li":
            materials.append(s.id)
    return (sections if len(sections) >= 2 else []), (steps if len(steps) >= 2 else []), materials


def _heuristic_next(links: list[Link], page_url: str) -> Link | None:
    for link in links:
        if link.rel == "next" and not _same_page(link.url, page_url):
            return link
    best: Link | None = None
    for link in links:
        if _NEXT_TEXT.match(link.text.strip()) and not _NOT_SAME_PIECE.search(link.text) and not _OTHER_PIECE.search(link.text):
            if _same_page(link.url, page_url):
                continue
            if link.zone in ("pagination", "pager", ""):
                return link
            best = best or link
    return best


def _stop(text: str) -> str:
    """A full stop after a heading so the voice pauses; Devanagari uses the danda."""
    return "।" if _DEVANAGARI.search(text) else "."


# Forum and news meta lines ("Asked 2 days ago · Viewed 1,204 times", "41 votes · by Shalaka") are not content.
# Only short lines are touched; fragments split on separators; the author ("by X") and "Accepted answer" stay.
_META_SEP = re.compile(r"\s*(?:·|•|\||—)\s*")
_META_FRAG = re.compile(
    r"^(?:(?:asked|answered|edited|modified|posted|updated|active|viewed|commented)\b.*\b(?:ago|today|yesterday|times?)"
    r"|viewed\s+[\d,.]+\s*k?\s*times?"
    r"|[\d,.]+\s*k?\s*(?:votes?|views?|likes?|upvotes?|points?|replies|comments?|answers?|shares?)"
    r"|(?:share|flag|follow|report|reply|save|improve this answer|add a comment))$", re.I)
# "4 min read" is kept on purpose: news bylines stay word-for-word, so their stored Gemini voice clips still match.
META_MAX_CHARS = 120


def speech_text(text: str) -> str:
    """The words worth saying aloud from one segment: meta fragments removed. Empty means skip the segment."""
    if len(text) > META_MAX_CHARS:
        return text
    frags = [f for f in _META_SEP.split(text.strip()) if f]
    kept = [f for f in frags if not _META_FRAG.match(f.strip(" .,:;"))]
    if len(kept) == len(frags):
        return text
    return ", ".join(kept)


def build_blocks(segments: list[Segment], max_chars: int) -> list[dict]:
    blocks: list[dict] = []
    cur: list[Segment] = []

    def flush() -> None:
        if not cur:
            return
        parts = [{"tag": "h" if s.tag in HEADING_TAGS else "p", "text": s.text, "anchor": s.anchor} for s in cur]
        spoken = [(s, speech_text(s.text)) for s in cur]
        speak = "\n\n".join(t + (_stop(t) if s.tag in HEADING_TAGS and t[-1:] not in ".!?।:" else "")
                            for s, t in spoken)
        blocks.append({"id": f"b{len(blocks) + 1}", "parts": parts, "speak": speak,
                       "chars": len(speak), "ids": [s.id for s in cur]})
        cur.clear()

    for s in segments:
        if not speech_text(s.text).strip():
            continue  # a meta-only line: not content
        size = sum(len(x.text) + 2 for x in cur)
        starts_section = s.tag in ("h1", "h2", "h3") and cur
        target = FIRST_BLOCK_TARGET if not blocks else BLOCK_TARGET
        if starts_section or (cur and size + len(s.text) > min(target, max_chars)):
            flush()
        cur.append(s)
    flush()
    return blocks


def assemble(parts: PageParts, sel: Selection, *, mode: str, notice: str | None, cached: bool,
             max_tts_chars: int, map_id: str) -> dict:
    by_id = {s.id: s for s in parts.segments}
    chosen = [by_id[i] for i in sel.content_ids if i in by_id]
    blocks = build_blocks(chosen, max_tts_chars)
    total = sum(b["chars"] for b in blocks)
    minutes = max(1, math.ceil(total / CHARS_PER_MINUTE))
    tmpl = CONFIRM.get(sel.language, CONFIRM["en"])
    confirm = tmpl.format(topic=sel.topic.rstrip(" .।?!:;"), n=minutes, s="" if minutes == 1 else "s")
    nxt = None
    if sel.next_link:
        host = urlsplit(sel.next_link.url).netloc
        sample = None
        if host == SAMPLE_HOST:
            m = re.search(r"/samples/([a-z0-9\-]+)\.html$", urlsplit(sel.next_link.url).path)
            sample = m.group(1) if m else None
        nxt = {"url": sel.next_link.url, "label": sel.next_link.text, "confidence": round(sel.next_confidence, 2),
               "sample": sample}
    block_of: dict[str, int] = {}
    for bi, b in enumerate(blocks):
        for sid in b.pop("ids"):
            block_of[sid] = bi
    sections = [{"title": t, "block": block_of[f]} for t, f in sel.sections if f in block_of]
    cook = None
    if sel.steps:
        # Guided mode (cook-along grown up): the page's steps plus the timing they state in their own
        # words (reps, tempo, rest, breath counts, pauses). Deterministic; see guide.py.
        raw = [{"text": by_id[x["id"]].text, "seconds": x["seconds"], "check": x["check"], "anchor": by_id[x["id"]].anchor}
               for x in sel.steps if x["id"] in by_id]
        g = guide.build(parts.title or sel.topic, raw, bool(sel.materials_ids), sel.page_kind)
        cook = {"kind": g["kind"],
                "ingredients": [by_id[m].text for m in sel.materials_ids if m in by_id],
                "ingredient_anchors": [by_id[m].anchor for m in sel.materials_ids if m in by_id],
                "steps": g["steps"]}
    return {
        "sections": sections,
        "cook": cook,
        "mode": mode,
        "notice": notice,
        "cached": cached,
        "map_id": map_id,
        "language": sel.language,
        "title": parts.title,
        "topic": sel.topic,
        "summary": sel.summary,
        "page_kind": sel.page_kind,
        "confirm_line": confirm,
        "minutes": minutes,
        "blocks": blocks,
        "skipped": max(0, len(parts.segments) - len(chosen)),
        "truncated": parts.truncated,
        "next": nxt,
    }


def selection_to_cache(sel: Selection) -> bytes:
    return json.dumps({"content_ids": sel.content_ids,
                       "sections": [{"title": t, "first_id": f} for t, f in sel.sections],
                       "steps": sel.steps, "materials_ids": sel.materials_ids,
                       "next_link_id": sel.next_link.id if sel.next_link else "",
                       "next_confidence": sel.next_confidence, "language": sel.language,
                       "topic": sel.topic, "summary": sel.summary, "page_kind": sel.page_kind},
                      ensure_ascii=False).encode()


SUMMARY_SYSTEM_REF = (SUMMARY_SYSTEM, SUMMARY_SCHEMA)
FOCUS_SYSTEM_REF = (FOCUS_SYSTEM, FOCUS_SCHEMA)
_STOP = {"the", "and", "for", "with", "about", "only", "just", "read", "part", "parts", "please", "tell", "what",
         "how", "the", "me", "want", "hear", "this", "that", "from", "page", "पढ़ो", "सिर्फ", "केवल", "बारे",
         "में", "का", "की", "के", "फक्त", "वाचा", "बद्दल"}


def keyword_focus(content: list[Segment], ask: str) -> tuple[list[str], bool]:
    """Basic-mode focus: a heading whose words match pulls in its whole section; otherwise matching segments."""
    words = {w for w in re.findall(r"[^\W_]{3,}", ask.lower()) if w not in _STOP}
    if not words:
        return [], False
    ids: list[str] = []
    in_section = False
    for s in content:
        low = s.text.lower()
        hit = any(w in low or (len(w) > 4 and w[:-1] in low) for w in words)
        if s.tag in HEADING_TAGS:
            in_section = hit
            if hit:
                ids.append(s.id)
            continue
        if in_section or hit:
            ids.append(s.id)
    return ids, bool(ids)
