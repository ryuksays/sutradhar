# Task for Antigravity: Sutradhar submission pack (brief, README, deck PDF, demo video)

## Update, 13 Dec 2026 02:00 IST (overrides anything below that disagrees)
- Run tonight, alone: Mohanish is asleep and Claude may be out of usage. Finish by 08:30 IST.
- Work only in ~/Projects/Sutradhar/Code-submission (a git worktree already on branch submission-pack), so the product agent
  (docs/ag/NIGHT_PRODUCT.md, branch night/product, in ~/Projects/Sutradhar/Code) is never disturbed.
- Rule 6 replaced: these installs are pre-approved (anything else: skip that item and list it in your report): a venv with
  `pip install playwright` and `python -m playwright install chromium`; ffmpeg with `brew install ffmpeg`; Noto Sans and Noto
  Sans Devanagari from Google Fonts into video/fonts/ (OFL licence; record it in submission/ASSETS.md).
- Facts: docs/FACTS.md, including its new section "Added 13 Dec 2026". Never state roadmap as built.
- Be honest about Gemini: if the live link answers in basic mode, say so in plain words with the reason in FACTS.md, and show
  what Gemini does when on (the design, the stored Gemini voice clips on the samples, the code path). Never fake a Gemini
  result.
- New Deliverable 5: submission/judges-qa.md and the same content as 2 appendix slides at the end of the deck: the questions
  a judge would ask, each answered in 1 to 3 sentences from FACTS.md, grouped as Architecture; Gemini (incl. today's
  bottleneck and the fallback); Usefulness (who, which moment, why now); Where it works today vs next (web link on any phone
  or computer browser incl. iPhone; Chrome extension on any site incl. WhatsApp Web; Android app over any app incl. WhatsApp:
  roadmap; iPhone apps: roadmap, with the platform limit stated); Scope (built vs roadmap); Scale and cost (understood once,
  cached, audio reused, daily caps, cost per page); Privacy and security; Business (who pays; free core). Add at least 18
  questions, including the hard ones ("isn't this just text-to-speech?", "what happens when Gemini is down?", "why would a
  website allow it?", "how does it reach WhatsApp?").
- Deck: slide 7 (roadmap) shows the reach plan in one simple picture: today (web link, Chrome extension) and next (Android
  app over any app, iPhone, desktop). The brief gets a short "How people will use it" section with the same picture in words.
- Video: make the draft tonight with the current live site. Scenes that depend on product fixes being merged (lock screen,
  guide sheet, breathing count) are captured again after Mohanish merges night/product; keep `capture --force` per scene.
- Hackathon requirements (Hack2skill email, 11 Dec): (1) prototype brief and build journey: what it does and how it
  developed as we built and tested it; (2) three links reviewers must be able to open: working prototype, public GitHub repo,
  1-2 minute demo video; (3) the final deck uploaded as a PDF. Make submission/CHECKLIST.md mapping each requirement to our
  file or link. The video goes on YouTube as Unlisted (Mohanish uploads it in the morning; give him the title, description
  and the exact steps).
- Above and beyond, with obsessive detail: the deck and the video must look like a funded product launch, not a student
  project, and still show exactly what the judges asked for.
- Video becomes a polished demo with a marketing feel (still 1:30 to 2:00): open on a real moment (Shanta squinting at a news
  page at night; Rahul with flour on his hands; Priya on a crowded train), Sutradhar speaks to them, the product solves it on
  screen, short spoken lines, smooth transitions, captions, a calm original music bed made by script (no copyrighted music;
  ffmpeg or a synthesised pad; keep it 20 dB under the voice) or no music. Use the people's moments as on-screen text and
  narration, not actors. End card: the live link, the GitHub link, "Built with Google Gemini", and "Questions or ideas? Tell
  us what to build next: <live link>/help". Scenes and lines in this file are the base; improve the flow, keep every claim
  true.
- Deck adds (the judges will look for these): who it is for (target audience with the size of each group, sourced, with
  the source on the slide footnote; if no source, say "estimate" and show the arithmetic); why they would use it instead of
  Chrome Listen, Speechify or a screen reader (one honest comparison); how it makes money, marked "Plan, to be tested":
  free core (web link and extension, browser and stored voices), Plus for individuals (the storyteller voice everywhere,
  saved routines and bookmarks across devices, offline voices later), and Sites: publishers and government or education
  portals embed the orb as an accessibility and engagement layer, priced per site; cost per page from FACTS.md. Keep the
  deck at 8 to 10 main slides plus the 2 Q&A appendix slides.
- Why we build it (Mohanish, 13 Dec 03:00): to help people who write bring readers to their pages, by removing the
  roadblock between their words and the reader (tired eyes, busy hands, another language). Put this in the brief's first
  section and on the deck's audience and business slides: readers get a storyteller; writers and site owners get more of
  their words heard (the "Sites" plan). Two-way voice (speak to write, Wispr-style, in the same orb) is a roadmap line only.
- When done, write the reply below and also commit it as submission/MORNING_REPORT.md.

You are building the hackathon submission pack for Sutradhar (Hack2skill "Build with Google Gemini"; submit by 9 PM IST,
Sun 13 Dec 2026). Another agent (Claude) owns the product code and will review and merge your branch.

## Vision to hold while you work
Sutradhar should become the voice anyone reaches for when a screen is too hard to read, as recognisable as a glass orb you
could pick out with your eyes closed. Every slide, sentence and frame should feel finished, calm and exact. Profitable and
sustainable, and kind to people and the world: no dark patterns, no hype.

## Ground rules
1. Facts: use only docs/FACTS.md and report files in the repo. Never claim anything listed there as "In progress" or
   "Roadmap" as built. Every number must come from FACTS.md or a report file; if you cannot find it, write ⟨TBD⟩ and list it.
2. Scope: work on a new branch `submission-pack` from `main`. Touch only: docs/SUBMISSION.md, README.md, submission/, video/.
   Never edit backend/, overlay/, web/, extension/, deploy/, .github/. Never push to main.
3. Secrets and privacy: never commit keys, tokens or personal data. Captures must show only the live site (no browser tabs,
   email, notifications). The live site needs no key from you.
4. Reliability: scripts validate inputs, fail loudly with a clear message (no silent failures), bound every loop and wait,
   and are idempotent (re-running reuses cached captures and audio; outputs are rebuilt from sources). Log each step.
5. Build the cause, not the effect: the deck and video are generated by scripts in the repo, so a later change (new voice,
   new scene) is one command, not a re-edit.
6. Installs: if ffmpeg, Python packages, Playwright or fonts are missing, stop and ask me first with the exact command.
7. Commit in small saved chunks (one per deliverable) and push the branch after each, so nothing is lost if you stop.

## Deliverable 1: docs/SUBMISSION.md (the brief)
Rewrite it around the orb. Sections: one line; the problem (the three people in FACTS.md); what works today (built and live,
numbered, short); how Gemini is used; architecture (one paragraph); results (numbers from reports only); what we learned
(keep the good points from the current file); roadmap (clearly "not built"); links; the demo video script (from Deliverable 4).
Plain English, short sentences, no filler. Keep it under 900 words.

## Deliverable 2: README.md
What it is (one line), the live link, "try it in 30 seconds" (tap the orb on the news sample; then try Workout and Breathing),
what you can do (short list), how it works (5 lines), run it locally (copy from the current README), tests, links to
docs/SUBMISSION.md and docs/FACTS.md. Under 400 words.

## Deliverable 3: submission/sutradhar-deck.pdf (7 slides, 16:9)
Build submission/deck.html (one self-contained file) and print it to PDF with Playwright (13.333 x 7.5 in, backgrounds on).
Look: follow docs/design/DESIGN_CONSTITUTION_CORE.md and design/tokens.json (glass surfaces, amber thread #C27C0E, calm
dark-on-light, generous space, one idea per slide, at most 25 words of body text per slide, real screenshots from the live
site at phone size). Slides:
1. Sutradhar: the one line, the orb screenshot, the live link.
2. The problem: Shanta, Rahul, Priya, one line each.
3. The experience: tap, it asks, it reads on the page itself (3 screenshots in sequence).
4. Guided mode: cook, workout pacer, breathing, sleep (one screenshot each, one caption each).
5. How Gemini is used: picks part IDs, never rewrites; summary labelled; storyteller voice. A small diagram.
6. Trust and reliability: never silent (fallback chain), privacy, the test and check numbers from FACTS.md.
7. Roadmap and links: Android over any app (incl. WhatsApp), Gemini Live, on-device Gemma, more languages; links; team.
Check every slide at 100% and 50% zoom: no overflow, no text under 18 px at 1920 wide, consistent margins and alignment.

## Deliverable 4: submission/sutradhar-demo.mp4 (1:30 to 2:00, target 1:45)
Sutradhar narrates its own demo, over real captures of the live site. Make video/make_video.py with three steps that can run
alone or together: `capture`, `narrate`, `assemble`.
- capture: Playwright (Chrome) records the live site at phone size (390 x 844, device scale 2, touch) for each scene below;
  save clips to video/clips/ (skip a scene whose clip already exists unless --force). Wait for real states (the card, the lit
  line), not fixed sleeps alone.
- narrate: for each line, POST https://sutradhar-r4hz5pd4ra-el.a.run.app/api/tts with JSON {"text": ..., "lang": "en"|"hi"}
  (max 3,000 characters; returns audio/mpeg). Cache each mp3 in video/audio/ by a hash of text+lang. Where the screen shows
  Sutradhar reading a page, the audio must be Sutradhar reading those exact words: send the exact text of the lit part.
  Pause 0.3 s between calls; stop with a clear error on any non-200.
- assemble: ffmpeg joins clips and audio, burns in captions (Noto Sans; Noto Sans Devanagari for Hindi), 1080 x 1920 or
  1920 x 1080 with the phone capture centred on a calm backdrop, H.264 + AAC, under 50 MB. Check 5 stills (start, each scene
  change, end): captions readable, Devanagari correct, no cut-off words, audio never clipped.
Scenes and narration (Sutradhar's voice; keep the words, adjust timing to the clips):
1. 0:00 News page on a phone. "Some of us can't read a screen easily. Tired eyes, busy hands, or not our language. I'm
   Sutradhar. I read the page for you."
2. 0:08 Tap the orb; the card asks; tap Read it; the lit line moves. Audio: Sutradhar reading the first lit sentence.
   Caption: "It asks first, then reads the page itself, skipping ads and comments."
3. 0:25 Hindi sample (/site/article-hi). Audio: the first lit Hindi sentence. Caption: "Hindi and Marathi too."
4. 0:38 Recipe (/site/recipe-en), Cook along, a timer step. "Hands busy? Say next, wait or repeat. I keep time, and tell you
   what to check, in the recipe's own words."
5. 0:55 Workout (/site/workout-en), the dips step: rep counter; tap Slower; widen the gap. "Working out? I pace every rep
   from the page. Too fast? Say slower, or widen the gap between reps. I remember your pace."
6. 1:15 Breathing (/site/breathing-en): the orb and circle breathe. "Breathing and sleep get a calmer voice, a breathing
   orb, and a sleep timer that fades out."
7. 1:28 The Minimal / Liquid switch in the top strip. "Minimal or liquid glass. Always readable."
8. 1:36 Only if video/clips/extension.webm exists (Claude will add it): play it. "In Chrome, the same orb sits on any page.
   On private pages like WhatsApp Web, it reads only what you select, with your own device's voice." If the clip is
   missing, skip this scene and its line.
9. 1:46 End card: the live link and "Built with Google Gemini". "Gemini finds what matters. I read the page's own words.
   Try me at the link below."
Run the whole pipeline once now as a draft. Claude will tell Mohanish when the final voice and smart mode are live; then
re-run `narrate --force` and `capture --force` and `assemble` for the final cut.

## When done, reply to me like this
Plain text, compact, no tables, easy to copy into another AI. If longer than one screen, send it in numbered parts
("PART 1 of N"), each part in one copy-ready block, and wait for me to say "next" between parts. Include:
1. Branch name and the last commit hash.
2. Files changed or added, one line each.
3. Every ⟨TBD⟩ and every claim you were unsure of.
4. Problems you hit and how you solved them; anything you could not do.
5. Clutter you created outside the repo (temp files, downloads) so it can be cleaned up.
