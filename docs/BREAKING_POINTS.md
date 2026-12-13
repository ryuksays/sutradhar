# Breaking points sheet

Check this list on every update. Each row: what can break → how we'd notice → what the user sees → where to fix.

| # | Breaking point | Detected by | User sees | Fix in |
|---|---|---|---|---|
| BP1 | A Gemini model ID is renamed or retired | smoke_live (tts/map FAIL), logs `gemini_fail` with `api error 404` | Basic mode notice / browser voice | env `MAP_MODEL*`, `TTS_MODEL*`; docs/DECISIONS.md D1 |
| BP2 | SDK request shape changes (e.g. TTS moves to the Interactions API only) | smoke_live tts FAIL, `no audio in response` | Browser voice + plain notice | `backend/app/gemini.py` only |
| BP3 | TTS audio format changes (new mime) | `AudioError unsupported audio type` in logs | Browser voice | `backend/app/audio.py` `to_pcm` |
| BP4 | Model returns IDs that don't exist / too little content | `map_invalid` log; tests `test_junk_*` | Second model, then basic mode | `pagemap.validate_selection` |
| BP5 | Gemini outage / 429 / timeout | `gemini_fail` logs | Basic mode / browser voice, plain words | `call_with_fallback`, timeouts in config |
| BP6 | Daily cap reached | `DAILY_CAP` code; `/api/limits` | "Today's free demo limit is used up…" | env `DAILY_*_CAP` |
| BP7 | Bucket unreachable (cache/budget) | `cache_*_error`, `budget_store_degraded` logs | Nothing (slower, smaller cap) | `store.py` |
| BP8 | Site blocks server fetch (403, bot wall, JS-only page) | `FETCH_FAILED` | "That site needs a login or blocks automatic readers… paste the text or use the extension" | By design; extension path sends the page |
| BP9 | SSRF bypass attempt | tests `test_fetcher.py`; smoke "metadata server blocked" | Plain refusal | `fetcher.py` |
| BP10 | Page bigger than limits | `TOO_LARGE`/`too large` messages | Plain refusal | config `MAX_*` |
| BP11 | New HTML pattern hides content (e.g. content inside `<form>` with a password field, shadow DOM) | eval misses in chunk D | Content skipped | `segmenter.py` |
| BP12 | Hindi vs Marathi mis-detected in basic mode | tests `test_language_guess`; evals | Wrong confirm-line language | `pagemap.guess_language` word lists |
| BP13 | Python base image / dependency update breaks build | Cloud Build test step fails, no deploy | Nothing (old revision keeps serving) | `Dockerfile`, `requirements.txt` (pinned) |
| BP14 | Prompt changed without bumping `PROMPT_VERSION` | stale cached maps | Old reading plan | `config.PROMPT_VERSION` |
| BP15 | Secret committed | `scripts/check_secrets.sh` before every push | n/a | remove + rotate |
| BP16 | Cost surge (abuse) | budget alert email, `/api/limits`, Cloud Run request graph | Caps / rate limits kick in | env caps, `SUTRADHAR_BACKEND=offline` kill switch |
| BP17 | Gemini TTS style text gets read aloud | listening test in smoke_live | Odd first words | env `TTS_STYLE` (empty by default) |
| BP18 | Keyless GitHub login (WIF) misconfigured or the repo renamed | CI deploy job fails at auth | Nothing (old revision keeps serving) | `scripts/setup_gcp.sh` step 7, `deploy/gcp.env` |
| BP19 | A GitHub Action major version retired | CI fails at that step | Nothing | `.github/workflows/ci.yml` |
| BP20 | Browser blocks autoplay (Safari, iOS) | "Tap play to start listening" banner | One extra tap | `web/app.js` `unlockAudio` |
| BP21 | Browser has no Hindi/Marathi voice for the fallback | fallback uses the closest voice (mr→hi) or says no voice | Fallback voice quality | `web/app.js` `pickVoice` |
| BP22 | Narrator QA rater model renamed | QA report shows errors | Nothing (QA only) | `evals/voice_qa.json` |
| BP23 | A site's own CSS reaches the overlay (e.g. `* { … !important }` on custom elements) | ext_check screenshots on real sites | Orb looks wrong | `overlay/src/overlay.css` `:host` rules (host styles are inline `!important`) |
| BP24 | CSS Custom Highlight API missing (older Safari/Firefox) | `canHighlight` false | The paragraph gets a side bar instead of the sentence wash | `[data-sutradhar-now="box"]` rule in `build_overlay.py` |
| BP25 | Served sample and read sample differ, so anchors point nowhere | `test_site_page_and_map_agree` | No lit line; reading still works | `main.demo_page`, `segmenter.tag_blocks` |
| BP26 | A sentence isn't found in its element's text (different spacing, hidden text) | lit whole paragraph instead | Whole paragraph lit | `overlay.js` `textIndex` / `rangeFor` (mirror of segmenter skip rules) |
| BP27 | Desktop AudioContext suspended after routing audio through it (silent voice) | O-first; audio `playing` never fires | Silence | `unlockAudio` routes only after `resume()` succeeds; phones never route |
| BP28 | A site's CSP blocks `blob:` audio for the extension | audio `error` event | Browser voice + notice | R4: extension audio path |
| BP29 | No speech recognition (Firefox, Safari) | `hasRecognition()` false | Mic controls hidden; "Voice commands need Chrome." | `overlay.js` |
| BP30 | Page grabs Alt+Shift+S | shortcut does nothing | Tap still works | `overlay.js` keydown (capture phase) |
| BP31 | Built overlay out of date with tokens or sources | `test_built_files_are_current_and_contrast_passes` | n/a (CI fails) | run `python3 scripts/build_overlay.py` |
| BP32 | A token change breaks contrast | build contrast checks | n/a (build fails) | `design/tokens.json` |
| BP33 | Chrome or Playwright on the CI runner changes | `overlay` job fails at launch | Nothing (deploy blocked, old revision serves) | `.github/workflows/ci.yml` overlay job; pin `playwright` |
| BP34 | Our CSP blocks a new feature's inline style or eval | console CSP errors; O-console | Feature silently missing | use constructed stylesheets (adoptedStyleSheets), never inline |


## Extension (R4, 12 Dec)
- BP35 `extension/host.js` BLOCKS must match `backend/app/segmenter.py` BLOCK_TAGS, or lines can't be lit on the page (reading still works). Check: E-lit.
- BP36 The API address is in `extension/background.js` (BASE) and `manifest.json` host_permissions; change both together. ext_check asserts it.
- BP37 Private-site list lives in host.js (PRIVATE_HOSTS, PRIVATE_PATHS, sign-in page rule). A missed private site would send its page only after a tap; add sites there. Check: E-private.
- BP38 Strict page security policies (media-src) block the storyteller audio in the page; the device voice takes over. Check: E-strict.
- BP39 Content scripts don't reach tabs opened before install; the toolbar button injects host.js + sutradhar.js. Check: E-hide (show()).

## Night product fixes (13 Dec)
- BP40 Demo strip `/help` link: touches `overlay/src/overlay.js` `mountStrip()`. Could break: narrow-screen strip overflow or missing select option. Check: O-strip/help, O-fit.
- BP41 Single `Speaker` controller owns `audio` and `speechSynthesis` with generation `seq` (removes separate `cueAudio`): touches `overlay/src/overlay.js` (`Speaker`, `playBlock`, `speakLine`, `cue`, `pause`, `turnPage`). Could break: audio stall after pause/resume, stale confirm line overlapping part 1, or silent workout cues. Check: O-onevoice (story-1, article-hi, news-en), O-first, O-guide/workout.
- BP42 Lock-screen playback, Media Session `stop` handler, outside-tap stops following only, `Keep reading when the screen locks` setting: touches `overlay/src/overlay.js` (`updateMedia`, `stopFollowing`, `visibilitychange`, `pointerdown`, menu, `savePrefs`). Could break: accidental pause on screen lock or outside tap, missing back-chip return, or desktop AudioContext staying suspended after backgrounding. Check: O-lock/media-session, O-lock/outside-tap, O-lock/visibility, O-lock/browser-toast.
- BP43 Per-part voice order and caption voice label (`Gemini voice`, `Stored Gemini voice`, `Google Chirp voice`, `Browser voice`): touches `overlay/src/overlay.js` (`fetchApi`, `voiceLabel`, `clip`, `playBlock`, `speakLine`, `renderCaption`). Could break: sticky browser fallback after one failed part, missing voice name in pill caption, or leaking server requests on private pages (`S.privateReading`). Check: O-voice/per-part, O-states/voice-fallback, E-private.
- BP44 Pill labelled `More` control, expanded menu (`Read from the start`, `Parts`, `Next page`, `Previous page`, `Follow the voice on the page`, `Bookmark here`), `Parts` jump panel, and one-time `More` hint: touches `overlay/src/overlay.js`, `overlay/src/overlay.css`. Could break: narrow 320px pill overflow, `More` hint covering lit text or repeating after dismiss, or broken prev-page link match. Check: O-menu/items, O-menu/actions, O-menu/nav-and-once, O-cover, O-layout.
- BP45 Compact guide sheet (`max-height: 40vh` on phone, `360px` on desktop) and `Minimise` to pill with step & timer + tap to reopen: touches `design/tokens.json`, `overlay/src/overlay.css`, `overlay/src/overlay.js`. Could break: clipped workout/cook buttons inside compact sheet, page scroll blocked, or minimised calm guide losing pill. Check: O-guide-sheet/phone, O-guide-sheet/desktop, O-cook, O-guide.
- BP46 Separate speeds per mode (reading + each guide kind), 8-step speed stepper (`0.75x..2x` with words) and `preservesPitch`: touches `overlay/src/overlay.js`, `overlay/src/overlay.css`. Could break: reading speed leaking into workout/breathing, legacy `prefs.speed` migrating to `0.75x`, or pitch distortion on playbackRate changes. Check: O-speed/stepper, O-speed/isolated.
- BP47 Instant `Quick summary (no AI)` from first sentence of each section with live upgrade to `Gemini's summary`: touches `overlay/src/overlay.js` (`quickSummary`, `showSummary`, `PANELS.summary`). Could break: spinner > 300ms without words, card closing when Gemini returns 503, or stale Gemini summary overwriting a newer panel. Check: O-summary/instant-no-ai, O-summary/gemini-upgrade.
- BP48 `/read` page demo strip navigation, local-only draft (`sutradhar:v1:draft`) with `Clear` button and privacy notice: touches `overlay/src/overlay.js`, `web/read.html`, `web/overlay/read.js`. Could break: trapped navigation, draft not clearing from localStorage, or strip overlapping page header. Check: O-read, `test_pasted_text_is_never_cached`.
- BP49 Workout hold guidance (5-second soft countdown, labelled `Suggested` defaults, next-step cue) and saved routines (`sutradhar:v1:routines`, `My routines` startable anywhere with delete/clear): touches `overlay/src/overlay.js`, `overlay/src/overlay.css`. Could break: silent holds, unlabelled default reps/sets, or saved routine failing when started on an unrelated page. Check: O-workout-guide, O-guide/workout.
- BP50 Yoga-teacher breathing counts (`Count aloud` on by default, soft beat counts 2..8 in same voice, distinct Web Audio in/hold/out tones, calm line between rounds): touches `overlay/src/overlay.js` (`TONES`, `tone`, `runBreath`, `K_TEXT`, `savePrefs`). Could break: counts overlapping next phase, missing `Count aloud` persistence, or breaking `O-guide/breath` phase transitions. Check: O-breathing/teacher, O-guide/breath.
- BP51 Sleep ambient sounds (`Off`, `Rain`, `Waves`, `Singing bowl` synthesised via Web Audio, volume stepper, fades with sleep timer, cleaned up on exit/stop/pagehide): touches `overlay/src/overlay.js`, `overlay/src/overlay.css`. Could break: leaked AudioNodes or bowl intervals after stopping sleep mode, or missing timer fade. Check: O-sleep-sound, O-guide/sleep.
- BP52 Bookmark and resume per page address (`sutradhar:v1:bookmarks`, `"Continue from part K?"` with Continue / From the start, `"Clear bookmark"` in menu): touches `overlay/src/overlay.js`, `overlay/src/overlay.css`. Could break: out-of-range bookmark index if page shrinks, or bookmark not clearing cleanly. Check: O-bookmark.
- BP53 Short two-page sample (`samples/short-1.html`, `samples/short-2.html`, demo strip `Short turn`): touches `samples/`, `overlay/src/overlay.js`, `web/about.html`, `backend/tests/test_short_sample.py`, `scripts/overlay_check.py`. Could break: sample auto-discovery or page-turn link rewrite. Check: `test_short_sample.py`, O-turning/short, O-fit.
- BP54 `Clear` look (no tint or blur on orb/pill, outline only, real background colour walk + WCAG luminance pick + hairline text backing for AA 4.5:1): touches `design/tokens.json`, `scripts/build_overlay.py`, `overlay/src/overlay.css`, `overlay/src/overlay.js`. Could break: low contrast on light/dark pages or strip switch overflow at 320px. Check: build contrast checks, O-clear/style, O-clear/all-sites-tone, O-clear/contrast, O-fit.
- BP55 Listening presets (`Night`: 0.9x, softer, dimmed veil, warm highlight; `News`: skips datelines/dates keeping author, headlines first; default `Off` unchanged): touches `design/tokens.json`, `scripts/build_overlay.py`, `overlay/src/overlay.js`, `docs/FEATURE_MAP.md`. Could break: warm mark left on `<html>` after stop, News stripping prose or author name, or Night overwriting user's saved speed. Check: O-presets.

## Polish pass (13 Dec)
- BP56 Web Audio look-ahead clock (`AudioClock`, 10 s window, 1 s visible / 3.5 s audio-clock hidden refill, near-silent keep-alive bed, decoded cue buffers) and first-run screen-off guidance (`lockHelpInfo`, `.lock-tip`, `More > Screen-off help`): touches `overlay/src/overlay.js`, `overlay/src/overlay.css`. Could break: leaked AudioBufferSourceNodes on pause/skip/exit, Web Audio cues overlapping `Speaker.el`, or `.lock-tip` pushing phone guide sheet over 40vh. Check: O-lock-read, O-lock-guide/breathing, O-lock-guide/workout, O-lock/help, O-onevoice, O-guide-sheet/phone.
- BP57 Smoother counting (`buildHoldCues`, `spaceCues` >= 0.8 s), `"Ready… and go."` + `"Time."` on timed workout efforts only, soft bell only (removed cheap rising/falling/tick tones, `Sounds` setting), sleep zero-cues while timer runs: touches `overlay/src/overlay.js`, `backend/app/main.py`. Could break: `test_guide_cues_match_the_overlay_words`, workout rep start latency, or sleep timer playing a bell. Check: O-counting, O-bell-only, `test_guide_cues_match_the_overlay_words`.
- BP58 Ambience (`Ambience`, Rain/Waves/Singing bowl/Off) across workout (default Off), breathing/meditation/sleep (default Rain, low), and reading any page (default Off, one tap in More), remembered per mode, with 8 dB voice ducking: touches `overlay/src/overlay.js`. Could break: ambience not stopping on pause/exit/pagehide, gain exceeding -12 dBFS under voice, or mode settings overwriting each other. Check: O-sleep-sound, O-ambience/all-modes.

