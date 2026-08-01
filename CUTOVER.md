---
disclaimer:
  notice: >-
    No information within this document should be taken for granted.
    Any statement or premise not backed by a real logical definition
    or verifiable reference may be invalid, erroneous, or a hallucination.
  generated_by: "Claude Opus 5 (1M) via Claude Code"
  date: "2026-08-01"
---

# Cutover — what the monorepo must do

The package in this repository is **complete and proven**: it extracts, imports,
and renders **byte-identically to the monorepo engine** with `frameforge` blocked
at the import hook. Nothing in the `frameforge` monorepo has been touched.

This file is the remaining work, measured rather than estimated.

---

## 1. What the split is

```
frameforge-api       the contract: what a document IS        pydantic
    ^
    |
frameforge-sdk       composition: how to BUILD one           + pyyaml
    ^
    |
frameforge           the host: conform, cli, mcp, vision, coach, live
    |
    v
frameforge-render    the engine: SOLVE one into pixels       + pyphen
```

`frameforge-render` sits *below* the host and beside the SDK — it depends on
neither. That is not a design aspiration; it is a measured property of the
existing code (§2).

## 2. Why this is the cleanest seam in the family

**`rendering/` has zero outbound `frameforge` imports.** Every absolute import
inside the 49-module subtree points back into `frameforge.rendering.*` itself.

| | measured |
|---|---|
| modules under `src/frameforge/rendering/` | 49 |
| that import `frameforge.model` / `frameforge_sdk` / `frameforge_api` | **0** |
| that import pydantic | **0** |
| non-`.py` data files that must ship | 0 |
| relative imports (`from .`) | 2 |
| distinct rewires needed | **1** — the package identity |

The renderer consumes a plain mapping (`Renderer.__init__` does
`doc if isinstance(doc, dict) else {}`), so the contract never enters. The only
two mentions of pydantic or `frameforge.model` in the whole subtree are prose
inside docstrings.

Compare with the SDK split, which needed four rewires, a port module, and left
`conform.py` behind. This one needs none of that.

## 3. What must NOT be renamed

Two bare `frameforge` tokens in the subtree are **rendered output**, not identity:

- `provenance.py` → `DEFAULT_TOOL = "frameforge"`
- `infrastructure/backends/html.py` → `<meta name="generator" content="frameforge (html backend)">`

Rewriting either changes every emitted artifact and silently breaks the b1
golden oracle. `extract_render.py` anchors its substitution to the dotted path
`frameforge.rendering` for exactly this reason, and
`verify_output_strings()` fails the extraction if they are ever touched.

## 4. The cost: 133 files, 330 occurrences

Mechanical — one dotted path, no symbol moves, no signature changes.

| location | files | occurrences |
|---|---|---|
| `tests/` | 85 | 196 |
| `src/frameforge/` | 36 | 114 |
| `tooling/` | 8 | 16 |
| `static/examples/` | 3 | 3 |
| `docs/` | 1 | 1 |
| **total** | **133** | **330** |

Plus 2 non-Python references (Markdown/config).

Unlike the SDK cut, this one costs consumers **nothing ergonomically**: an
example that renders does not gain an import line, because examples call
`frameforge.conform`, not the renderer directly. Only the 133 files that reach
*into* the engine change, and they change one token.

## 5. Ordered plan

Each step is independently green.

0. **Get the monorepo green first — BLOCKING.** `uv run pytest` on the current
   working tree is **10 failed, 3385 passed** (261s). All ten are fallout from
   the in-flight SDK split and the viewer removal, none are in `rendering/`:

   | failure | root cause |
   |---|---|
   | `test_codemod_v01.py` ×4 | `conform_mod` used at 4 sites, never imported — the SDK codemod dropped the binding |
   | `test_symbol_drift.py` | docs prose cites symbols that left with `sdk/` (`define_symbol`, `auto_layout`, `spring_layout`, …) |
   | `test_changelog_citations.py` | CHANGELOG cites `tests/test_viewer_schema_contract.py`, deleted by the viewer removal |
   | `test_mcp_live_discovery.py` | fixture builds a fake repo expecting `src/frameforge/sdk/__init__.py` |
   | `test_authoring_session_regressions.py` ×2 | real-metrics/overflow — host fonts ≠ the Docker font runtime; likely environmental |

   Extracting onto a red, uncommitted base makes the render cut unfalsifiable:
   `make check` cannot be the gate if `make check` is already failing. Fix these
   and **commit the SDK split** before step 1.

1. **Publish `frameforge-render`.** Nothing in the family is on a package index
   yet, so the monorepo resolves it by path (`[tool.uv.sources]`, dev-only — uv
   drops it when building the wheel).

2. **Codemod the 133 files.** `frameforge.rendering` → `frameforge_render`.
   The monorepo's `tooling/codemod.py` already does source rewriting of this
   shape. Apply the same anchor rule as §3: dotted path only, never the bare
   token.

3. **Add `frameforge-render` to the monorepo's dependencies** and delete
   `src/frameforge/rendering/`. Drop `pyphen` from the monorepo's own core
   dependencies — it moves with the engine that uses it.

4. **Keep `frameforge/__init__.py` honest.** It currently does
   `from frameforge import rendering as rendering` and exports it in `__all__`.
   Either re-export `frameforge_render` under the old name for one release, or
   remove it and take the breaking change deliberately. Silently dropping it
   breaks `import frameforge; frameforge.rendering`.

5. **Run `make check`.** 3395 tests are the gate.

6. **Re-point the docs generators.** `docs/capability-manifest.json` and the
   architecture pages describe `frameforge.rendering` as an in-tree bounded
   context; after the cut that is a sibling distribution.

## 6. Known gaps, honestly

- **`frameforge-fonts` is now wired in — for the ENGINE, not yet the SDK.**
  ✅ *Resolved 2026-08-01.* `infrastructure/font_closure.py` adapts a `.fp`
  closure into the engine's metrics provider, `Renderer(metrics_provider=…)`
  injects it, and the golden corpus renders through `tests/fonts/corpus.fp` in a
  cold store. Measured: the closure changes the pixels versus the estimate, and
  a warm store and a cold store agree byte-for-byte.

  The hazard flagged here was resolved rather than dodged, and the resolution is
  the opposite of what this note assumed:

  > The module has two responsibilities. Advance-width reading needs
  > `fontTools`; fontconfig resolution (`fc-match`) is **stdlib-only** and is
  > what powers the font-**substitution** warnings. If the whole module becomes
  > an optional extra, a missing extra silences the substitution guard as well
  > as measurement precision.

  `font_metrics.py` was **not** moved. It stays as the host-bound provider, and
  `font_closure.py` sits beside it as the pinned one. So the substitution guard
  keeps its stdlib-only home and never went missing. Under a closure the guard
  is deliberately suppressed — it asks what the *host* would draw, a question
  with no meaning once the bytes are pinned, and leaving it on would scream on
  every CI run.

  Two things remain open:

  1. **The SDK still cannot measure without the engine.** `frameforge-sdk`'s
     `[metrics]` extra is still inert. Its own CUTOVER §2 promise is unmet.
  2. **Strict mode only fires when a face is actually measured.** A fixture that
     never wraps or justifies text never invokes the provider, so it can name an
     unpinned family and still bless. The guarantee is real for every fixture
     that measures, and silent for the ones that do not.

- **This repository is shared, and another actor commits into it.** The scaffold
  was authored at 01:29–01:32 and committed by a *different* session at 01:33
  (`903735b "first commit"`), with `.gitignore` following at 01:37 to strip the
  `__pycache__/*.pyc` blobs that first commit had swept in. Nothing was lost —
  the repository had no prior content, and `git diff HEAD` is empty — but the
  same concurrency that applies to the monorepo applies here: **re-check `HEAD`
  before committing**, because work can be swept into someone else's commit.

- **The `.pyc` blobs are already public.** `origin/main` is at `903735b`, so the
  first commit — the one carrying `src/frameforge_render/**/__pycache__/*.pyc`,
  including a 179 KB `renderer.cpython-313.pyc` — is **pushed** to
  `github.com/pedroanisio/frameforge-render`. The `.gitignore` cleanup
  (`84f8218`) is local-only, one ahead. Removing them from the working tree does
  not remove them from history; a force-push or a history rewrite is required if
  that matters before the repo is made public.

- **`frameforge-render` has no console script.** `ff-render` stays in the
  monorepo with `cli.py` and `conform.py`, per the chosen boundary. A caller who
  installs only this package gets `Renderer` / `normalize_doc` / `get_backend`,
  not the `render_page_svgs` convenience surface. That is the deliberate price
  of leaving verification with the host.

- **The `svg` backend name is not registered.** `get_backend()` answers for
  `html` and `pdf-tex`; SVG is the direct `Renderer.render_page` path. Not a
  regression — it is upstream's shape — but it surprises anyone reading the
  backend registry as the full list of targets.

## 7. Verification already done

Run in this repository against the extracted tree:

```
extract_render.py            50 files, in sync with upstream
ruff check tooling tests     All checks passed
pytest                       18 passed
uv build                     frameforge_render-1.0.0  wheel + sdist
```

The two gates that matter:

- **Parity** — 12 fixture documents from `tests/fixtures/*.fg.yaml` rendered by
  BOTH engines in one interpreter: **byte-identical SVG**, every page.
- **Isolation** — with `frameforge` raising `ImportError` from a `sys.meta_path`
  hook, the engine imports (`Renderer`, `normalize_doc`, `get_backend`, `audit`,
  `legibility`, `overflow`, LaTeX `transpile`) and renders a page with text.
  Loaded `frameforge*` modules afterwards: `frameforge_render.*` only.
