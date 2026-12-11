#!/usr/bin/env python3
"""Narrator QA: does each candidate voice sound like a top-class human narrator?

For every candidate (voice + style) and every language (en, hi, mr):
  1. speak a real passage from our sample pages with Gemini TTS (same code the server uses)
  2. Gemini (a different model) listens: transcript, naturalness, pronunciation, pacing, issues,
     and whether the style instruction was read aloud by mistake
  3. objective check: the transcript is compared character by character with the source text
Hard gates: fidelity >= 0.85 and no instruction read aloud. The best passing candidate per
language wins. Writes out/qa/report.md, report.json and best_<lang>.mp3 to listen to.

Bounded: at most 3 x len(candidates) clips, each call has a timeout, failures are recorded
in the report (never silent), and the script never crashes the pipeline.
Needs Google credentials (CI provides them) and GOOGLE_CLOUD_PROJECT.
"""
from __future__ import annotations

import asyncio
import dataclasses
import difflib
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("SUTRADHAR_BACKEND", "vertex")

from app import pagemap  # noqa: E402
from app.audio import encode_for_browser  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.gemini import GenAIGemini  # noqa: E402
from app.segmenter import segment_html  # noqa: E402

OUT = ROOT / "out" / "qa"
LANG_SAMPLE = {"en": "news-en", "hi": "article-hi", "mr": "article-mr"}
LANG_NAME = {"en": "English (Indian listener)", "hi": "Hindi", "mr": "Marathi"}
RATER_SCHEMA = {
    "type": "object",
    "properties": {
        "transcript": {"type": "string"},
        "spoke_instructions": {"type": "boolean"},
        "naturalness": {"type": "number"},
        "pronunciation": {"type": "number"},
        "pacing": {"type": "number"},
        "issues": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["transcript", "spoke_instructions", "naturalness", "pronunciation", "pacing", "issues"],
}


def passage(lang: str, max_chars: int) -> str:
    name = LANG_SAMPLE[lang]
    url = f"https://{pagemap.SAMPLE_HOST}/samples/{name}.html"
    parts = segment_html((ROOT / "samples" / f"{name}.html").read_text(encoding="utf-8"), url)
    sel = pagemap.heuristic_selection(parts, url)
    by_id = {s.id: s for s in parts.segments}
    text = ""
    for sid in sel.content_ids:
        seg = by_id[sid]
        if not text and (seg.tag.startswith("h") or len(seg.text) < 60):
            continue  # start on a real paragraph: titles and bylines are too short to judge
        if len(text) + len(seg.text) > max_chars and text:
            break
        text = f"{text}\n\n{seg.text}".strip()
    return text


def norm(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


def fidelity(transcript: str, source: str) -> float:
    return round(difflib.SequenceMatcher(None, norm(transcript), norm(source)).ratio(), 3)


async def rate(client, types, model: str, mp3: bytes, lang: str, source: str) -> dict:
    prompt = (f"You are a strict audiobook casting director and a native {LANG_NAME[lang]} speaker. "
              "Listen to this narration. The narrator was asked to read exactly this text:\n<<<\n"
              f"{source}\n>>>\nReturn: transcript = exactly what you hear, word for word; "
              "spoke_instructions = true if the narrator said anything that is not part of that text "
              "(for example an instruction about how to read); naturalness 0-10 = would a listener believe "
              "a skilled human narrator recorded this; pronunciation 0-10 = correct native pronunciation of "
              "every word; pacing 0-10 = natural pauses at commas, sentences and paragraphs, neither rushed "
              "nor dragging; issues = short, specific problems naming the word or moment. Be strict: 10 means "
              "a top professional narrator.")
    cfg = types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json",
                                      response_json_schema=RATER_SCHEMA, max_output_tokens=4096)
    resp = await asyncio.wait_for(client.aio.models.generate_content(
        model=model, contents=[types.Part.from_bytes(data=mp3, mime_type="audio/mpeg"), prompt], config=cfg),
        timeout=90)
    data = json.loads(resp.text or "{}")
    for k in ("naturalness", "pronunciation", "pacing"):
        data[k] = max(0.0, min(10.0, float(data.get(k) or 0)))
    return data


async def main() -> int:
    cfg = json.loads((ROOT / "evals" / "voice_qa.json").read_text(encoding="utf-8"))
    settings = dataclasses.replace(load_settings(), tts_timeout_s=90)
    gem = GenAIGemini(settings)
    from google.genai import types

    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    best: dict[str, tuple[float, dict, bytes]] = {}
    for lang in ("en", "hi", "mr"):
        source = passage(lang, int(cfg.get("max_chars", 520)))
        for cand in cfg["candidates"][:6]:
            row = {"lang": lang, "cand": cand["name"], "voice": cand["voice"], "style": bool(cand["style"])}
            t0 = time.time()
            try:
                raw, mime = await gem.speak(cfg["tts_model"], source, cand["voice"], cand["style"], 90)
                mp3, _ = encode_for_browser(raw, mime)
                row["tts_s"] = round(time.time() - t0, 1)
                r = await rate(gem._client, types, cfg["rater_model"], mp3, lang, source)
                row.update({k: r[k] for k in ("naturalness", "pronunciation", "pacing", "spoke_instructions")})
                row["fidelity"] = fidelity(r.get("transcript", ""), source)
                row["issues"] = [str(i)[:160] for i in (r.get("issues") or [])][:5]
                row["pass"] = row["fidelity"] >= 0.85 and not row["spoke_instructions"]
                row["score"] = round(3.5 * row["fidelity"] + 0.25 * row["naturalness"]
                                     + 0.25 * row["pronunciation"] + 0.15 * row["pacing"], 2)
                if row["pass"] and row["score"] > best.get(lang, (-1, {}, b""))[0]:
                    best[lang] = (row["score"], row, mp3)
            except Exception as exc:  # noqa: BLE001 - recorded in the report, never silent
                row.update({"pass": False, "score": 0, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False))

    lines = [f"# Narrator QA, run {cfg['run_id']}", "",
             "Score = 3.5*fidelity + 0.25*naturalness + 0.25*pronunciation + 0.15*pacing (max 10). "
             "Must pass: fidelity >= 0.85 and no instructions read aloud.", "",
             "lang | cand | voice | style | pass | score | fid | nat | pron | pace | tts s | issues / error",
             "--- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | ---"]
    for r in rows:
        lines.append(" | ".join(str(x) for x in (
            r["lang"], r["cand"], r["voice"], "yes" if r["style"] else "no", "PASS" if r["pass"] else "FAIL",
            r.get("score", 0), r.get("fidelity", "-"), r.get("naturalness", "-"), r.get("pronunciation", "-"),
            r.get("pacing", "-"), r.get("tts_s", "-"), "; ".join(r.get("issues", [])) or r.get("error", ""))))
    lines += ["", "## Winners"]
    for lang in ("en", "hi", "mr"):
        if lang in best:
            _, row, mp3 = best[lang]
            (OUT / f"best_{lang}.mp3").write_bytes(mp3)
            lines.append(f"- {lang}: candidate {row['cand']} ({row['voice']}, style {'on' if row['style'] else 'off'}) score {row['score']}")
        else:
            lines.append(f"- {lang}: NO candidate passed")
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUT / "report.json").write_text(json.dumps({"run_id": cfg["run_id"], "rows": rows}, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except Exception as exc:  # noqa: BLE001
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "report.md").write_text(f"# Narrator QA could not run\n\n{type(exc).__name__}: {exc}\n", encoding="utf-8")
        print(f"VOICE QA FAILED TO RUN: {exc}")
        sys.exit(0)
