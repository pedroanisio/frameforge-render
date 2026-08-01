#!/usr/bin/env python3
"""Build `tests/fonts/corpus.fp` — the font closure the golden corpus renders with.

This is the ONLY thing that consults host fonts, and it is run by a human, never
by the test suite. It resolves each face once, copies the exact bytes into a
content-addressed store, and writes them into a portable `.fp` closure. From
that moment the corpus measures from the closure and the host is irrelevant.

Re-running this is a pixel-moving act: if a face resolves to different bytes
than last time (a system font upgrade), every golden changes. That is why it is
a separate command with its own diff, and why the closure is committed.

    python tooling/build_closure.py            # rebuild from FACES below
    python tooling/build_closure.py --verify   # check the committed closure only
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
CLOSURE = HERE / "tests" / "fonts" / "corpus.fp"

#: The corpus's three duties (STANDARD.md B7) — text, label, data — plus the
#: bold cuts the fixtures actually set. A face not listed here cannot be used by
#: a fixture: `corpus_render` renders strict, so an unlisted family fails loudly
#: rather than measuring by estimate.
FACES: list[tuple[str, int]] = [
    ("DejaVu Serif", 400),
    ("DejaVu Serif", 700),
    ("DejaVu Sans", 400),
    ("DejaVu Sans", 700),
    ("DejaVu Sans Mono", 400),
]


def build() -> int:
    from frameforge_fonts import (
        FontCatalog,
        FontQuery,
        FontStore,
        default_store_root,
        export_closure,
    )
    from frameforge_fonts.providers import HostFontProvider

    catalog = FontCatalog(FontStore(default_store_root()), [HostFontProvider()])
    handles = []
    for family, weight in FACES:
        handles.append(catalog.ensure(FontQuery(family=family, weight=weight)))
    CLOSURE.parent.mkdir(parents=True, exist_ok=True)
    export_closure(handles, CLOSURE, generated_from="frameforge-render golden corpus")
    size_kb = CLOSURE.stat().st_size / 1024
    print(f"wrote {CLOSURE.relative_to(HERE)} — {size_kb:.0f} KB, {len(handles)} faces")
    for handle in handles:
        print(f"  {handle.family:18s} {handle.weight}  {handle.sha256[:16]}…")
    return 0


def verify() -> int:
    """Import the committed closure into a throwaway store and list what it pins."""
    import tempfile

    from frameforge_fonts import FontStore, import_closure

    if not CLOSURE.is_file():
        print(f"error: {CLOSURE} does not exist — run without --verify", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        handles = import_closure(CLOSURE, FontStore(Path(tmp) / "store"))
    print(f"{CLOSURE.relative_to(HERE)} pins {len(handles)} face(s):")
    for handle in sorted(handles, key=lambda h: (h.family.casefold(), h.weight)):
        print(f"  {handle.family:18s} {handle.weight}  {handle.sha256[:16]}…")
    missing = [f"{f} {w}" for f, w in FACES
               if not any(h.family == f and h.weight == w for h in handles)]
    if missing:
        print(f"\nMISSING from the closure: {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true",
                        help="check the committed closure instead of rebuilding it")
    args = parser.parse_args(argv)
    return verify() if args.verify else build()


if __name__ == "__main__":
    raise SystemExit(main())
