#!/usr/bin/env python3
"""extract_render.py — re-derive `frameforge_render` from the monorepo, reproducibly.

WHY A SCRIPT AND NOT A ONE-TIME COPY
------------------------------------
Same discipline `frameforge-api` uses for its vendored `model.py` and
`frameforge-sdk` uses for `extract_sdk.py`: the monorepo is worked continuously
(often by several sessions at once), so a hand-copied package would be stale
within days and every re-sync would be a merge. The extraction is instead a
*function of upstream* — this script is the only thing that writes
`src/frameforge_render/`, `tests/test_extraction_fidelity.py` asserts the result
still matches upstream, and re-syncing is one command.

WHAT MOVES
----------
Everything under `src/frameforge/rendering/` — all 49 modules, verbatim.

This is the cleanest seam in the FrameForge family, and it is worth stating why
precisely: **`rendering/` has zero outbound `frameforge` imports.** Measured on
the monorepo at extraction time, every absolute import inside the subtree points
back into `frameforge.rendering.*` itself. It does not import `frameforge.model`,
`frameforge_sdk`, `frameforge_api`, or pydantic — the renderer consumes a plain
`dict` (`Renderer.__init__` does `doc if isinstance(doc, dict) else {}`) and the
two mentions of pydantic/model in the subtree are prose inside docstrings.

Consequence: there is exactly ONE rewire, and it is the package identity.
No port modules, no dependency inversion, no behaviour change.

THE ONE REWIRE — AND THE STRINGS THAT MUST SURVIVE IT
-----------------------------------------------------
`frameforge.rendering` -> `frameforge_render`, in imports and in docstring
cross-references alike (the dotted path is unambiguous — it cannot collide).

What this script deliberately does NOT rewrite is the bare token `frameforge`
where it is *output*, not identity:

  * `provenance.py`  `DEFAULT_TOOL = "frameforge"`
  * `backends/html.py`  `<meta name="generator" content="frameforge (html backend)">`

Those strings land in rendered artifacts. Rewriting them would change emitted
SVG/HTML and therefore every golden hash in the b1 oracle — a silent fixture
break dressed up as a rename. The substitution below is anchored to the dotted
path `frameforge.rendering` for exactly this reason; a bare-token rewrite would
be wrong.

FONT METRICS
------------
`infrastructure/font_metrics.py` is copied verbatim like everything else, so the
extracted package never degrades. It is *also* derived into
`frameforge_fonts.metrics` so `frameforge-sdk` can measure without depending on
the engine (see CUTOVER.md §5). Both copies derive from the one upstream file
and are gated by fidelity checks — the same vendoring pattern `frameforge-api`
already uses for `model.py`.

Usage:
    python tooling/extract_render.py [--repo PATH] [--check]

`--check` writes nothing and exits non-zero if the committed tree differs from
what a fresh extraction would produce; that is the gate the fidelity test and
`make extract-check` run.
"""
from __future__ import annotations

import argparse
import difflib
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
DEST = HERE / "src" / "frameforge_render"
DEFAULT_REPO = Path(
    os.environ.get("FRAMEFORGE_REPO", HERE.parent / "frameforge"))

#: Upstream subtree that becomes this package.
SRC_REL = Path("src") / "frameforge" / "rendering"

#: Nothing stays behind. `rendering/` is a leaf; the whole subtree moves.
EXCLUDE: set[str] = set()

#: The single identity rewire. Ordered longest-first so the dotted path is
#: consumed before any shorter prefix could match it.
REWIRES: list[tuple[str, str]] = [
    ("frameforge.rendering", "frameforge_render"),
]

#: Bare-token strings that are OUTPUT, not identity. Asserted unchanged after
#: rewiring — a regression here silently rewrites every rendered artifact.
OUTPUT_STRINGS: list[tuple[str, str]] = [
    ("provenance.py", 'DEFAULT_TOOL = "frameforge"'),
    ("infrastructure/backends/html.py",
     '<meta name="generator" content="frameforge (html backend)">'),
]


def rewire(text: str) -> str:
    """Apply the package-identity rewire to one module's source."""
    for old, new in REWIRES:
        text = text.replace(old, new)
    return text


def iter_sources(src_root: Path):
    """Yield ``(relative_path, source_text)`` for every module that moves."""
    for path in sorted(src_root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(src_root)
        if rel.name in EXCLUDE:
            continue
        yield rel, path.read_text(encoding="utf-8")


def build(src_root: Path) -> dict[Path, str]:
    """Return the full extracted tree as ``{relative_path: text}``."""
    out: dict[Path, str] = {}
    for rel, text in iter_sources(src_root):
        out[rel] = rewire(text)
    # `py.typed` — the package is typed upstream and must stay typed here.
    out[Path("py.typed")] = ""
    return out


def verify_output_strings(tree: dict[Path, str]) -> list[str]:
    """Assert the rendered-output strings survived the rewire untouched."""
    problems: list[str] = []
    for rel_name, needle in OUTPUT_STRINGS:
        rel = Path(rel_name)
        if rel not in tree:
            problems.append(f"{rel_name}: expected module missing from extraction")
        elif needle not in tree[rel]:
            problems.append(
                f"{rel_name}: output string was rewritten by the rename "
                f"(expected to find {needle!r}). This would change every "
                f"rendered artifact and break the b1 golden oracle.")
    return problems


def write(tree: dict[Path, str]) -> None:
    """Replace ``src/frameforge_render/`` with a freshly extracted tree."""
    if DEST.exists():
        shutil.rmtree(DEST)
    for rel, text in tree.items():
        target = DEST / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def check(tree: dict[Path, str]) -> int:
    """Diff the committed tree against a fresh extraction. Non-zero on drift."""
    drift = 0
    committed: set[Path] = set()
    if DEST.exists():
        for path in DEST.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                committed.add(path.relative_to(DEST))

    for rel in sorted(set(tree) | committed):
        want = tree.get(rel)
        have = None
        if rel in committed:
            have = (DEST / rel).read_text(encoding="utf-8")
        if want == have:
            continue
        drift += 1
        if want is None:
            print(f"EXTRA (not produced by extraction): {rel}")
        elif have is None:
            print(f"MISSING (extraction would add): {rel}")
        else:
            print(f"DRIFT: {rel}")
            diff = difflib.unified_diff(
                have.splitlines(), want.splitlines(),
                fromfile=f"committed/{rel}", tofile=f"extracted/{rel}",
                lineterm="", n=1)
            for line in list(diff)[:20]:
                print(f"  {line}")
    return drift


def main(argv: list[str] | None = None) -> int:
    """Extract (or check) the renderer package. Returns a process exit code."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", type=Path, default=DEFAULT_REPO,
                    help="path to the frameforge monorepo checkout")
    ap.add_argument("--check", action="store_true",
                    help="write nothing; exit non-zero if the tree drifted")
    args = ap.parse_args(argv)

    src_root = args.repo / SRC_REL
    if not src_root.is_dir():
        # THE CUTOVER COMPLETED. The monorepo deleted `src/frameforge/rendering`
        # on 2026-08-01, so there is no upstream left to be a function of:
        # `src/frameforge_render/` stopped being derived and became the source of
        # truth. That is the intended end state, not a broken checkout, so
        # `--check` reports it and passes rather than failing `make check`.
        # A write run still errors — you cannot extract from nothing.
        if args.check:
            print(f"upstream removed ({src_root} does not exist) — the cutover "
                  f"is complete and src/frameforge_render is now authoritative; "
                  f"nothing to re-derive")
            return 0
        print(f"error: no rendering subtree at {src_root} — the cutover is "
              f"complete; this tree is the source of truth and must be edited "
              f"directly, not re-extracted", file=sys.stderr)
        return 2

    tree = build(src_root)

    problems = verify_output_strings(tree)
    if problems:
        for p in problems:
            print(f"error: {p}", file=sys.stderr)
        return 3

    if args.check:
        drift = check(tree)
        if drift:
            print(f"\n{drift} file(s) drifted from upstream "
                  f"({src_root}). Run: make extract", file=sys.stderr)
            return 1
        print(f"in sync with {src_root} — {len(tree)} files")
        return 0

    write(tree)
    print(f"extracted {len(tree)} files from {src_root} -> {DEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
