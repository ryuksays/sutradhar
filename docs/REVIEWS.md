# Outside AI reviews of Sutradhar (13 Dec 2026)

Rule (FIX_ROUND_3 E): every finding is logged with source and date, then triaged against the code, not the reviewer's guess.
Verdicts: DONE = already built (proof named), FIX = small and safe, fixing today, PARK = big, needs Mohanish's yes,
DECLINE = conflicts with a locked decision or is wrong (reason given).

Status 13 Dec 17:00 IST: FIX items shipped in PRs #5 (audio), #6 (pages, /about answers, share target, Basic/Smart in the
pill), #7 (voice input), #8 (Cook with me), #9 (QA: branded 404, phone strip, brief and Q&A updates). PARK items wait for
Mohanish's yes; the biggest is P1 below (a free-tier Gemini key test).

Important context: neither reviewer could run JavaScript, tap, play audio or resize. The orb lives in a Shadow DOM that a
script injects, so a text extractor sees only the sample article. Findings that say "orb / page / sample not seen" are tool
limits, not product facts. The reviewers' hackathon rubric weights (25% Gemini, 20% business, 10% UGC) are their claims,
not verified against the Hack2skill email.

## Review A: 4-part review (text-extraction tool; source AI to be named), received 13 Dec ~15:00 IST
Scores given: first impression 4, usefulness 5, design 4, honesty 6, Gemini fit 2; voice, desktop and mobile untested.

| ID | Finding (short) | Verdict | Note / proof |
|---|---|---|---|
| A-F1 | Read-aloud is free in Chrome/Edge/Safari; show one job they can't do | FIX (copy) | /about gets a "what built-in readers can't do" block: asks first, guided cook/workout/breathing with timers, Hindi/Marathi voice on the page |
| A-F2 | No visible Basic vs Gemini vs voice badge | FIX | Overlay already has Smart/Basic and voice labels; make both visible in the pill/question card on every page and explain on /about |
| A-F3 | Private-page mode is only OS voice on selection | FIX (copy) | Extension matrix on /about: public page, private page, permissions, what is sent |
| A-F4 | Root shows only an article, no orb | DONE (tool limit) | Orb is injected by script (Shadow DOM); 142 orb checks. Add a noscript line naming the orb and linking /about |
| A-F5 | Inline ad in the sample | DONE (by design) | The ad is deliberate clutter that the reader skips; FIX: label it visibly as a demo ad the reader skips |
| A-F6, F13, F14 | /read, /help, /about not seen | DONE (tool limit) | All three are live and server-rendered HTML; B in FIX_ROUND_3 restyles them |
| A-F7, F15, F16 | Orb not a real button; keyboard, screen reader | DONE | Real buttons with names, keyboard and reduced-motion checks in overlay_check; recheck in the QA pass |
| A-F8, F30 | No Hindi/Marathi samples | DONE (tool limit) | /site/article-hi, /site/article-mr, /site/sleep-hi; FIX: link them from the top bar |
| A-F9 to F12 | Workout, breathing, sleep, recipe not seen | DONE (tool limit) | /site/workout-en, breathing-en, sleep-hi, recipe-en; FIX_ROUND_3 A and D improve them |
| A-F17 | Slow network | FIX | Part of FIX_ROUND_3 A check (Slow 3G after start) |
| A-F18 | Screen lock unproven | FIX | FIX_ROUND_3 A (O-lock-guide); a real-phone check on the S23 by Mohanish |
| A-F19, F20 | 360 px / 1280-1440 px untested | FIX | QA pass at 390, 1280, 1440 (task list) |
| A-F21 | No voice samples on /about | FIX (small) | Link the sample pages per language with the voice name |
| A-F22 | Who it is for, one job each | FIX (copy) | /about: the three personas from FACTS.md with one demo link each |
| A-F23, F24 | Cost per read, who pays, scale at cap | FIX (copy) | /about: today's caps, what happens at the cap (stored clips, then device voice), cost lines only from published prices with source and date |
| A-F25, F26, F31, F32 | Privacy, security, rights, where data lives | FIX (copy) | All built (FACTS.md 9, 10; SSRF guard, zero retention, local storage); state them on /about and /read |
| A-F27, F28 | Reach matrix incl. WhatsApp, PDFs, YouTube | FIX (copy) | Honest works/partial/not-yet list from FACTS.md |
| A-F29 | Proof of ID verification | FIX (copy) | Link evals/ and state: unknown IDs dropped, basic mode on failure |
| A-F33 | Multi-page and forum skip proof | DONE | /site/story-1 to 3, /site/forum-en; list them on /about |
| A-F34 | Needs one Gemini-only feature | PARK | Depends on funded Gemini (see P1) |
| A-F35 | Gemini never unblocked | PARK | See P1 |
| A-F36 | Chrome Web Store, publisher embed | PARK | Store listing needs a developer account (one-time fee) and review time; embed is a roadmap line |
| A-F37, F39 | Focus on one habit (cook-along), freeze other modes | PARK | Positioning call for Mohanish; not before submission |
| A-F38 | Public privacy/security/rights page | FIX (copy) | Same as A-F25 |

## Review B: F1-F14 + pre-mortem (no browser; source AI to be named), received 13 Dec ~15:05 IST
Scores given: usefulness 4, honesty 6, Gemini fit 2; the rest N/A.

| ID | Finding (short) | Verdict | Note / proof |
|---|---|---|---|
| B-F1, PM3 | Live Gemini is off | PARK (P1) | Key gets HTTP 402 (prepay empty), Vertex refuses on billing. Reviewer suggests an AI Studio free-tier key; worth one test with a key from a project that has no billing linked: zero spend if it works. Needs Mohanish to make the key. |
| B-F2, PM1 | Reframe to enterprise SOPs for the rubric | PARK | Big pivot on submission day; at most one roadmap line ("English SOPs and government pages in Hindi/Marathi") |
| B-F3, PM2 | Android: no extensions; add PWA Share Target | FIX | manifest gets share_target to /read?url=, so Android "Share > Sutradhar" works after install; state the extension limit on /about |
| B-F4 | Overlay over WhatsApp via Accessibility is a Play policy risk | FIX (copy) | Roadmap line rewritten to Share sheet first; overlay claims checked against current Play policy before stating |
| B-F5, F9 | Unit economics, who pays | FIX (copy) / PARK | Copy on /about now; pricing model is Mohanish's call |
| B-F6 | Screen-lock audio | FIX | FIX_ROUND_3 A |
| B-F7 | SSRF, prompt injection, Shadow DOM | DONE | Safe fetch with private/metadata block and re-checked redirects (backend safe fetch, tests); Gemini prompts say page text is data (backend/app/gemini.py); orb in Shadow DOM; highlight via CSS Highlight API |
| B-F8, PM5 | DPDP, denylist, click-before-read | DONE + FIX (copy) | Nothing sent until tap; private pages read selection only with device voice; zero retention. State on /about |
| B-F10 | activeTab only; Devanagari danda | DONE / DECLINE | Danda handled (segmenter _SENTENCE_END). Content script on all sites is Mohanish's locked choice (orb on every page); permissions already activeTab + one host |
| B-F11 | Hands-free controls, sleep dim, safety note | FIX | Voice commands exist (C fixes them); add a one-line non-medical note on workout/breathing |
| B-F12 | Mode badges, pre-play notice on /read | FIX | Same as A-F2 |
| B-F13 | Build-in-public post (UGC) | PARK | Offer: a LinkedIn post draft after submission |
| B-F14 | Cold start | DECLINE | Min instances cost money (zero spend); pages are static and gzip; first API call already shows "Understanding the page" |

## Review C: GPT, 2 parts (read repo source; could not run the app), received 13 Dec ~15:08 IST
Scores given: first impression 6.5, usefulness 7, voice 4.5, design 7, desktop 6.5, mobile 4, honesty 7.5, Gemini fit 4.5;
overall 6/10. Central point: "prove one thing exceptionally well" (narrow the experience, not the vision).

| ID | Finding (short) | Verdict | Note / proof |
|---|---|---|---|
| C-F1, F16 | Extraction reliability beyond 10 sites; low-confidence message | PARK | 30-site benchmark after submission; basic mode already says when a page is unreadable |
| C-F2, F13 | Guided modes must separate page values from defaults; pre-start confirmation | DONE + FIX | Defaults are labelled "Suggested"; D adds an ingredients check before cooking |
| C-F3, F7, F8, F17 | One primary user, who pays | FIX (copy) / PARK | /about names the three personas; pricing/pilots are Mohanish's call |
| C-F4 | No real-phone walkthrough | FIX | A is driven by his S23 test; he re-checks on the phone after merge |
| C-F5 | Unknown private sites may be sent | DONE (partly) | Sign-in pages already read selection only; noted for a "local only" setting after submission (PARK) |
| C-F6 | FACTS.md says two looks, code has three | FIX | FACTS.md updated |
| C-F9 | What needs Gemini: capability matrix | FIX (copy) | Basic vs Gemini table on /about, only built items |
| C-F10 | Data-flow explanation | FIX (copy) | Same as A-F25 |
| C-F11 | Unit economics at 100/1k/10k users | PARK | Labelled estimates after submission |
| C-F12, F18 | Distribution: NOW web + extension, NEXT share sheet | FIX | PWA share target (B-F3) + roadmap wording |
| C-F14 | One repeat habit: cooking | FIX | D: "Cook with me" |
| C-F15 | Human voice benchmark EN/HI/MR | PARK | Needs native listeners |
| C judge Qs 1-12 | Founder questions | FIX | Check submission/judges-qa.md covers all 12 |
