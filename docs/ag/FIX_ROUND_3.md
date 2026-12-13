# Fix round 3: Mohanish's phone test, 13 Dec 14:50 IST (top priority before submission)

Rules, gates and reply format as docs/ag/NIGHT_PRODUCT.md. Work on a branch, PR into main, pr-check green, he merges.
Zero spend (never raise caps, no paid calls). Every fix gets a check; nothing "done" without proof.

## A. Guided audio (breathing, workout): breaks, abrupt counts, stops with the screen off
Evidence (his 23 s breathing recording, loudness every 0.1 s, measured by Claude): each count is a 0.2-0.3 s burst that ends
abruptly (no tail); the gaps between counts vary from 0.7 s to 1.4 s instead of an even beat; the ambience bed drops by
about 10 dB half-way. Reading pages keep playing with the screen off; guides stop part-way, and he suspects the network.
Most likely cause (confirm first): each cue is fetched or decoded when it is due, so network and decode time shift and clip
it; timers are JS timers that throttle in the background.
Fix:
1. At session start, fetch and decode every cue the session will need into AudioBuffers (show "Getting the voice ready..."
   with progress; offline or failed cue = one clear message and the device voice for that cue only).
2. Schedule every cue on the AudioContext clock (source.start(when)), never setTimeout; 10 ms fade-in, 40 ms fade-out, never
   cut a cue by the next one (min gap 0.15 s). Counts on an even beat: breathing counts land exactly on the phase grid;
   workout counts follow POLISH_PASS item 2 (calm steps, last five each second).
3. Keep the AudioContext running with the ambience bed or a -60 dB bed for the whole session; Media Session playing state
   set; resume the context on visibilitychange and on any user gesture; if the OS suspends it anyway, show on return
   "Your phone paused the session; tap to continue from round 3" (never silent).
4. Ambience level constant (no unintended drop); ducks only under speech.
Checks: O-cue-timing (recorded output in the test page: inter-onset jitter under 40 ms over 60 s), O-cue-tail (no cue cut),
O-lock-guide (hidden 60 s, cues continue), with network throttled to Slow 3G after start (cues still on time).

## B. Pages and controls look like plain text (help, read, about, top bar)
- Top bar on every own page (/, /read, /help, /about): a Home control (the logo + "Home"), and Sample sites, Your own link,
  About, Help us build it as real buttons or tabs: visible boundary, hover and focus states, 44 px targets, current page
  marked. Same look as the orb's design tokens.
- Every text box: visible border, label, placeholder that says what to write ("Paste a link, e.g. https://..."; "Paste or type
  any text, up to 60,000 characters"), a pencil or text icon, character count, and the submit button directly under it,
  styled as the primary button (filled, with an icon). Disabled state until there is input; error and success states.
- Desktop first-class (judges use Macs and laptops): 1440 and 1280 px layouts with a centred column (max 720 px for forms),
  two-column where useful (samples grid), keyboard shortcuts shown (Space play/pause, arrows next/previous), hover states,
  focus rings; no mobile-only spacing on desktop. Check every page at 1280, 1440 and 390 px.

## C. Voice input does not work ("Listening" shows, nothing happens)
Find the cause (permission never requested, SpeechRecognition not available in this browser, recognition ended without a
restart, results not handled). Fix: ask for the microphone once with a clear reason; show live words as they are heard; if
the browser has no speech recognition (e.g. some desktop browsers), say so and offer the typed box. Checks with a stubbed
recognizer (result, no-speech, error, unsupported).

## D. Recipe: suggestions and a real step-by-step mode
- Show suggestion chips of what to ask: "How much salt?", "What's next?", "Set a timer for 5 minutes", "Repeat that",
  "What can I use instead of...?" (answers only from the page).
- "Cook with me" mode: ingredients check, then one step at a time; waits for "next" (voice, tap or Space); timers per step
  started by voice or tap; recap at the end. Works with the screen off (audio clock).

## E. Scrutiny by other AIs
Mohanish is sending the live link to other AIs. Paste their findings into docs/REVIEWS.md (source, date, finding); triage
each: fix now if small and safe, park if major (list for his yes).

## F. Last (his Mac is off until then): re-record the demo video and rebuild the deck PDF so both show these fixes.
