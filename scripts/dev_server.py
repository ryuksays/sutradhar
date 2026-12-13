#!/usr/bin/env python3
"""Run Sutradhar locally with a stand-in for Gemini, for building and browser checks.

    python3 scripts/dev_server.py [port]      # default 8765

Pages are understood in basic mode (no AI), summaries are labelled dev stubs, and the "voice"
is silence whose length follows the text (DEV_CPS characters a second, default 40), so reading,
highlighting and page turning can be tested end to end without any key or network.
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("SUTRADHAR_BACKEND", "fake")

import dataclasses  # noqa: E402

import uvicorn  # noqa: E402

from app.config import load_settings  # noqa: E402
from app.gemini import GeminiError  # noqa: E402
from app.main import create_app  # noqa: E402
from app.store import Budget  # noqa: E402

CPS = float(os.environ.get("DEV_CPS", "40"))


class DevGemini:
    async def page_map(self, model, prompt, timeout_s):
        raise GeminiError("dev server: basic mode", retryable=False)

    async def ask_json(self, model, system, prompt, schema, timeout_s):
        if "summary" in schema.get("properties", {}):
            body = prompt.split("CONTENT:", 1)[-1].split()
            return {"summary": "Dev summary, not Gemini: " + " ".join(body[:55]) + "."}
        raise GeminiError("dev server: no focus model", retryable=False)

    async def speak(self, model, text, voice, style, timeout_s):
        seconds = max(0.6, len(text) / CPS)
        return struct.pack("<h", 0) * int(24_000 * seconds), "audio/L16;codec=pcm;rate=24000"


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    # Local checks make many requests from one address: lift the per-address and daily limits here only.
    settings = dataclasses.replace(load_settings(), ip_map_per_10min=100_000, ip_tts_per_10min=100_000,
                                   daily_map_cap=100_000, daily_tts_cap=100_000)
    dev_budget = Budget({"map": 100_000, "tts": 100_000, "suggest": 100_000, "tts_chars_500": 100_000}, "")
    uvicorn.run(create_app(settings, gemini=DevGemini(), budget=dev_budget), host="127.0.0.1", port=port, log_level="warning")
