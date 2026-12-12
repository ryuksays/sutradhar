SUTRADHAR SUBMISSION PACK — MORNING REPORT (13 Dec 2026)

1. BRANCH AND COMMITS
Branch: submission-pack (branched from main at d00e3c5; never pushed to main)
Merge link: https://github.com/ryuksays/sutradhar/compare/main...submission-pack
Prior deliverable commits: d8bbfeb (brief), 7c5066b (README), 160f274 (judges Q&A), b2e5252 (deck PDF + HTML + generator + screenshots), 2fd35b9 (video pipeline + fonts + live clips + 1:43 draft MP4), 78e7a89 (ASSETS.md + CHECKLIST.md).
Last commit hash: see git log -1 HEAD on submission-pack (this report commit).

2. FILES CHANGED OR ADDED (strictly within docs/SUBMISSION.md, README.md, submission/, video/)
docs/SUBMISSION.md — rewritten around the orb (<900 words), honest Gemini billing status, reach section, build journey, 1:43 demo script
README.md — rewritten around the orb (<400 words), 30-second try guide, local run, tests, links
submission/judges-qa.md — 20 judge Q&As grouped across all 8 required topics, sourced strictly from FACTS.md/DECISIONS.md/qa-reports
submission/build_deck.py — reproducible Playwright script: captures live phone screenshots, reads tokens.json & judges-qa.md, builds self-contained deck.html, exports 12-slide 16:9 PDF, verifies zero overflow & >=18px@1920w fonts
submission/deck.html — self-contained 12-slide presentation (10 main + 2 Judges' Q&A appendix slides, embedded fonts & live captures)
submission/sutradhar-deck.pdf — final 12-slide PDF (13.333 x 7.5 in, 2.2 MB, 12/12 layout checks pass)
submission/screenshots/{orb,asking,reading,cook,workout,breathing,sleep,hindi}.png — 8 live phone screenshots from sutradhar-r4hz5pd4ra-el.a.run.app
submission/sutradhar-demo.mp4 — 1:43 (103.1 s) 1080p 30fps H.264+AAC draft demo video (6.93 MB, zero audio clipping: mean -21.0 dB, max -3.9 dB)
submission/ASSETS.md — licences and provenance (Noto Sans & Noto Sans Devanagari OFL-1.1, synthesized ambient pad, live captures, cited audience stats)
submission/CHECKLIST.md — Hack2skill 11 Dec requirement mapping, morning refresh commands, and ready-to-paste YouTube Unlisted upload guide (title, description, visibility steps)
submission/MORNING_REPORT.md — this report
video/make_video.py — idempotent capture / narrate / assemble pipeline (--force and per-scene --scene flags; default narrate fails loudly on non-200; --draft-local-voice opt-in fallback for tonight's billing bottleneck)
video/fonts/{NotoSans-Regular,NotoSans-SemiBold,NotoSansDevanagari-Regular,NotoSansDevanagari-SemiBold}.ttf + OFL.txt — Google Fonts static TTFs (OFL-1.1)
video/clips/{news,hindi,recipe,workout,breathing,looks}.webm — 6 live phone video captures (390x844 full-frame)
video/audio/*.mp3 + manifest.json — cached narration tracks (hindi uses real stored Gemini clip via /api/tts; others use local draft voice pending Gemini billing)

3. EVERY <TBD> AND UNCERTAIN CLAIM
- docs/SUBMISSION.md Links section: "Demo video (YouTube Unlisted): ⟨TBD: upload submission/sutradhar-demo.mp4⟩" — fill after uploading to YouTube as Unlisted.
- Slide 3 (Who It Is For): WHO 2.2B global vision impairment / 826M presbyopia, Census of India 2011 528M Hindi + 83M Marathi, IAMAI/Kantar 870M Indic web users, and TRAI Mar 2026 1.09B internet subscribers are sourced via web search and footnoted on the slide; the "~220M hands-busy Indian mobile listeners" figure is explicitly labelled "Estimate: 1.09B x 20%" with arithmetic shown.
- Slide 9 (How It Makes Money) & Q19: explicitly badged "Plan, to be tested". Cost estimates (~$0.02 per ~60s clip, fraction of a cent per map, <=~$10/day cap) come from docs/DECISIONS.md D6.
- End card of demo video lists https://sutradhar-r4hz5pd4ra-el.a.run.app/help as instructed; /help returned 404 on the live link during this run (expected until night/product is merged & deployed).
- iPhone roadmap limit (no third-party floating overlays over other apps; Safari Web Extension + Share-sheet action as the sanctioned iOS path) verified against Apple Developer / App Store review documentation.

4. PROBLEMS HIT, HOW SOLVED, AND ANYTHING NOT DONE
- Live /api/tts returned HTTP 503 on non-cached lines due to the documented Gemini billing bottleneck (Vertex eligibility + AI Studio HTTP 402 prepaid credit zero). Solution: kept default `video/make_video.py narrate` failing loudly on any non-200 as specified, and added an explicit `--draft-local-voice` flag that still tries `/api/tts` first (pulling the real stored Gemini Hindi clip for `article-hi` via cache=hit) and falls back to macOS `say` (Rishi) ONLY on HTTP 503 for tonight's draft cut. Morning fix once Gemini is funded: run `.venv/bin/python video/make_video.py narrate --force && .venv/bin/python video/make_video.py assemble`.
- `news-en` block[0] returned cache=hit on an early probe but HTTP 503 during narration because Cloud Run routed `/api/map` and `/api/tts` across instances while `public_text` is an in-memory LRU. Added 3-attempt map-prime + retry in `make_video.py` for sample clips; once Gemini billing is active, all lines will use live Gemini TTS.
- Homebrew ffmpeg 9.0.2 lacked `drawtext` and `libass`/`subtitles` filters. Solution: rendered 1920x1080 title cards, phone bezel masks, and Noto Sans / Noto Sans Devanagari caption plates via Playwright Chromium (giving superior HarfBuzz Devanagari shaping) and composited with ffmpeg `overlay`, `xfade`, `acrossfade`, and `aevalsrc` ambient pad (-22 dB).
- Initial Playwright video capture with `record_video_size=780x1688` at `viewport=390x844` placed the viewport in the top-left quadrant with grey margins. Caught via visual still inspection; fixed by matching `record_video_size=390x844` and adding an SVG rounded-corner bezel mask overlay.
- Deck Slides 1, 4, 5, 11, 12 had vertical overflow on first render; caught by automated Playwright overflow + min-font checks in `build_deck.py`, fixed by tuning phone frame heights and tightening Q&A cards so all 12 slides pass 0px overflow, 0 clipped cards, and >=18px@1920w font size.
- Could not capture `video/clips/extension.webm` (per spec, Claude adds it; `make_video.py assemble` automatically includes it if present). Could not upload video to YouTube (Mohanish uploads in the morning using exact steps in `submission/CHECKLIST.md`).

5. CLUTTER OUTSIDE THE REPO (OR GITIGNORED)
- Outside the repo: none (zero temp files left in /tmp; Playwright temp video dirs cleaned up automatically).
- Inside the repo (gitignored, safe to delete after final re-renders):
  - .venv/ (Playwright Python virtual environment; gitignored)
  - out/deck-previews/ (12 slide preview PNGs; gitignored)
  - out/video-stills/ (6 verification frame PNGs; gitignored)
  - out/video-work/ (intermediate ffmpeg segments & plates; gitignored)
- Shared Playwright browser cache (already pre-existing at ~/Library/Caches/ms-playwright).
