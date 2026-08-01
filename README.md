# frameforge-render

The FrameForge v2 **render engine**: solve a document into SVG, HTML, or
TikZ/PDF, and report what the render actually did — overflow, legibility, paint
intent, accessibility semantics.

This is the monorepo's `frameforge.rendering` bounded context, extracted
unchanged. It is not a reimplementation and not a fork: `src/frameforge_render/`
is written by `tooling/extract_render.py` and by nothing else, and a fidelity
gate fails if it drifts from upstream.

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
`tests/test_extraction_fidelity.py` enforces it rather than trusting it.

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

## Re-syncing from the monorepo

```bash
make extract         # re-derive src/frameforge_render from ../frameforge
make extract-check   # GATE: fail if the committed tree drifted
make check           # extract-check + lint + tests
```

Point at a checkout elsewhere with `FRAMEFORGE_REPO=/path/to/frameforge`.

Because `src/` is vendored, lint and behaviour findings there are fixed
**upstream and re-extracted** — never patched in place. A patch here is a fork.

## Verification

`make test` runs two independent gates:

- **`test_extraction_fidelity.py`** — the committed source is exactly what a
  fresh extraction produces, every upstream module moved, and no import of the
  wider family crept in.
- **`test_render_parity.py`** — the same fixture documents rendered by this
  engine and by the monorepo engine, in one interpreter, produce **byte-identical**
  SVG. "Extracted unchanged" is a claim about pixels, and this is where it is
  actually checked.

## Disclaimer

This work is subject to the methodological caveats in the root repository's
[DISCLAIMER.md](https://github.com/pedroanisio/frameforge/blob/main/DISCLAIMER.md).
