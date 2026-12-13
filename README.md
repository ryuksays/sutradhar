# Sutradhar

**A floating glass orb that reads any web page aloud on the page itself, asks what you want first, and lights each sentence in English, Hindi and Marathi — helping writers and sites get more of their words heard.**

Live: **https://sutradhar-r4hz5pd4ra-el.a.run.app** (14 samples: `/about` · your link or text: `/read` · feedback: `/help`)

Team RyuksOne (Mohanish Ingole) · Hack2skill *Build with Google Gemini*.

## Try it in 30 seconds
1. Open https://sutradhar-r4hz5pd4ra-el.a.run.app (news sample with the orb).
2. Tap the orb, hear the topic, then tap **Read it** as each line lights up in `Kore` studio voice while clutter dims.
3. Switch in the top strip to **Workout** (`/site/workout-en`) or **Breathing** (`/site/breathing-en`) for compact hands-free pacing.

## What you can do
- **Read in place:** skips ads, menus, comments and forum noise; scrolls ahead; turns multi-page stories; bookmarks progress; lock-screen controls.
- **Ask for less:** full read, Quick summary (or labelled Gemini summary when on), or one part ("just the ingredients").
- **Compact guided modes:** cook timers with recipe cues, workout rep/hold pacer with saved routines, counted breathing orb, stretches, sleep wind-down with Rain/Waves/Bowl sounds.
- **Three languages & three looks:** English, Hindi and Marathi speech + Chrome voice commands; Minimal, Liquid and Clear WCAG-checked looks (`Night` and `News` presets).
- **Chrome extension (`extension/`):** same orb on desktop sites; private pages (WhatsApp Web, mail, banking) read selected text via device voice and send nothing.

## How it works
1. Nothing leaves the page until tapped.
2. Cloud Run FastAPI (`asia-south1`) fetches safely (SSRF-blocked) and splits HTML into numbered parts (password forms dropped).
3. Gemini (`gemini-3.5-flash-lite` -> `3.8-flash`) returns verified IDs only, never rewriting words; basic mode backs it up.
4. Speech runs live Gemini -> stored clips -> live **Chirp 3 HD (`Kore`)** -> browser voice, stated aloud. *(Gemini is blocked by billing today; Chirp 3 HD `Kore` + stored clips power all samples, cues and pages within a zero-spend 30k char/day guard.)*
5. Pasted text is never stored on the server.

## Run locally
```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt && pytest
```
Local demo (no key): `python3 scripts/dev_server.py 8765` -> `http://127.0.0.1:8765/site/news-en`.
Extension: `chrome://extensions` -> Developer mode -> Load unpacked -> `extension/`.

## Tests and docs
Every push runs **156** backend tests, **132** Chrome overlay checks, **8** extension checks, and **17/17** live smoke checks (plus 3-hour watchdog).
- Brief: [docs/SUBMISSION.md](docs/SUBMISSION.md) · Facts: [docs/FACTS.md](docs/FACTS.md) · Q&A: [submission/judges-qa.md](submission/judges-qa.md)

## License
MIT
