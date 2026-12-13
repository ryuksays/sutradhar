# Sutradhar: fact sheet (single source for the brief, README, deck and video)

Rule: claim only what is under "Built and live". Anything else is "In progress" or "Roadmap" and must be labelled so.
Numbers come only from this file or from report files in the repo (branch `qa-reports`). No invented statistics.
Updated: 13 Dec 2026, 16:30 IST (Claude; fix round 3). Team: RyuksOne (Mohanish Ingole).

## Links
- Live (judges' link): https://sutradhar-r4hz5pd4ra-el.a.run.app (opens a sample news site with the orb on it)
- About and all samples: https://sutradhar-r4hz5pd4ra-el.a.run.app/about
- Any public link: https://sutradhar-r4hz5pd4ra-el.a.run.app/read?url=<page address>
- Code: https://github.com/ryuksays/sutradhar (public)

## One line
Sutradhar is a voice that reads any web page for you, on the page itself: a small glass orb you tap, it asks what you want,
then reads the page's own words aloud while lighting each line, in English, Hindi and Marathi.

## Who it is for (the three people we designed for)
- Shanta, 68, low vision: long news pages are tiring; needs big, calm controls and nothing confusing.
- Rahul, 34, cooking or working out: hands busy, needs steps and timing without touching the phone.
- Priya, 27, reads Hindi on her commute: wants her language, not a translated English voice.

## Built and live
1. The orb. A floating glass orb sits on the page. Nothing is sent anywhere until you tap it. Drag it to either edge; its place is
   remembered per site. Long-press (or right-click) opens a small menu: read this page, look, speed, dim, turn pages, hands-free.
2. Asks before reading. "This is about X. About N minutes." Choices: Read it, Summary (clearly labelled as Gemini's words),
   One part (say or type what you want, e.g. "just the ingredients"), a guide button when the page is a how-to, Not now.
   It also says how many clutter parts it will skip.
3. Reads on the page itself. The sentence being read is lit on the real page; ads, comments, menus and footers are dimmed and
   skipped; the page scrolls ahead so the lit line is never under the controls. Lock-screen controls work on phones.
4. Pages that continue. On multi-page stories it turns to the next page and carries on by itself.
5. Three languages. English, Hindi and Marathi pages are read in their own language; voice commands work in all three
   (Chrome): next, wait, repeat, back, summary, and more. The narrator's own voice is ignored by the mic (echo guard).
6. Guided mode, from the page's own words (the timings are read from the page text; where a page gives none, a default is
   shown as a default and can be changed):
   - Cook with me: "Have you got everything?" first, then one step at a time, waiting for "next" (voice, tap or Space). When
     a step says "3 minutes", the cook starts that timer by saying "start" or tapping; when it ends: "3 minutes are up.
     Check: until the onion turns soft", using the recipe's own words. Question chips ("How much salt?", "What's next?",
     "Set a timer for 5 minutes", "What can I use instead of ...?") answer only from the recipe; if it doesn't say: "The
     recipe doesn't say; I'd rather not guess." A recap at the end. Screen stays awake; keeps going with the screen off.
   - Workout: a rep pacer from the page's tempo (e.g. down 2 s, hold 1 s, up 1 s), sets and rest, "last one" with the page's
     form cue. Slower/faster by voice or buttons, and an adjustable gap between reps; your pace is remembered for that exercise.
   - Breathing: in, hold, out from the page (e.g. 4-7-8); the orb and a circle breathe with you; rounds counted.
   - Held stretches with "switch sides"; meditation pauses.
   - Sleep wind-down: slower, softer voice that gets quieter, a 15-minute sleep timer that fades out, a dimmed screen, and the
     screen is allowed to sleep.
7. Three looks: Minimal glass, Liquid glass (clear glass with a refracting edge in Chrome; its tint follows the page, light or
   dark) and Clear (see-through, text contrast kept at WCAG AA 4.5:1). Every colour pair passes WCAG contrast checks at build time; reduced motion and high-contrast modes are respected.
8. Never silent. If Gemini is busy, basic mode (fixed rules, no AI) still finds the content. Voice falls back from the Gemini
   voice to a Google Chirp 3 HD voice to the browser's own voice; each change is said on screen in plain words.
9. Privacy and safety. Nothing leaves the page until you tap. Text you paste is never cached. Pages are fetched safely (private
   addresses and the cloud metadata server are blocked; every redirect re-checked; size and time bounded). Per-user limits,
   a daily spend cap, circuit breakers and a one-switch offline mode.

10. Chrome extension (built 12 Dec; 8 of 8 extension checks pass): the same orb on every web page, quiet until tapped;
    hide it on a site or for an hour; the toolbar button shows it again; right-click "Read selection". The page is cleaned on
    the device before sending (no scripts, media, hidden parts, or forms with passwords). On private pages (WhatsApp Web, mail,
    banking, sign-in pages) it reads only the text you select, with the device's own voice, and sends nothing. On the few sites
    that forbid outside audio, the device voice reads instead of the storyteller voice.
    Install: download the repo (GitHub, Code, Download ZIP), open chrome://extensions, turn on Developer mode, Load unpacked,
    choose the `extension` folder.

## How Gemini is used
- Page map: the server splits a page into numbered parts; Gemini returns only part IDs (what to read, what to skip, sections,
  next page, ingredients and steps with their timings and "check" words). It never rewrites the page: the page's own words
  are read, so there is nothing to hallucinate. Every ID and check phrase is verified against the page.
- Summary and "one part" requests: Gemini's words, labelled as such.
- Voice: Gemini text-to-speech, a warm male storyteller voice (being chosen on 12 Dec; the key goes in Secret Manager, never in
  the repo or the browser).

## Engineering (numbers as of 12 Dec 08:30 IST)
- FastAPI server on Google Cloud Run (Mumbai, asia-south1); one overlay script used by the demo sites, the reader page and the
  Chrome extension (shadow DOM, works under strict page security policies).
- Every push (13 Dec): 157 server tests + 156 overlay checks + 8 extension checks in real Chrome (phone and desktop: layout at 6 widths, every sample site,
  reading, page turning, cook-along, workout, breathing, sleep, offline, keyboard, reduced motion, both looks), then deploy,
  then live checks and real-page evals; reports are written back to the repo (branch qa-reports).
- Design tokens in one file (design/tokens.json); the build fails on any contrast miss.

## In progress (Claude, ready by Sun 13 Dec, 3 PM IST): say "in progress" until FACTS.md moves it up
- Final Gemini voice choice; smart mode live on the judges' link.

## Roadmap (not built)
Android app with the orb over any app (WhatsApp and others); Gemini Live for natural back-and-forth; on-device Gemma so pages
never leave the phone; a different voice per character in stories; reading text in images and PDFs; more Indian languages.

## Words to avoid
No "revolutionary", "seamless", "cutting-edge", "AI-powered" as filler. No invented user counts or market sizes.
If a team bio is shown: Mohanish Ingole, 10+ years in paid media. Never call his IIM Ahmedabad course an MBA.


## Added 13 Dec 2026 (Claude; sources named on each line)
- Gemini status on the live link: Google refuses Gemini calls on Vertex AI for this new billing account ("Access requires an
  eligible paid billing account in a supported region"), seen in qa-reports history/20261211T2222Z-cee120c-voice.md and every
  live smoke since. So the live link runs in basic mode (no AI page understanding) and plays stored Gemini voice clips where
  they exist, else the next voice. Fix in progress: a Gemini API key (AI Studio) as a stopgap; Vertex without a key is the target.
- Voice order (backend/app/main.py /api/tts, overlay): live Gemini voice, stored Gemini clips, Chirp 3 HD (Cloud
  Text-to-Speech), then the device's own voice. Each fallback is said out loud. Nothing is ever silent.
- Where it works TODAY: the web link in any modern browser on Android, iPhone, Mac or PC (sample sites, and /read for your
  own link or text); the Chrome extension (desktop Chrome and other Chromium browsers) puts the orb on any site, including
  WhatsApp Web, where private pages are read from your selection only, with the device voice, and nothing is sent.
- NEXT (roadmap, not built): an Android app with a floating orb over any app (WhatsApp, news apps, PDFs), then iPhone (Apple
  does not let apps float over other apps, so: a Safari extension and a Share-sheet action; verify against Apple docs before
  stating), desktop apps, more Indian languages, on-device models (Gemma), a voice per character, soft sounds under stories,
  a teaching mode.
- Limits: the Chrome extension cannot run on Chrome for Android (no extensions there); on phones the web link and the future
  app are the routes.
- Gemini status, 13 Dec 02:10 IST (probe: .github/workflows/gemini_probe.yml, run 49022253627): the stored Gemini API key
  is valid and lists the models we use, but every call returns HTTP 402 "Your prepayment credits are depleted": the Gemini API
  on this project bills from AI Studio prepaid credit, which is zero; the hackathon's $100 Google Cloud credits do not fund it.
  Vertex AI refuses for billing eligibility. So today's bottleneck is billing access to Gemini, not the code: the same server
  switches to smart mode and the live storyteller voice the moment either route is funded (one setting, no code change).
- Voice, 13 Dec 05:10 IST (probes: gemini-probe and cue-inventory workflows): no guide cue ("Breathe in", counts, "Down/Up")
  has a stored Gemini clip, so guided modes speak with the device voice today. Chirp 3 HD (Google Cloud Text-to-Speech, Kore
  voice in en-IN, hi-IN, mr-IN) is refused only because the Text-to-Speech API is not enabled on the project (403). Enabling
  it puts a studio-quality voice on every page and cue, paid from the hackathon's Google Cloud credits, inside the daily caps.
