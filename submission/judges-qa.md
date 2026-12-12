# Sutradhar: Judges' Q&A

Every answer below comes strictly from `docs/FACTS.md`, `docs/DECISIONS.md` and `qa-reports`. Nothing listed as roadmap is claimed as built.

---

## Architecture

### 1. Isn't this just text-to-speech?
No: TTS dictates menus, ads and comments from top to bottom. Sutradhar understands the page first, asks what you want, lights each sentence in place, turns multi-page stories, and paces hands-free cooking, workouts and breathing.

### 2. How does one codebase power both the demo sites and the Chrome extension?
One Cloud Run FastAPI server (`asia-south1`, Mumbai) serves the demo pages and API, while a single Shadow DOM overlay script built from `design/tokens.json` runs on our sites, `/read`, and the Chrome extension with build-time WCAG contrast checks.

### 3. Why doesn't Sutradhar hallucinate or alter page text?
The server splits HTML into numbered segments and Gemini returns only verified segment IDs, sections and timings. Every reading word comes verbatim from the page; only optional Summary and One-part notes use Gemini's words, clearly labelled.

---

## Gemini (including today's bottleneck and fallback)

### 4. Which Gemini models do you use, and why not Gemini 2.5 TTS?
Page mapping uses `gemini-3.5-flash-lite` (fallback `gemini-3.8-flash`) and speech uses `gemini-3.8-flash-tts` (fallback `3.8-flash-lite-tts`). We avoided 2.5 TTS previews because they shut down 18 Dec 2026 during judging; all models are env-configurable.

### 5. Why is the live link running in basic mode right now?
Today's bottleneck is billing access, not code: Vertex AI refuses this new billing account for eligibility, and the AI Studio key returns HTTP 402 (zero prepaid credit; Cloud credits do not fund AI Studio). Funding either route enables smart mode and live voice via one setting.

### 6. What happens when Gemini is down, rate-limited, or over budget?
Sutradhar is never silent: page understanding falls back to rule-based basic mode (10/10 real sites passed), and voice follows live Gemini -> stored Gemini clips -> Chirp 3 HD -> device voice, stating every change aloud.

---

## Usefulness (who, which moment, why now)

### 7. Who is this for, and which moments matter most?
Shanta (68, low vision) reading cluttered news at night; Rahul (34) cooking or working out hands-free; and Priya (27) listening to Hindi or Marathi articles on her commute in her own language.

### 8. Why pick Sutradhar over Chrome Listen, Speechify, or a screen reader?
Screen readers read ads and menus; Chrome Listen reads whole articles without asking or pacing guides; Speechify costs ~$29/month ($139/year) and is English-first. Sutradhar adds ask-first control, guided modes, and EN/HI/MR support with a free core.

### 9. Why does it ask before reading instead of starting immediately?
Long pages often have sections you do not need or steps you want paced hands-free. Stating topic, listening time and skipped clutter upfront lets you pick full reading, a summary, one part, or guided mode first.

---

## Where it works today vs next

### 10. Where does Sutradhar work today?
The web link runs in any modern browser on Android, iPhone, Mac or PC with zero install (samples plus `/read` for any public link or text), and the unpacked Chrome extension puts the orb on any desktop site.

### 11. How does it reach WhatsApp?
Today the Chrome extension runs on desktop WhatsApp Web, treated as a private site: nothing is sent and only selected text is read with the device voice. Reading inside the mobile WhatsApp app requires our roadmap Android app (not yet built).

### 12. How will it work on iPhone apps?
Today iPhone users open the web link in Safari or any browser. Because Apple sandboxes third-party apps from floating over other apps, our planned iPhone route (roadmap) is a Safari Web Extension plus an iOS Share-sheet action.

### 13. Why would a website allow the orb?
Users install the Chrome extension locally like any accessibility tool, and Shadow DOM keeps it isolated from host CSS. In our planned Sites tier, publishers, government and education portals intentionally embed it for accessibility and audio engagement.

---

## Scope (built vs roadmap)

### 14. What is genuinely built and tested vs on the roadmap?
Built & live: floating orb, confirm card, on-page lighting, page turning, EN/HI/MR reading & voice commands, guided modes, two WCAG looks, Chrome extension, 255 CI checks. Roadmap (not built): Android/iPhone/desktop apps, Gemini Live, on-device Gemma, character voices, OCR, more languages.

---

## Scale and cost

### 15. How do you control AI cost at scale?
Public pages are understood once and cached by content hash, sample audio and guide cues are reused, and returning IDs keeps outputs tiny. Page maps cost a fraction of a cent and ~60 s clips ~$0.02 est., guarded by daily caps (300 maps / 500 clips -> <= ~$10/day).

### 16. How do you prevent regressions as the product grows?
Every push gates deployment on 147 backend tests, 100 Chrome overlay checks across 6 widths and 12 samples, and 8 extension checks. Post-deploy smoke tests, 10/10 real-page evals, and narrator QA commit reports to `qa-reports`.

---

## Privacy and security

### 17. What happens to pages and text a user reads?
Nothing leaves the page until you tap, and pasted text or extension HTML stays in memory only (never stored). The extension strips scripts and password forms on-device; private sites (WhatsApp Web, mail, banking) send nothing and use the device voice.

### 18. How do you protect the server from SSRF and abuse on /read?
Only HTTP/HTTPS on ports 80/443 without credentials is allowed; DNS resolves and verifies every IP is public on every redirect. Private networks and the cloud metadata server (`169.254.169.254`) are blocked and tested on every live smoke run.

---

## Business

### 19. How does Sutradhar make money? *(Plan, to be tested)*
Core stays free (web link and extension with browser/stored voices). Planned paid tiers: Plus for individuals (storyteller voice everywhere, synced routines/bookmarks, offline voices later) and Sites (per-site embed for publishers, government and education portals).

### 20. Why keep a free core if AI voice costs money?
The free core relies on rule-based basic mode, cached public page plans, and device or pre-warmed voices, keeping marginal cost near zero. Live storyteller voices and sync sit in Plus and Sites, where caching and daily caps keep costs predictable.
