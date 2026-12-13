#!/usr/bin/env python3
"""Sutradhar demo video pipeline: capture -> narrate -> assemble.

Usage:
    .venv/bin/python video/make_video.py capture [--force] [--scene NAME]
    .venv/bin/python video/make_video.py narrate [--force] [--draft-local-voice]
    .venv/bin/python video/make_video.py assemble
    .venv/bin/python video/make_video.py all [--force] [--draft-local-voice]

Notes:
  - Default `narrate` calls POST /api/tts for every line (0.3 s pause between calls)
    and fails loudly on any non-200 response.
  - `--draft-local-voice` still calls /api/tts first (so cached Gemini sample clips
    for news-en and article-hi are used verbatim), and falls back to local macOS `say`
    ONLY for lines where /api/tts returns 503 during the billing-access bottleneck.
    Re-run `narrate --force && assemble` once live Gemini TTS is funded.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VIDEO_DIR = ROOT / "video"
CLIPS_DIR = VIDEO_DIR / "clips"
AUDIO_DIR = VIDEO_DIR / "audio"
FONTS_DIR = VIDEO_DIR / "fonts"
STILLS_DIR = ROOT / "out" / "video-stills"
WORK_DIR = ROOT / "out" / "video-work"
OUTPUT_MP4 = ROOT / "submission" / "sutradhar-demo.mp4"
TOKENS_PATH = ROOT / "design" / "tokens.json"

BASE = "https://sutradhar-r4hz5pd4ra-el.a.run.app"
PHONE_VP = {"width": 390, "height": 844}
# Recorded at device pixels (2x) so the zoomed view stays sharp; the page layout is the same 390x844 phone.
RECORD_SIZE = {"width": 780, "height": 1688}  # Playwright may place the 390x844 page at 1x in the top-left; see content_box()

# Zoomed screen panel (13 Dec rework: "zoomed-in app usage, not a small phone frame").
# The phone screen is scaled 2.2x and shown through a tall window that pans to where the action is.
ZOOM_W, ZOOM_H = 858, 1856            # 390x844 css px * 2.2 (even numbers for x264)
PANEL_W, PANEL_H = 858, 1016          # window onto the zoomed screen (about 55% of the screen height)
PANEL_X, PANEL_Y = 982, 32            # right side of the 1920x1080 frame
PAN_TRAVEL = ZOOM_H - PANEL_H         # 840 px of vertical travel
# Per scene: (scene time s, view position 0 = top of screen, 1 = bottom). Moves ease between points over 0.8 s.
# Measured on the 13 Dec 18:00 cut: the ask card and guide sheets sit low, lit lines sit high once reading starts.
PAN_KEYS = {
    "news": [(0.0, 1.0), (5.6, 1.0), (6.4, 0.32), (10.8, 0.32), (11.6, 0.45)],
    "hindi": [(0.0, 1.0), (4.6, 1.0), (5.4, 0.30), (9.8, 0.30), (10.6, 0.42)],
    "recipe": [(0.0, 0.35), (1.0, 0.35), (1.8, 0.72)],
    "workout": [(0.0, 0.72)],
    "breathing": [(0.0, 0.40), (1.2, 0.40), (2.0, 0.84)],
}
STATE_EXPR = "window.Sutradhar ? window.Sutradhar._state() : null"

HIT_JS = """(el) => {
  const r = el.getBoundingClientRect();
  const x = r.left + r.width / 2, y = r.top + r.height / 2;
  const root = el.getRootNode();
  const hit = root.elementFromPoint ? root.elementFromPoint(x, y) : document.elementFromPoint(x, y);
  return { x, y, ok: !!hit && (hit === el || el.contains(hit)) };
}"""

# "looks" (three glass looks) was cut from the 13 Dec rework: design detail, not what the tool does. Its capture code stays.
LIVE_SCENES = ("news", "hindi", "recipe", "workout", "breathing")


def content_box(clip: Path) -> tuple[int, int, int, int]:
    """Find where the page sits inside a recorded clip (w, h, x, y).

    13 Dec: Playwright recorded the 390x844 page at 1x into the top-left of the 780x1688 frame and filled the rest with
    grey (128). We look at 3 frames and keep every row and column that is not almost all grey. Bounded and fail-safe:
    if the result is implausible, the whole frame is used and a warning is logged (never silent).
    """
    out = run_cmd(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                   "-of", "csv=p=0", str(clip)], desc=f"probe size {clip.name}").stdout.strip().split(",")
    W, H = int(out[0]), int(out[1])
    full = (W, H, 0, 0)
    cols_on = [False] * W
    rows_on = [False] * H
    for ts in (1.5, 3.0, 5.0):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{ts}", "-i", str(clip), "-frames:v", "1",
                            "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, timeout=60)
        buf = r.stdout
        if r.returncode != 0 or len(buf) != W * H:
            continue
        for y in range(0, H, 2):
            row = buf[y * W:(y + 1) * W]
            for x in range(0, W, 2):
                if abs(row[x] - 128) > 4:
                    cols_on[x] = True
                    rows_on[y] = True
    xs = [i for i, v in enumerate(cols_on) if v]
    ys = [i for i, v in enumerate(rows_on) if v]
    if not xs or not ys:
        log(f"  WARNING content_box {clip.name}: no content found, using full frame")
        return full
    x0, x1, y0, y1 = min(xs), max(xs) + 2, min(ys), max(ys) + 2
    w, h = min(W, x1 - x0), min(H, y1 - y0)
    if w < W * 0.3 or h < H * 0.3:
        log(f"  WARNING content_box {clip.name}: box {w}x{h} too small, using full frame")
        return full
    # Snap to the phone's aspect from the top-left corner when it is close (avoids trimming a pale page edge).
    aspect = PHONE_VP["height"] / PHONE_VP["width"]
    if x0 <= 4 and y0 <= 4:
        x0 = y0 = 0
        w = min(W, max(w, round(h / aspect)))
        h = min(H, round(w * aspect))
    # Compression blur can widen the box by a few pixels; snap to the exact phone size when it is that close.
    if x0 == 0 and y0 == 0 and abs(w - PHONE_VP["width"]) <= 16 and abs(h - PHONE_VP["height"]) <= 36:
        w, h = PHONE_VP["width"], PHONE_VP["height"]
    w -= w % 2
    h -= h % 2
    log(f"  content box {clip.name}: {w}x{h} at {x0},{y0} (frame {W}x{H})")
    return (w, h, x0, y0)


def phrase_starts(audio_p: Path, phrases: list[str]) -> list[float]:
    """Times (s, in the raw voice clip) where phrases 2..n begin: the end of the pause nearest each character-share
    estimate (silencedetect), else the estimate itself. Keeps on-screen beats in step with the voice."""
    a_dur = probe_duration(audio_p)
    total_chars = sum(len(x) for x in phrases)
    est, acc = [], 0
    for ph in phrases[:-1]:
        acc += len(ph)
        est.append(a_dur * acc / total_chars)
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(audio_p), "-af", "silencedetect=noise=-32dB:d=0.18",
                        "-f", "null", "-"], capture_output=True, text=True, timeout=60)
    ends = [float(m) for m in re.findall(r"silence_end:\s*([\d.]+)", r.stderr)]
    out, last = [], 0.0
    for e in est:
        near = [x for x in ends if abs(x - e) <= 1.2 and x > last + 0.4]
        t = min(near, key=lambda x: abs(x - e)) if near else e
        out.append(t)
        last = t
    log(f"  phrase starts {audio_p.name}: {', '.join(f'{t:.2f}' for t in out)} (estimates {', '.join(f'{t:.2f}' for t in est)})")
    return out


def pan_expr(sid: str) -> str:
    """ffmpeg crop y-expression (in zoomed px) that eases between PAN_KEYS points with smoothstep over 0.8 s."""
    keys = PAN_KEYS.get(sid) or [(0.0, 0.7)]
    for t, f in keys:
        if not (0.0 <= f <= 1.0) or t < 0:
            raise ValueError(f"bad pan key for {sid}: {(t, f)}")
    y = lambda f: f"{f * PAN_TRAVEL:.1f}"
    expr = y(keys[0][1])
    # Build from the first key forward: after each later key's start, blend from the previous value to the new one.
    for (t0, f0), (t1, f1) in zip(keys, keys[1:]):
        if f0 == f1:
            continue
        start = max(t0, t1 - 0.8)
        dur = max(0.2, t1 - start)
        s = f"clip((t-{start:.2f})/{dur:.2f}\\,0\\,1)"
        smooth = f"({s}*{s}*(3-2*{s}))"
        expr = f"if(lt(t\\,{start:.2f})\\,{expr}\\,{y(f0)}+({y(f1)}-{y(f0)})*{smooth})"
    return expr


def log(msg: str) -> None:
    print(f"[video] {msg}", flush=True)


def run_cmd(cmd: list[str], *, desc: str, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(f"{desc} failed (exit {proc.returncode}):\n{proc.stderr[-1200:]}")
    return proc


def probe_duration(path: Path) -> float:
    out = run_cmd(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        desc=f"ffprobe {path.name}",
    ).stdout.strip()
    if not out or out == "N/A":
        raise RuntimeError(f"Could not read duration for {path}")
    return float(out)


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


def fetch_sample_map(sample: str) -> dict:
    req = urllib.request.Request(
        f"{BASE}/api/map",
        data=json.dumps({"source": "sample", "sample": sample}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# STEP 1: CAPTURE (Playwright real Chrome phone recordings of live site)
# ---------------------------------------------------------------------------

def record_scene(browser, name: str, dest: Path) -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"sd-rec-{name}-"))
    try:
        ctx = browser.new_context(
            viewport=PHONE_VP,
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
            record_video_dir=str(tmp_dir),
            record_video_size=RECORD_SIZE,
        )
        ctx.add_init_script("""
          (() => {
            class FakeRec { constructor(){} start(){} abort(){} stop(){} }
            window.SpeechRecognition = FakeRec;
            window.webkitSpeechRecognition = FakeRec;
          })();
        """)
        page = ctx.new_page()
        video = page.video

        if name == "news":
            page.goto(f"{BASE}/site/news-en", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1600)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("news: timed out waiting for asking state")
            page.wait_for_timeout(2400)
            tap(page, page.locator("sutradhar-overlay .card button", has_text="Read it").first)
            if not wait_state(page, "s.phase === 'reading'", 20):
                raise RuntimeError("news: timed out waiting for reading state")
            page.wait_for_timeout(7500)

        elif name == "hindi":
            page.goto(f"{BASE}/site/article-hi", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1200)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("hindi: timed out waiting for asking state")
            page.wait_for_timeout(1800)
            tap(page, page.locator("sutradhar-overlay .card button").first)
            if not wait_state(page, "s.phase === 'reading'", 20):
                raise RuntimeError("hindi: timed out waiting for reading state")
            page.wait_for_timeout(6500)

        elif name == "recipe":
            page.goto(f"{BASE}/site/recipe-en", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1100)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("recipe: timed out waiting for asking state")
            page.wait_for_timeout(1400)
            tap(page, page.locator("sutradhar-overlay .card button", has_text="Cook with me").first)
            if not wait_state(page, "s.phase === 'cook'", 20):
                raise RuntimeError("recipe: timed out waiting for cook state")
            page.wait_for_timeout(1400)
            tap(page, page.locator("sutradhar-overlay .card .cook-grid button", has_text="Next").first)
            start_btn = page.locator("sutradhar-overlay .card .start-timer")   # Cook with me: the cook starts the timer
            start_btn.wait_for(timeout=15000)
            page.wait_for_timeout(900)
            tap(page, start_btn)
            page.locator("sutradhar-overlay .card .timer").wait_for(timeout=15000)
            page.wait_for_timeout(5500)

        elif name == "workout":
            page.goto(f"{BASE}/site/workout-en", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1000)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("workout: timed out waiting for asking state")
            page.wait_for_timeout(1000)
            tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
            if not wait_state(page, "s.guide && s.guide.kind === 'workout'", 20):
                raise RuntimeError("workout: timed out waiting for workout guide")
            for _ in range(3):
                before = page.evaluate(STATE_EXPR)["guide"]["i"]
                page.wait_for_timeout(350)
                tap(page, page.locator("sutradhar-overlay .card button", has_text="Next").first)
                wait_state(page, f"s.guide && s.guide.i === {before + 1}", 8)
            if not wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'reps' && s.guide.run.n >= 2", 35):
                raise RuntimeError("workout: timed out waiting for rep counter")
            page.wait_for_timeout(2000)
            tap(page, page.locator("sutradhar-overlay .card button", has_text="Slower").first)
            page.wait_for_timeout(1500)
            plus_btn = page.locator("sutradhar-overlay .card button", has_text="+").first
            if plus_btn.count() > 0:
                tap(page, plus_btn)
            page.wait_for_timeout(3200)

        elif name == "breathing":
            page.goto(f"{BASE}/site/breathing-en", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1000)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("breathing: timed out waiting for asking state")
            page.wait_for_timeout(1100)
            tap(page, page.locator("sutradhar-overlay .card .guide-btn"))
            if not wait_state(page, "s.guide && s.guide.kind === 'breathing'", 20):
                raise RuntimeError("breathing: timed out waiting for breathing guide")
            page.wait_for_timeout(700)
            tap(page, page.locator("sutradhar-overlay .card button", has_text="Next").first)
            if not wait_state(page, "s.guide && s.guide.run && s.guide.run.type === 'breath'", 20):
                raise RuntimeError("breathing: timed out waiting for breath phase")
            page.wait_for_timeout(7000)

        elif name == "looks":
            page.goto(f"{BASE}/site/news-en", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1200)
            tap(page, page.locator("sutradhar-overlay .orb-btn"))
            if not wait_state(page, "s.phase === 'asking'", 20):
                raise RuntimeError("looks: timed out waiting for asking state")
            page.wait_for_timeout(1400)
            tap(page, page.locator("sutradhar-strip .look-switch button", has_text="Liquid"))
            page.wait_for_timeout(2400)
            clear_btn = page.locator("sutradhar-strip .look-switch button", has_text="Clear")
            if clear_btn.count() > 0:
                tap(page, clear_btn)
                page.wait_for_timeout(2400)
            tap(page, page.locator("sutradhar-strip .look-switch button", has_text="Minimal"))
            page.wait_for_timeout(1400)

        else:
            raise ValueError(f"Unknown scene: {name}")

        ctx.close()
        src = Path(video.path())
        shutil.move(str(src), str(dest))
        dur = probe_duration(dest)
        log(f"  captured {dest.name} ({dur:.1f} s)")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def step_capture(force: bool = False, only_scene: str | None = None) -> None:
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    targets = [only_scene] if only_scene else list(LIVE_SCENES)
    for t in targets:
        if t not in LIVE_SCENES:
            raise ValueError(f"Unknown scene {t!r}. Valid scenes: {', '.join(LIVE_SCENES)}")
    todo = [s for s in targets if force or not (CLIPS_DIR / f"{s}.webm").is_file()]
    if not todo:
        log("All requested clips already cached (use --force to re-capture).")
        return

    log(f"Capturing live phone clips from {BASE}: {', '.join(todo)}")
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        for scene in todo:
            record_scene(browser, scene, CLIPS_DIR / f"{scene}.webm")
        browser.close()


# ---------------------------------------------------------------------------
# STEP 2: NARRATE (POST /api/tts cached by hash of text+lang)
# ---------------------------------------------------------------------------

def build_scene_plan() -> list[dict]:
    """Build the ordered scene plan, pulling verbatim first-part texts from live /api/map."""
    news_map = fetch_sample_map("news-en")
    hi_map = fetch_sample_map("article-hi")
    news_line = news_map["blocks"][0]["speak"]
    hi_line = hi_map["blocks"][0]["speak"]

    # Narration ("speak") is unchanged from the 13 Dec 18:00 cut, so `narrate` reuses every stored clip (no new voice units).
    # On-screen words were rewritten for the 13 Dec rework: shorter, plainer, one idea per scene.
    scenes = [
        {
            "id": "opening",
            "kind": "opening",
            "kicker": "",
            "title": "",
            "sub": "",
            "lang": "en",
            "speak": "Some of us can't read a screen easily. Tired eyes at night, flour on your hands, or a crowded train in your own language. I'm Sutradhar. I read the page for you.",
            "caption": "",
            "min_dur": 13.5,
        },
        {
            "id": "news",
            "kind": "phone",
            "clip": "news.webm",
            "kicker": "Shanta, 68 · the news at night",
            "title": "Tap the orb. It asks first.",
            "sub": "Then it reads the page itself, one lit line at a time. Menus, ads and comments are skipped.",
            "lang": "en",
            "sample_prime": "news-en",
            "speak": news_line,
            "caption": "Now reading the article's own words, aloud.",
            "trim_start": 0.3,
            "voice_delay": 5.6,   # voice starts when the page starts reading in the clip
            "min_dur": 15.0,
        },
        {
            "id": "hindi",
            "kind": "phone",
            "clip": "hindi.webm",
            "kicker": "Priya, 27 · a crowded train",
            "title": "हिन्दी, मराठी, English.",
            "sub": "Her language, read in its own voice. Not English turned into Hindi.",
            "lang": "hi",
            "sample_prime": "article-hi",
            "speak": hi_line,
            "caption": "हिन्दी लेख, अपनी आवाज़ में।",
            "trim_start": 0.3,
            "voice_delay": 4.6,
            "min_dur": 13.0,
        },
        {
            "id": "recipe",
            "kind": "phone",
            "clip": "recipe.webm",
            "kicker": "Rahul, 34 · flour on his hands",
            "title": "Say “next”. It waits for you.",
            "sub": "One step at a time. Timers start when you say so. Checks come from the recipe's own words.",
            "lang": "en",
            "speak": "Hands busy? Say next, wait or repeat. I keep time, and tell you what to check, in the recipe's own words.",
            "caption": "“Hands busy? Say next, wait or repeat.”",
            "trim_start": 6.0,    # from the first step; the step timer appears about 13 s in
            "voice_delay": 0.6,
            "min_dur": 16.0,
        },
        {
            "id": "workout",
            "kind": "phone",
            "clip": "workout.webm",
            "kicker": "Same page, mid-workout",
            "title": "It counts the reps for you.",
            "sub": "Tempo comes from the page. Too fast? Say “slower”. It remembers your pace.",
            "lang": "en",
            "speak": "Working out? I pace every rep from the page. Too fast? Say slower, or widen the gap between reps. I remember your pace.",
            "caption": "“Too fast? Say slower.”",
            "trim_start": 22.0,   # rep counter starts about 4.5 s after this point (13 Dec capture)
            "voice_delay": 3.5,
            "min_dur": 15.5,
        },
        {
            "id": "breathing",
            "kind": "phone",
            "clip": "breathing.webm",
            "kicker": "Late at night",
            "title": "Breathe with it. Then sleep.",
            "sub": "A counted 4-7-8 rhythm, a softer voice, and a sleep timer that fades out.",
            "lang": "en",
            "speak": "Breathing and sleep get a calmer voice, a breathing orb, and a sleep timer that fades out.",
            "caption": "“A calmer voice, a breathing orb, a sleep timer.”",
            "trim_start": 9.0,    # breathing counts start about 6 s after this point
            "voice_delay": 5.0,
            "min_dur": 14.0,
        },
    ]

    ext_clip = CLIPS_DIR / "extension.webm"
    if ext_clip.is_file():
        scenes.append(
            {
                "id": "extension",
                "kind": "phone",
                "clip": "extension.webm",
                "kicker": "07 · CHROME EXTENSION",
                "title": "The same orb on any desktop site.",
                "sub": "Private pages like WhatsApp Web read only your selection, on-device.",
                "lang": "en",
                "speak": "In Chrome, the same orb sits on any page. On private pages like WhatsApp Web, it reads only what you select, with your own device's voice.",
                "caption": "In Chrome, the same orb sits on any site — WhatsApp Web stays private on-device.",
                "trim_start": 0.0,
                "min_dur": 11.0,
            }
        )

    scenes.append(
        {
            "id": "endcard",
            "kind": "endcard",
            "kicker": "BUILT WITH GOOGLE GEMINI",
            "title": "Sutradhar",
            "sub": "People write for readers. Sutradhar brings the readers back.",
            "lang": "en",
            "speak": "Gemini finds what matters. I read the page's own words. Try me at the link below.",
            "caption": "",
            "min_dur": 12.0,
        }
    )
    return scenes


def audio_hash(text: str, lang: str) -> str:
    return hashlib.sha256(f"{lang}|{text}".encode("utf-8")).hexdigest()[:16]


def synthesize_local_draft(text: str, lang: str, out_mp3: Path) -> None:
    """Draft-only fallback using macOS `say` when live /api/tts returns 503."""
    voice = "Lekha" if lang == "hi" else "Rishi"
    rate = "168" if lang == "hi" else "174"
    tmp_aiff = out_mp3.with_suffix(".aiff")
    try:
        run_cmd(["say", "-v", voice, "-r", rate, "-o", str(tmp_aiff), text], desc=f"say ({voice})")
        run_cmd(
            ["ffmpeg", "-y", "-i", str(tmp_aiff), "-ar", "44100", "-ac", "1", "-b:a", "128k", str(out_mp3)],
            desc=f"encode {out_mp3.name}",
        )
    finally:
        tmp_aiff.unlink(missing_ok=True)


def step_narrate(force: bool = False, draft_local_voice: bool = False, silent_on_cap: bool = False) -> list[dict]:
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    scenes = build_scene_plan()
    manifest_path = AUDIO_DIR / "manifest.json"
    manifest: dict[str, dict] = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}

    primed: set[str] = set()
    for sc in scenes:
        text = sc["speak"].strip()
        lang = sc["lang"]
        if len(text) > 3000:
            raise ValueError(f"Scene {sc['id']} narration exceeds 3,000 chars ({len(text)})")
        key = audio_hash(text, lang)
        mp3 = AUDIO_DIR / f"{sc['id']}-{key}.mp3"
        sc["audio_path"] = str(mp3)

        if mp3.is_file() and mp3.stat().st_size > 1000 and not force:
            # The file name carries the hash of this exact text and language, so an existing file is this line's audio,
            # even if an earlier run stopped before writing the manifest. Reusing it costs no voice allowance.
            entry = manifest.get(key) or {"scene": sc["id"], "lang": lang, "file": mp3.name, "source": "api/tts (earlier run)"}
            manifest[key] = entry
            sc["voice_source"] = entry["source"]
            manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
            log(f"  cached {sc['id']}: {mp3.name} ({sc['voice_source']})")
            continue

        sample_prime = sc.get("sample_prime")
        attempts = 3 if sample_prime else 1
        last_err = None
        got_api = False
        for attempt in range(attempts):
            if sample_prime:
                fetch_sample_map(sample_prime)
            req = urllib.request.Request(
                f"{BASE}/api/tts",
                data=json.dumps({"text": text, "lang": lang}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f"/api/tts returned HTTP {resp.status} for scene {sc['id']}")
                    data = resp.read()
                    model = resp.headers.get("X-Sutradhar-Model", "gemini")
                    cache_st = resp.headers.get("X-Sutradhar-Cache", "?")
                    mp3.write_bytes(data)
                    src_label = f"api/tts:{model} (cache={cache_st})"
                    manifest[key] = {"scene": sc["id"], "lang": lang, "file": mp3.name, "source": src_label}
                    sc["voice_source"] = src_label
                    log(f"  OK {sc['id']}: {len(data)} B via {src_label}")
                    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")  # saved per scene
                    got_api = True
                    break
            except urllib.error.HTTPError as e:
                last_err = (e.code, e.read().decode("utf-8", errors="replace")[:300])
                if attempt + 1 < attempts:
                    time.sleep(0.35)
                    continue
        if not got_api:
            code, body = last_err or (500, "unknown")
            if silent_on_cap and code == 429:
                # Today's free voice allowance is used up: this scene keeps its on-screen words and music, no voice.
                secs = max(2.5, len(text) / 14.0)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                                "-t", f"{secs:.2f}", "-c:a", "libmp3lame", "-q:a", "9", str(mp3)], check=True)
                src_label = "silent (daily voice allowance used up)"
                manifest[key] = {"scene": sc["id"], "lang": lang, "file": mp3.name, "source": src_label}
                sc["voice_source"] = src_label
                manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
                log(f"  SILENT {sc['id']}: {secs:.1f} s (daily voice allowance used up)")
                continue
            if draft_local_voice and code == 503:
                synthesize_local_draft(text, lang, mp3)
                src_label = "draft-local-voice (macOS say; /api/tts returned 503)"
                manifest[key] = {"scene": sc["id"], "lang": lang, "file": mp3.name, "source": src_label}
                sc["voice_source"] = src_label
                log(f"  DRAFT-FALLBACK {sc['id']}: {mp3.name} (live /api/tts returned 503)")
            else:
                raise RuntimeError(
                    f"narrate stopped: POST {BASE}/api/tts returned HTTP {code} for scene '{sc['id']}' ({lang}). "
                    f"Body: {body}\n"
                    f"(If Gemini billing is not yet active and you want a local draft cut, pass --draft-local-voice.)"
                )
        time.sleep(0.3)

    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return scenes


# ---------------------------------------------------------------------------
# STEP 3: ASSEMBLE (Playwright HD plates + ffmpeg compositing + ambient bed)
# ---------------------------------------------------------------------------

def b64_font(name: str) -> str:
    p = FONTS_DIR / name
    if not p.is_file():
        raise FileNotFoundError(f"Missing font {p}")
    return f"data:font/ttf;base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"


def render_plates(scenes: list[dict], plates_dir: Path) -> None:
    """Render 1920x1080 plates (13 Dec rework): editorial type (Fraunces + Noto Sans), one accent, no badges or glows.

    Phone scenes: text on the left, a zoomed window onto the real screen recording on the right (PANEL_* constants);
    panel-mask.png rounds the window's corners and draws its edge over the video.
    """
    plates_dir.mkdir(parents=True, exist_ok=True)
    tokens = json.loads(TOKENS_PATH.read_text(encoding="utf-8"))
    c = tokens["global"]["color"]
    paper, ink, ink2, mute, rule = c["paper-50"], c["ink-950"], c["ink-700"], c["ink-500"], c["ink-100"]
    accent, accent_lt = c["amber-600"], c["amber-400"]

    f_reg = b64_font("NotoSans-Regular.ttf")
    f_semi = b64_font("NotoSans-SemiBold.ttf")
    f_dreg = b64_font("NotoSansDevanagari-Regular.ttf")
    f_dsemi = b64_font("NotoSansDevanagari-SemiBold.ttf")
    f_serif = b64_font("Fraunces-VF.ttf")
    f_serif_i = b64_font("Fraunces-Italic-VF.ttf")

    base_css = f"""
    @font-face {{ font-family:'Noto Sans'; font-weight:400; src:url('{f_reg}') format('truetype'); }}
    @font-face {{ font-family:'Noto Sans'; font-weight:600; src:url('{f_semi}') format('truetype'); }}
    @font-face {{ font-family:'Noto Sans Devanagari'; font-weight:400; src:url('{f_dreg}') format('truetype'); }}
    @font-face {{ font-family:'Noto Sans Devanagari'; font-weight:600; src:url('{f_dsemi}') format('truetype'); }}
    @font-face {{ font-family:'Fraunces'; font-weight:100 900; font-style:normal; src:url('{f_serif}') format('truetype'); }}
    @font-face {{ font-family:'Fraunces'; font-weight:100 900; font-style:italic; src:url('{f_serif_i}') format('truetype'); }}
    * {{ box-sizing:border-box; margin:0; padding:0; }}
    html, body {{ width:1920px; height:1080px; overflow:hidden;
      font-family:'Noto Sans','Noto Sans Devanagari',sans-serif; color:{ink}; }}
    .serif {{ font-family:'Fraunces','Noto Sans Devanagari',serif; font-variation-settings:'SOFT' 50, 'WONK' 0;
      font-optical-sizing:auto; letter-spacing:-0.015em; }}
    .orb {{ border-radius:50%; background:radial-gradient(circle at 35% 30%,#3A404B,#121418 70%);
      border:2px solid rgba(242,181,68,0.85); display:flex; align-items:center; justify-content:center; }}
    .orb i {{ display:block; border-radius:50%; background:{accent_lt}; }}
    .sub {{ position:absolute; left:0; right:0; bottom:64px; text-align:center; }}
    .sub span {{ display:inline-block; background:rgba(11,13,16,0.78); color:#fff; font-size:30px; line-height:1.4;
      padding:10px 26px; border-radius:10px; }}
    """

    def subtitle(text: str) -> str:
        return f'<div class="sub"><span>{html.escape(text)}</span></div>' if text else ""

    def shot(page, doc: str, out: Path) -> None:
        page.set_content(doc, wait_until="load")
        page.evaluate("() => document.fonts.ready")
        page.screenshot(path=str(out))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)

        # Opening: four beats, each timed to one spoken phrase; the subtitle is the spoken words.
        opening_beats = [
            ("opening-0.png", True, "", "Someone wrote this<br>for you.",
             "Not everyone can read it off a screen.", "Some of us can't read a screen easily."),
            ("opening-1.png", False, "Shanta, 68 &nbsp;·&nbsp; Rahul, 34", "Tired eyes.<br>Busy hands.",
             "The news at night. A recipe with flour on his fingers.", "Tired eyes at night, flour on your hands,"),
            ("opening-2.png", False, "Priya, 27", "Her own language,<br>on a crowded train.",
             "हिन्दी &nbsp;·&nbsp; मराठी &nbsp;·&nbsp; English", "or a crowded train in your own language."),
            ("opening-3.png", True, "", "Sutradhar",
             "The storyteller for any web page.", "I'm Sutradhar. I read the page for you."),
        ]
        for fname, dark, kicker, headline, line, spoken in opening_beats:
            bg, fg, sc = (ink, "#FFFFFF", c["ink-300"]) if dark else (paper, ink, mute)
            orb = ('<div class="orb" style="width:96px;height:96px;margin:0 auto 40px auto;"><i style="width:26px;height:26px;"></i></div>'
                   if fname == "opening-3.png" else "")
            kick = (f'<div style="font-size:26px;color:{accent if not dark else accent_lt};margin-bottom:28px;">{kicker}</div>'
                    if kicker else "")
            doc = f"""<!doctype html><html><head><meta charset="utf-8"><style>{base_css}
            body {{ background:{bg}; display:flex; align-items:center; justify-content:center; }}
            </style></head><body>
              <div style="text-align:center;max-width:1500px;margin-top:-60px;">
                {orb}{kick}
                <div class="serif" style="font-size:{124 if fname == 'opening-3.png' else 104}px;font-weight:420;line-height:1.06;color:{fg};margin-bottom:30px;">{headline}</div>
                <div style="font-size:34px;line-height:1.45;color:{sc};">{line}</div>
              </div>
              {subtitle(spoken)}
            </body></html>"""
            shot(page, doc, plates_dir / fname)

        # Phone scenes: words left, zoomed live screen right.
        for sc in scenes:
            if sc["kind"] != "phone":
                continue
            doc = f"""<!doctype html><html><head><meta charset="utf-8"><style>{base_css}
            body {{ background:{paper}; position:relative; }}
            </style></head><body>
              <div style="position:absolute;left:96px;top:72px;display:flex;align-items:center;gap:14px;">
                <div class="orb" style="width:36px;height:36px;"><i style="width:10px;height:10px;"></i></div>
                <span class="serif" style="font-size:30px;font-weight:500;color:{ink};">Sutradhar</span>
              </div>
              <div style="position:absolute;left:96px;top:290px;width:800px;">
                <div style="font-size:26px;color:{accent};margin-bottom:22px;">{html.escape(sc['kicker'])}</div>
                <div class="serif" style="font-size:80px;font-weight:440;line-height:1.06;color:{ink};margin-bottom:34px;">{html.escape(sc['title'])}</div>
                <div style="font-size:31px;line-height:1.5;color:{ink2};max-width:760px;">{html.escape(sc['sub'])}</div>
              </div>
              <div style="position:absolute;left:96px;bottom:150px;width:800px;border-top:1.5px solid {rule};padding-top:26px;">
                <div class="serif" style="font-style:italic;font-size:36px;font-weight:400;line-height:1.35;color:{ink};">{html.escape(sc['caption'])}</div>
              </div>
              <div style="position:absolute;left:96px;bottom:72px;font-size:21px;color:{mute};">Real screen recording &nbsp;·&nbsp; live link, sample page</div>
              <div style="position:absolute;left:1218px;top:66px;width:392px;height:816px;border-radius:42px;background:#0B0D10;
                          box-shadow:0 30px 64px rgba(11,13,16,0.22),0 6px 18px rgba(11,13,16,0.12);"></div>
            </body></html>"""
            shot(page, doc, plates_dir / f"plate-{sc['id']}.png")

        # End card: what it is for, where to try it, what's next (honestly labelled).
        doc = f"""<!doctype html><html><head><meta charset="utf-8"><style>{base_css}
        body {{ background:{ink}; color:#fff; position:relative; }}
        .row {{ display:flex; gap:28px; font-size:31px; line-height:1.4; margin-bottom:20px; }}
        .row b {{ width:250px; flex:none; font-weight:400; color:{c['ink-300']}; }}
        </style></head><body>
          <div style="position:absolute;left:150px;top:150px;width:1620px;">
            <div style="display:flex;align-items:center;gap:22px;margin-bottom:34px;">
              <div class="orb" style="width:70px;height:70px;"><i style="width:18px;height:18px;"></i></div>
              <span class="serif" style="font-size:84px;font-weight:440;">Sutradhar</span>
            </div>
            <div class="serif" style="font-size:58px;font-weight:380;line-height:1.18;margin-bottom:70px;max-width:1500px;">
              People write for readers.<br><span style="color:{accent_lt};">Sutradhar brings the readers back.</span></div>
            <div class="row"><b>Try it, no install</b><span>sutradhar-r4hz5pd4ra-el.a.run.app</span></div>
            <div class="row"><b>Code</b><span>github.com/ryuksays/sutradhar</span></div>
            <div class="row"><b>Next</b><span>PDFs and research papers, read aloud for students <span style="color:{c['ink-300']};">(roadmap, not built yet)</span></span></div>
          </div>
          <div style="position:absolute;left:150px;bottom:80px;font-size:22px;color:{c['ink-300']};">
            Built with Google Gemini &nbsp;·&nbsp; Voice today: Google Chirp 3 HD &nbsp;·&nbsp; Team RyuksOne, Mohanish Ingole</div>
        </body></html>"""
        shot(page, doc, plates_dir / "plate-endcard.png")

        # Phone bezel mask: rounded screen corners over the video (video sits at 1232,80, 364x788).
        mask_doc = """<!doctype html><html><head><meta charset="utf-8"><style>
        html,body{margin:0;padding:0;width:392px;height:816px;background:transparent;overflow:hidden;}
        </style></head><body>
          <svg width="392" height="816" viewBox="0 0 392 816" xmlns="http://www.w3.org/2000/svg">
            <defs><mask id="cut"><rect width="392" height="816" fill="white"/>
              <rect x="14" y="14" width="364" height="788" rx="30" ry="30" fill="black"/></mask></defs>
            <rect width="392" height="816" rx="42" ry="42" fill="#0B0D10" mask="url(#cut)"/>
            <rect x="1" y="1" width="390" height="814" rx="41" ry="41" fill="none" stroke="rgba(255,255,255,0.22)" stroke-width="2"/>
          </svg>
        </body></html>"""
        mask_page = browser.new_page(viewport={"width": 392, "height": 816}, device_scale_factor=1)
        mask_page.set_content(mask_doc, wait_until="load")
        mask_page.screenshot(path=str(plates_dir / "bezel-mask.png"), omit_background=True)
        mask_page.close()

        browser.close()


def render_ambient_pad(total_dur: float, out_wav: Path) -> None:
    """Synthesize a calm original ambient chord pad (C-G-D-E soft harmonics), 20 dB below voice."""
    # Pure synthesized warm sine-pad chord with slow breathing LFO, heavily low-passed, zero copyrighted audio
    expr = (
        "0.12*(sin(2*PI*130.81*t) + 0.7*sin(2*PI*196.00*t) + 0.55*sin(2*PI*293.66*t) + "
        "0.40*sin(2*PI*329.63*t) + 0.25*sin(2*PI*392.00*t)) * (0.78 + 0.22*sin(2*PI*0.11*t))"
    )
    fade_out_start = max(0.0, total_dur - 3.5)
    run_cmd(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", f"aevalsrc={expr}:s=44100:d={total_dur:.2f}",
            "-af", f"lowpass=f=520,highpass=f=70,afade=t=in:st=0:d=2.2,afade=t=out:st={fade_out_start:.2f}:d=3.5,volume=-22dB",
            "-ac", "2", "-ar", "44100",
            str(out_wav),
        ],
        desc="synthesize calm ambient pad",
    )


def step_assemble(scenes: list[dict] | None = None) -> None:
    if scenes is None:
        scenes = build_scene_plan()
        manifest_path = AUDIO_DIR / "manifest.json"
        if not manifest_path.is_file():
            raise RuntimeError("Missing video/audio/manifest.json. Run `narrate` first.")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for sc in scenes:
            key = audio_hash(sc["speak"].strip(), sc["lang"])
            mp3 = AUDIO_DIR / f"{sc['id']}-{key}.mp3"
            if not mp3.is_file():
                raise FileNotFoundError(f"Missing audio file {mp3}. Run `narrate` first.")
            sc["audio_path"] = str(mp3)
            sc["voice_source"] = manifest.get(key, {}).get("source", "unknown")

    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    plates_dir = WORK_DIR / "plates"
    segs_dir = WORK_DIR / "segs"
    segs_dir.mkdir(parents=True, exist_ok=True)

    log("Rendering HD title, phone-frame, and caption plates via Chromium (Noto Sans + Devanagari)...")
    render_plates(scenes, plates_dir)

    segment_files: list[Path] = []
    segment_durs: list[float] = []
    scene_starts: list[tuple[str, float]] = []
    t_cursor = 0.0

    for sc in scenes:
        sid = sc["id"]
        audio_p = Path(sc["audio_path"])
        a_dur = probe_duration(audio_p)
        # Keep tight natural pacing: voice + 1.0 s breathing room, bounded cleanly
        v_delay = float(sc.get("voice_delay", 0.35))
        if not (0.0 <= v_delay <= 10.0):
            raise ValueError(f"voice_delay out of range for {sid}: {v_delay}")
        dur = max(sc.get("min_dur", 8.0), v_delay + a_dur + 1.0)
        # Cap news/hindi sample audio cleanly if longer than 16 s (never cut mid-word if <=15s)

        # Normalize voice audio segment to steady -16 LUFS, padded to `dur` with 0.35 s lead-in silence
        norm_wav = segs_dir / f"{sid}-voice.wav"
        run_cmd(
            [
                "ffmpeg", "-y",
                "-i", str(audio_p),
                "-af", f"adelay=delays={int(v_delay * 1000)}:all=1,loudnorm=I=-16:TP=-2.0:LRA=9,apad=whole_dur={dur:.3f},atrim=0:{dur:.3f},afade=t=out:st={max(0,dur-0.25):.3f}:d=0.25",
                "-ar", "44100", "-ac", "2",
                str(norm_wav),
            ],
            desc=f"normalize voice {sid}",
        )

        seg_mp4 = segs_dir / f"{sid}.mp4"
        if sc["kind"] == "opening":
            # 4 beats, each switching just before its phrase is spoken (pauses found in the voice clip)
            opening_phrases = ["Some of us can't read a screen easily.", "Tired eyes at night, flour on your hands,",
                               "or a crowded train in your own language.", "I'm Sutradhar. I read the page for you."]
            starts = phrase_starts(audio_p, opening_phrases)
            b_dur = dur
            o0 = str(plates_dir / "opening-0.png")
            o1 = str(plates_dir / "opening-1.png")
            o2 = str(plates_dir / "opening-2.png")
            o3 = str(plates_dir / "opening-3.png")
            d1, d2, d3 = (max(0.5, v_delay + t - 0.35) for t in starts)
            d2 = max(d2, d1 + 0.6)
            d3 = max(d3, d2 + 0.6)
            fc = (
                f"[0:v]fps=30,format=yuv420p[v0];"
                f"[1:v]fps=30,format=yuv420p[v1];"
                f"[2:v]fps=30,format=yuv420p[v2];"
                f"[3:v]fps=30,format=yuv420p[v3];"
                f"[v0][v1]xfade=transition=fade:duration=0.45:offset={d1:.3f}[x1];"
                f"[x1][v2]xfade=transition=fade:duration=0.45:offset={d2:.3f}[x2];"
                f"[x2][v3]xfade=transition=fade:duration=0.45:offset={d3:.3f},trim=0:{dur:.3f},setpts=PTS-STARTPTS[vout]"
            )
            run_cmd(
                [
                    "ffmpeg", "-y",
                    "-loop", "1", "-t", f"{b_dur:.3f}", "-i", o0,
                    "-loop", "1", "-t", f"{b_dur:.3f}", "-i", o1,
                    "-loop", "1", "-t", f"{b_dur:.3f}", "-i", o2,
                    "-loop", "1", "-t", f"{b_dur:.3f}", "-i", o3,
                    "-i", str(norm_wav),
                    "-filter_complex", fc,
                    "-map", "[vout]", "-map", "4:a",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-r", "30",
                    "-t", f"{dur:.3f}",
                    str(seg_mp4),
                ],
                desc="render opening segment",
            )

        elif sc["kind"] == "phone":
            clip_p = CLIPS_DIR / sc["clip"]
            if not clip_p.is_file():
                raise FileNotFoundError(f"Missing clip {clip_p}. Run `capture` first.")
            c_dur = probe_duration(clip_p)
            trim_s = min(sc.get("trim_start", 0.0), max(0.0, c_dur - 2.0))
            avail = max(1.0, c_dur - trim_s)
            # Gentle speed adjustment if needed so the entire interaction plays smoothly inside `dur`
            pts_factor = max(dur / avail, 0.8) if avail > dur else 1.0   # at most 1.25x, so on-screen pace stays real
            pad_extra = max(0.0, dur - avail) + 0.5
            plate_p = plates_dir / f"plate-{sid}.png"
            bezel_p = plates_dir / "bezel-mask.png"
            cw, ch, cx, cy = content_box(clip_p)
            fc = (
                f"[1:v]crop={cw}:{ch}:{cx}:{cy},trim=start={trim_s:.3f},setpts=(PTS-STARTPTS)*{pts_factor:.4f},"
                f"fps=30,scale=364:788:flags=lanczos,"
                f"tpad=stop_mode=clone:stop_duration={pad_extra:.3f},"
                f"trim=0:{dur:.3f},setpts=PTS-STARTPTS[ph];"
                f"[0:v]fps=30,format=rgba[bg];"
                f"[bg][ph]overlay=1232:80:shortest=1[mid];"
                f"[mid][3:v]overlay=1218:66:shortest=1,format=yuv420p[vout]"
            )
            run_cmd(
                [
                    "ffmpeg", "-y",
                    "-loop", "1", "-t", f"{dur:.3f}", "-i", str(plate_p),
                    "-i", str(clip_p),
                    "-i", str(norm_wav),
                    "-loop", "1", "-t", f"{dur:.3f}", "-i", str(bezel_p),
                    "-filter_complex", fc,
                    "-map", "[vout]", "-map", "2:a",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-r", "30",
                    "-t", f"{dur:.3f}",
                    str(seg_mp4),
                ],
                desc=f"render phone segment {sid}",
            )

        elif sc["kind"] == "endcard":
            plate_p = plates_dir / "plate-endcard.png"
            run_cmd(
                [
                    "ffmpeg", "-y",
                    "-loop", "1", "-t", f"{dur:.3f}", "-i", str(plate_p),
                    "-i", str(norm_wav),
                    "-vf", f"fps=30,fade=t=out:st={max(0,dur-0.9):.3f}:d=0.9,format=yuv420p",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-r", "30",
                    "-t", f"{dur:.3f}",
                    str(seg_mp4),
                ],
                desc="render endcard segment",
            )

        scene_starts.append((sid, t_cursor))
        segment_files.append(seg_mp4)
        segment_durs.append(dur)
        t_cursor += dur
        log(f"  segment {sid:10s}: {dur:.2f} s (audio {a_dur:.2f} s)")

    # Join all segments with smooth 0.35 s video crossfades + clean audio concat
    xfade_d = 0.35
    inputs: list[str] = []
    for f in segment_files:
        inputs.extend(["-i", str(f)])

    v_filters = []
    a_filters = []
    cur_v = "[0:v]"
    cur_a = "[0:a]"
    offset = 0.0
    for idx in range(1, len(segment_files)):
        offset += segment_durs[idx - 1] - xfade_d
        out_v = f"[vx{idx}]"
        out_a = f"[ax{idx}]"
        v_filters.append(f"{cur_v}[{idx}:v]xfade=transition=fade:duration={xfade_d:.2f}:offset={offset:.3f}{out_v}")
        cur_v = out_v

    total_dur = sum(segment_durs) - xfade_d * (len(segment_files) - 1)
    log(f"Total assembled duration target: {total_dur:.2f} s ({int(total_dur)//60}:{int(total_dur)%60:02d})")

    # Audio: each scene's voice placed at the exact time its picture starts (same offsets as the video fades),
    # so the voice cannot drift from the frames (13 Dec: crossfaded audio ran ~2.6 s short of the video).
    n = len(segment_files)
    a_in: list[str] = []
    for f in segment_files:
        a_in.extend(["-i", str(segs_dir / f"{f.stem}-voice.wav")])
    starts_ms, t0 = [], 0.0
    for i in range(n):
        starts_ms.append(int(round(t0 * 1000)))
        t0 += segment_durs[i] - xfade_d
    for i in range(n):
        a_filters.append(f"[{n + i}:a]adelay=delays={starts_ms[i]}:all=1[d{i}]")
    a_filters.append("".join(f"[d{i}]" for i in range(n)) + f"amix=inputs={n}:duration=longest:normalize=0,"
                     f"atrim=0:{total_dur:.3f}[aout]")
    cur_a = "[aout]"

    voice_master = WORK_DIR / "master_no_music.mp4"
    run_cmd(
        [
            "ffmpeg", "-y",
            *inputs, *a_in,
            "-filter_complex", ";".join(v_filters + a_filters),
            "-map", cur_v, "-map", cur_a,
            "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-r", "30",
            str(voice_master),
        ],
        desc="crossfade join segments",
    )

    # Synthesize original calm ambient pad (-22 dB, ~20 dB below -16 LUFS voice) & mix
    pad_wav = WORK_DIR / "ambient_pad.wav"
    render_ambient_pad(total_dur, pad_wav)

    OUTPUT_MP4.parent.mkdir(parents=True, exist_ok=True)
    run_cmd(
        [
            "ffmpeg", "-y",
            "-i", str(voice_master),
            "-i", str(pad_wav),
            "-filter_complex", "[0:a][1:a]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.92[aout]",
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(OUTPUT_MP4),
        ],
        desc="mix ambient pad and write final MP4",
    )

    final_dur = probe_duration(OUTPUT_MP4)
    size_mb = OUTPUT_MP4.stat().st_size / (1024 * 1024)
    log(f"Wrote {OUTPUT_MP4} ({final_dur:.1f} s, {size_mb:.2f} MB)")

    if size_mb >= 50.0:
        raise RuntimeError(f"Output video exceeds 50 MB limit ({size_mb:.2f} MB)")
    if not (88.0 <= final_dur <= 122.0):
        raise RuntimeError(f"Output duration {final_dur:.1f} s outside 1:30–2:00 window")

    # Audio clipping verification via volumedetect
    vd = run_cmd(
        ["ffmpeg", "-i", str(OUTPUT_MP4), "-af", "volumedetect", "-f", "null", "-"],
        desc="volumedetect check",
    ).stderr
    m_max = re.search(r"max_volume:\s*([-\d.]+)\s*dB", vd)
    m_mean = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", vd)
    max_db = float(m_max.group(1)) if m_max else 0.0
    mean_db = float(m_mean.group(1)) if m_mean else -99.0
    log(f"Audio check: mean={mean_db:.1f} dB, max={max_db:.1f} dB (clipping={max_db >= -0.1})")
    if max_db >= -0.1:
        raise RuntimeError(f"Audio peaks too close to clipping: max_volume={max_db} dB")

    # Extract 6 verification stills (start, scene changes, Hindi Devanagari, end card)
    STILLS_DIR.mkdir(parents=True, exist_ok=True)
    check_points = [
        ("01-start", 2.0),
        ("02-news", scene_starts[1][1] + 5.5),
        ("03-hindi", scene_starts[2][1] + 4.5),
        ("04-recipe", scene_starts[3][1] + 5.0),
        ("05-workout", scene_starts[4][1] + 5.0),
        ("06-endcard", max(0.0, final_dur - 3.5)),
    ]
    for label, ts in check_points:
        ts_clamped = min(max(0.0, ts), max(0.0, final_dur - 0.5))
        out_png = STILLS_DIR / f"{label}.png"
        run_cmd(
            ["ffmpeg", "-y", "-ss", f"{ts_clamped:.2f}", "-i", str(OUTPUT_MP4), "-frames:v", "1", str(out_png)],
            desc=f"extract still {label}",
        )
    log(f"Saved {len(check_points)} verification stills in {STILLS_DIR}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Sutradhar demo video pipeline")
    ap.add_argument("step", choices=("capture", "narrate", "assemble", "all"), help="Pipeline step to run")
    ap.add_argument("--force", action="store_true", help="Re-capture clips or re-fetch audio even if cached")
    ap.add_argument("--scene", default=None, help="For capture: capture only one named scene")
    ap.add_argument("--draft-local-voice", action="store_true",
                    help="Draft mode: try /api/tts first, fall back to macOS `say` ONLY on HTTP 503")
    ap.add_argument("--silent-on-cap", action="store_true",
                    help="If today's voice allowance is used up (HTTP 429), give that scene music and on-screen words only")
    args = ap.parse_args()

    if args.step == "capture":
        step_capture(force=args.force, only_scene=args.scene)
    elif args.step == "narrate":
        step_narrate(force=args.force, draft_local_voice=args.draft_local_voice, silent_on_cap=args.silent_on_cap)
    elif args.step == "assemble":
        step_assemble()
    elif args.step == "all":
        step_capture(force=args.force, only_scene=args.scene)
        scenes = step_narrate(force=args.force, draft_local_voice=args.draft_local_voice, silent_on_cap=args.silent_on_cap)
        step_assemble(scenes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
