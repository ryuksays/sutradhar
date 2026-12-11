import dataclasses
import json
import os
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["SUTRADHAR_BACKEND"] = "fake"

from app.config import load_settings  # noqa: E402
from app.gemini import GeminiError  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
GOLD = json.loads((ROOT / "evals" / "gold_samples.json").read_text(encoding="utf-8"))


class FakeGemini:
    """Stands in for Gemini. behaviour: 'oracle' | 'fail' | 'junk' | 'fail_first'."""

    def __init__(self, behaviour="oracle", language="en"):
        self.behaviour = behaviour
        self.language = language
        self.map_calls = []
        self.tts_calls = []

    async def page_map(self, model, prompt, timeout_s):
        self.map_calls.append(model)
        if self.behaviour == "fail" or (self.behaviour == "fail_first" and len(self.map_calls) == 1):
            raise GeminiError("simulated outage", retryable=True)
        if self.behaviour == "junk":
            return {"content_ids": ["s9999", "x1"], "next_link_id": "l9999", "next_confidence": 0.9,
                    "language": "klingon", "topic": "", "summary": "", "page_kind": "other"}
        # 'oracle': pick segments whose zone is '-' and that are long or headings (a good model's answer)
        ids, next_id, prev_kept, in_end = [], "", False, False
        for line in prompt.splitlines():
            if line.startswith("s") and " [" in line:
                sid, meta = line.split(" [", 1)
                tag, zone, links, length = meta.split("]", 1)[0].split("|")
                n = int(length.split("=")[1])
                text = line.split("] ", 1)[1] if "] " in line else ""
                if tag in ("h2", "h3"):
                    in_end = text.startswith(("References", "See also"))
                clean = zone == "-" and float(links.split("=")[1]) < 0.3 and not in_end
                if clean and (n >= 50 or tag in ("h1", "h2") or prev_kept):
                    ids.append(sid)
                    prev_kept = True
                else:
                    prev_kept = False
            if line.startswith("l") and "|rel=next]" in line:
                next_id = line.split(" ", 1)[0]
            if line.startswith("l") and '"Next ›"' in line and not next_id:
                next_id = line.split(" ", 1)[0]
        return {"content_ids": ids, "next_link_id": next_id, "next_confidence": 0.9 if next_id else 0.0,
                "language": self.language, "topic": "a test topic", "summary": "A test summary.",
                "page_kind": "article", "sections": [], "steps": [], "materials_ids": []}

    async def ask_json(self, model, system, prompt, schema, timeout_s):
        self.map_calls.append(model)
        if self.behaviour == "fail":
            raise GeminiError("simulated outage", retryable=True)
        props = schema.get("properties", {})
        if "summary" in props:
            return {"summary": "This is a short test summary of the page content."}
        req = prompt.splitlines()[0].split(":", 1)[1].lower()
        words = [w for w in req.split() if len(w) > 3]
        ids = [ln.split(" ", 1)[0] for ln in prompt.splitlines()[2:] if any(w in ln.lower() for w in words)]
        return {"ids": ids, "found": bool(ids), "note": "only what you asked"}

    async def speak(self, model, text, voice, style, timeout_s):
        self.tts_calls.append((model, text, voice))
        if self.behaviour == "fail":
            raise GeminiError("simulated outage", retryable=True)
        pcm = struct.pack("<h", 0) * 12_000  # 0.5 s of silence at 24 kHz
        return pcm, "audio/L16;codec=pcm;rate=24000"


@pytest.fixture
def settings():
    return dataclasses.replace(load_settings(), daily_map_cap=50, daily_tts_cap=50)


@pytest.fixture
def make_client(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app

    def _make(gemini=None, **overrides):
        s = dataclasses.replace(settings, **overrides)
        g = gemini or FakeGemini()
        app = create_app(s, gemini=g)
        return TestClient(app), g

    return _make
