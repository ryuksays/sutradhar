# Night task A for Antigravity: Sutradhar product fixes (13 Dec 2026, 02:00 to 08:30 IST)

You are fixing and finishing the Sutradhar overlay before a hackathon submission (Hack2skill "Build with Google Gemini",
submit by 9 PM IST today). Mohanish is asleep; Claude may be out of usage. Work alone, in saved chunks, and leave a branch
he can merge from his phone in the morning. Another Antigravity agent works on the submission pack in a separate worktree
(docs/ANTIGRAVITY_SUBMISSION.md); never touch its files.

## Read first (in this order, before any code)
1. docs/HANDOVER.md (whole file), docs/EXPERIENCE_SPEC.md, docs/FEATURE_MAP.md, docs/BREAKING_POINTS.md.
2. docs/design/DESIGN_CONSTITUTION_CORE.md and design/tokens.json. Every colour, size, radius, motion value comes from
   tokens.json; scripts/build_overlay.py builds web/overlay/sutradhar.js and extension/sutradhar.js and fails on any
   contrast miss. Never edit the built files by hand: edit overlay/src/ and rebuild.
3. scripts/overlay_check.py and scripts/ext_check.py: the gates. Every fix below adds or extends a check there.

## Vision to hold
Sutradhar is a glass bead on a thread that floats over any page and reads it to you like a storyteller, on the page itself.
It must feel calm, smart and finished: it never talks over itself, never stops when you lock the phone, never covers what
you came to see, and you always know where the controls are. Simple yet best; obsessive detail; nothing silent, nothing fake.

## Rules (never break)
- Branch `night/product` from the latest `main`. Never push to main, never deploy, never touch Google Cloud, GitHub
  settings or secrets. Only Mohanish merges.
- Files you may change: overlay/src/, backend/app/segmenter.py, backend/app/pagemap.py, backend/app/main.py (sample list and
  summary only), backend/tests/, samples/, evals/gold_samples.json, scripts/overlay_check.py, scripts/ext_check.py,
  scripts/build_overlay.py, design/tokens.json, web/ (built files and pages), extension/ (built files only),
  docs/EXPERIENCE_SPEC.md, docs/FEATURE_MAP.md, docs/BREAKING_POINTS.md, docs/HANDOVER.md (section 8 log only).
- Reliability: NASA JPL Power of 10 and Google SRE practice. Bounded loops and timers, every promise and timer cleaned up on
  stop, explicit errors in plain words (what happened, why, what next), no silent catch, idempotent render (Layout Laws in
  the constitution), reduced motion respected, keyboard and screen reader names on every control, 44 px targets (48 on touch).
- Privacy: nothing a user pastes or reads leaves the device except the page text sent to our own server, which keeps nothing.
  Anything saved (bookmarks, routines, settings, drafts) stays on the device (localStorage) with a visible way to clear it.
- Never fabricate: default values the page does not give (reps, sets) are labelled "Suggested" in words, never presented as
  the page's.
- Pre-approved installs (only these; anything else: write it in your report and skip that item): a Python venv at .venv with
  `pip install -r backend/requirements-dev.txt`, `pip install playwright` and `python -m playwright install chromium`.
- Commit after each item with all gates green; push the branch after each commit, so a stop loses nothing.
- After every scripted edit, search overlay/src for duplicate function definitions (a known past bug).

## Gates (all must pass before every push)
```
cd backend && python -m pytest -q && cd ..
python3 scripts/build_overlay.py
python3 scripts/dev_server.py 8765 &   # then:
python3 scripts/overlay_check.py http://127.0.0.1:8765
python3 scripts/ext_check.py
python3 evals/run_evals.py --gold     # if this flag does not exist, run the gold-sample check the way CI does (.github/workflows/ci.yml)
```
If a gate fails, fix the cause (name it: source, pathway, sink), never loosen a check to pass.

## Work list, in priority order (P1 first; do not start P2 until every P1 is pushed green)

### P1: trust and control (must ship)
0. "Help us build it" page. New page /help (linked from the demo strip, /about and the end of every reading): what
   Sutradhar is for, what is built vs next (from docs/FACTS.md), and a short form: "What should Sutradhar do next?" (up to
   1,500 characters, optional name, no email asked). POST /api/suggest validates, rate-limits per IP (reuse the limiter),
   caps 200 a day, and stores each suggestion as one JSON object in the configured cache bucket under suggestions/YYYY-MM-DD/
   (if no bucket is configured, write it as one structured log line with event "suggestion"). Never shows other people's
   suggestions. Thank-you state, error state (what happened, why, what next), offline state. Backend tests for valid, too
   long, empty, rate limit and cap. Allowed files for this item: backend/app/main.py, backend/tests/, web/help.html.
1. One voice at a time. Story pages (story-1) and Hindi pages start with two overlapping voices. Make one Speaker own all
   output: before anything starts, stop every other source (audio element pause and reset, speechSynthesis.cancel()); every
   async result carries a generation number and is dropped if stale. Check O-onevoice: instrument play() and speak() in the
   test page and assert at most one active source through confirm line, first part, page turn, pause/play, skip, on story-1,
   article-hi and news-en.
2. Keeps playing when the phone locks or you tap elsewhere. Today it pauses on lock and on a tap outside the pill. Play all
   server audio (cached Gemini clips, live Gemini, Chirp) through one HTMLAudioElement, set Media Session metadata and
   handlers (play, pause, previoustrack, nexttrack, stop) so lock-screen controls work. Remove any pause on blur,
   visibilitychange or outside tap. A user scroll or tap only stops the page from following; the existing "back to the voice"
   chip returns. Menu setting "Keep reading when the screen locks", on by default; off pauses on lock. With the device voice
   (last fallback), browsers stop speech on lock: say so once in a toast ("Your phone's own voice stops when the screen locks.
   The storyteller voice keeps going.").
3. Voice order, best first, and say which one is speaking: live Gemini voice, then the stored Gemini clips (the smooth voice
   Mohanish liked on page 1), then Chirp 3 HD, then the device voice only when nothing else answers. Decide per part, so one
   failed part does not drop the whole page to the device voice; retry the better voice on the next part. Caption shows the
   voice name in words.
4. Controls while reading. Once reading starts you cannot reach the step list, restart or next page. The pill's menu (one
   labelled "More" control, not a row of buttons) holds: Read from the start, Parts (jump to any part or section), Next page /
   Previous page, Speed, Follow the voice on the page (on by default; off = no highlight scroll), Look, Keep reading when
   locked, Bookmark here, Stop. First time the pill appears, a one-line hint points at More, once.
5. Guide cards never cover the page. The cook/workout/breathing card fills the screen with no way to shrink it. Make it a
   compact sheet (max 40% of the screen height on phones, 360 px wide on desktop, page visible and scrollable behind it) with
   Minimise: the pill keeps the step name and the timer; tap to open again.
6. Speed per mode. Reading speed now leaks into workout and breathing. Keep separate speeds: reading, and each guide type
   (remembered per exercise as today). Speed control: a stepper with 0.75, 0.9, 1, 1.15, 1.3, 1.5, 1.75, 2 and the value in
   words ("1.15x, a little faster"); audio uses playbackRate with preservesPitch.
7. Skip forum noise. On forum-en it reads "asked 2 days ago", "viewed 1,204 times". In the segmenter (basic mode) and the
   Gemini prompt rules: drop view counts, vote counts, "asked/answered/edited/modified <time> ago", share/flag/follow lines,
   badges; keep the author's name; read the publication date only when the setting "Read dates" is on (off by default). Add
   backend tests and update evals/gold_samples.json for forum-en and news-en; every existing eval must still pass.
8. Summary that answers at once. Today Summary fails without Gemini and lags. Show an instant "Quick summary (no AI)": the
   first sentence of each section in the page's own words, labelled so; when Gemini answers, replace it with "Gemini's
   summary" (labelled). No spinner longer than 300 ms without words.
9. "Read your own link or text" page (/read): it traps you (no way back to the samples). Add the same demo strip navigation
   as the sample sites. Text you paste is kept only on this device as a draft with a Clear button and the line "Kept on this
   device only. Our server reads it and keeps nothing." (check main.py really keeps nothing; if it does keep anything, stop
   and report).

### P2: guided modes that feel like a real teacher
10. Workout guidance. During a timed hold (e.g. 30 s) it is silent and says nothing about what to do. Speak the instruction
    for the step (page's words, else a short labelled default), show reps, sets and rounds (page's numbers, else "Suggested:
    3 sets of 10, 30 s rest", labelled), count the last 5 seconds softly, and say what comes next. "Save this routine" keeps
    the routine on the device; "My routines" in the menu starts it on any day, even without the page.
11. Breathing like a yoga teacher. The timer runs in silence. Soft spoken count ("in, 2, 3, 4", "hold", "out, 2, 3, 4, 5, 6,
    7, 8") with the setting "Count aloud" (on by default); a soft distinct tone for in, hold and out (Web Audio, synthesised,
    no files); a short calm line between rounds ("Good. Once more."). Same voice as reading.
12. Sleep sounds. Sleep mode gains "Sound": Off, Rain, Waves, Singing bowl, made with Web Audio (noise and filters, a
    synthesised bowl), no files and no licences; volume; fades out with the sleep timer.
13. Bookmark and resume. "Bookmark here" in the menu; on return to the same page: "Continue from part 7?" (Continue / From
    the start). Saved on the device, per page address, cleared from the menu.
14. A short page-turn sample. New two-page sample (short-1, short-2): two short pages of an original story (write it; about
    120 words each, English). The confirm line, then reading, then "Turning to the next page…", then page 2. Add it to the
    sample list and demo strip, tag it like the others, add gold answers and an O-turning check on it.
15. A clear look. Besides Minimal and Liquid, add "Clear": no tint or blur, just the outline, with text colour chosen from the
    real colour under the orb and pill (walk the page's background colours; pick light or dark text and a hairline backing
    so text meets WCAG AA 4.5:1). Check it on all sample sites, light and dark.

### P3 (only if all P2 are pushed green)
16. Listening presets in the menu: "Night" (0.9x, softer, page dimmed, warm highlight) and "News" (skips datelines and
    bylines except the author, reads headlines first). Defaults unchanged.
Not tonight (write them as roadmap lines in docs/FEATURE_MAP.md): soft sounds under stories, a teaching mode.

## Already done by Claude (do not redo)
Gemini answers nothing today (billing: docs/FACTS.md). Build and test with the stored Gemini clips and the fallbacks; never
fake a Gemini result.
Items 0 and 7 are DONE by Claude on main (commits 1a97e13 help page + /api/suggest, and the forum meta filter). Your only
part of item 0: add a "Help us build it" link to /help in the demo strip in overlay/src/overlay.js (the SITES select and
the links row, next to About). Skip the rest of both; never edit
backend/app/segmenter.py, backend/app/main.py, web/help.html or evals/gold_samples.json. Before each push: git pull --rebase origin main.
The server was switched to the Gemini key at 01:55 IST (deploy/gcp.env, deploy/service.env). Never touch deploy/.

## Change safety (every item)
Each change adds or updates its row in docs/BREAKING_POINTS.md (what it touches, what could break, the check that proves it
did not). A feature that cannot be proven safe tonight ships switched off behind a setting, default unchanged.

## When you finish or stop
1. Update docs/HANDOVER.md section 8 with one entry: what changed, gates passed, what is left, learnings (at most 3).
2. Push. Then write the morning message for Mohanish (below).

## Reply format (to Mohanish; he may paste it to Claude)
Plain text, compact, no tables. If longer than one screen, send numbered parts ("PART 1 of N"), each in one copy-ready
block, and wait for "next" between parts. Include: branch and last commit hash; the merge link
https://github.com/ryuksays/sutradhar/compare/main...night/product ; each item 1 to 16 as Done, Partial (what is missing)
or Not started; every gate result with its count (e.g. overlay 112/112); anything you could not do and why; clutter you
created outside the repo.
