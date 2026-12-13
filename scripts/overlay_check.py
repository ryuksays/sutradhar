#!/usr/bin/env python3
"""Machine checks for the Sutradhar orb, run before any person (or AI judge) looks at it.

    python3 scripts/dev_server.py 8765 &          # or any running Sutradhar
    python3 scripts/overlay_check.py http://127.0.0.1:8765 [out_dir]

Walks every state on a desktop and a phone screen in Chrome, saves one screenshot per state, and
checks the pass lines in docs/EXPERIENCE_SPEC.md that a machine can check:
  O-tap      the orb answers a tap within 100 ms
  O-first    first words start within 1.5 s of "Read it" on a sample page (local timing)
  O-cover    the lit line is never under the orb or pill while it follows the voice
  O-layout   nothing overlaps or leaves the screen at 320, 360, 390, 768, 1024 and 1440 px
  O-names    every control has a name a screen reader can say
  O-keys     Alt+Shift+S starts, Enter answers, Escape closes, keyboard focus lands on the answer
  O-motion   with reduced motion on, nothing animates
  O-states   all 14 states render (screenshots in out_dir)
  O-console  no errors in the console
Writes out_dir/report.md and report.json; exits 1 if any check fails.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765").rstrip("/")
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "out" / "overlay")
OUT.mkdir(parents=True, exist_ok=True)
VIEWS = {"desktop": {"width": 1280, "height": 800}, "phone": {"width": 390, "height": 844}}
# A scriptable microphone for FIX_ROUND_3 C: the test says words (interim or final), raises errors, or removes recognition.
VOICE_STUB = """
(() => {
  const st = window.__rec = { starts: 0, inst: null };
  class StubRec { constructor(){ st.inst = this; }
    start(){ st.starts++; setTimeout(() => this.onstart && this.onstart(), 30); }
    abort(){ setTimeout(() => this.onend && this.onend(), 10); } stop(){ this.abort(); } }
  window.SpeechRecognition = StubRec; window.webkitSpeechRecognition = StubRec;
  window.__say = (text, final) => { const r = st.inst; if (!r || !r.onresult) return false;
    const alt = { transcript: text, confidence: 0.9 }; const res = [alt]; res.isFinal = !!final;
    r.onresult({ resultIndex: 0, results: [res] }); return true; };
  window.__err = (code) => { const r = st.inst; if (!r) return; r.onerror && r.onerror({ error: code }); setTimeout(() => r.onend && r.onend(), 20); };
})();
"""
NO_SPEECH_API = "(() => { try { delete window.SpeechRecognition; delete window.webkitSpeechRecognition; } catch (_) {} Object.defineProperty(window, 'SpeechRecognition', { value: undefined }); Object.defineProperty(window, 'webkitSpeechRecognition', { value: undefined }); })();"

RESULTS: list[dict] = []
SHOTS: list[str] = []

# A stand-in microphone: "ok" listens quietly; "blocked" refuses like a user who said no.
FAKE_MIC = """
(() => {
  const mode = %s;
  class FakeRec { constructor(){ this.onresult=null; this.onerror=null; this.onend=null; }
    start(){ if (mode === 'blocked') setTimeout(() => this.onerror && this.onerror({error:'not-allowed'}), 50); }
    abort(){} stop(){} }
  window.SpeechRecognition = FakeRec; window.webkitSpeechRecognition = FakeRec;
})();
"""
ONEVOICE_PROBE = """
(() => {
  const activeMedia = new Set();
  const elements = new Set();
  let activeSpeech = 0;
  let maxActive = 0;
  let plays = 0;
  const overlaps = [];
  const check = (what) => {
    const n = activeMedia.size + activeSpeech;
    if (n > maxActive) maxActive = n;
    if (n > 1) overlaps.push({ what, media: activeMedia.size, speech: activeSpeech, t: Math.round(performance.now()) });
  };
  const origPlay = HTMLMediaElement.prototype.play;
  const origPause = HTMLMediaElement.prototype.pause;
  const origRemove = Element.prototype.removeAttribute;
  const hooked = new WeakSet();
  const hookEl = (el) => {
    if (hooked.has(el)) return;
    hooked.add(el);
    for (const ev of ['pause', 'ended', 'error', 'emptied']) el.addEventListener(ev, () => activeMedia.delete(el));
  };
  HTMLMediaElement.prototype.play = function() {
    hookEl(this);
    const src = this.getAttribute('src') || this.src || '';
    if (!src.startsWith('data:audio/wav') && !this.srcObject && !(this.dataset && this.dataset.kind === 'keepalive')) {   // keep-alive and mixer are not voices
      plays++;
      elements.add(this);
      activeMedia.add(this);
      check('play:' + (this.dataset && this.dataset.kind || 'audio'));
    }
    return origPlay.apply(this, arguments);
  };
  HTMLMediaElement.prototype.pause = function() {
    activeMedia.delete(this);
    return origPause.apply(this, arguments);
  };
  Element.prototype.removeAttribute = function(name) {
    if (name === 'src' && this instanceof HTMLMediaElement) activeMedia.delete(this);
    return origRemove.apply(this, arguments);
  };
  if ('speechSynthesis' in window) {
    const ss = window.speechSynthesis;
    const origSpeak = ss.speak.bind(ss);
    const origCancel = ss.cancel.bind(ss);
    ss.speak = function(u) {
      plays++;
      activeSpeech++;
      check('speak');
      const done = () => { activeSpeech = Math.max(0, activeSpeech - 1); };
      if (u && u.addEventListener) { u.addEventListener('end', done, { once: true }); u.addEventListener('error', done, { once: true }); }
      return origSpeak(u);
    };
    ss.cancel = function() {
      activeSpeech = 0;
      return origCancel();
    };
  }
  window.__sdOneVoice = () => ({ maxActive, plays, elements: elements.size, overlaps: overlaps.slice(0, 5) });
})();
"""
STATE = "window.Sutradhar ? window.Sutradhar._state() : null"


def check(cid: str, ok: bool, detail: str) -> None:
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + cid + "  " + detail)


def wait_state(page, expr: str, timeout: float = 15) -> bool:
    """Poll from outside the page: our pages forbid eval (CSP), which in-page polling would need."""
    fn = f"() => {{ const s = {STATE}; return !!s && ({expr}); }}"
    end = time.time() + timeout
    while time.time() < end:
        try:
            if page.evaluate(fn):
                return True
        except Exception:  # noqa: BLE001 - a navigation is in progress; try again
            pass
        page.wait_for_timeout(100)
    return False


def shot(page, name: str) -> None:
    path = OUT / f"{name}.png"
    page.screenshot(path=str(path))
    SHOTS.append(path.name)


def orb(page):
    return page.locator("sutradhar-overlay .orb-btn")


def start_step_timer(page) -> None:
    """Cook with me: a timed step waits for the cook; tap Start timer (FIX_ROUND_3 D)."""
    btn = page.locator("sutradhar-overlay .card .start-timer")
    btn.wait_for(timeout=15000)
    tap(page, btn)


def card_btn(page, text: str):
    # Question chips ("What's next?") are buttons too; they never count as the card's own controls.
    return page.locator("sutradhar-overlay .card button:not(.ask-chip)", has_text=text).first


def new_page(browser, view: str, mic: str = "ok", reduce: bool = False, offline: bool = False):
    vp = VIEWS[view]
    phone = view == "phone"
    ctx = browser.new_context(viewport=vp, device_scale_factor=2 if phone else 1, is_mobile=phone, has_touch=phone,
                              reduced_motion="reduce" if reduce else "no-preference")
    ctx.add_init_script(FAKE_MIC % json.dumps(mic))
    page = ctx.new_page()
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page._sd_errors = errors  # type: ignore[attr-defined]
    return ctx, page


HIT = """(el) => { const r = el.getBoundingClientRect(); const x = r.left + r.width / 2, y = r.top + r.height / 2;
  const root = el.getRootNode(); const hit = root.elementFromPoint ? root.elementFromPoint(x, y) : document.elementFromPoint(x, y);
  const name = (n) => n ? (n.tagName.toLowerCase() + (typeof n.className === 'string' && n.className ? '.' + n.className.split(' ').join('.') : '')) : 'nothing';
  return { x, y, ok: !!hit && (hit === el || el.contains(hit)), hit: name(hit) }; }"""


def tap(page, loc, tries: int = 10) -> None:
    """Tap an overlay control the way a finger would: once the page is still and the control is really the
    thing under that point. Slow CI machines can catch a smooth scroll mid-way. Bounded; says when it falls back."""
    loc.wait_for(state="visible", timeout=15000)
    last = None
    for _ in range(tries):
        y0 = page.evaluate("() => scrollY")
        page.wait_for_timeout(120)
        if page.evaluate("() => scrollY") != y0:
            continue
        last = loc.evaluate(HIT)
        if last["ok"]:
            page.mouse.click(last["x"], last["y"])
            return
        page.wait_for_timeout(200)
    print(f"note: tap fell back to a direct event; under the point: {last}")
    loc.dispatch_event("click")


def run(name: str, fn, *args) -> None:
    """One flow crashing is recorded as a failure, and the other flows still run. ONLY=<substring> runs a subset locally."""
    only = __import__("os").environ.get("ONLY", "")
    if only and not any(o and o in name for o in only.split(",")):
        return
    try:
        fn(*args)
    except Exception as exc:  # noqa: BLE001
        check(f"O-crash/{name}", False, f"{type(exc).__name__}: {str(exc).splitlines()[0][:160]}")


def rects_overlap(a: dict, b: dict) -> bool:
    return not (a["right"] <= b["left"] or b["right"] <= a["left"] or a["bottom"] <= b["top"] or b["bottom"] <= a["top"])


GEOM = """() => {
  const host = document.querySelector('sutradhar-overlay');
  const r = host.shadowRoot;
  const pick = (sel) => { const el = r.querySelector(sel); if (!el || el.hidden) return null;
    const b = el.getBoundingClientRect(); return b.width && b.height ? {left:b.left, top:b.top, right:b.right, bottom:b.bottom} : null; };
  return { vw: innerWidth, vh: innerHeight, bar: pick('.bar'), card: pick('.card'), toast: pick('.toast'), hint: pick('.hint-bubble'), back: pick('.back-chip') };
}"""

LINE = """() => {
  if (!(window.CSS && CSS.highlights)) return null;
  const h = CSS.highlights.get('sutradhar-now'); if (!h) return null;
  for (const range of h) { const b = range.getBoundingClientRect(); return {left:b.left, top:b.top, right:b.right, bottom:b.bottom}; }
  return null;
}"""


SITES = ["news-en", "short-1", "short-2", "story-1", "story-2", "story-3", "recipe-en", "article-hi", "article-mr", "forum-en", "reference-en",
         "workout-en", "breathing-en", "sleep-hi"]


def sites_fit(browser, view: str) -> None:
    """Every sample site fits the screen (no sideways scroll) and the orb is the top thing where it sits."""
    ctx, page = new_page(browser, view)
    for name in SITES:
        page.goto(BASE + f"/site/{name}", wait_until="networkidle")
        r = page.evaluate("""() => { const sw = document.documentElement.scrollWidth, vw = innerWidth;
            const host = document.querySelector('sutradhar-overlay'); const btn = host.shadowRoot.querySelector('.orb-btn');
            const b = btn.getBoundingClientRect(); const hit = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
            return { sw, vw, onTop: hit === host }; }""")
        check(f"O-fit/{view}/{name}", r["sw"] <= r["vw"] + 1 and r["onTop"], f"page width {r['sw']} vs screen {r['vw']}; orb on top: {r['onTop']}")
    ctx.close()


def core_flow(browser, view: str) -> None:
    ctx, page = new_page(browser, view)
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    time.sleep(0.4)
    shot(page, f"{view}-01-first-run")
    hint = page.evaluate(GEOM)["hint"]
    check(f"O-states/{view}/first-run", hint is not None, "first-run hint shows on a first visit")

    # O-tap: the orb reacts in the same frame as the tap
    page.route("**/api/map", lambda route: (time.sleep(1.2), route.continue_()))
    t = page.evaluate("""() => { const host = document.querySelector('sutradhar-overlay');
        const btn = host.shadowRoot.querySelector('.orb-btn'); const bar = host.shadowRoot.querySelector('.bar');
        const t0 = performance.now(); btn.click(); return bar.dataset.phase === 'understanding' ? performance.now() - t0 : 9999; }""")
    check(f"O-tap/{view}", t <= 100, f"orb changed state {t:.1f} ms after the tap (line 100 ms)")
    time.sleep(0.35)
    shot(page, f"{view}-02-understanding")
    page.unroute("**/api/map")
    ok = wait_state(page, "s.phase === 'asking'")
    check(f"O-states/{view}/asking", ok, "confirm card after understanding")
    time.sleep(0.5)
    shot(page, f"{view}-03-asking")

    # layout at every width, while the card is open
    for w in (320, 360, 390, 768, 1024, 1440):
        page.set_viewport_size({"width": w, "height": 800 if w > 500 else 760})
        time.sleep(0.15)
        g = page.evaluate(GEOM)
        boxes = {k: v for k, v in g.items() if isinstance(v, dict)}
        out = [k for k, v in boxes.items() if v["left"] < -1 or v["right"] > g["vw"] + 1 or v["top"] < -1 or v["bottom"] > g["vh"] + 1]
        names = list(boxes)
        clash = [f"{a}+{b}" for i, a in enumerate(names) for b in names[i + 1:] if rects_overlap(boxes[a], boxes[b])]
        check(f"O-layout/{view}/asking/{w}", not out and not clash, f"off-screen={out} overlaps={clash}")
    page.set_viewport_size(VIEWS[view])
    time.sleep(0.2)

    # O-first: from "Read it" to the voice playing
    page.evaluate("""() => { window.__sdPlay = 0; const a = [...document.querySelectorAll('audio')];
        HTMLMediaElement.prototype.__sdPlay = HTMLMediaElement.prototype.play;
        HTMLMediaElement.prototype.play = function() { const p = this.__sdPlay(); p.then(() => { if (!window.__sdPlay && this.dataset.kind === 'block') window.__sdPlay = performance.now(); }, () => {}); return p; };
        window.__sdClick = performance.now(); }""")
    tap(page, card_btn(page, "Read it"))
    ok = wait_state(page, "s.phase === 'reading' && s.playing")
    page.wait_for_timeout(1600)
    ms = page.evaluate("() => window.__sdPlay ? window.__sdPlay - window.__sdClick : -1")
    check(f"O-first/{view}", 0 <= ms <= 1500, f"first words {ms:.0f} ms after Read it (line 1500 ms, local server)")
    shot(page, f"{view}-04-reading")
    check(f"O-states/{view}/reading", ok, "pill, caption and lit line while reading")

    # O-cover: sample the lit line against the pill while it follows the voice
    hits, samples = 0, 0
    for _ in range(14):
        line, g = page.evaluate(LINE), page.evaluate(GEOM)
        if line and g["bar"]:
            samples += 1
            if rects_overlap(line, g["bar"]) or (g["toast"] and rects_overlap(line, g["toast"])):
                hits += 1
        page.wait_for_timeout(300)
    check(f"O-cover/{view}", samples > 0 and hits == 0, f"lit line under the orb {hits} of {samples} samples")

    # paused
    tap(page, page.locator("sutradhar-overlay .controls .ib.primary"))
    wait_state(page, "!s.playing")
    time.sleep(0.3)
    shot(page, f"{view}-05-paused")
    check(f"O-states/{view}/paused", page.evaluate(STATE)["playing"] is False, "pause holds the place")

    # menu
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    time.sleep(0.3)
    shot(page, f"{view}-06-menu")
    page.keyboard.press("Escape")

    # summary
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Summary"))
    ok = wait_state(page, "s.panel === 'summary'")
    page.wait_for_timeout(600)
    shot(page, f"{view}-07-summary")
    check(f"O-summary/{view}", ok, "summary card opens from the menu")

    # one part
    tap(page, card_btn(page, "Back"))
    tap(page, card_btn(page, "One part"))
    ok = wait_state(page, "s.panel === 'onepart'")
    time.sleep(0.3)
    shot(page, f"{view}-08-onepart")
    check(f"O-onepart/{view}", ok, "one-part card with sections and a field")

    # O-names: every control has a name
    unnamed = page.evaluate("""() => { const r = document.querySelector('sutradhar-overlay').shadowRoot;
        return [...r.querySelectorAll('button, input, select, a')].filter(b => !b.hidden && b.offsetParent !== null)
          .filter(b => !((b.getAttribute('aria-label') || '').trim() || (b.textContent || '').trim()))
          .map(b => b.className); }""")
    check(f"O-names/{view}", not unnamed, f"controls without a name: {unnamed}")
    errs = [e for e in page._sd_errors if "favicon" not in e]  # type: ignore[attr-defined]
    check(f"O-console/{view}/core", not errs, f"console errors: {errs[:3]}")
    ctx.close()


def turning_flow(browser, view: str) -> None:
    ctx, page = new_page(browser, view)
    page.goto(BASE + "/site/story-1", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading'")
    n = page.evaluate(STATE)["blocks"]
    # hold the next page for a moment so the "turning" state can be seen and recorded
    page.route("**/site/story-2", lambda route: (time.sleep(2.0), route.continue_()))
    for _ in range(max(0, n - 1)):
        tap(page, page.locator("sutradhar-overlay .controls button[aria-label='Next part']"))
        page.wait_for_timeout(150)
    ok = wait_state(page, "s.phase === 'turning'", timeout=60)
    if ok:
        shot(page, f"{view}-09-turning")
    check(f"O-turning/{view}", ok, "after the last part, the page turns by itself")
    try:
        page.wait_for_url("**/site/story-2", timeout=10000)
        moved = True
    except Exception:  # noqa: BLE001
        moved = False
    cont = moved and wait_state(page, "s.phase === 'reading' && s.playing", timeout=15)
    if cont:
        page.wait_for_timeout(800)
        shot(page, f"{view}-10-next-page-reading")
    check(f"O-continue/{view}", cont, "page 2 opens and reading continues without asking again")
    ctx.close()
    # done (end of the last page, no next link), in a fresh tab so page 2 can't turn on its own meanwhile
    ctx, page = new_page(browser, view)
    page.goto(BASE + "/site/story-3", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading'")
    n = page.evaluate(STATE)["blocks"]
    for _ in range(max(0, n - 1)):
        tap(page, page.locator("sutradhar-overlay .controls button[aria-label='Next part']"))
        page.wait_for_timeout(150)
    ok = wait_state(page, "s.ended", timeout=60)
    page.wait_for_timeout(300)
    shot(page, f"{view}-11-done")
    check(f"O-states/{view}/done", ok, "the end of the story says so and offers to read again")
    ctx.close()


def cook_flow(browser, view: str, mic: str) -> None:
    ctx, page = new_page(browser, view, mic=mic)
    page.goto(BASE + "/site/recipe-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Cook with me"))
    ok = wait_state(page, "s.phase === 'cook'")
    page.wait_for_timeout(900)
    if mic == "blocked":
        shot(page, f"{view}-14-mic-blocked")
        toast = page.evaluate(STATE)["toast"] or ""
        check(f"O-mic/{view}/blocked", "microphone is blocked" in toast, f"toast: {toast[:80]}")
        ctx.close()
        return
    shot(page, f"{view}-12-cook-waiting")
    check(f"O-cook/{view}", ok, "cook-along opens with the ingredients")
    tap(page, page.locator("sutradhar-overlay .card .cook-grid button", has_text="Next"))
    try:
        start_step_timer(page)
        page.locator("sutradhar-overlay .card .timer").wait_for(timeout=15000)
        page.wait_for_timeout(1500)
        shot(page, f"{view}-13-cook-timer")
        t = page.locator("sutradhar-overlay .card .timer .time").inner_text()
        check(f"O-cook/{view}/timer", t.startswith("0:2"), f"timer shows {t} (expected 0:2x for a 30 s step)")
    except Exception as exc:  # noqa: BLE001
        check(f"O-cook/{view}/timer", False, f"no timer: {exc}")
    ctx.close()


def guided_flow(browser, view: str) -> None:
    """Workout pacer counts reps, pace is adjustable and remembered; breathing changes phase; sleep shows its veil."""
    ctx, page = new_page(browser, view)
    page.goto(BASE + "/site/workout-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'workout'")
    for _ in range(3):                                    # warm-up, set-up, then the sets step
        before = page.evaluate(STATE)["guide"]["i"]
        page.wait_for_timeout(400)
        tap(page, card_btn(page, "Next"))
        wait_state(page, f"s.guide && s.guide.i === {before + 1}", 5)
    counted = wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'reps' && s.guide.run.n >= 2", 40)
    shot(page, f"{view}-20-workout")
    check(f"O-guide/{view}/workout", counted, "the rep pacer starts and counts (rep 2 reached)")
    scale0 = page.evaluate(STATE)["guide"]["scale"]
    tap(page, card_btn(page, "Slower"))
    page.wait_for_timeout(300)
    g = page.evaluate(STATE)["guide"]
    stored = page.evaluate("() => localStorage.getItem('sutradhar:v1:pace') || ''")
    check(f"O-guide/{view}/pace", g["scale"] > scale0 and '"scale"' in stored, f"pace {scale0} -> {g['scale']}, remembered: {bool(stored)}")
    ctx.close()

    ctx, page = new_page(browser, view)
    page.goto(BASE + "/site/breathing-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'breathing'")
    page.wait_for_timeout(400)
    tap(page, card_btn(page, "Next"))
    inhale = wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'breath' && s.guide.run.phase === 'in'", 20)
    held = wait_state(page, "s.guide && s.guide.run && s.guide.run.phase === 'hold'", 10)
    orb_breathes = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.bar').dataset.breath || ''")
    shot(page, f"{view}-21-breathing")
    check(f"O-guide/{view}/breath", inhale and held and orb_breathes == "hold", f"in -> hold; orb breathes: {orb_breathes or 'no'}")
    ctx.close()

    ctx, page = new_page(browser, view)
    page.goto(BASE + "/site/sleep-hi", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    ok = wait_state(page, "s.guide && s.guide.kind === 'sleep' && s.guide.sleepEnd > 0")
    veil = page.evaluate("() => !document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.veil').hidden")
    shot(page, f"{view}-22-sleep")
    check(f"O-guide/{view}/sleep", ok and veil, f"sleep timer set: {ok}; quiet screen: {veil}")
    errs = [e for e in page._sd_errors if "favicon" not in e]  # type: ignore[attr-defined]
    check(f"O-guide/{view}/console", not errs, "; ".join(errs[:3]) or "no console errors")
    ctx.close()


def problem_flows(browser, view: str) -> None:
    # offline
    ctx, page = new_page(browser, view)
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    ctx.set_offline(True)
    tap(page, orb(page))
    ok = wait_state(page, "s.panel === 'problem'")
    time.sleep(0.4)
    shot(page, f"{view}-15-offline")
    title = page.locator("sutradhar-overlay .card h2").inner_text() if ok else ""
    check(f"O-states/{view}/offline", "offline" in title.lower(), f"card title: {title}")
    ctx.close()
    # unreadable
    ctx, page = new_page(browser, view)
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    page.route("**/api/map", lambda r: r.fulfill(status=422, content_type="application/json",
              body=json.dumps({"error": {"code": "PAGE_EMPTY", "message": "There's nothing to read on this page.", "retryable": False}})))
    tap(page, orb(page))
    ok = wait_state(page, "s.panel === 'problem'")
    time.sleep(0.4)
    shot(page, f"{view}-16-unreadable")
    title = page.locator("sutradhar-overlay .card h2").inner_text() if ok else ""
    check(f"O-states/{view}/unreadable", "nothing to read" in title.lower(), f"card title: {title}")
    ctx.close()
    # voice fallback
    ctx, page = new_page(browser, view)
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    page.route("**/api/tts", lambda r: r.fulfill(status=503, content_type="application/json",
              body=json.dumps({"error": {"code": "TTS_UNAVAILABLE", "message": "The Gemini voice isn't answering right now.", "retryable": True}})))
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    page.wait_for_timeout(600)
    shot(page, f"{view}-17-voice-fallback")
    st = page.evaluate(STATE)
    check(f"O-states/{view}/voice-fallback", st["voice"] == "browser" and "browser's voice" in (st["toast"] or ""),
          f"voice={st['voice']} toast={str(st['toast'])[:70]}")
    ctx.close()


def keyboard_and_motion(browser) -> None:
    ctx, page = new_page(browser, "desktop", reduce=True)
    page.goto(BASE + "/site/article-hi", wait_until="networkidle")
    page.keyboard.press("Alt+Shift+S")
    ok = wait_state(page, "s.phase === 'asking'")
    page.wait_for_timeout(300)
    focused = page.evaluate("() => { const r = document.querySelector('sutradhar-overlay').shadowRoot; const a = r.activeElement; return a ? (a.textContent || a.getAttribute('aria-label') || '').trim() : ''; }")
    check("O-keys/focus", ok and focused.startswith("पढ़िए"), f"focus after Alt+Shift+S landed on: {focused!r}")
    shot(page, "desktop-18-hindi-asking-keyboard")
    anims = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.getAnimations().filter(a => a.playState === 'running').length")
    check("O-motion/reduced", anims == 0, f"{anims} animations running with reduced motion on")
    page.keyboard.press("Enter")
    ok2 = wait_state(page, "s.phase === 'reading'")
    check("O-keys/enter", ok2, "Enter on the focused answer starts reading")
    page.keyboard.press("Alt+Shift+S")
    ok3 = wait_state(page, "!s.playing")
    check("O-keys/pause", ok3, "Alt+Shift+S pauses while reading")
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    page.keyboard.press("Escape")
    ok4 = wait_state(page, "s.panel === null")
    check("O-keys/escape", ok4, "Escape closes the menu")
    ctx.close()


def liquid(browser) -> None:
    """Liquid glass: switches from the strip, follows the page's tone, keeps the layout and cover lines."""
    for view in VIEWS:
        ctx, page = new_page(browser, view)
        page.goto(BASE + "/site/news-en", wait_until="networkidle")
        tap(page, page.locator("sutradhar-strip .look-switch button", has_text="Liquid"))
        look = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.dock').dataset.look")
        check(f"O-liquid/{view}/switch", look == "liquid", f"look after tapping Liquid: {look}")
        page.reload(wait_until="networkidle")
        kept = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.dock').dataset.look")
        check(f"O-liquid/{view}/remembered", kept == "liquid", f"look after reload: {kept}")
        tap(page, orb(page))
        wait_state(page, "s.phase === 'asking'")
        page.wait_for_timeout(400)
        shot(page, f"{view}-19-liquid-asking")
        tap(page, card_btn(page, "Read it"))
        wait_state(page, "s.phase === 'reading' && s.playing")
        page.wait_for_timeout(1500)
        shot(page, f"{view}-20-liquid-reading")
        hits, samples = 0, 0
        for _ in range(10):
            line, g = page.evaluate(LINE), page.evaluate(GEOM)
            if line and g["bar"]:
                samples += 1
                hits += rects_overlap(line, g["bar"]) or bool(g["toast"] and rects_overlap(line, g["toast"]))
            page.wait_for_timeout(300)
        check(f"O-liquid/{view}/cover", samples > 0 and hits == 0, f"lit line under the pill {hits} of {samples}")
        # a dark page under the glass flips the tint
        page.evaluate("() => { const s = new CSSStyleSheet(); s.replaceSync('html,body{background:#101214!important;color:#ddd!important}'); document.adoptedStyleSheets = [...document.adoptedStyleSheets, s]; window.scrollBy(0, 1); }")
        page.wait_for_timeout(600)
        tone = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.dock').dataset.tone")
        shot(page, f"{view}-21-liquid-dark-page")
        check(f"O-liquid/{view}/tone", tone == "dark", f"tint on a dark page: {tone}")
        ctx.close()


def backdrops(browser) -> None:
    """The glass over five very different pages (visual record; contrast itself is checked at build)."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    styles = {
        "white": "html,body{background:#fff!important}",
        "black": "html,body{background:#000!important;color:#eee!important}",
        "photo": "html,body{background:radial-gradient(circle at 70% 70%,#f6d365,#fda085 30%,#2b5876 70%,#4e4376)!important}",
        "busy-ads": "html,body{background:repeating-linear-gradient(45deg,#ff004c 0 18px,#ffe600 18px 36px,#00c2ff 36px 54px)!important}",
        "code": "html,body{background:#1e1e1e!important;color:#d4d4d4!important;font-family:monospace!important}",
    }
    for name, css in styles.items():
        # our pages forbid inline <style>; a constructed sheet is how the test paints the backdrop
        page.evaluate("css => { const s = new CSSStyleSheet(); s.replaceSync(css); window.__bd = s; document.adoptedStyleSheets = [...document.adoptedStyleSheets, s]; }", css)
        page.wait_for_timeout(200)
        page.screenshot(path=str(OUT / f"backdrop-{name}.png"), clip={"x": 820, "y": 300, "width": 460, "height": 500})
        SHOTS.append(f"backdrop-{name}.png")
        page.evaluate("() => { document.adoptedStyleSheets = document.adoptedStyleSheets.filter(s => s !== window.__bd); }")
    check("O-backdrops", True, "5 backdrop screenshots saved for the visual pass")
    ctx.close()


def one_voice_flow(browser) -> None:
    """O-onevoice: at most one active vocal source through confirm, first part, pause/play, skip, page turn."""
    for site, read_label, do_turn in (("story-1", "Read it", True), ("article-hi", "पढ़िए", False), ("news-en", "Read it", False)):
        ctx, page = new_page(browser, "desktop")
        ctx.add_init_script(ONEVOICE_PROBE)
        # Check /help link in the demo strip on the first site too
        page.goto(BASE + f"/site/{site}", wait_until="networkidle")
        if site == "story-1":
            has_help = page.evaluate("""() => {
                const r = document.querySelector('sutradhar-strip').shadowRoot;
                return !!r.querySelector('a[href="/help"]') && !!r.querySelector('select option[value="/help"]');
            }""")
            check("O-strip/help", has_help, "demo strip links to /help in links row and select")
        # Delay confirm TTS slightly on story-1 and article-hi so tapping Read it races the confirm fetch
        if site in ("story-1", "article-hi"):
            hits = [0]
            def slow_first(route):
                hits[0] += 1
                if hits[0] == 1:
                    time.sleep(0.35)
                route.continue_()
            page.route("**/api/tts", slow_first)
        tap(page, orb(page))
        wait_state(page, "s.phase === 'asking'")
        # Tap Read it quickly while confirm line is fetching/playing
        tap(page, card_btn(page, read_label))
        wait_state(page, "s.phase === 'reading' && s.playing")
        page.wait_for_timeout(500)
        # Pause then play
        tap(page, page.locator("sutradhar-overlay .controls .ib.primary"))
        wait_state(page, "!s.playing")
        page.wait_for_timeout(200)
        tap(page, page.locator("sutradhar-overlay .controls .ib.primary"))
        wait_state(page, "s.playing")
        page.wait_for_timeout(300)
        # Skip forward (bounded; check idx before tapping so we never tap a disabled button)
        st = page.evaluate(STATE)
        n = st["blocks"]
        for _ in range(2):
            st = page.evaluate(STATE)
            if st["phase"] != "reading" or st["idx"] >= n - 1:
                break
            tap(page, page.locator("sutradhar-overlay .controls button[aria-label='Next part']"))
            page.wait_for_timeout(150)
        rep1 = page.evaluate("() => window.__sdOneVoice()")
        rep2 = {"maxActive": 0, "plays": 0, "elements": 0, "overlaps": []}
        if do_turn:
            page.unroute("**/api/tts")
            for _ in range(max(0, n)):
                st = page.evaluate(STATE)
                if st["phase"] != "reading" or st["idx"] >= n - 1:
                    break
                tap(page, page.locator("sutradhar-overlay .controls button[aria-label='Next part']"))
                page.wait_for_timeout(150)
            wait_state(page, "s.phase === 'turning'", timeout=40)
            page.wait_for_url("**/site/story-2", timeout=15000)
            wait_state(page, "s.phase === 'reading' && s.playing", timeout=15)
            page.wait_for_timeout(500)
            rep2 = page.evaluate("() => window.__sdOneVoice()")
        max_a = max(rep1["maxActive"], rep2["maxActive"])
        plays = rep1["plays"] + rep2["plays"]
        elems = max(rep1["elements"], rep2["elements"])
        overlaps = rep1["overlaps"] + rep2["overlaps"]
        check(f"O-onevoice/{site}", max_a <= 1 and plays >= 2 and elems <= 1,
              f"max active={max_a}, plays={plays}, audio elems={elems}, overlaps={overlaps[:2]}")
        ctx.close()


def lock_and_outside_tap_flow(browser) -> None:
    """O-lock: Media Session handlers, outside tap stops following (never pauses), lock setting on/off, browser lock toast."""
    ctx, page = new_page(browser, "phone")
    ctx.add_init_script("""(() => {
        window.__sdMediaHandlers = [];
        if ('mediaSession' in navigator) {
            const orig = navigator.mediaSession.setActionHandler.bind(navigator.mediaSession);
            navigator.mediaSession.setActionHandler = function(a, fn) {
                if (fn) window.__sdMediaHandlers.push(a);
                return orig(a, fn);
            };
        }
    })();""")
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    handlers = set(page.evaluate("() => window.__sdMediaHandlers"))
    need = {"play", "pause", "previoustrack", "nexttrack", "stop"}
    check("O-lock/media-session", need <= handlers, f"registered handlers: {sorted(handlers)}")

    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading' && s.playing")
    page.wait_for_timeout(400)

    # Tap outside the pill on the article: keeps playing, stops following, shows Back to the line
    page.mouse.click(50, 220)
    page.wait_for_timeout(200)
    st = page.evaluate(STATE)
    back_vis = page.locator("sutradhar-overlay .back-chip").is_visible()
    tap(page, page.locator("sutradhar-overlay .back-chip"))
    page.wait_for_timeout(150)
    st2 = page.evaluate(STATE)
    check("O-lock/outside-tap", st["playing"] and not st["follow"] and back_vis and st2["follow"],
          f"playing={st['playing']}, follow after tap={st['follow']}, chip={back_vis}, after chip={st2['follow']}")

    # Simulated screen lock (visibilitychange -> hidden) with setting ON (default): keeps playing
    page.evaluate("""() => {
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    page.wait_for_timeout(200)
    kept_playing = page.evaluate(STATE)["playing"]
    page.evaluate("""() => {
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' });
        document.dispatchEvent(new Event('visibilitychange'));
    }""")

    # Toggle "Keep reading when the screen locks" OFF in the menu -> hidden now pauses
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Keep reading when the screen locks"))
    page.keyboard.press("Escape")
    page.evaluate("""() => {
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    page.wait_for_timeout(200)
    paused_when_off = not page.evaluate(STATE)["playing"]
    check("O-lock/visibility", kept_playing and paused_when_off,
          f"kept playing when ON={kept_playing}, paused when OFF={paused_when_off}")
    ctx.close()

    # Device voice + lock shows the one-time notice. The device voice is stubbed so the check does not depend on which
    # voices the test machine has (CI Chromium has none, so real speech fails at once with a different toast).
    ctx, page = new_page(browser, "phone")
    page.add_init_script("""(() => {
        const synth = { speaking: false, pending: false, paused: false,
          getVoices: () => [{ name: 'Test voice', lang: 'en-US', default: true, localService: true, voiceURI: 'test' }],
          speak(u) { this.speaking = true; setTimeout(() => u.dispatchEvent(new Event('start')), 10); },
          cancel() { this.speaking = false; }, pause() { this.paused = true; }, resume() { this.paused = false; },
          addEventListener() {}, removeEventListener() {} };
        Object.defineProperty(window, 'speechSynthesis', { configurable: true, get: () => synth });
    })()""")
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    page.route("**/api/tts", lambda r: r.fulfill(status=503, content_type="application/json",
               body=json.dumps({"error": {"code": "TTS_UNAVAILABLE", "message": "Voice down.", "retryable": True}})))
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading' && s.playing && s.voice === 'browser'")
    page.evaluate("""() => {
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    page.wait_for_timeout(200)
    toast = page.evaluate(STATE)["toast"] or ""
    check("O-lock/browser-toast", "phone's own voice stops when the screen locks" in toast, f"toast: {toast[:90]}")
    ctx.close()


def voice_order_flow(browser) -> None:
    """O-voice: per-part voice decision, recovers from one failed part, caption shows voice name in words."""
    ctx, page = new_page(browser, "desktop")
    # Fetch a real silent MP3 from our local dev server to serve with controlled headers per part
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    sample_mp3 = page.evaluate("""async () => {
        const text = 'A calm storyteller reads this sentence slowly so each part lasts several seconds during the voice order check. '.repeat(3);
        const r = await fetch('/api/tts', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({text, lang: 'en'}) });
        const buf = new Uint8Array(await r.arrayBuffer());
        let s = ''; for (let i = 0; i < buf.length; i++) s += String.fromCharCode(buf[i]);
        return btoa(s);
    }""")
    import base64
    mp3_bytes = base64.b64decode(sample_mp3)

    def route_tts(route):
        body = json.loads(route.request.post_data or "{}")
        txt = body.get("text", "")
        if "Shall I read it" in txt:
            route.fulfill(status=200, content_type="audio/mpeg", body=mp3_bytes,
                          headers={"X-Sutradhar-Model": "gemini", "X-Sutradhar-Cache": "hit"})
        elif "Volunteers turn a forgotten stepwell" in txt:
            route.fulfill(status=503, content_type="application/json",
                          body=json.dumps({"error": {"code": "TTS_UNAVAILABLE", "message": "Temporary hiccup.", "retryable": True}}))
        elif "For most of the last thirty years" in txt:
            route.fulfill(status=200, content_type="audio/mpeg", body=mp3_bytes,
                          headers={"X-Sutradhar-Model": "chirp3-hd", "X-Sutradhar-Cache": "miss"})
        else:
            route.fulfill(status=200, content_type="audio/mpeg", body=mp3_bytes,
                          headers={"X-Sutradhar-Model": "gemini-3.8-flash-tts", "X-Sutradhar-Cache": "miss"})

    page.route("**/api/tts", route_tts)
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    page.wait_for_timeout(300)
    confirm_lbl = page.evaluate(STATE)["voiceLabel"]

    # Part 1 fails -> falls back to Browser voice for part 1
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading' && s.voice === 'browser'")
    cap0 = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.caption .sub').textContent || ''")

    # Skip to part 2 -> recovers to server voice (Chirp 3 HD) and caption shows Google Chirp voice
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='Next part']"))
    wait_state(page, "s.idx === 1 && s.voice === 'ai' && s.voiceLabel === 'Google Chirp voice'")
    cap1 = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.caption .sub').textContent || ''")

    # Skip to part 3 -> live Gemini voice in caption
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='Next part']"))
    wait_state(page, "s.idx === 2 && s.voice === 'ai' && s.voiceLabel === 'Gemini voice'")
    cap2 = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.caption .sub').textContent || ''")

    ok = (confirm_lbl == "Stored Gemini voice"
          and "Browser voice" in cap0
          and "Google Chirp voice" in cap1
          and "Gemini voice" in cap2)
    check("O-voice/per-part", ok, f"confirm={confirm_lbl!r}, p1={cap0!r}, p2={cap1!r}, p3={cap2!r}")
    ctx.close()


def menu_controls_flow(browser) -> None:
    """O-menu: More button labelled, first-time More hint once, Parts jump, Read from start, Follow toggle, Next/Prev page."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading' && s.playing")
    page.wait_for_timeout(200)
    more_lbl = page.locator("sutradhar-overlay .controls button[aria-label='More options']").inner_text().strip()
    hint_txt = page.locator("sutradhar-overlay .hint-bubble").inner_text() if page.locator("sutradhar-overlay .hint-bubble").is_visible() else ""
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    wait_state(page, "s.panel === 'menu'")
    hint_gone = not page.locator("sutradhar-overlay .hint-bubble").is_visible()
    menu_text = page.locator("sutradhar-overlay .menu").inner_text()
    need_items = ["Read from the start", "Parts", "Speed", "Follow the voice on the page", "Look", "Keep reading when the screen locks", "Bookmark here", "Stop reading"]
    missing = [m for m in need_items if m not in menu_text]
    check("O-menu/items", more_lbl == "More" and "More" in hint_txt and hint_gone and not missing,
          f"label={more_lbl!r}, hint={hint_txt!r}, hint_gone={hint_gone}, missing={missing}")

    # Jump to Part 3 via Parts panel, then Read from the start back to Part 1
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Parts"))
    wait_state(page, "s.panel === 'parts'")
    tap(page, page.locator("sutradhar-overlay .parts-list .part-item").nth(2))
    jumped = wait_state(page, "s.idx === 2")
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Read from the start"))
    restarted = wait_state(page, "s.idx === 0")
    # Toggle Follow the voice on the page Off
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Follow the voice on the page"))
    follow_off = not page.evaluate(STATE)["follow"]
    check("O-menu/actions", jumped and restarted and follow_off,
          f"jumped_to_3={jumped}, restarted={restarted}, follow_off={follow_off}")

    # On story-2, menu has both Next page and Previous page, and More hint does not reappear
    page.goto(BASE + "/site/story-2", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading'")
    page.wait_for_timeout(200)
    hint_again = page.locator("sutradhar-overlay .hint-bubble").is_visible()
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    wait_state(page, "s.panel === 'menu'")
    s2_menu = page.locator("sutradhar-overlay .menu").inner_text()
    check("O-menu/nav-and-once", (not hint_again) and "Next page" in s2_menu and "Previous page" in s2_menu,
          f"hint_again={hint_again}, has_next={'Next page' in s2_menu}, has_prev={'Previous page' in s2_menu}")
    ctx.close()


def guide_sheet_flow(browser) -> None:
    """O-guide-sheet: guide card is <=40% height on phone, <=360px wide on desktop, page scrollable, Minimise keeps pill & reopens."""
    ctx, page = new_page(browser, "phone")
    page.goto(BASE + "/site/recipe-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Cook with me"))
    wait_state(page, "s.phase === 'cook' && s.panel === 'cook'")
    tap(page, page.locator("sutradhar-overlay .card .cook-grid button", has_text="Next"))
    start_step_timer(page)
    page.locator("sutradhar-overlay .card .timer").wait_for(timeout=15000)
    box = page.evaluate("""() => {
        const c = document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.card');
        const r = c.getBoundingClientRect();
        return { h: r.height, vh: innerHeight, w: r.width };
    }""")
    y0 = page.evaluate("() => scrollY")
    page.evaluate("() => window.scrollBy(0, 140)")
    y1 = page.evaluate("() => scrollY")
    # Minimise -> pill keeps step name and timer; tap caption -> reopens
    tap(page, page.locator("sutradhar-overlay .card button[aria-label='Minimise']"))
    minimised = wait_state(page, "s.phase === 'cook' && s.panel === null")
    cap = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.caption').textContent || ''")
    tap(page, page.locator("sutradhar-overlay .caption"))
    reopened = wait_state(page, "s.phase === 'cook' && s.panel === 'cook'")
    check("O-guide-sheet/phone",
          box["h"] <= box["vh"] * 0.40 + 2 and y1 != y0 and minimised and (":" in cap) and reopened,
          f"h={box['h']:.0f}/{box['vh']} ({box['h']/box['vh']*100:.0f}%), scrolled={y1 != y0}, min={minimised}, cap={cap[:60]!r}, reopen={reopened}")
    ctx.close()

    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/recipe-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Cook with me"))
    wait_state(page, "s.phase === 'cook' && s.panel === 'cook'")
    w = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.card').getBoundingClientRect().width")
    check("O-guide-sheet/desktop", w <= 362, f"desktop guide card width={w:.0f}px (max 360px)")
    ctx.close()


def speed_per_mode_flow(browser) -> None:
    """O-speed: stepper 0.75..2 with words, preservesPitch, reading speed never leaks into workout/breathing."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading' && s.playing")
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    wait_state(page, "s.panel === 'menu'")
    w0 = page.locator("sutradhar-overlay .menu .speed-words").inner_text()
    tap(page, page.locator("sutradhar-overlay .menu button[aria-label='Faster speed']"))
    w1 = page.locator("sutradhar-overlay .menu .speed-words").inner_text()
    tap(page, page.locator("sutradhar-overlay .menu button[aria-label='Faster speed']"))
    w2 = page.locator("sutradhar-overlay .menu .speed-words").inner_text()
    r_read = page.evaluate(STATE)["rate"]
    check("O-speed/stepper", w0 == "1x, normal" and w1 == "1.15x, a little faster" and w2 == "1.3x, faster" and r_read == 1.3,
          f"{w0!r} -> {w1!r} -> {w2!r} (rate={r_read})")

    # Workout guide has its own speed (1x, unaffected by reading 1.3x)
    page.goto(BASE + "/site/workout-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'workout'")
    r_work0 = page.evaluate(STATE)["rate"]
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    wait_state(page, "s.panel === 'menu'")
    tap(page, page.locator("sutradhar-overlay .menu button[aria-label='Slower speed']"))
    r_work1 = page.evaluate(STATE)["rate"]

    # Breathing guide has its own speed (still 1x, unaffected by reading 1.3x or workout 0.9x)
    page.goto(BASE + "/site/breathing-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'breathing'")
    r_breath = page.evaluate(STATE)["rate"]
    check("O-speed/isolated", r_work0 == 1 and r_work1 == 0.9 and r_breath == 1,
          f"reading=1.3 -> workout={r_work0} -> slowed={r_work1} -> breathing={r_breath}")
    ctx.close()


def instant_summary_flow(browser) -> None:
    """O-summary/instant: shows Quick summary (no AI) in <300ms even when Gemini fails, and upgrades when Gemini answers."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")

    # 1. Failing /api/summary -> instant Quick summary appears in <300ms (same frame) and stays after 503
    page.route("**/api/summary", lambda r: r.fulfill(status=503, content_type="application/json",
               body=json.dumps({"error": {"code": "SUMMARY_UNAVAILABLE", "message": "No AI", "retryable": True}})))
    res1 = page.evaluate("""() => {
        const r = document.querySelector('sutradhar-overlay').shadowRoot;
        const btn = [...r.querySelectorAll('.card button')].find(b => b.textContent.trim() === 'Summary');
        const t0 = performance.now();
        btn.click();
        const ms = performance.now() - t0;
        const lbl = (r.querySelector('.card .label') || {}).textContent || '';
        const txt = (r.querySelector('.card .summary-text') || {}).textContent || '';
        return { ms, lbl, txt };
    }""")
    page.wait_for_timeout(400)
    still_there = page.evaluate(STATE)["panel"] == "summary"
    check("O-summary/instant-no-ai", res1["ms"] < 300 and "Quick summary (no AI)" in res1["lbl"] and len(res1["txt"]) > 40 and still_there,
          f"{res1['ms']:.1f}ms, label={res1['lbl']!r}, len={len(res1['txt'])}, stays_after_503={still_there}")

    # 2. Succeeding /api/summary -> shows Quick summary first, then upgrades to Gemini's summary
    tap(page, card_btn(page, "Back"))
    wait_state(page, "s.panel === 'confirm'")
    page.unroute("**/api/summary")
    page.route("**/api/summary", lambda r: r.fulfill(status=200, content_type="application/json",
               body=json.dumps({"summary": "Gemini summarised the stepwell reading garden story.", "language": "en",
                                "topic": "stepwell", "label": "Summary by Gemini, not the page's own words."})))
    before_lbl = page.evaluate("""() => {
        const r = document.querySelector('sutradhar-overlay').shadowRoot;
        const btn = [...r.querySelectorAll('.card button')].find(b => b.textContent.trim() === 'Summary');
        btn.click();
        return (r.querySelector('.card .label') || {}).textContent || '';
    }""")
    page.wait_for_timeout(400)
    after_lbl = page.locator("sutradhar-overlay .card .label").text_content() or ""
    after_txt = page.locator("sutradhar-overlay .card .summary-text").text_content() or ""
    check("O-summary/gemini-upgrade", "Quick summary" in before_lbl and "Gemini's summary" in after_lbl and "Gemini summarised" in after_txt,
          f"before={before_lbl!r} -> after={after_lbl!r}")
    ctx.close()


def read_page_flow(browser) -> None:
    """O-read: /read has the same demo strip navigation, local-only draft persistence, Clear button, and reads pasted text."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/read", wait_until="networkidle")
    has_strip = page.evaluate("""() => {
        const host = document.querySelector('sutradhar-strip');
        if (!host || !host.shadowRoot) return false;
        const r = host.shadowRoot;
        return !!r.querySelector('a[href="/site/news-en"]') && !!r.querySelector('a[href="/help"]') && !!r.querySelector('a[href="/read"][aria-current="page"]');
    }""")
    has_note = "Kept on this device only. Our server reads it and keeps nothing." in (page.text_content("body") or "")
    draft = "A private paragraph saved only on this device so Sutradhar can read it aloud when I return."
    page.fill("#text", draft)
    page.reload(wait_until="networkidle")
    kept = page.input_value("#text") == draft
    page.click("#clear-text")
    cleared_now = page.input_value("#text") == ""
    page.reload(wait_until="networkidle")
    cleared_after = page.input_value("#text") == "" and page.evaluate("() => localStorage.getItem('sutradhar:v1:draft')") is None
    page.fill("#text", draft)
    page.click("#f-text button[type='submit']")
    asked = wait_state(page, "s.phase === 'asking'")
    check("O-read", has_strip and has_note and kept and cleared_now and cleared_after and asked,
          f"strip={has_strip}, note={has_note}, draft_kept={kept}, cleared={cleared_now and cleared_after}, asked={asked}")
    ctx.close()


def workout_routines_flow(browser) -> None:
    """O-workout-guide: hold step shows Suggested label + next preview, Save this routine, My routines starts it on another page."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/workout-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'workout'")
    # Step 0 is Materials; Step 1 is 30s warm-up -> runs as guided hold with Suggested label and Next preview
    tap(page, card_btn(page, "Next"))
    hold_started = wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'hold'", 15)
    card_txt = page.locator("sutradhar-overlay .card").text_content() or ""
    has_suggested = "Suggested: 3 sets of 10, 30 s rest" in card_txt
    has_next = "Next:" in card_txt
    tap(page, card_btn(page, "Save this routine"))
    page.wait_for_timeout(200)
    saved_ls = page.evaluate("() => localStorage.getItem('sutradhar:v1:routines') || ''")

    # Open a different page (news-en), start the saved routine from My routines without visiting workout-en
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    orb(page).click(button="right")
    wait_state(page, "s.panel === 'menu'")
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="My routines"))
    wait_state(page, "s.panel === 'routines'")
    tap(page, page.locator("sutradhar-overlay .card .routine-row button", has_text="Start").first)
    started_other = wait_state(page, "s.guide && s.guide.kind === 'workout'")
    # Clear saved routine from My routines
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    wait_state(page, "s.panel === 'menu'")
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="My routines"))
    wait_state(page, "s.panel === 'routines'")
    tap(page, card_btn(page, "Clear all"))
    page.wait_for_timeout(150)
    cleared = page.evaluate("() => JSON.parse(localStorage.getItem('sutradhar:v1:routines') || '[]').length === 0")
    check("O-workout-guide", hold_started and has_suggested and has_next and "Bench dips" in saved_ls and started_other and cleared,
          f"hold={hold_started}, suggested={has_suggested}, next={has_next}, started_elsewhere={started_other}, cleared={cleared}")
    ctx.close()


def breathing_teacher_flow(browser) -> None:
    """O-breathing/teacher: Count aloud is ON by default, cues in/2/3/4/hold/out fetched in same voice, toggle persisted."""
    ctx, page = new_page(browser, "desktop")
    spoken_cues: list[str] = []

    def track_tts(route):
        try:
            body = json.loads(route.request.post_data or "{}")
            spoken_cues.append(body.get("text", ""))
        except Exception:
            pass
        route.continue_()

    page.route("**/api/tts", track_tts)
    page.goto(BASE + "/site/breathing-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'breathing'")
    page.wait_for_timeout(300)
    tap(page, card_btn(page, "Next"))
    wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'breath' && s.guide.run.phase === 'in'", 15)
    count_btn = page.locator("sutradhar-overlay .card button", has_text="Count aloud")
    on_default = count_btn.get_attribute("aria-pressed") == "true"
    page.wait_for_timeout(1200)
    has_cues = all(x in spoken_cues for x in ("Breathe in", "Hold", "Breathe out", "2", "3", "4"))
    tap(page, count_btn)
    page.wait_for_timeout(150)
    off_after = count_btn.get_attribute("aria-pressed") == "false"
    saved_off = '"countAloud":false' in page.evaluate("() => localStorage.getItem('sutradhar:v1:prefs') || ''")
    check("O-breathing/teacher", on_default and has_cues and off_after and saved_off,
          f"default_on={on_default}, cues={has_cues}, toggled_off={off_after}, saved={saved_off}")
    ctx.close()


def sleep_sounds_flow(browser) -> None:
    """O-sleep-sound & O-ambience/all-modes: defaults (sleep/breathing=rain, workout/reading=off), per-mode memory, 8 dB ducking."""
    ctx, page = new_page(browser, "desktop")
    # 1. Sleep-hi: defaults to Rain, localized Hindi buttons work, volume stepper works, Off stops cleanly
    page.goto(BASE + "/site/sleep-hi", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'sleep'")
    g0 = page.evaluate(STATE)["guide"]
    tap(page, page.locator("sutradhar-overlay .card .sleep-sound button[data-sound='waves']"))
    g1 = page.evaluate(STATE)["guide"]
    tap(page, page.locator("sutradhar-overlay .card .sleep-sound button[data-sound='bowl']"))
    g2 = page.evaluate(STATE)["guide"]
    tap(page, page.locator("sutradhar-overlay .card button[data-vol='up']"))
    g3 = page.evaluate(STATE)["guide"]
    tap(page, page.locator("sutradhar-overlay .card .sleep-sound button[data-sound='off']"))
    g4 = page.evaluate(STATE)["guide"]
    errs = [e for e in page._sd_errors if "favicon" not in e]  # type: ignore[attr-defined]
    check("O-sleep-sound",
          g0["sleepSound"] == "rain" and g1["sleepSound"] == "waves" and g2["sleepSound"] == "bowl"
          and g3["sleepSoundVol"] > g2["sleepSoundVol"] and g4["sleepSound"] == "off" and not errs,
          f"def={g0['sleepSound']}->waves->bowl vol {g2['sleepSoundVol']}->{g3['sleepSoundVol']} ->off, errs={errs[:2]}")

    # 2. Breathing defaults to Rain; Workout defaults to Off and remembers Waves independently
    page.goto(BASE + "/site/breathing-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'breathing'")
    b_sound = page.evaluate(STATE)["guide"]["sleepSound"]

    page.goto(BASE + "/site/workout-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'workout'")
    w_def = page.evaluate(STATE)["guide"]["sleepSound"]
    tap(page, page.locator("sutradhar-overlay .card .sleep-sound button[data-sound='waves']"))
    w_set = page.evaluate(STATE)["guide"]["sleepSound"]

    # 3. Reading defaults to Off; one tap in More turns on Rain, ducks 8 dB while speaking, unducks on pause
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading' && s.playing")
    r_def = page.evaluate(STATE)["ambienceByMode"]["reading"]
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    wait_state(page, "s.panel === 'menu'")
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Ambience"))
    page.wait_for_timeout(200)
    amb_speaking = page.evaluate(STATE)["ambience"]
    page.keyboard.press("Escape")
    tap(page, page.locator("sutradhar-overlay .controls .ib.primary"))
    wait_state(page, "!s.playing")
    amb_paused = page.evaluate(STATE)["ambience"]
    check("O-ambience/all-modes",
          b_sound == "rain" and w_def == "off" and w_set == "waves" and r_def == "off"
          and amb_speaking["active"] == "rain" and amb_speaking["duckDb"] == -8 and amb_speaking["maxBaseGain"] <= 0.2
          and amb_paused["active"] == "off",
          f"breath={b_sound}, work={w_def}->{w_set}, read={r_def}->{amb_speaking['active']} (duck={amb_speaking['duckDb']}dB, maxGain={amb_speaking['maxBaseGain']}), paused={amb_paused['active']}")
    ctx.close()


def bookmark_resume_flow(browser) -> None:
    """O-bookmark: Bookmark here in menu, reload prompts 'Continue from part K?' (Continue / From the start), Clear bookmark."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading'")
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='Next part']"))
    wait_state(page, "s.idx === 1")
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='Next part']"))
    wait_state(page, "s.idx === 2")
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Bookmark here"))
    page.wait_for_timeout(150)

    # Return to the same page -> asks "Continue from part 3?"
    page.reload(wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    card_txt = page.locator("sutradhar-overlay .card").text_content() or ""
    has_prompt = "Continue from part 3?" in card_txt and "From the start" in card_txt
    tap(page, card_btn(page, "Continue"))
    resumed = wait_state(page, "s.phase === 'reading' && s.idx === 2")

    # Clear bookmark from menu -> reload no longer asks
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Clear bookmark"))
    page.wait_for_timeout(150)
    page.reload(wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    after_txt = page.locator("sutradhar-overlay .card").text_content() or ""
    cleared = "Continue from part" not in after_txt
    check("O-bookmark", has_prompt and resumed and cleared,
          f"prompt={has_prompt}, resumed_part3={resumed}, cleared={cleared}")
    ctx.close()


def short_turn_flow(browser) -> None:
    """O-turning/short: short-1 confirms, reads, turns to short-2 automatically, reads to The End."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/short-1", wait_until="networkidle")
    tap(page, orb(page))
    asked = wait_state(page, "s.phase === 'asking'")
    confirm_txt = page.locator("sutradhar-overlay .card h2").text_content() or ""
    tap(page, card_btn(page, "Read it"))
    reading1 = wait_state(page, "s.phase === 'reading' && s.playing")
    turning = wait_state(page, "s.phase === 'turning'", timeout=40)
    try:
        page.wait_for_url("**/site/short-2", timeout=15000)
        moved = True
    except Exception:
        moved = False
    reading2 = moved and wait_state(page, "s.phase === 'reading' && s.playing", timeout=15)
    ended2 = reading2 and wait_state(page, "s.ended", timeout=40)
    check("O-turning/short", asked and "Alibag" in confirm_txt and reading1 and turning and moved and reading2 and ended2,
          f"asked={asked}, reading1={reading1}, turning={turning}, moved={moved}, reading2={reading2}, ended2={ended2}")
    ctx.close()


def clear_look_flow(browser) -> None:
    """O-clear: Clear look has no tint/blur on orb/pill, picks light/dark tone across ALL sample sites, meets WCAG AA 4.5:1."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    tap(page, page.locator("sutradhar-strip .look-switch button", has_text="Clear"))
    page.wait_for_timeout(150)
    bar_css = page.evaluate("""() => {
        const r = document.querySelector('sutradhar-overlay').shadowRoot;
        const bar = r.querySelector('.bar');
        const cs = getComputedStyle(bar);
        return { look: r.querySelector('.dock').dataset.look, bg: cs.backgroundColor, bf: cs.backdropFilter };
    }""")
    check("O-clear/style", bar_css["look"] == "clear" and bar_css["bg"] == "rgba(0, 0, 0, 0)" and bar_css["bf"] == "none",
          f"look={bar_css['look']}, bg={bar_css['bg']}, backdropFilter={bar_css['bf']}")

    dark_sites = {"workout-en", "sleep-hi"}
    wrong_tone = []
    for name in SITES:
        page.goto(BASE + f"/site/{name}", wait_until="networkidle")
        page.wait_for_timeout(150)
        tone = page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.dock').dataset.tone")
        want = "dark" if name in dark_sites else "light"
        if tone != want:
            wrong_tone.append(f"{name}:{tone}!={want}")
    check("O-clear/all-sites-tone", not wrong_tone, f"checked {len(SITES)} sites, mismatches={wrong_tone}")

    # Verify WCAG AA >= 4.5:1 on pill caption on both light (news-en) and dark (workout-en) sites
    ratios = {}
    for name in ("news-en", "workout-en"):
        page.goto(BASE + f"/site/{name}", wait_until="networkidle")
        tap(page, orb(page))
        wait_state(page, "s.phase === 'asking'")
        tap(page, card_btn(page, "Read it"))
        wait_state(page, "s.phase === 'reading'")
        page.wait_for_timeout(200)
        ratio = page.evaluate("""() => {
            const parse = (s) => { const m = /rgba?\\(([^)]+)\\)/.exec(s || ''); if (!m) return [0,0,0,0]; const p = m[1].split(',').map(Number); return [p[0],p[1],p[2], p.length>3?p[3]:1]; };
            const over = (fg, bg) => [fg[0]*fg[3]+bg[0]*(1-fg[3]), fg[1]*fg[3]+bg[1]*(1-fg[3]), fg[2]*fg[3]+bg[2]*(1-fg[3]), 1];
            const lum = (c) => { const ch = (v) => { v/=255; return v<=0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); }; return 0.2126*ch(c[0])+0.7152*ch(c[1])+0.0722*ch(c[2]); };
            const r = document.querySelector('sutradhar-overlay').shadowRoot;
            const cap = r.querySelector('.caption');
            const fg = parse(getComputedStyle(cap).color);
            const cbg = parse(getComputedStyle(cap).backgroundColor);
            const pbg = parse(getComputedStyle(document.body).backgroundColor);
            const effBg = over(cbg, pbg);
            const l1 = lum(fg), l2 = lum(effBg);
            return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
        }""")
        ratios[name] = round(ratio, 2)
    check("O-clear/contrast", all(v >= 4.5 for v in ratios.values()), f"WCAG contrast ratios: {ratios} (min 4.5)")
    ctx.close()


def presets_flow(browser) -> None:
    """O-presets: default is Off; Night sets 0.9x + veil + warm highlight; News reads headlines first and skips dates while keeping author."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading' && s.playing")
    s0 = page.evaluate(STATE)

    # Switch Preset -> Night
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    wait_state(page, "s.panel === 'menu'")
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Preset"))
    page.wait_for_timeout(150)
    sn = page.evaluate(STATE)
    night_ui = page.evaluate("() => ({ veil: !document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.veil').hidden, warm: document.documentElement.hasAttribute('data-sutradhar-warm') })")

    # Switch Preset -> News
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Preset"))
    page.wait_for_timeout(150)
    snews = page.evaluate(STATE)
    headlines_first = ("Volunteers turn a forgotten stepwell" in snews["firstSpeak"]
                       and "A garden that asks you to slow down" in snews["firstSpeak"]
                       and "What comes next" in snews["firstSpeak"])
    author_kept = "By Asha Kulkarni" in snews["allSpeak"]
    date_skipped = "11 December 2026" not in snews["allSpeak"]

    # Switch Preset -> Off
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Preset"))
    page.wait_for_timeout(150)
    soff = page.evaluate(STATE)
    off_ui = page.evaluate("() => ({ veil: !document.querySelector('sutradhar-overlay').shadowRoot.querySelector('.veil').hidden, warm: document.documentElement.hasAttribute('data-sutradhar-warm') })")

    check("O-presets",
          s0["preset"] == "off" and sn["preset"] == "night" and sn["rate"] == 0.9 and night_ui["veil"] and night_ui["warm"]
          and snews["preset"] == "news" and headlines_first and author_kept and date_skipped
          and soff["preset"] == "off" and soff["rate"] == 1 and not off_ui["veil"] and not off_ui["warm"],
          f"def={s0['preset']}, night=(rate={sn['rate']}, {night_ui}), news=(heads={headlines_first}, author={author_kept}, no_date={date_skipped}), off=({soff['rate']}, {off_ui})")
    ctx.close()


def lock_60s_flow(browser) -> None:
    """O-lock-read & O-lock-guide: 60 s with visibility hidden in reading, breathing, and workout in parallel."""
    # Tab 1: Reading (news-en, multi-part)
    ctx_r, page_r = new_page(browser, "phone")
    ctx_r.add_init_script(ONEVOICE_PROBE)
    page_r.goto(BASE + "/site/news-en", wait_until="networkidle")
    tap(page_r, orb(page_r))
    wait_state(page_r, "s.phase === 'asking'")
    tap(page_r, card_btn(page_r, "Read it"))
    wait_state(page_r, "s.phase === 'reading' && s.playing")
    start_idx = page_r.evaluate(STATE)["idx"]

    # Tab 2: Breathing (breathing-en)
    ctx_b, page_b = new_page(browser, "phone")
    ctx_b.add_init_script(ONEVOICE_PROBE)
    page_b.goto(BASE + "/site/breathing-en", wait_until="networkidle")
    tap(page_b, orb(page_b))
    wait_state(page_b, "s.phase === 'asking'")
    tap(page_b, page_b.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page_b, "s.guide && s.guide.kind === 'breathing'")
    wait_state(page_b, "s.guide && !s.guide.status.startsWith('Getting the voice ready')", 25)   # cues load before the first word
    # First-run lock guidance appears once and dismisses cleanly on breathing
    tip_vis = page_b.locator("sutradhar-overlay .card .lock-tip").is_visible()
    tip_txt = page_b.locator("sutradhar-overlay .card .lock-tip").text_content() or ""
    got_it_btn = page_b.locator("sutradhar-overlay .card .lock-tip button", has_text="Got it")
    got_it_btn.scroll_into_view_if_needed()
    tap(page_b, got_it_btn)
    page_b.wait_for_timeout(150)
    tip_gone = not page_b.locator("sutradhar-overlay .card .lock-tip").is_visible()
    tap(page_b, card_btn(page_b, "Next"))
    wait_state(page_b, "s.guide && s.guide.run && s.guide.run.type === 'breath'", 20)

    # Tab 3: Workout (workout-en) — also verify Screen-off help is reachable from More
    ctx_w, page_w = new_page(browser, "phone")
    ctx_w.add_init_script(ONEVOICE_PROBE)
    page_w.goto(BASE + "/site/workout-en", wait_until="networkidle")
    tap(page_w, orb(page_w))
    wait_state(page_w, "s.phase === 'asking'")
    tap(page_w, page_w.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page_w, "s.guide && s.guide.kind === 'workout'")
    tap(page_w, page_w.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    wait_state(page_w, "s.panel === 'menu'")
    tap(page_w, page_w.locator("sutradhar-overlay .menu .item", has_text="Screen-off help"))
    help_open = wait_state(page_w, "s.panel === 'help'")
    help_txt = page_w.locator("sutradhar-overlay .card").text_content() or ""
    tap(page_w, card_btn(page_w, "Got it"))
    wait_state(page_w, "s.panel === 'cook'")
    check("O-lock/help",
          tip_vis and "screen off" in tip_txt.lower() and tip_gone and help_open
          and "battery saving" in help_txt.lower() and "android app" in help_txt.lower()
          and "device voice stops" in help_txt.lower(),
          f"first_tip={tip_vis}, dismissed={tip_gone}, help_panel={help_open}")
    for _ in range(3):
        before = page_w.evaluate(STATE)["guide"]["i"]
        page_w.wait_for_timeout(300)
        tap(page_w, card_btn(page_w, "Next"))
        wait_state(page_w, f"s.guide && s.guide.i === {before + 1}", 5)
    wait_state(page_w, "s.guide && s.guide.run && s.guide.run.type === 'reps'", 20)

    # FIX_ROUND_3 A: every cue is loaded before the first count; then the network drops to Slow 3G and cues must stay on time
    ready_b = page_b.evaluate(STATE)
    ready_w = page_w.evaluate(STATE)
    check("O-cue-ready",
          ready_b["cuesReady"] >= 5 and ready_w["cuesReady"] >= 5 and ready_b["cuesFailed"] == 0 and ready_w["cuesFailed"] == 0,
          f"breathing ready={ready_b['cuesReady']} failed={ready_b['cuesFailed']}; workout ready={ready_w['cuesReady']} failed={ready_w['cuesFailed']}")
    slow3g = {"offline": False, "latency": 400, "downloadThroughput": 50000, "uploadThroughput": 50000}
    for pg in (page_b, page_w):
        cdp = pg.context.new_cdp_session(pg)
        cdp.send("Network.enable")
        cdp.send("Network.emulateNetworkConditions", slow3g)

    # Hide all three tabs simultaneously for 60 seconds
    hide_js = """() => {
        Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
        document.dispatchEvent(new Event('visibilitychange'));
    }"""
    for pg in (page_r, page_b, page_w):
        pg.evaluate(hide_js)

    time.sleep(60.5)

    # Verify reading across 60 s hidden
    sr = page_r.evaluate(STATE)
    ovr = page_r.evaluate("() => window.__sdOneVoice()")
    progressed = sr["idx"] > start_idx or sr["ended"]
    check("O-lock-read",
          progressed and ovr["maxActive"] <= 1 and ovr["elements"] <= 1 and ovr["plays"] >= 2,
          f"idx {start_idx}->{sr['idx']} (ended={sr['ended']}), plays={ovr['plays']}, maxActive={ovr['maxActive']}, elems={ovr['elements']}")

    # Verify breathing cues kept firing on Web Audio clock within 150 ms while hidden
    sb = page_b.evaluate(STATE)
    cb = sb["clock"]
    ovb = page_b.evaluate("() => window.__sdOneVoice()")
    hidden_b = [e for e in cb["recent"] if e.get("hidden")]
    check("O-lock-guide/breathing",
          cb["fired"] >= 4 and len(hidden_b) >= 2 and cb["maxDriftMs"] < 150 and ovb["maxActive"] <= 1,
          f"fired={cb['fired']}, hidden_recent={len(hidden_b)}, maxDriftMs={cb['maxDriftMs']}, bed={cb['bed']}, maxActive={ovb['maxActive']}")

    # Verify workout cues kept firing on Web Audio clock within 150 ms while hidden
    sw = page_w.evaluate(STATE)
    cw = sw["clock"]
    ovw = page_w.evaluate("() => window.__sdOneVoice()")
    hidden_w = [e for e in cw["recent"] if e.get("hidden")]
    check("O-lock-guide/workout",
          cw["fired"] >= 4 and len(hidden_w) >= 2 and cw["maxDriftMs"] < 150 and ovw["maxActive"] <= 1,
          f"fired={cw['fired']}, hidden_recent={len(hidden_w)}, maxDriftMs={cw['maxDriftMs']}, bed={cw['bed']}, maxActive={ovw['maxActive']}")

    # FIX_ROUND_3 A checks over the same 60 s (hidden, Slow 3G): no cue late by 40 ms or more, none missed, none cut,
    # and the guide's sound runs through a playing media element (what keeps phones playing with the screen off).
    for name, st in (("breathing", sb), ("workout", sw)):
        ck = st["clock"]
        check(f"O-cue-timing/{name}", ck["maxLateMs"] < 40 and ck["missed"] == 0 and ck["fired"] >= 4,
              f"scheduled on the audio clock; late={ck['late']} (max {ck['maxLateMs']} ms), missed={ck['missed']}, fired={ck['fired']}, device-voice cues={ck['deviceCues']}")
        check(f"O-cue-tail/{name}", ck["cut"] == 0,
              f"cues cut by another cue: {ck['cut']}; cues dropped to keep a 0.15 s gap: {ck['dropped']}")
        check(f"O-cue-bus/{name}", ck["onElement"] and ck["bed"],
              f"output on a playing media element={ck['onElement']}, -60 dB bed={ck['bed']}")

    for c in (ctx_r, ctx_b, ctx_w):
        c.close()


def counting_and_bell_flow(browser) -> None:
    """O-counting & O-bell-only: Ready..and go only on timed workout efforts, soft bell only (0 cheap tones), Sounds toggle, sleep silent."""
    # 1. Workout hold: Ready... and go + soft start bell + 0.8s min cue spacing + 0 cheap tones
    ctx, page = new_page(browser, "desktop")
    spoken_w: list[str] = []
    def track_w(route):
        try:
            spoken_w.append(json.loads(route.request.post_data or "{}").get("text", ""))
        except Exception:
            pass
        route.continue_()
    page.route("**/api/tts", track_w)
    page.goto(BASE + "/site/workout-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'workout'")
    tap(page, card_btn(page, "Next"))
    wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'hold'", 15)
    page.wait_for_timeout(1500)
    st_w = page.evaluate(STATE)
    has_ready_go = any("Ready… and go." in x for x in spoken_w)
    has_half = "Halfway." in spoken_w
    # Verify Sounds setting in More menu toggles and persists
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    wait_state(page, "s.panel === 'menu'")
    sounds_on0 = st_w["soundsOn"]
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Sounds"))
    page.wait_for_timeout(150)
    sounds_on1 = page.evaluate(STATE)["soundsOn"]
    saved_off = '"soundsOn":false' in page.evaluate("() => localStorage.getItem('sutradhar:v1:prefs') || ''")
    ctx.close()

    # 2. Breathing: NO "Ready... and go.", soft bell at round 1, 0 cheap tones
    ctx, page = new_page(browser, "desktop")
    spoken_b: list[str] = []
    def track_b(route):
        try:
            spoken_b.append(json.loads(route.request.post_data or "{}").get("text", ""))
        except Exception:
            pass
        route.continue_()
    page.route("**/api/tts", track_b)
    page.goto(BASE + "/site/breathing-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'breathing'")
    tap(page, card_btn(page, "Next"))
    wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'breath'", 15)
    page.wait_for_timeout(1800)
    cb = page.evaluate(STATE)["clock"]
    no_ready_b = not any("Ready" in x for x in spoken_b)
    ctx.close()

    # 3. Sleep: NO Ready..and go, ZERO bells, ZERO countdown cues while sleep timer runs
    ctx, page = new_page(browser, "desktop")
    spoken_s: list[str] = []
    def track_s(route):
        try:
            spoken_s.append(json.loads(route.request.post_data or "{}").get("text", ""))
        except Exception:
            pass
        route.continue_()
    page.route("**/api/tts", track_s)
    page.goto(BASE + "/site/sleep-hi", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'sleep' && s.guide.sleepEnd > 0")
    page.wait_for_timeout(1200)
    cs = page.evaluate(STATE)["clock"]
    no_ready_s = not any("तैयार… और शुरू" in x or "Ready" in x for x in spoken_s)
    ctx.close()

    check("O-counting",
          has_ready_go and has_half and st_w["clock"]["minCueSpacingSec"] == 0.8 and no_ready_b and no_ready_s and cs["bells"] == 0,
          f"workout_ready={has_ready_go}, half={has_half}, spacing={st_w['clock']['minCueSpacingSec']}, breath_no_ready={no_ready_b}, sleep_silent=(no_ready={no_ready_s}, bells={cs['bells']})")
    check("O-bell-only",
          st_w["clock"]["cheapTones"] == 0 and cb["cheapTones"] == 0 and cb["bells"] >= 1 and sounds_on0 and (not sounds_on1) and saved_off,
          f"cheapTones={st_w['clock']['cheapTones']}, breath_bells={cb['bells']}, sounds_toggle={sounds_on0}->{sounds_on1} (saved={saved_off})")


def cook_qa_and_timers_flow(browser) -> None:
    """O-cook/qa-and-timers: ingredients confirm, rule-based Q&A (how much, what's next, repeat, no-guess substitute), multi-pan timers."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/recipe-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Cook with me"))
    wait_state(page, "s.guide && s.guide.kind === 'cook'")
    # Wait for ingredients confirmation prompt
    confirmed = wait_state(page, "s.guide && s.guide.status && s.guide.status.includes('Have you got everything')", 15)

    def ask(q: str) -> str:
        inp = page.locator("sutradhar-overlay .card .cook-qa-input")
        inp.fill(q)
        tap(page, page.locator("sutradhar-overlay .card .cook-qa button[type='submit']"))
        page.wait_for_timeout(200)
        return page.evaluate(STATE)["guide"]["answer"]

    a_how = ask("how much poha?")
    a_sub = ask("what can I use instead of curry leaves?")
    a_next = ask("what's next?")
    # Advance to step 1 (30s rinse timer), ask "what did you say?", then cook-controlled multi-pan timers
    tap(page, page.locator("sutradhar-overlay .card .cook-grid button", has_text="Next"))
    wait_state(page, "s.guide && s.guide.i === 1", 15)
    start_step_timer(page)
    wait_state(page, "s.guide && s.guide.i === 1 && s.guide.timers && s.guide.timers.length >= 1", 15)
    a_rep = ask("what did you say?")
    a_set = ask("set a timer for 4 minutes")
    t_two = page.evaluate(STATE)["guide"]["timers"]
    a_pause = ask("pause the timer")
    t_paused = page.evaluate(STATE)["guide"]["timers"]
    a_add = ask("add a minute")
    a_left = ask("how long left?")
    ok = (
        confirmed
        and "2 cups thick poha" in a_how
        and a_sub == "The recipe doesn't say; I'd rather not guess."
        and "Rinse the poha" in a_next
        and "Rinse the poha" in a_rep
        and len(t_two) >= 2
        and any(x["total"] == 240 for x in t_two)
        and any(x["paused"] for x in t_paused)
        and "left" in a_left.lower()
    )
    check("O-cook/qa-and-timers", ok,
          f"ing_confirm={confirmed}, how={a_how[:32]!r}, sub={a_sub[:32]!r}, timers={len(t_two)}, paused={any(x['paused'] for x in t_paused)}, left={a_left[:42]!r}")
    ctx.close()


def guide_detail_flow(browser) -> None:
    """O-guide-detail: all guided cards fit at 390px and 1440px, zero overlaps, SVG rings centered on numbers, hi labels native."""
    for width, height, tag in ((390, 844, "390"), (1440, 900, "1440")):
        ctx = browser.new_context(viewport={"width": width, "height": height}, is_mobile=(width < 500), has_touch=(width < 500))
        ctx.add_init_script(FAKE_MIC % json.dumps("ok"))
        page = ctx.new_page()
        issues: list[str] = []
        for site, mode in (("workout-en", "hold"), ("breathing-en", "breath"), ("sleep-hi", "sleep"), ("recipe-en", "cook")):
            page.goto(BASE + f"/site/{site}", wait_until="networkidle")
            tap(page, orb(page))
            wait_state(page, "s.phase === 'asking'")
            tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
            wait_state(page, "s.phase === 'cook' && s.panel === 'cook'")
            if mode in ("hold", "breath", "cook"):
                tap(page, card_btn(page, "Next"))
                if mode == "hold":
                    wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'hold'", 15)
                elif mode == "breath":
                    wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'breath'", 15)
                elif mode == "cook":
                    start_step_timer(page)
                    page.locator("sutradhar-overlay .card .timer").wait_for(timeout=15000)
            page.wait_for_timeout(300)
            shot(page, f"guide-detail-{tag}-{site}")
            metrics = page.evaluate("""() => {
                const r = document.querySelector('sutradhar-overlay').shadowRoot;
                const card = r.querySelector('.card');
                const bar = r.querySelector('.bar');
                const cr = card.getBoundingClientRect();
                const br = bar.getBoundingClientRect();
                const overlap = !(cr.right <= br.left || br.right <= cr.left || cr.bottom <= br.top || br.bottom <= cr.top);
                const horiz = card.scrollWidth > card.clientWidth + 2;
                const off = cr.left < -1 || cr.right > innerWidth + 1 || cr.top < -1 || cr.bottom > innerHeight + 1;
                let ringErr = 0;
                const rw = card.querySelector('.ring-wrap');
                if (rw) {
                    const sr = rw.querySelector('.ring-svg').getBoundingClientRect();
                    const nr = rw.querySelector('.ring-center').getBoundingClientRect();
                    ringErr = Math.max(Math.abs((sr.left + sr.width/2) - (nr.left + nr.width/2)),
                                       Math.abs((sr.top + sr.height/2) - (nr.top + nr.height/2)));
                }
                const btns = [...card.querySelectorAll('button')].filter(b => b.offsetParent !== null).map(b => (b.textContent || '').trim());
                return { overlap, horiz, off, hasRing: !!rw, ringErr: Math.round(ringErr * 10) / 10, btns };
            }""")
            if metrics["overlap"] or metrics["horiz"] or metrics["off"]:
                issues.append(f"{site}:overlap={metrics['overlap']},horiz={metrics['horiz']},off={metrics['off']}")
            if mode in ("hold", "cook") and (not metrics["hasRing"] or metrics["ringErr"] > 3):
                issues.append(f"{site}:ring={metrics['hasRing']},err={metrics['ringErr']}")
            if mode == "sleep":
                # On sleep-hi, primary buttons should be Devanagari (not untranslated English words)
                bad_en = [b for b in metrics["btns"] if b and any(c.isascii() and c.isalpha() for c in b) and "Chrome" not in b and "Safari" not in b]
                if bad_en:
                    issues.append(f"sleep-hi-en-btns:{bad_en[:4]}")
        check(f"O-guide-detail/{tag}", not issues, "all 4 guides clean, rings aligned, native labels" if not issues else "; ".join(issues))
        ctx.close()


def own_pages_flow(browser) -> None:
    """O-pages (FIX_ROUND_3 B): our own pages look and behave like a product at 390, 1280 and 1440 px: a top bar with Home and
    four tabs (44 px targets, current page marked), real fills and borders (colour tokens resolve), text boxes with a border,
    icon, placeholder and count, a primary button that stays disabled until there is input, and no sideways scroll."""
    issues = []
    for width in (390, 1280, 1440):
        mobile = width < 600
        ctx = browser.new_context(viewport={"width": width, "height": 860}, is_mobile=mobile, has_touch=mobile)
        page = ctx.new_page()
        for path, current in (("/about", "home"), ("/read", "/read"), ("/help", "/help")):
            page.goto(BASE + path, wait_until="networkidle")
            m = page.evaluate("""(current) => {
                const nav = document.querySelector('.topnav');
                if (!nav) return { nav: false };
                const brand = nav.querySelector('.brand');
                const tabs = [...nav.querySelectorAll('.tab')];
                const small = [...tabs, brand].filter(a => a.getBoundingClientRect().height < 44).length;
                const cur = current === 'home' ? brand.getAttribute('aria-current') === 'page'
                    : tabs.some(t => t.getAttribute('href') === current && t.getAttribute('aria-current') === 'page');
                const off = tabs.filter(t => { const r = t.getBoundingClientRect(); return r.right > innerWidth + 1 || r.left < -1; }).length;
                const cs = (el) => getComputedStyle(el);
                const transparent = (c) => c === 'rgba(0, 0, 0, 0)' || c === 'transparent';
                const prim = document.querySelector('.btn-plain.primary');
                const field = document.querySelector('.field input, .field textarea');
                return {
                    nav: true, home: /Home/.test(brand.textContent), tabs: tabs.length, small, cur, off,
                    overflow: document.documentElement.scrollWidth > innerWidth + 1,
                    primFill: prim ? !transparent(cs(prim).backgroundColor) : null,
                    fieldBorder: field ? parseFloat(cs(field).borderTopWidth) >= 1 && !transparent(cs(field).borderTopColor) : null,
                    placeholder: field ? field.placeholder.length > 10 : null,
                    icon: field ? !!field.parentElement.querySelector('.ic') : null,
                };
            }""", current)
            tag = f"{path}@{width}"
            if not m.get("nav"):
                issues.append(f"{tag}: no top bar"); continue
            if not (m["home"] and m["tabs"] == 4 and m["cur"]): issues.append(f"{tag}: home={m['home']} tabs={m['tabs']} current={m['cur']}")
            if m["small"] or m["off"]: issues.append(f"{tag}: targets<44={m['small']} off-screen={m['off']}")
            if m["overflow"]: issues.append(f"{tag}: sideways scroll")
            if path != "/about" and not (m["primFill"] and m["fieldBorder"] and m["placeholder"] and m["icon"]):
                issues.append(f"{tag}: fill={m['primFill']} border={m['fieldBorder']} placeholder={m['placeholder']} icon={m['icon']}")
        # buttons wait for input; Android share target fills /read
        page.goto(BASE + "/read", wait_until="networkidle")
        page.evaluate("() => { try { localStorage.removeItem('sutradhar:v1:draft'); } catch (_) {} }")
        page.goto(BASE + "/read", wait_until="networkidle")
        before = page.evaluate("() => [document.getElementById('url-go').disabled, document.getElementById('text-go').disabled]")
        page.fill("#url", "example.com/story")
        page.fill("#text", "A short line to read.")
        after = page.evaluate("() => [document.getElementById('url-go').disabled, document.getElementById('text-go').disabled, document.getElementById('url-count').textContent]")
        if before != [True, True] or after[:2] != [False, False] or not after[2].startswith("17"):
            issues.append(f"/read@{width}: disabled-until-input before={before} after={after}")
        page.evaluate("() => { try { localStorage.removeItem('sutradhar:v1:draft'); } catch (_) {} }")
        page.goto(BASE + "/read?title=Shared&text=" + "Look%20at%20this%20one", wait_until="networkidle")
        shared = page.evaluate("() => document.getElementById('text').value")
        if shared != "Look at this one":
            issues.append(f"/read@{width}: share target text={shared!r}")
        page.goto(BASE + "/help", wait_until="networkidle")
        h0 = page.evaluate("() => document.getElementById('s-send').disabled")
        page.fill("#s-text", "Read PDFs too")
        h1 = page.evaluate("() => document.getElementById('s-send').disabled")
        if not (h0 and not h1):
            issues.append(f"/help@{width}: send disabled before={h0} after={not h1}")
        page.screenshot(path=str(OUT / f"pages-help-{width}.png"))
        ctx.close()
    check("O-pages", not issues, "top bar, tabs, fields and buttons right on /about, /read, /help at 390, 1280, 1440" if not issues else "; ".join(issues[:6]))


def voice_input_flow(browser) -> None:
    """O-voice-input (FIX_ROUND_3 C) with a scripted recognizer: Listening only after the mic opens, live words shown,
    a final "next" acts, an unknown phrase says what to say, no-speech restarts quietly, network and blocked errors say
    what happened, and a browser without recognition gets a plain note and the typed box."""
    ctx, page = new_page(browser, "desktop")
    ctx.add_init_script(VOICE_STUB)
    page.goto(BASE + "/site/news-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Read it"))
    wait_state(page, "s.phase === 'reading' && s.playing")
    tap(page, page.locator("sutradhar-overlay .controls button[aria-label='More options']"))
    wait_state(page, "s.panel === 'menu'")
    tap(page, page.locator("sutradhar-overlay .menu .item", has_text="Hands-free commands"))
    opened = wait_state(page, "s.listening && s.micState === 'listening'", 5)
    why = page.evaluate(STATE)["toast"] or ""
    idx0 = page.evaluate(STATE)["idx"]
    page.evaluate("() => window.__say('nex', false)")
    page.wait_for_timeout(80)
    live = page.locator("sutradhar-overlay .caption .sub").text_content() or ""
    page.evaluate("() => window.__say('next', true)")
    moved = wait_state(page, f"s.idx === {idx0 + 1}", 5)
    page.evaluate("() => window.__say('banana bread please', true)")
    page.wait_for_timeout(80)
    unknown = page.locator("sutradhar-overlay .caption .sub").text_content() or ""
    starts0 = page.evaluate("() => window.__rec.starts")
    page.evaluate("() => window.__err('no-speech')")
    page.wait_for_timeout(500)
    st = page.evaluate(STATE)
    restarted = page.evaluate("() => window.__rec.starts") > starts0 and st["listening"]
    page.evaluate("() => window.__err('network')")
    page.wait_for_timeout(200)
    st2 = page.evaluate(STATE)
    check("O-voice-input/result", opened and "keeps nothing" in why and "nex" in live and moved,
          f"opened={opened}, why_note={'keeps nothing' in why}, live={live!r}, next_moved={moved}")
    check("O-voice-input/unknown", "banana bread" in unknown and "Say next" in unknown, f"caption={unknown!r}")
    check("O-voice-input/no-speech", restarted, f"restarted={restarted}, listening={st['listening']}")
    check("O-voice-input/error", (not st2["listening"]) and "internet" in (st2["toast"] or ""), f"listening={st2['listening']}, toast={(st2['toast'] or '')[:70]!r}")
    ctx.close()
    # A browser with no speech recognition: no mic button, a plain note, and the typed box in cook-along.
    ctx, page = new_page(browser, "phone")
    ctx.add_init_script(NO_SPEECH_API)
    page.goto(BASE + "/site/recipe-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
    wait_state(page, "s.guide && s.guide.kind === 'cook'")
    page.wait_for_timeout(300)
    card = page.locator("sutradhar-overlay .card").text_content() or ""
    typed = page.locator("sutradhar-overlay .card .cook-qa-input").count() > 0
    mic_btn = page.locator("sutradhar-overlay .card button[aria-pressed]").count()
    check("O-voice-input/unsupported", "can't hear voice commands" in card and typed and mic_btn == 0,
          f"note={'can' in card}, typed_box={typed}, mic_buttons={mic_btn}")
    ctx.close()


def cook_with_me_flow(browser) -> None:
    """O-cook/with-me (FIX_ROUND_3 D): ingredients check first, suggestion chips answer from the recipe, a timed step waits
    until the cook starts it (tap or Space), Space moves to the next step, and the last step ends with a recap."""
    ctx, page = new_page(browser, "desktop")
    page.goto(BASE + "/site/recipe-en", wait_until="networkidle")
    tap(page, orb(page))
    wait_state(page, "s.phase === 'asking'")
    tap(page, card_btn(page, "Cook with me"))
    ing_first = wait_state(page, "s.guide && s.guide.i === 0 && s.guide.status.includes('Have you got everything')", 20)
    chips = page.locator("sutradhar-overlay .card .cook-chips .ask-chip")
    labels = [chips.nth(k).inner_text() for k in range(chips.count())]
    tap(page, chips.filter(has_text="How much").first)
    page.wait_for_timeout(200)
    how = page.evaluate(STATE)["guide"]["answer"]
    tap(page, chips.filter(has_text="instead of").first)
    page.wait_for_timeout(200)
    inst = page.evaluate(STATE)["guide"]["answer"]
    page.mouse.click(5, 400)                      # focus on the page, not a control
    page.keyboard.press("Space")                  # Space = next step
    wait_state(page, "s.guide && s.guide.i === 1", 10)
    btn = page.locator("sutradhar-overlay .card .start-timer")
    btn.wait_for(timeout=15000)
    waited = len(page.evaluate(STATE)["guide"]["timers"]) == 0      # no timer until the cook says so
    page.mouse.click(5, 400)
    page.keyboard.press("Space")                  # Space = start the waiting timer
    started = wait_state(page, "s.guide && s.guide.timers.length === 1", 5)
    n = page.evaluate("() => window.Sutradhar._state().guide") and page.evaluate("() => document.querySelector('sutradhar-overlay').shadowRoot.querySelectorAll('.card').length")
    total = 0
    for _ in range(20):                           # bounded: walk to the last step
        st = page.evaluate(STATE)["guide"]
        if "whole recipe" in (st["status"] or ""):
            break
        page.mouse.click(5, 400)
        page.keyboard.press("Space")
        page.wait_for_timeout(250)
        total += 1
    recap = page.evaluate(STATE)["guide"]["status"] or ""
    check("O-cook/with-me",
          ing_first and len(labels) >= 4 and how and "rather not guess" not in how and "rather not guess" in inst and waited and started
          and "whole recipe" in recap,
          f"ingredients_first={ing_first}, chips={labels}, how={how[:30]!r}, instead={inst[:28]!r}, waited={waited}, started={started}, recap={recap[:50]!r}")
    shot(page, "desktop-23-cook-with-me")
    ctx.close()


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", args=["--autoplay-policy=no-user-gesture-required"])
        for view in VIEWS:
            run(f"fit/{view}", sites_fit, browser, view)
            run(f"core/{view}", core_flow, browser, view)
            run(f"turning/{view}", turning_flow, browser, view)
            run(f"cook/{view}", cook_flow, browser, view, "ok")
            run(f"mic/{view}", cook_flow, browser, view, "blocked")
            run(f"guide/{view}", guided_flow, browser, view)
            run(f"problems/{view}", problem_flows, browser, view)
        run("onevoice", one_voice_flow, browser)
        run("lock", lock_and_outside_tap_flow, browser)
        run("lock-60s", lock_60s_flow, browser)
        run("voice", voice_order_flow, browser)
        run("menu", menu_controls_flow, browser)
        run("guide-sheet", guide_sheet_flow, browser)
        run("cook-qa-timers", cook_qa_and_timers_flow, browser)
        run("guide-detail", guide_detail_flow, browser)
        run("speed", speed_per_mode_flow, browser)
        run("summary-instant", instant_summary_flow, browser)
        run("read", read_page_flow, browser)
        run("pages", own_pages_flow, browser)
        run("voice-input", voice_input_flow, browser)
        run("cook-with-me", cook_with_me_flow, browser)
        run("workout-guide", workout_routines_flow, browser)
        run("breathing-teacher", breathing_teacher_flow, browser)
        run("counting-and-bell", counting_and_bell_flow, browser)
        run("sleep-sound", sleep_sounds_flow, browser)
        run("bookmark", bookmark_resume_flow, browser)
        run("short-turn", short_turn_flow, browser)
        run("clear-look", clear_look_flow, browser)
        run("presets", presets_flow, browser)
        run("keyboard", keyboard_and_motion, browser)
        run("liquid", liquid, browser)
        run("backdrops", backdrops, browser)
        browser.close()
    failed = [r for r in RESULTS if not r["ok"]]
    (OUT / "report.json").write_text(json.dumps({"base": BASE, "results": RESULTS, "screenshots": SHOTS}, indent=1), encoding="utf-8")
    lines = [f"# Overlay machine checks\n\nBase: {BASE}  \nResult: {len(RESULTS) - len(failed)} of {len(RESULTS)} passed\n",
             "| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {r['id']} | {'PASS' if r['ok'] else 'FAIL'} | {r['detail']} |" for r in RESULTS]
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n{len(RESULTS) - len(failed)} of {len(RESULTS)} checks passed; screenshots in {OUT}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
