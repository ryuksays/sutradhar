# DESIGN REFERENCE
### Companion to `DESIGN_CONSTITUTION_CORE.md` — platform detail, rationale, templates

**Version 2.0** · September 2026

> Copied into this repo on 12 Dec 2026 from the chat where v2.0 was written, unchanged.

Read the Core first. This document explains, extends, and translates it per platform. Where the two conflict, Core wins.

---

## A. PROJECT DESIGN ARCHITECTURE TEMPLATE

Produce this before building. Every section filled.

```markdown
# [PROJECT] — Design Architecture

## Platform and constraints
Target platform(s), screen sizes, technical limits, accessibility target,
locales, theme modes

## Personas and jobs
Who uses this · what each needs · which persona each surface serves

## Surface inventory
Every screen/sheet/page + its one-sentence job

## Information architecture
Navigation model · wayfinding · progressive disclosure paths

## Interaction architecture
Actions · destructive protection · undo model · form validation lifecycle ·
notification severity model

## Layout architecture
Content region · grid · zones · layering stack · above-fold budget ·
overflow policy per region

## Responsive architecture
Breakpoints or scaling targets · density modes · zoom/font-scale handling ·
locale expansion allowance · orientation · safe areas

## Tokens
Source file location · emitters configured · colour roles · type scale ·
spacing scale · motion tokens · theme modes

## Component inventory
Each component: anatomy · states · accessibility contract · tokens consumed

## State catalogue
For each surface: loading · empty · error · partial · stale · first-run

## Data visualisation
Chart types permitted · sizes · placement relative to numbers · palette

## Guidance layer
Tooltip conventions · empty-state copy · onboarding strategy

## Render contract
Entry point · naming convention · disposal rule · automated idempotency test

## QA plan
Structural · behavioural · accessibility · visual regression · task-level
```

---

## B. EXCEL / VBA — PLATFORM HAZARDS

Excel is a grid, not a canvas. Most Excel UI failure comes from ignoring that.

### B.1 Shapes and placement
Excel exposes `Shape.Placement` (`xlFreeFloating`, `xlMove`, `xlMoveAndSize`). Shapes *can* attach to cells.

The real rule is not "shapes aren't anchored" — it is: **shape coordinates are never authoritative layout state.** Use placement modes where helpful, but always retain a semantic mapping from element to the content it represents, and recompute from that mapping.

### B.2 Render strategy by object count
- **Below ~200 dynamic objects:** delete-by-prefix then redraw. Simple, proven, satisfies Laws 1–3.
- **Above that:** reposition in place, preserving determinism. Teardown at high object counts degrades performance and clears the undo stack.

Wrap renders with `Application.ScreenUpdating = False` and restore in all exit paths.

### B.3 Column sizing — measure, decide, apply
**Do not AutoFit after every write.** Batch writes, determine geometry once, apply once per render phase.

Each column declares: preferred width · minimum · maximum · overflow strategy.

`###` is a genuine display failure for numeric and date content — but the fix is correct number format plus bounded width, not unbounded AutoFit. Unbounded AutoFit produces jitter, wildly varying widths, and misalignment across renders.

### B.4 Merged cells — avoid in dynamic regions
Merged cells break AutoFit and row-height calculation. **Do not use merged cells for dynamic labels, cards, tables, forms, or any region whose dimensions are recalculated.**

Prefer: Center Across Selection · dedicated layout columns · shapes · explicitly sized regions.

If unavoidable, their row-height and width behaviour must be explicitly tested.

### B.5 Avoid Select and Activate
Microsoft's own guidance is to manipulate ranges without selecting them. Use explicit worksheet, range, chart, and shape references.

Activate only when Excel genuinely requires interactive foreground state — and treat the "unhide → activate → re-hide" pattern as a last resort, not a technique.

### B.6 Sheet visibility is structure, not security
`xlSheetVeryHidden` is a presentation and structure mechanism. **It is not a security boundary.** Never rely on it to protect credentials, secrets, or sensitive data.

Hide internal sheets; **never rename** sheets referenced by literal name in code. Hiding is safe; renaming breaks every literal reference.

### B.7 Workbook lifecycle
Define explicit behaviour for: `Workbook_Open` · `Workbook_BeforeClose` · recovery after an interrupted macro · restoration of calculation state, screen updating, and event state · protected sheets · missing sheets · missing named ranges · broken external links · stale cached data · macros-disabled state.

**Self-heal:** verify required sheets on open, recreate and re-theme any missing, and report plainly what was repaired.
**Protect workbook structure** to prevent accidental sheet deletion; unprotect programmatically when writing.

### B.8 Other Excel specifics
- Named ranges over literal addresses
- Freeze panes below headers on scrollable surfaces
- Gridlines off on presentation surfaces, on for data tables
- Read content files as UTF-8 explicitly; mojibake (`â€¢`, `â†'`) is an encoding bug at the read, never fix by character replacement
- Handle filtered and hidden rows when anchoring controls
- Define print and PDF export layout
- Performance budget: shape count, volatile functions, recalculation
- Version-control the theme module
- Design above-fold for 1920×1080 at 100%; verify at 125% and 150%

---

## C. WEB

- **Use CSS Grid and Flexbox for structural layout.** They satisfy Layout Laws 1, 2, and 4 natively. Ban absolute positioning for structure.
- Framework reconciliation (React and similar) satisfies Law 3 — do not hand-roll teardown.
- Semantic HTML is the accessibility foundation, not an add-on.
- CSS logical properties for RTL support; container queries where available.
- Skeleton loading states matching final structure, to prevent layout shift.
- **Performance:** track Core Web Vitals — LCP ≤ 2.5s, INP ≤ 200ms, CLS ≤ 0.1 at the 75th percentile. Define task-specific budgets rather than a universal interaction threshold.
- **Device strategy:** design for the actual device distribution of *your* product, measured from analytics. Do not apply a global mobile-share statistic as a design rule.

---

## D. MOBILE

- Touch targets per platform (see Core §8); evaluate size *and* spacing.
- Vertical scrolling over complex multi-column layouts.
- Thumb-reachable primary actions.
- Safe areas: notches, home indicators, status bars, keyboard, orientation.
- Dynamic type support — layouts must survive user font-size changes.
- Respect platform navigation conventions (bottom tabs vs drawer) while keeping tokens identical.
- 3–5 critical metrics on mobile analytics surfaces — mobile users check, they do not analyse.

---

## E. PRESENTATIONS

- One idea per slide.
- Same tokens as the product.
- ~24pt body and 36pt+ headings as a practical default for projection — adjust for room, screen, and distribution method.
- Charts follow the same integrity rules.
- Consider deck accessibility if distributed digitally.

---

## F. CHART SELECTION

| Question | Chart |
|---|---|
| Change over time | Line |
| Comparison across categories | Bar (horizontal for long labels) |
| Part of a whole | Stacked bar or table — pie only for coarse, few-category cases |
| Relationship between two variables | Scatter |
| Distribution | Histogram |
| Single value vs target | Number + delta, or bullet — never a gauge |
| Many small comparisons | Small multiples |
| Dense categorical intensity | Heatmap |
| Hierarchical proportion | Treemap (with caution) |

Consistent heights across a row. Resize or remove any chart too small to read.

---

## G. ANTI-PATTERN CHECKLIST

Each of these has cost real time.

**Layout**
1. Trusting stored coordinates instead of deriving from state
2. Controls that vanish when their content rows are deleted
3. Unbounded AutoFit producing jitter and misalignment
4. `###` or unexpected clipping
5. Accidental overlap from undefined zones
6. No layering stack — modals and tooltips colliding
7. Unexpected layout shift on load, refresh, or font load
8. Merged cells in dynamic Excel regions
9. Content rendering outside the intended region
10. Ignoring zoom, font scaling, and locale expansion

**Visual**
11. Colour as decoration rather than signal
12. Meaning carried by colour alone
13. Arbitrary spacing instead of a scale
14. Unclear type hierarchy
15. Hardcoded values instead of tokens
16. Single-mode tokens with no theme resolution

**Information**
17. Equal visual weight for all metrics
18. Charts answering no stated question
19. Numbers with no comparison — "is that good?"
20. False precision
21. Truncated axes exaggerating change
22. Serving all personas on one surface
23. No freshness timestamp

**Interaction and state**
24. Missing feedback after actions
25. Undesigned empty states that look like bugs
26. Raw error codes shown to users
27. Only the happy path designed
28. Conflating `null` with `0`
29. Conflating data state with visual state
30. Automation without visible control or reversal
31. Ritual confirmation where undo would be better
32. Placeholder text as the only label

**Process**
33. Retrofitting layout instead of designing it
34. Help hidden in documentation nobody opens
35. Designing screens in isolation rather than flows
36. No automated render-idempotency test

---

## H. GOVERNANCE

- Tokens and components are **versioned**; changes go through a changelog.
- Deprecation has a policy, not a silent removal.
- One owner for the token source.
- Design QA runs as automated tests, not as a manual checklist read once.
- This document is reviewed when a new platform is added or a significant failure class is discovered.

---

## I. WHY THE NUMBERS ARE HEURISTICS

Several rules commonly stated as laws are not evidence-backed:

- **"3–7 KPIs"** derives from Miller's 7±2, which concerns working memory, not visual scanning of a persistent display. It is a good default for scan-and-decide surfaces and wrong for monitoring surfaces. Hierarchy matters more than count.
- **"Maximum 5 colours"** confuses defined tokens with simultaneously salient signals. Mature systems define dozens of colour tokens under semantic roles. Limit salience, not vocabulary.
- **"44×44 touch targets"** is Apple's figure. Android specifies 48×48dp; WCAG 2.2 AA sets a floor of 24×24 CSS px with spacing exceptions.
- **"100ms interaction"** predates Core Web Vitals, which uses INP ≤ 200ms at the 75th percentile.

State defaults as defaults. An AI agent will enforce an absolute rule literally, and folklore enforced mechanically creates new defects.
