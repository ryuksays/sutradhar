# Hack2skill Submission Checklist (Deadline: Sun 13 Dec 2026, 9 PM IST)

Maps every requirement from the Hack2skill email (11 Dec) to our verified files and links.

## Requirement mapping

| Hack2skill Requirement | Our File / Link | Status | Action needed before submit |
|---|---|---|---|
| **1. Prototype brief & build journey** (what it does + how it developed as we built and tested it) | [docs/SUBMISSION.md](../docs/SUBMISSION.md) (also summarised in [README.md](../README.md)) | Ready | Paste final YouTube Unlisted URL into `⟨TBD⟩` in `docs/SUBMISSION.md` after upload. |
| **2a. Link 1 — Working prototype** (reviewers can open logged-out) | `https://sutradhar-r4hz5pd4ra-el.a.run.app` (`/about`, `/read`) | Live | Merge `night/product` if green; fund Gemini billing if available so smart mode + live voice turn on automatically. |
| **2b. Link 2 — Public GitHub repo** | `https://github.com/ryuksays/sutradhar` | Public | Merge `submission-pack` into `main` so reviewers see the updated README, brief, deck, Q&A, and video pipeline. |
| **2c. Link 3 — 1–2 minute demo video** (YouTube Unlisted, opens logged-out) | `submission/sutradhar-demo.mp4` (draft ready: 1:43, 6.9 MB, 1080p) | Draft ready | Optional morning refresh after merging `night/product` / funding Gemini (`capture --force`, `narrate --force`, `assemble`), then upload to YouTube as **Unlisted** (steps below). |
| **3. Final deck uploaded as PDF** | `submission/sutradhar-deck.pdf` (12 slides: 10 main + 2 Judges' Q&A appendix, 16:9, 2.2 MB) | Ready | Upload `submission/sutradhar-deck.pdf` directly on the Hack2skill portal. Optional: re-run `.venv/bin/python submission/build_deck.py --force` after `night/product` merges to refresh phone screenshots. |
| **Extra: Judges' Q&A prep** | `submission/judges-qa.md` + Deck Slides 11–12 | Ready | 20 crisp answers sourced from `docs/FACTS.md`. |
| **Extra: Asset & licence record** | `submission/ASSETS.md` | Ready | Noto Sans / Devanagari OFL-1.1 + synthesized ambient pad recorded. |

---

## Morning refresh commands (optional, after merging `night/product` & funding Gemini)

```bash
# 1. Re-capture scenes affected by night/product (lock screen, guide sheets, breathing count):
.venv/bin/python video/make_video.py capture --force --scene recipe
.venv/bin/python video/make_video.py capture --force --scene workout
.venv/bin/python video/make_video.py capture --force --scene breathing

# 2. Once live Gemini TTS is funded, replace draft local voice with live Gemini voice:
.venv/bin/python video/make_video.py narrate --force

# 3. Re-assemble final 1080p MP4 (also includes video/clips/extension.webm automatically if added):
.venv/bin/python video/make_video.py assemble

# 4. Optional: refresh deck phone screenshots & PDF:
.venv/bin/python submission/build_deck.py --force
```

---

## YouTube Unlisted upload guide (exact steps for Mohanish)

1. Open **YouTube Studio**: https://studio.youtube.com (sign into your account).
2. Click **Create** (top right) -> **Upload videos** -> select `submission/sutradhar-demo.mp4`.
3. Paste the **Title** below:
   ```
   Sutradhar — Voice Narrator for Any Web Page (Built with Google Gemini)
   ```
4. Paste the **Description** below:
   ```
   Sutradhar is a floating glass orb that reads any web page aloud on the page itself: tap the orb, it asks what you want first, then lights each sentence in the page's own words — in English, Hindi and Marathi.

   Try the live prototype (no install):
   https://sutradhar-r4hz5pd4ra-el.a.run.app

   All samples: https://sutradhar-r4hz5pd4ra-el.a.run.app/about
   Read your own link or text: https://sutradhar-r4hz5pd4ra-el.a.run.app/read
   Tell us what to build next: https://sutradhar-r4hz5pd4ra-el.a.run.app/help
   Public GitHub repo: https://github.com/ryuksays/sutradhar

   What is shown (all built & live):
   0:00 Everyday moments (tired eyes, busy hands, Hindi/Marathi commuters)
   0:13 News sample — asks first, skips clutter, lights each line on the page
   0:28 Hindi sample — stored Gemini Hindi narration on the page
   0:41 Cook-along — hands-free timers and check cues from the recipe's own words
   0:54 Workout — rep pacer with adjustable speed and gap, remembered per exercise
   1:09 Breathing & Sleep — breathing orb and 15-minute fade-out sleep timer
   1:22 Minimal & Liquid glass looks — WCAG contrast-checked at build time
   1:31 Links & Built with Google Gemini

   Team RyuksOne (Mohanish Ingole) · Hack2skill Build with Google Gemini (Dec 2026)
   ```
5. Under **Audience**, choose **No, it's not made for kids**.
6. Under **Visibility**, choose **Unlisted** (NOT Private — reviewers must be able to open the link without signing in).
7. Click **Save**, copy the `https://youtu.be/...` link, and **verify it opens cleanly in an Incognito / Private browser window**.
8. Paste the YouTube Unlisted link into:
   - The Hack2skill submission form
   - The `⟨TBD⟩` line in `docs/SUBMISSION.md`
