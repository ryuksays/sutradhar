# Lessons from Sutradhar (13 Dec 2026): what cost time, and the rule that prevents it next time

Written on submission day by Claude, from this build's history (docs/HANDOVER.md section 8, docs/REVIEWS.md and the
fix-round-3 pull requests #5 to #11). Each lesson: what happened, what it cost, and the rule for the next build.
Read this before starting the next product; the rules are meant to go straight into its spec and checks.

## A. Testing and proof

1. **Green checks, broken on a real phone.** 142 automated checks passed, yet his S23 test on submission morning found
   drifting breathing counts, pages that looked like plain text and voice input that did nothing.
   Cost: most of submission day. Rule: a 5-minute real-phone run (Chrome, screen off, voice) at every milestone,
   not only at the end; every phone failure becomes an automated check the same day.
2. **Checks proved "something played", not "the right thing played".** The pages' security policy (connect-src)
   blocked decoding stored cue clips, so every count was fetched late. No check looked at whether clips were decoded.
   Rule: checks assert the real path (decoded, scheduled on time, from storage) and the product exposes counters for
   it (ready, failed, late, missed) so a silent fallback is visible.
3. **Undefined design tokens failed silently.** Page styles used colour names that were never defined, so every fill and
   border was blank on /about, /read and /help for days. Rule: the build fails when a `var(--name)` is used but never
   defined; screenshots at 390, 1280 and 1440 px are looked at on every pull request that touches pages.
4. **No way to measure phone audio from here.** Screen-off playback was fixed twice without a device measurement.
   Rule: set up Android remote debugging (USB, chrome://inspect) once, so console logs and audio state can be read live
   from the phone; treat browser background-audio behaviour as unknown until measured.
5. **Outside AI reviewers could not run the app.** Two of three reviewers read only text, so many "missing" findings
   were false. Rule: give reviewers the repo, screenshots and the demo video, or use a browser-capable reviewer; tell
   them what their tool cannot see.

## B. Money, quotas and limits

6. **Paid API access found blocked late.** Gemini was refused on the new billing account, forcing a rules-only Basic
   mode. Rule: on day 1 of any build, make one real call to every paid API it depends on (and test a free-tier key);
   design the fallback before building on the API.
7. **The daily voice allowance ran out on submission day.** Testing plus guide lines that are not stored (each spoken
   line costs a unit every time) used up 60 units, and the video narration stopped. Rule: a visible budget counter
   (used today, left today) with an alert at 70%; store every deterministic line; test traffic never spends the live
   allowance (separate test settings).
8. **Scripts lost progress when they stopped.** Narration wrote its progress list only at the end. Rule: every
   multi-step script saves after each step and resumes from what's done (already a standing rule; now checked in review).
9. **Tool quotas ran out at the worst time.** Antigravity was nearly out on submission day. Rule: plan quotas per
   tool for the last 48 hours and keep a buffer day before any deadline.

## C. Process

10. **Long CI near a deadline.** The full orb suite takes about 15 minutes per run, and every merge waits for it.
    Rule: a fast pull-request check (5 minutes, changed areas) plus the full suite on main; stack fixes in one pull
    request when time is short.
11. **Docs drifted from the product.** FACTS.md said two looks when there were three; a longer Q&A answer broke a deck
    slide. Rule: one source of truth (FACTS.md) feeds the brief, Q&A and deck, and the deck build runs in CI so a
    layout break shows before submission night.
12. **Video and deck needed his Mac and the live voice.** They could not be made in the cloud. Rule: the media pipeline
    runs anywhere (a CI job with stored voice), so the founder only reviews and uploads.
13. **First impressions found by the founder, not by design.** The orb did not invite a tap, and the look flipped
    mid-page. Rule: the first-run experience (what it is, why tap, what happens) is specified in the experience spec
    up front and walked through by fresh eyes before any polish pass.
14. **Reply format had to be repeated.** Copy boxes with expected results and the handover line slipped in long chats.
    Rule: saved as preferences; each product repo also carries it in CLAUDE.md so every session loads it.

## D. What worked (keep doing it)

- Root cause first, then a check for it: every phone bug got a named cause and a check in the same pull request.
- Honest fallbacks said on screen (Basic mode, which voice, why) instead of pretending.
- Breaking points listed per change (docs/BREAKING_POINTS.md), so a regression is quick to locate.
- Outside reviews logged with a verdict per finding (docs/REVIEWS.md) instead of acted on wholesale.

## E. Submission night (13 Dec, 21:00-22:45): three video rebuilds that a check would have caught

15. **Changed the recorder, never looked at a real recorded clip.** Raising Playwright's record size put the 390x844 page
    at 1x in the corner of a grey frame. Rule: after changing any capture setting, extract one real frame and look at it
    before handing the next step to the founder. (Now handled by content_box().)
16. **"The tests passed" did not mean "in sync".** adelay placed after loudnorm was silently dropped, and crossfaded audio
    ran 2.6 s shorter than the video, so the voice drifted ahead scene by scene. Rule: the assembly checks that each voice
    starts at its planned time (silencedetect on the master) and that audio and video lengths match within 0.2 s.
17. **Footage was sped up to fit the scene (up to 2.9x).** Rule: never more than 1.25x; choose the part of the clip where
    the action is instead.
18. **Platform limits found at upload time.** An unverified YouTube account cannot put external links in a description;
    LinkedIn has no unlisted posts. Rule: the submission checklist lists each platform's limits before the night.
19. **Design changes without a quick visual sign-off.** The zoomed layout was rejected on first sight. Rule: show one still
    of a layout change before building the pipeline around it.
