# Sutradhar: decisions (flexible defaults, each can be reopened)

Last checked: 12 Dec 2026.

## D1. Models (checked against Google's docs before writing code)
| Job | Default | Second try | Why |
|---|---|---|---|
| Page map | `gemini-3.5-flash-lite` (stable) | `gemini-3.8-flash` | Cheap and fast; the job is picking IDs, not writing. |
| Voice | `gemini-3.8-flash-tts` (GA) | `gemini-3.8-flash-lite-tts` | Hindi and Marathi supported, natural prosody. |

Not used: `gemini-2.5-flash-preview-tts` and `gemini-2.5-pro-preview-tts`, because both **shut down on 18 Dec 2026**, five days after the deadline. A demo built on them would have died during judging. Lesson: always check deprecations first.
All model IDs are environment settings (`MAP_MODEL`, `TTS_MODEL`, …). Changing a model needs no code change.

## D2. Gemini on Google Cloud (Vertex) with the service account, no API key
The Cloud Run service's own identity calls Gemini. There is **no key to leak, rotate or scan for**. That's stronger than a key kept in Secret Manager.
Other benefits: billing goes to the Cloud credits for sure, and prompts are not used for training.
Fallback: `SUTRADHAR_BACKEND=apikey` reads `GEMINI_API_KEY` from Secret Manager (pinned version, never `:latest`). The code supports both.

## D3. Gemini picks segment IDs; it never rewrites the page
The server splits the page into numbered segments and links. Gemini returns which IDs to read, in order, plus the next-link ID.
The words spoken always come from the page itself, so the narrator cannot hallucinate or alter content. Output is tiny, which makes it fast and cheap. Every ID is validated. An answer that doesn't validate gets one more try on the second model, then falls back to basic mode.

## D4. Basic mode (no AI) is a real safety net
Deterministic rules (zones, link density, length, rel=next, next-page words in English/Hindi/Marathi). It passes all 6 sample pages on its own (tests). It is used when Gemini is down, over budget, or switched off.

## D5. What is cached, and what never is
- Cached: page maps of **public pages the server fetched itself** (and the samples). The map holds IDs, topic and summary, **no page text**. Keyed by a hash of the content, so a changed page is understood again.
- Cached: audio, only for text that came from those public pages.
- Never cached: pasted text, or pages sent by the extension (they may be private, logged-in pages).
- Never collected: values of form fields; any form containing a password field is dropped whole.

## D6. Spend guards
- A daily cap on Gemini calls (default 300 page maps, 500 voice clips, reset at midnight IST), shared across instances via the bucket. If the bucket fails, each instance gets a quarter of the cap (fail safe).
- Per-IP limits (30 maps, 150 clips per 10 minutes).
- Kill switch: `SUTRADHAR_BACKEND=offline` means zero Gemini calls. The demo still reads, in basic mode with the browser voice.
- Rough cost (estimate, check billing after day 1): a voice clip of about 900 characters is about 60 s of audio. At about 32 tokens/s and $9 per million audio tokens, that's about $0.02 per clip. The cap of 500 clips/day means at most about $10/day worst case. Page maps cost a fraction of a cent each.
- Plus a billing budget alert on the project (set in chunk B).

## D7. Audio format
Gemini returns 24 kHz 16-bit PCM. We send 48 kbps mono MP3: about 6x smaller than WAV, plays on every phone. If encoding fails, we send WAV (logged).

## D8. SSRF protection on URL fetch
Only http/https on ports 80/443, no credentials in the URL, and every resolved IP must be public. The connection goes to the checked IP (TLS still verifies the hostname), and this is re-checked on every redirect. The metadata server (169.254.169.254) is explicitly tested.
