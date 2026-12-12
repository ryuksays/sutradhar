# Sutradhar: prototype brief and build journey (team RyuksOne)

## One line
Sutradhar is a voice that reads any web page for you, on the page itself: a small glass orb you tap, it asks what you want, then reads the page's own words aloud while lighting each line, in English, Hindi and Marathi.

## The problem
Web audio is still dictation. Screen readers read menus, ads and comments. Built-in listen tools read whole pages without asking what you want, isolating one part, or guiding hands-free tasks.
- **Shanta, 68, low vision:** long news pages tire her eyes; needs big, calm controls.
- **Rahul, 34, cooking or working out:** hands busy; needs timers and rep pacing untouched.
- **Priya, 27, reads Hindi commuting:** wants her language, not translated English.

## What works today (built and live)
1. **Floating orb.** Quiet until tapped; drags to either edge (saved per site). Long-press opens look, speed, dim, page-turn and hands-free controls.
2. **Asks first.** Speaks topic, length and clutter skipped: Read it, Summary (labelled Gemini's words), One part, Guide mode, or Not now.
3. **Reads in place.** Lights each sentence, dims clutter, scrolls ahead, turns multi-page stories, supports lock-screen controls.
4. **English, Hindi, Marathi.** Reads and accepts Chrome voice commands (next, wait, repeat, back, summary) with echo guard.
5. **Guided mode from page words.** Cook timers with recipe check cues; workout rep pacer; breathing orb; stretches; sleep wind-down with 15-minute fade-out.
6. **Two WCAG-checked looks.** Minimal glass and adaptive Liquid glass; build fails on any contrast miss.
7. **Chrome extension.** Same orb on desktop sites; strips scripts and password forms on-device. Private pages (WhatsApp Web, mail, banking, sign-in) read only selected text via device voice and send nothing.
8. **Never silent.** Falls back from smart to basic mode, and live Gemini voice to stored Gemini clips, Chirp 3 HD, then device voice, stated aloud.

## How people will use it
- **Today:** web link in any phone or computer browser (incl. iPhone) for samples or `/read` on any public link or text; unpacked Chrome extension on desktop Chrome/Chromium for any site incl. WhatsApp Web.
- **Next (roadmap, not built):** Android app over any app (WhatsApp, news, PDFs); iPhone Safari Web Extension + Share-sheet action (iOS blocks floating overlays over other apps); desktop apps.

## How Gemini is used
- **Page map (`gemini-3.5-flash-lite` -> `gemini-3.8-flash`):** returns verified part IDs, sections, next link and guide timings. Never rewrites page words, preventing hallucination.
- **Summary & one part:** Gemini's words, labelled clearly.
- **Voice (`gemini-3.8-flash-tts` -> `gemini-3.8-flash-lite-tts`):** natural English, Hindi and Marathi narration.
- **Live status (13 Dec 2026):** Vertex AI refuses this billing account for eligibility, and the AI Studio key returns HTTP 402 (prepaid credit zero; Cloud credits do not fund AI Studio). The live link runs basic mode with stored Gemini sample clips where cached. Funding either route enables smart mode and live voice via one setting.

## Architecture
One Cloud Run FastAPI server (`asia-south1`, Mumbai) serves sample sites, `/read`, and one Shadow DOM overlay shared with the extension. Fetches block private IPs and cloud metadata, re-check redirects, and bound size/time. Plans and sample audio cache cleanly; pasted text is never stored. Daily caps, rate limits, circuit breakers and an offline switch guard costs.

## Results (CI and `qa-reports`)
- **Push gates:** 147 server tests, 100 Chrome overlay checks (6 widths, 12 samples, guided modes, accessibility, both looks), 8 extension checks.
- **Real-page evals:** 10/10 real sites passed in basic mode (EN/HI/MR Wikipedia, Python docs, Gutenberg, Wikibooks, Hindi story, essay, GOV.UK, Hacker News).
- **Narrator QA (run 1, EN):** Kore scored 9.68/10 (1.0 fidelity) before Vertex blocks stopped other candidates.

## Build journey: what we learned
1. **Check deprecations first.** Gemini 2.5 TTS shuts down 18 Dec 2026 during judging; we built on 3.8 TTS.
2. **Rebuild around the orb.** Early feedback found a reader site amateur; one Shadow DOM orb from `design/tokens.json` unified demo and extension.
3. **Never rewrite pages.** Verified IDs prevent hallucination and keep outputs tiny.
4. **Make fallbacks real.** Basic mode passing 10/10 real sites turns outages into graceful fallback.
5. **Guard edge cases.** Finger-tap tests, narrow sign-in detection and SSRF checks caught real bugs early.

## Roadmap (not built)
Android floating orb over any app (WhatsApp); iPhone Safari extension + Share sheet; desktop apps; Gemini Live; on-device Gemma; character voices; images/PDFs; more Indian languages.

## Links
- Live prototype: https://sutradhar-r4hz5pd4ra-el.a.run.app (`/about`, `/read`)
- GitHub: https://github.com/ryuksays/sutradhar
- Demo video (YouTube Unlisted): ⟨TBD: upload submission/sutradhar-demo.mp4⟩

## Demo video script (target 1:45)
1. **0:00 Moments:** "Tired eyes at night. Flour on your hands. A crowded train in your language. I'm Sutradhar. I read the page for you."
2. **0:14 News (`news-en`):** Tap orb -> Read it. Stored Gemini clip reads first lit line. Caption: "Asks first, reads the page, skips clutter."
3. **0:30 Hindi (`article-hi`):** Stored Gemini Hindi clip reads lit line. Caption: "Hindi and Marathi too."
4. **0:44 Recipe (`recipe-en`):** "Hands busy? Say next, wait or repeat. I keep time and tell you what to check, in the recipe's own words."
5. **1:00 Workout (`workout-en`):** "Working out? I pace every rep. Say slower or widen the gap. I remember your pace."
6. **1:16 Breathing (`breathing-en`):** "Breathing and sleep get a calmer voice, a breathing orb, and a sleep timer."
7. **1:28 Look switch:** "Minimal or liquid glass. Always readable."
8. **1:36 End card:** "Gemini finds what matters. I read the page's own words. Try me below." Live link, GitHub, Built with Google Gemini, `<live link>/help`.
