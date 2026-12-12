# Sutradhar

**A floating glass orb that reads any web page aloud on the page itself, asks what you want first, and lights each sentence in English, Hindi and Marathi.**

Live prototype: **https://sutradhar-r4hz5pd4ra-el.a.run.app** (all samples: `/about` · your own link or text: `/read`)

Team RyuksOne (Mohanish Ingole) · Hack2skill *Build with Google Gemini*.

## Try it in 30 seconds
1. Open https://sutradhar-r4hz5pd4ra-el.a.run.app (cluttered news sample with the orb).
2. Tap the glass orb, hear the topic, then tap **Read it** as each line lights up and clutter dims.
3. Switch in the top strip to **Workout** (`/site/workout-en`) or **Breathing** (`/site/breathing-en`) and tap the orb to try hands-free pacing.

## What you can do
- **Read in place:** skips ads, menus and comments; scrolls ahead; turns multi-page stories; phone lock-screen controls.
- **Ask for less:** full read, labelled Gemini summary, or one section / part ("just the ingredients").
- **Guided modes:** cook-along timers with recipe check cues, workout rep pacer, breathing orb, stretches, sleep wind-down.
- **Three languages:** English, Hindi and Marathi reading plus Chrome voice commands (next, wait, repeat, back).
- **Two looks:** Minimal glass and adaptive Liquid glass, WCAG contrast-checked at build time.
- **Chrome extension (`extension/`):** same orb on any desktop site; private pages (WhatsApp Web, mail, banking) read only selected text with the device voice and send nothing.

## How it works
1. Nothing leaves the page until you tap the orb.
2. FastAPI on Cloud Run (`asia-south1`) fetches safely (SSRF-blocked) and splits HTML into numbered parts (password forms dropped).
3. Gemini (`gemini-3.5-flash-lite` -> `gemini-3.8-flash`) returns part IDs only, never rewriting words; plans cache by content hash.
4. Gemini TTS (`gemini-3.8-flash-tts`) narrates part by part in English, Hindi or Marathi.
5. Never silent: falls back to rule-based basic mode and stored Gemini clips -> Chirp 3 HD -> browser voice, stated aloud. *(Live demo currently uses basic mode + stored Gemini sample clips while Gemini billing access is pending.)*

## Run locally
```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```
Local demo (no key): `python3 scripts/dev_server.py 8765`, open `http://127.0.0.1:8765/site/news-en`.
Extension: `chrome://extensions` -> Developer mode -> Load unpacked -> `extension/`.

## Tests and docs
Every push runs **147** backend tests, **100** Chrome overlay checks, and **8** extension checks.
- Brief & build journey: [docs/SUBMISSION.md](docs/SUBMISSION.md)
- Fact sheet: [docs/FACTS.md](docs/FACTS.md)
- Judges' Q&A: [submission/judges-qa.md](submission/judges-qa.md)

## License
MIT
