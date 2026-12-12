# Voice pass: how Sutradhar sounds and guides (top priority for 13 Dec, from Mohanish 04:37 IST)

Voice is the product. Every guided moment must sound like a real teacher; every page must sound like one calm storyteller.
Branch `voice/pass` from main; same rules, gates and reply format as docs/ag/NIGHT_PRODUCT.md (never push to main; PR into
main; pr-check must be green). Gemini answers nothing today (billing, docs/FACTS.md): design for that.

## Principle: fixed words are recorded once, not spoken live (EN-05, latency)
Guide cues are a small fixed set ("Breathe in", "Hold", "Breathe out", "2", "3", ... "10", "Down", "Up", "Rest", "Last one",
"Good. Once more.", "Next", "Well done", "Three, two, one"), in en, hi, mr. Ship them as static audio files in the repo,
generated once with the best voice available, and play them before any live voice. Result: the same smooth voice every time,
instant (no network wait), no Gemini needed at runtime.
1. Inventory: a manual CI job lists the bucket's stored Gemini clips for GUIDE_CUES (backend/app/main.py) and copies the ones
   that exist into web/audio/cues/<lang>/<slug>.mp3 (or Opus + MP3), with a manifest (text, voice, model, date, hash).
2. Missing cues: list them in the manifest as missing; the guide falls back to the live chain for those only. When Gemini or
   Chirp is funded, one command fills the gaps.
3. The overlay plays cue files through the same single Speaker (one voice at a time, generation guards).

## What each mode must sound like (pass lines are checks in scripts/overlay_check.py)
- Breathing: a soft teacher. Before the first round: one line on posture ("Sit comfortably. Let your shoulders drop.").
  Each phase: a soft tone (in rising, hold steady, out falling) plus the cue word, then a gentle count ("2, 3, 4") paced to the
  phase length; "Count aloud" on by default, off = tones only. Between rounds: one varied calm line (never the same twice in a
  row). End: "Well done. Take a normal breath." and silence. Never silence longer than one phase with nothing on screen.
- Meditation: fewer words, longer pauses; a bell at start and end; optional soft ambience (same Web Audio engine as sleep).
- Workout: before each exercise: name, the page's instruction (or "Suggested" default, said as suggested), sets x reps. During
  a timed hold: say what to do at the start, one form cue at the middle, soft count of the last 5 seconds. Reps: "Down... Up"
  at the chosen pace with the rep number. Rest: say how long and what comes next; count the last 3 seconds. End: summary
  ("3 sets done") and "Save this routine?".
- Sleep: slower (0.85x) and softer voice, longer pauses between sentences, ambience under the voice at low level, fade out with
  the timer; no tones.
- Reading (all pages and /read your own link or text): pauses that match structure (short between sentences, longer between
  paragraphs, a beat after headings), numbers and dates read naturally, the page's language voice, no clipped starts (fade in
  20 ms), no gaps between parts (prefetch the next part while the current plays).

## Detail ledger (each line a check where a machine can see it)
- One voice at a time, always (O-onevoice extended to guides and /read).
- Cue latency: cue file starts within 100 ms of its moment (timer drift test over 3 minutes stays under 150 ms).
- Volume: tones and ambience at least 12 dB under the voice; no clipping (peak under -1 dBFS) in cue files.
- Every guide works with the screen locked (audio element + Media Session), and stops cleanly from the lock screen.
- Every spoken line in hi and mr is native text, not transliterated English.

## Reply format
Plain compact text; numbered parts (PART n of m) if long, each in one copy-ready block, waiting for "next". Include the PR
link, each section above as Done / Partial (what is missing) / Not started, gate counts, cue inventory (found vs missing).
