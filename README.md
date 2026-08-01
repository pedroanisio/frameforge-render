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
| `metrics` | `fonttools` | text measures by per-character estimate, not real advances |
| `browser` | `playwright` | no Chromium raster (the reference raster path) |
| `cairo` | `cairosvg` | no driver-free PNG raster |
| `raster` | `pillow`, `numpy` | `Page.post` blur/bloom/grain are no-ops |
| `loader` | `pyyaml`, `jsonschema` | `.yaml` documents must be parsed by the caller |

`pyphen` is core rather than optional on purpose: justified flow layout
hyphenates with Liang patterns (ADR-0003), and its absence would change line
breaks — the golden corpus would stop being reproducible.

Font **substitution** warnings do not need the `metrics` extra: the fontconfig
half of `font_metrics.py` is stdlib-only (`fc-match`), so the engine still tells
you when the rasterizer is about to draw a face you did not ask for.

## This tree is the source of truth

`src/frameforge_render/` began as a derivation of the monorepo's
`src/frameforge/rendering/`, produced by `tooling/extract_render.py`. **That
subtree was deleted from the monorepo on 2026-08-01**, so the derivation is
finished: this tree is now authoritative and is edited directly.

`tooling/extract_render.py` is kept as the record of how the split was performed,
and for a one-off re-import. It is **no longer wired into `make check`**: an
equality gate against a tree that is not authoritative reports drift for every
fix that lands here first, which is now every fix.

```bash
make check           # lint + tests
```

## Verification

`make test` runs three independent gates, and **none of them can skip itself**.

- **`test_render_golden.py`** — the pixel-level regression floor. Fixtures and
  their expected SVG both live in this repository, so the gate needs no sibling
  checkout: each fixture is rendered and compared **byte-for-byte** against
  `tests/golden/<fixture>/page-NN.svg`. A fixture with no golden *fails*; the
  corpus size is printed on every run so it can never look bigger than it is.
- **`test_package_invariants.py`** — the engine still takes a `dict`: no import
  of `frameforge_api`, `frameforge_sdk`, `frameforge.model` or pydantic; no
  residual `frameforge.rendering` path; the strings the engine *emits*
  (`DEFAULT_TOOL`, the HTML generator tag) unchanged; and a root import that
  pulls in none of the optional extras.
- **`test_legibility_signals.py`** / **`test_legibility_integration.py`** /
  **`test_audit_legibility_coverage.py`** — the readability channel's verdicts,
  its JSON wire form, and the coverage figure that qualifies them.

This replaced a parity gate that compared against the monorepo engine behind a
`pytest.importorskip`. In any checkout without the monorepo installed it skipped
all 12 of its cases and `make check` still reported success — and it silently
capped itself at the first 12 of 53 fixtures. Both defects are gone.

### Growing the golden corpus

The corpus is rebuilt deliberately, one fixture at a time:

```bash
make golden-status                                  # covered, and not yet covered
make golden-add FIXTURE=../frameforge/tests/fixtures/table-rows.fg.yaml
make golden                                         # re-record ALL — intended pixel changes only
```

`tooling/bless_golden.py` is the only writer of `tests/golden/`. Re-blessing
rewrites the regression floor, so it is never something `make test` does for you.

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
`measure-too-short`, `leading-too-tight`, `print-scale-mismatch`.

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
| `prose_min_lines` / `prose_min_chars` | `3` / `120` | when `measure-too-short` applies |
| `min_leading_em` | `1.15` | baseline-to-baseline floor |
| `pt_per_unit` | `0.75` | canvas unit → pt on the SVG→PDF path |

The contrast numbers are normative (W3C WCAG 2.1). The measure range follows
Bringhurst 2.1.2 (45–75 characters), set wider than the ideal so only genuinely
untrackable lines are flagged. The type-size fractions are a FrameForge
convention, not a standard — set a house minimum rather than arguing with the
default.

`measure-too-short` is deliberately gated on `prose_min_*`: Bringhurst's band
describes *continuous copy*, so a speech balloon or a calendar cell set to a few
short lines is correct by design. `measure-too-long` is **not** gated — a line
too long to track is a defect either way.

## Disclaimer

This work is subject to the methodological caveats in the root repository's
[DISCLAIMER.md](https://github.com/pedroanisio/frameforge/blob/main/DISCLAIMER.md).
