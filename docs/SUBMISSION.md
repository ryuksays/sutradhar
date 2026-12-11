# Sutradhar: submission draft (team RyuksOne)

Status: draft written 12 Dec 2026, 04:30 IST. Numbers marked ⟨…⟩ get filled from the final live run.

## One line
Sutradhar is the narrator for any page. It understands what's on screen, asks "Is this what you want to hear?", and then reads it like a human. It skips the menus, ads and comments, reads only the part you want, and turns the page for you. English, Hindi and Marathi.

## The problem
- Listening to the web is still mostly dictation. Screen readers read everything in order: menus, cookie banners, ads, comments. Built-in "listen" modes read the main article, but they can't ask what you want, read one part, or guide you through steps while your hands are busy.
- People who need listening most are the least served: people with low vision or dyslexia, older readers, readers in Hindi or Marathi, and anyone whose eyes or hands are busy (cooking, commuting, tired at night).
- Good AI voices cost money (Speechify is about $29 a month) and usually send your pages to a server that keeps them.

## What works today (prototype, all live)
1. **Understands the page once.** Gemini (`gemini-3.5-flash-lite`, with `gemini-3.8-flash` as the second try) picks which numbered parts of the page are the real content, in reading order, and which link is the true next page. It names the sections, and for recipes and how-tos it finds the steps, the timings and what to check. Gemini never rewrites the page: every word read aloud is the page's own. The plan is cached, so the same page is never understood twice.
2. **Asks before reading.** "This is about X. About 4 minutes. Shall I read it?" Options: read it, a summary (clearly labelled as Gemini's words), only one section, or anything you type ("just the ingredients").
3. **Reads like a narrator.** Gemini TTS (`gemini-3.8-flash-tts`) part by part. The first part is short so the voice starts fast, and the next parts load while it speaks. Lock-screen controls on phones.
4. **Turns the page.** It follows the real next-page link, and ignores "next story" or "next article" traps, in English, Hindi and Marathi.
5. **Cook-along, hands-free.** One step at a time. Voice commands: next, wait, repeat, back, time left, one more minute (English, Hindi, Marathi words). When a step says "3 minutes", a timer starts, and when it ends Sutradhar says: "3 minutes are up. Check: until the onion turns soft and translucent." Those words come from the recipe itself. The screen stays awake.
6. **Chrome extension.** The toolbar button or a right-click on selected text reads any page in a side panel, and it turns the real tab to the next page. The page is cleaned on the device before it's sent: no form fields, no login forms, no scripts.
7. **Never silent.** If Gemini is busy or refused, basic mode (fixed rules, no AI) still finds the content: it passed ⟨9 of 10⟩ real websites on its own. If the Gemini voice fails, a Google Chirp 3 HD voice reads. If that fails too, the browser's voice reads. Each change is said on screen in plain words.
8. **Stores nothing you send.** Pages and text are processed in memory and forgotten. Only our own sample pages' audio is stored. Password fields are never read.

## How Gemini is used
| Job | Model | Why |
|---|---|---|
| Understand the page: content parts, next link, sections, steps, topic, language | gemini-3.5-flash-lite → gemini-3.8-flash | Cheap and fast; returns IDs as structured JSON, validated by the server |
| Summary, "read only this part" | same | Spoken summary in the page's language; picks parts for the listener's request |
| Voice | gemini-3.8-flash-tts → gemini-3.8-flash-lite-tts | Natural narration in English, Hindi, Marathi |
| Narrator QA (build time) | gemini-3.8-flash listening to the audio | Transcribes and scores each voice; the transcript is checked word for word against the source |

## Architecture (one paragraph)
A web app and a Chrome extension talk to one server on Cloud Run (Mumbai, asia-south1). The server fetches public pages safely: private addresses and the metadata server are blocked, every redirect is re-checked, and size and time are bounded. It splits each page into numbered parts and asks Gemini on Vertex AI for a reading plan. Vertex is called with the server's own identity, so no API key exists anywhere. There's a daily spend cap, per-user limits, circuit breakers, a one-switch "offline" kill mode, and a budget alert. Every push runs 117 tests, deploys only if they pass, runs live checks and the real-page evals, and writes the reports back to the repo.

## Results
- Unit tests: 117 passing.
- Built-in sample pages (9 kinds: news, Hindi article, Marathi essay, 3-page story, recipe, Q&A forum, encyclopedia): smart and basic mode both keep all the main content, read no clutter, and find the right next page.
- Real websites: ⟨9 of 10⟩ in basic mode alone; smart mode ⟨…⟩. Sites: English, Hindi and Marathi Wikipedia, Python docs (next page), a Project Gutenberg story, a Wikibooks recipe, a Hindi story site, a long essay, GOV.UK, Hacker News.
- Narrator QA: English narrator scored 9.7/10 (fidelity 1.0) ⟨Hindi, Marathi: …⟩.

## Build journey: what we learned
1. **Check the models first.** The Gemini 2.5 TTS previews shut down on 18 Dec 2026, during judging. Building on them would have broken the demo. We use the 3.8 TTS models.
2. **Never let the AI rewrite the page.** Gemini returns IDs; the server reads the page's own words. No hallucinated narration, tiny outputs, fast and cheap. Every ID and every "check" phrase is verified against the page.
3. **The fallback must be good on its own.** Basic mode passed ⟨9/10⟩ real sites, so a Gemini outage costs quality, not function.
4. **Cloud eligibility is a real-world failure mode.** Vertex refused Gemini calls on a new billing account ("eligible paid billing account"), intermittently. We built a retry, a second Google voice, circuit breakers, and honest on-screen messages. ⟨Fixed by: …⟩
5. **Automate the checks, not the judgement.** Every push tests, deploys and checks live. Gemini listens to its own voice for QA, and a human approves the final voice.
6. **Small guards catch real traps:** "Next article" links, "[edit]" links, References sections, recipe "Procedure" headings, and Hacker News threads where the comments are the content.

## What's next (roadmap, not built)
Android floating button that reads over any app; Gemini Live for natural conversation; on-device models (Gemma) so pages never leave the phone; a different voice for each character in stories and comics; reading text in images and PDFs; more Indian languages.

---

## Demo video: script (target 1:45)
Rule: everything shown is real. Roadmap moments carry an on-screen "Coming next" label.

| Time | Screen | Voice-over (or Sutradhar's own voice) |
|---|---|---|
| 0:00–0:08 | Cluttered news page: ads, cookie banner, comments | "Reading the web aloud is still dictation. It reads everything: menus, ads, comments." |
| 0:08–0:22 | Sutradhar home → tap the story sample → "Shall I read it?" card speaks | "Sutradhar understands the page first and asks: is this what you want to hear?" |
| 0:22–0:38 | Reading, highlight moving; skips the sidebar; page 1 → page 2 on its own | "It reads only the story, in a natural voice, and turns the page for you." |
| 0:38–0:52 | Hindi article, then Marathi essay, playing | "In Hindi and Marathi too." |
| 0:52–1:15 | Recipe → Cook along → "next" said aloud → timer → "3 minutes are up, check: until the onion turns soft" | "Hands busy? Say next, wait, or repeat. It keeps time, and tells you what to check, in the recipe's own words." |
| 1:15–1:25 | Summary button; "just the ingredients" box | "Want only a summary, or just one part? Ask." |
| 1:25–1:35 | Chrome extension on a real site (e.g. Python docs), side panel, next page | "On any website, with the Chrome extension." |
| 1:35–1:45 | "Coming next" card: floating button over apps, live conversation, on-device | "Next: a floating narrator on your phone, on-device, for every app. Sutradhar: the narrator you'd know with your eyes closed." |

## Recording plan
1. Phone part: Chrome on the S23 at the live link; Android screen recorder with media sound on.
2. Desktop part: Mac, Cmd+Shift+5, record the selected portion, with the extension loaded unpacked.
3. Voice-over: either your own voice (QuickTime audio) or Sutradhar reading the script lines (we can generate them).
4. Edit: trim and join (iMovie or CapCut), captions on, 1080p, under 2 minutes. Upload to YouTube as Unlisted and check it opens logged out.
