#!/usr/bin/env python3
"""After each deploy: read every sample page once and voice every block, so judges get
instant audio (stored as our own sample audio) and pay nothing. Standard library only.

    python3 scripts/warm_samples.py https://YOUR-SERVICE.run.app
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

MAX_CLIPS = 80  # hard bound


def post(base: str, path: str, body: dict) -> tuple[int, bytes, dict]:
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def main(base: str) -> int:
    base = base.rstrip("/")
    with urllib.request.urlopen(base + "/api/health", timeout=30) as r:
        samples = json.loads(r.read())["samples"]
    clips = fails = hits = streak = 0
    for name in samples:
        status, raw, _ = post(base, "/api/map", {"source": "sample", "sample": name})
        if status != 200:
            print(f"FAIL map {name}: {status} {raw[:200]!r}")
            fails += 1
            continue
        res = json.loads(raw)
        for text in [res["confirm_line"]] + [b["speak"] for b in res["blocks"]]:
            if clips >= MAX_CLIPS:
                break
            clips += 1
            t0 = time.time()
            status, audio, headers = post(base, "/api/tts", {"text": text, "lang": res["language"]})
            cache = headers.get("X-Sutradhar-Cache", headers.get("x-sutradhar-cache", "?"))
            if status != 200:
                fails += 1
                streak += 1
                print(f"FAIL tts {name}: {status} {audio[:200]!r}")
                if streak >= 3:
                    print(f"WARM stopped early: 3 voice failures in a row ({clips} clips tried)")
                    return 1
            else:
                streak = 0
                hits += cache == "hit"
                print(f"ok   tts {name} {len(audio)} bytes {time.time() - t0:.1f}s cache={cache}")
    print(f"WARM {clips} clips, {hits} already cached, {fails} failures")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python3 scripts/warm_samples.py https://YOUR-SERVICE.run.app")
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
