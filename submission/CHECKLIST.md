# Hack2skill Submission Checklist (Deadline: Sun 13 Dec 2026, 9 PM IST)

Maps every requirement from the Hack2skill email (11 Dec) to our verified files and links.

## Requirement mapping

| Hack2skill Requirement | Our File / Link | Status | Action needed before submit |
|---|---|---|---|
| **1. Prototype brief & build journey** (what it does + how it developed as we built and tested it) | [docs/SUBMISSION.md](../docs/SUBMISSION.md) (summarised in [README.md](../README.md)) | Ready | Paste final YouTube Unlisted URL into `⟨TBD⟩` in `docs/SUBMISSION.md` after upload. |
| **2a. Link 1 — Working prototype** (reviewers can open logged-out) | `https://sutradhar-r4hz5pd4ra-el.a.run.app` (`/about`, `/read`, `/help`) | Live | Live with basic mode, Chirp 3 HD `Kore` voice, and pre-stored sample & guide-cue clips (zero-spend 30k char/day guard). |
| **2b. Link 2 — Public GitHub repo** | `https://github.com/ryuksays/sutradhar` | Public | Merge `submission-v2` PR into `main` so reviewers see the updated README, brief, deck, Q&A, and video. |
| **2c. Link 3 — 1–2 minute demo video** (YouTube Unlisted, opens logged-out) | `submission/sutradhar-demo.mp4` (1080p, narrated via live `/api/tts` `Kore` voice) | Ready to upload | Upload `submission/sutradhar-demo.mp4` to YouTube as **Unlisted** (exact steps below). |
| **3. Final deck uploaded as PDF** | `submission/sutradhar-deck.pdf` (12 slides: 10 main + 2 Judges' Q&A appendix, 16:9) | Ready | Upload `submission/sutradhar-deck.pdf` directly on the Hack2skill portal. |
| **Extra: Judges' Q&A prep** | `submission/judges-qa.md` + Deck Slides 11–12 | Ready | 20 crisp answers sourced from `docs/FACTS.md` & `docs/PRODUCT_REVIEW.md`. |
| **Extra: Asset & licence record** | `submission/ASSETS.md` | Ready | Noto Sans / Devanagari OFL-1.1 + synthesized ambient pad + live `/api/tts` voice provenance. |

---

## Re-build commands (one-command regeneration)

```bash
# Re-capture live phone clips, narrate via live /api/tts, and assemble 1080p MP4:
.venv/bin/python video/make_video.py capture --force
.venv/bin/python video/make_video.py narrate
.venv/bin/python video/make_video.py assemble

# Re-capture live phone screenshots and rebuild deck HTML + PDF (with overflow/font checks):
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
   Sutradhar is a floating glass orb that reads any web page aloud on the page itself: tap the orb, it asks what you want first, then lights each sentence in the page's own words — in English, Hindi and Marathi. Built to remove the screen roadblock between writers and readers.

   Try the live prototype (no install):
   https://sutradhar-r4hz5pd4ra-el.a.run.app

   All 14 samples: https://sutradhar-r4hz5pd4ra-el.a.run.app/about
   Read your own link or text: https://sutradhar-r4hz5pd4ra-el.a.run.app/read
   Tell us what to build next: https://sutradhar-r4hz5pd4ra-el.a.run.app/help
   Public GitHub repo: https://github.com/ryuksays/sutradhar

   What is shown (all built & live, narrated by Sutradhar's live /api/tts Kore voice):
   0:00 Everyday moments (tired eyes, busy hands, Hindi/Marathi commuters)
   0:13 News sample — asks first, skips clutter, lights each line on the page
   0:28 Hindi sample — native Hindi narration on the page
   0:41 Cook with me — ingredients check, one step at a time, timers and recipe check cues
   0:54 Workout — rep pacer with adjustable speed, gap and saved routines
   1:09 Breathing & Sleep — counted 4-7-8 breathing orb and 15-minute sleep fade-out
   1:22 Minimal, Liquid & Clear glass looks — WCAG AA contrast-checked
   1:31 Links & Built with Google Gemini

   Team RyuksOne (Mohanish Ingole) · Hack2skill Build with Google Gemini (Dec 2026)
   ```
5. Under **Audience**, choose **No, it's not made for kids**.
6. Under **Visibility**, choose **Unlisted** (NOT Private — reviewers must be able to open the link without signing in).
7. Click **Save**, copy the `https://youtu.be/...` link, and **verify it opens cleanly in an Incognito / Private browser window**.
8. Paste the YouTube Unlisted link into:
   - The Hack2skill submission form
   - The `⟨TBD⟩` line in `docs/SUBMISSION.md`

---

## Tonight, in order (13 Dec; written by Claude at 17:20 IST)

**A. Merge (GitHub app, phone):** https://github.com/ryuksays/sutradhar/pulls. Merge #5, then #6, #7, #8, #9, each once it shows
"All checks have passed". After #9, wait for the `test-deploy-check` run on main to go green (about 15 min); the live link
then has every fix. Quick phone check: one breathing session with the screen off; tap the mic in Cook with me and say "next".

**B. Mac, Terminal** (one line at a time; expected result after each):
1. `cd ~/Projects/Sutradhar/Code-submission && git checkout main && git pull` → "Fast-forward" and a list of files.
2. `.venv/bin/python video/make_video.py capture --force` → "saved …" for each scene (about 5 min).
3. `.venv/bin/python video/make_video.py narrate` → "cached" for every line (no new voice calls; the words didn't change).
4. `.venv/bin/python video/make_video.py assemble` → ends with the path `submission/sutradhar-demo.mp4`.
5. `.venv/bin/python submission/build_deck.py --force` → ends with `submission/sutradhar-deck.pdf` and no overflow warnings.
6. `open submission/sutradhar-demo.mp4 submission/sutradhar-deck.pdf` → watch the video once; flip through the deck.
If step 2 fails on one scene, run it again with `--scene NAME` (the name it printed).

**C. YouTube:** follow "YouTube Unlisted upload guide" above with the new `submission/sutradhar-demo.mp4`.

**D. Hack2skill form:** brief = docs/SUBMISSION.md (paste or link https://github.com/ryuksays/sutradhar/blob/main/docs/SUBMISSION.md);
Link 1 = https://sutradhar-r4hz5pd4ra-el.a.run.app ; Link 2 = https://github.com/ryuksays/sutradhar ; Link 3 = the youtu.be link;
deck = upload `submission/sutradhar-deck.pdf`. Open all three links in a private window before you press Submit.
