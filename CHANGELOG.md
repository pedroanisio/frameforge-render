# Changelog

All notable changes to `frameforge-render` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The version tracks the **render API**, not the document contract —
`frameforge_api.HEAD_VERSION` says which document revision the family speaks.

Moved pixels are not automatically a major bump. What a major bump means here is
a broken *contract*: a document that no longer renders, a signature that no
longer accepts its old call, an output guarantee withdrawn. A defect leaving —
output that was wrong becoming right — is a minor, and is called out at the top
of the release with instructions for re-recording stored SVG. Callers who pin
bytes should read every entry's Migration section, not the version number alone.

## [Unreleased]

### Fixed

- **A `collapsed_line_breaks` warning could not say which page it happened on.**
  The diagnostic carried the object id, but an object is not required to have
  one and generated documents rarely do — so it read `object: None` and located
  nothing. `vitreous.fg.yaml` raised it 11 times for 57 discarded breaks across
  eight pages and was re-blessed anyway. It now carries `page`, like every other
  diagnostic channel here. Report-only: no rendered byte moves.

  What the warning was pointing at, in that fixture: a contents page setting a
  table of contents as four parallel columns — numerals, titles, subtitles, page
  numbers — each authored as one text object whose seven entries are separated
  by line breaks, and each given a `line_height` tuned so one entry occupies one
  row of a shared grid (33.55 / 33.60 / 33.57 / 33.55). None declared
  `white_space`, so the default `normal` collapsed every break and each column
  word-wrapped independently, to 3 / 2 / 4 / 4 lines. The row structure was
  gone: numeral `I` no longer sat beside *The Lamp* beside page 11. The fixture
  now declares `white_space: pre-wrap` on all 11 objects that author a break,
  and the contents columns drop the double breaks that duplicated their own
  leading — the two are one fix, since declaring `white_space` alone sets the
  entries double-spaced onto alternate rows and overflows the box.

- **The flow paginator did not measure through the font closure.** `Renderer.
  wrap_words` / `Renderer.measure` delegate to `TextFitter`, which consults the
  injected metrics provider — HarfBuzz over the closure's SHA-256-pinned bytes.
  `_render_flow_pages` bypassed it entirely, carrying three private wrappers
  that counted CHARACTERS at a flat 0.52 em: `wrap()` (headings, list items,
  code lines, captions, footnote bodies — everything `emit()` paints),
  `_wrap_cell()` (every flow-table cell), and `emit_linked` (any paragraph with
  a `link` run). Only the justified Knuth–Plass path measured for real, so a
  document rendered against a pinned closure had its paragraphs shaped and
  everything else guessed, and the two disagreed inside a single page.

  `emit_toc` was subtler: it called the provider-aware `measure` but passed no
  style, and `TextFitter._fm` returns `None` without one, so it took the
  estimate branch while looking like it did not.

  All four now go through the one fitter. Three defects fell out of making the
  closure actually answer:

  - `emit()` wrapped to the FULL column and painted at `x + indent`, so every
    indented surface — list items above all — was measured against a column
    wider than the one it was drawn into and could reach past the right margin
    by exactly `indent`. It now wraps to `usable - indent`.
  - `emit_toc`'s fallback face was the bare generic `"sans-serif"`, which no
    closure can pin — the same defect STANDARD.md §E4 records against
    `UmlRenderer`. It now falls back to the document's own base face.
  - `paint_notes` emitted a footnote body as ONE unwrapped run at the column
    width and reserved a flat one line of foot for it, so a two-line note ran
    off the page edge and the prose above overprinted the remainder. The note
    is now wrapped once at registration, and exactly what will be painted is
    what gets reserved.

- **`Cell.content` was dropped by the flow table.** `Cell.content` is a STRING;
  `text_of` knew only a *list* `content` (LinkInline's inline runs), so a Cell
  mapping matched no branch and returned `""`. A validating document lost the
  cell in silence — 21 occurrences across three tier-2 documents, two of which
  were losing whole table header rows. The absolute `TableRenderer` read it
  correctly all along.

- **Four more `TableFlow` fields the paginating path ignored.** `row_height` and
  `header_height` were honoured by the absolute renderer and never read here,
  which is backwards: a table that paginates is the one that most needs a fixed
  rhythm, because it has to keep it across a break. A row shorter than its own
  content now clips (fixed is fixed) and reports `table_row_height_clips` rather
  than letting the byte floor pin truncated text as correct. `Cell.style`
  resolves per cell through `table_text_override`, the rule already shared by
  `header_text`/`cell_text`. `TableFlow.id` is emitted as an anchor: it was
  registered in the cross-reference registry but never written into the output,
  so the id a `ref` resolves to named nothing in the document it pointed at.

- **`TableFlow.zebra` is now the gate it was declared to be.** The flow path
  read `style.zebra_fill` alone, so a theme that merely defined a stripe colour
  striped every table using it, whether or not the table asked — while the
  absolute renderer required both fields. Both are now required, matching the
  absolute path, and **each half without the other is reported**
  (`zebra_without_fill`, `zebra_fill_ignored`): removing a field that did
  nothing may not put a different silence in its place.

### Changed

- **The flow paginator's state is an object** — `application/flow_paginator.py`.
  `_render_flow_pages` had reached 1468 lines with ten variables shared across
  ~45 nested closures through `nonlocal`; `cy` alone had fifteen writers and no
  signature said so. Seven of the ten were one concern — where the next line
  goes and what happens when it runs out of room — and that concern is now a
  250-line class. The emitters are CALLERS of it rather than closures OVER its
  state: the coupling is an argument list instead of a scope.

  **Zero pixels moved.** 49 tier-1 golden pages compare byte-for-byte and 217
  tier-2 pages by hash; all unchanged. That is the entire claim of a refactor,
  and it is the reason it was done now rather than later — the corpus that makes
  it verifiable is the one this release built.

  It also bought the first unit tests of the pagination mechanics themselves (26
  of them), including the invariant that a column advance must not release the
  footnote foot. Until now that could only be checked by rendering a document
  and reading the SVG.

  `_render_flow_pages` is still 1412 lines: the ~25 flowable emitters remain
  nested closures and are now the only thing left in it. Three `nonlocal`s
  survive — `prev_kind`, `measuring`, `pending_break` — and they are story-loop
  flags, not geometry.

### Fixed

- **Tier 2 ignored five of its own documents.** `bulk_oracle.documents()` globbed
  `*.fg.json` only, and `tests/test_bulk_oracle.py` carried a second copy of the
  same glob. Real documents come in both spellings, so a `.fg.yaml` copy sat in
  the directory and was locked by nothing — the same class of quiet omission the
  corpus exists to catch. Both now go through one discovery rule.

  Tier 2 also grew from 9 documents / 88 pages to **14 / 217**, because the
  sixteen specimens this release adds took tier 1 from 21 to 49 pages and the
  breadth invariant (tier 2 ≥ 2× tier 1) is a claim about coverage, not a
  formality to be relaxed when it starts failing. The five imports are recorded
  in `PROVENANCE.json` with their own source and commit.

- **`FlowRegion.columns` and everything gated behind it.** The paginator laid
  one column whatever the region declared, and was honest about it in exactly
  one place: `break_before: column` fell back to a page break and warned that
  "this engine lays a single column (FlowRegion.columns is not implemented)".
  That warning is now obsolete for a multi-column region and survives for a
  single-column one, which is the case it still describes.

  A column is not a page. `newpage()` did two things at once — end the current
  strip of content and end the leaf — and columns need them separated: advancing
  a column returns the cursor to the region top and moves it right, WITHOUT
  flushing, painting furniture or closing the footnote foot, because the reader
  is still on the same leaf. `bottom` in particular is not recomputed, so a note
  called in column one shrinks the foot for every column on that page, which is
  what a page-level foot means. `force_page` turns the leaf from any column, so
  `break_before: page` still means the page.

  `column_gap`, `column_rule` (drawn once per leaf, spanning the region rather
  than the filled height) and `FlowRegion.id` (emitted as `data-region`) all
  land with it. `column_fill: balance` is **not** implemented and reports
  `column_fill_unsupported`: balancing means laying the story twice to find the
  height that divides evenly, which is a feature rather than a side effect of
  this one, and a silent fallback to `auto` would be the defect this whole pass
  removes. A count below 1 reports `invalid_column_count`; columns leaving a
  measure below the 25-character floor report `column_measure_too_narrow` and
  are laid as declared, because refusing would be the engine overruling the
  author.

- **`CiteInline` rendered as nothing and `BibliographyFlow` was a dropped
  block.** `emit_flow` had no `bibliography` branch, so the list fell to the
  final `else` and was counted under `skipped_flowables`. The citation was
  worse: `text_of` had no `cite` case, so it flattened to the empty string and
  **the sentence closed over the hole** — "As shown by" with nothing after it.

  Both now render, from the document's own CSL-JSON: `mode` (parenthetical,
  textual, author, year, note), `locator`, `prefix`, `suppress_author`, and
  multiple keys in one call; the works-cited list from inline `entries` or a
  `defs.data` key named by `source`, sorted by author. An unresolved key renders
  as the KEY and reports `unresolved_citation`, the same rule `_resolve_
  reference` follows, because a citation that vanishes leaves a hole a reader
  cannot see.

  **This is not a CSL processor.** `BibliographyFlow.csl` names a *style* and is
  REPORTED (`csl_style_unsupported`), not honoured: a real implementation parses
  CSL style XML, locale files and the disambiguation rules that turn two Smiths
  in one year into 2020a/2020b. Rendering in a house format while claiming to
  have applied the named style would look correct and be wrong, which is a worse
  failure than the silence being fixed.

- **`Tokens.fonts` / `FontDef` were decoration.** `TextStyleResolver` knew
  `FONT_MAP`'s three CSS role words and nothing else, so a style naming a font
  token got the TOKEN NAME emitted as a family — a face that exists nowhere,
  falling through to the viewer's default. Under a pinned closure it is worse:
  the name matches nothing, strict mode raises, and the object is skipped. The
  token's own `fallback` stack is spliced in where the token stood rather than
  being replaced by the engine's default generic. A token whose name collides
  with a role word WINS and is deliberately not warned about — 7 of the 9
  original tier-2 documents define one called `serif`, `sans` or `mono`, and a
  signal that fires on the majority of correct usage is how a real signal gets
  ignored.

- **`Gradient.shape` chose nothing.** An SVG `<radialGradient>` in the default
  `objectBoundingBox` space is defined on a unit square that is stretched back
  to the object's aspect on paint, so it cannot express a circle on a non-square
  box at all — which is why `ellipse` is the schema default. `circle` now leaves
  that space for `userSpaceOnUse` with a CSS `farthest-corner` radius, measured
  from the authored centre so an off-centre circle does not clip its own last
  stop. An explicit `radius` still wins: `shape` chooses how an UNSIZED ramp
  ends and cannot override geometry the author measured.

- **`RenderingContract.coordinate_mode` was never read.** `Page.rendering` was
  consulted for one key (`text`, the fitting contract); the field that says
  whether an object's `box` is a PLACEMENT or merely a SIZE was declared by four
  corpus documents and read by nothing. `flow` delegates to
  `LayoutEngine.arrange` — already "the single source of truth for arrangement"
  — rather than inventing a second stacking rule for pages, which is the drift
  that produced two table renderers and two wrapping rules in this engine.

- **`outer_ring` drew nothing.** Every `VisualObject` declares it and `OuterRing`
  declares `color`, `width` and `gap`. It survived the first inertness audit only
  because no document in the corpus then used it, and surfaced when tier 2 grew
  from 9 documents to 14 — the second tier doing exactly what it exists for. The
  ring is painted BEHIND the object (a surround, not an overlay), takes no fill,
  follows the corner radius outwards, and is **not drawn at all** without a
  colour: inheriting the object's stroke would put ink on the page the document
  never asked for. That case reports `outer_ring_without_color`.

- **`Page.links` / `FlowSection.links` went nowhere.** Each is a `PageLink` with
  `to`, `label`, `relation` and `external`; nothing read any of them, so a
  document could declare its own reading sequence — next, previous, parent, the
  canonical source of a chapter — and the render carried none of it.

  They now reach `<metadata>`, the SVG element whose purpose is non-rendered
  document data, as `<links><link …/></links>`. **Not** as `<a href>`: a
  page-level link has no geometry, so wrapping ink in one would invent a hit
  target the author never placed — the opposite of the defect being fixed. No
  namespace URI is minted, because minting one means claiming a domain that then
  has to go on meaning this.

  An internal `to` is resolved against the document's page ids and an
  unresolved one reports `unresolved_page_link`; an external `to` is a URL and
  is deliberately not checked, since resolving it against page ids would report
  every correct external link as broken.

  `ScenePainter.document` takes a `navigation` argument and the port now states
  that a backend MUST carry it into its medium in some readable form. TikZ has
  no element for it either, but unlike `lang`/`title`/`desc` it is *content the
  document declared*, so it is emitted as a `% ff:link` comment block rather
  than dropped.

- **Every page of every flow section shipped without `xml:lang`, `<title>` or
  `<desc>`.** `render_page` passes all three to `document()` for a FIXED page;
  `_render_flow_pages` called `document()` with none of them. The document
  declared its language and the flow branch never asked for it, so the
  document-level accessibility surface existed for the half of the engine that
  needs it least. Flow pages now carry it, and `FlowSection.lang` — "BCP-47
  language of the section" — overrides the document's for its own pages.

- **`Layer.id` was discarded.** `SvgPainter.layer_group` returned `inner`
  untouched, on the stated grounds that a group per layer "would shift every
  golden byte for zero visual gain". That is a cost argument, not a correctness
  one, and it is now answered rather than overruled: a layer that declares an id
  gets a group, and a layer that does not still returns `inner` unchanged. Every
  document that never named a layer is byte-identical; only documents that did
  stop having the name thrown away.

- **`Page.semantic` / `FlowSection.semantic` reach the output.** The schema calls
  them "loose semantic annotations ... not deeply typed"; loose is not the same
  as ignorable. Scalar entries are emitted as `data-semantic-<key>` so a tagged
  export or a diffing consumer can read what the author declared. Nested values
  are not carried — they have no attribute spelling, and inventing one (JSON in
  an attribute) would be this engine deciding a schema question it was not
  asked.

- **Three of `CodeFlow`'s four content fields did nothing.** The whole code
  branch was five lines: take the source, take the reserved `code` style, emit
  each line. `style` ("a tokens key or an inline Style") was never read, so a
  document could not set one listing differently from another; `line_numbers`
  and `language` were never read at all.

  `style` now wins over the reserved `code` style, which keeps its documented
  ADR-0006 fallback so style-silent listings are unchanged. `line_numbers` draws
  a gutter sized to the widest number it will hold — so the code column does not
  shift when a listing crosses ten lines — and **narrows the code measure by
  it**, because a gutter that did not narrow the measure would push long lines
  past the right margin, which is the same defect as an indent that did not.

  `language` does **not** colourise. This engine ships no lexer and this change
  does not add one. The tag is carried onto the listing group as
  `data-language` so a consumer that does highlight has what the author
  declared, instead of the tag being dropped on the floor. Claiming
  highlighting would be worse than the silence it replaces.

- **`cell_padding`'s CSS shorthand list was ignored.** The schema says "one
  length or CSS shorthand list"; only the scalar was read, so an authored
  `[5, 8, 5, 8]` fell through `num` as `None` and silently became `4` on every
  side. It now goes through `_pad4`, the same normaliser a container's padding
  uses, so the two spellings cannot drift.

- **A fixed row shorter than one line painted nothing.** The first cut of the
  `row_height` clip compared against the available inner height *before*
  painting, so a row fixed at 18 units holding a 13.8-unit line with 5 units of
  padding emitted zero lines — every cell of a real tier-2 table vanished. The
  cap is `max(1, ...)`, matching `TableRenderer.cell_text`: a fixed height below
  a single line means the line is clipped by its box, not that the cell paints
  nothing. The `table_row_height_clips` signal still fires.

- **A split table's id landed on the wrong fragment.** An SVG id must be unique,
  so a flowable straddling a break carries it on one fragment only — and a `ref`
  resolves to where the element BEGINS. Closing the anchor at the end of
  `emit_table` put it on the LAST fragment, because `newpage` had already
  flushed and reset the body. Anchors are now closed by `newpage` as well.

- **A justified lone line was seated on the wrong baseline, and its ascenders
  were shaved off.** `render_text` centres a single line optically: it emits the
  BOX CENTRE as `y` and asks the consumer to seat the line on the font's own
  ascent/descent midpoint (`dominant-baseline: central`). The two are one
  decision — the box centre is not a baseline. Both justified emit branches
  (plain justified prose, and a justified line carrying inline `spans`) called
  the painter with no `baseline` argument at all, keeping the `y` and dropping
  the attribute. Every consumer then read the box centre as the ALPHABETIC
  baseline and lifted the line by `(ascender + descender) / 2` — 0.346em in
  DejaVu Serif. Where the line box also exceeded its box, the containment
  clip-path the engine emits then cut the raised ascenders off flat.

  The defect was invisible in isolation and obvious in comparison: `align` is a
  horizontal decision, so a justified panel and a ragged panel of identical copy
  in identical boxes sat on different lines. It reached far more than the
  specimen corpus — `align` inherits, so **every** single-line object in a
  document whose body style justifies took the broken branch: 211 lines in one
  tier-2 document alone.

  The fix forwards `dom_baseline` on both branches. It does not touch the
  clip-path, which is a correct containment response to a line box larger than
  its box; once the line is seated where the engine intended, the ink is inside
  it. `domain/ports.py` now states the invariant on the `ScenePainter` contract:
  when `baseline` is set, `base_y` is the box centre and not a baseline, and a
  backend that takes one without the other mis-seats the line.

### Changed

- `infrastructure.font_closure` is now a compatibility re-export of the
  canonical provider in `frameforge-fonts`, eliminating the duplicate face
  selection, generic alias, strictness, and cache implementation.
- Renderer diagnostics now report `metrics_mode` as `closure`, `real`, or
  `estimate`; collision evidence uses the same three-value vocabulary.
- The standalone HTML backend accepts and forwards `metrics_provider`, matching
  SVG and `frameforge.conform` entry points.

### Migration

Import `closure_provider` from `frameforge_fonts`, create it once, and pass the
same value to SDK measurement/validation and render calls. The previous
renderer import path remains usable.

**Rendered bytes moved for any document that justifies.** A single line in a box
now carries `dominant-baseline="central"` where it previously carried none, and
therefore renders where it was always meant to — roughly 0.35em lower than the
last release drew it. Nothing else in the output changed: the diff on every
affected page is the added attribute and nothing more.

- Callers who store rendered SVG must re-record it.
- Tier 1: `tests/golden/text-measure-pair/page-01.svg` re-recorded; no other
  fixture moved.
- Tier 2: `amazon-proxy-2026` re-locked. `chroma-styling-showcase`,
  `neutron-stars` and `spectral-methods` also moved but are **deliberately left
  unlocked** — they were already drifting for an unrelated, unreviewed reason
  before this change, and `--relock` is all-or-nothing, so relocking them here
  would have blessed that drift silently. See `docs/backlog.md`.
- A document that pins text vertically by nudging the `box` to compensate for
  the old high seat will now sit low by the same amount. Remove the nudge; the
  box is the box.
- Backends outside this tree: if you implement `ScenePainter`, read the
  `text_block`/`text_runs` note in `domain/ports.py`. Accepting `base_y` while
  ignoring `baseline` reproduces exactly this defect on your side.

**No engine behaviour changed around `white_space`.** Collapsing an authored
break under `normal` is still what the engine does, and is still conformant.
What changed is that the warning it already emitted can now be found. If your
documents raise `collapsed_line_breaks`, read the new `page` field and decide
per object: a ledger, an address block, a caption pair or a column of a row grid
wants `white_space: pre-wrap`; running prose that merely wrapped in your source
wants the break removed. Note that `pre-wrap` preserves *every* break, so a
blank line becomes a blank row — if your leading already carries the row pitch,
drop the doubled breaks at the same time.

## [1.8.0] — 2026-08-01

**Rendered bytes moved only for documents using footnotes.** No tier-2 document
does, so the bulk lock is unchanged; tier 1 unchanged.

### Fixed

- **A footnote's body was flattened into the running prose.** `FootnoteInline`
  fell through `text_of` to the generic inline-content branch, so
  `"As shown" + <footnote> + " later."` rendered as
  `As shownIbid., page 40. later.` — the note text inline, mid-sentence, where
  the call mark belonged. The span now renders its call mark and the note is set
  at the foot.

### Added

Group C increment 5 — **footnotes and endnotes**. `FootnoteInline.content`,
`.placement` and `.id` were all inert.

- Notes number in document order and the mark replaces the note in the text.
- `placement: footnote` sets the note at the column foot above a short rule;
  `placement: endnote` defers it to the end of the section, where it flows like
  any other content and may open a page.
- **The foot is reserved, not overprinted.** Registering a note shrinks the
  column bottom, so the prose that follows has less room. This is the first of
  these increments to change pagination arithmetic rather than add to it.
- A note carries an `id`, so `RefInline` can point at it (1.7.0).
- An empty note reports `empty_footnote`; an unrecognised placement reports
  `unknown_note_placement` and is set as a footnote.

### Migration

Re-record stored SVG for documents containing footnotes. Their text moves out of
the prose and into the foot, which changes line breaking in every paragraph that
carried one, and reduces the lines per page on pages that carry notes.

## [1.7.0] — 2026-08-01

**Rendered bytes moved for documents with cross-references.** Tier 2 drifted in
`spectral-methods` (3 `ref` spans, 1 page). Re-locked. Tier 1 unchanged.

### Added

Group C increment 4 — **internal cross-references**. `RefInline` declares
`target` ("id of the referenced element; must resolve") and `show`
(`auto | number | page | label | title`). Both were inert: the span kind was
never dispatched, so a reference rendered *nothing at all* and left a hole in
the sentence around it.

| `show` | renders |
|---|---|
| `number` / `label` | the target's counter label, e.g. `Figure 1` |
| `page` | the page the target landed on |
| `title` | the target's own text |
| `auto` (default) | the number when the target has one, else its title |

- **Forward references resolve.** A reference to something later in the document
  cannot be answered in one pass, so a story containing a `ref` now takes the
  dry/real pair that `toc` already used. Documents without references keep the
  single pass and are byte-identical.
- **An unresolvable target renders the id and warns** `unresolved_reference`.
  Rendering nothing would leave a gap in a sentence — strictly worse than an
  obviously wrong word — and the schema says the target must resolve.
- **Resolution happens on both text paths.** Flow prose flattens its spans
  through a different helper than absolute text; a reference that worked in one
  and vanished in the other would be the worst of both.
- An unrecognised `show` is reported as `unknown_reference_show` and treated as
  `auto`.

Depends on 1.6.0: a reference resolves to a *number*, so it could not exist
before the counter series did.

### Migration

Re-record stored SVG for documents containing `ref` spans. Those references
previously rendered nothing; they now render text, which changes line breaking
in the paragraphs that contain them.

## [1.6.0] — 2026-08-01

**Rendered bytes moved for documents that number.** Tier 2 drifted in three
documents, each declaring `number:` — `ieee-reference-guide` (4 of 7 pages),
`chroma-styling-showcase`, `spectral-methods`. Re-locked. Tier 1 unchanged.

### Added

Group C increment 2 — **counter series**. `Number` declares six fields and
`heading`, `figure`, `table` and `math` each declare a `number:` referencing one.
The renderer read none of them: a document could ask for "Figure 2.3" and get an
unnumbered figure, silently.

`domain/services/numbering.py` is a pure state machine — no SVG, fonts or
geometry — so reset and compound semantics are exercised without rendering:

| field | behaviour |
|---|---|
| `series` | the counter; the only required field |
| `parent` | compound numbers — figure 1 of chapter 2 reads `2.1` |
| `reset_with` | a series whose increment zeroes this one (figures per chapter) |
| `format` | `decimal` \| `lower-roman` \| `upper-roman` \| `lower-alpha` \| `upper-alpha` |
| `prefix` / `suffix` | literal text around the number |

Notes on the semantics, each with a test:

- **The separator is `suffix`, not an implicit space.** The schema gives the
  author that field; an engine that injects undocumented characters is the same
  defect as one that ignores documented ones. `{"series": "ch"}` on a heading
  "One" renders `1One` — add `"suffix": " "`.
- **A parent that has not counted yet is omitted, not rendered as `0`.** `0.1`
  is a lie about a chapter that does not exist.
- **The counter resets between the dry and real flow passes.** A story with a
  `toc` paginates twice; without `Counters.reset_all` every visible number would
  start at 2.
- **A trial (keep-together) measure does not count.** It would advance the series
  for an element about to be laid again.
- **Equation numbers set flush right**, by convention, rather than prefixing the
  expression — but count through the same machinery.
- An unrecognised `format` is reported as `unknown_number_format` and rendered
  decimal.

### Migration

Re-record stored SVG for documents that declare `number:`. Documents that do not
are byte-identical. Numbers previously absent will now appear; if a number runs
into its text, add a `suffix`.

## [1.5.0] — 2026-08-01

**Rendered bytes moved for documents using these fields.** Tier 2 drifted in
three documents, each attributable to one field below: `docusign-deck-v2`
(51 × `bullet_list.indent`, 12 pages), `chroma-styling-showcase`
(`block.role` ×2, `figure.align`), `spectral-methods` (`figure.id`,
`figure.align`). Re-locked deliberately. Tier 1 unchanged.

### Added

Group C increment 3 — four fields the schema declared and the renderer read
with nothing:

- **`BulletList.indent`** — "text indent right of the marker". The absolute-object
  list hardcoded `size * 1.1` and never looked at the authored value. This was the
  **most-declared inert field in the corpus** (51 occurrences). The old constant
  remains the documented fallback, and an authored `0` is honoured rather than
  falling through to it.

- **`BlockFlow.role`** and **`BlockFlow.id`** — "semantic role hint (e.g.
  note/aside) for tagged output". A note and an aside emitted the same anonymous
  group and nothing downstream could tell them apart. Both now wrap through the
  **same painter seam absolute objects use**, so identity and semantics obey one
  rule everywhere rather than two.

- **`FigureFlow.align`** — `left | center | right` within the column. Every
  figure was set flush left regardless. An unrecognised value is reported as
  `unknown_figure_align` and ignored, never guessed at.

- **`FigureFlow.id`** — "stable id for `ref` cross-references". Never emitted, so
  the id a reference is meant to resolve against did not exist in the output —
  the same defect shape as `data-reading-order` naming ids no element carried.

### Migration

Re-record stored SVG for documents that declare any of the four. Documents that
declare none are byte-identical. To keep previous output, remove the declaration
or set `figure.align: left`.

## [1.4.0] — 2026-08-01

**Rendered bytes moved for conic gradients only.** Of the ten golden fixtures,
eight are byte-identical, `conic-sweep-paint` is new, and `vitreous` was
re-recorded because its two conic paints now render as sweeps. If you store
rendered SVG for a document using `kind: conic`, re-record it — see Migration.

This release is one capability the engine claimed and did not have, and one
warning that was telling the truth about the wrong thing.

### Added

- **Conic gradients are rendered, not approximated.** `kind: conic` used to be
  emitted as a `<radialGradient>` with a warning that it had been
  ("approximated as a radial gradient in the SVG proxy … verify against the
  raster"). A radial gradient is not a coarse conic — it is a different function
  of position: conic colour varies with the **angle** around a centre, radial
  with the **distance** from one. A document asking for a colour wheel got
  concentric rings, and the honesty of the warning did not make the pixels less
  wrong.

  SVG has no conic primitive, so the sweep is synthesised.
  `domain/services/conic.py` subdivides the turn into wedges and interpolates
  the declared stops across them; `SvgPainter` emits that fan into a
  `<pattern>` — a paint server, so a conic works as `fill` **or** `stroke`.
  Supported: `stops`, `at` (centre), `from`/`angle` (start angle), `repeating`,
  and per-stop `opacity`. Angles follow CSS `conic-gradient`: 0° points up and
  the sweep runs clockwise.

  `gradient_conic_fallback` is **gone** rather than reworded.

- **`tests/fixtures/conic-sweep-paint.fg.yaml`** pins the feature in the golden
  corpus, both centre readings and the stroke case.

### Fixed

- **A conic's centre is no longer read as a percentage.** Independently of the
  above, `_gradient_geometry` resolved `at` through `_radial_center`, which
  reads a numeric pair as a bounding-box **fraction** — but conic specs carry
  page coordinates and no `radius` (a sweep has none to declare). `at: [397.0,
  612.0]`, the middle of an A4 page, was emitted as `cx="39700%"`. The radial
  branch had a user-space path for exactly this and the conic branch was
  excluded from it. A component outside 0..1 is now read as a page coordinate;
  an explicit `radius` says the same thing.

- **`inert_style_key` stopped reporting working declarations as dead.** The
  warning tests keys against `_KNOWN_KEYS`, documented as "every key `resolve()`
  consumes" — but the dict it is handed is the object's whole `style` block, and
  the text resolver is not its only reader. `Renderer.obj` walks the same dict
  through `_with_style_compositing`, `_with_effects`, `_with_transform`,
  `_with_outline`, `_with_style_clip` and `_with_side_borders`, and
  `TableRenderer` reads the `cell_*`/`header_*`/`zebra_*` family off it — 42
  further keys, read and rendered. So:

  | declared on a text style | actually rendered | and yet |
  |---|---|---|
  | `opacity: 0.55` | `<g style="opacity:0.55">` | reported inert |
  | `mix_blend_mode: screen` | `<g style="mix-blend-mode:screen">` | reported inert |
  | `filter: [...]` | `<g filter="url(#fx1)">` | reported inert |

  Each said "the declaration has no effect on the render" about a declaration
  that visibly did. That is worse than silence: a warning channel that cries
  wolf is one authors learn to skip, and it failed the corpus's no-warnings gate
  for documents that were entirely correct. The check now consults
  `STYLE_KEYS_READ_ELSEWHERE` as well, and a new sync test re-derives that set
  from every `style.get("…")` in `src/` on each run, so a newly-read key cannot
  quietly re-create the false positive.

  **The warning still bites.** `lh: 1.45` — the typo that motivated it — is
  still caught, still with its `line_height` suggestion.

- **`fill` on a text style paints the glyphs.** This was the one genuine inert
  key. `Renderer._obj` has always documented it — "an authored `style.fill` is
  glyph paint in SVG semantics, never a box background" — and excluded it from
  the background chain accordingly, while nothing then handed it to the glyphs.
  Text declaring `fill: '#ff0000'` rendered in the default `#1c1c1c`. It now
  resolves as `color`'s lower-priority synonym, so a document declaring both
  keeps the behaviour it already had.

- **TikZ declines a conic instead of silently drawing a radial.** pgf has no
  conic shading. `TikzPainter._gradient_shade` and the LaTeX transpiler both
  fell through to the radial branch with **no warning at all** — the same wrong
  substitution as SVG, in the backend that never announced it. Both now decline
  (solid first-stop fallback) and the painter reports
  `gradient_conic_unsupported`. `TikzPainter.supports_conic = False` states the
  limit the way `supports_filters` already does.

### Changed

- **`ScenePainter.new_page(size=None)`** — the port grew an optional page size.
  A paint server registered before `document()` (the conic tile) has to cover
  the page and has no other way to learn its extent. Optional, so a backend that
  does not need it keeps its zero-argument form; `TikzPainter` ignores it.

- **STANDARD.md B1 judges synthesised paint by ownership, not membership.** A
  conic interpolates its ramp in the markup where a `<linearGradient>` emits two
  stops and lets the rasterizer do it. Counting those steps as undeclared
  colours would have banned conic gradients from the corpus outright — an
  accidental prohibition rather than a decision. Inside a `<pattern>` a colour
  must now lie on a segment between two declared colours; everywhere else it
  must still be declared outright. The negative control
  (`test_b1_the_ramp_exemption_does_not_blunt_the_gate`) pins that the `#999`
  and `#222` the rule was written to catch still fail.

### Migration

- **Stored SVG for documents using `kind: conic`.** The paint is now a
  `<pattern>` wedge fan instead of a `<radialGradient>`, and a page-coordinate
  `at` lands where it was declared rather than at a runaway percentage.
  Re-record: `python tooling/bless_golden.py --rebless <stem>`, or
  `make golden` for the whole corpus.

- **Custom `ScenePainter` implementations** should accept the optional `size`
  argument on `new_page`. Existing zero-argument implementations keep working
  for every backend that does not synthesise a page-covering paint server; the
  builder passes the size positionally, so a painter that has not been updated
  will raise `TypeError` and must add `size=None`.

- **Documents relying on `inert_style_key` output.** Four keys stop being
  reported — `opacity`, `filter`, `mix_blend_mode` and `fill`. If you were
  filtering that warning kind to find real problems, the signal is now cleaner,
  not smaller.

- **A text style whose `fill` is a paint object** (gradient or pattern) now
  reports `text_fill_unsupported` instead of `inert_style_key`. Glyph-clipped
  gradient fill remains unimplemented — the text renders in its resolved
  `color` — but the loss is now stated rather than inferred from a key name.

## [1.4.0] — 2026-08-01

**Rendered bytes moved for documents that declare `break_before` / `break_after`.**
Tier 1 is unchanged (no fixture declared them). Tier 2's `neutron-stars` moved on
4 of 5 pages — it declares `break_after: avoid` eleven times, and the widow-heading
rule now fires. Page count is unchanged; content moved between pages, which is the
feature working. Re-locked deliberately.

### Added

- **Authored break policy — `break_before` / `break_after` are now read.**
  Seven flowable types (`heading`, `paragraph`, `list`, `block`, `table`,
  `figure`, `math`) declare these in the schema with the enum
  `auto | always | avoid | page | column`. The paginator read **none** of them:
  a document could ask for a chapter to start on a fresh page and be ignored in
  silence. `page_break` existed as a flowable *type*, so the capability was
  reachable only by interrupting the content stream with a pseudo-item; these
  properties are how the schema says to ask.

  | value | behaviour |
  |---|---|
  | `always`, `page` | break here |
  | `column` | falls back to a page break **and warns** `column_break_fallback` |
  | `avoid` (on `break_after`) | keep with the next flowable — the widow-heading rule |
  | `auto`, absent | unchanged, byte-identical |

  A break at the top of a page emits no blank page, and a `break_after` on the
  last flowable emits no trailing blank page — the break is deferred and spent by
  the next emit rather than taken immediately.

  **`column` warns rather than aliasing quietly.** `FlowRegion.columns` is still
  unimplemented, so there is no column boundary to break; a silent alias would
  make an unimplemented feature look implemented, which is the precise class of
  defect the schema-inertness audit exists to find.

  **An unknown value is reported and ignored** (`unknown_break_policy`), never
  guessed at — a typo must not silently repaginate a document.

### Migration

If you store rendered SVG for documents that declare `break_before` or
`break_after`, re-record it: those declarations were previously inert and now
take effect. Documents that declare neither are byte-identical.

To keep the previous output, set the policy to `auto` or remove it.

## [1.3.0] — 2026-08-01

**Rendered bytes did not move.** No golden was re-recorded for this release: the
justification floor is a new *diagnostic*, and the tier-2 oracle is new *test
infrastructure*. Documents that rendered clean before render identically now.
Documents that were already set too narrow to justify will start reporting a
warning they always deserved — that is a new finding, not a new defect.

### Added

- **`justified-measure-too-short` — a measure floor specific to justified type.**
  `LegibilityPolicy.min_measure_ch` (25) answers a readability question: can the
  eye track the line? Justification asks a second one that Bringhurst's band does
  not cover — are there enough word gaps to absorb the slack? A 30-character
  justified column is perfectly trackable and still wrong: too few gaps share the
  stretch, each opens far, and the block grows rivers.

  `min_measure_justified_ch` defaults to **45**, the midpoint of the stated
  range ("a minimum of about 40 to 50 characters per line … is required to create
  a consistent texture in a block of justified type" — *The Art of Type and
  Typography*), which coincides with the bottom of Bringhurst's own 45–75 band.

  The two checks are independent, not alternatives: a very narrow justified
  column now raises **both** codes, because it is both hard to read and
  impossible to set evenly. A run counts as justified when the painter marked it
  so — `word-spacing`, or `textLength` for a line with no word gap — read off the
  emitted SVG, never inferred from geometry.

  This is the rule that *predicts* the failure `justification_relaxed` (1.2.0)
  reports after the fact.

- **Tier 2 — a bulk regression oracle at `tests/bulk/`.** 9 real documents,
  **88 pages**, locked by page hash. The specimen corpus (`tests/fixtures/`) is
  capped by what a human will hand-author to `STANDARD.md`; it covered 18 pages.
  Tier 2 has no craft requirement and exists only so that a change moving a pixel
  anywhere fails loudly. `STANDARD.md` now states that it governs tier 1 only,
  and a test enforces the distinction.

  Documents are **copies**, and `tests/bulk/PROVENANCE.json` records source,
  commit and retrieval date. The lock is ours: upstream's reference SVGs predate
  this engine's justification and identity fixes, so importing them would import
  known-wrong pixels.

- **`bulk_oracle.within_tolerance(ref, cur, eps)`** — compares two renders'
  non-numeric skeletons exactly and their numbers within an epsilon. The gate is
  still the hash; this classifies a *miss* as rounding drift or a real change.
  Byte equality alone cannot tell `12.699999` from a moved box, so the only
  response to a miss was a re-bless — which silently accepts everything else that
  moved in the same run.

- **`closure_provider(..., generics=...)`** — declares which pinned face serves
  each CSS generic. A closure pins faces, so `sans-serif` cannot resolve on its
  own and strict mode refuses it; real documents nevertheless say `sans-serif`.
  The mapping is now stated in the repository (`bulk_oracle.GENERICS`) instead of
  being decided by the host's fontconfig. A concrete face always wins — the map
  answers only where nothing was named.

### Fixed

- **A `<tspan>`'s own `style=` declarations were invisible to the legibility
  pass.** It merged the parent element's CSS with the span's presentation
  *attributes* only, so any property the SVG backend emits as CSS on the span —
  `word-spacing` among them — was never seen. Found while wiring the justified
  measure floor, which could not detect its own subject.

### Migration

Nothing to re-record. Two things may newly appear in a report:

1. `justified-measure-too-short` on any justified column under 45 characters.
   Set the run ragged, widen the column, or raise the floor:

   ```python
   from frameforge_render.domain.services.legibility import LegibilityPolicy, assess_pages
   assess_pages(svgs, policy=LegibilityPolicy(min_measure_justified_ch=35))
   ```

2. Contrast and size findings on inline spans that carry their styling as CSS
   rather than attributes — those spans were being read with the parent's style.
   These are pre-existing defects becoming visible, not new ones.

## [1.2.0] — 2026-08-01

**Rendered bytes moved** — six of the eight golden fixtures were re-recorded;
the two flow fixtures are byte-identical. This stays a minor release: no
document, call signature or output contract changed, and every moved pixel is a
defect leaving rather than an interface turning over. If you store rendered SVG,
re-record it; see Migration below.

Nothing here is a new feature. Every item is a capability the engine already
claimed — in its schema, its docstrings, or a fixture's own prose — and did not
deliver. They were found by rasterizing the golden corpus and *looking at it*,
which is how this class of defect is found: each one is well-formed,
non-crashing output that a test comparing bytes to bytes will pin forever.

### Fixed

- **An inline run no longer vanishes when the paragraph wraps.** `text.spans`
  declares runs — an emphasised word, an aside, a link — and the styled path was
  gated on the copy fitting one line. Emphasis therefore worked in a label short
  enough not to wrap and disappeared silently in the paragraph the feature exists
  for. `tests/fixtures/text-spans-inline.fg.yaml` declares five runs of which two
  are styled; its golden contained **zero** per-run style, and its own
  `description` said that a regression dropping per-run style "collapses the left
  panel into the right" — which had happened, with the golden blessed from the
  collapsed output. Runs are now re-sliced onto every wrapped line
  (`flow_layout.line_offsets` + the existing `slice_runs`). When the lines cannot
  be reconciled with their source — an ellipsized line contains a character the
  source never had — the paragraph sets flat rather than painting a real style
  onto the wrong words.
- **Justified spans open word gaps, not letter gaps.** The span-aware justify
  path kept `textLength lengthAdjust="spacing"` after plain prose stopped using
  it. It was unreachable only because spans never wrapped; fixing that made it
  reachable, so it converges on the same word-spacing mechanism.
- **UML visibility renders as UML.** `f"{visibility}{name}"` concatenated the
  authored keyword onto the member name — `publicsha256: str {readOnly}` — a
  member no reader recognises and no round-trip can parse. Visibility now maps to
  the UML 2.5.1 §9.5.4 glyph (`+ - # ~`), separated from the name by one space;
  an authored glyph passes through, and an unrecognised token is kept verbatim
  rather than fused. **Both the vocabulary and the separator are the family's,
  not this package's** — `frameforge_sdk.uml_models.Visibility` is exactly these
  four keywords, its docstring already read "Composer maps these to `+/-/#/~`
  prefixes", and `frameforge_sdk.uml.class_diagram` measures `f"{vis} {name}"` to
  decide how wide a classifier box must be. The SDK had been sizing boxes for a
  string this renderer never drew; the two now agree.
- **The UML box paints the document's palette and sets in its face.**
  Compartment dividers were `Stroke(color="#999")` and every member row was
  `fill:#222` in a generic `sans-serif`, while the box around them resolved
  `fill` and `stroke` from the document's tokens correctly — one object painted
  half in the author's palette and half in the renderer's. Under any theme but
  light-on-white the member text was unreadable, and `sans-serif` is a face no
  font closure can pin, so those runs measured by estimate while the page around
  them measured exactly. Text now cascades from the reserved `body` style
  (B0 / ADR-0006, which already said it did) and chrome takes the object's own
  stroke, else the `rule` token. The same cascade is applied across the whole UML
  zoo — lifelines, components, glyph boxes, chip rows — not only the class box
  the corpus happened to cover. An **unknown object type still paints its loud
  out-of-palette placeholder**: that is the renderer saying it could not draw
  something, and making it blend in would hide it.
- **A declared `reading_order` reaches assistive technology.** It was emitted as
  `data-reading-order`, a custom attribute no screen reader consumes — so a page
  declared an alternate reading order and shipped none, while
  `a11y-reading-order.fg.yaml` printed the sentence *"Assistive technology
  traverses these five objects in the order the page declares"* about an artifact
  for which it was false. Each object is now chained to its successor with
  **`aria-flowto`** (WAI-ARIA 1.2 §6.6.9, a global property, so it is valid on an
  SVG `<g>`). `data-reading-order` stays: it is the sequence in one place, which
  is what a tagged-PDF export or a diff wants. **Paint order is untouched** — the
  2026-07-02 regression that reordered emission to match the reading order, and
  painted listed objects underneath an unlisted background, is explicitly tested
  against.

### Added

- `flow_layout.line_offsets(source, lines)` — locate each wrapped line back in
  its source as a `(start, end)` slice, by consuming tokens in order rather than
  searching (a search maps the second "the" of a repeated word onto the first).
  Returns `None`, never a guess, when the lines do not reconcile.
- `application.uml_renderer.VISIBILITY_GLYPHS` and `visibility_prefix(value)` —
  the UML keyword-to-glyph map, importable and pinned by test.
- Two diagnostics for a reading order that contradicts itself, both previously
  silent: **`reading_order_unresolved`** (an id no object on the page carries —
  the traversal stops there) and **`reading_order_hidden`** (an id whose object
  is `decorative`, hence `aria-hidden`, hence not in the accessibility tree at
  all). Neither is rendered around; a contradiction is reported, and only
  reachable objects are chained.
- `ScenePainter.a11y_wrap(inner, obj, flow_to=None)` — the port gains the
  reading-order successor. SVG and HTML emit it as `aria-flowto`; TikZ passes it
  over, because a medium with no accessibility tree must not invent a channel.
- `SvgPainter.text_runs(..., word_gap=...)` — per-gap justification for a line
  of styled runs, matching `text_block`.
- **Four new executable clauses in the corpus standard**
  (`tests/test_corpus_standard.py`), each of which caught a real defect rather
  than confirming a belief:
  - **B1, on the render**: every colour painted was declared in
    `defs.tokens.colors`. The UML fixture was the only one of eight leaking, and
    nobody had counted before.
  - **E4, on the render**: no bare generic family. `test_e_every_face_is_pinned`
    checks what the *fixture* declares and cannot see a face the *engine*
    injects.
  - **C1's overflow half**: `overflow_report` returns none. Only the legibility
    half had ever been asserted; the overflow half was written down and trusted,
    and it caught a fixture whose copy — edited to describe this release
    accurately — was silently clipped mid-sentence.
  - **Per-column table alignment** is now exercised by the corpus at all
    (`tests/test_table_columns.py`). `TableRenderer` has always read
    `columns[i].align`; `table-zebra-header.fg.yaml` declared bare widths, so a
    column of decimals set flush left and the code path was unpinned. Figures now
    set flush right with their units in one line, which is both the pinned path
    and the correct setting for tabular matter.

### Changed

- `text-spans-inline.fg.yaml` and `a11y-reading-order.fg.yaml` had their copy,
  labels and metric lines corrected: both described behaviour the engine did not
  have, and a fixture is a specimen before it is a gauge (STANDARD.md, "A fixture
  has two duties").
- `tests/fixtures/STANDARD.md` — B1 and E4 now state that they govern the
  colours and faces the **engine** contributes, not only the ones a fixture
  declares.

### Migration

**If you compare rendered SVG to stored bytes, re-record it.** Six fixtures
moved. The three shapes of change:

| what changed | how to spot it |
|---|---|
| a wrapped `text.spans` paragraph | one `<text>` per line, styled `<tspan>` per run — was one `<text>`, one tspan per line, unstyled |
| a `uml.classifier_box` member row | `+name: Type` — was `publicname: Type`; text and dividers now in your palette and face |
| a page with `reading_order` | each listed object's `<g>` gains `aria-flowto` |

No document changes. Every fix reads authored fields the schema already defined;
a document that rendered before renders now, more faithfully.

**Two new warnings may appear on documents that were previously silent.** Both
report a real contradiction rather than a change in behaviour:
`reading_order_unresolved` and `reading_order_hidden`. If your `reading_order`
names a decorative object, it was never reaching a reader; remove it from the
order or drop `decorative: true`.

**Backends implementing `ScenePainter`:** `a11y_wrap` gains a keyword-only-style
third parameter `flow_to=None`. It is optional and defaults to the previous
behaviour, so an existing implementation keeps working; accept and ignore it, or
express it if your medium has an accessibility tree.

## [1.1.0] — 2026-08-01

No rendered byte moved. The readability channel only observes, so this is a
minor release even though the signals it emits changed substantially.

See [docs/migration-source-of-truth.md](docs/migration-source-of-truth.md) for
the full migration, including the corpus-level before/after.

### Fixed

- **An unfilled frame no longer hides a contrast failure.** `_occludes()` was a
  tautology — it was only ever called where its condition was already true, so
  it always returned `True` and the documented exemption for `fill="none"` never
  happened. A decorative unfilled frame overlapping text silently downgraded a
  real WCAG failure to an advisory `contrast-unverified`. The test proves it:
  a 1.03:1 page reported `contrast-unverified` with the frame and
  `low-contrast (error)` without it. The rule is now "does this rect put ink
  down?" rather than "can I name its colour?" — a gradient, pattern or
  translucent scrim still stops the backdrop search.
  **Corpus effect: `error:low-contrast` 1413 → 1704**, all pre-existing defects
  that were being suppressed.
- **CSS functional colour notation resolves.** `rgb()`, `rgba()`, `hsl()`,
  `hsla()` in comma or space/slash form, percentage channels, `#rgba` and
  `#rrggbbaa`. The engine emits `rgba(...)` in the committed corpus and the gate
  dropped every functional form as an unknown keyword. Alpha now composites
  against the ground and multiplies with `opacity`/`fill-opacity`, so a
  translucent ink is judged at the colour a reader actually sees. Malformed
  colour is still unresolved, never guessed.
- **A pure `translate()` is applied rather than surrendered to.** Any transform
  in scope used to disqualify a whole run from contrast scoring. Translations
  are now composed through the container stack and baked into coordinates, and
  they move the containment test correctly. `rotate`/`scale`/`skew`/`matrix()`
  are still refused — `matrix()` is deliberately not decomposed.
  **Contrast coverage: 61.7% → 82.2% of text lines.**
- **`measure-too-short` no longer fires on labels.** Bringhurst 2.1.2's 45–75
  band describes continuous copy; the rule was flagging comic speech balloons
  and calendar cells, which are short by design. It now requires
  `prose_min_lines` **and** `prose_min_chars`. **Corpus effect: 428 → 0
  signals** — every hit was a false positive. `measure-too-long` is deliberately
  not gated: a line too long to track is a defect either way.

### Added

- `LegibilitySignal.total` — the denominator `count` was measured against, or
  `None` where no population exists. `contrast-unverified` sets it to every
  contrast subject on the page, so coverage is `1 - count/total` without parsing
  prose out of `basis`. Additive: `to_dict()` gains a `"total"` key and
  `from_dict()` tolerates payloads written without one.
- `contrast_coverage(svg_pages, *, policy=None)` — how much of the type on a
  page set the contrast gate could actually score. The gate never guesses, so a
  clean result should always be quoted with its coverage.
- `audit_document(...)["legibility_coverage"]`, plus a `contrast-coverage-low`
  health flag below `audit.COVERAGE_FLOOR` (0.90), so a clean contrast verdict
  over unverifiable ground no longer reads as a pass.
- `LegibilityPolicy.prose_min_lines` (3) and `prose_min_chars` (120) — what
  counts as running prose for the measure rule.
- Package-root exports: `Renderer`, `normalize_doc`, `assess_pages`,
  `contrast_coverage`, `LegibilityPolicy`, `LegibilitySignal`, `OverflowSignal`,
  `PaintSignal`. Deep import paths still work.
- `tooling/bless_golden.py` and `make golden-status` / `golden-add` / `golden` —
  the only writer of `tests/golden/`.

### Changed

- **This tree is the source of truth for the engine.** The monorepo depends on
  this distribution rather than owning `src/frameforge/rendering/`, so fixes
  land here directly. The README's "a patch here is a fork" rule is retired.
- **The parity gate is replaced by a self-contained golden corpus.**
  `test_render_parity.py` compared against the monorepo engine behind a
  `pytest.importorskip`: without the monorepo installed it skipped all 12 cases
  and `make check` still passed, so the pixel claim was never actually checked.
  It also silently capped itself at the first 12 of 53 fixtures.
  `test_render_golden.py` renders fixtures committed here and compares
  byte-for-byte against committed SVG — a missing golden **fails**, and the
  corpus size is printed on every run.
- **`test_extraction_fidelity.py` → `test_package_invariants.py`.** The
  upstream-equality assertions are retired; the invariants that were never
  claims about upstream are kept and extended with an import-cost check.
- `make check` is now `lint + test`. `extract-check` is gone;
  `tooling/extract_render.py` is kept for provenance and one-off re-imports.

### Migration

Additive except for one edge: **if you assert on the exact key set of
`LegibilitySignal.to_dict()`, add `"total"`.**

To restore the pre-1.1.0 measure behaviour:

```python
LegibilityPolicy(prose_min_lines=2, prose_min_chars=0)
```

There is no way to restore the pre-1.1.0 occlusion behaviour, and none is
offered — it suppressed genuine accessibility failures.

**Cross-repo:** `frameforge/src/frameforge/conform.py` still imports the
legibility service from `frameforge.rendering...`, so the monorepo's
`legibility_report()` and MCP render warning keep the old behaviour until that
import is repointed at `frameforge_render`. The in-flight SDK split is already
moving those imports; nothing is needed in this repository.

## [1.0.0] — 2026-07-31

### Added

- Initial release. The monorepo's `frameforge.rendering` bounded context,
  extracted unchanged, carrying the b1 golden oracle.
- Solve a FrameForge document (a plain `dict`) into SVG, HTML or TikZ/PDF.
- Diagnostics channels: overflow, legibility, paint intent, a11y semantics.
- Core dependency is `pyphen` and the standard library; `metrics`, `browser`,
  `cairo`, `raster` and `loader` are extras that degrade gracefully.
