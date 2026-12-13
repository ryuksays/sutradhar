# Sutradhar: prototype brief and build journey (team RyuksOne)

## One line and why we build it
Sutradhar is a voice that reads any web page on the page itself: tap a glass orb, it asks what you want, then lights and reads the page's own words in English, Hindi and Marathi. We build it to help writers bring readers to their pages, removing the screen roadblock (tired eyes, busy hands, another language): readers get a calm storyteller, and site owners get more of their words heard.

## The problem
Web audio is still dictation. Screen readers read menus, ads and comments. Listen buttons read whole pages without asking, isolating one part, or guiding hands-free tasks.
- **Shanta, 68, low vision:** long news pages tire her eyes; needs big, calm controls.
- **Rahul, 34, cooking or working out:** hands busy; needs timers and rep pacing untouched.
- **Priya, 27, reads Hindi commuting:** wants her language, not translated English.

## What works today (built and live)
1. **Floating orb.** Quiet until tapped; drags to either edge (saved per site). Menu holds parts, speed, bookmarks, routines, presets (`Night`, `News`), looks and lock-screen toggle.
2. **Asks first.** Speaks topic, minutes and clutter skipped: Read it, instant Quick summary (labelled; upgrades to Gemini when on), One part, Guide mode, or Not now.
3. **Reads in place.** Lights each line, dims clutter and forum noise, scrolls ahead, turns multi-page stories, supports lock-screen controls and bookmarks.
4. **English, Hindi, Marathi.** Studio voice (`Kore`) plus Chrome voice commands (next, wait, repeat, back, summary) with echo guard.
5. **Compact guided mode.** Never covers the page (minimises to pill): Cook with me (ingredients check, one step at a time, timers the cook starts, question chips answered only from the recipe, recap); workout rep/hold pacer with saved routines; counted breathing; stretches; sleep wind-down with Rain/Waves/Bowl sounds and 15-minute fade-out.
6. **Three WCAG-checked looks.** Minimal glass, adaptive Liquid glass, and Clear outline (>=4.5:1 AA contrast).
7. **Chrome extension.** Same orb on desktop sites; strips scripts and password forms on-device. Private pages (WhatsApp Web, mail, banking, sign-in) read only selected text via device voice; nothing sent.
8. **Keeps going with the screen off.** Guide counts and cues are decoded before the session and scheduled on the audio clock through a playing media element; if the phone pauses anyway, it says where to continue.
9. **Never silent.** Basic mode backs up Gemini; voice runs live Gemini -> stored clips -> live Chirp 3 HD (`Kore`) -> device voice, stated aloud.

## How people will use it
- **Today:** web link in any phone or PC browser (incl. iPhone) for 14 samples, `/read` (link or local draft text), or `/help` (suggestions); unpacked Chrome extension on desktop Chrome/Chromium incl. WhatsApp Web.
- **Next (roadmap, not built):** Android app over any app (WhatsApp, news, PDFs); iPhone Safari Web Extension + Share-sheet action (iOS blocks floating overlays over other apps); desktop apps.

## Gemini and voice status today (13 Dec 2026)
- **Design:** `gemini-3.5-flash-lite` (`3.8-flash` fallback) returns verified part IDs — never rewriting words — plus labelled summaries and `gemini-3.8-flash-tts` speech.
- **Live status:** Gemini is blocked by billing today (Vertex new-account eligibility; AI Studio HTTP 402 zero prepay). Cloud Text-to-Speech is enabled: **Chirp 3 HD (`Kore` in `en-IN`, `hi-IN`, `mr-IN`)** is live, and all sample pages and guide cues are stored in Cloud Storage. New speech is capped at 30,000 chars/day (inside Chirp's 1M/month free tier, Rs 0 spend). Funding Gemini enables smart mode via one setting.

## Architecture
One Cloud Run FastAPI server (`asia-south1`, Mumbai) serves samples, `/read`, `/help`, and one Shadow DOM overlay shared with the extension. Fetches block private IPs and metadata, re-check redirects, and bound size/time. Pasted text is never stored. Daily caps, rate limits, breakers, an offline switch and a 3-hour watchdog guard the server.

## Results (CI and `qa-reports`)
- **Push gates:** 157 backend tests, 156 Chrome overlay checks (6 widths, 14 samples, 3 looks, guides, a11y), 8 extension checks, 17/17 live smoke.
- **Real-page evals:** 10/10 real sites passed in basic mode (EN/HI/MR Wikipedia, Python docs, Gutenberg, Wikibooks, Hindi story, essay, GOV.UK, HN).
- **Narrator QA (run 1, EN):** Kore scored 9.68/10 (1.0 fidelity).

## Build journey: what we learned
1. **Check deprecations first.** Gemini 2.5 TTS shuts down 18 Dec 2026; we chose 3.8 TTS and matching Chirp 3 HD `Kore`.
2. **Rebuild around the orb.** One Shadow DOM orb from `design/tokens.json` replaced an early reader site across web and extension.
3. **Never rewrite pages.** Verified IDs prevent hallucination and keep outputs tiny.
4. **Store fixed words, cap new ones.** Storing sample and cue clips cut cold latency and kept spend at Rs 0.
5. **A real phone beats every machine check (13 Dec).** Mohanish's S23 test found what 142 green checks missed: breathing counts clipped and drifting, pages that looked like plain text, and voice input that said "Listening" and did nothing. Root causes: the pages' security policy blocked decoding the stored cue clips (so every count was fetched late), page styles used colour names that were never defined, and the mic showed "Listening" before it was open. Each now has a fix and a check (cue timing under Slow 3G with the screen hidden, page controls at 390/1280/1440 px, a scripted microphone).
6. **Outside critique, triaged.** Three other AIs reviewed the live link and repo; every finding is logged with a verdict in `docs/REVIEWS.md`, and the honest answers (Basic vs Gemini today, where it works, data flow, limits) are on `/about`.

## Roadmap (not built)
Android floating orb over any app (WhatsApp); iPhone Safari extension + Share sheet; desktop apps; two-way voice (speak to write, Wispr-style, in the same orb); Gemini Live; on-device Gemma; character voices; story ambience; teaching mode; OCR; more Indian languages.

## Links
- Live: https://sutradhar-r4hz5pd4ra-el.a.run.app (`/about`, `/read`, `/help`)
- GitHub: https://github.com/ryuksays/sutradhar
- Video (YouTube Unlisted): ⟨TBD: upload sutradhar-demo.mp4⟩

## Demo video script (1:43, live `/api/tts`)
1. **0:00 Moments:** "Tired eyes at night, flour on your hands, or a crowded train in your own language. I'm Sutradhar. I read the page for you."
2. **0:13 News (`news-en`):** Tap orb -> Read it; stored clip reads lit line, skips clutter.
3. **0:28 Hindi (`article-hi`):** Stored Hindi clip reads lit line ("हिन्दी और मराठी में भी।").
4. **0:41 Recipe (`recipe-en`):** Compact cook sheet, timer, recipe cues.
5. **0:54 Workout (`workout-en`):** Rep pacer, Slower, gap, saved pace.
6. **1:09 Breathing (`breathing-en`):** Counted 4-7-8 breathing orb, sleep fade.
7. **1:22 Looks:** Minimal, Liquid, Clear glass, WCAG-checked.
8. **1:31 End card:** Live link, GitHub, Built with Google Gemini, `/help`.
