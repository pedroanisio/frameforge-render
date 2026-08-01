---
disclaimer:
  notice: >-
    No information within this document should be taken for granted.
    Any statement or premise not backed by a real logical definition
    or verifiable reference may be invalid, erroneous, or a hallucination.
  generated_by: "Claude Opus 5 (1M) via Claude Code"
  date: "2026-08-01"
---

# The Golden Corpus Standard

How to compose a fixture in `tests/fixtures/`.

> **This document governs TIER 1 only.**
>
> The corpus has two tiers, with opposite contracts, and conflating them is what
> kept coverage at ten pages:
>
> | | tier 1 — `tests/fixtures/` | tier 2 — `tests/bulk/` |
> |---|---|---|
> | what it is | **specimens**: the spec, the tutorial, and the floor | **inputs**: real documents, rendered in bulk |
> | authored | here, by hand, to every rule below | copied, with provenance recorded |
> | graded on craft | yes — B0–B7, and the engine grades itself | **no** — nobody reads them for typography |
> | compared | byte-for-byte | by page hash, with `within_tolerance` to classify a miss |
> | size | grown deliberately; one gauge-only (A5). `make golden-status` counts it | `make bulk-status` counts it |
> | governed by | this document | `tooling/bulk_oracle.py`, `tests/bulk/PROVENANCE.json` |
>
> Tier 1 is capped by what a human will craft, which is why it teaches well and
> covers narrowly. Tier 2 has no craft requirement and exists only so that a
> change moving a pixel anywhere in 217 pages fails loudly. Applying B7 to a tier-2
> document and concluding the corpus is broken is the predictable mistake; a test
> (`test_bulk_is_exempt_from_the_specimen_standard`) exists to head it off.
>
> **A2 still means what it says.** Never copy into tier 1 — a specimen must not
> inherit another project's purposes. Tier 2 documents *are* copies, deliberately,
> and `PROVENANCE.json` records their source, commit and retrieval date. What is
> forbidden is pretending a copy was authored here. The **lock** is ours either
> way: upstream's reference SVGs predate this engine's justification and identity
> fixes, so importing them would import known-wrong pixels.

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

The fixture named `accessibility` — whose own `description` claimed it was
"authored to be clean" — is the one that failed, with an `error`. It referenced
`diagram.png`, which does not exist in this repository, so the engine drew a
missing-asset placeholder and **the golden SVG pinned that placeholder as
correct output**. The regression floor was holding a broken state in place.

That is the failure this standard prevents: not a wrong pixel, but a *right*
pixel of a wrong document.

**All six were replaced on 2026-08-01** by fixtures authored here, and every
clause below is now executed by `tests/test_corpus_standard.py` rather than
trusted. Writing them surfaced two engine defects the old corpus had been
rendering past in silence:

- **Authored `id`s were dropped.** `data-reading-order` named objects that no
  element carried — 0 of 35 references across the corpus resolved. The attribute
  was well-formed and completely inert, which reads as an implemented feature.
- **Inert style keys vanished quietly.** A fixture declaring `lh: 1.45` (the
  resolver's *output* field name, not its input `line_height`) rendered at the
  1.4 default with nothing said.

Both are fixed, and both now have a test. A corpus that is read as a specimen
finds this class of bug; a corpus that only pins bytes never will.

### And then someone looked at the pictures

The clauses above are read off the YAML and the emitted string. Later the same
day the ten golden pages were rasterized through headless Chromium and **looked
at**, and four more defects fell out — every one of them well-formed,
non-crashing SVG that the byte floor had been pinning as correct:

| what the picture showed | what it was |
|---|---|
| justified copy visibly letterspaced inside its words | `lengthAdjust="spacing"` spreads slack across every glyph advance, and Knuth's tolerance was set at 3.0, admitting a line stretched to three times its own stretchability |
| the "three runs" panel identical to the "one flat run" control beside it | inline runs were dropped the moment the copy wrapped — the exact regression that fixture's `description` says it exists to catch, blessed into its own golden |
| `publicsha256: str {readOnly}` in a class box | the visibility *keyword* concatenated onto the member name instead of the UML glyph |
| a column of decimals set flush left | per-column `align` was implemented, documented nowhere, and reached by no fixture |

Two of those had a fixture written specifically to catch them. Neither did,
because a fixture catches a regression *from* its golden and cannot catch a
defect blessed *into* it. The gap closes only by rendering the corpus and reading
it — [README's "Look at the corpus, not only at its bytes"](../../README.md)
gives the script. Do it whenever a golden is re-blessed, and the reason for the
re-bless (C4) should say what the picture showed.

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

**A5 — A gauge-only fixture declares itself.** ✅ *Written 2026-08-01.*
This document opens by saying a fixture has two duties: it is a **gauge** that
pins bytes and a **specimen** that teaches. Almost every fixture serves both.
One does not.

`vitreous.fg.yaml` is 58,545 lines of generated atlas — filter chains, pattern
tiles, conic ramps, fractal noise, blend modes and raster post, at a scale no
hand-authored specimen reaches. It pins engine paths nothing else in the corpus
touches, and it teaches nothing about craft: its title is a deliberate
0.55-opacity watermark and its colophon is 8pt, because that is what the
document *is*.

A fixture in that position declares `role: gauge` in its C2 sidecar, and this
standard excuses it from exactly two clauses:

| excused | why |
|---|---|
| **B1** (closed palette) | B1's teeth are that someone *chose* a palette. An atlas has seventy colours, and declaring all seventy would satisfy the letter of the clause while emptying it — a list scraped back out of the render is not a choice. |
| **B7** (the pairing half) | Pairing exists so a behaviour is visible *in the diff* to a reviewer comparing two panels. A document that is only ever a byte gauge has no such reviewer, and an atlas is not a comparison sheet. |

**Nothing else is excused, and that is the whole design.** A1 still applies — a
gauge must say what it pins, in prose, or it is an unexplained blob. So do C1
and C2 (its signals are *declared*, not switched off — 51 legibility findings
and 20 warnings, each one a two-way claim), C5, D, E, and the byte floor in both
targets. B7's other half — three type families with distinct duties — is
deliberately **not** excused, and that mattered: the exemption-shaped failure
`only []` was the first visible symptom of 56 text objects being silently
dropped (C5). An exemption that had swallowed the whole clause would have hidden
the defect that motivated writing this one.

The role is read from the sidecar and never inferred from a fixture's shape,
because an inferred exemption grows quietly — any document failing B1 could earn
it by failing harder. `test_a5_the_gauge_exemption_is_narrow_and_enumerated`
pins the excused set as data, and
`test_a5_the_gauge_exemption_does_not_blunt_the_gate` is the negative control:
if the corpus ever became mostly gauges, or a truthy default let every fixture
claim the role, that test fails.

### B · The craft floor

**B0 — Declare the reserved `body` style, always.**
`body` is the document default every text surface cascades from (ADR-0006 /
GH #74) — table cells, UML compartments and flow prose all resolve through it.
Omit it and they fall back to the engine's sanctioned constant, `serif` at
`#1c1c1c`. That is a real face and a real colour, so nothing *looks* broken:
the palette is breached and the type scale abandoned, silently, in exactly the
places a fixture is least likely to be inspected closely. Two fixtures in this
directory were built wrong this way before the rule was written down.

**B1 — Closed palette, declared once — and the RENDER is what is counted.**
Every colour lives in `defs.tokens.colors` with a role: one `ground`, one `ink`
(never `#000000`), greys drawn from the ink's own scale, and **one** accent with
one duty. No inline hex on any object. A seventh colour must earn its place the
way an italic does.

> **The engine is bound by this too.** The clause used to be read as a rule about
> what a *fixture* declares, so nobody counted what the *renderer* contributed.
> `UmlRenderer` was contributing two colours — a `#999` compartment divider and
> `#222` member text — into the one fixture whose object type reached that code,
> while the box around them resolved `fill` and `stroke` from the tokens
> correctly. One object, painted half in the author's palette and half in the
> renderer's, in the only fixture nobody had grepped. `test_corpus_standard.py`
> now diffs every hex in the emitted SVG against `defs.tokens.colors`, so a
> palette breach fails wherever it comes from. White is exempt (the SVG root
> paints the page ground before any object exists), and an out-of-profile object
> type still draws its loud out-of-palette placeholder on purpose — that is the
> renderer saying it could not draw something, and making it blend in hides it.

> **Synthesised paint is judged by ownership, not membership.** A conic gradient
> has no SVG primitive, so the engine interpolates the ramp itself and every step
> lands in the markup — where a `<linearGradient>` emits two stops and lets the
> rasterizer interpolate off-document. Counting those steps as undeclared would
> have banned conic gradients from the corpus outright, which is an accidental
> prohibition rather than a decision: the steps are no less palette-owned, since
> each one is determined entirely by two colours the fixture declared.
>
> So inside a `<pattern>` a colour must lie **on a segment between two declared
> colours**; everywhere else it must be declared outright. This is a narrower
> relaxation than it sounds — a colour off every declared segment still fails, so
> the `#999` divider above is caught exactly as before, and
> `test_b1_the_ramp_exemption_does_not_blunt_the_gate` is the negative control
> that keeps it that way.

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

> **The flow exemption, and how it ended.** This clause used to read: "`flow_
> layout.content_box` resolves the prose column from `regions[0]` only, so a
> `mode: flow` page has exactly one column and *cannot* hold two panels side by
> side", and it excused flow fixtures into pairing across **adjacent pages**
> instead. It closed with "Lifting this exemption means implementing
> multi-region flow upstream" — which is exactly what happened.
>
> `FlowRegion.columns` is implemented. A two-column flow page holds two panels
> on one canvas, and the columns ARE the pair:
> `flow-two-column-measure.fg.yaml` and `flow-citations-bibliography.fg.yaml`
> satisfy B7 the ordinary way. The adjacent-page form remains **legal and
> useful** — a single-column fixture whose subject is pagination (a page break,
> a repeated table header, a keep-together retreat) genuinely has nothing to set
> beside anything, and forcing it into two columns to satisfy a clause would be
> composing for the gate rather than for the reader. What is gone is the claim
> that flow *cannot* do it.
>
> A flow fixture therefore pairs across columns when its subject is the measure,
> and across pages when its subject is the break. Both are stated in the
> `description`, which is where a reviewer looks for what the pair is proving.

### E · Determinism — the metrics pairing

A golden is a claim that *these exact bytes* are correct. That claim is only
meaningful if the bytes are reproducible on a machine that is not yours.

**E1 — A fixture declares its metric mode, and the corpus renders in one.**
The engine has two measurement providers, and they do not agree:

| mode | provider | reproducible? |
|---|---|---|
| **estimate** (today's default) | per-character `avg` width | yes — pure arithmetic, no host input |
| **real** | glyph advances from a resolved font file | **only if the font set is pinned** |

`real_metrics_enabled(None)` returns `False` unless `FRAMEFORGE_REAL_METRICS`
opts in — a deliberate choice, so that "author-time measurement and layout-time
fitting" cannot silently disagree merely because `fontTools` happens to be
installed.

**E2 — The corpus renders through a pinned closure.** ✅ *Landed 2026-08-01.*
`tests/fonts/corpus.fp` carries five faces as exact bytes; `tooling/corpus_render.py`
imports it into a cold store at `tests/fonts/.store/` and injects it via
`Renderer(metrics_provider=…)`. Measured: the closure changes the pixels versus
the estimate, and a warm store and a cold store agree byte-for-byte.

**E3 — Never bless against host fonts.** The `metrics` extra measures *real*
advances, which sounds strictly better, but its chain is
`get_font_metrics(family)` → `_resolve_font_file()` → **`fc-match` against the
host's font directory**. On the machine this standard was written, `serif`
resolves to `NotoSerif-Regular.ttf`. On a host without Noto it resolves to
something else, advances change, line breaks and pagination move, and the golden
diverges with nothing failing to say why. That mode is for applications, never
for the corpus.

**E4 — Only pinned faces, and again the RENDER is what is counted.**
`corpus_render` renders `strict=True`, so an unpinned family raises instead of
quietly measuring by estimate. Strict alone is not enough — it only fires when a
face is actually *measured*, and a fixture that never wraps text never invokes
the provider — so `test_corpus_standard.py` also checks every declared
`font_family` against the closure statically. Add a face with
`tooling/build_closure.py`, then re-bless.

Both of those checks read the **fixture**, and neither could see a face the
**engine** injected: `UmlRenderer` hardcoded `font-family:sans-serif`, a bare
generic no closure can pin. Those runs measured by estimate while the page
around them measured exactly — the determinism guarantee split in half, inside
one object, silently. A third check now asserts that no emitted `font-family`
is a bare generic, so every face in the output resolves to pinned bytes.

**E6 — One generic-to-face map, shared by both tiers.** ✅ *Landed 2026-08-01.*
A closure pins **faces**. A generic (`serif`, `sans-serif`, `monospace`) is not
a face — it is a request for whatever the host thinks it means, which is the
thing a closure exists to remove. So a generic resolves only through a map this
repository owns, and strict mode correctly refuses one without it.

That map lived in `tooling/bulk_oracle.py`, and tier 1 had no equivalent. Same
closure, same cold store, two different answers to "what is `serif`" — while
bulk_oracle's own header promised the tiers "can never disagree about what a
face is". A tier-1 fixture naming a generic raised `UnavailableFontError`, the
renderer skipped the object, and C5 above is what that cost.

The map is now declared once, in `tooling/corpus_render.py`, and `bulk_oracle`
imports it; `test_both_tiers_resolve_a_generic_family_the_same_way` asserts they
are the same object, so a second copy cannot reappear quietly. Changing a line
in it moves pixels across **both** tiers and requires a re-bless and a re-lock.

**E5 — Rebuilding the closure is a pixel-moving act.** If a face resolves to
different bytes than last time (a system font upgrade), every golden changes.
That is why `build_closure.py` is a separate human-run command with its own
diff, and why the `.fp` is committed.

### C · The gate

**C1 — A positive fixture renders clean, and loses nothing to its own boxes.**
`assess_pages()` returns no signal. `overflow_report` and `paint_report` return
none. This is checked before the golden is recorded, and again on every run.

Only the legibility half of that was ever executed. The overflow half was
written down and trusted, and it does not hold by luck: editing a fixture's copy
— to describe a feature more accurately, say — pushes a line past the box it was
measured for, and the render clips it mid-sentence while every other gate stays
green, including the byte floor, which cheerfully pins the truncated text. Both
halves are now code.

**C2 — A negative fixture declares exactly what it provokes.** ✅ *Executed
2026-08-01.*
Some paths can only be pinned by tripping a diagnostic. Those fixtures are
legitimate and necessary — but they declare the signal codes they expect in a
sidecar `<stem>.expect.yaml`, and provoking **any other** signal is a failure.
An undeclared signal is a defect; a declared one is a specification. Failing to
provoke a *declared* one is equally a failure: a sidecar is a two-way claim.

```yaml
# tests/fixtures/legibility-justified-measure.expect.yaml
legibility:                       # assess_pages(), matched on (page, code, level)
  - code: justified-measure-too-short
    level: warn
    page: 1
overflow: []                      # renderer truncations, matched on (id, kind)
warnings:                         # renderer diagnostics, matched on kind
  - kind: justification_relaxed
```

**Three keys, and no others.** A render warning *is* a signal, so `warnings`
is governed on the same terms — the corpus-wide no-warnings gate subtracts what
a sidecar declares rather than being switched off for that fixture. There is
deliberately no `paint` key: this tree emits no paint report to assert against,
and accepting the key would make a sidecar look enforced when nothing reads it.
A sidecar naming an unknown key fails.

Until 2026-08-01 this clause was prose. Nothing read a sidecar, C1 asserted
emptiness over the whole corpus, and a negative fixture therefore could not be
admitted at all — which is why the justified-measure floor shipped in 1.3.0 with
unit tests and no specimen.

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

**C5 — An object either renders or is declared lost.** ✅ *Executed 2026-08-01.*
`Renderer` files an object it could not draw under
`diagnostics["skipped_objects"]` and draws nothing. That is reasonable. What was
not reasonable is that **no gate in this repository read that key**: C1 reads
`warnings`, C2 reads the sidecar, the legibility report grades what *is* on the
page, and the byte floor pins whatever came out.

So an object that disappeared took its own evidence with it. `vitreous.fg.yaml`
lost **all 56** of its text objects this way — eight pages of an atlas rendered
with no type on them at all, a golden that faithfully pinned the loss, and a
green suite. The only gate that noticed reported `only []` type families, which
reads as a complaint about craft three clauses away from the truth.

A byte golden cannot catch this alone: it pins an absence as faithfully as it
pins content. C1 already says the same thing about overflow — the floor
"cheerfully pins the truncated text" — and it holds with more force here,
because a truncation leaves a visible stump and a skip leaves nothing.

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
uv run pytest tests/test_corpus_standard.py    # every clause above, per fixture
python tooling/bless_golden.py --status        # corpus size and path coverage

# Record the golden. A fixture authored here is already in the corpus, so it is
# --rebless; --add takes a PATH and is for importing one from elsewhere.
python tooling/bless_golden.py --rebless flow-keep-together
python tooling/bless_golden.py --add ../elsewhere/tests/fixtures/x.fg.yaml
```

`bless_golden.py` has no `--check`, and does not itself enforce C3: it will
record a golden for a fixture that has not passed C1/C2, so **run the gate
first**. Closing that hole means moving the clause checks out of the test module
and into a tool both can call.

`--status` reports **which engine paths the corpus reaches**, measured by
coverage, rather than counting fixtures against another repository's corpus. The
question a corpus must answer is "what is unprotected?", not "how many files do
we have?".

---

## Why this is worth the ceremony

Continuous Delivery lists test coverage and cyclomatic complexity as health
signals to read *together* — a corpus is useless if it covers 5% of the code,
and complexity is tolerable only where tests hold it down. This engine's
highest-complexity function is `_render_flow_pages`, and when this section was
first written it carried **1 of 507 statements covered**: simultaneously the
code most in need of refactoring and the code least safe to touch.

That has inverted. The 2026-08-01 pass added multi-column layout, citations,
code listings, table detail and closure-backed measurement to that same
function, and every one of them landed against a corpus that renders 48 tier-1
pages byte-for-byte and 217 tier-2 pages by hash. The function is longer than
it was; it is also, for the first time, safe to change — which is the order the
two health signals actually have to be fixed in.

The Pragmatic Programmer is blunt about what closes that gap: *"In order to
guarantee that the external behavior hasn't changed, you need good, automated
unit testing that validates the behavior of the code."* Fixtures authored to
this standard are that guarantee — and, because they are also specimens, they
teach the craft the engine was built to serve while they do it.

> A letter is a skeleton given voice by a tool.
> A colour is a note played by its neighbours.
> An arrangement is a truce among attractions.
> A fixture is all three, held still so we can prove it did not move.
