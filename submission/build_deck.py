#!/usr/bin/env python3
"""Build Sutradhar submission deck: live phone captures -> self-contained deck.html -> sutradhar-deck.pdf.

Usage:
    .venv/bin/python submission/build_deck.py             # reuse cached screenshots, rebuild HTML + PDF
    .venv/bin/python submission/build_deck.py --force     # re-capture all live screenshots first
    .venv/bin/python submission/build_deck.py --shots-only
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SUB_DIR = ROOT / "submission"
SHOTS_DIR = SUB_DIR / "screenshots"
PREVIEWS_DIR = ROOT / "out" / "deck-previews"
TOKENS_PATH = ROOT / "design" / "tokens.json"
QA_PATH = SUB_DIR / "judges-qa.md"
FONTS_DIR = ROOT / "video" / "fonts"
DECK_HTML = SUB_DIR / "deck.html"
DECK_PDF = SUB_DIR / "sutradhar-deck.pdf"

BASE = "https://sutradhar-r4hz5pd4ra-el.a.run.app"
PHONE_VP = {"width": 390, "height": 844}
STATE_EXPR = "window.Sutradhar ? window.Sutradhar._state() : null"

HIT_JS = """(el) => {
  const r = el.getBoundingClientRect();
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  const root = el.getRootNode();
  const hit = root.elementFromPoint ? root.elementFromPoint(x, y) : document.elementFromPoint(x, y);
  return { x, y, ok: !!hit && (hit === el || el.contains(hit)) };
}"""


def log(msg: str) -> None:
    print(f"[deck] {msg}", flush=True)


def wait_state(page, expr: str, timeout: float = 20.0) -> bool:
    fn = f"() => {{ const s = {STATE_EXPR}; return !!s && ({expr}); }}"
    end = time.time() + timeout
    while time.time() < end:
        try:
            if page.evaluate(fn):
                return True
        except Exception:
            pass
        page.wait_for_timeout(120)
    return False


def tap(page, loc, tries: int = 12) -> None:
    loc.wait_for(state="visible", timeout=20000)
    for _ in range(tries):
        y0 = page.evaluate("() => scrollY")
        page.wait_for_timeout(120)
        if page.evaluate("() => scrollY") != y0:
            continue
        hit = loc.evaluate(HIT_JS)
        if hit["ok"]:
            page.mouse.click(hit["x"], hit["y"])
            return
        page.wait_for_timeout(180)
    loc.dispatch_event("click")


def new_phone_page(browser):
    ctx = browser.new_context(
        viewport=PHONE_VP,
        device_scale_factor=2,
        is_mobile=True,
        has_touch=True,
        reduced_motion="no-preference",
    )
    # Stub mic permission cleanly so guide modes never pop a permission toast during clean product captures
    ctx.add_init_script("""
      (() => {
        class FakeRec { constructor(){} start(){} abort(){} stop(){} }
        window.SpeechRecognition = FakeRec;
        window.webkitSpeechRecognition = FakeRec;
      })();
    """)
    return ctx, ctx.new_page()


def capture_screenshots(force: bool = False) -> None:
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    needed = ["orb", "asking", "reading", "cook", "workout", "breathing", "sleep", "hindi"]
    missing = [n for n in needed if force or not (SHOTS_DIR / f"{n}.png").is_file()]
    if not missing:
        log("All 8 live screenshots already cached (use --force to re-capture).")
        return

    log(f"Capturing live phone screenshots from {BASE}: {', '.join(missing)}")
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])

        # 1. Core news flow: orb, asking, reading
        if any(k in missing for k in ("orb", "asking", "reading")):
            ctx, page = new_phone_page(browser)
            page.goto(f"{BASE}/site/news-en", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(700)
            if "orb" in missing:
                page.screenshot(path=str(SHOTS_DIR / "orb.png"))
                log("  saved orb.png")
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("Timed out waiting for asking state on /site/news-en")
            page.wait_for_timeout(500)
            if "asking" in missing:
                page.screenshot(path=str(SHOTS_DIR / "asking.png"))
                log("  saved asking.png")
            if "reading" in missing:
                tap(page, page.locator("sutradhar-overlay .card button", has_text="Read it").first)
                if not wait_state(page, "s.phase === 'reading'", 20):
                    raise RuntimeError("Timed out waiting for reading state on /site/news-en")
                page.wait_for_timeout(1800)
                page.screenshot(path=str(SHOTS_DIR / "reading.png"))
                log("  saved reading.png")
            ctx.close()

        # 2. Cook with me timer
        if "cook" in missing:
            ctx, page = new_phone_page(browser)
            page.goto(f"{BASE}/site/recipe-en", wait_until="networkidle", timeout=30000)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("Timed out waiting for asking state on /site/recipe-en")
            tap(page, page.locator("sutradhar-overlay .card button", has_text="Cook with me").first)
            if not wait_state(page, "s.phase === 'cook'", 20):
                raise RuntimeError("Timed out waiting for cook state on /site/recipe-en")
            page.wait_for_timeout(500)
            tap(page, page.locator("sutradhar-overlay .card .cook-grid button", has_text="Next").first)
            start_btn = page.locator("sutradhar-overlay .card .start-timer")   # Cook with me: the cook starts the timer
            start_btn.wait_for(timeout=15000)
            page.wait_for_timeout(900)
            tap(page, start_btn)
            page.locator("sutradhar-overlay .card .timer").wait_for(timeout=15000)
            page.wait_for_timeout(1200)
            page.screenshot(path=str(SHOTS_DIR / "cook.png"))
            log("  saved cook.png")
            ctx.close()

        # 3. Workout rep pacer
        if "workout" in missing:
            ctx, page = new_phone_page(browser)
            page.goto(f"{BASE}/site/workout-en", wait_until="networkidle", timeout=30000)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("Timed out waiting for asking state on /site/workout-en")
            tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
            if not wait_state(page, "s.guide && s.guide.kind === 'workout'", 20):
                raise RuntimeError("Timed out waiting for workout guide on /site/workout-en")
            for _ in range(3):
                before = page.evaluate(STATE_EXPR)["guide"]["i"]
                page.wait_for_timeout(350)
                tap(page, page.locator("sutradhar-overlay .card button", has_text="Next").first)
                wait_state(page, f"s.guide && s.guide.i === {before + 1}", 8)
            if not wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'reps' && s.guide.run.n >= 2", 35):
                raise RuntimeError("Timed out waiting for workout rep pacer on /site/workout-en")
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS_DIR / "workout.png"))
            log("  saved workout.png")
            ctx.close()

        # 4. Breathing orb
        if "breathing" in missing:
            ctx, page = new_phone_page(browser)
            page.goto(f"{BASE}/site/breathing-en", wait_until="networkidle", timeout=30000)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("Timed out waiting for asking state on /site/breathing-en")
            tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
            if not wait_state(page, "s.guide && s.guide.kind === 'breathing'", 20):
                raise RuntimeError("Timed out waiting for breathing guide on /site/breathing-en")
            page.wait_for_timeout(350)
            tap(page, page.locator("sutradhar-overlay .card button", has_text="Next").first)
            if not wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'breath'", 20):
                raise RuntimeError("Timed out waiting for breathing phase on /site/breathing-en")
            page.wait_for_timeout(1500)
            page.screenshot(path=str(SHOTS_DIR / "breathing.png"))
            log("  saved breathing.png")
            ctx.close()

        # 5. Sleep wind-down
        if "sleep" in missing:
            ctx, page = new_phone_page(browser)
            page.goto(f"{BASE}/site/sleep-hi", wait_until="networkidle", timeout=30000)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("Timed out waiting for asking state on /site/sleep-hi")
            tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
            if not wait_state(page, "s.guide && s.guide.kind === 'sleep' && s.guide.sleepEnd > 0", 20):
                raise RuntimeError("Timed out waiting for sleep guide on /site/sleep-hi")
            page.wait_for_timeout(600)
            page.screenshot(path=str(SHOTS_DIR / "sleep.png"))
            log("  saved sleep.png")
            ctx.close()

        # 6. Hindi reading
        if "hindi" in missing:
            ctx, page = new_phone_page(browser)
            page.goto(f"{BASE}/site/article-hi", wait_until="networkidle", timeout=30000)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("Timed out waiting for asking state on /site/article-hi")
            tap(page, page.locator("sutradhar-overlay .card button").first)
            if not wait_state(page, "s.phase === 'reading'", 20):
                raise RuntimeError("Timed out waiting for reading state on /site/article-hi")
            page.wait_for_timeout(1400)
            page.screenshot(path=str(SHOTS_DIR / "hindi.png"))
            log("  saved hindi.png")
            ctx.close()

        browser.close()


def b64_uri(path: Path, mime: str) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"Required asset missing: {path}")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def parse_qa(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Missing judges Q&A source: {path}")
    text = path.read_text(encoding="utf-8")
    group = ""
    items: list[dict[str, str]] = []
    cur_q = ""
    cur_a: list[str] = []

    def flush() -> None:
        nonlocal cur_q, cur_a
        if cur_q:
            ans = " ".join(cur_a).strip()
            # Keep inline markdown clean for HTML
            ans = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(ans))
            ans = re.sub(r"`(.+?)`", r"<code>\1</code>", ans)
            items.append({"group": group, "q": cur_q, "a": ans})
            cur_q, cur_a = "", []

    for line in text.splitlines():
        s = line.strip()
        if s.startswith("## "):
            flush()
            group = s[3:].strip()
            group = re.sub(r"\s*\(.*?\)", "", group).strip()
        elif s.startswith("### "):
            flush()
            cur_q = re.sub(r"^\d+\.\s*", "", s[4:].strip())
            cur_q = re.sub(r"\s*\*\(.*?\)\*", "", cur_q).strip()
        elif s and not s.startswith("#") and s != "---" and cur_q:
            cur_a.append(s)
    flush()
    if len(items) < 18:
        raise RuntimeError(f"Expected >=18 Q&A items in {path}, found {len(items)}")
    return items


def shot_jpeg_uri(name: str, crop: tuple[float, float] | None = None, width: int = 520) -> str:
    """Screenshot as a compact JPEG data URI (keeps the PDF small). crop = (top, bottom) as fractions of the height."""
    from io import BytesIO
    from PIL import Image
    im = Image.open(SHOTS_DIR / f"{name}.png").convert("RGB")
    if crop:
        w, h = im.size
        im = im.crop((0, int(h * crop[0]), w, int(h * crop[1])))
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    buf = BytesIO()
    im.save(buf, "JPEG", quality=84, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def build_html() -> None:
    """13 Dec rework: nine calm slides. Editorial type (Fraunces + Noto Sans), one accent, rules instead of cards.
    Every claim comes from docs/FACTS.md; roadmap items say so on the slide. Judges' Q&A lives in submission/judges-qa.md."""
    tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
    c = tokens["global"]["color"]
    paper, ink, ink2, mute, rule = c["paper-50"], c["ink-950"], c["ink-700"], c["ink-500"], c["ink-100"]
    accent = c["amber-600"]

    fonts = {
        "reg": b64_uri(FONTS_DIR / "NotoSans-Regular.ttf", "font/ttf"),
        "semi": b64_uri(FONTS_DIR / "NotoSans-SemiBold.ttf", "font/ttf"),
        "dreg": b64_uri(FONTS_DIR / "NotoSansDevanagari-Regular.ttf", "font/ttf"),
        "dsemi": b64_uri(FONTS_DIR / "NotoSansDevanagari-SemiBold.ttf", "font/ttf"),
        "serif": b64_uri(FONTS_DIR / "Fraunces-VF.ttf", "font/ttf"),
        "serif_i": b64_uri(FONTS_DIR / "Fraunces-Italic-VF.ttf", "font/ttf"),
    }
    full = {n: shot_jpeg_uri(n) for n in ("reading", "orb", "asking", "cook", "workout", "breathing", "sleep", "hindi")}

    total = 9

    def foot(n: int, note: str = "") -> str:
        return f'<div class="foot"><span>{note}</span><span>Sutradhar &nbsp;·&nbsp; {n} / {total}</span></div>'

    def phone(uri: str, h: int, cap: str = "") -> str:
        cap_html = f'<figcaption>{cap}</figcaption>' if cap else ""
        return f'<figure class="ph"><img src="{uri}" style="height:{h}px;">{cap_html}</figure>'

    css = f"""
@font-face {{ font-family:'Noto Sans'; font-weight:400; src:url('{fonts['reg']}') format('truetype'); }}
@font-face {{ font-family:'Noto Sans'; font-weight:600; src:url('{fonts['semi']}') format('truetype'); }}
@font-face {{ font-family:'Noto Sans Devanagari'; font-weight:400; src:url('{fonts['dreg']}') format('truetype'); }}
@font-face {{ font-family:'Noto Sans Devanagari'; font-weight:600; src:url('{fonts['dsemi']}') format('truetype'); }}
@font-face {{ font-family:'Fraunces'; font-weight:100 900; font-style:normal; src:url('{fonts['serif']}') format('truetype'); }}
@font-face {{ font-family:'Fraunces'; font-weight:100 900; font-style:italic; src:url('{fonts['serif_i']}') format('truetype'); }}
@page {{ size:13.333in 7.5in; margin:0; }}
* {{ box-sizing:border-box; margin:0; padding:0; }}
html, body {{ background:{paper}; }}
body {{ font-family:'Noto Sans','Noto Sans Devanagari',sans-serif; color:{ink}; -webkit-print-color-adjust:exact; print-color-adjust:exact; }}
.slide {{ width:1280px; height:720px; position:relative; overflow:hidden; background:{paper}; padding:64px 80px 0 80px; page-break-after:always; break-after:page; }}
.slide.dark {{ background:{ink}; color:#fff; }}
.serif, h1, h2 {{ font-family:'Fraunces','Noto Sans Devanagari',serif; font-variation-settings:'SOFT' 50,'WONK' 0; font-optical-sizing:auto; font-weight:420; letter-spacing:-0.015em; }}
h1 {{ font-size:84px; line-height:1.0; }}
h2 {{ font-size:46px; line-height:1.1; margin-bottom:14px; max-width:1120px; }}
.k {{ font-size:15px; color:{accent}; margin-bottom:16px; letter-spacing:0.02em; }}
.dark .k {{ color:{c['amber-400']}; }}
.lead {{ font-size:21px; line-height:1.5; color:{ink2}; max-width:760px; }}
.dark .lead {{ color:{c['ink-200']}; }}
p, li {{ font-size:18px; line-height:1.5; color:{ink2}; }}
.dark p, .dark li {{ color:{c['ink-200']}; }}
b {{ font-weight:600; color:{ink}; }}
.dark b {{ color:#fff; }}
.muted {{ color:{mute}; }}
.foot {{ position:absolute; left:80px; right:80px; bottom:26px; display:flex; justify-content:space-between; font-size:12.5px; color:{mute}; }}
.dark .foot {{ color:{c['ink-300']}; }}
.ph {{ display:inline-block; text-align:center; }}
.ph img {{ display:block; border-radius:18px; border:1px solid {rule}; box-shadow:0 14px 34px rgba(11,13,16,0.12); }}
.ph figcaption {{ font-size:14.5px; color:{ink2}; margin-top:12px; line-height:1.4; max-width:210px; margin-left:auto; margin-right:auto; }}
.cols {{ display:flex; gap:56px; }}
.rule {{ border-top:1px solid {rule}; }}
.dark .rule {{ border-color:rgba(255,255,255,0.16); }}
.person {{ padding:18px 0; border-top:1px solid {rule}; display:flex; gap:28px; }}
.person .n {{ width:200px; flex:none; }}
.person .n .serif {{ font-size:28px; }}
.person .n div:last-child {{ font-size:14.5px; color:{mute}; margin-top:2px; }}
table {{ border-collapse:collapse; width:100%; }}
td, th {{ text-align:left; font-size:16.5px; padding:13px 14px 13px 0; border-top:1px solid {rule}; vertical-align:top; color:{ink2}; }}
th {{ font-weight:400; font-size:14px; color:{mute}; border-top:none; padding-bottom:8px; }}
td:first-child {{ color:{ink}; width:300px; }}
td.us {{ color:{ink}; font-weight:600; }}
.num {{ font-family:'Fraunces',serif; font-size:72px; font-weight:400; line-height:1; color:{ink}; }}
.stat p {{ font-size:17px; margin-top:10px; }}
.tag {{ font-size:13px; color:{mute}; }}
.note {{ border-left:3px solid {accent}; padding:4px 0 4px 18px; }}
ul {{ list-style:none; }}
.big li {{ font-size:19.5px; padding:9px 0; }}
li {{ padding:7px 0; }}
a {{ color:inherit; text-decoration:none; }}
"""

    s1 = f"""
<section class="slide" style="padding-top:84px;">
  <div class="cols" style="justify-content:space-between;">
    <div style="width:700px;">
      <div class="k">Build with Google Gemini &nbsp;·&nbsp; Team RyuksOne</div>
      <h1>Sutradhar</h1>
      <div class="serif" style="font-size:36px;line-height:1.2;margin:22px 0 26px 0;color:{ink};">People write for readers.<br><span style="color:{accent};">Sutradhar brings the readers back.</span></div>
      <p class="lead">A small glass orb that reads any web page aloud, on the page itself. It asks what you want first, lights each line as it reads, and skips the clutter. In English, हिन्दी and मराठी.</p>
      <div style="margin-top:34px;" class="rule"></div>
      <p style="margin-top:16px;font-size:16.5px;"><span class="muted">Try it, no install &nbsp;</span> <b>sutradhar-r4hz5pd4ra-el.a.run.app</b></p>
      <p style="font-size:16.5px;"><span class="muted">Code &nbsp;</span> github.com/ryuksays/sutradhar</p>
    </div>
    <div style="margin-top:-24px;">{phone(full['reading'], 560)}</div>
  </div>
  {foot(1)}
</section>"""

    s2 = f"""
<section class="slide">
  <div class="k">Why we built it</div>
  <h2>Every page was written for someone. Some of them can't read it off a screen.</h2>
  <p class="lead" style="margin-bottom:24px;">Writers lose readers to tired eyes, busy hands and the wrong language. We designed for three people:</p>
  <div class="person"><div class="n"><div class="serif">Shanta, 68</div><div>low vision</div></div>
    <p>Reads the news at night. Long, cluttered pages tire her eyes; small buttons and pop-ups get in the way.</p></div>
  <div class="person"><div class="n"><div class="serif">Rahul, 34</div><div>hands busy</div></div>
    <p>Cooks with flour on his hands and works out mid-set. He can't scroll to the next step.</p></div>
  <div class="person"><div class="n"><div class="serif">Priya, 27</div><div>on a crowded train</div></div>
    <p>Wants Hindi and Marathi articles read in a natural voice, not English text-to-speech stretched over Hindi.</p></div>
  <div class="rule" style="margin-top:4px;"></div>
  <p class="muted" style="font-size:14px;margin-top:12px;">2.2 billion people live with a near or distance vision impairment (WHO). 528 million speak Hindi and 83 million Marathi as a first language (Census of India 2011).</p>
  {foot(2)}
</section>"""

    s3 = f"""
<section class="slide">
  <div class="k">What's wrong with reading aloud today</div>
  <h2>Most read-aloud is still dictation.</h2>
  <p class="lead" style="margin-bottom:26px;">It starts at the top and reads everything: menus, ads, comments. And the voices lag and sound flat. Sutradhar reads like a person would, with better Google voices.</p>
  <table>
    <tr><th></th><th>Screen reader</th><th>Listen button</th><th style="color:{accent};">Sutradhar</th></tr>
    <tr><td>Asks what you want first</td><td>No</td><td>No, reads the whole article</td><td class="us">Yes: read, summary, one part</td></tr>
    <tr><td>Skips menus, ads and comments</td><td>Reads them out</td><td>Some do, in a reader view</td><td class="us">Yes, dims them on the page</td></tr>
    <tr><td>Shows where it is reading</td><td>Focus box</td><td>Some do</td><td class="us">Lights each line on the real page</td></tr>
    <tr><td>Guides cooking, workouts, breathing</td><td>No</td><td>No</td><td class="us">Yes, from the page's own words</td></tr>
    <tr><td>Hindi and Marathi</td><td>Device voices</td><td>Varies</td><td class="us">Google Chirp 3 HD voices</td></tr>
  </table>
  <p class="muted" style="font-size:13.5px;margin-top:14px;">Fair baseline: Chrome's built-in Listen is free in many languages, and Speechify skips clutter well. Details in docs/COMPETITION.md.</p>
  {foot(3)}
</section>"""

    s4 = f"""
<section class="slide">
  <div class="k">How it feels</div>
  <h2>Tap. It asks. It reads on the page itself.</h2>
  <p class="lead">Nothing leaves the page until you tap the orb.</p>
  <div class="cols" style="gap:70px;margin-top:22px;justify-content:center;">
    {phone(full['orb'], 400, '<b>1.</b> The orb waits at the edge. Drag it either side.')}
    {phone(full['asking'], 400, '<b>2.</b> “About 3 minutes. Shall I read it?” Read, summary or one part.')}
    {phone(full['reading'], 400, '<b>3.</b> Each line lights up as it is read. Clutter dims.')}
  </div>
  {foot(4, 'Real captures from the live link')}
</section>"""

    s5 = f"""
<section class="slide">
  <div class="k">Hands-free guides</div>
  <h2>When your hands are busy, it guides you.</h2>
  <p class="lead">Steps, counts and timers come from the page's own words. Say “next”, “wait” or “slower”.</p>
  <div class="cols" style="gap:44px;margin-top:22px;justify-content:center;">
    {phone(full['cook'], 380, '<b>Cook with me.</b> One step at a time, timers you start.')}
    {phone(full['workout'], 380, '<b>Workout.</b> Counts reps, remembers your pace.')}
    {phone(full['breathing'], 380, '<b>Breathing.</b> A counted 4-7-8 rhythm.')}
    {phone(full['sleep'], 380, '<b>Sleep.</b> Soft sounds and a 15-minute fade.')}
  </div>
  {foot(5)}
</section>"""

    s6 = f"""
<section class="slide">
  <div class="k">How Google's tools are used</div>
  <h2>Gemini picks what to read. It never rewrites the page.</h2>
  <div class="cols" style="margin-top:20px;gap:60px;">
    <div style="width:600px;">
      <ul>
        <li><b>1. Split.</b> The server cuts the page into numbered parts. Password forms are dropped.</li>
        <li><b>2. Understand once.</b> Gemini returns only part numbers: what to read, what to skip, sections, next page, recipe steps and timings.</li>
        <li><b>3. Check.</b> Every number and cue is checked against the page, so nothing is invented. The plan is cached.</li>
        <li><b>4. Speak.</b> Google Chirp 3 HD voices read the page's own words in English, Hindi and Marathi.</li>
      </ul>
    </div>
    <div style="width:440px;" class="note">
      <p style="font-size:15px;color:{mute};margin-bottom:6px;">Honest status, 13 Dec 2026</p>
      <p style="font-size:16.5px;">The live link runs on <b>basic mode</b> (fixed rules, no AI) because Gemini calls are blocked by billing on our new account. <b>Chirp 3 HD is live.</b> When Gemini is funded, one setting turns on smart mode. No code change.</p>
      <p style="font-size:15px;margin-top:12px;color:{mute};">Models: gemini-3.5-flash-lite for the page map; all model names are settings.</p>
    </div>
  </div>
  {foot(6, 'Cloud Run, Mumbai (asia-south1)')}
</section>"""

    s7 = f"""
<section class="slide">
  <div class="k">Trust</div>
  <h2>Never silent. Nothing kept. Tested on every change.</h2>
  <div class="cols" style="gap:84px;margin:50px 0 46px 0;">
    <div class="stat"><div class="num">157</div><p>server tests</p></div>
    <div class="stat"><div class="num">156</div><p>checks in real Chrome,<br>6 screen widths</p></div>
    <div class="stat"><div class="num">10 / 10</div><p>real websites read<br>in basic mode</p></div>
    <div class="stat"><div class="num">₹0</div><p>spend today: voice stays<br>inside Google's free tier</p></div>
  </div>
  <div class="rule"></div>
  <ul style="margin-top:14px;max-width:1080px;" class="big">
    <li><b>Never silent.</b> If one voice fails, the next takes over: Gemini voice, stored clips, Chirp 3 HD, then the device's own voice. The pill says which one is speaking.</li>
    <li><b>Private by default.</b> Quiet until tapped. Pasted text is never stored. On WhatsApp Web, mail and banking it reads only what you select, on the device.</li>
  </ul>
  {foot(7)}
</section>"""

    s8 = f"""
<section class="slide">
  <div class="k">Today and next</div>
  <h2>Live today on the web. Students and PDFs next.</h2>
  <div class="cols" style="gap:70px;margin-top:22px;">
    <div style="width:480px;">
      <p class="tag" style="margin-bottom:6px;">BUILT AND LIVE</p>
      <div class="rule"></div>
      <ul class="big">
        <li><b>Web link.</b> Any phone or computer browser, no install. 14 sample sites, or paste your own link.</li>
        <li><b>Chrome extension.</b> The same orb on any desktop site.</li>
        <li><b>Free for readers.</b> No ads, no data selling.</li>
      </ul>
    </div>
    <div style="width:520px;">
      <p class="tag" style="margin-bottom:6px;">ROADMAP, NOT BUILT YET</p>
      <div class="rule"></div>
      <ul class="big">
        <li><b>PDFs and research papers for students.</b> Read a paper aloud section by section, and ask what a part means.</li>
        <li><b>Android app.</b> The orb over any app. iPhone through a Safari extension and the Share sheet.</li>
        <li><b>A voice that acts.</b> Beyond reading: pause a video, summarise, scroll, take a snapshot, dial a number, across apps.</li>
        <li><b>Sites plan.</b> Writers and publishers add the orb with one script. To be tested.</li>
      </ul>
    </div>
  </div>
  <p class="serif" style="position:absolute;left:80px;bottom:74px;font-size:26px;color:{ink};">Next for students: the paper you have to read tonight, read to you, one section at a time.</p>
  {foot(8)}
</section>"""

    s9 = f"""
<section class="slide dark" style="padding-top:110px;">
  <div class="serif" style="font-size:72px;line-height:1.05;">Sutradhar</div>
  <div class="serif" style="font-size:36px;line-height:1.25;margin:20px 0 54px 0;color:{c['ink-200']};">The storyteller for any web page.</div>
  <div class="rule" style="width:900px;"></div>
  <p style="font-size:19px;margin-top:20px;"><span style="display:inline-block;width:190px;" class="muted">Try it</span><b>sutradhar-r4hz5pd4ra-el.a.run.app</b></p>
  <p style="font-size:19px;"><span style="display:inline-block;width:190px;" class="muted">Code</span>github.com/ryuksays/sutradhar</p>
  <p style="font-size:19px;"><span style="display:inline-block;width:190px;" class="muted">Judges' Q&amp;A</span>submission/judges-qa.md in the repo</p>
  <p style="font-size:19px;"><span style="display:inline-block;width:190px;" class="muted">Team</span>RyuksOne. Mohanish Ingole, 10+ years in paid media</p>
  {foot(9, 'Built with Google Gemini')}
</section>"""

    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Sutradhar</title><style>{css}</style></head>
<body>{s1}{s2}{s3}{s4}{s5}{s6}{s7}{s8}{s9}</body></html>
"""
    DECK_HTML.write_text(doc, encoding="utf-8")
    log(f"Wrote {DECK_HTML} ({DECK_HTML.stat().st_size // 1024} KB)")


def export_pdf_and_check() -> None:
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5)
        page.goto(DECK_HTML.as_uri(), wait_until="networkidle")
        page.evaluate("() => document.fonts.ready")
        page.wait_for_timeout(300)

        # Automated layout checks: slide overflow, qa-card clipping, and minimum font size (>=12px at 1280w = >=18px at 1920w)
        report = page.evaluate("""() => {
          const slides = [...document.querySelectorAll('.slide')];
          return slides.map((s, idx) => {
            const overflowY = s.scrollHeight - s.clientHeight;
            const overflowX = s.scrollWidth - s.clientWidth;
            const clippedCards = [...s.querySelectorAll('.qa-card')].filter(c => c.scrollHeight - c.clientHeight > 2).length;
            let minPx = 999;
            let minEl = '';
            for (const el of s.querySelectorAll('*')) {
              const txt = [...el.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent.trim()).join('');
              if (!txt) continue;
              const px = parseFloat(getComputedStyle(el).fontSize);
              if (px < minPx) { minPx = px; minEl = el.className || el.tagName; }
            }
            return { slide: idx + 1, overflowX, overflowY, clippedCards, minPx: Math.round(minPx * 10) / 10, minEl };
          });
        }""")
        bad = []
        for r in report:
            ok = r["overflowX"] <= 1 and r["overflowY"] <= 1 and r["clippedCards"] == 0 and r["minPx"] >= 11.9
            status = "PASS" if ok else "FAIL"
            log(f"  Slide {r['slide']:2d}: {status} overflow=({r['overflowX']},{r['overflowY']}) clippedCards={r['clippedCards']} minFont={r['minPx']}px ({r['minPx']*1.5:.1f}px@1920w) [{r['minEl']}]")
            if not ok:
                bad.append(r)

        # Save per-slide PNG previews at 100% (1920x1080) and 50% (960x540) zoom for visual verification
        for idx, slide in enumerate(page.locator(".slide").all(), start=1):
            slide.screenshot(path=str(PREVIEWS_DIR / f"slide-{idx:02d}-100.png"))

        page50 = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=0.75)
        page50.goto(DECK_HTML.as_uri(), wait_until="networkidle")
        page50.evaluate("() => document.fonts.ready")
        page50.wait_for_timeout(200)
        for idx, slide in enumerate(page50.locator(".slide").all(), start=1):
            slide.screenshot(path=str(PREVIEWS_DIR / f"slide-{idx:02d}-50.png"))
        page50.close()

        page.pdf(
            path=str(DECK_PDF),
            width="13.333in",
            height="7.5in",
            print_background=True,
            margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
            prefer_css_page_size=True,
        )
        browser.close()

    log(f"Wrote {DECK_PDF} ({DECK_PDF.stat().st_size // 1024} KB)")
    if bad:
        raise RuntimeError(f"Deck layout checks failed on slides: {[b['slide'] for b in bad]}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Sutradhar submission deck HTML and PDF")
    ap.add_argument("--force", action="store_true", help="Re-capture live screenshots even if cached")
    ap.add_argument("--shots-only", action="store_true", help="Capture live screenshots only")
    args = ap.parse_args()

    capture_screenshots(force=args.force)
    if args.shots_only:
        return 0
    build_html()
    export_pdf_and_check()
    return 0


if __name__ == "__main__":
    sys.exit(main())
