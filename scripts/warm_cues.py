"""Pre-make the guide's fixed cues on the live server so they play instantly (stored after first use).
Usage: python3 scripts/warm_cues.py https://SERVICE  -- bounded: at most 160 clips; stops after 3 failures in a row."""
from __future__ import annotations

import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
MAX_CLIPS, MAX_FAILS, COUNT_TO = 160, 3, 30


def cue_plan() -> list[tuple[str, str]]:
    src = (ROOT / "backend/app/main.py").read_text(encoding="utf-8")
    start = src.index("GUIDE_CUES = frozenset(")
    words = re.findall(r'"([^"]+)"', src[start: src.index("])", start)])
    plan = []
    for w in words:
        lang = "hi" if re.search(r"[ऀ-ॿ]", w) and w in words[10:20] else ("mr" if re.search(r"[ऀ-ॿ]", w) else "en")
        plan.append((w, lang))
    for lang in ("en", "hi", "mr"):
        plan += [(str(n), lang) for n in range(1, COUNT_TO + 1)]
    return plan[:MAX_CLIPS]


def main(base: str) -> int:
    ok = fails = streak = 0
    for text, lang in cue_plan():
        req = urllib.request.Request(base.rstrip("/") + "/api/tts", data=json.dumps({"text": text, "lang": lang}).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                model = r.headers.get("X-Sutradhar-Model", "?"); cache = r.headers.get("X-Sutradhar-Cache", "?")
                ok += 1; streak = 0
                print(f"ok   {lang} {text!r} model={model} cache={cache}")
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as e:
            fails += 1; streak += 1
            print(f"FAIL {lang} {text!r}: {e}")
            if streak >= MAX_FAILS:
                print("CUES stopped early: 3 failures in a row"); break
    print(f"CUES {ok} ready, {fails} failed")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__); sys.exit(2)
    sys.exit(main(sys.argv[1]))
