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


def build_html() -> None:
    tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
    c = tokens["global"]["color"]
    qa_items = parse_qa(QA_PATH)

    # Embed fonts so deck.html is 100% self-contained
    font_reg = b64_uri(FONTS_DIR / "NotoSans-Regular.ttf", "font/ttf")
    font_semi = b64_uri(FONTS_DIR / "NotoSans-SemiBold.ttf", "font/ttf")
    font_dev_reg = b64_uri(FONTS_DIR / "NotoSansDevanagari-Regular.ttf", "font/ttf")
    font_dev_semi = b64_uri(FONTS_DIR / "NotoSansDevanagari-SemiBold.ttf", "font/ttf")

    shots = {
        name: b64_uri(SHOTS_DIR / f"{name}.png", "image/png")
        for name in ("orb", "asking", "reading", "cook", "workout", "breathing", "sleep", "hindi")
    }

    def qa_cards_html(slice_items: list[dict[str, str]], start_idx: int) -> str:
        parts = []
        for idx, item in enumerate(slice_items, start=start_idx):
            q_html = re.sub(r"`(.+?)`", r"<code>\1</code>", html.escape(item["q"]))
            parts.append(
                f"""<div class="qa-card">
                  <div class="qa-head">
                    <span class="qa-tag">{html.escape(item['group'])}</span>
                    <span class="qa-num">Q{idx}</span>
                  </div>
                  <div class="qa-q">{q_html}</div>
                  <div class="qa-a">{item['a']}</div>
                </div>"""
            )
        return "\n".join(parts)

    qa_a = qa_cards_html(qa_items[:10], 1)
    qa_b = qa_cards_html(qa_items[10:20], 11)

    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Sutradhar — Submission Deck</title>
<style>
@font-face {{
  font-family: 'Noto Sans';
  font-style: normal;
  font-weight: 400;
  src: url('{font_reg}') format('truetype');
}}
@font-face {{
  font-family: 'Noto Sans';
  font-style: normal;
  font-weight: 600;
  src: url('{font_semi}') format('truetype');
}}
@font-face {{
  font-family: 'Noto Sans Devanagari';
  font-style: normal;
  font-weight: 400;
  src: url('{font_dev_reg}') format('truetype');
}}
@font-face {{
  font-family: 'Noto Sans Devanagari';
  font-style: normal;
  font-weight: 600;
  src: url('{font_dev_semi}') format('truetype');
}}

:root {{
  --ink-950: {c['ink-950']};
  --ink-900: {c['ink-900']};
  --ink-800: {c['ink-800']};
  --ink-700: {c['ink-700']};
  --ink-500: {c['ink-500']};
  --ink-300: {c['ink-300']};
  --ink-200: {c['ink-200']};
  --ink-100: {c['ink-100']};
  --paper-50: {c['paper-50']};
  --white: {c['white']};
  --amber-300: {c['amber-300']};
  --amber-400: {c['amber-400']};
  --amber-600: {c['amber-600']};
  --amber-900: {c['amber-900']};
  --mint-700: {c['mint-700']};
  --mint-300: {c['mint-300']};
  --sky-700: {c['sky-700']};
  --coral-700: {c['coral-700']};
  --glass-bg: rgba(18, 20, 24, 0.90);
  --glass-rim: rgba(255, 255, 255, 0.16);
  --font-ui: 'Noto Sans', 'Noto Sans Devanagari', system-ui, -apple-system, sans-serif;
}}

@page {{
  size: 13.333in 7.5in;
  margin: 0;
}}

* {{ box-sizing: border-box; margin: 0; padding: 0; }}

html, body {{
  background: #E5E3DE;
  font-family: var(--font-ui);
  color: var(--ink-950);
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}}

/* Slide container: 1280 x 720 CSS px (scales 1.5x to 1920x1080; 12px here = 18px at 1920w) */
.slide {{
  width: 1280px;
  height: 720px;
  background: var(--paper-50);
  position: relative;
  overflow: hidden;
  padding: 46px 60px 44px 60px;
  display: flex;
  flex-direction: column;
  page-break-after: always;
  break-after: page;
  border-bottom: 1px solid rgba(11, 13, 16, 0.06);
}}
.slide:last-child {{ page-break-after: auto; break-after: auto; }}

/* Subtle warm amber thread top accent */
.slide::before {{
  content: "";
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 4px;
  background: linear-gradient(90deg, var(--amber-600) 0%, var(--amber-400) 35%, rgba(242,181,68,0.12) 100%);
}}

/* Header & Footer */
.top-meta {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
}}
.kicker {{
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.10em;
  text-transform: uppercase;
  color: var(--amber-600);
}}
.badge {{
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 12px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 600;
  background: rgba(194, 124, 14, 0.10);
  color: var(--amber-900);
  border: 1px solid rgba(194, 124, 14, 0.28);
}}
.badge-dark {{
  background: var(--glass-bg);
  color: var(--white);
  border: 1px solid var(--glass-rim);
}}
.badge-dot {{
  width: 7px; height: 7px; border-radius: 50%;
  background: var(--amber-400);
}}

h1 {{
  font-size: 48px;
  line-height: 1.12;
  font-weight: 600;
  letter-spacing: -0.025em;
  color: var(--ink-950);
}}
h2 {{
  font-size: 34px;
  line-height: 1.18;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--ink-950);
  margin-bottom: 8px;
}}
.subtitle {{
  font-size: 18px;
  line-height: 1.45;
  color: var(--ink-500);
  max-width: 820px;
}}
.amber-rule {{
  width: 56px;
  height: 3px;
  background: var(--amber-600);
  border-radius: 99px;
  margin: 16px 0;
}}

.foot {{
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--ink-100);
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12.5px;
  color: var(--ink-500);
}}
.foot strong {{ color: var(--ink-900); font-weight: 600; }}

/* Phone frame */
.phone-frame {{
  background: var(--ink-950);
  padding: 8px;
  border-radius: 26px;
  box-shadow: 0 22px 44px rgba(11, 13, 16, 0.18), 0 4px 12px rgba(11, 13, 16, 0.10);
  border: 1px solid rgba(255,255,255,0.14);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}}
.phone-frame img {{
  display: block;
  border-radius: 19px;
  object-fit: cover;
  object-position: top center;
}}

/* Slide 1: Hero */
.hero-grid {{
  display: grid;
  grid-template-columns: 1.25fr 0.75fr;
  gap: 48px;
  align-items: center;
  flex: 1;
}}
.hero-brand {{
  display: inline-flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 20px;
}}
.orb-mark {{
  width: 36px; height: 36px; border-radius: 50%;
  background: radial-gradient(circle at 35% 30%, #3A404B, #121418 70%);
  border: 1.5px solid rgba(242, 181, 68, 0.65);
  box-shadow: 0 0 0 4px rgba(242, 181, 68, 0.14), 0 6px 16px rgba(11, 13, 16, 0.22);
  display: flex; align-items: center; justify-content: center;
}}
.orb-mark::after {{
  content: "";
  width: 10px; height: 10px; border-radius: 50%;
  background: var(--amber-400);
}}
.hero-lead {{
  font-size: 21px;
  line-height: 1.5;
  color: var(--ink-700);
  margin: 18px 0 28px 0;
  max-width: 620px;
}}
.hero-pill-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 28px;
}}
.lang-pill {{
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 999px;
  padding: 7px 16px;
  font-size: 14px;
  font-weight: 600;
  color: var(--ink-900);
}}
.link-box {{
  display: inline-flex;
  align-items: center;
  gap: 14px;
  background: var(--glass-bg);
  color: var(--white);
  padding: 13px 20px;
  border-radius: 14px;
  border: 1px solid var(--glass-rim);
  box-shadow: 0 12px 28px rgba(11,13,16,0.16);
}}
.link-box .lbl {{
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--amber-300);
  font-weight: 600;
}}
.link-box .url {{
  font-size: 15.5px;
  font-weight: 600;
  color: var(--white);
}}
.hero-visual {{
  display: flex;
  justify-content: center;
  align-items: center;
  position: relative;
}}
.hero-glow {{
  position: absolute;
  width: 340px; height: 340px; border-radius: 50%;
  background: radial-gradient(circle, rgba(242,181,68,0.22) 0%, rgba(242,181,68,0) 70%);
  z-index: 0;
}}
.hero-visual .phone-frame {{ position: relative; z-index: 1; }}
.hero-visual .phone-frame img {{ width: 228px; height: 494px; }}

/* Slide 2: Personas */
.cards-3 {{
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 24px;
  margin-top: 26px;
  flex: 1;
  align-items: stretch;
}}
.persona-card {{
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 20px;
  padding: 28px 26px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  box-shadow: 0 4px 18px rgba(11, 13, 16, 0.04);
}}
.persona-top {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18px;
}}
.persona-avatar {{
  width: 48px; height: 48px; border-radius: 14px;
  background: rgba(194, 124, 14, 0.12);
  color: var(--amber-900);
  display: flex; align-items: center; justify-content: center;
  font-size: 20px; font-weight: 600;
  border: 1px solid rgba(194, 124, 14, 0.25);
}}
.persona-age {{
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-500);
  background: var(--paper-50);
  border: 1px solid var(--ink-100);
  border-radius: 999px;
  padding: 4px 12px;
}}
.persona-name {{
  font-size: 24px;
  font-weight: 600;
  color: var(--ink-950);
  margin-bottom: 6px;
}}
.persona-moment {{
  font-size: 13.5px;
  font-weight: 600;
  color: var(--amber-600);
  text-transform: uppercase;
  letter-spacing: 0.06em;
  margin-bottom: 14px;
}}
.persona-line {{
  font-size: 17px;
  line-height: 1.5;
  color: var(--ink-700);
}}
.persona-need {{
  margin-top: 22px;
  padding-top: 16px;
  border-top: 1px solid var(--ink-100);
  font-size: 14px;
  font-weight: 600;
  color: var(--ink-900);
}}

/* Slide 3: Audience metrics */
.stat-card {{
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 20px;
  padding: 28px 26px;
  display: flex;
  flex-direction: column;
  box-shadow: 0 4px 18px rgba(11, 13, 16, 0.04);
}}
.stat-card.dark {{
  background: var(--glass-bg);
  color: var(--white);
  border-color: var(--glass-rim);
}}
.stat-num {{
  font-size: 52px;
  font-weight: 600;
  letter-spacing: -0.03em;
  line-height: 1.05;
  color: var(--amber-600);
  margin-bottom: 10px;
}}
.stat-card.dark .stat-num {{ color: var(--amber-400); }}
.stat-title {{
  font-size: 19px;
  font-weight: 600;
  margin-bottom: 10px;
  color: var(--ink-950);
}}
.stat-card.dark .stat-title {{ color: var(--white); }}
.stat-desc {{
  font-size: 15px;
  line-height: 1.5;
  color: var(--ink-500);
  flex: 1;
}}
.stat-card.dark .stat-desc {{ color: var(--ink-200); }}
.stat-src {{
  margin-top: 18px;
  padding-top: 12px;
  border-top: 1px solid var(--ink-100);
  font-size: 12.5px;
  color: var(--ink-500);
}}
.stat-card.dark .stat-src {{
  border-top-color: rgba(255,255,255,0.14);
  color: var(--ink-300);
}}

/* Slide 4: 3-step experience */
.flow-grid {{
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 28px;
  margin-top: 16px;
  flex: 1;
  align-items: center;
}}
.flow-col {{
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
}}
.flow-col .phone-frame img {{ width: 168px; height: 364px; }}
.step-cap {{
  margin-top: 14px;
  display: flex;
  align-items: center;
  gap: 10px;
}}
.step-num {{
  width: 26px; height: 26px; border-radius: 50%;
  background: var(--amber-400);
  color: var(--amber-900);
  font-size: 14px; font-weight: 600;
  display: inline-flex; align-items: center; justify-content: center;
}}
.step-title {{
  font-size: 17px;
  font-weight: 600;
  color: var(--ink-950);
}}
.step-sub {{
  font-size: 14px;
  color: var(--ink-500);
  margin-top: 4px;
}}

/* Slide 5: 4 guided modes */
.guide-grid {{
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 20px;
  margin-top: 16px;
  flex: 1;
  align-items: center;
}}
.guide-col {{
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
}}
.guide-col .phone-frame {{ padding: 6px; border-radius: 22px; }}
.guide-col .phone-frame img {{ width: 164px; height: 355px; border-radius: 16px; }}
.guide-title {{
  margin-top: 12px;
  font-size: 16.5px;
  font-weight: 600;
  color: var(--ink-950);
}}
.guide-sub {{
  margin-top: 3px;
  font-size: 13.5px;
  color: var(--ink-500);
  line-height: 1.35;
}}

/* Slide 6: Comparison table */
.comp-table {{
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  margin-top: 22px;
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 18px;
  overflow: hidden;
  box-shadow: 0 4px 18px rgba(11,13,16,0.04);
}}
.comp-table th, .comp-table td {{
  padding: 15px 18px;
  text-align: left;
  font-size: 14.5px;
  border-bottom: 1px solid var(--ink-100);
}}
.comp-table tr:last-child td {{ border-bottom: none; }}
.comp-table th {{
  background: var(--paper-50);
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink-500);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}}
.comp-table th.hl {{
  background: var(--ink-900);
  color: var(--amber-400);
}}
.comp-table td.hl {{
  background: rgba(242, 181, 68, 0.09);
  font-weight: 600;
  color: var(--ink-950);
}}
.comp-table td.feat {{
  font-weight: 600;
  color: var(--ink-950);
}}
.yes {{ color: var(--mint-700); font-weight: 600; }}
.no {{ color: var(--ink-500); }}
.part {{ color: var(--amber-600); font-weight: 600; }}
.comp-note {{
  margin-top: 16px;
  font-size: 13.5px;
  color: var(--ink-500);
}}

/* Slide 7: How Gemini is used */
.pipe-row {{
  display: grid;
  grid-template-columns: 1fr 28px 1.25fr 28px 1.15fr 28px 1.15fr;
  align-items: center;
  gap: 8px;
  margin-top: 24px;
}}
.pipe-box {{
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 16px;
  padding: 18px 16px;
  height: 156px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}}
.pipe-box.accent {{
  background: var(--glass-bg);
  color: var(--white);
  border-color: var(--amber-400);
}}
.pipe-kicker {{
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--amber-600);
}}
.pipe-box.accent .pipe-kicker {{ color: var(--amber-300); }}
.pipe-title {{
  font-size: 17px;
  font-weight: 600;
  margin: 4px 0;
}}
.pipe-desc {{
  font-size: 13.5px;
  line-height: 1.4;
  color: var(--ink-500);
}}
.pipe-box.accent .pipe-desc {{ color: var(--ink-200); }}
.pipe-arrow {{
  text-align: center;
  font-size: 22px;
  font-weight: 600;
  color: var(--amber-600);
}}
.gemini-bottom {{
  display: grid;
  grid-template-columns: 1.1fr 0.9fr;
  gap: 22px;
  margin-top: 24px;
  flex: 1;
}}
.info-card {{
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 18px;
  padding: 22px 24px;
}}
.info-card h3 {{
  font-size: 17px;
  font-weight: 600;
  color: var(--ink-950);
  margin-bottom: 10px;
}}
.bullet-list {{
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 9px;
  font-size: 14.5px;
  line-height: 1.45;
  color: var(--ink-700);
}}
.bullet-list li {{
  padding-left: 16px;
  position: relative;
}}
.bullet-list li::before {{
  content: "";
  position: absolute;
  left: 0; top: 8px;
  width: 6px; height: 6px; border-radius: 50%;
  background: var(--amber-600);
}}
.honest-box {{
  background: rgba(194, 124, 14, 0.08);
  border: 1.5px solid rgba(194, 124, 14, 0.42);
  border-radius: 18px;
  padding: 22px 24px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}}
.honest-box h3 {{
  font-size: 16px;
  font-weight: 600;
  color: var(--amber-900);
  margin-bottom: 8px;
}}
.honest-box p {{
  font-size: 14px;
  line-height: 1.5;
  color: var(--ink-900);
}}

/* Slide 8: Trust & reliability */
.trust-grid {{
  display: grid;
  grid-template-columns: 1.05fr 0.95fr;
  gap: 26px;
  margin-top: 22px;
  flex: 1;
}}
.chain {{
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 12px;
}}
.chain-step {{
  display: flex;
  align-items: center;
  gap: 14px;
  background: var(--paper-50);
  border: 1px solid var(--ink-100);
  border-radius: 12px;
  padding: 11px 14px;
}}
.chain-num {{
  width: 26px; height: 26px; border-radius: 8px;
  background: var(--ink-900);
  color: var(--amber-400);
  font-size: 13px; font-weight: 600;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
}}
.chain-txt {{ font-size: 14px; color: var(--ink-900); }}
.chain-txt span {{ color: var(--ink-500); font-size: 13px; }}
.metrics-grid {{
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 14px;
}}
.m-tile {{
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 16px;
  padding: 18px 20px;
}}
.m-tile.wide {{
  grid-column: span 2;
  background: var(--glass-bg);
  color: var(--white);
  border-color: var(--glass-rim);
}}
.m-val {{
  font-size: 36px;
  font-weight: 600;
  letter-spacing: -0.02em;
  color: var(--amber-600);
  line-height: 1.1;
}}
.m-tile.wide .m-val {{ color: var(--amber-400); font-size: 30px; }}
.m-lbl {{
  font-size: 13.5px;
  color: var(--ink-500);
  margin-top: 4px;
}}
.m-tile.wide .m-lbl {{ color: var(--ink-200); }}

/* Slide 9: Business model */
.tier-grid {{
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 22px;
  margin-top: 22px;
}}
.tier-card {{
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 20px;
  padding: 24px 24px;
  display: flex;
  flex-direction: column;
  min-height: 295px;
}}
.tier-card.featured {{
  background: var(--glass-bg);
  color: var(--white);
  border-color: var(--amber-400);
}}
.tier-tag {{
  font-size: 12.5px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--amber-600);
}}
.tier-card.featured .tier-tag {{ color: var(--amber-300); }}
.tier-name {{
  font-size: 26px;
  font-weight: 600;
  margin: 6px 0 4px 0;
}}
.tier-price {{
  font-size: 15px;
  font-weight: 600;
  color: var(--ink-500);
  margin-bottom: 16px;
}}
.tier-card.featured .tier-price {{ color: var(--ink-200); }}
.tier-card .bullet-list {{ font-size: 14.5px; }}
.tier-card.featured .bullet-list {{ color: var(--ink-100); }}
.tier-card.featured .bullet-list li::before {{ background: var(--amber-400); }}
.econ-strip {{
  margin-top: 22px;
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 16px;
  padding: 16px 24px;
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
}}
.econ-item .ek {{
  font-size: 12px;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--ink-500);
  font-weight: 600;
}}
.econ-item .ev {{
  font-size: 17px;
  font-weight: 600;
  color: var(--ink-950);
  margin-top: 3px;
}}

/* Slide 10: Reach roadmap */
.reach-wrap {{
  display: grid;
  grid-template-columns: 0.92fr 42px 1.08fr;
  gap: 10px;
  align-items: stretch;
  margin-top: 22px;
  flex: 1;
}}
.reach-col {{
  border-radius: 20px;
  padding: 24px 26px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.reach-today {{
  background: var(--glass-bg);
  color: var(--white);
  border: 1px solid var(--glass-rim);
}}
.reach-next {{
  background: var(--white);
  border: 1.5px dashed rgba(194, 124, 14, 0.50);
}}
.reach-col h3 {{
  font-size: 20px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: space-between;
}}
.reach-today h3 {{ color: var(--amber-400); }}
.reach-next h3 {{ color: var(--ink-950); }}
.reach-pill {{
  font-size: 12px;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: 999px;
}}
.reach-today .reach-pill {{
  background: rgba(126, 226, 176, 0.16);
  color: var(--mint-300);
}}
.reach-next .reach-pill {{
  background: rgba(194, 124, 14, 0.12);
  color: var(--amber-900);
}}
.reach-node {{
  border-radius: 14px;
  padding: 14px 16px;
}}
.reach-today .reach-node {{
  background: rgba(255,255,255,0.07);
  border: 1px solid rgba(255,255,255,0.12);
}}
.reach-next .reach-node {{
  background: var(--paper-50);
  border: 1px solid var(--ink-100);
}}
.reach-node strong {{
  display: block;
  font-size: 15.5px;
  margin-bottom: 3px;
}}
.reach-today .reach-node span {{ font-size: 13.5px; color: var(--ink-200); line-height: 1.4; display: block; }}
.reach-next .reach-node span {{ font-size: 13.5px; color: var(--ink-500); line-height: 1.4; display: block; }}
.reach-arrow {{
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 28px;
  color: var(--amber-600);
  font-weight: 600;
}}
.team-bar {{
  margin-top: 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 14px;
  padding: 13px 20px;
  font-size: 14px;
}}
.team-bar a {{ color: var(--sky-700); text-decoration: none; font-weight: 600; }}

/* Slides 11 & 12: Q&A Appendix (12px at 1280px = 18px at 1920px!) */
.slide-qa {{
  padding: 26px 42px 22px 42px;
}}
.slide-qa h2 {{
  font-size: 22px;
  margin-bottom: 0;
}}
.qa-grid {{
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  grid-template-rows: repeat(5, minmax(0, 1fr));
  gap: 8px 14px;
  margin-top: 10px;
  flex: 1;
  min-height: 0;
}}
.qa-card {{
  background: var(--white);
  border: 1px solid var(--ink-100);
  border-radius: 11px;
  padding: 7px 12px;
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
  overflow: hidden;
  min-height: 0;
}}
.qa-head {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 1px;
}}
.qa-tag {{
  font-size: 12px;
  font-weight: 600;
  color: var(--amber-600);
  text-transform: uppercase;
  letter-spacing: 0.04em;
  line-height: 1.15;
}}
.qa-num {{
  font-size: 12px;
  font-weight: 600;
  color: var(--ink-500);
  line-height: 1.15;
}}
.qa-q {{
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink-950);
  line-height: 1.2;
  margin-bottom: 2px;
}}
.qa-a {{
  font-size: 12px;
  line-height: 1.24;
  color: var(--ink-700);
}}
.qa-a code {{
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
  background: var(--paper-50);
  padding: 0 3px;
  border-radius: 3px;
}}
</style>
</head>
<body>

<!-- SLIDE 1: TITLE -->
<section class="slide">
  <div class="top-meta">
    <span class="kicker">Hack2skill · Build with Google Gemini</span>
    <span class="badge badge-dark"><span class="badge-dot"></span>Built with Google Gemini</span>
  </div>
  <div class="hero-grid">
    <div>
      <div class="hero-brand">
        <div class="orb-mark"></div>
        <span style="font-size:15px;font-weight:600;letter-spacing:0.06em;text-transform:uppercase;color:var(--ink-500);">Team RyuksOne</span>
      </div>
      <h1>Sutradhar</h1>
      <div class="amber-rule"></div>
      <p class="hero-lead">A floating glass orb that reads any web page on the page itself — removing the screen roadblock so readers get a calm storyteller and writers get more of their words heard.</p>
      <div class="hero-pill-row">
        <span class="lang-pill">English · हिन्दी · मराठी</span>
        <span class="lang-pill">Chirp 3 HD Kore + Stored Clips</span>
        <span class="lang-pill">3 WCAG Looks</span>
        <span class="lang-pill">Web + Extension</span>
      </div>
      <div class="link-box">
        <div>
          <div class="lbl">Live Judges' Link</div>
          <div class="url">https://sutradhar-r4hz5pd4ra-el.a.run.app</div>
        </div>
      </div>
    </div>
    <div class="hero-visual">
      <div class="hero-glow"></div>
      <div class="phone-frame">
        <img src="{shots['orb']}" alt="Sutradhar floating glass orb on live news page">
      </div>
    </div>
  </div>
  <div class="foot">
    <span><strong>Sutradhar</strong> · Voice narrator for any web page</span>
    <span>1 / 12</span>
  </div>
</section>

<!-- SLIDE 2: THE PROBLEM -->
<section class="slide">
  <div class="top-meta">
    <span class="kicker">The Problem</span>
    <span class="badge">Three real moments</span>
  </div>
  <h2>Web audio today is still dictation.</h2>
  <p class="subtitle">Screen readers read every menu and ad. Listen buttons read everything without asking or guiding.</p>
  <div class="cards-3">
    <div class="persona-card">
      <div>
        <div class="persona-top">
          <div class="persona-avatar">S</div>
          <span class="persona-age">Age 68 · Low vision</span>
        </div>
        <div class="persona-name">Shanta</div>
        <div class="persona-moment">Reading news at night</div>
        <p class="persona-line">Long cluttered pages tire her eyes. Small buttons and pop-ups get in her way.</p>
      </div>
      <div class="persona-need">Needs: big, calm controls and zero clutter.</div>
    </div>
    <div class="persona-card">
      <div>
        <div class="persona-top">
          <div class="persona-avatar">R</div>
          <span class="persona-age">Age 34 · Hands busy</span>
        </div>
        <div class="persona-name">Rahul</div>
        <div class="persona-moment">Cooking &amp; working out</div>
        <p class="persona-line">Flour on his hands or mid-set, he cannot unlock and scroll a screen for the next step.</p>
      </div>
      <div class="persona-need">Needs: hands-free timers and rep pacing.</div>
    </div>
    <div class="persona-card">
      <div>
        <div class="persona-top">
          <div class="persona-avatar">P</div>
          <span class="persona-age">Age 27 · Commuter</span>
        </div>
        <div class="persona-name">Priya</div>
        <div class="persona-moment">Hindi on a crowded train</div>
        <p class="persona-line">Wants to listen to Hindi and Marathi articles in a natural voice, not awkward English TTS.</p>
      </div>
      <div class="persona-need">Needs: native Indian-language narration.</div>
    </div>
  </div>
  <div class="foot">
    <span>Designed around real personas from <strong>docs/FACTS.md</strong></span>
    <span>2 / 12</span>
  </div>
</section>

<!-- SLIDE 3: TARGET AUDIENCE -->
<section class="slide">
  <div class="top-meta">
    <span class="kicker">Who It Is For · Why We Build It</span>
    <span class="badge">Readers + Writers &amp; Site Owners</span>
  </div>
  <h2>Remove the screen roadblock between writers and readers.</h2>
  <p class="subtitle">Readers get a calm storyteller; writers and site owners get more of their words heard instead of lost at the screen.</p>
  <div class="cards-3" style="margin-top:18px;">
    <div class="stat-card" style="padding:22px 24px;">
      <div class="stat-num">2.2B</div>
      <div class="stat-title">Low vision &amp; older readers</div>
      <p class="stat-desc">People globally with near or distance vision impairment, including <strong>826M</strong> with unaddressed presbyopia (reading up close); most are over 50.</p>
      <div class="stat-src">Source: World Health Organization (WHO) Blindness &amp; Vision Impairment Fact Sheet.</div>
    </div>
    <div class="stat-card dark" style="padding:22px 24px;">
      <div class="stat-num">611M</div>
      <div class="stat-title">Hindi &amp; Marathi speakers</div>
      <p class="stat-desc"><strong>528M</strong> native Hindi (43.6%) and <strong>83M</strong> native Marathi (6.9%) speakers in India. <strong>870M</strong> Indians (98% of active users) access the web in Indic languages.</p>
      <div class="stat-src">Sources: Census of India 2011; IAMAI &amp; Kantar Internet in India Report.</div>
    </div>
    <div class="stat-card" style="padding:22px 24px;">
      <div class="stat-num">~220M</div>
      <div class="stat-title">Hands-busy listeners (India)</div>
      <p class="stat-desc"><strong>Estimate:</strong> 1.09B Indian internet subscribers (TRAI, Mar 2026) × 20% using phones hands-busy while cooking, commuting, or exercising.</p>
      <div class="stat-src">Estimate arithmetic shown; base subscriber count from TRAI Yearly Performance Indicators (Mar 2026).</div>
    </div>
  </div>
  <div class="foot">
    <span>Why we build it: help people who write bring readers through tired eyes, busy hands, and language barriers</span>
    <span>3 / 12</span>
  </div>
</section>

<!-- SLIDE 4: THE EXPERIENCE -->
<section class="slide">
  <div class="top-meta">
    <span class="kicker">The Experience</span>
    <span class="badge">Live phone captures</span>
  </div>
  <h2>Tap. It asks. It reads on the page itself.</h2>
  <p class="subtitle">Nothing leaves the page until you tap. Every spoken line lights up in place.</p>
  <div class="flow-grid">
    <div class="flow-col">
      <div class="phone-frame"><img src="{shots['orb']}" alt="Floating glass orb on page"></div>
      <div class="step-cap"><span class="step-num">1</span><span class="step-title">Tap the glass orb</span></div>
      <div class="step-sub">Sits quietly at the edge; drags to either side.</div>
    </div>
    <div class="flow-col">
      <div class="phone-frame"><img src="{shots['asking']}" alt="Confirm card asking what to read"></div>
      <div class="step-cap"><span class="step-num">2</span><span class="step-title">It asks first</span></div>
      <div class="step-sub">Topic, listening time, skipped clutter, one part or summary.</div>
    </div>
    <div class="flow-col">
      <div class="phone-frame"><img src="{shots['reading']}" alt="Reading on the page with lit sentence"></div>
      <div class="step-cap"><span class="step-num">3</span><span class="step-title">Reads in place</span></div>
      <div class="step-sub">Amber wash tracks each line; clutter dims; scrolls ahead.</div>
    </div>
  </div>
  <div class="foot">
    <span>Captured directly from <strong>sutradhar-r4hz5pd4ra-el.a.run.app/site/news-en</strong></span>
    <span>4 / 12</span>
  </div>
</section>

<!-- SLIDE 5: GUIDED MODE -->
<section class="slide">
  <div class="top-meta">
    <span class="kicker">Guided Mode</span>
    <span class="badge">Hands-free · Built &amp; live</span>
  </div>
  <h2>Compact guided sheets from the page's own words.</h2>
  <p class="subtitle">Never covers the page (minimises to pill). All fixed guide cues pre-stored in EN, HI, MR.</p>
  <div class="guide-grid">
    <div class="guide-col">
      <div class="phone-frame"><img src="{shots['cook']}" alt="Cook with me timer"></div>
      <div class="guide-title">Cook with me</div>
      <div class="guide-sub">Compact sheet, timers &amp; recipe's own check cues.</div>
    </div>
    <div class="guide-col">
      <div class="phone-frame"><img src="{shots['workout']}" alt="Workout rep pacer"></div>
      <div class="guide-title">Workout pacer</div>
      <div class="guide-sub">Counts reps &amp; holds; saves routines on-device.</div>
    </div>
    <div class="guide-col">
      <div class="phone-frame"><img src="{shots['breathing']}" alt="Breathing orb"></div>
      <div class="guide-title">Breathing</div>
      <div class="guide-sub">Counted 4-7-8 rhythm; orb &amp; circle breathe.</div>
    </div>
    <div class="guide-col">
      <div class="phone-frame"><img src="{shots['sleep']}" alt="Sleep wind-down"></div>
      <div class="guide-title">Sleep wind-down</div>
      <div class="guide-sub">Rain/Waves/Bowl sounds &amp; 15-min fade timer.</div>
    </div>
  </div>
  <div class="foot">
    <span>Also supports held stretches ("switch sides") and meditation pauses</span>
    <span>5 / 12</span>
  </div>
</section>

<!-- SLIDE 6: WHY SUTRADHAR -->
<section class="slide">
  <div class="top-meta">
    <span class="kicker">Honest Comparison</span>
    <span class="badge">Why switch</span>
  </div>
  <h2>Why Sutradhar instead of existing readers?</h2>
  <p class="subtitle">Reading aloud is not new. Understanding the page and guiding the listener is.</p>
  <table class="comp-table">
    <thead>
      <tr>
        <th style="width:28%;">Capability</th>
        <th style="width:18%;">Chrome Listen</th>
        <th style="width:18%;">Speechify</th>
        <th style="width:16%;">Screen Reader</th>
        <th class="hl" style="width:20%;">Sutradhar</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td class="feat">Asks first &amp; isolates one part</td>
        <td class="no">Reads whole article</td>
        <td class="no">No confirm / ask</td>
        <td class="no">Dictates all DOM</td>
        <td class="hl"><span class="yes">Yes</span> · Chips &amp; Q&amp;A</td>
      </tr>
      <tr>
        <td class="feat">Skips clutter on real page</td>
        <td class="part">Reader view</td>
        <td class="yes">Yes (paid)</td>
        <td class="no">Reads menus &amp; ads</td>
        <td class="hl"><span class="yes">Yes</span> · Dims in place</td>
      </tr>
      <tr>
        <td class="feat">Cook / workout / breath guide</td>
        <td class="no">No</td>
        <td class="no">No</td>
        <td class="no">No</td>
        <td class="hl"><span class="yes">Yes</span> · Page cues</td>
      </tr>
      <tr>
        <td class="feat">Hindi &amp; Marathi voice focus</td>
        <td class="part">25 langs (playback)</td>
        <td class="no">English-first</td>
        <td class="part">OS voices</td>
        <td class="hl"><span class="yes">Yes</span> · EN / HI / MR</td>
      </tr>
      <tr>
        <td class="feat">Price &amp; privacy</td>
        <td class="yes">Free</td>
        <td class="no">~$29/mo or $139/yr</td>
        <td class="yes">Free (complex UX)</td>
        <td class="hl"><span class="yes">Free core</span> · Zero retention</td>
      </tr>
    </tbody>
  </table>
  <p class="comp-note">Honest baseline: Chrome Listen is free and built-in for 25 languages; Speechify skips clutter well with many voices. Sutradhar adds ask-first control, guided routines, and Indic-first ergonomics.</p>
  <div class="foot">
    <span>Comparison verified in <strong>docs/COMPETITION.md</strong></span>
    <span>6 / 12</span>
  </div>
</section>

<!-- SLIDE 7: HOW GEMINI IS USED -->
<section class="slide">
  <div class="top-meta">
    <span class="kicker">Gemini Architecture</span>
    <span class="badge badge-dark"><span class="badge-dot"></span>Zero-hallucination design</span>
  </div>
  <h2>Gemini picks part IDs. It never rewrites the page.</h2>
  <p class="subtitle">Small structured outputs, verified against the DOM, cached by content hash.</p>
  <div class="pipe-row">
    <div class="pipe-box">
      <span class="pipe-kicker">1 · Segment</span>
      <div class="pipe-title">Numbered HTML</div>
      <div class="pipe-desc">Password forms dropped; SSRF-safe fetch splits page into IDs.</div>
    </div>
    <div class="pipe-arrow">→</div>
    <div class="pipe-box accent">
      <span class="pipe-kicker">2 · Understand Once</span>
      <div class="pipe-title">gemini-3.5-flash-lite</div>
      <div class="pipe-desc">Fallback: 3.8-flash. Returns content IDs, sections, next link &amp; guide timings.</div>
    </div>
    <div class="pipe-arrow">→</div>
    <div class="pipe-box">
      <span class="pipe-kicker">3 · Verify &amp; Cache</span>
      <div class="pipe-title">Page's own words</div>
      <div class="pipe-desc">Every ID &amp; check cue verified against page. Cached by hash.</div>
    </div>
    <div class="pipe-arrow">→</div>
    <div class="pipe-box accent">
      <span class="pipe-kicker">4 · Narrate (Live)</span>
      <div class="pipe-title">Kore Studio Voice</div>
      <div class="pipe-desc">Targets 3.8-flash-tts; today Chirp 3 HD Kore + stored clips speak EN, HI, MR.</div>
    </div>
  </div>
  <div class="gemini-bottom">
    <div class="info-card">
      <h3>Why this design works</h3>
      <ul class="bullet-list">
        <li><strong>No hallucinated reading:</strong> spoken narration is strictly verbatim page text.</li>
        <li><strong>Instant &amp; labelled summaries:</strong> verbatim Quick summary at once; Gemini summary labelled when on.</li>
        <li><strong>Deprecation-safe:</strong> avoided 2.5 TTS previews (retiring 18 Dec 2026); all models env-configurable.</li>
      </ul>
    </div>
    <div class="honest-box">
      <div>
        <h3>Honest live status (13 Dec 2026)</h3>
        <p>Gemini calls are blocked by billing today (Vertex new-account eligibility; AI Studio HTTP 402 zero prepay). Cloud Text-to-Speech is enabled: <strong>Chirp 3 HD (<code>Kore</code> in en-IN, hi-IN, mr-IN) is live</strong>, and <strong>all 14 samples &amp; guide cues are stored</strong> in Cloud Storage (Rs 0 spend inside a 30k char/day guard). Funding Gemini flips smart mode on via one setting.</p>
      </div>
    </div>
  </div>
  <div class="foot">
    <span>Cloud Run <strong>asia-south1</strong> · Single Shadow DOM overlay</span>
    <span>7 / 12</span>
  </div>
</section>

<!-- SLIDE 8: TRUST, PRIVACY & RELIABILITY -->
<section class="slide">
  <div class="top-meta">
    <span class="kicker">Trust &amp; Engineering</span>
    <span class="badge">Verified on every push</span>
  </div>
  <h2>Never silent. Zero retention. Tested end-to-end.</h2>
  <p class="subtitle">Every push gates deployment on real-Chrome checks, WCAG contrast, and live smoke tests.</p>
  <div class="trust-grid">
    <div class="info-card" style="display:flex;flex-direction:column;justify-content:space-between;">
      <div>
        <h3>4-step voice chain (active voice named in pill)</h3>
        <div class="chain">
          <div class="chain-step"><span class="chain-num">1</span><div class="chain-txt"><strong>Live Gemini TTS</strong> <span>· 3.8-flash-tts (ready on one billing setting)</span></div></div>
          <div class="chain-step"><span class="chain-num">2</span><div class="chain-txt"><strong>Stored Gemini &amp; Chirp clips</strong> <span>· all 14 samples &amp; guide cues pre-stored</span></div></div>
          <div class="chain-step"><span class="chain-num">3</span><div class="chain-txt"><strong>Google Chirp 3 HD (Kore)</strong> <span>· live today for new pages (en, hi, mr)</span></div></div>
          <div class="chain-step"><span class="chain-num">4</span><div class="chain-txt"><strong>Device browser voice</strong> <span>· last fallback, works offline</span></div></div>
        </div>
      </div>
      <div style="margin-top:14px;font-size:13.5px;color:var(--ink-700);line-height:1.45;">
        <strong>Privacy:</strong> quiet until tapped · pasted text never stored · bookmarks/drafts stay on-device · SSRF blocked · private sites (WhatsApp Web, banking) read selection locally only.
      </div>
    </div>
    <div class="metrics-grid">
      <div class="m-tile">
        <div class="m-val">156</div>
        <div class="m-lbl">Backend unit &amp; safety tests</div>
      </div>
      <div class="m-tile">
        <div class="m-val">132</div>
        <div class="m-lbl">Chrome overlay checks (6 widths, 3 looks)</div>
      </div>
      <div class="m-tile">
        <div class="m-val">10 / 10</div>
        <div class="m-lbl">Real websites passed in basic mode</div>
      </div>
      <div class="m-tile">
        <div class="m-val">8/8 · 17/17</div>
        <div class="m-lbl">Extension checks · Live smoke + 3h watchdog</div>
      </div>
      <div class="m-tile wide">
        <div class="m-val">Rs 0 spend · 30k chars/day guard</div>
        <div class="m-lbl">Inside Chirp 3 HD 1M/mo free tier · Kore QA 9.68/10 (1.0 fidelity) · WCAG AA build gate</div>
      </div>
    </div>
  </div>
  <div class="foot">
    <span>Reports committed automatically to branch <strong>qa-reports</strong></span>
    <span>8 / 12</span>
  </div>
</section>

<!-- SLIDE 9: BUSINESS MODEL -->
<section class="slide">
  <div class="top-meta">
    <span class="kicker">Sustainability</span>
    <span class="badge">Plan, to be tested</span>
  </div>
  <h2>Free core for readers. Paid tiers for sites and power users.</h2>
  <p class="subtitle">Writers and site owners get more of their words heard — zero ads, zero data selling.</p>
  <div class="tier-grid">
    <div class="tier-card">
      <span class="tier-tag">Always free</span>
      <div class="tier-name">Core</div>
      <div class="tier-price">$0 · Every reader</div>
      <ul class="bullet-list">
        <li>Web link &amp; Chrome extension</li>
        <li>Rule-based &amp; cached page plans</li>
        <li>Stored sample/cue &amp; browser voices</li>
        <li>No dark patterns, no data selling</li>
      </ul>
    </div>
    <div class="tier-card featured">
      <span class="tier-tag">B2B / Public sector (first pilot)</span>
      <div class="tier-name">Sites</div>
      <div class="tier-price">Per-site / month · To be tested</div>
      <ul class="bullet-list">
        <li>One-script orb embed for writers &amp; publishers</li>
        <li>Education &amp; government portals</li>
        <li>More readers finish pages instead of bouncing</li>
        <li>Shared cache: cost per listen drops with traffic</li>
      </ul>
    </div>
    <div class="tier-card">
      <span class="tier-tag">Consumer subscription</span>
      <div class="tier-name">Plus</div>
      <div class="tier-price">Monthly · After Android app</div>
      <ul class="bullet-list">
        <li>Storyteller voice on any page</li>
        <li>Synced routines &amp; bookmarks across devices</li>
        <li>Offline voices on mobile (later)</li>
        <li>Priority smart summaries &amp; focus</li>
      </ul>
    </div>
  </div>
  <div class="econ-strip">
    <div class="econ-item"><div class="ek">Live demo spend today</div><div class="ev">Rs 0 (30k ch/d guard)</div></div>
    <div class="econ-item"><div class="ek">Samples &amp; guide cues</div><div class="ev">Stored once, 0 cost</div></div>
    <div class="econ-item"><div class="ek">Gemini map (when on)</div><div class="ev">Fraction of a cent</div></div>
    <div class="econ-item"><div class="ek">Gemini 60s clip (est.)</div><div class="ev">~$0.02 · Daily caps</div></div>
  </div>
  <div class="foot">
    <span>Business model explicitly marked <strong>Plan, to be tested</strong> · Cost estimates from docs/DECISIONS.md</span>
    <span>9 / 12</span>
  </div>
</section>

<!-- SLIDE 10: REACH ROADMAP & LINKS -->
<section class="slide">
  <div class="top-meta">
    <span class="kicker">Reach Roadmap</span>
    <span class="badge">Built today vs coming next</span>
  </div>
  <h2>Every screen where reading gets hard.</h2>
  <p class="subtitle">Web and desktop Chrome today; mobile apps and on-device intelligence next.</p>
  <div class="reach-wrap">
    <div class="reach-col reach-today">
      <h3>Today <span class="reach-pill">Built &amp; Live</span></h3>
      <div class="reach-node">
        <strong>Web link — any phone or computer browser</strong>
        <span>Android, iPhone, Mac &amp; PC with zero install (14 samples, <code>/read</code> for link or local draft, <code>/help</code> feedback, 3 WCAG looks).</span>
      </div>
      <div class="reach-node">
        <strong>Chrome extension — any desktop site</strong>
        <span>Same Shadow DOM orb on public sites and WhatsApp Web (private sites read selection only via device voice; nothing sent).</span>
      </div>
    </div>
    <div class="reach-arrow">→</div>
    <div class="reach-col reach-next">
      <h3>Next <span class="reach-pill">Roadmap · Not Built</span></h3>
      <div class="reach-node">
        <strong>Android app — floating orb over any app</strong>
        <span>Reads WhatsApp, news apps and PDFs (Chrome on Android does not support extensions).</span>
      </div>
      <div class="reach-node">
        <strong>iPhone — Safari Web Extension + Share-sheet action</strong>
        <span>Apple sandboxes apps from floating over other apps; Safari extension + Share sheet is the sanctioned iOS path.</span>
      </div>
      <div class="reach-node">
        <strong>Two-way voice · Desktop · Gemini Live · On-device Gemma</strong>
        <span>Speak-to-write (Wispr-style) in the same orb, live back-and-forth, on-device Gemma, character voices, OCR, more languages.</span>
      </div>
    </div>
  </div>
  <div class="team-bar">
    <span><strong>Live:</strong> https://sutradhar-r4hz5pd4ra-el.a.run.app &nbsp;·&nbsp; <strong>Code:</strong> github.com/ryuksays/sutradhar</span>
    <span><strong>Team RyuksOne:</strong> Mohanish Ingole (10+ years in paid media)</span>
  </div>
  <div class="foot">
    <span>Roadmap items clearly separated from built &amp; live features</span>
    <span>10 / 12</span>
  </div>
</section>

<!-- SLIDE 11: APPENDIX Q&A PART 1 -->
<section class="slide slide-qa">
  <div class="top-meta" style="margin-bottom:6px;">
    <span class="kicker">Appendix A · Judges' Q&amp;A (1 of 2)</span>
    <span class="badge">Architecture · Gemini · Usefulness · Reach</span>
  </div>
  <h2>Questions judges ask — answered from docs/FACTS.md</h2>
  <div class="qa-grid">
    {qa_a}
  </div>
  <div class="foot" style="padding-top:8px;">
    <span>Full markdown version in <strong>submission/judges-qa.md</strong></span>
    <span>11 / 12</span>
  </div>
</section>

<!-- SLIDE 12: APPENDIX Q&A PART 2 -->
<section class="slide slide-qa">
  <div class="top-meta" style="margin-bottom:6px;">
    <span class="kicker">Appendix B · Judges' Q&amp;A (2 of 2)</span>
    <span class="badge">Reach · Scope · Scale &amp; Cost · Privacy · Business</span>
  </div>
  <h2>Questions judges ask — scale, privacy &amp; business</h2>
  <div class="qa-grid">
    {qa_b}
  </div>
  <div class="foot" style="padding-top:8px;">
    <span>Full markdown version in <strong>submission/judges-qa.md</strong></span>
    <span>12 / 12</span>
  </div>
</section>

</body>
</html>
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
