# Handover: Sutradhar experience rebuild (written 12 Dec 2026, 05:00 IST; progress log in section 8)

Read this first in any new chat. One focus: **make Sutradhar feel like the product he imagined**, on top of the engine that already works. The playback in section 2 was **locked by Mohanish on 12 Dec, 05:04 IST**. Read section 8 for where the build stands, then `docs/EXPERIENCE_SPEC.md` and `docs/FEATURE_MAP.md`.

## 1. Why we're rebuilding (his feedback, 12 Dec 04:44)
"It works, but it feels vibe-coded and amateur."
- It is **not a floating icon** that sits over websites like Wispr Flow, in reverse. It's a basic TTS reader website plus a side panel.
- The voice was the browser fallback, because Gemini on Vertex is refused on the new billing account.
- The look is generic, not built from his design constitution, laws, golden examples, palettes, attention principle and philosophy notes.
Root causes: the brief's scope was built literally, with no Intent Lock playback; his design system and tracker were not read before designing; the voice was never heard by a human before handover.

## 2. Playback: what he means (confirm with him in one screen before building)
- **Sutradhar is a floating glass orb that lives on top of any web page**: the opposite of Wispr Flow. Wispr turns your voice into text; Sutradhar turns the screen into a voice.
- Tap the orb: it glows while it understands the page, then speaks "This is about X. About 4 minutes. Shall I read it?" Options are spoken and tappable: read, summary, just one part, cook along.
- **Reading happens on the page itself**: the sentence being read is highlighted in place, the page scrolls with the voice, the orb becomes a small glass pill with play/pause/skip and a live caption, and real "next page" links are followed.
- Voice commands while hands are busy: next, wait, repeat, back, time left, one more minute (English, Hindi and Marathi words). Cook-along timers speak: "3 minutes are up. Check: …" (in the page's own words).
- **Judges' link** opens real-looking sample websites with the orb already floating on them, no install. The same overlay code ships in the Chrome extension, which injects the orb into any real site.
- **Voice:** a warm male storyteller (the classic sutradhar), studio quality. Gemini listens and scores the voice first, then he approves.
- **Look:** minimal glass (quiet translucent pill/orb, close to Wispr Flow), built from his design constitution's tokens and states, not Claude-style warm beige.

## 3. His decisions (12 Dec, 04:50)
| Decision | Choice |
|---|---|
| Voice fix today | **AI Studio API key as a stopgap** (Gemini API): `scripts/add_gemini_key.sh` stores it in Secret Manager; set `GEMINI_SECRET=gemini-api-key:N` in `deploy/gcp.env` and `SUTRADHAR_BACKEND=apikey` in `deploy/service.env`. Note in the brief: key path is a stopgap; Vertex (no key) is the target. |
| Look | **Minimal glass** |
| Narrator | **Warm male storyteller.** Candidates for QA: Charon, Orus, Gacrux, Schedar, Achird (male Gemini voices); style direction: unhurried storyteller. Update `evals/voice_qa.json` and bump run_id. |
| Chat | Fresh chat for the rebuild (this file is the handover) |

## 4. Read before designing (non-negotiable)
1. **Build Tracker** artifact `eb125082-89be-4b54-9af3-fc2036491f37` (use the build-tracker skill): principles and laws, learnings, Finds, golden examples (golden-collector), the anti-slop idea (idea-20261208-anti-slop), and the StealthReader project entry.
2. His design system: DESIGN_CONSTITUTION_CORE.md and DESIGN_REFERENCE.md (in his standards docs; search the fleet or skills repos, or the tracker for links). Tokens in one JSON source, a semantic colour role for every colour, a type scale, a 4/8 spacing scale, every state designed (loading, empty, error, partial, offline, permission-denied, first-run…), errors written as what happened → why → what next, functional motion only, reduced-motion respected.
3. His saved preferences (layout robustness, obsessive detail, standing quality bar, the "build the cause" principle) and Intent Lock (playback, max-4 questionnaire, experience spec for 2–3 personas with 3 reference products to beat, evaluator panel, gap ledger).
4. Reference products to beat: Wispr Flow (floating pill, feel), Chrome "Listen to this page" (in-page highlight), Speechify (clutter skipping). See `docs/COMPETITION.md`.

## 5. What already works (keep, don't rebuild)
- **Live service:** https://sutradhar-r4hz5pd4ra-el.a.run.app, project `sutradhar-ryuksone`, region asia-south1. CI: every push to main runs tests, deploys, runs live smoke, warms the sample audio, and runs the evals/QA when their run_id changes. Reports go to the `qa-reports` branch (`git fetch origin qa-reports`).
- **Backend (`backend/app`):** safe fetch (SSRF-proof), segmenter (password forms dropped), Gemini picks IDs (never rewrites), validation, basic mode (no AI) passing 10/10 real sites, sections, cook steps with timers and checks (page's own words), summary and focus endpoints, voice chain (Gemini TTS, then Chirp 3 HD, then browser) with circuit breakers, daily caps, offline kill switch, zero retention. 117 tests (`cd backend && pytest`).
- **API for the new UI:** `POST /api/map {source: url|text|html|sample, …}` returns blocks (with parts), sections, cook, next, confirm_line, language and mode. `POST /api/tts {text, lang}` returns MP3 (header `X-Sutradhar-Model`). `POST /api/summary {page}`. `POST /api/focus {page, ask}`.
- **Samples:** 9 cluttered pages in `samples/` (news, Hindi, Marathi, 3-page story, recipe, Q&A forum, encyclopedia). Gold answers are in `evals/gold_samples.json`; the real-page evals are in `evals/real_pages.json`.
- **Checks:** `scripts/ui_check.py` and `scripts/ext_check.py` (Playwright with the installed Chrome), and `scripts/smoke_live.py`.

## 6. What to rebuild (the experience)
- One **overlay module** (Shadow DOM, isolated styles, design tokens from one JSON). It's used by (a) the demo, where sample pages are served with the overlay script injected, and (b) the extension's content script. Delete the side panel and the reader-website UI once the overlay replaces them; keep a minimal landing page that opens a sample site.
- **In-page reading:** map each block back to the page's own DOM nodes (send node indexes with the HTML or segment in the browser) so the highlight sits on the real text.
- **Voice:** male storyteller, chosen by QA, approved by him. The first audio should play within about 1.5 s (short first block, prefetch, keep the stream continuous).
- **Every state designed:** first-run, understanding, asking, reading, paused, waiting (cook), timer, done, next page, offline, voice fallback, mic blocked, page unreadable.
- **Acceptance:** an experience spec plus a rubric with pass lines; screen recordings reviewed by AI evaluators playing personas (low-vision reader, home cook, Hindi commuter) before he sees anything.

## 7. Still open
- Vertex eligibility (upgrade billing later; credits page check). Chirp needs the Text-to-Speech API; re-run `scripts/setup_gcp.sh`.
- Chunk E: deck (6–8 slides, PDF), brief, video. The draft is in `docs/SUBMISSION.md`; rewrite it around the orb. Video: the orb over real pages, plus the cook-along.
- Chunk F: Build Tracker round + learnings (incl. this handover's root causes) under StealthReader; housekeeping list.
- Deadline: submit by 9 PM IST Sunday 13 Dec (cut-off 11:59 PM).

## 8. Progress (newest first; each chunk ends committed and pushed)
**Locked answers (12 Dec 05:04 IST):** extension orb on every page, quiet (hide per site or for an hour); if time runs short, the core loop on the demo link stays perfect; Sutradhar narrates its own demo video. The Gemini key is needed by 18:00 IST today (Cloud Shell in his phone's browser) so the voice QA runs tonight.

**R1 done (12 Dec, morning):**
- Engine: every passage carries `anchor` (the page element it came from). Samples are tagged once with `data-sutradhar-id` (`segmenter.tag_blocks`); `/site/<name>` serves the tagged sample with the overlay script; cook steps carry anchors. Our pages allow the microphone (`microphone=(self)`; it was blocked before, so voice commands could never have worked).
- Design: `docs/design/DESIGN_CONSTITUTION_CORE.md` and `DESIGN_REFERENCE.md` (v2.0, verbatim); `design/tokens.json` is the one token source; `scripts/build_overlay.py` builds `web/overlay/sutradhar.js` (+ `extension/sutradhar.js`, `web/overlay/pages.css`) and fails on any contrast miss.
- Overlay (`overlay/src/overlay.js`, `overlay.css`): orb → understanding → spoken question with Read · Summary · One part · Cook along → reading on the page (sentence lit with the CSS Highlight API, clutter dimmed, page follows the voice, pauses following when you scroll) → pill with caption and controls → page turns and keeps reading. Cook-along with timers and spoken checks; voice commands in cook, while reading and at the question; every problem state designed. UI words follow the page's language (en, hi, mr) where the narrator speaks to the reader.
- Checks: `scripts/overlay_check.py` (58 machine checks: tap 0.1 s, first words 1.5 s locally, lit line never under the pill, 6 widths, names, keys, reduced motion, 14 states with screenshots); CI job `overlay` gates every deploy. `scripts/dev_server.py` runs everything locally without any key. 128 backend tests.
- Docs: `docs/EXPERIENCE_SPEC.md` (personas, journeys, pass lines, states, detail ledger, gap log), `docs/FEATURE_MAP.md` (old feature → new home, change map), breaking points BP23–BP34.

**R2 done (12 Dec, ~08:00 IST):** `/` lands on `/site/news-en` (old `/?sample=x` links redirect); each sample site has its own believable look (`samples/skins.css`, markup untouched, phones stack to one column); `/about` and `/read` (your own link or text, rendered as the page's own words with the orb) are live; pages, scripts and JSON are gzip-compressed (audio is not); the orb scrolls one sentence ahead so no line is lit out of sight; check O-fit makes sure every site fits the screen with the orb on top. 76 machine checks.

**Added by Mohanish at 07:23 IST (in scope):** (1) Look option in the menu: Minimal glass (default) or Liquid glass (clearer, refracting edges in Chrome, tint adapts to the page beneath, contrast-checked); (2) cook-along grows into a guided mode: workout (rep pacer with adjustable gap, "slower/faster", sets and rest, form cue), breathing and meditation (the orb breathes; adjustable pauses; soft bell; gentle end), sleep wind-down (slower, softer, sleep timer); new sample page for each; engine finds timings on real pages; (3) WhatsApp: Android app on the roadmap; in Chrome the orb works on WhatsApp Web, and on private sites (chats, mail, banking) reads only the selection with the device's own voice.

**Next (old R2 text kept for history):** root `/` lands on `/site/news-en` and `/?sample=x` redirects to `/site/x`; real-looking styles for the 9 sample sites (content unchanged); one more detail pass on the screenshots; then R3 (`/read` page for your own link or text; About page), R4 (extension on the same overlay; AI judges), the voice QA with the key, E (deck, brief, video), F (tracker, learnings, housekeeping).

**How to run locally:** `python3 scripts/dev_server.py 8765` then open `http://127.0.0.1:8765/site/news-en`; checks: `python3 scripts/overlay_check.py http://127.0.0.1:8765`.
- 12 Dec 07:58 IST — Guided mode (R3a) done: one sequencer for cook, workout, breathing, meditation, sleep, steps. Workout rep pacer
  (down–hold–up from the page, else a labelled default; slower/faster and gap between reps, remembered per exercise; sets, rest,
  "last one" cue), breathing (orb and circle breathe; rounds), held stretches with sides, quiet pauses, sleep (softer, slower voice,
  15-min sleep timer with fade, quiet screen, no wake lock). Echo guard now ignores the narrator's own short lines. Samples:
  workout-en, breathing-en, sleep-hi. Checks: backend all pass; overlay 100/100 (adds O-guide workout/pace/breath/sleep, O-fit on 3 new sites).
- Budget: weekly usage 78% at 07:52 Sat; refreshes Sun 15:00 IST. Plan re-cut to fit (see the next entry).
- 12 Dec ~09:30 IST — R4 extension done: orb on every http(s) page via content scripts (host.js + the same overlay), quiet until
  tapped; API through the background worker; live DOM tagged before sending (anchors light real lines); hide per site / for an
  hour; toolbar shows and starts it (injects on old tabs); right-click Read selection; private pages (chats, mail, banking,
  sign-in pages) read only the selection with the device voice and send nothing. Side panel retired. scripts/ext_check.py
  8/8 locally; added to CI (bundled Chromium). Known gap: strict media-src sites use the device voice (BP38).
- Plan after the 78% budget note: AI-judge panel cut (his choice). Brief, README, deck, video handed to Antigravity
  (docs/ANTIGRAVITY_SUBMISSION.md, facts in docs/FACTS.md); Claude reviews its branch submission-pack and merges.
- 12 Dec ~10:45 IST — Guide card labels in Hindi/Marathi. CI green again (100/100 overlay, 8/8 extension) and deployed: the
  earlier CI failures were the test tool's click, not the product: a finger-like tap (page still, control really under the
  point) lands every time. Waiting on: the Gemini key block (then voice pick), Antigravity's submission-pack reply.
- Learnings to file in chunk F: (1) Playwright's locator.click on fixed shadow-DOM controls misfires on slow CI Chrome; tap at
  the control's centre after checking what is under it. (2) "Password box on screen = private" was too broad (news pages have
  sign-in boxes); private now means a sign-in page (password box and little text). (3) A blind text replace renamed an old
  helper into a second definition that silently overrode the new one; after scripted edits, check for duplicate definitions.
- 13 Dec ~03:50 IST — Night product fixes (`night/product`) done: completed all remaining P1 (0 strip `/help` link, 1 single `Speaker`
  with generation guards, 2 lock-screen playback + Media Session `stop` + outside-tap follow-only, 3 per-part voice order + caption labels,
  4 labelled `More` menu + `Parts` jump list + one-time hint, 5 compact 40vh/360px guide sheet + Minimise, 6 per-mode 8-step speed stepper
  with `preservesPitch`, 8 instant `Quick summary (no AI)` with live Gemini upgrade, 9 `/read` demo strip + local draft with Clear),
  all P2 (10 workout hold guidance + labelled `Suggested` defaults + `Save this routine`/`My routines`, 11 yoga-teacher breathing counts
  with `Count aloud` on + distinct tones + between-round line, 12 Web Audio sleep sounds Rain/Waves/Singing bowl + timer fade, 13 bookmark
  & resume per page, 14 `short-1`/`short-2` two-page turn sample, 15 `Clear` look with real bg luminance walk and WCAG AA >= 4.5:1),
  and P3 (16 `Night` & `News` presets, roadmap lines in `docs/FEATURE_MAP.md`). Items 0 backend/page and 7 were already merged on `main`
  by Claude and kept untouched. Gates: pytest 155/155, build/contrast pass, overlay 132/132, extension 8/8, secret scan clean. Left: merge
  `night/product` into `main` (Mohanish); optionally add `short-1`/`short-2` entries to `evals/gold_samples.json` (kept in
  `backend/tests/test_short_sample.py` per the do-not-edit rule on `evals/gold_samples.json`). Learnings: (1) Render immediately after
  updating `S.voiceLabel` before awaiting `audio.play()`, otherwise the pill caption briefly shows the previous part's voice name.
  (2) Playwright sync `page.route` callbacks block the Python loop if they sleep; measure in-page render latency with `performance.now()`.
  (3) Never use an unbounded `while` loop on async UI state in Playwright checks; bound every loop and verify button enabled state first.

- 13 Dec 04:45 IST (Claude): Gemini key stored and wired, but every call returns 402 (AI Studio prepay empty; no spend by his
  call); see docs/FACTS.md. Done on main: forum meta filter, /help + /api/suggest, branded plain pages, per-address limits on
  the real client address, unsized uploads refused, PR gate (.github/workflows/pr-check.yml), docs/PRODUCT_REVIEW.md.
  Antigravity: night/product (items 0-16) = PR #1, submission-pack = PR #2; both green on pr-check (132/132 orb, 8/8
  extension). Merge was blocked for Claude by auto mode: Mohanish merges #1 then #2 in the GitHub app. Tracker:
  round-20261213-sutradhar-night, 3 learnings, project "stealth" updated.
  Housekeeping to propose after submission (nothing deleted yet): keep video/clips and video/audio out of git (regenerable);
  remove the probe workflow once Gemini is funded; delete branches night/product and submission-pack after merge; on his
  Mac ~/Library/Caches/ms-playwright and the repo .venv are fine to keep for re-renders, remove after the video is final.
- 13 Dec 04:50 IST (Claude): PRs #1 and #2 merged by Mohanish (73a751d, 1f5dd3e) and deployed (test, 132 orb checks,
  8 extension checks, deploy all green). Live smoke now states "GEMINI: UNAVAILABLE" and checks basic mode, which must be
  right on every page (a smart/basic mix still fails). Found and fixed: the meta filter had changed the news byline, so the
  landing page's first part lost its stored Gemini clip; bylines are now kept word-for-word (only forum meta is dropped).
  Open for the 3 PM chat: (1) finds-led video direction and re-render (golden examples + Design finds in the tracker);
  (2) re-capture video scenes after the merged features (guide sheet, lock screen, breathing count); (3) YouTube upload
  (Unlisted) and submission/CHECKLIST.md walkthrough; (4) real-phone walkthrough on the S23; (5) housekeeping list above.
- 13 Dec 06:30 IST (Claude): Text-to-Speech switched on by Mohanish; Chirp 3 HD answers in en, hi, mr. Sample-page and
  guide-cue clips are now kept in storage in any voice (made once). Today's 500-clip voice allowance was used up by
  repeated warm-ups before that fix (resets at midnight IST); stored clips still play. Watchdog: live-watch runs the live
  smoke every 3 hours and emails on failure. Open: raise DAILY_TTS_CAP for today only with his yes (auto mode blocked it);
  finish the cue warm-up after the reset (or after the raise).
- 13 Dec ~16:30 IST (Claude, FIX_ROUND_3 A, branch fix3/a-audio): root cause of his breathing recording found: the pages'
  connect-src refuses fetch(blob:), so cue clips never decoded on the live site and every count was fetched and played
  late through the fallback path, which also stopped queued cues. Now: cues decode from the downloaded bytes, are trimmed
  of silence, all load before the first word ("Getting the voice ready... n of m", bounded 20 s; a failed cue alone uses
  the device voice), are scheduled only on the audio clock (10 ms in, 40 ms out, 0.15 s gap, never cut), short cues no
  longer duck the ambience, and the guide's sound plays through a real audio element with a -60 dB bed (what keeps
  reading pages alive with the screen off). Return after a suspend pauses and says where to continue. Desktop
  shortcuts: Space play/pause (next step when cooking), arrows next/previous. Checks O-cue-ready, O-cue-timing,
  O-cue-tail, O-cue-bus (60 s hidden, Slow 3G). Reviews from 3 AIs triaged in docs/REVIEWS.md.
- 13 Dec ~17:30 IST (Claude, FIX_ROUND_3 B, branch fix3/b-pages, stacked on A): root cause of "pages look like plain text":
  pages.css used role colour names that were never defined (only --sd-* exist), so fills, borders and buttons were blank
  on /about, /read, /help. Mapped; then a real top bar (Home + Sample sites, Your own link, About, Help us build it; 44 px;
  current page filled), fields with border, icon, placeholder, count and the primary button under them (disabled until
  input), desktop column and 3-across samples, 2x2 tabs and 2-across samples on phones, keyboard shortcuts on desktop.
  /about now answers the reviewers' judge questions honestly: who it's for, what built-in readers don't do, Basic vs
  Gemini today, where it works, data flow, safety and limits. Android share target to /read. Pill names Basic/Smart.
  Check O-pages (390, 1280, 1440).
- 13 Dec ~18:15 IST (Claude, FIX_ROUND_3 C, branch fix3/c-voice, stacked on B): why "Listening shows, nothing happens":
  "Listening" was shown the moment start() was called (before the mic opened), no words were ever shown (interim off),
  a phrase that wasn't a command did nothing silently, and every error except "blocked" (network, no mic) ended
  listening without a word. Now: real states, live words in the caption, "Heard X. Say next, wait, repeat or back",
  plain messages per error, bounded quiet restarts, and browsers without recognition get a note and the typed box.
  Checks O-voice-input (scripted recognizer: result, unknown, no-speech, network, unsupported). Real-phone check left
  for Mohanish: Android Chrome may still beep on each restart (browser behaviour).
- 13 Dec ~16:45 IST (Claude, FIX_ROUND_3 D, branch fix3/d-cook, stacked on C): "Cook with me" (renamed from Cook along):
  ingredients check, one step at a time waiting for next (voice, tap, Space), step timers started by the cook ("start",
  tap, Space), question chips answered only from the recipe, recap at the end. Video and deck scripts updated to the new
  label. Check O-cook/with-me.
- 13 Dec ~17:15 IST (Claude, QA pass, branch fix3/e-qa, stacked on D): every page and sample at 390, 1280, 1440 px: no
  sideways scroll, no console errors. Fixed: a mistyped address showed raw JSON (now a branded page with three ways
  forward; /api keeps JSON; test added); the sample-site strip was squeezed at 390 px (site picker empty, "Clear" cut);
  the pill caption wrapped past its top edge while the mic opened. Brief (docs/SUBMISSION.md build journey 5-6), judges'
  Q&A (WhatsApp route via Share), FACTS.md counts and Cook with me, video kicker and capture scripts updated.
  Open for Mohanish: merge #5-#9 in order; then on the Mac: capture + assemble the video, rebuild the deck, upload, submit
  (steps in submission/CHECKLIST.md). Parked for his yes: a free-tier Gemini key test (docs/REVIEWS.md P1).
- 13 Dec ~18:30 IST (Claude, branch fix3/f-alive): after his phone test (everything fixed except screen-lock play being
  hit-and-miss in normal Chrome and the Claude app browser): keep-alive switched to a looping audio file element; Liquid
  is the default look and no longer flips tone mid-page; the orb bounces on a first visit with a 3-card tour, then
  wiggles quietly. Full suite 156/156 locally. Note for him: the in-app browser of the Claude app may not allow
  background audio at all (a browser limit); Chrome is the route for screen-off listening.
- 13 Dec ~20:05 IST (Claude, PR #11, his yes): video narrate hit the daily voice cap (60 x 500 chars) at scene "looks"
  and lost its progress list. Narrate now reuses hash-named clips on disk, saves per scene, and has --silent-on-cap.
  With his approval the daily cap is 66 units (33,000 chars/day, about 990,000 in a 30-day month, still inside Chirp
  HD's 1M/month free tier), so the last three video lines can be voiced today. Note: guide lines built by the guide (not
  page text) are not stored and each costs a unit; worth storing sample-page guide lines after submission.
- 13 Dec ~21:15 IST (Claude, submission rework): video: phone frame replaced by a zoomed window (2.2x) that pans to the
  action (PAN_KEYS in video/make_video.py), recorded at 780x1688; "looks" scene cut; on-screen words rewritten around
  Shanta, Rahul and Priya; end card carries the positioning (bring readers back to what people write; better Google voices;
  PDFs and papers for students on the roadmap). Narration text unchanged, so narrate reuses stored clips (0 voice units).
  Deck rebuilt as 9 calm slides (Fraunces + Noto Sans, rules instead of cards; Q&A stays in submission/judges-qa.md),
  0.9 MB. /about lead and "Why we're building it" updated. Form text in submission/FORM.md.
