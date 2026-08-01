# Changelog

All notable changes to `frameforge-render` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The version tracks the **render API**, not the document contract —
`frameforge_api.HEAD_VERSION` says which document revision the family speaks.
A change that moves rendered pixels is a major bump.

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
