# frameforge-render

The FrameForge v2 **render engine**: solve a document into SVG, HTML, or
TikZ/PDF, and report what the render actually did — overflow, legibility, paint
intent, accessibility semantics.

This began as the monorepo's `frameforge.rendering` bounded context, extracted
unchanged. **Since 2026-08-01 it is the source of truth for the engine**: the
monorepo depends on this distribution rather than owning the code, so fixes land
here first. See [docs/migration-source-of-truth.md](docs/migration-source-of-truth.md)
for what that changed and what it means for contributors.

> Part of the FrameForge family. See the root
> [frameforge](https://github.com/pedroanisio/frameforge) repository.

## The engine takes a `dict`

The single most useful thing to know about this package is what it does *not*
depend on:

```python
from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer

svgs = Renderer(normalize_doc(doc)).render_pages()   # doc is a plain dict
```

No pydantic. No `frameforge-api`. No `frameforge-sdk`. `Renderer` accepts a plain
mapping, so anything that can produce a FrameForge document — the SDK, a JSON
file, an LLM, another language — can render it here. Validation is deliberately
*not* this package's job; that lives in `frameforge-sdk`.

That property is what made the extraction one rewire wide, and
`tests/test_package_invariants.py` enforces it rather than trusting it.

## Layering

```
domain/           pure, backend-agnostic core — geometry, resolvers, layout,
                  and the diagnostics services (overflow, legibility,
                  paint intent, a11y)
application/      use cases — Renderer, normalize, audit, table/UML/dimension
infrastructure/   adapters — SVG / HTML / TikZ painters, LaTeX engine,
                  Chromium + cairo rasterizers, font metrics, raster post
```

Dependencies flow one way: `infrastructure -> application -> domain`.

## Install

```bash
pip install frameforge-render
```

The core install is `pyphen` and the standard library. Everything heavier is an
extra, and every extra degrades gracefully rather than failing:

| extra | brings | absent it |
|---|---|---|
| `fonts` | `frameforge-fonts` | no exact measurement; text falls back to `metrics` or the estimate |
| `metrics` | `fonttools` | text measures by per-character estimate, not real advances |
| `browser` | `playwright` | no Chromium raster (the reference raster path) |
| `cairo` | `cairosvg` | no driver-free PNG raster |
| `raster` | `pillow`, `numpy` | `Page.post` blur/bloom/grain are no-ops |
| `loader` | `pyyaml`, `jsonschema` | `.yaml` documents must be parsed by the caller |

`pyphen` is core rather than optional on purpose: justified flow layout
hyphenates with Liang patterns (ADR-0003), and its absence would change line
breaks — the golden corpus would stop being reproducible.

## How text is measured

There are three providers, and the difference between them is *whose machine
decides the answer*:

| mode | how it measures | reproducible elsewhere? |
|---|---|---|
| **estimate** (default) | per-character `avg` width | yes — pure arithmetic |
| **`metrics`** | real advances from the file `fc-match` picks | **no** — host fontconfig decides |
| **`fonts`** | HarfBuzz over SHA-256-pinned bytes from a `.fp` closure | yes — the bytes travel with the document |

```python
from frameforge_fonts import closure_provider
from frameforge_render.application.renderer import Renderer

svgs = Renderer(doc, base_dir,
                metrics_provider=closure_provider(
                    "corpus.fp",
                    strict=True,
                    generics={"sans-serif": "Inter"},
                )).render_pages()
```

The middle row is the trap. It measures *real* glyph advances, which sounds
strictly better — but it finds the font by asking the host, so the same document
paginates differently on a machine with different fonts installed, and nothing
reports it. The `fonts` extra removes the host from the path entirely: a
[`frameforge-fonts`](https://github.com/pedroanisio/frameforge-fonts) closure
carries the exact bytes, content-addressed, and shaping applies real kerning and
OpenType features over them.

`frameforge-fonts` owns the provider. The historical
`frameforge_render.infrastructure.font_closure` module re-exports that public
surface for compatibility; new code should import from the owning package.
Reuse the same provider in SDK `measure_text`/`wrap_text` and
`validate_static_rules`, then pass it here. `diagnostics["metrics_mode"]` is
`"closure"`, distinct from host-bound `"real"` and arithmetic `"estimate"`.

**The golden corpus renders this way.** `tests/fonts/corpus.fp` pins its five
faces; every run imports it into a cold store under `tests/fonts/.store/`, so a
golden recorded on a laptop reproduces byte-for-byte in CI. `strict=True` means
a fixture naming an unpinned face fails loudly instead of quietly measuring by
estimate and pinning the wrong pixels. See
[tests/fixtures/STANDARD.md](tests/fixtures/STANDARD.md).

Install and verify the closure path with:

```bash
pip install 'frameforge-render[fonts]' 'frameforge-sdk[metrics]'
ff-fonts --store .frameforge-font-store import corpus.fp
```

If strict rendering reports `no face in the closure satisfies ...`, add that
face to the `.fp` or map the document's generic family to a concrete pinned
family. Do not enable permissive fallback for golden/CI renders.

Font **substitution** warnings do not need the `metrics` extra: the fontconfig
half of `font_metrics.py` is stdlib-only (`fc-match`), so the engine still tells
you when the rasterizer is about to draw a face you did not ask for. The guard
is suppressed under a closure, where there is no measure-time/render-time gap
for it to warn about.

## How text is set

### Where a lone line sits in its box

A text object's `box` is a box, not a baseline. A **single** line centres in it
optically: the engine emits the box centre as the element's `y` and asks the
consumer to seat the line on the font's own ascent/descent midpoint, rather than
guessing a line-box ratio the font may not share.

```svg
<text y="48" dominant-baseline="central" …>One measure, two alignments</text>
<!--      ^ the CENTRE of box [40, 32, 820, 32] — not a baseline -->
```

The two halves are one decision. `y` at the box centre is only correct under
`dominant-baseline: central`; without the attribute every consumer reads it as
the alphabetic baseline and lifts the line by `(ascender + descender) / 2` —
0.35em in a typical text face. TikZ, which has no such attribute, answers the
same request by anchoring the node on `mid` instead of `base`; HTML inherits the
SVG spelling. A backend that can do neither must seat the line itself.

Two consequences worth knowing:

- **`align` does not move the vertical seat.** A justified panel and a ragged
  panel of the same copy in the same box sit on the same line. (They did not
  always: the justified branches once dropped the attribute and kept the `y`,
  so justified lines rendered 0.35em high. See the CHANGELOG.)
- **A `line_height` taller than the box is contained, not spilled.** One 23.4px
  line at `line_height: 1.45` has a 33.93-unit line box, so in a 32-unit box the
  engine wraps the element in a clip-path at exactly the box. Seated correctly
  the ink clears it comfortably; the clip is a containment guarantee, not a
  trim. If you want the *ink* to define the box, set the box from the ink.

A **multi-line** object top-anchors on a baseline grid instead, and is never
given the centred seat — `central` applied to a paragraph's first baseline would
push the whole block down by the same offset.

### Inline runs (`text.spans`)

A text object may declare its content as runs instead of a string. Each run
inherits the object's family, size and weight, and overrides only what it names:

```yaml
- type: text
  id: notice
  box: [56, 126, 292, 100]
  style: body
  spans:
    - text: 'Shipping is '
    - {text: free, style: emphasis}          # a style ref, or an inline dict
    - text: ' on every order over thirty-five, '
    - {text: excluding freight, style: aside}
    - text: ' and it always has been.'
```

**Runs survive wrapping.** They are re-sliced onto every line the copy breaks
to, so `excluding freight` stays grey and italic whether it lands on one line or
straddles two. Each line is emitted as its own `<text>` with a styled `<tspan>`
per run.

Two cases are worth knowing:

- **Justified spans** open word gaps, exactly as plain justified prose does —
  never `lengthAdjust="spacing"`, which letterspaces inside the words.
- **A line that no longer corresponds to its source** — an ellipsized line
  contains a character the source never had — sets **flat**, in the parent
  style. The emphasis is lost, which is visible; the alternative is painting it
  onto the wrong words, which is not.

A run declaring `kind: link` with an `href` becomes a real SVG `<a href>` around
that run, and survives wrapping the same way — a link broken across two lines
emits one anchor per line, which is what every consumer expects:

```yaml
  spans:
    - text: 'Read the '
    - {kind: link, href: 'https://example.org/spec', text: full specification}
    - text: ' before filing.'
```

### Glyph paint: `color`, and `fill` as its SVG spelling

A text style sets its ink with `color`. `fill` — the SVG spelling of the same
property — is accepted as a lower-priority synonym, so a document that declares
both keeps `color`:

```yaml
style: {color: ink}                  # the FrameForge property
style: {fill: '#8c2b0f'}             # the SVG one; same effect
style: {fill: '#8c2b0f', color: ink} # `color` wins
```

A **paint object** as `fill` (a gradient or pattern) is not glyph paint: filling
glyphs with a ramp means clipping the paint to their outlines, which this engine
does not do yet. The text renders in its resolved `color` and the render reports
`text_fill_unsupported` — the limit is stated, not left to be inferred.

### Style keys the text resolver does not read are not therefore dead

An object's `style` block is read by more than the text resolver. Compositing
(`opacity`, `mix_blend_mode`, `filter`, `visibility`, `clip_path`, `isolation`),
the box (`padding`, `border_radius`, `box_shadow`, `outline`, `transform`) and
the table family (`cell_*`, `header_*`, `zebra_fill`) are all resolved elsewhere
in the pipeline from the same dict.

`inert_style_key` fires only for a key **no** consumer reads — the case it was
written for, an author reaching for the resolver's own output field name:

```yaml
style: {lh: 1.45}        # inert_style_key: "Did you mean 'line_height'?"
style: {opacity: 0.55}   # not inert — composited as <g style="opacity:0.55">
```

### A declared reading order

`page.reading_order` names object ids in the sequence a reader should traverse,
which need not be the order they are painted in:

```yaml
pages:
  - mode: page
    id: cover
    reading_order: [title, standfirst, figure, caption]
```

The engine emits **both** forms, because they serve different consumers:

| emitted | on | for |
|---|---|---|
| `aria-flowto="<next id>"` | each listed object's `<g>` | assistive technology — WAI-ARIA 1.2 §6.6.9, "an alternate reading order" |
| `data-reading-order="a b c"` | the page group | a tagged-PDF export, or anything that wants the sequence whole |

**Paint order never moves.** Reordering emission to match a reading order paints
listed objects beneath unlisted ones; the order is semantics, carried alongside.

Two contradictions are reported rather than rendered around:

| warning | means |
|---|---|
| `reading_order_unresolved` | an id no object on the page carries — a reader's traversal stops there |
| `reading_order_hidden` | an id whose object is `decorative`, so `aria-hidden` removes it from the accessibility tree entirely |

In both cases the unreachable object is left **out** of the chain: a link into
nothing is worse than a shorter chain.

### Conic gradients are synthesised

SVG has two paint servers that interpolate colour, `<linearGradient>` and
`<radialGradient>`, and neither is conic. Rather than substitute a radial — a
different function of position, which turns a colour wheel into concentric rings
— the engine builds the sweep: the turn is subdivided into wedges, each given
the colour the declared stops reach at its angle, and the fan is emitted as a
`<pattern>`. Being a pattern rather than a gradient element is what lets a conic
serve as a **stroke** as well as a fill.

```yaml
style:
  fill:
    kind: conic
    at: [397.0, 612.0]     # a point on the page (see below)
    from: -40deg           # 0deg points up, the sweep runs clockwise
    repeating: false
    stops:
      - {color: ink,    position: 0%}
      - {color: accent, position: 35%}
      - {color: pale,   position: 70%}
      - {color: ink,    position: 100%}
```

**`at` has two readings, and the engine picks by value.** A pair inside `0..1` is
a fraction of the object's bounding box; a pair outside it is a point on the
page, as is any pair accompanied by an explicit `radius`. Page coordinates give
the exact geometry — in the bounding-box reading the fan is laid out in box
fractions, so a non-square box shears the sweep.

Three limits worth knowing:

- The sweep is quantised to `conic.DEFAULT_SEGMENTS` (96) wedges, 3.75° each.
- Neighbouring wedges are overlapped slightly so the join does not show as a
  hairline of background. The cost is a faint stipple along each wedge edge
  where the rasterizer antialiases the overlap — invisible at page scale,
  findable at 4× on a large flat sweep.
- **TikZ cannot do this.** pgf has no conic shading, so that backend paints the
  first stop as a solid and reports `gradient_conic_unsupported`
  (`TikzPainter.supports_conic is False`). Render via SVG for the sweep.

> A conic is emitted as a **user-space** `<pattern>` tile in both readings, a
> bounding-box `at` being multiplied out against the object's own box. The
> obvious encoding — `patternContentUnits="objectBoundingBox"` — renders wrong
> under cairosvg, this package's `--to pdf`/`--to png` path, which tiles the fan
> instead of clipping it and turns a sweep into a kaleidoscope. Gradient
> *elements* are unaffected; it is patterns.

### UML members and tabular figures

A `uml.classifier_box` member writes its visibility as a keyword; the render
uses the UML 2.5.1 §9.5.4 glyph:

| authored | rendered |
|---|---|
| `visibility: public` | `+ sha256: str` |
| `visibility: private` | `- face_index: int` |
| `visibility: protected` | `# verify(): None` |
| `visibility: package` | `~ cache: dict` |

An already-symbolic value passes through; anything unrecognised is kept verbatim
rather than fused onto the name. The vocabulary is the family's, not this
package's: `frameforge_sdk.uml_models.Visibility` is these four keywords and its
docstring already said they map to `+/-/#/~`. The separating space is likewise a
cross-repo contract — `frameforge_sdk.uml.class_diagram` measures `f"{vis}
{name}"` to size the box this renderer then fills. The box's text cascades from the
reserved `body` style and its chrome from the object's own `stroke` (else the
`rule` token) — a UML box paints your palette in your face, not the renderer's.

A table column takes an alignment, which applies to its header cell too. Set
figures flush right so their units line up down the column:

```yaml
- type: table
  columns:
    - {width: 150}
    - {width: 84}
    - {width: 90, align: right}
```

## This tree is the source of truth

`src/frameforge_render/` began as a derivation of the monorepo's
`src/frameforge/rendering/`, produced by `tooling/extract_render.py`. Fixes land
**here first**, and this tree is edited directly.

> ⚠️ **The cut is not finished.** As of 1.3.0 the monorepo still contains all 49
> modules of `src/frameforge/rendering/` and does **not** depend on this package,
> so two copies of the engine are live and diverging. Everything since the split
> — word-gap justification, authored `id` emission, the inert-style-key warning,
> the justified measure floor — exists only here; anything rendering through
> `frameforge.rendering` is running the pre-fix engine. See
> [docs/backlog.md](docs/backlog.md) item 00 and CUTOVER.md steps 2–4.
>
> An earlier revision of this section claimed the subtree had been deleted. It
> had not, and that claim is how the divergence stayed invisible.

`tooling/extract_render.py` is kept as the record of how the split was performed,
and for a one-off re-import. It is **no longer wired into `make check`**: an
equality gate against a tree that is not authoritative reports drift for every
fix that lands here first, which is now every fix.

```bash
make check           # lint + tests
```

## Verification

`make test` runs five independent gates, and **none of them can skip itself**.

- **`test_render_golden.py`** — the pixel-level regression floor. Fixtures and
  their expected SVG both live in this repository, so the gate needs no sibling
  checkout: each fixture is rendered and compared **byte-for-byte** against
  `tests/golden/<fixture>/page-NN.svg`. A fixture with no golden *fails*; the
  corpus size is printed on every run so it can never look bigger than it is.
- **`test_corpus_standard.py`** — the corpus grades itself against
  [tests/fixtures/STANDARD.md](tests/fixtures/STANDARD.md), one test per clause.
  This is the gate the byte floor cannot be: it asks whether the pinned bytes are
  *right*, not whether they are the same. It asserts a clean legibility report
  and no content lost to its own boxes (C1), a closed palette and no bare generic
  face **in the render** (B1 / E4), three families and two panels (B7), that
  every `reading_order` id resolves, and that each fixture's `description` names
  the path it pins (A1).
- **`test_package_invariants.py`** — the engine still takes a `dict`: no import
  of `frameforge_api`, `frameforge_sdk`, `frameforge.model` or pydantic; no
  residual `frameforge.rendering` path; the strings the engine *emits*
  (`DEFAULT_TOOL`, the HTML generator tag) unchanged; and a root import that
  pulls in none of the optional extras.
- **`test_legibility_signals.py`** / **`test_legibility_integration.py`** /
  **`test_audit_legibility_coverage.py`** — the readability channel's verdicts,
  its JSON wire form, and the coverage figure that qualifies them.
- **`test_justification.py`** / **`test_inline_spans.py`** /
  **`test_uml_notation.py`** / **`test_reading_order.py`** /
  **`test_table_columns.py`** — the typographic and semantic contracts that a
  byte comparison pins but cannot judge: slack goes into word gaps and no line is
  stretched past what its spaces can give; inline runs survive the line break; a
  UML member reads as UML in the document's palette; a declared reading order
  reaches assistive technology without moving the paint; a column of figures
  sets flush right. Each module opens with the defect it was written against.

This replaced a parity gate that compared against the monorepo engine behind a
`pytest.importorskip`. In any checkout without the monorepo installed it skipped
all 12 of its cases and `make check` still reported success — and it silently
capped itself at the first 12 of 53 fixtures. Both defects are gone.

### Footnotes

```yaml
- type: paragraph
  spans:
    - {text: "The measurement is contested"}
    - {kind: footnote, id: n1,
       content: [{type: paragraph, text: "Ibid., page 40."}]}
    - {text: " but reproducible."}
```

The span renders a numbered call mark; the note is set at the column foot above
a short rule. `placement: endnote` defers it to the end of the section instead.
A note with an `id` can be pointed at by a `ref`.

Reserving the foot costs real space: a page carrying notes holds fewer lines of
prose, because registering a note shrinks the column bottom before the lines
that fill it are laid.

### Referring to what you numbered

```yaml
- type: paragraph
  spans:
    - {text: "The apparatus is shown in "}
    - {kind: ref, target: apparatus, show: number}
    - {text: " on page "}
    - {kind: ref, target: apparatus, show: page}
```

| `show` | renders |
|---|---|
| `number` / `label` | the target's counter label (`Figure 1`) |
| `page` | the page the target landed on |
| `title` | the target's own text |
| `auto` (default) | the number if it has one, else the title |

Forward references work: a story containing a `ref` paginates twice, exactly as
one containing a `toc` does. A target that does not resolve renders its own id
and warns `unresolved_reference` — rendering nothing would leave a hole in the
sentence.

### Numbering headings, figures, tables and equations

```yaml
- type: heading
  text: Beginnings
  number: {series: chapter, prefix: "Chapter ", suffix: ". "}
- type: figure
  caption: The apparatus
  number: {series: figure, parent: chapter, reset_with: chapter,
           prefix: "Figure ", suffix: " — "}
```

renders `Chapter 1. Beginnings` and `Figure 1.1 — The apparatus`, with figures
restarting at 1 in every chapter.

| field | behaviour |
|---|---|
| `series` | the counter; the only required field |
| `parent` | compound numbers (`2.1`) |
| `reset_with` | a series whose increment zeroes this one |
| `format` | `decimal`, `lower-roman`, `upper-roman`, `lower-alpha`, `upper-alpha` |
| `prefix` / `suffix` | literal text around the number |

**The separator is `suffix`, not an implicit space.** `{series: ch}` on a heading
"One" renders `1One`; the schema gives you `suffix` for the gap, and the engine
does not invent characters you did not ask for. A `parent` that has not counted
yet is omitted rather than rendered as `0`. Equation numbers set flush right by
convention instead of prefixing the expression.

### Controlling where pages break

Any flowable may declare a break policy. Both properties take
`auto | always | avoid | page | column`:

```yaml
- type: heading
  text: Chapter Two
  break_before: page      # start on a fresh page
  break_after: avoid      # ...and never strand this heading at the foot
```

| value | behaviour |
|---|---|
| `always` / `page` | break here — turns the LEAF, even mid-column |
| `column` | advance one column; from the last column, turn the leaf |
| `avoid` on `break_after` | keep with the next flowable (the widow-heading rule) |
| `auto` / absent | no constraint |

A break where the cursor is already at the top emits no blank page, and a
`break_after` on the last flowable emits no trailing one. An unrecognised value
is reported as `unknown_break_policy` and ignored — a typo must not silently
repaginate a document.

In a **single-column** region there is no column boundary, so `column` still
degrades to a page break **with a warning** (`column_break_fallback`). A silent
alias would make an unimplemented feature look implemented — and the clause
survives for the case it still describes.

### Setting a region in columns

A `FlowRegion` divides its own width. The measure narrows to the column, which
is the whole point: Bringhurst's 45–75 character band is a property of the line
the reader crosses, not of the page.

```yaml
defs:
  masters:
    two-column:
      regions:
        - id: prose
          box: [45, 60, 470, 220]
          columns: 2
          column_gap: 30            # columns are (470 - 30) / 2 = 220 wide
          column_rule:              # optional; drawn in the middle of the gap
            color: rule
            width: 0.5
```

| field | behaviour |
|---|---|
| `columns` | column count; `1` or absent is byte-identical to no columns |
| `column_gap` | space between columns; the rule, if any, sits in its centre |
| `column_rule` | a `BorderSide` — spans the region top to bottom, once per leaf |
| `column_fill` | `auto` only. `balance` reports `column_fill_unsupported` |
| `id` | emitted as `data-region` |

**A column is not a page.** Advancing one returns the cursor to the region top
and moves it right; nothing is flushed, no running furniture is painted, and the
footnote foot stays open — a note called in column one belongs to the foot of the
*leaf*, under every column on it.

Columns do **not** create capacity. Halving the width halves the words per line
and doubles the lines while the leaf gains a second column of the same height, so
the same copy fills about the same number of leaves. What changes is the measure.

A count below 1 reports `invalid_column_count`; columns leaving a measure below
the 25-character floor report `column_measure_too_narrow` and are laid as
declared — refusing would be the engine overruling the author.

### Citations and a works-cited list

```yaml
- type: paragraph
  spans:
    - text: 'Line breaking was set as a whole-paragraph optimisation '
    - kind: cite
      key: knuth1981                 # (Knuth & Plass 1981)
    - text: ', and '
    - kind: cite
      key: bringhurst1992
      mode: textual                  # Bringhurst (1992)
      prefix: see                    # (see …)
      locator: '2.1.2'               # …, 2.1.2)
- type: bibliography
  id: works-cited
  source: refs                       # a defs.data key of CSL-JSON
```

`mode` is `parenthetical` (default), `textual`, `author`, `year` or `note`;
`suppress_author` renders the year alone when the prose already names the
author; `key` may be a list. Entries come from inline `entries` or a `defs.data`
source, sorted by author.

**This is not a CSL processor.** `BibliographyFlow.csl` names a *style* and is
reported (`csl_style_unsupported`), not applied: parsing CSL style XML, locale
files and same-year disambiguation is a processor ecosystem. Rendering in a
house format while claiming to have applied the named style would look correct
and be wrong. An unresolved key renders as the KEY and reports
`unresolved_citation` — a citation that vanishes leaves a hole a reader cannot
see.

### Code listings

```yaml
- type: code
  language: python        # carried as data-language; NOT highlighted
  line_numbers: true      # a gutter, sized to the widest number it will hold
  style: code-emphasis    # a tokens key or an inline Style
  source: |
    def wrap(text, size, style, width):
        return greedy(text, width, size, closure.face(style["family"]))
```

No lexer ships with this engine and `language` does not colourise. The tag
reaches the listing group so a consumer that *does* highlight has what the
author declared. The number gutter **narrows the code measure**, because a
gutter that did not would push long lines past the right margin.

### Naming a face once

```yaml
defs:
  tokens:
    fonts:
      text: {family: DejaVu Serif, fallback: [serif]}
    text_styles:
      body: {font_family: text, size: 12.5, color: ink}
```

A style may name a font token anywhere `font_family` accepts a family, including
inside a list. The token's own `fallback` is spliced in where the token stood, so
the engine's default generic never overwrites the author's stack. A token whose
name collides with `serif`/`sans`/`mono` wins — a document's own declaration
outranks an engine default.

### Two tiers of corpus

| | tier 1 — `tests/fixtures/` | tier 2 — `tests/bulk/` |
|---|---|---|
| what | **specimens** — spec, tutorial, and floor in one | **inputs** — real documents, rendered in bulk |
| authored | here, by hand, to `STANDARD.md` | copied, provenance in `PROVENANCE.json` |
| graded on craft | yes (B0–B7) | no |
| compared | byte-for-byte | page hash, `within_tolerance` to classify a miss |
| size | 27 fixtures / 49 pages | 14 documents / **217 pages** |

Tier 1 is capped by what a human will craft — that is why it teaches well and
covers narrowly. Tier 2 has no craft requirement at all; it exists so a change
that moves a pixel anywhere in 217 pages fails loudly. Both run under `make test`.
Tier 2 accepts `.fg.json` and `.fg.yaml` alike — real documents come in both
spellings, and globbing only the first silently ignored five of them.

```bash
make bulk-status      # what tier 2 locks
make bulk-classify    # a miss: rounding drift, or a real change?
make bulk             # re-lock — INTENDED changes only
```

**Tolerance is for classifying, not for passing.** The gate is still the hash.
When a hash misses, `--classify` compares the two renders' non-numeric skeletons
exactly and their numbers within an epsilon, and says which kind of change it
was. Byte equality alone cannot distinguish `12.699999` from a moved box, so the
only available response was a re-bless — which silently accepts everything else
that moved in the same run.

Tier 2 measures through the **same pinned closure** as tier 1, plus an explicit
generic map (`bulk_oracle.GENERICS`): real documents say `sans-serif`, a closure
pins faces, and the mapping from one to the other is declared in this repository
rather than decided by the host's fontconfig.

### Growing the golden corpus

The corpus is rebuilt deliberately, one fixture at a time:

```bash
make golden-status                                  # covered, and not yet covered
make golden-add FIXTURE=../frameforge/tests/fixtures/table-rows.fg.yaml
make golden                                         # re-record ALL — intended pixel changes only
```

`tooling/bless_golden.py` is the only writer of `tests/golden/`. Re-blessing
rewrites the regression floor, so it is never something `make test` does for you.

### Look at the corpus, not only at its bytes

A golden gate compares bytes to bytes. It cannot tell you that the bytes are
*wrong* — only that they are the same as last time. Every defect fixed in 1.2.0
was well-formed, non-crashing SVG that the gate had been pinning happily:
`publicsha256: str` in a UML box, a paragraph that dropped its emphasis on
wrapping, a reading order no screen reader could act on.

They were found by rasterizing all ten pages and reading them:

```bash
uv run python - <<'EOF'
import asyncio, pathlib, re
from playwright.async_api import async_playwright   # pip install frameforge-render[browser]

async def main():
    out = pathlib.Path("out/corpus"); out.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        for svg_path in sorted(pathlib.Path("tests/golden").glob("*/*.svg")):
            svg = svg_path.read_text()
            w, h = (int(float(re.search(rf'{a}="([\d.]+)"', svg).group(1)))
                    for a in ("width", "height"))
            page = await browser.new_page(viewport={"width": w, "height": h},
                                          device_scale_factor=2)
            await page.set_content(f"<style>html,body{{margin:0}}</style>{svg}")
            await page.screenshot(path=str(out / f"{svg_path.parent.name}.png"))
            await page.close()
        await browser.close()

asyncio.run(main())
EOF
```

Chromium rather than a library rasterizer on purpose: it is the only path that
honours `textLength`, `word-spacing` and clip paths the way a real consumer
will, so what you look at is what a reader gets.

## Reading the render

The quality channels are **observation-only** — they never change a rendered
byte. Import them from the package root:

```python
from frameforge_render import (
    Renderer, normalize_doc, assess_pages, contrast_coverage,
)

solved = normalize_doc(doc)
renderer = Renderer(solved, ".")
svgs = [s for page in solved["pages"] for s in renderer.render_page(page)]

for signal in assess_pages(svgs):
    print(signal.level, signal.code, signal.basis)
```

`assess_pages` reports content that rendered faithfully and is still unreadable:
`type-too-small`, `low-contrast` (WCAG 2.1 SC 1.4.3, against the ink actually
painted behind the text), `contrast-unverified`, `measure-too-long` /
`measure-too-short`, `justified-measure-too-short`, `leading-too-tight`,
`print-scale-mismatch`.

### Always quote contrast with its coverage

The gate **never guesses a backdrop**. A gradient ground, a translucent scrim or
a rotated group is reported as unverified rather than scored — so a clean
`low-contrast` result is only as strong as the share of type it could resolve:

```python
>>> contrast_coverage(svgs)
{'subjects': 6607, 'verified': 5431, 'unverified': 1176,
 'fraction': 0.822, 'pages': 185}
```

"No contrast failures, 82% of type verified" is an honest claim. "No contrast
failures" on its own is not. The same figure rides `audit_document(...)` as
`legibility_coverage`, and drops a `contrast-coverage-low` health flag below 90%.

Per-page, the same denominator is on the signal itself — `count` unresolvable
out of `total` subjects, so no consumer has to parse prose out of `basis`:

```python
>>> [(s.count, s.total) for s in assess_pages(svgs) if s.code == "contrast-unverified"]
[(6, 22), (4, 16), (10, 20), (6, 19)]     # one entry per affected page
```

### Configuration

Every threshold is explicit and overridable; nothing is hard-coded into the
checks. `LegibilityPolicy` is a frozen dataclass, so override what you need:

```python
from frameforge_render import LegibilityPolicy, assess_pages

house = LegibilityPolicy(
    min_size_fraction=1 / 60,   # a stricter type floor than the 1/70 default
    contrast_normal=7.0,        # WCAG AAA rather than AA
    prose_min_chars=200,        # what counts as "running prose" for measure
)
signals = assess_pages(svgs, policy=house)
```

| field | default | what it gates |
|---|---|---|
| `min_size_fraction` | `1/70` | warn below this fraction of page width |
| `hard_size_fraction` | `1/95` | escalate to `error` below this |
| `contrast_normal` / `contrast_large` | `4.5` / `3.0` | WCAG 2.1 SC 1.4.3 minimums |
| `large_px` / `large_bold_px` | `24.0` / `18.66` | WCAG "large text" floors |
| `max_measure_ch` / `min_measure_ch` | `100` / `25` | trackable line length |
| `min_measure_justified_ch` | `45` | narrowest column that can be *justified* |
| `prose_min_lines` / `prose_min_chars` | `3` / `120` | when `measure-too-short` applies |
| `min_leading_em` | `1.15` | baseline-to-baseline floor |
| `pt_per_unit` | `0.75` | canvas unit → pt on the SVG→PDF path |

The contrast numbers are normative (W3C WCAG 2.1). The measure range follows
Bringhurst 2.1.2 (45–75 characters), set wider than the ideal so only genuinely
untrackable lines are flagged. The type-size fractions are a FrameForge
convention, not a standard — set a house minimum rather than arguing with the
default.

### Justified type is held to a wider measure

`min_measure_ch` (25) asks a readability question — can the eye track the line?
`min_measure_justified_ch` (45) asks a different one that Bringhurst's band does
not cover: **are there enough word gaps to absorb the slack?** A 30-character
justified column is perfectly trackable and still wrong — too few gaps share the
stretch, each opens far, and the block grows rivers.

```
"A minimum of about 40 to 50 characters per line (or 8 to 10 words, or more,
 in an average line) is required to create a consistent texture in a block of
 justified type."                          — The Art of Type and Typography
```

The two checks are independent, not alternatives: a very narrow justified column
raises both `measure-too-short` and `justified-measure-too-short`, because it is
both hard to read *and* impossible to set evenly. A run counts as justified when
the painter marked it so — `word-spacing`, or `textLength` for a line with no
word gap — read off the emitted SVG, never inferred from geometry.

This is the rule that *predicts* the failure `justification_relaxed` reports
after the fact: below it, no breaking exists in which every line stays within
its own stretchability.

`measure-too-short` is deliberately gated on `prose_min_*`: Bringhurst's band
describes *continuous copy*, so a speech balloon or a calendar cell set to a few
short lines is correct by design. `measure-too-long` is **not** gated — a line
too long to track is a defect either way.

## Disclaimer

This work is subject to the methodological caveats in the root repository's
[DISCLAIMER.md](https://github.com/pedroanisio/frameforge/blob/main/DISCLAIMER.md).
