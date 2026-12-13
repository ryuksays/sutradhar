# Feature map: old screens → the orb (written before anything old is deleted)

Rule (learning l-20261117-rebuild): a rebuild never drops a working feature by accident. Every feature of the old web demo (`web/index.html`, `web/app.js`) and the old extension side panel (`extension/sidepanel.*`) is listed here with its new home. The old files are deleted only when every row says **Kept** or **Moved** and its check passes. Changes to this list need a reason in the last column.

Status: R1 (12 Dec 2026). "Check" names the automated check in `scripts/overlay_check.py` (O-ids) or the backend tests.

| # | Old feature (where) | New home | Status | Check |
|---|---|---|---|---|
| 1 | Seven sample cards (web) | Demo strip on every sample site: News, Story, Recipe, हिन्दी, मराठी, Forum, Encyclopedia | Moved | O-strip |
| 2 | Read any web link (web, Link tab) | `/read` page: paste a link, the page's own words render as a plain reader page with the orb | R3 | O-read |
| 3 | Paste text (web, Text tab) | `/read` page, text box | R3 | O-read |
| 4 | Confirm card: topic, language, minutes, smart/basic, skipped count (web, panel) | Confirm card above the orb, same facts, spoken aloud | Kept | O-asking |
| 5 | One-line summary under the topic (web) | Confirm card, under the question | Kept | O-asking |
| 6 | "Read it" / "Not this" (web, panel) | "Read it" / "Not now" (in the page's language) | Kept | O-reading |
| 7 | Section chips "Or just:" (web) | One part → section chips | Moved | O-onepart |
| 8 | Summary button, listen again, read full page (web) | Summary card (labelled as Gemini's words) | Kept | O-summary |
| 9 | "Just the ingredients" box (web) | One part → type or say it | Moved | O-onepart |
| 10 | Cook along: steps, timers, checks, chime, wake lock (web) | Cook card + pill; same timers and spoken checks | Kept | O-cook |
| 11 | Voice commands in cook mode (web) | Cook mode, plus hands-free while reading and answering the question by voice | Kept, extended | O-mic |
| 12 | Reader view, tap a part to jump (web) | Reading happens on the page itself; jump with ⏮ ⏭ and One part. No tap-to-jump on the page: it would fight the page's own links | Moved (changed) | O-reading |
| 13 | Player: prev, play/pause, next, part count, voice label (web, panel) | The pill: ⏮ ⏯ ⏭ ⋯, "Part k of n" and "Browser voice" in the caption line | Kept | O-reading |
| 14 | Speed 1×, 1.15×, 1.3×, 0.85× (web) | Menu → Speed (remembered) | Moved | O-menu |
| 15 | "Turn pages automatically" switch (web, panel) | Menu → Turn pages by itself (remembered) | Moved | O-menu |
| 16 | "Next page" button (web, panel) | ⏭ at the end of a page turns it; automatic by default | Moved | O-turning |
| 17 | Progress bar (web) | "Part k of n" in the caption line | Changed | O-reading |
| 18 | Lock-screen controls (Media Session) (web) | Kept | Kept | manual (S23) |
| 19 | Keyboard: Space play/pause, ← → parts (web) | Alt+Shift+S start, pause, resume (Space belongs to the page); ← → inside the pill; Esc closes cards | Changed | O-keys |
| 20 | Banners: basic mode, voice fallback, errors (web, panel) | Toast for notices; a card for problems, written what happened → why → what next | Kept | O-states |
| 21 | Tap-to-start for Safari autoplay (web) | Kept: "Tap play to start listening." | Kept | manual (iPhone) |
| 22 | Browser voice fallback with the closest Hindi/Marathi voice (web, panel) | Kept, with sentence tracking from the voice's own word boundaries where the browser gives them | Kept | O-voicefallback |
| 23 | Old links `/?sample=name` (web) | Redirect to `/site/name` | R2 | test |
| 24 | Toolbar button reads the page (extension) | Toolbar button shows or wakes the orb on that page | Done 12 Dec | E-hide (toolbar shows it again), E-understand |
| 25 | Right-click → Read selection (extension) | Kept: the orb reads just the selection | Done 12 Dec | E-private (selection), host.source |
| 26 | Follows the real next-page link in the tab (extension) | Kept: the orb turns the real page and keeps reading | Done 12 Dec | overlay turnPage + session continue (same as demo, O-continue) |
| 27 | Page cleaned on the device before sending: no forms with passwords, no scripts, no media (extension) | Kept, same cleaning, plus anchors added first | Done 12 Dec | E-understand (snapshot), host.js DROP list |
| 28 | Plain-words error for pages it can't read (extension) | "Nothing to read here" card | Kept | O-unreadable |

## Change map (what each new part depends on)
| Part | Depends on | Depended on by | If it changes | Proof it still works |
|---|---|---|---|---|
| `design/tokens.json` | — | overlay CSS, pages CSS | colours, sizes, motion everywhere | build contrast checks; `test_overlay_build` |
| `scripts/build_overlay.py` | tokens, `overlay/src/*` | the served script, the extension copy | every page using the orb | `--check` in tests |
| `overlay/src/overlay.js` | `/api/map` `/api/tts` `/api/summary` `/api/focus`, anchors | demo sites, reader page, extension | the whole experience | `scripts/overlay_check.py` |
| Anchors (`segmenter.tag_blocks`, `data-sutradhar-id`) | lexbor parser | highlight, clutter dimming, cook marks | highlight falls back to the whole paragraph, or none | `test_anchors.py` |
| `/site/<name>` | tagged samples, overlay script | the judges' link | the demo | `test_anchors.py`, O-checks |

## R4 (12 Dec): extension rebuilt around the orb
- The side panel is retired (extension/sidepanel.* deleted; all its rows above are Kept or Moved). The toolbar button shows the orb
  and starts it; right-click "Read selection" still works; the orb on every http(s) page, quiet until tapped.
- New: private pages (chats, mail, banking, sign-in pages) read only the selection with the device voice and send nothing.
- Known gap: on sites whose security policy forbids outside audio (media-src), the storyteller voice can't play inside the page,
  so the device voice reads (E-strict shows this). Fix later: play audio from an offscreen extension page.

## Roadmap (not built tonight)
- Soft sounds under stories: subtle ambient textures (rain, hearth, quiet room) layered gently behind long-form story reading.
- Teaching mode: interactive check-in questions, step-by-step concept recaps, and gentle pacing for textbooks and study notes.
- Gemini cook-along Q&A: upgrade the rule-only recipe Q&A to Gemini once Gemini budget is enabled, keeping the page's own words first.
- Cook-along texture check: "check the texture" from a photo or short video with Gemini multimodal vision during cooking.
