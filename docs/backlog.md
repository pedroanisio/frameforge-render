---
disclaimer:
  notice: >-
    No information within this document should be taken for granted.
    Any statement or premise not backed by a real logical definition
    or verifiable reference may be invalid, erroneous, or a hallucination.
  generated_by: "Claude Opus 5 (1M) via Claude Code"
  date: "2026-08-01"
---

# Backlog

Work known to be outstanding, with enough context to pick up cold. Items are
removed when done, not ticked — git history is the record of what was finished.

Opened 2026-08-01 alongside the 1.1.0 legibility corrections.
Revised 2026-08-01 after 1.2.0 (the render-fidelity corrections).
Revised 2026-08-01 after 1.3.0 (justified measure floor + tier-2 oracle).
Revised 2026-08-01 after 1.4.0 (break policy — Group C increment 1).
Revised 2026-08-01 after 1.5.0 (list/block/figure detail — Group C increment 3).
Revised 2026-08-01 after 1.6.0 (counter series — Group C increment 2).
Revised 2026-08-01 after 1.7.0 (cross-references — Group C increment 4).
Revised 2026-08-01 after 1.4.0 (synthesised conic gradients, glyph `fill`, the
`inert_style_key` false positives) — items 6-11 opened by that work.

---

## 00. ~~The monorepo still owns a second copy of the engine~~ RESOLVED — verify before reading further

> **Re-measured 2026-08-01 and no longer true.** `src/frameforge/rendering/`
> does not exist; the monorepo declares `frameforge-render>=1.9,<2` and
> resolves it from `../frameforge-render` as an editable path dependency; 14
> of its files import `frameforge_render` (10 in `tooling/`, 4 in the shipped
> package). The repoint happened. **The original text is kept below because
> it was acted on as fact for two releases** — including by an agent that
> declared later work blocked on it (item 03b) when it was not. A backlog
> item that describes a tree is only as true as the last time someone looked.

### Original text (superseded)

**The monorepo owns a second copy of the engine — BLOCKING, and the README is wrong about it**

**Repo:** `frameforge` + this one · **Severity:** HIGH · **Opened:** 1.3.0

This repository's README states:

> "That subtree was deleted from the monorepo on 2026-08-01, so the derivation is
> finished: this tree is now authoritative and is edited directly."

**Measured on 98515a2, it is not.** `frameforge/src/frameforge/rendering/` still
contains **49 Python modules**, and `frameforge/pyproject.toml` has **no
dependency on `frameforge-render`**. So there are two live copies of the engine
and nothing keeps them in agreement.

Everything landed here since the split exists in this copy only:

| landed here | present in the monorepo copy? |
|---|---|
| word-gap justification (1.2.0) | no |
| authored `id` emission / `aria-flowto` (1.2.0) | no |
| `inert_style_key` warning (1.2.0) | no |
| `justification_relaxed` + Knuth tolerance 1.0 (1.2.0) | no |
| `justified-measure-too-short` (1.3.0) | no |
| tspan `style=` parsed by the legibility pass (1.3.0) | no |

Anything rendering through `frameforge.rendering` — the MCP server, `conform.py`,
the CLI — is running the pre-fix engine and will keep letterspacing justified
text.

**Do, in this order:**

1. Correct this repository's README: the derivation is *not* finished. Claiming
   it is, is how the divergence stayed invisible.
2. Execute CUTOVER.md steps 2–4 — codemod the 133 files, add the dependency,
   delete `src/frameforge/rendering/`.
3. Re-run the monorepo's own `tests/golden/oracle.lock.json` (88 pages) against
   the new engine. It **will** drift, and the drift is the 1.2.0/1.3.0 fixes
   arriving. `python tooling/bulk_oracle.py --classify` in this repo answers
   "rounding or real?" for the same corpus.

**Do not** re-import the monorepo's reference SVGs to resolve the drift. They
predate the fixes; importing them would import known-wrong pixels. Tier 2 here
already uses those documents with a lock recorded from *this* engine.

---

## 01. `frameforge-fonts` is wired to the engine but not to the SDK

**Repo:** `frameforge-sdk` · **Severity:** medium · **Opened:** 1.3.0 ·
**Closed:** 2026-08-01

The canonical adapter now lives in `frameforge-fonts.metrics`. The SDK exposes
it as `closure_metrics()` and accepts `metrics_provider=` on measure, fit, wrap,
height, and static validation. The engine, HTML backend, conformance reports,
goldens, and MCP render/fit tools accept the same provider; MCP results report
the closure hash and `metrics_mode: closure`.

Regression coverage pins provider precedence, strict failure propagation,
generic aliases, cold-store import, SDK/renderer agreement, HTML/report/golden
threading, MCP input confinement, and default packaging of the metrics extra.
Publication/deployment remains a release operation; this record describes the
validated source state and must not be read as a published-package claim.

---

## 02. The generic→face map is declared twice

**Repo:** this one · **Severity:** low · **Opened:** 1.3.0

`bulk_oracle.GENERICS` maps `sans-serif` → `DejaVu Serif`/`DejaVu Sans`/… for
tier 2. Tier 1 needs no map because its fixtures name concrete faces (STANDARD.md
B7). If a tier-1 fixture ever legitimately needs a generic, the map must move
somewhere both tiers read — probably beside the closure it describes, since it is
a property of *that* closure's contents, not of either corpus.

---

## 03. ~~Schema Group C — the rest of the inert-but-declared surface~~ CLOSED

**Repo:** this one · **Severity:** medium · **Opened:** 1.4.0 · **Closed:** 1.9.0

`tooling/schema_inertness.py` found **90 observationally inert fields** across 19
documents. All seven increments have shipped, plus three more the enlarged
corpus surfaced afterwards.

| # | increment | fields | version |
|---|---|---|---|
| 1 | ~~break policy~~ | 14 | 1.4.0 |
| 2 | ~~numbering~~ | 9 | 1.6.0 |
| 3 | ~~list + block detail~~ | 4 | 1.5.0 |
| 4 | ~~cross-references~~ | 5 | 1.7.0 |
| 5 | ~~footnotes~~ | 3 | 1.8.0 |
| 6a | ~~flow measurement through the closure~~ | — | 1.9.0 |
| 6b | ~~flow-table detail~~ | 6 | 1.9.0 |
| 7 | ~~code listing~~ | 3 | 1.9.0 |
| 8 | ~~structure ids & semantics~~ | 4 | 1.9.0 |
| 9 | ~~navigation links~~ | 5 | 1.9.0 |
| 10 | ~~font tokens~~ | 3 | 1.9.0 |
| 11 | ~~`Gradient.shape`~~ | 1 | 1.9.0 |
| 12 | ~~multi-column flow~~ | 5 | 1.9.0 |
| 13 | ~~citations & bibliography~~ | 9 | 1.9.0 |
| 14 | ~~`coordinate_mode`~~ | 1 | 1.9.0 |
| 15 | ~~`outer_ring`~~ | 4 | 1.9.0 |

**Measured:** inert 90 → 48, responsive 277 → 378, over a corpus that grew from
19 documents to 42 as each increment added its own specimen.

**The two decisions recorded, because both were "should this be here at all":**

- **Citations, yes; a CSL processor, no.** `CiteInline` and `BibliographyFlow`
  render author–year from the document's own CSL-JSON. `BibliographyFlow.csl`
  names a *style* and is REPORTED, not honoured — parsing CSL style XML, locale
  files and same-year disambiguation is a processor ecosystem, and rendering in
  a house format while claiming to have applied the named style would look
  correct and be wrong.
- **`CodeFlow.language`, yes; syntax highlighting, no.** No lexer was added. The
  tag is carried onto the listing as `data-language` so a consumer that DOES
  highlight has what the author declared.

**What remains inert, and why it is not a defect:** every one of the 48 is
either inert *by specification* — `meta` bags "never interpreted by the
renderer", `Page.notes` "not rendered", `Page.post` "vector output unaffected",
`bind` "resolved at expansion" — or a probe artifact where the corpus declares a
value equal to the default. The first group is now pinned by
`tests/test_inert_by_specification.py` as executable claims, so it stops being
re-derived as a permanent backlog. `Humanize.*` belongs to that first group: it
is a RASTER effect, and the SVG path is inert by contract, not by omission.

**The batching warning held.** Every increment moved at least one real document,
and each was attributed to one cause before its lock was rewritten — increment
6a to line breaks and recovered `Cell.content`, 10 to the eight documents that
declare font tokens, 13 to `spectral-methods` alone, 15 to `pals-genai-arch-ptbr`
alone.

---

## 03b. The 1.9.0 capabilities are not on the SDK or MCP surface — cross-repo

**Repo:** `frameforge` (the monorepo) · **Severity:** medium · **Opened:** 1.9.0

Sixteen capabilities landed in `frameforge-render` in 1.9.0. None is reachable
from an authoring session yet: the SDK and MCP server live in the monorepo, and
nothing there knows these fields exist.

**Correction to the first draft of this item.** It said the work was blocked on
item 00 — "the monorepo still carries its own copy of the engine and does not
depend on this package". **That is no longer true, and stating it cost a day of
imagined blockage.** Measured on 2026-08-01:

- `src/frameforge/rendering/` **does not exist**. The second copy is gone.
- `pyproject.toml` declares `frameforge-render>=1.9,<2` and resolves it from
  `../frameforge-render` as an editable path dependency.
- **14 monorepo files import `frameforge_render`** — 10 under `tooling/`
  (`validate.py`, `render_golden.py`, `cross_backend_fidelity.py`, …) and 4 in
  the shipped package (`cli.py`, `conform.py`, `fontpack.py`, `__init__.py`).

So the repoint already happened. Items 00 and 01 should be re-read against the
tree before anyone acts on them.

**This item is therefore unblocked and straightforwardly doable.** Per
capability: an SDK builder or keyword, an entry in the MCP
`describe_capabilities` payload, and a runnable client in `static/examples/`.
The engine-side documentation is complete — every one of the sixteen has a
README section, a CHANGELOG entry stating what it does NOT do, and a golden
fixture that is itself a worked example.

Two carry a scope statement that must be repeated verbatim on any SDK or MCP
surface, because both are places where a caller could reasonably assume more
than the engine does:

- `BibliographyFlow.csl` names a citation STYLE and is **not applied**.
- `CodeFlow.language` is **not** syntax highlighting; no lexer ships.

---

## 04. `_render_flow_pages` — the pagination core is extracted; the emitters are not

**Repo:** this one · **Severity:** medium · **Opened:** 1.4.0 · **Part-closed:** 1.9.0

**Done:** `application/flow_paginator.py` (250 lines) owns the cursor, the
columns and the leaf break. Seven of the ten `nonlocal`-shared variables are
gone — `x`, `top`, `usable`, `bottom`, `cy`, `body`, `pages` — and with them 13
of the 16 `nonlocal` statements. The emitters are now CALLERS of the paginator
rather than closures OVER its state.

The refactor moved **zero pixels**: 49 tier-1 golden pages compare
byte-for-byte and 217 tier-2 pages by hash, all unchanged. It also bought the
first unit tests of the pagination mechanics themselves — 26 of them, including
the invariant that a column advance must NOT release the footnote foot, which
previously could only be checked by rendering a document and reading the SVG.

**Not done:** `_render_flow_pages` is still 1412 lines, because the ~25
emitters (`emit_table`, `emit_para`, `emit_toc`, `emit_bibliography`, …) remain
nested closures. They are the bulk of the length, and they are now the *only*
thing left in there — the function is a flowable-dispatch table around an
injected paginator rather than a god-object.

**The remaining three `nonlocal`s** are `prev_kind`, `measuring` and
`pending_break` — story-loop flags, not geometry. They are a much smaller and
more honest coupling than what they replaced, and extracting them means
extracting the story loop, which is the next cut if one is wanted.

---


## 05. Extend inert-field reporting from text styles to the whole document

**Repo:** this one · **Severity:** medium · **Opened:** 1.4.0

`_report_inert_keys` covers `TextStyleResolver`'s ~50 keys. The schema has 1696
fields. A document declaring `humanize`, `break_before: sideways` (now caught),
`coordinate_mode`, or any of the ~50 class-C fields gets no signal.

The mechanism exists and works; only its scope is wrong. Generalising it to the
document walk turns every remaining class-C field from a silent no-op into a
reported one — which is most of the user-visible value of implementing them, at a
fraction of the cost.

Pair it with a tier-1 rule: **no fixture may declare an inert field.**
`connector-anchor-routes.fg.yaml` declares `coordinate_mode`, which nothing reads.

---

## 0. De-duplicate the UML visibility formatter (cross-repo)

**Repo:** `frameforge-sdk` · **Severity:** medium · **Opened:** 1.2.0

`frameforge_sdk/uml/class_diagram.py` defines the visibility glyph map **twice**
(`_format_attribute_for_width`, `_format_operation_for_width`), and its docstring
says it "Mirrors `frameforge.renderers.uml._format_attribute` exactly" — **a
module that no longer exists**. The mirror had no original, which is exactly how
it came to disagree with the renderer without anyone noticing: the SDK measured
`+ sha256: str` to size a classifier box while the renderer drew
`publicsha256: str` into it.

1.2.0 fixed the renderer side and exported the map, so the duplication can now
collapse:

```python
from frameforge_render.application.uml_renderer import VISIBILITY_GLYPHS
```

**The comment above the duplication argues against that import** — "the composer
should be usable independently of the renderer" — and that argument is sound.
The alternative is to keep two copies and add a test in `frameforge-sdk` that
asserts they agree, which is the pattern used elsewhere in the family for
deliberate duplication. **Either is fine; silently having two is not.**

Nothing to do in this repository. `VISIBILITY_GLYPHS` and `visibility_prefix()`
are public and pinned by `tests/test_uml_notation.py`.

---

## 1. Repoint `frameforge.conform` at `frameforge_render` (cross-repo, blocking)

**Repo:** `frameforge` · **Severity:** high · **Owner:** the in-flight SDK split

`src/frameforge/conform.py` imports the legibility service from its own copy:

```python
from frameforge.rendering.domain.services.legibility import (...)
```

Verified 2026-08-01: that copy has no `contrast_coverage`, no
`LegibilitySignal.total`, and no prose gate — i.e. none of the 1.1.0 fixes.
**Until the import is repointed, the monorepo's `legibility_report()` and the
MCP render warning keep the old behaviour**, including the `fill="none"`
occlusion bug that suppresses genuine WCAG failures.

Both downstream surfaces forward `LegibilitySignal.to_dict()` verbatim
(`conform.render_pages_with_stats` builds `[s.to_dict() for s in assess_pages(svgs)]`,
and the MCP result is that list as JSON), so **no other change is needed** —
the new `total` key propagates the moment the import moves.

**1.2.0 adds to the same blockage, and the same way.** `frameforge-mcp`'s
`pipeline.py` still imports `frameforge.rendering.provenance` and
`frameforge.conform`, and calls `render_pages_with_stats(..., diagnostics=True)`,
which forwards the renderer's `diagnostics` dict verbatim. So the two new
warnings — `reading_order_unresolved` and `reading_order_hidden` — reach the MCP
result with **no MCP change at all**, the moment that import is repointed. Until
then, an MCP client is told nothing about a reading order that names a
non-existent or `aria-hidden` object.

No schema work is needed anywhere: `visibility`, `spans`, `columns[].align` and
`reading_order` are all already in `frameforge-api` (`ColumnSpec.align`,
`Page.reading_order`, and UML boxes' `extra="allow"` payload). 1.2.0 renders
fields the contract already defined; it adds none.

Nothing to do in this repository.

## 2. Rebuild the golden corpus

**Repo:** this one · **Severity:** medium

The corpus is being rebuilt deliberately, one fixture at a time, so that every
pinned page has been looked at rather than mass-generated.

```bash
make golden-status     # covered vs. not yet covered
make golden-add FIXTURE=../frameforge/tests/fixtures/<name>.fg.yaml
```

Seeded with 7 of the 53 reference fixtures, all since **replaced** by fixtures
authored here (STANDARD.md A2). The corpus now spans inline spans, tables, UML
compartments, connector routing, accessibility semantics, canon recto/verso and
keep-together flow.

**Rebuild it with your eyes open.** 1.2.0's four render defects were all found by
rasterizing the corpus through headless Chromium and looking at the pictures —
not by any gate, because every one of them was well-formed SVG that the byte
floor was pinning as correct. Two had a fixture written specifically to catch
them, and neither did: a fixture catches a regression *from* its golden and
cannot catch a defect blessed *into* it. README's "Look at the corpus, not only
at its bytes" has the script; run it whenever a golden is re-blessed.

`test_render_golden.py::test_corpus_coverage_is_reported` prints the size on
every run, so partial coverage stays visible. Note the reference corpus lives in
a repo that is mid-refactor; copy fixtures in rather than depending on it.

## 2b. UML compartment type does not follow the document scale

**Repo:** this one · **Severity:** low · **Opened:** 1.2.0

1.2.0 made `UmlRenderer` take its FACE and its INK from the document's `body`
cascade. It deliberately did **not** take the SIZE: the compartment ranks
(stereotype 10, name 12, member 10) are still hardcoded, so a UML box on a
1920-unit deck sets its members at 10 units — under that canvas's own legibility
floor of 27.4.

`tests/fixtures/uml-class-compartments.fg.yaml` documents the workaround in a
comment and shrinks its canvas to 600 to stay legible. That is a fixture bending
around an engine limitation, which STANDARD.md B2 explicitly warns against ("a
canvas unit is not a point ... always derive; never transplant a number").

Deriving the ranks from `body.size` changes the height of every compartment, so
it is a pixel-moving change with its own argument (C4) and its own re-bless —
which is why it was not folded into 1.2.0's palette work. Do it as its own
change, and re-tune the fixture's canvas back up afterwards.

## 3. Lint `src/` (139 pre-existing findings)

**Repo:** this one · **Severity:** low

`make lint` covers `tooling tests` only. That scope was correct while `src/` was
vendored — findings were fixed upstream and re-extracted. Now that this tree is
the source of truth, `src/` should be linted too:

```bash
uv run ruff check src        # 139 findings, 106 auto-fixable
```

All pre-existing; none introduced by 1.1.0. Do this as its own change, and
**re-run `make test` after** — the golden corpus is the guard against an
"auto-fix" that moves rendered bytes.

## 4. Raise contrast coverage above 82.2%

**Repo:** this one · **Severity:** low

1.1.0 took the share of text lines with a resolvable backdrop from 61.7% to
82.2%. The remainder is principled refusal, in descending order:

| cause | share | tractable? |
|---|---|---|
| gradient / pattern ground | ~11% | no — the ground genuinely has no single colour |
| non-translate transform in scope | ~6% | partly — `matrix()` that is a pure translation could be decomposed |
| translucent scrim over a resolved rect | small | yes — compositing the rect stack would resolve it |

Neither remaining fix should relax PALS's Law: anything genuinely unresolvable
must still be counted and reported, never assumed.

## 5. Decide the fate of `tooling/extract_render.py`

**Repo:** this one · **Severity:** low

Kept for provenance and one-off re-imports, no longer wired into `make check`.
It exits 2 when the monorepo has no `src/frameforge/rendering` subtree — which
is the intended end state. Delete it once the split is settled and nobody needs
the re-import path.

---

## 6. Glyph-clipped gradient fill

**Repo:** this one · **Severity:** medium · **Opened:** 1.4.0

`fill` on a text style now paints the glyphs (1.4.0) — but only a **colour**. A
paint object as glyph fill means clipping the ramp to the glyph outlines, which
the engine does not do; the text renders in its resolved `color` and the render
reports `text_fill_unsupported`.

`tests/fixtures/vitreous.fg.yaml` is the live example: its cover title asks for
a linear-gradient glyph fill, with no `color` to fall back to.

The SVG mechanism is a `<clipPath clipPathUnits="userSpaceOnUse">` holding a copy
of the `<text>`, or `mask` + `background-clip: text` for the HTML backend.
`Renderer._obj` already carves out `background_clip: "text"` from the background
chain for this idiom and calls it "an open engine feature", so the seam exists.

Blocked on nothing. The reason it did not land with 1.4.0 is scope: it is a new
capability rather than a defect leaving, and `text_fill_unsupported` makes the
gap loud in the meantime.

---

## 7. TikZ has no conic gradient

**Repo:** this one · **Severity:** low · **Opened:** 1.4.0

1.4.0 synthesises a conic sweep for SVG (`domain/services/conic.py`) and makes
TikZ **decline** one — pgf has no conic shading, and the backend previously fell
through to the radial branch with no warning at all.

The domain half is backend-neutral: `conic_wedges()` returns angles and colours,
and TikZ can draw a wedge fan as well as SVG can (`\fill[c] (cx,cy) -- (x0,y0)
-- (x1,y1) -- cycle;` inside a clip scope).

**What stops it is verification, not difficulty.** This repository has no test,
fixture or golden that exercises TikZ output, and no LaTeX toolchain in `make
check`. Emitting a wedge fan into a coordinate space whose y-axis convention
nobody has checked is precisely the well-formed, non-crashing, never-looked-at
output the corpus exists to prevent. Build a TikZ gate first; then this is an
afternoon.

---

## 8. `strict=True` does not fail loudly — the per-object net swallows it

**Repo:** this one · **Severity:** HIGH · **Opened:** 1.4.0

`tooling/corpus_render.py` states the guarantee in its own docstring:

> `strict=True`: a fixture naming a face the closure does not pin **fails
> loudly**. The alternative is measuring it with an estimate and pinning the
> wrong pixels forever, which is precisely the failure a golden corpus exists to
> prevent.

It does not fail loudly. `Renderer._obj`'s per-object safety net
(`renderer.py`, `except Exception`) catches the `UnavailableFontError`, records
it in `diagnostics["skipped_objects"]` and returns `""`. The page then renders
"successfully" with the object gone.

`tests/fixtures/vitreous.fg.yaml` is the proof: it declares 56 text objects
naming Georgia / Times New Roman / Helvetica Neue / Menlo, the corpus closure
pins only the three DejaVu faces, and its golden contains **zero** `<text>`
elements across 8 pages. Strict mode's stated purpose was to prevent pinning
wrong pixels; it pinned *absent* ones instead.

Nothing in the suite can see it — `grep -rn skipped_objects src/ tooling/ tests/`
returns three hits, all in `renderer.py`, and **zero assertions**:

| gate | why it is blind |
|---|---|
| `test_render_golden` | byte-compares against what was recorded — it ratifies the omission |
| C1 `..._without_losing_content_to_its_own_boxes` | asserts `truncations`: content lost to a **box**. An object dropped whole never reaches layout |
| `test_c1_renders_with_an_empty_legibility_report` | finds no illegible text because there is no text |
| `test_the_corpus_renders_with_no_warnings` | a skip is recorded in `skipped_objects`, not `warnings` |

Two independent fixes, both wanted:

1. let `UnavailableFontError` propagate when the metrics provider is strict, so
   the corpus renderer keeps the promise it documents;
2. add a corpus-standard clause asserting `skipped_objects == []`, so *any*
   fixture silently losing *any* object fails.

Today a fixture can lose arbitrary objects with every gate green. `vitreous` is
merely the one that lost all of them.

---

## 9. `vitreous.fg.yaml` does not meet STANDARD.md

**Repo:** this one · **Severity:** medium · **Opened:** 1.4.0

**Status: the gate is green.** Every clause below has since been answered, and
this entry is kept for the decision at the end, which is still open.

| clause | was | now |
|---|---|---|
| B1 closed palette | 75 hexes painted, `defs.tokens.colors` empty | answered by `role: gauge` (STANDARD.md A5) |
| A1 description | no `description` key at all | present |
| B7 three type families | render emits zero `font-family` (item 8 — all text dropped) | text renders; families present |
| B7 `_a`/`_b` pair | no panel pair | excused by `role: gauge` |
| C1 no warnings | `post_raster_only` x8, `text_fill_unsupported` x1 | now a DECLARED-signal contract (`vitreous.expect.yaml`), and it matches |

The C1 inventory above was also incomplete when it was written. Two corrections,
both landed:

- **`collapsed_line_breaks` x11 — 57 discarded authored breaks — was never
  listed, and it was the one that corrupted a rendered page.** The other two are
  stated limits (raster post does not reach SVG; glyph paint takes a colour).
  This one was content leaving: the contents page sets a table of contents as
  four parallel columns whose `line_height` carries a shared 33.6-unit row
  pitch, and with the breaks collapsed each column reflowed independently to
  3 / 2 / 4 / 4 lines — numeral `I` no longer beside *The Lamp* beside page 11.
  All 11 objects now declare `white_space: pre-wrap`, and the four columns drop
  the doubled breaks that duplicated their own leading. Gated by
  `tests/test_authored_line_breaks.py`, corpus-wide.
- **`justification_relaxed` x1 appeared when the breaks were honoured**, and is
  now declared. It is true: the second paragraph of the left column on page 7,
  in a 278-unit measure, has no breaking Knuth's tolerance of 1.0 admits — its
  opening line wants +14.84 units across six word gaps, about twice what those
  spaces can give. It was hidden while the blank line between the two paragraphs
  collapsed, because gluing them into one fourteen-line paragraph gave
  Knuth–Plass enough extra break opportunities to find a legal setting. Silencing
  it would mean setting that column ragged or rewriting generated copy; declaring
  it is the honest option, and it is what C2 is for.

It is a ~1 MB generated showcase document, and STANDARD.md A4 asks for "the
smallest document that reaches the path". The two are not reconcilable by
editing the fixture.

**The decision is which lane it belongs in**, and it is a decision, not a bug:

- a showcase lane (e.g. `tests/showcase/`) globbed by the golden gate but not by
  the standard gate — keeps the pixel pin, keeps the craft floor intact;
- or drop it from the corpus and lose the pin.

Relaxing the failing clauses is the third option and the worst one: it lowers the
floor for the nine fixtures that do meet it.

---

## 10. Document the conic `at` disambiguation in the SDK and MCP guide

**Repo:** `frameforge-sdk` (+ `frameforge-mcp`) · **Severity:** low · **Opened:** 1.4.0

**Signature parity is already exact** and needs no change.
`frameforge_sdk.paint.conic_gradient(stops, *, at, from_angle, repeating)` maps
onto every field 1.4.0's engine reads — `stops`, `at`, `from`, `repeating` — and
`frameforge_mcp.guide` already lists the helper. The SDK and MCP have been
offering conic gradients all along; what changed is that the engine now draws
one.

What is missing is one behavioural rule the SDK docstring cannot currently state
because it did not exist until 1.4.0. `at` has **two readings**, chosen by value:

- a pair inside `0..1` is a fraction of the object's bounding box;
- a pair outside it — or any pair with an explicit `radius` — is a point on the
  page.

That matters to an SDK caller: `at=[0.5, 0.5]` centres in the box, `at=[397.0,
612.0]` centres on the page, and the difference is silent. The page-coordinate
reading is also the exact one (the bbox reading shears the sweep in a non-square
box), which is worth saying where people choose between them.

Current docstring: *"``at`` is the centre (CSS position string or ``[x, y]``)."*

Also worth adding to `frameforge_mcp.guide`: TikZ/PDF output has no conic
(`gradient_conic_unsupported`), so a document that must render through
`--to pdf` should not depend on one.

Not done here because `frameforge-sdk` has unrelated uncommitted work on `main`;
this is a docstring change to land with whoever owns that branch.

---

## 11. Break-control work landed in `renderer.py` concurrently with 1.4.0 — tier 2 is drifting

**Repo:** this one · **Severity:** HIGH (unlanded work, red gate) · **Opened:** 1.4.0

While 1.4.0 was being written, a **second session** implemented authored break
policy in the same files: `renderer.py` gained `pending_break`,
`break_policy()`, `apply_break_before()` and a `break_after: avoid`
keep-with-next rule (approx. lines 2321 and 2931-3173), `flow_layout.py` gained
87 lines, and `tests/test_break_control.py` and `tooling/schema_inertness.py`
appeared untracked. None of it is 1.4.0's.

**It is not finished, and it is currently red:**

| failing | cause |
|---|---|
| `tests/test_break_control.py` (6 tests) | the feature's own gate; the implementation does not yet satisfy it |
| `tests/test_bulk_oracle.py::…[neutron-stars.fg.json]` pages 2-5 | **tier 2 has drifted.** That document declares `break_after: avoid` x11 and `break_before: avoid` x2; honouring them repaginates it |
| `test_the_engine_needs_only_pyphen_at_import_time`, `test_importing_the_package_root_pulls_in_no_optional_dependency` | pass in isolation, fail only when `test_break_control.py` is collected — import-order pollution from that module |

**Do not `--relock` tier 2 to clear this.** The drift is a real pagination
change from an unfinished feature. Re-locking would pin half-implemented
behaviour as the regression floor, which is exactly what the tier-2 oracle
exists to prevent. Re-lock once `test_break_control.py` is green, and say in the
commit that `neutron-stars` repaginated because `break_after: avoid` is now
honoured.

1.4.0 touched `renderer.py` too (`paint(..., box=)`, `new_page(size)`, the
`text_fill_unsupported` warning in the text branch). The two sets of edits are
interleaved in one uncommitted working tree and were never merged deliberately.
**Separate them before committing** — `git add -p`, or land 1.4.0 first and
rebase the break work on it.

Verified attribution: with `--ignore=tests/test_break_control.py`, the only
failures left are `neutron-stars` (above) and the five `vitreous` clauses of
item 9. Every 1.4.0 gate — the 10-fixture golden corpus, the three new test
modules (76 tests), and `ruff check tooling tests` — is green.

---

## 12. Three tier-2 documents carry the baseline correction but stay unlocked

**Repo:** this one · **Severity:** MEDIUM · **Opened:** with the
`dominant-baseline` correction (Unreleased)

The justified-lone-line fix (`renderer.py`, `render_text`) added
`dominant-baseline="central"` to every single line seated on its box centre.
Measured before/after through `tooling/bulk_oracle.render_pages`, it moved
**four** tier-2 documents:

| document | locked? | why |
|---|---|---|
| `amazon-proxy-2026` | **yes** — re-locked with the fix | it was green before the change, so the whole delta is this fix's (211 `<text>` tags, all of them the added attribute and nothing else) |
| `chroma-styling-showcase` | **no** | already red before the change |
| `neutron-stars` | **no** | already red before the change — see item 11 |
| `spectral-methods` | **no** | already red before the change |

`bulk_oracle.py --relock` is **all-or-nothing**: it re-records every document.
Running it to clear `amazon-proxy` would have pinned the other three documents'
pre-existing, unreviewed drift as the regression floor — the precise failure the
tier-2 oracle exists to prevent, and the same reason item 11 says not to relock
`neutron-stars`. So `amazon-proxy` was updated surgically (its entry in
`tests/bulk/oracle.lock.json`, from `bulk_oracle.page_hashes`) and the other
three were left alone.

**What is outstanding:** those three documents' locks now owe *two* changes, not
one. Whoever finishes the work that made them drift must, when they relock:

1. Confirm with `--classify` that the residue is what they expect.
2. Say in the commit that part of the delta is the baseline correction —
   `dominant-baseline="central"` appearing on lone lines — and part is theirs.

**Worth having either way:** a per-document `--relock <name>`. Its absence is
what forces this note to exist, and it will force the same note next time.

**Do NOT** clear this by running `--relock`.
