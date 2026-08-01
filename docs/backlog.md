# Backlog

Work known to be outstanding, with enough context to pick up cold. Items are
removed when done, not ticked — git history is the record of what was finished.

Opened 2026-08-01 alongside the 1.1.0 legibility corrections.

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

Nothing to do in this repository.

## 2. Rebuild the golden corpus

**Repo:** this one · **Severity:** medium

The corpus is being rebuilt deliberately, one fixture at a time, so that every
pinned page has been looked at rather than mass-generated.

```bash
make golden-status     # covered vs. not yet covered
make golden-add FIXTURE=../frameforge/tests/fixtures/<name>.fg.yaml
```

Seeded with 7 of the 53 reference fixtures (8 pages), chosen to span text/spans,
tables, UML, connectors, accessibility semantics, canon typography and flow
layout: `text-spans`, `table-rows`, `uml-class`, `connectors`, `accessibility`,
`canon-typography`, `flow-keep-together`.

`test_render_golden.py::test_corpus_coverage_is_reported` prints the size on
every run, so partial coverage stays visible. Note the reference corpus lives in
a repo that is mid-refactor; copy fixtures in rather than depending on it.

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
