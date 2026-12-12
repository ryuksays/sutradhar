# Sutradhar Submission Assets & Licences

Every third-party and generated asset used in `submission/` and `video/` is documented below. Zero copyrighted stock footage, music, or proprietary fonts are used.

## 1. Fonts (`video/fonts/`)
- **Noto Sans** (`NotoSans-Regular.ttf`, `NotoSans-SemiBold.ttf`) — Google Fonts (`fonts.gstatic.com`, v42)
- **Noto Sans Devanagari** (`NotoSansDevanagari-Regular.ttf`, `NotoSansDevanagari-SemiBold.ttf`) — Google Fonts (`fonts.gstatic.com`, v33)
- **Licence:** SIL Open Font License, Version 1.1 (OFL-1.1). Full licence text stored verbatim in `video/fonts/OFL.txt`.
- **Used in:** `submission/deck.html` (embedded as data URIs), `submission/sutradhar-deck.pdf`, and Chromium-rendered caption/title plates in `submission/sutradhar-demo.mp4`.

## 2. Music bed (`submission/sutradhar-demo.mp4`)
- **Source:** Original calm ambient chord pad synthesized programmatically by `ffmpeg` `aevalsrc` inside `video/make_video.py` (`render_ambient_pad()`). Pure mathematical sine harmonics (C3-G3-D4-E4-G4), low-pass filtered at 520 Hz, mixed ~20 dB below normalized speech.
- **Licence:** Original work by Team RyuksOne (MIT, same as repo). Zero third-party rights or copyright claims.

## 3. Screen captures & product visuals
- **Live phone screenshots (`submission/screenshots/*.png`):** Captured directly by Playwright Chromium from our own live deployment (`https://sutradhar-r4hz5pd4ra-el.a.run.app`) via `submission/build_deck.py`.
- **Live phone video clips (`video/clips/*.webm`):** Captured directly by Playwright Chromium from our own live deployment (`https://sutradhar-r4hz5pd4ra-el.a.run.app`) via `video/make_video.py capture`.

## 4. Narration audio (`video/audio/`)
- **Hindi sample scene (`hindi`):** Real stored Gemini TTS clip fetched verbatim from `POST https://sutradhar-r4hz5pd4ra-el.a.run.app/api/tts` (`X-Sutradhar-Model: gemini`, `X-Sutradhar-Cache: hit`).
- **Draft narration lines (`opening`, `news`, `recipe`, `workout`, `breathing`, `looks`, `endcard`):** Local macOS `say` (`Rishi`) draft placeholders generated ONLY because live `/api/tts` returned HTTP 503 tonight (Gemini billing bottleneck). Recorded per file in `video/audio/manifest.json`. Once Gemini billing is active, run `.venv/bin/python video/make_video.py narrate --force && .venv/bin/python video/make_video.py assemble` to replace all draft lines with live Gemini TTS.

## 5. Audience statistics cited on Slide 3 (`submission/deck.html`)
- **2.2B global vision impairment / 826M unaddressed presbyopia:** World Health Organization (WHO) Blindness and Vision Impairment Fact Sheet.
- **528M Hindi (43.6%) & 83M Marathi (6.9%) native speakers:** Census of India 2011.
- **870M Indic-language internet users (98% of active users):** IAMAI & Kantar *Internet in India* Report.
- **1.09B Indian internet subscribers (base for ~220M hands-busy estimate at 20%):** TRAI Yearly Performance Indicators (March 2026); arithmetic explicitly labelled as an estimate on Slide 3.
