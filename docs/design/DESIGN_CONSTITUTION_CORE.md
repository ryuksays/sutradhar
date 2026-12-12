# DESIGN CONSTITUTION — CORE
### Enforceable rules. Feed this to AI coding tools before every build.

**Version 2.0** · September 2026 · Owner: Mohanish Ingole
**Companion:** `DESIGN_REFERENCE.md` (rationale, platform detail, examples)
**Machine source:** `design-tokens.json` (canonical token values) — for Sutradhar: `design/tokens.json`

> Copied into this repo on 12 Dec 2026 from the chat where v2.0 was written (MASTER_ENGINE v1 defensive rewrite oversight), unchanged. It is the source the Sutradhar overlay's tokens and states are built from.

---

## 0. HOW RULES ARE MARKED

| Marker | Meaning |
|---|---|
| **MUST** / **MUST NOT** | Hard constraint. Violation is a defect. |
| **SHOULD** / **SHOULD NOT** | Strong default. Deviation requires a documented reason. |
| **MAY** | Permitted when justified. |

**Exception protocol.** A MUST may only be overridden by a platform constraint, an accessibility requirement, a user-task requirement, or a security requirement. Every exception records: rule ID, reason, affected surface, mitigation. Never silently violate.

---

## 1. THE ORDER OF DESIGN

Design proceeds in this order. Skipping upward is the most expensive mistake in this document.

```
user goal → decision → information → interaction → layout → visual treatment
```

**MUST** define what decision each surface supports before designing what it shows.
**MUST NOT** begin layout work before information architecture is settled.

Perfect geometry on a screen nobody understands is still a failure.

---

## 2. FIRST PRINCIPLES

**P1 — Complexity belongs in the system, not the user's head.**
If the user must learn your interface, you moved the work to them.

**P2 — Every surface answers: where am I, what is the state, what next.**

**P3 — Every element earns attention.** Primary surfaces prioritise what supports the current decision. Informational and navigational elements are permitted; decoration competing with content is not.

**P4 — Consistency beats cleverness.** "Feels like people have used it for years" comes from predictability.

**P5 — Defaults MUST work untouched.** Any configuration surface produces a correct result if the user changes nothing.

**P6 — MUST NOT fabricate.** Missing or unresolved data renders as an explicit empty state or em dash. A real zero renders as zero — `null` and `0` are different and MUST be distinguished.

**P7 — Every state is a designed state.** See §6.

---

## 3. LAYOUT LAWS

The unique contribution of this document. These exist because violating them costs days.

### LAW 1 — State is the source of truth
**MUST** derive every element's geometry from current application state and current container geometry.
**MUST NOT** treat stored coordinates as authoritative layout state.

*Caching measurements is permitted. Trusting a stale coordinate is not.*

### LAW 2 — Anchor to relationships, not coordinates
**MUST** position elements from their semantic parent — the row, container, or region they belong to — computed at render time.

*This is the law that prevents controls vanishing when their rows are deleted.*

### LAW 3 — Rendering is deterministic and idempotent
**MUST** produce identical geometry, styles, hierarchy, and interaction availability given the same state.
**Test:** render three times; any difference is a defect.

### LAW 4 — Every region has an explicit overflow policy
**MUST** declare one of: wrap, resize, truncate-with-reveal, scroll, paginate, virtualise, aggregate.
**MUST NOT** allow content to disappear silently or containers to expand without bound.

*Unexpected clipping is a defect. Intentional truncation with an accessible reveal is a design decision.*

### LAW 5 — Layering is explicit
**MUST** define a semantic stack (canvas → content → sticky → dropdown → popover → dialog → overlay → critical alert).
**MUST NOT** allow accidental overlap. Intentional overlays are permitted within the stack.

### LAW 6 — Large collections have a scaling strategy
**MUST** choose: pagination, virtualisation, aggregation, progressive loading, or filter-narrowing.
**MUST NOT** impose arbitrary item caps merely to simplify rendering.

### LAW 7 — Layout stability is a functional requirement
**MUST NOT** allow content to shift unexpectedly from async loading, font loading, data refresh, or text-length change.
**MUST** reserve space for content that will appear later. User-initiated change is fine; unexpected shift is a defect.

### LAW 8 — Responsive and density inputs are first-class
**MUST** treat viewport, zoom, font scaling, orientation, locale, and platform density as inputs that change geometry — not as edge cases.

### LAW 9 — Every dynamic element has a lifecycle contract
**MUST** define: owner, identifier, creation rule, update rule, disposal rule, accessibility state.

### LAW 10 — Bounded content region
**SHOULD** define a horizontal content region and render within it.
**MAY** use horizontal scrolling for intrinsically two-dimensional content — data tables, matrices, spreadsheets — with sticky identifiers and clear affordance.

---

## 4. IMPLEMENTATION OF THE LAWS

**Excel/VBA:** default to delete-by-prefix then redraw from current state. Valid and proven below ~200 dynamic objects. Above that, switch to reposition-in-place while preserving Law 1 and Law 3. Batch all writes, then size once — **MUST NOT** AutoFit after every write.

**Web:** use CSS Grid and Flexbox, which satisfy Laws 1, 2 and 4 natively. **MUST NOT** use absolute positioning for structural layout. Framework reconciliation satisfies Law 3 — do not hand-roll teardown.

**Mobile:** use native layout systems (Auto Layout, Compose, SwiftUI). Same laws, platform-native enforcement.

**Enforcement is mechanical, not disciplinary.** Every platform needs a single render entry point, a naming convention for dynamic elements, and an automated test that adds, deletes, and re-adds rows, then asserts control count and position.

---

## 5. TOKENS

**MUST** hold every visual value in one machine-readable source (`design-tokens.json`).
**MUST NOT** hardcode a colour, size, or spacing value anywhere in any codebase.

```
canonical tokens (JSON)
        ↓ build step
CSS custom properties · VBA .bas constants · mobile constants · deck theme
```

VBA does not read JSON at runtime. A build script generates `Theme.bas`. The JSON is the source of truth; the generated module is a compiled artefact.

**Three levels:** global (raw) → alias (semantic) → component (scoped). **MUST** reference the semantic layer in code.

### Colour
**MUST** give every salient colour a defined semantic or data role.
**MUST NOT** introduce colour for decoration.
**MUST NOT** encode meaning in colour alone — pair with text, icon, or position.
**SHOULD** build on a neutral foundation and reserve strong colour for action, state, and emphasis.
Data-visualisation palettes are exempt from UI-chrome restraint but **MUST** remain accessible and semantically stable.

### Typography
**MUST** define a semantic type scale (display, title, heading, body, supporting, label, metric).
**SHOULD** use one or two typefaces.
**SHOULD** set body line-height near 1.5.
**MUST** tolerate increased text size and spacing without clipping or loss of function.

### Spacing
**SHOULD** use a base-unit scale (4/8). One-off values are permitted when a platform constraint requires them, and **MUST** be documented rather than silently invented.

### Theming
**MUST** resolve semantic tokens per theme (light, dark, high-contrast).
**MUST NOT** embed theme-specific colour inside components.

### Motion
**MUST** treat motion as functional — communicating state change, spatial relationship, progress, or continuity.
**MUST NOT** animate for decoration.
**MUST** respect reduced-motion preferences.
**MUST NOT** make critical information depend on animation.

---

## 6. STATES

**MUST** design every state that users will see, not only the happy path:

`loading · empty · error · success · partial · stale · disabled · read-only · permission-denied · offline · timeout · retrying · conflicting · unsaved (dirty) · no-results · first-run`

**MUST** distinguish **data state** (fresh, stale, partial, missing, error) from **visual state** (loading, displayed, disabled, selected, focused). Conflating them causes interface chaos: a stale report is not an error.

**MUST** give every action visible feedback.
**MUST** structure errors as *what happened → why → what next*, in plain language. Never a raw code alone.

---

## 7. INTERACTION

**MUST** make destructive actions proportionally protected — undo where possible, confirmation where not, typed confirmation for irreversible high-cost actions. **MUST NOT** require ritual confirmation where safe undo is available.

**MUST** provide user control and reversal. Automation without visible control removes awareness.

**MUST** define the full validation lifecycle for every form: required/optional, format, defaults, validation timing, inline errors, form-level errors, value preservation, focus after error, success confirmation.
**MUST NOT** use placeholder text as the only label or instruction.

**MUST** define notification severity, persistence, and acknowledgement. **MUST NOT** deliver critical alerts through transient toasts alone.

**SHOULD** place guidance where the question arises — tooltips, captions, meaningful empty states — rather than in separate documentation.

---

## 8. ACCESSIBILITY

**MUST** meet WCAG 2.2 **AA** as baseline.
**MAY** adopt selected AAA criteria for critical content or known audiences.
**MUST NOT** mandate AAA site-wide — W3C explicitly advises against it.

Accessibility is not contrast alone. **MUST** evaluate: keyboard operability, visible and unobscured focus, semantic structure, accessible names and states, text resize and reflow, non-colour status encoding, target size and spacing, form instructions and errors, status announcements, motion preferences.

**Touch targets:** iOS ~44×44pt · Android ~48×48dp · Web WCAG 2.2 minimum 24×24 CSS px with adequate spacing. **SHOULD** prefer the platform recommendation or larger. Evaluate size *and* separation.

**MUST** verify focus visibility and order after any re-render.

**Test:** would a colour-blind user reading a greyscale printout still understand every status?

---

## 9. INFORMATION ARCHITECTURE

**MUST** give every surface a one-sentence job. Content not serving that job belongs elsewhere.

**Above the fold** answers "what happened and what next."
**SHOULD** show 3–7 primary metrics as a starting heuristic for scan and decision personas. Operational and analytical surfaces **MAY** exceed this when hierarchy is explicit.
**MUST** assign every above-fold metric a role: primary decision · supporting context · exception/alert · diagnostic. **MUST NOT** give all metrics equal visual weight.

**MUST** show a data-freshness timestamp on any surface displaying fetched or computed data.
**SHOULD** lead with exceptions — what needs attention, not everything that exists.
**SHOULD** serve one persona per surface. A screen serving executives, analysts, and operators serves none.

---

## 10. DATA VISUALISATION

**MUST** be able to state a chart's question in one sentence, or delete it.
**MUST** show comparison alongside every metric — versus prior, target, or benchmark. A number alone forces "is that good?"
**SHOULD** round to decision-useful precision. `24.6%` not `24.5932%`.
**SHOULD** start bar-chart axes at zero for magnitude comparison. Deviation and index charts **MAY** differ.
**MUST NOT** use 3D, gauges, or speedometers.
**SHOULD** label directly rather than via legend.

**Data tables MUST define:** sorting, filtering, search, selection, bulk actions, column sizing and visibility, sticky headers, density mode, loading rows, empty results, error results, large-dataset strategy, and preservation of query state across navigation.

---

## 11. INTERNATIONALISATION

**MUST** treat i18n as a layout requirement, not a translation phase.
**MUST** design containers to tolerate 30–100% string expansion.
**MUST NOT** hardcode date format, number format, decimal separator, currency placement, plural forms, text direction, or numeral system.
**MUST** support RTL layout where the product may be localised into RTL languages.
**SHOULD** test with pseudo-localised strings before real translation.

---

## 12. CROSS-PLATFORM CONSISTENCY

Consistency is **semantic before visual**.

**Preserve across platforms:** terminology, information hierarchy, component semantics, interaction intent, state meaning, status language, accessibility intent, iconography meaning.

**Adapt per platform:** geometry, navigation pattern, density, input method, native controls, interaction mechanics.

A button being blue everywhere is not consistency. The same label, same destructive semantics, same disabled behaviour, same feedback — that is consistency.

---

## 13. GATES

### Pre-build — MUST complete before the first line of interface code
- [ ] Fresh research on current platform practice
- [ ] Project design architecture written (template in Reference §A)
- [ ] Tokens defined in machine-readable source; emitters configured
- [ ] Component inventory specified with states and accessibility contracts
- [ ] Layout grid, content region, and layering stack defined
- [ ] Every surface has a one-sentence job
- [ ] All states designed, not just the happy path
- [ ] Render contract and its automated test defined
- [ ] Accessibility baseline agreed

### Pre-ship — MUST pass
- [ ] Render three times → identical
- [ ] Add / delete / delete-all / re-add dynamic rows → controls correct at every step
- [ ] No unexpected clipping, no `###`, no overlap
- [ ] No unexpected layout shift on load or refresh
- [ ] Every empty, error, and partial state correct
- [ ] Every error message states what/why/next
- [ ] Contrast verified; keyboard path complete; focus visible after re-render
- [ ] Tested at 100/125/150% scaling, or across breakpoints
- [ ] Greyscale test passed
- [ ] A first-time user completes the main task unaided

**Testing MUST cover four dimensions:** structural (geometry, overflow, responsive) · behavioural (interaction, state transitions) · accessibility (semantics, keyboard, focus, contrast) · visual (regression against approved references).

---

## 14. THE ONE-LINE TEST

> **Would someone who has never seen this complete their task without asking a question?**

If no, it is not finished — regardless of how it looks.
