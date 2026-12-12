# Sutradhar: Judges' Q&A

Every answer below comes strictly from `docs/FACTS.md`, `docs/DECISIONS.md` and `qa-reports`. Nothing listed as roadmap is claimed as built.

---

## Architecture

### 1. Isn't this just text-to-speech?
No: ordinary TTS dictates a whole page from top to bottom. Sutradhar understands the page's structure first, asks what you want (full read, labelled summary, one part, or guided mode), skips clutter while lighting each sentence on the real page, turns multi-page stories, and paces hands-free routines like cooking, workouts and breathing using the page's own cues.

### 2. How does one codebase power both the demo sites and the Chrome extension?
One FastAPI server on Google Cloud Run (`asia-south1`, Mumbai) serves both the demo pages and the API, while a single Shadow DOM overlay script built from `design/tokens.json` runs on our sample sites, on `/read`, and inside the Chrome extension. Shadow DOM isolates styles and works under strict page security policies, and the build fails automatically if any colour pair misses WCAG contrast.

### 3. Why doesn't Sutradhar hallucinate or alter page text?
The server splits each page into numbered segments, and Gemini returns only segment IDs (what to read, what to skip, next-page link, sections, and timings). Every spoken reading word comes verbatim from the original page, every returned ID and "check" phrase is verified against the page, and only the optional Summary and One-part notes use Gemini's own words, explicitly labelled.

---

## Gemini (including today's bottleneck and fallback)

### 4. Which Gemini models do you use, and why not Gemini 2.5 TTS?
Page mapping uses `gemini-3.5-flash-lite` with `gemini-3.8-flash` as a second try; speech uses `gemini-3.8-flash-tts` with `gemini-3.8-flash-lite-tts` as fallback. We avoided the Gemini 2.5 TTS previews because they shut down on 18 Dec 2026 during judging, and every model ID is an environment setting so upgrades require no code change.

### 5. Why is the live link running in basic mode right now?
Today's bottleneck is billing access, not code. Vertex AI refuses Gemini calls on this new billing account for regional/paid billing eligibility, and the AI Studio API key returns HTTP 402 because prepaid credit is zero (hackathon Cloud credits do not fund AI Studio). The live link therefore runs rule-based basic mode and plays stored Gemini voice clips where cached; funding either route flips the same server to smart mode and live voice via one setting.

### 6. What happens when Gemini is down, rate-limited, or over budget?
Sutradhar is never silent. Page understanding falls back to deterministic basic mode (which passed 10 of 10 real websites on its own), and speech follows a four-step chain: live Gemini voice -> stored Gemini clips -> Google Chirp 3 HD -> the device's own browser voice. Circuit breakers prevent cascading timeouts, and every fallback is stated on screen in plain words.

---

## Usefulness (who, which moment, why now)

### 7. Who is this for, and which moments matter most?
We designed for three everyday moments: Shanta (68, low vision) reading long news pages at night without squinting; Rahul (34) cooking or working out with busy hands who needs step timers and rep pacing without touching his phone; and Priya (27) commuting and listening to Hindi or Marathi articles in her own language rather than translated English.

### 8. Why would someone pick Sutradhar over Chrome Listen, Speechify, or a screen reader?
Screen readers dictate every menu, ad and banner; Chrome Listen reads the whole article without asking what you want, isolating one part, or guiding timers and reps; Speechify costs about $29/month ($139/year) and is not focused on Indian languages or guided modes. Sutradhar combines ask-first page understanding, on-page highlighting, English/Hindi/Marathi support, and hands-free guided pacing with a free core.

### 9. Why does it ask before reading instead of just starting?
Long web pages often contain sections you do not need, or they are recipes and workouts you want to follow step by step. Telling you the topic, listening time and skipped clutter count upfront lets you choose full reading, a quick summary, one section, or guided mode before committing time.

---

## Where it works today vs next

### 10. Where does Sutradhar work today?
Today it works in two ways: the web link (`https://sutradhar-r4hz5pd4ra-el.a.run.app`, `/about`, `/read`) runs in any modern browser on Android, iPhone, Mac or PC with zero install, and the unpacked Chrome extension runs on desktop Chrome and Chromium browsers over any public or private website. Chrome on Android does not support extensions, so phones use the web link today and a native app next.

### 11. How does it reach WhatsApp?
Today, the Chrome extension works on **WhatsApp Web** on desktop: WhatsApp Web is classified as a private site, so Sutradhar sends nothing to any server and reads only the text you select using your device's own voice. Reading over the mobile WhatsApp app on Android requires an Android floating-orb app, which is explicitly on the roadmap and not yet built.

### 12. How will it work on iPhone apps?
Today iPhone users open the web link in Safari or any iOS browser. For other apps later (roadmap), Apple does not allow third-party apps to float a persistent overlay over other apps due to iOS sandboxing, so our planned iPhone route is a **Safari Web Extension** inside Safari plus an **iOS Share-sheet action** from other apps.

### 13. Why would a website allow the orb?
In the Chrome extension, the user installs it locally just like any accessibility or reader tool, and Shadow DOM keeps it cleanly isolated from the host site's CSS. For our planned **Sites** tier (roadmap), publishers, government and education portals can intentionally embed the orb script as a lightweight accessibility and audio engagement layer without rebuilding their pages.

---

## Scope (built vs roadmap)

### 14. What is genuinely built and tested vs on the roadmap?
Built and live today: the floating orb, confirm card, on-page sentence lighting, multi-page turning, English/Hindi/Marathi reading and Chrome voice commands, guided modes (cook, workout, breathing, stretches, sleep), Minimal and Liquid looks, the Chrome extension with private-site protection, and 255 automated checks (147 backend + 100 overlay + 8 extension). Roadmap (not built): Android app over any app, iPhone Safari extension/Share sheet, desktop apps, Gemini Live conversation, on-device Gemma, multi-character voices, image/PDF OCR, and more Indian languages.

---

## Scale and cost

### 15. How do you control AI cost at scale?
Every public page is understood once and its reading plan is cached by content hash; sample audio and fixed guide cues are reused; and returning segment IDs keeps Gemini prompt outputs tiny. Based on our estimates in `docs/DECISIONS.md`, a page map costs a fraction of a cent and a ~60-second voice clip (~900 characters) costs roughly $0.02, guarded by daily caps (default 300 maps and 500 clips/day, worst case ~$10/day), per-IP rate limits, and a one-switch offline mode.

### 16. How do you prevent automated regressions as the product grows?
Every push runs 147 server unit tests, 100 real-Chrome overlay checks across 6 viewport widths and all 12 sample pages, and 8 extension checks before deploying to Cloud Run. Post-deploy smoke tests, real-page evaluations (10/10 real websites passing in basic mode), and Gemini-based narrator QA commit reports back to the `qa-reports` branch.

---

## Privacy and security

### 17. What happens to pages and text a user reads?
Nothing leaves the page until the user taps the orb, and user-pasted text or extension HTML is processed in server memory only and never cached or stored on disk. The extension strips scripts, media, hidden elements and password forms on-device before sending; on private pages (WhatsApp Web, email, banking, sign-in pages) it sends nothing at all and reads only the user's selection with the local device voice.

### 18. How do you protect the server from SSRF and abuse on `/read?url=`?
The URL fetcher allows only HTTP/HTTPS on ports 80 and 443, rejects URLs with credentials, resolves DNS and verifies every IP is public before connecting, and re-checks every redirect up to a hard limit. Private networks and the cloud metadata server (`169.254.169.254`) are explicitly blocked and tested on every live smoke run, alongside strict payload size and timeout bounds.

---

## Business

### 19. How does Sutradhar make money? *(Plan, to be tested)*
The core stays free: the web link and Chrome extension with browser and cached voices cost us almost nothing to serve. Paid revenue comes from two planned tiers: **Plus** for individuals (storyteller voice everywhere, saved routines and bookmarks across devices, offline voices later) and **Sites** for publishers, government and education portals that embed the orb as an accessibility and engagement layer priced per site.

### 20. Why keep a free core if AI voice costs money?
Because the free core uses rule-based basic mode, cached public page plans, and the device's own voice (or pre-warmed audio), so its marginal cost is near zero while building habit and accessibility reach. Live Gemini storyteller voices and cross-device features sit inside Plus and Sites, where per-page caching and daily caps keep unit economics predictable.
