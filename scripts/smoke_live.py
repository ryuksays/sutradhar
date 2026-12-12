#!/usr/bin/env python3
"""Live check of a deployed Sutradhar server against REAL Gemini. Standard library only,
so it runs in Cloud Shell with nothing to install.

    python3 scripts/smoke_live.py https://YOUR-SERVICE.run.app

Checks: health, each sample page (main content in, clutter out, next page right, language),
the page-map cache, and one voice clip per language. Prints one line per check, then a
compact summary block meant to be pasted back to Claude.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

GOLD = json.loads((Path(__file__).resolve().parents[1] / "evals" / "gold_samples.json").read_text(encoding="utf-8"))
TIMEOUT = 90


def call(base: str, path: str, body: dict | None = None) -> tuple[int, dict | bytes, dict, float]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            raw, status, headers = r.read(), r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        raw, status, headers = e.read(), e.code, dict(e.headers)
    ms = (time.time() - t0) * 1000
    ctype = headers.get("Content-Type", headers.get("content-type", ""))
    return status, (json.loads(raw) if "json" in ctype else raw), headers, ms


def main(base: str) -> int:
    base = base.rstrip("/")
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")

    status, health, _, ms = call(base, "/api/health")
    check("health", status == 200 and isinstance(health, dict) and health.get("ok"), f"{ms:.0f}ms {health if status == 200 else status}")

    first_blocks: dict[str, str] = {}
    # Gemini can be unavailable for reasons outside the code (13 Dec 2026: billing; docs/FACTS.md). Then every page must
    # still be right in basic mode. If Gemini answers for any page, every page must be smart: a mix is a real fault.
    probe_status, probe, _, _ = call(base, "/api/map", {"source": "sample", "sample": "news-en"})
    gemini_up = probe_status == 200 and isinstance(probe, dict) and probe.get("mode") == "smart"
    print("GEMINI: " + ("answering (smart mode required on every page)" if gemini_up
                        else "UNAVAILABLE: checking basic mode, which must still be right"))
    for name, gold in GOLD.items():
        if name.startswith("_"):
            continue
        status, res, _, ms = call(base, "/api/map", {"source": "sample", "sample": name})
        if status != 200 or not isinstance(res, dict):
            check(f"map {name}", False, f"HTTP {status} {res}")
            continue
        text = "\n".join(b["speak"] for b in res["blocks"])
        missing = [p for p in gold["must_include"] if p not in text]
        clutter = [p for p in gold["must_exclude"] if p in text]
        nxt = (res.get("next") or {}).get("sample")
        want = "smart" if gemini_up else "basic"
        ok = res["mode"] == want and not missing and not clutter and nxt == gold["next"] and res["language"] == gold["language"]
        check(f"map {name}", ok, f"{ms:.0f}ms mode={res['mode']} lang={res['language']} next={nxt} "
              f"missing={missing} clutter={clutter} confirm={res['confirm_line']!r}")
        if res["blocks"]:
            first_blocks.setdefault(gold["language"], res["blocks"][0]["speak"])

    status, res, _, ms = call(base, "/api/map", {"source": "sample", "sample": "story-1"})
    if gemini_up:
        check("cache hit on repeat", status == 200 and isinstance(res, dict) and res.get("cached") is True, f"{ms:.0f}ms")
    else:
        print("SKIP  cache hit on repeat (only smart-mode maps are cached; Gemini unavailable)")

    for lang, text in sorted(first_blocks.items()):
        status, audio, headers, ms = call(base, "/api/tts", {"text": text[:600], "lang": lang})
        ctype = headers.get("Content-Type", headers.get("content-type", ""))
        ok = status == 200 and isinstance(audio, bytes) and len(audio) > 2000 and ctype.startswith("audio/")
        model = headers.get("X-Sutradhar-Model", headers.get("x-sutradhar-model", "?"))
        check(f"tts {lang}", ok, f"{ms:.0f}ms {ctype} {len(audio) if isinstance(audio, bytes) else audio} bytes model={model}")
        if ok:
            out = Path(f"/tmp/sutradhar-{lang}.mp3")
            out.write_bytes(audio)
            print(f"      saved {out} (listen to it)")

    status, res, _, _ = call(base, "/api/map", {"source": "url", "url": "http://169.254.169.254/computeMetadata/v1/"})
    check("metadata server blocked", status == 400 and isinstance(res, dict) and res["error"]["code"] == "FETCH_BLOCKED")

    passed = sum(ok for _, ok, _ in results)
    print("\n----- PASTE THIS BACK TO CLAUDE -----")
    print(f"SMOKE {passed}/{len(results)} passed on {base}")
    for name, ok, detail in results:
        if not ok:
            print(f"FAIL {name}: {detail[:400]}")
    print("----- END -----")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].startswith(("https://", "http://127.0.0.1")):
        print("Usage: python3 scripts/smoke_live.py https://YOUR-SERVICE.run.app")
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
