# Sutradhar: Judges' Q&A

Every answer below comes strictly from `docs/FACTS.md`, `docs/DECISIONS.md`, `docs/PRODUCT_REVIEW.md` and `qa-reports`. Nothing listed as roadmap is claimed as built.

---

## Architecture

### 1. Isn't this just text-to-speech?
No: TTS dictates menus, ads and comments from top to bottom. Sutradhar understands the page first, asks what you want, lights each sentence in place, turns multi-page stories, and paces hands-free cooking, workouts and breathing from compact sheets.

### 2. How does one codebase power both the demo sites and the Chrome extension?
One Cloud Run FastAPI server (`asia-south1`, Mumbai) serves 14 demo sites, `/read`, `/help` and the API, while one Shadow DOM overlay built from `design/tokens.json` runs on web and Chrome extension with build-time WCAG AA contrast checks across Minimal, Liquid and Clear looks.

### 3. Why doesn't Sutradhar hallucinate or alter page text?
The server splits HTML into numbered segments and Gemini returns only verified segment IDs, sections and timings. Every reading word comes verbatim from the page; Quick summary uses verbatim first sentences, and Gemini summaries are explicitly labelled.

---

## Gemini (including today's bottleneck and fallback)

### 4. Which Gemini models do you use, and why not Gemini 2.5 TTS?
Page mapping uses `gemini-3.5-flash-lite` (fallback `gemini-3.8-flash`) and speech targets `gemini-3.8-flash-tts` (fallback `3.8-flash-lite-tts`). We avoided 2.5 TTS previews because they shut down 18 Dec 2026 during judging; all model IDs are env-configurable.

### 5. What is live on the judges' link today for Gemini vs voice?
Gemini calls are currently blocked by billing (Vertex AI new-account eligibility gate; AI Studio HTTP 402 zero prepaid credit), so page mapping runs in basic mode today. Cloud Text-to-Speech is enabled: **Google Chirp 3 HD (`Kore` in `en-IN`, `hi-IN`, `mr-IN`)** is live, and all sample pages and guide cues are pre-stored in Cloud Storage.

### 6. What happens when Gemini or a voice service is down or capped?
Sutradhar is never silent: page mapping falls back to rule-based basic mode (10/10 real sites passed), and speech follows live Gemini -> stored Gemini/Chirp clips -> live Chirp 3 HD (`Kore`) -> device browser voice, naming the active voice clearly in the pill caption.

---

## Usefulness (who, which moment, why now)

### 7. Who is this for, and why build it now?
For readers: Shanta (68, low vision) reading news at night, Rahul (34) cooking or working out hands-free, and Priya (27) commuting with Hindi or Marathi articles. For writers and site owners: removing the screen roadblock brings readers back so more of their words are heard.

### 8. Why pick Sutradhar over Chrome Listen, Speechify, or a screen reader?
Screen readers dictate every menu and ad; Chrome Listen is free across 25 languages but reads whole articles without asking or guiding tasks; Speechify costs ~$29/month ($139/year) and is English-first. Sutradhar combines ask-first control, compact guided modes, and EN/HI/MR support with a free core.

### 9. Why does it ask before reading instead of starting immediately?
Long pages often have sections you do not need or routines you want paced step by step. Stating topic, listening time and skipped clutter upfront lets you pick full reading, an instant summary, one part, or guided mode before committing time.

---

## Where it works today vs next

### 10. Where does Sutradhar work today?
The web link runs in any modern browser on Android, iPhone, Mac or PC with zero install (14 samples, `/read` for any public link or local-only draft text, `/help` for feedback), and the unpacked Chrome extension puts the orb on any desktop site.

### 11. How does it reach WhatsApp?
Today the Chrome extension works on desktop WhatsApp Web, treated as a private site: nothing is sent to any server and only selected text is read with the device voice. On Android the first route is the Share menu: share a link or text from WhatsApp to Sutradhar and it opens in `/read` (the web app registers as a share target once Chrome installs it). A floating orb over other apps is a later step, and only within what Android and Play policy allow for accessibility tools; we will not build on reading other apps' screens without that.

### 12. How will it work on iPhone apps?
Today iPhone users open the web link in Safari or any browser. Because Apple sandboxes third-party apps from floating over other apps, our planned iPhone route (roadmap) is a Safari Web Extension plus an iOS Share-sheet action.

### 13. Why would a website allow the orb?
Individuals install the Chrome extension locally like any accessibility reader, isolated via Shadow DOM. Under our planned Sites tier, writers, publishers, government and education portals intentionally embed one script so visitors who cannot read a screen still hear their words.

---

## Scope (built vs roadmap)

### 14. What is genuinely built and tested vs on the roadmap?
Built & live: orb, ask-first card, in-page lighting, page turning, bookmarks, EN/HI/MR `Kore` voice & commands, compact guides (cook, workout, counted breathing, sleep sounds), 3 WCAG looks, presets, extension, 296 CI checks. Roadmap (not built): Android/iPhone/desktop apps, two-way voice (speak to write), Gemini Live, on-device Gemma, character voices, OCR.

---

## Scale and cost

### 15. How do you control AI and voice cost at scale?
Sample pages and fixed guide cues are stored once in Cloud Storage and never billed twice or counted against limits. New speech is capped at 1,500 clips and 33,000 characters/day (~990k in a 30-day month, inside Chirp 3 HD's 1M/month free tier -> Rs 0 spend); when Gemini is funded, maps cost <1 cent and ~60 s clips ~$0.02 est.

### 16. How do you prevent regressions as the product grows?
Every push gates deployment on 157 backend tests, 156 real-Chrome overlay checks across 6 widths and 14 samples, and 8 extension checks, followed by 17/17 live smoke checks and a 3-hour `live-watch` smoke alert writing to `qa-reports`.

---

## Privacy and security

### 17. What happens to pages, bookmarks and text a user reads?
Nothing leaves the page until tapped; pasted text and extension HTML stay in server memory only (never stored), while bookmarks, saved routines and `/read` drafts stay in device `localStorage` with a Clear button. Private sites (WhatsApp Web, mail, banking) send nothing at all.

### 18. How do you protect the server from SSRF and abuse on /read?
Only HTTP/HTTPS on ports 80/443 without credentials is allowed; DNS resolves and verifies every IP is public on every redirect, blocking private networks and `169.254.169.254` (tested live on every deploy), alongside unsized-upload rejection and real-client-IP rate limits.

---

## Business

### 19. How does Sutradhar make money? *(Plan, to be tested)*
Core stays free (web link and extension with stored/browser voices, zero ads, no data selling). Paid hypotheses: **Sites** (publishers, education and government portals pay per site/month so more readers finish their pages) and **Plus** (individuals get storyteller voice everywhere, synced routines/bookmarks, offline voices later).

### 20. Why do unit economics improve as a site gets popular?
Under the Sites model, a published article is segmented once and its audio is shared across every listener on that site, so cost per listen drops toward zero as readership grows, while Core users carry near-zero marginal cost.
