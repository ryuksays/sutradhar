# Polish pass: Mohanish's phone test, 13 Dec 07:11 IST (do before VOICE_PASS items not yet done)

Branch `polish/phone` from main; rules, gates and reply format exactly as docs/ag/NIGHT_PRODUCT.md (PR into main, pr-check
green, never push to main). Voice: Chirp HD (Kore) and stored clips now work; all sample and cue clips are stored. Spending
must stay zero: never raise caps or add paid calls.

## P1 (must ship today)
1. Keeps going with the screen locked or the browser in the background. Today it pauses. Cause: guide timers and counts run
   on JavaScript timers and the device voice, which phones suspend when locked. Fix: while any mode plays, keep one audio
   output alive (the reading audio, or the ambience bed, or a near-silent bed), and schedule every cue clip and tone on the
   Web Audio clock (AudioContext.currentTime) ahead of time (look-ahead window of 10 s, re-filled each second while visible
   and from the audio clock when hidden), so counts keep exact time with the screen off. Media Session shows the step and
   controls on the lock screen. Prove it: check O-lock-guide (visibility hidden for 60 s during breathing and workout: cues
   keep firing within 150 ms of plan).
   First-run guidance, honest and one tap: a websites cannot change phone settings, so on the first guided session show a
   short card "To keep listening with the screen off: keep this tab open; if your phone stops it, turn off battery saving for
   Chrome" with a button that opens the right help page for the detected platform (Android: Chrome battery settings help;
   iPhone: Safari audio help), shown once, reachable later from More > Help. Say plainly that the Android app (coming) will
   do this by itself.
2. Smoother counting. Holds and timers count in calm steps, not every second: up to 10 s: "1, 3, 5 ..." style every 2 s; over
   10 s: say the time at the start, a halfway cue, then the last 5 as "5, 4, 3, 2, 1" softly; breathing counts follow the
   phase but on the beat of the breath (in: "in, 2, 3, 4" stays, as it matches the breath). Speed changes never squeeze cues
   closer than 0.8 s apart.
3. Clear start of every timer. Before a timed step: "Ready... and go" (stored cue) with a soft start chime and the ring
   starting to fill at the same moment; at the end: a soft end chime and "Time" then what comes next.
4. Tones: the breathe-in/out tones sound cheap. Replace with nothing but the voice and the ambience bed; keep one soft bell
   for start and end only (Web Audio synthesised, gentle attack, 1.5 s decay). Setting "Sounds" stays.
5. Ambience for every guided mode: the Rain / Waves / Singing bowl / Off selector (sleep today) appears in workout,
   breathing, meditation and sleep. Defaults: breathing, meditation, sleep = Rain, low; workout = Off. Ducks 8 dB under the
   voice while it speaks; fades with timers; remembered per mode.

## Changes from Mohanish, 07:25 IST (override the items above where they differ)
- Ambience is also offered while reading any page (story, news, your own text): off by default there, one tap in More.
- Screen lock must work in every mode, reading included: all speech (stored clips, Chirp, cues) goes through the one audio
  element / audio clock; the device voice is used only as the last fallback and the lock card says it stops when locked.
  Check O-lock-read and O-lock-guide with visibility hidden for 60 s: audio continues, next part starts, no double voice.
- "Ready... and go" only where a timed effort starts (workout holds and sets). Never in sleep or meditation; breathing gets
  only a soft bell at the first round. Sleep: no cues at all once the timer runs, only fading ambience.
- Each mode's pacing follows a written, sourced rule in docs/GUIDE_SCIENCE.md (one paragraph per mode: breathing ratios
  such as 4-7-8 and box breathing, rest between sets, wind-down for sleep), with the source and date (EN-10). Where no
  source is found, say "default, to be reviewed" in the file; never present a guess as science.

## P2 (if P1 is green)
6. Cook-along that talks back (no AI, rules only): during cooking, answer spoken or typed questions from the recipe itself:
   "how much <ingredient>?" (from the ingredient list), "what's next?", "what did you say?", "how long left?", "what can I
   use instead of <x>?" only if the page says so (else "The recipe doesn't say; I'd rather not guess."). Ask the cook at each
   step "Done? Say next when ready", and confirm ingredients before starting ("Have you got everything? Say yes or tell me
   what's missing."). Every answer quotes the page's words. Gemini takes over this later (note in FEATURE_MAP).
6b. Cook timers the cook controls: "set a timer for 4 minutes", "add a minute", "pause the timer", "two timers" (one per
   pan, named by the step), spoken and on screen, like a cooking app; timers keep running with the screen locked (audio clock).
   Later (roadmap line only): "check the texture" from a photo or short video with Gemini.
7. Detail pass on all guided cards at 390 px and 1440 px: nothing overlaps, ring and numbers aligned, labels in hi and mr.

## Park for Mohanish (do not build): a native Android foreground service, voice cloning, any paid voice.
