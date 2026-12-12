# Sutradhar: product review and recommendations (Claude, 13 Dec 2026, 04:30 IST)

Plain verdict first, then what to do, in order of value. Numbers here are measured in this repo or marked "estimate".

## 1. Where it stands (his readiness ladder)
- Demo link for judges: about 80% ("outstanding for him and AI evaluators") once night/product is merged: every state designed,
  132 machine checks, honest fallbacks. Not 90%: no real person has used it on a real phone yet, and Gemini is off (billing).
- Biggest real-world gaps, in order:
  1. Gemini is blocked by billing (docs/FACTS.md). Without it there is no smart page understanding and no live storyteller
     voice; only stored clips on the sample pages. Fix: AI Studio prepay or an eligible billing account. One setting.
  2. Never tested on a real phone. Lock-screen playback (Media Session), Web Audio tones and the guide sheet are proven in
     desktop Chromium only. Fix: 20-minute S23 walkthrough with the checklist in docs/EXPERIENCE_SPEC.md before any claim.
  3. Legal: caching audio of third-party pages is a copy of their words. Fine for our samples; before public launch, cache
     only with the site's permission (Sites plan) or keep audio per-listener and short-lived. Add to the compliance register (CO-01).

## 2. Security and privacy (what holds, what to add)
Holds today: TLS everywhere (.app domains are HSTS-preloaded); strict CSP, no inline scripts, frame-ancestors none; SSRF-safe
fetcher (metadata server blocked, proven live); per-address limits on the real client address (fixed 13 Dec); daily caps on
every paid call; unsized uploads refused; key only in Secret Manager, pinned version; secret scan on every push; dependencies
pinned, pip-audit clean (13 Dec); nothing a user pastes is stored; private pages read locally only.
Add, in order:
1. Retention for suggestions: a bucket lifecycle rule deleting suggestions/ after 180 days, and the help page saying so.
2. Weekly dependency audit (pip-audit + npm-free) as a scheduled CI job writing to qa-reports.
3. Rate limits are per instance: if Cloud Run scales out, limits loosen. Daily caps already hold globally (bucket), so spend
   is safe; move per-address limits to the same bucket counter only if abuse appears (log first).
4. CSP violation reports (report-only endpoint, rate-limited) to see breakage on real sites.
Encryption: data in transit is TLS 1.3; at rest Google encrypts the bucket (AES-256). On the device, bookmarks, routines and
drafts sit in localStorage in plain text; encrypting them with a key kept in the same browser adds no real protection, so
the right answer is to store nothing sensitive there and keep the Clear buttons. Real encryption belongs in the StealthReader
Android app: SQLCipher database with its key wrapped by Android Keystore, and one-tap erase that destroys the key (SEC-18).

## 3. Compression and speed (lossless first, EN-18)
1. Text: serve pages, scripts and JSON with Brotli (precompressed at build time, gzip fallback). Usually smaller than gzip
   for text; measure on our files before switching.
2. Overlay script is 192 KB unminified: minify at build (keep source maps out of production), then Brotli.
3. Speech audio: MP3 today. Opus (WebM/Ogg) holds speech at a much lower bitrate with equal clarity; serve Opus where the
   browser supports it, MP3 otherwise. Measure size and a blind listening test before switching (PR-16).
4. Sample audio is immutable: Cache-Control public, max-age one year, keyed by text hash, so repeat listeners download nothing.
5. Repo: video/clips and video/audio are regenerable caches; keep them out of git (gitignore) and keep only the final MP4/PDF.
   Screenshots as lossless WebP.
6. Smoothness: prefetch the next part's audio while the current one plays (removes the gap between parts); keep the first part
   short so first words land under 1.5 s live; measure first-words time in the live smoke test.

## 4. Product, market and money (hypotheses to test, IN-03)
- Who it is for: readers who struggle with screens (low vision, dyslexia, tired eyes, older readers), people with busy hands
  (cooking, workouts), and Indian-language readers. And the other side: writers and site owners who lose readers at the
  screen. Sutradhar removes that roadblock, which is the reason to build it (Mohanish, 13 Dec).
- Why us: it asks first, reads only what matters, guides step by step, and works in Hindi and Marathi. The honest risk:
  Chrome's built-in "Listen to this page" is free; we win only on understanding, guidance and Indian languages.
- Money, in order of evidence needed:
  1. Sites (B2B): publishers, education and government portals embed the orb as a reading and accessibility layer, priced
     per site per month. Best fit for unit economics: a page is understood once and its audio is shared by every reader, so
     cost per listen falls as a page gets popular. First test: 3 Marathi or Hindi publishers, free pilot, measure time on page.
  2. Plus (B2C): the storyteller voice everywhere, saved routines and bookmarks across devices, offline voices later.
     Price test only after the Android app exists.
  3. Never: ads inside the reading, selling listening data (CO-02, IN-02).
- Cost discipline: daily caps already bound spend; the per-page cost comes from docs/DECISIONS.md D6. Run at Rs 0 until a
  paying pilot exists (his rule).

## 5. Next 30 days (one at a time, PR-12)
1. After submission: S23 walkthrough; fix what it finds (each fix becomes a check).
2. Gemini billing decision (only when a pilot or the judges' result justifies it).
3. Prefetch + Opus + Brotli, each measured.
4. Android app design (floating orb over any app) as the StealthReader voice: Gate 0 first (PR-21).
5. Two-way voice (speak to write) stays in the Inbox (idea-20261213-two-way-voice) until 4 is decided.
