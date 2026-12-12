"""Guided mode: turn a page's steps into something a person can follow hands-free.

Cook-along grew into this. The same idea serves a recipe, a workout, a breathing practice, a
meditation and a sleep wind-down: the page's own steps, plus any timing the page itself states
(reps, sets, tempo, rest, breath counts, pauses), read by plain rules. Nothing here invents a
timing: a step without a number gets none, and the overlay's defaults are labelled as defaults the
person can change.

Pure functions, bounded input, no I/O. English, Hindi and Marathi.
"""
from __future__ import annotations

import re

MAX_STEP_CHARS = 2_000
MAX_REPS, MAX_SETS, MAX_CYCLES = 100, 20, 50
MAX_PHASE_S, MAX_REST_S, MAX_PAUSE_S = 60, 900, 1_800

KINDS = ("cook", "workout", "breathing", "meditation", "sleep", "steps")

_DEVA = str.maketrans("०१२३४५६७८९", "0123456789")
_WORDS = {
    # English
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
    "sixty": 60, "half": 0.5,
    # Hindi
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "छह": 6, "छः": 6, "सात": 7, "आठ": 8, "नौ": 9,
    "दस": 10, "बारह": 12, "पंद्रह": 15, "बीस": 20, "तीस": 30,
    # Marathi (एक, तीन, चार, सात, आठ are shared with Hindi)
    "दोन": 2, "पाच": 5, "सहा": 6, "नऊ": 9, "दहा": 10, "बारा": 12, "पंधरा": 15, "वीस": 20, "तीस ": 30,
}
_NUM = r"(\d+(?:\.\d+)?|" + "|".join(sorted((re.escape(w.strip()) for w in _WORDS), key=len, reverse=True)) + r")"
_SEC = r"(?:seconds?|secs?|s\b|counts?|सेकंड|सेकेंड|सेकंद|गिनती)"
_MIN = r"(?:minutes?|mins?|मिनट|मिनिटे|मिनिटं|मिनिट)"


def _num(tok: str) -> float:
    tok = tok.strip().lower().translate(_DEVA)
    try:
        return float(tok)
    except ValueError:
        return float(_WORDS.get(tok, 0))


def _clauses(text: str) -> list[str]:
    """Split a step into clauses, so 'breathe in for 4, hold for 7' keeps each number with its action."""
    return [c for c in re.split(r"[.;,।]|\b(?:then|and then|and|फिर|और|मग|आणि)\b", text) if c.strip()]


def _duration_in(clause: str) -> float:
    """Seconds named in one clause ('for 4 seconds', 'to a count of 7', '2 minutes', '७ सेकंद')."""
    m = re.search(_NUM + r"\s*(?:-|to|से)?\s*" + _MIN, clause, re.I)
    if m:
        return _num(m.group(1)) * 60
    m = re.search(_NUM + r"\s*" + _SEC, clause, re.I)
    if m:
        return _num(m.group(1))
    m = re.search(r"(?:count(?:ing)?\s+(?:of|to)|for)\s+" + _NUM + r"\b", clause, re.I)
    if m:
        return _num(m.group(1))
    return 0.0


_IN = re.compile(r"\b(inhale|breathe\s+in|breath\s+in|draw\s+(?:a\s+)?breath)|साँस\s*(?:अंदर|भीतर|लें|लीजिए)|सांस\s*(?:अंदर|भीतर|लें|लीजिए)|श्वास\s*(?:आत|घ्या)", re.I)
_OUT = re.compile(r"\b(exhale|breathe\s+out|breath\s+out|let\s+(?:the\s+)?(?:breath|air)\s+out)|साँस\s*(?:बाहर|छोड़)|सांस\s*(?:बाहर|छोड़)|श्वास\s*(?:बाहेर|सोड)", re.I)
_HOLD = re.compile(r"\b(hold|retain|keep\s+the\s+breath)|रोक|रोखून|रोखा|धरून\s*ठेवा", re.I)
_DOWN = re.compile(r"\b(lower|go\s+down|descend|bend\s+your\s+(?:elbows|knees))|नीचे|खाली", re.I)
_UP = re.compile(r"\b(push\s+(?:yourself\s+)?(?:back\s+)?up|press\s+(?:back\s+)?up|come\s+(?:back\s+)?up|rise|straighten)|ऊपर|वर\s*या", re.I)
_PAUSE_AT = re.compile(r"\b(pause|hold)\b[^.;,।]*\b(bottom|top)\b", re.I)
_REST = re.compile(r"\b(rest|recover|break)\b|आराम|विश्रांती", re.I)
_STAY = re.compile(r"\b(stay|remain|rest\s+here|sit\s+with|notice|let\s+yourself|keep\s+your\s+attention|for\s+a\s+while)\b|"
                   r"रुकें|ठहरें|रहने\s*दें|ध्यान\s*(?:रखें|दें)|ढीला\s*छोड़|थांबा|राहा|सैल\s*सोडा", re.I)
_SETS_REPS = re.compile(_NUM + r"\s*(?:sets?\s*(?:of|x|×)|x|×)\s*" + _NUM + r"(?:\s*(?:reps?|repetitions|times))?", re.I)
_REPS = re.compile(_NUM + r"\s*(?:reps?|repetitions|dips|push-?ups|squats|lunges|बार\s*करें)", re.I)
_BREATH_WORD = re.compile(r"\bbreath|साँस|सांस|श्वास", re.I)
_SIDES = re.compile(r"\b(each|both|per)\s+sides?\b|हर\s*तरफ़?|दोनों\s*तरफ़?|दोन्ही\s*बाजूं?नी", re.I)
_SETS = re.compile(_NUM + r"\s*(?:sets?|rounds?\s+of\s+\w+|सेट)", re.I)
_CYCLES = re.compile(r"(?:repeat\s+(?:this\s+)?(?:cycle\s+)?|for\s+)?" + _NUM + r"\s*(?:times|rounds?|cycles?|breaths?|बार|वेळा|फेरे)", re.I)


def plan_step(text: str) -> dict:
    """Timing a step states in its own words. Empty dict when it states none."""
    t = (text or "")[:MAX_STEP_CHARS]
    plan: dict = {}
    m = _SETS_REPS.search(t)
    if m:
        plan["sets"], plan["reps"] = int(min(MAX_SETS, _num(m.group(1)))), int(min(MAX_REPS, _num(m.group(2))))
    else:
        r = _REPS.search(t)
        if r:
            plan["reps"] = int(min(MAX_REPS, _num(r.group(1))))
        s = _SETS.search(t)
        if s:
            plan["sets"] = int(min(MAX_SETS, _num(s.group(1))))
    breath: dict = {}
    tempo: dict = {}
    for c in _clauses(t):
        secs = _duration_in(c)
        if _REST.search(c) and ("set" in c.lower() or "सेट" in c or plan.get("sets")) and secs:
            plan["rest"] = int(min(MAX_REST_S, secs))
            continue
        if _IN.search(c) and secs:
            breath.setdefault("in", secs)
        elif _OUT.search(c) and secs:
            breath.setdefault("out", secs)
        elif _HOLD.search(c) and secs and not _PAUSE_AT.search(c):
            if "in" in breath and "out" in breath:
                breath.setdefault("hold2", secs)
            elif "in" in breath or _BREATH_WORD.search(c):
                breath.setdefault("hold", secs)
            elif _DOWN.search(t) or _UP.search(t):
                tempo.setdefault("hold", secs)
            else:
                plan.setdefault("hold", int(min(MAX_PAUSE_S, secs)))     # a held stretch or pose
        elif _PAUSE_AT.search(c) and secs:
            tempo.setdefault("hold", secs)
        elif _DOWN.search(c) and secs:
            tempo.setdefault("down", secs)
        elif _UP.search(c) and secs:
            tempo.setdefault("up", secs)
        elif _STAY.search(c) and secs:
            plan.setdefault("pause", int(min(MAX_PAUSE_S, secs)))
    if breath:
        plan["breath"] = {k: round(min(MAX_PHASE_S, v), 1) for k, v in breath.items() if v > 0}
    if tempo:
        plan["tempo"] = {k: round(min(MAX_PHASE_S, v), 1) for k, v in tempo.items() if v > 0}
    if "hold" in plan and _SIDES.search(t):
        plan["sides"] = 2
    cyc = _CYCLES.search(t)
    if cyc and ("breath" in plan or _IN.search(t) or _OUT.search(t) or re.search(r"repeat|दोहरा|पुन्हा", t, re.I)):
        plan["cycles"] = int(min(MAX_CYCLES, _num(cyc.group(1))))
    return plan


_K = {
    "workout": re.compile(r"\b(reps?|sets?|workout|exercise|dips?|push-?ups?|squats?|lunges?|plank|triceps|biceps|"
                          r"warm-?up|cool-?down|muscles?)\b|व्यायाम|कसरत|दंड|बैठक", re.I),
    "breathing": re.compile(r"\b(breath\w*|inhale|exhale|pranayama)\b|प्राणायाम|साँस|सांस|श्वास", re.I),
    "meditation": re.compile(r"\b(meditat\w*|mindful\w*|body\s+scan|awareness)\b|ध्यान|मेडिटेशन", re.I),
    "sleep": re.compile(r"\b(sleep\w*|bedtime|wind[\s-]+down|insomnia|night\s+routine)\b|नींद|सोने|झोप", re.I),
    "cook": re.compile(r"\b(cook\w*|stir|heat|pan|bake|boil|fry|simmer|recipe|ingredients|salt|oil)\b|पकाएँ|भूनें|"
                       r"तेल|कढ़ाई|फोडणी|शिजव|परता", re.I),
}


def classify(title: str, steps: list[str], has_ingredients: bool, page_kind: str = "") -> str:
    """Which kind of guidance fits these steps. Scores the title (double) and the steps."""
    text = " ".join([title or "", title or ""] + [s[:400] for s in steps[:30]])
    plans = [plan_step(s) for s in steps[:30]]
    score = {k: len(rx.findall(text)) for k, rx in _K.items()}
    if any("reps" in p or "tempo" in p for p in plans):
        score["workout"] += 6
    if any("breath" in p for p in plans):
        score["breathing"] += 6
    if any("pause" in p for p in plans):
        score["meditation"] += 2
    if has_ingredients or page_kind == "recipe":
        score["cook"] += 6
    calm = score["breathing"] or score["meditation"] or any("pause" in p or "breath" in p for p in plans)
    if _K["sleep"].search(title or "") and calm:
        return "sleep"               # a bedtime practice: breathing or stillness, plus a sleep timer
    kind, best = max(score.items(), key=lambda kv: kv[1])
    return kind if best >= 2 else "steps"


def build(title: str, steps: list[dict], has_ingredients: bool, page_kind: str = "") -> dict:
    """steps: [{"text", "seconds", "check", "anchor"}] in page order. Returns {"kind", "steps"} where each
    step carries its plan, and consecutive breath phases spread over several list items are joined into
    one breathing step (they are one breath)."""
    kind = classify(title, [s["text"] for s in steps], has_ingredients, page_kind)
    out: list[dict] = []
    for s in steps:
        plan = plan_step(s["text"])
        step = {**s, "plan": plan, "anchors": [s.get("anchor", "")]}
        prev = out[-1] if out else None
        if (kind in ("breathing", "sleep", "meditation") and prev and "breath" in prev["plan"]
                and ("breath" in plan or ("cycles" in plan and len(plan) == 1))):
            merged = dict(prev["plan"].get("breath", {}))
            for k, v in plan.get("breath", {}).items():
                merged.setdefault(k, v)
            prev["plan"]["breath"] = merged
            if "cycles" in plan:
                prev["plan"]["cycles"] = plan["cycles"]
            prev["text"] = f"{prev['text']} {s['text']}"[:MAX_STEP_CHARS]
            prev["anchors"].append(s.get("anchor", ""))
            continue
        out.append(step)
    return {"kind": kind, "steps": out}
