# The Golden Corpus Standard

How to compose a fixture in `tests/fixtures/`.

---

## A fixture has two duties

A golden fixture is a **gauge**: it pins rendered bytes, so a refactor that
moves a pixel fails loudly. That duty is obvious, and most test corpora honour
only it.

It is also a **specimen**: it is the most-read FrameForge document that will
ever exist in this repository. It is simultaneously the spec, the tutorial, and
the regression floor. Someone learning what this engine can do will open
`tests/fixtures/` before they open `README.md`, and whatever they find there
they will copy.

A corpus that honours only the first duty pins the wrong thing beautifully. The
standard below exists because we have already done that.

### What the inherited corpus taught us

All six fixtures inherited at the extraction were byte-identical copies of
monorepo files, selected by what upstream happened to demo. Graded by this
engine's own legibility service:

| fixture | verdict |
|---|---|
| `accessibility.fg.yaml` | **error** `type-too-small` 11.0 vs 27.43 · **warn** `low-contrast` 3.06 vs 4.5 · **warn** `type-too-small` 22.0 vs 27.43 |
| `canon-typography.fg.yaml` | clean |
| `connectors.fg.yaml` | clean |
| `table-rows.fg.yaml` | clean |
| `text-spans.fg.yaml` | clean |
| `uml-class.fg.yaml` | clean |

The fixture named `accessibility` — whose own `description` claims it is
"authored to be clean" — is the one that fails, with an `error`. It references
`diagram.png`, which does not exist in this repository, so the engine drew a
missing-asset placeholder and **the golden SVG pinned that placeholder as
correct output**. The regression floor was holding a broken state in place.

That is the failure this standard prevents: not a wrong pixel, but a *right*
pixel of a wrong document.

---

## The unifying idea

**The engine grades its own fixtures.**

The craft gates of the classical page and the checks in
`domain/services/legibility.py` are the same rules. This is not a coincidence —
`LegibilityPolicy` cites its sources in its docstring:

| Craft gate | Source | Engine check |
|---|---|---|
| body contrast ≥ 4.5:1, large ≥ 3:1 | WCAG 2.1 SC 1.4.3 | `contrast_normal`, `contrast_large` |
| measure 45–75 characters | Bringhurst, *Elements*, 2.1.2 | `min_measure_ch` 25, `max_measure_ch` 100 |
| leading opens as measure widens | Johnston (1906) | `min_leading_em` 1.15 |
| type above the legible floor | FrameForge convention | `min_size_fraction` 1/70, `hard_size_fraction` 1/95 |
| margins: inner 1½ · top 2 · outer 3 · foot 4 | Johnston's canon | `flow_layout.content_box` |

So the craft standard needs no separate reviewer. **A well-set fixture is
exactly a fixture that renders with an empty legibility report.** The gate is
executable, and it is the same code the fixture is testing.

---

## The standard

Twelve rules. A fixture that breaks one does not enter the corpus.

### A · Provenance and scope

**A1 — One fixture, one named behaviour.**
The `description` names the engine path it pins, in prose, and says why that
path is worth pinning. "Exercises the flow paginator's `keep_together` retreat
when a block does not fit the remaining column" — not "flow demo".

**A2 — Authored here, never copied.**
No file in this directory may be a copy of a fixture from another repository. A
copied fixture inherits another project's purposes, and its golden inherits
whatever was wrong with it on the day it was copied. Provenance is a property we
check, not a courtesy.

**A3 — Self-contained.**
Every asset a fixture references must exist in this repository. If the engine
draws a placeholder, the fixture is broken and its golden is a lie. No fixture
may depend on a sibling checkout, a network fetch, or an optional extra.

**A4 — Minimal in surface, complete in craft.**
Show the smallest document that reaches the path — no decorative object that
pins nothing. But whatever *is* shown must be correctly set. Minimality governs
how many features appear; it never licenses a badly typeset one.

### B · The craft floor

**B1 — Closed palette, declared once.**
Every colour lives in `defs.tokens.colors` with a role: one `ground`, one `ink`
(never `#000000`), greys drawn from the ink's own scale, and **one** accent with
one duty. No inline hex on any object. A seventh colour must earn its place the
way an italic does.

**B2 — Modular scale, derived from the canvas.**
Sizes are `base * ratio ** step`, with `ratio` one of 1.2 / 1.25 / 1.333 / 1.5.
Set `base = canvas_width / 60`. That places body copy one comfortable step above
the engine's `min_size_fraction` warn floor (`width / 70`) and well clear of the
`hard_size_fraction` error floor (`width / 95`).

> **A canvas unit is not a point.** On a 600-unit canvas the warn floor is 8.6
> units; on a 1920-unit deck it is 27.4. The same literal `16` is comfortable on
> one and an error on the other. Always derive; never transplant a number.

**B3 — Structure in tone before hue.**
Hierarchy must survive the grey test: drained of colour, the reading order must
still read. Rank is carried by size, weight, and position — never by hue alone,
which roughly one man in twelve does not receive as you intend.

**B4 — Hierarchy moves one step.**
Regular against semibold reads as structure; regular against black reads as
noise. Never synthesise: no faux-bold, no slanted roman standing in for an
italic.

**B5 — Measure and leading are one system.**
Body copy sits in the 45–75 character band. A wider column takes more leading,
or becomes two columns — never merely longer lines.

**B6 — Flow pages take the canon.**
A `mode: flow` fixture uses the master margin canon (or an explicit region that
states why it departs). The canon is what the engine implements; a fixture that
overrides it without reason pins an accident.

**B7 — The composition minimums.**
Every fixture, without exception, meets three countable floors:

| | floor | why it is a *testing* rule, not a taste |
|---|---|---|
| **type families** | **≥ 3**, with distinct duties | forces font resolution, the substitution guard, and the metrics path in every fixture — not just the ones that happen to care |
| **palette colours in use** | **≥ 3** beyond the ground | forces `paint_resolver` and the contrast assessor to do real work; a monochrome fixture proves nothing about either |
| **side-by-side renders** | **≥ 2** panels on one canvas | the golden becomes self-evidencing |

*On three families.* Classical practice pairs two faces and treats a third as
the outer limit. The rule survives that scrutiny only because the three carry
**distinct duties**, exactly as a specimen sheet does:

- `serif` — the text face, for continuous copy
- `sans` — the label face, for panel titles, keys and captions
- `monospace` — the data face, for measurements, codes and figures

Three faces chosen by duty is a system. Three chosen by preference is noise, and
B4 still governs: hierarchy moves one step, and no face is synthesised.

*On side-by-side.* Each fixture places two comparable panels on one canvas —
the same content under two conditions, so the behaviour is **visible in the
golden** rather than inferred from it. A reviewer reading the diff sees "the
block moved to page two" instead of trusting that it did.

> **The one documented exemption.** `flow_layout.content_box` resolves the prose
> column from `regions[0]` only, so a `mode: flow` page has exactly one column
> and *cannot* hold two panels side by side. Flow fixtures therefore pair across
> **adjacent pages** (`page-01.svg` against `page-02.svg`), and their sidecar
> names the pair explicitly. Lifting this exemption means implementing
> multi-region flow upstream; until then, pretending the rule applies would be
> the dishonest option.

### C · The gate

**C1 — A positive fixture renders clean.**
`assess_pages()` returns no signal. `overflow_report` and `paint_report` return
none. This is checked before the golden is recorded, and again on every run.

**C2 — A negative fixture declares exactly what it provokes.**
Some paths can only be pinned by tripping a diagnostic. Those fixtures are
legitimate and necessary — but they declare the signal codes they expect in a
sidecar `<stem>.expect.yaml`, and provoking **any other** signal is a failure.
An undeclared signal is a defect; a declared one is a specification.

```yaml
# tests/fixtures/legibility-contrast-floor.expect.yaml
legibility:
  - code: low-contrast
    level: warn
    page: 1
overflow: []
paint: []
```

The expectations live in a sidecar, not in the document, so the `.fg.yaml`
stays a document you would be willing to hand to an author as an example. A
specimen with assertions embedded in it is no longer a specimen.

**C3 — The golden is recorded last.**
`bless_golden.py` refuses to write a golden for a fixture that has not passed
C1/C2. A golden is a consequence of a fixture being correct, never a substitute
for checking.

**C4 — A re-bless is an argument, not a reflex.**
Re-recording rewrites the regression floor. It requires a stated reason for why
the pixels *should* have moved. `make test` never refreshes a golden.

### D · Legibility of the artifact

**D1 — Name by surface and behaviour**: `<surface>-<behaviour>.fg.yaml` —
`flow-keep-together.fg.yaml`, `effects-shadow-stack.fg.yaml`. Not by feature
marketing.

**D2 — Author the YAML to be diffed.** One object per mapping entry where the
schema allows it; stable key order (`type, id, box, style, …`); flow-style
`{}` only for genuinely atomic values like `{size: [600, 400], units: px}`.

**D3 — Keep the golden readable.** A fixture whose golden SVG is too large to
read in a diff is too large to review. If it exceeds roughly one screen,
split it.

**D4 — Comment the intent, not the syntax.** A YAML comment earns its place by
saying why a value is what it is (`# 3 lines / 120 chars — clears the prose
gate, so measure is judged`), never by restating the key.

---

## The canonical skeleton

```yaml
dsl: FrameForge
version: 2.2.0
title: Flow — keep_together retreats to the next page
description: >-
  Pins the flow paginator's keep_together branch: a block that does not fit the
  remaining column starts on the next page rather than splitting. Reaches
  renderer._render_flow_pages -> emit_flow -> measure_flow, the trial-layout
  pass whose telemetry is suppressed. Two pages by construction; a regression
  that splits the block collapses it to one.
lang: en

defs:
  # B1 — closed palette. Ground, ink, two greys off the ink's scale, one accent.
  tokens:
    colors:
      ground: '#fdfcfa'      # warm paper
      ink:    '#1c2733'      # near-black, never #000
      quiet:  '#5a6672'      # second rank
      rule:   '#d8d2c8'      # hairlines
      accent: '#8c2f1f'      # one hue, one duty: structure
    # B2 — base = 600/60 = 10; ratio 1.25. Warn floor is 600/70 = 8.6.
    text_styles:
      body:    {font: serif, size: 10,   color: ink,    lh: 1.4}
      caption: {font: serif, size: 10,   color: quiet,  lh: 1.4}
      h2:      {font: serif, size: 15.6, color: accent, weight: 600}
      h1:      {font: serif, size: 19.5, color: ink,    weight: 600}

  masters:
    text-page:
      # B6 — Johnston's canon at unit = width/20 = 30.
      margin: [60, 90, 120, 45]

pages:
  - mode: flow
    id: keep-together
    master: text-page
    canvas: {size: [600, 400], units: px}
    story:
      - type: heading
        level: 1
        text: The retreat
        style: h1
      # D4 — 4 paragraphs fills the first column to within a block's height
      # of the foot, which is the precondition the branch needs.
      - type: paragraph
        style: body
        text: >-
          ...
```

---

## Verifying

```bash
python tooling/bless_golden.py --check          # C1/C2 for every fixture
python tooling/bless_golden.py --add flow-keep-together
python tooling/bless_golden.py --status         # corpus size and path coverage
```

`--status` reports **which engine paths the corpus reaches**, measured by
coverage, rather than counting fixtures against another repository's corpus. The
question a corpus must answer is "what is unprotected?", not "how many files do
we have?".

---

## Why this is worth the ceremony

Continuous Delivery lists test coverage and cyclomatic complexity as health
signals to read *together* — a corpus is useless if it covers 5% of the code,
and complexity is tolerable only where tests hold it down. Today this engine's
highest-complexity function, `_render_flow_pages` (815 lines, CC 304), has
**1 of 507 statements covered**. It is simultaneously the code most in need of
refactoring and the code least safe to touch.

The Pragmatic Programmer is blunt about what closes that gap: *"In order to
guarantee that the external behavior hasn't changed, you need good, automated
unit testing that validates the behavior of the code."* Fixtures authored to
this standard are that guarantee — and, because they are also specimens, they
teach the craft the engine was built to serve while they do it.

> A letter is a skeleton given voice by a tool.
> A colour is a note played by its neighbours.
> An arrangement is a truce among attractions.
> A fixture is all three, held still so we can prove it did not move.
