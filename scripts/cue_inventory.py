"""List which guide cues already have a stored Gemini clip in the bucket (read-only), for docs/ag/VOICE_PASS.md.
Usage: python3 scripts/cue_inventory.py <listing.txt> <out_dir>   (listing = `gcloud storage ls` of audio/mem/v1/)
Writes out_dir/manifest.json and out_dir/fetch.txt (gs:// paths of found clips). Bounded: at most 200 cues."""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODEL, VOICE, STYLE = "gemini-3.8-flash-tts", "Kore", ""


def cues() -> list[str]:
    src = (ROOT / "backend/app/main.py").read_text(encoding="utf-8")
    block = src[src.index("GUIDE_CUES = frozenset("): src.index("])", src.index("GUIDE_CUES = frozenset(")) + 2]
    words = re.findall(r'"([^"]+)"', block)
    return [str(n) for n in range(1, 101)] + words[:100]


def main(listing: str, out: str) -> int:
    have = {line.strip().rsplit("/", 1)[-1] for line in pathlib.Path(listing).read_text().splitlines() if line.strip()}
    bucket_prefix = next((l.strip().rsplit("/", 1)[0] for l in pathlib.Path(listing).read_text().splitlines() if l.strip()), "")
    rows, fetch = [], []
    for text in cues()[:200]:
        name = hashlib.sha256(f"{MODEL}|{VOICE}|{STYLE}|{text}".encode()).hexdigest() + ".mp3"
        found = name in have
        rows.append({"text": text, "file": name, "found": found, "voice": VOICE, "model": MODEL})
        if found:
            fetch.append(f"{bucket_prefix}/{name}")
    o = pathlib.Path(out); o.mkdir(parents=True, exist_ok=True)
    (o / "manifest.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (o / "fetch.txt").write_text("\n".join(fetch) + "\n")
    print(f"CUES {len(rows)} checked, {len(fetch)} stored, {len(rows) - len(fetch)} missing")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__); sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
