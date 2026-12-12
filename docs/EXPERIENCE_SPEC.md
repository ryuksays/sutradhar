# Sutradhar: experience spec (Intent Lock, 12 Dec 2026)

Locked with Mohanish on 12 Dec 2026, 05:04 IST ("Lock it, start building"). His answers: the extension's orb sits on every page, quietly; if time runs short the core loop on the demo link stays perfect; Sutradhar narrates its own demo video.

## What it is, in one line
A glass orb that floats over any web page and reads it to you like a storyteller, on the page itself. Wispr Flow turns your voice into text; Sutradhar turns the page into a voice.

**Recognised by (name hidden):** a glass bead on a thread that asks before it speaks, and a thin line of warm light under the sentence being told (sūtra means thread). When it has understood a page, the clutter dims and the story stays lit, so you see what it chose to skip.

**Far goal:** any page in your language becomes a story told to you, at almost no cost, for people with low vision or dyslexia, tired eyes, busy hands, or a long commute.

## Surfaces and their one-sentence jobs (Constitution §9)
| Surface | Job |
|---|---|
| Orb (rest) | Says "I can read this page to you" without asking for attention. |
| Status bubble | Says what the orb is doing right now (first visit hint, understanding). |
| Confirm card | Tells you what the page is about and how long it takes, and asks how you want it. |
| Pill | Lets you follow, pause and skip while the page itself shows where the voice is. |
| Page marks | Show the sentence being read (thread and wash) and what was skipped (dimmed). |
| Summary card | Gives the gist in the page's language, clearly labelled as Gemini's words. |
| One-part card | Lets you pick a section, or say or type the part you want. |
| Cook card | One step at a time, with timers that speak and a check in the recipe's own words. |
| Menu | Holds what is used less: speed, dimming, page turning, hands-free, hide, stop. |
| Problem card | Says what happened, why, and what you can do next. |
| Toast | A notice that doesn't stop reading (basic mode, browser voice, mic blocked). |
| Demo strip | Says this is a sample site and switches between sample sites. |

## Personas (hypotheses, IN-03) and their journeys
**1. Shanta, 68, low-vision reader in Pune.** Reads news on a large phone with zoom on; small controls and clutter defeat her. *Goal:* the article only, in a calm human voice, and to know where she is.
| Moment | Sees | Does | Feels | Pass line |
|---|---|---|---|---|
| Arrives | A news page; a dark glass orb at the bottom right; a bubble: "Tap me. I'll read this page to you." | Taps the orb | Invited, not pushed | Bubble shows once only; orb ≥ 48 px |
| Understanding | The orb glows; "Understanding the page…" | Waits | Something is happening | Feedback within 0.1 s |
| Asked | Menus, ads and comments dim; a card: "This is about … About 3 minutes. Shall I read it?" spoken aloud | Taps "Read it" | Understood; in control | Question spoken; card readable at 200% zoom |
| Listening | The lit line moves down the article; the page scrolls itself; the pill shows the sentence | Listens; pauses for the door | Can follow without effort | Lit line within one sentence of the voice; never under the pill |
| End | "That's the end of this page." | Taps ⟲ or closes | Finished, not cut off | End is said, not silent |

**2. Rahul, 34, home cook.** Tablet propped on the counter, hands wet. *Goal:* one step at a time, timers, no touching the screen.
| Moment | Sees | Does | Feels | Pass line |
|---|---|---|---|---|
| Asked | "Cook along" among the choices | Taps it once | Ready | Cook along shown only for recipes |
| Ingredients | The ingredients lit on the page and in the card | Says "next" | Hands stay free | Commands in English, Hindi, Marathi |
| Timed step | "I've started a 30 second timer." Timer counts in the card and the pill | Stirs | Looked after | Timer within 1 s of the spoken time |
| Time's up | Chime, then "30 seconds are up. Check: until just soft." | Checks the pan | Trusts it | The check uses the recipe's own words |

**3. Priya, 27, commuter reading Hindi.** Mumbai local train, one earbud, screen often locked. *Goal:* long Hindi articles and stories as audio, pages turning by themselves.
| Moment | Sees | Does | Feels | Pass line |
|---|---|---|---|---|
| Asked | The question in Hindi; buttons पढ़िए · सारांश · एक हिस्सा | Taps पढ़िए | Spoken to in her language | UI words in the page's language |
| Listening | Lock-screen controls | Locks the phone | Free | Audio keeps playing (plain media element on phones) |
| Next page | "Turning to the next page…" | Nothing | Carried along | Next page opens and continues without asking again |

**Peak:** the moment the clutter dims and the voice begins on the lit line. **End:** the narrator says the page is finished, or carries you to the next one.

## Products to beat
| Product | What it does well | What we do better | Watch out |
|---|---|---|---|
| Wispr Flow (Flow Bar) | Tiny floating bar; status (resting, recording, processing) readable at a glance; quiet at rest | The reverse job: reads to you. Drag and dock to any edge from day one (users built an app just to move Wispr's bar) | Never cover content |
| Chrome "Listen to this page" | Built in; highlights words; 25 languages | Asks first, reads only what matters, one part or a summary, cook-along, turns pages | Its word timing is exact; ours is a sentence estimate |
| Speechify | Skips clutter well; many voices | Free, Hindi and Marathi first, asks what you want | Its voices are polished; ours depend on Gemini TTS |

## Pass lines (binary; machines first, then AI judges, then Mohanish)
| # | Line | Check |
|---|---|---|
| 1 | Orb answers a tap within 0.1 s; first words within 1.5 s on a sample page | O-tap, O-first (local); live timing in the smoke test |
| 2 | Lit sentence within one sentence of the voice and on screen | O-cover; AI judges on recordings with the real voice |
| 3 | The orb never covers the line being read; drag, dock, remembered per site | O-cover; drag test |
| 4 | Glass readable on 5 backdrops; nothing overlaps at 6 widths | Build contrast checks; O-backdrops; O-layout |
| 5 | All 14 states designed and screenshotted | O-states (first-run, understanding, asking, reading, paused, waiting, timer, done, next page, offline, voice fallback, mic blocked, unreadable, reduced motion) |
| 6 | Keyboard and screen reader can drive it; reduced motion respected | O-keys, O-names, O-motion |
| 7 | Nothing lost from the old site and side panel | docs/FEATURE_MAP.md, all rows Kept or Moved before deletion |
| 8 | AI judges from two companies play the three personas on recordings; their findings are fixed first | Judge packet (R4) |

## State catalogue
| State | What you see | How you leave |
|---|---|---|
| First run | Bubble "Tap me. I'll read this page to you." (in the page's language), once | Tap the orb or × |
| Rest | The orb, the bead on its thread, still | Tap, or Alt+Shift+S |
| Understanding | Amber glow, spinner bubble "Understanding the page…" | Automatic |
| Asking | Confirm card, spoken question, clutter dimmed | Read it, Summary, One part, Cook along, Not now |
| Reading | Pill with caption and controls; the thread moves with the voice; lit sentence | Pause, skip, menu, end |
| Paused | Play icon; caption ends "Paused" | Play |
| Waiting (cook) | "Waiting. Say next or repeat when you're ready." | Next, Repeat |
| Timer (cook) | Countdown in card and pill, "Then check: …" | Time's up, +1 minute, Next |
| Done | "That's the end of this page." ⟲ | Read again, ⏭ next page, close |
| Next page | "Turning to the next page…" | Automatic; continues reading |
| Offline | Card "You're offline …" + badge on the orb | Try again |
| Voice fallback | Toast "The storyteller voice isn't answering, so I'm using your browser's voice for now." | Automatic |
| Mic blocked | Toast "The microphone is blocked, so voice commands are off …" | Buttons still work |
| Unreadable | Card "Nothing to read here …" | OK |
| Also | Rate limit or daily cap ("Taking a short break"), server error, no voice in this browser | As written on each card |

## Detail ledger (DE-08), this build
- Spacing on the 4/8 scale; radii 8/14/20/full; one shadow system; glass tint, blur 18 px, rim and inner highlight.
- Type: one family (system UI with Devanagari fallbacks); caption 16 px, body 15 px, title 18 px; Devanagari line height 1.7.
- Colour roles only: accent amber (primary action and the thread), info sky, danger coral, success mint. No colour carries meaning alone (icons and words).
- Touch targets 44 px (48 px on touch screens); focus ring amber 2 px with offset on every control.
- Motion: 120 ms press, 220 ms state change, 420 ms dim; breathe 2.4 s; the thread follows real voice levels on desktop; all of it off with reduced motion.
- Words: errors are what happened → why → what next; UI words in the page's language where the narrator speaks to the reader.
- Page marks are namespaced, use literal values, and are removed on stop and when leaving the page.
- Overflow: caption two lines then clipped (the full sentence is lit on the page); cards scroll inside; toast wraps.
- Layering: page marks → bar → toast → card → menu → bubble; overlay host at the top z-index.

## Gap log (corrections become rules or tests)
| Date | Gap | Became |
|---|---|---|
| 12 Dec | Old brief built literally, no playback | This spec; PR-19 playback done before building |
| 12 Dec | Design system not read before designing | Tokens from DESIGN_CONSTITUTION_CORE; contrast checks in the build |
| 12 Dec | Voice never heard by a person before handover | Voice QA plus his approval before the video |
| 12 Dec | Microphone blocked by our own Permissions-Policy (voice commands could never work on our pages) | `microphone=(self)`; test `test_microphone_allowed_on_our_pages_only` |
