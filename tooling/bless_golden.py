#!/usr/bin/env python3
"""bless_golden.py — grow and refresh the self-contained golden corpus.

WHY THIS EXISTS
---------------
Until 2026-08-01 the engine's pixel-level regression floor was
``tests/test_render_parity.py``: render a monorepo fixture with both this engine
and ``frameforge.rendering``, assert the SVG bytes match. That gate depended on
a sibling checkout of the monorepo, and it *skipped itself* when the import
failed — so a green suite proved nothing about pixels. It also silently capped
itself at the first 12 of 53 fixtures.

The replacement is self-contained: fixtures and their expected SVG both live in
this repository, so the floor holds with no sibling checkout and nothing to
skip. This tool is the only writer of ``tests/golden/``.

USAGE
-----
Add a fixture to the corpus (copies the document in, then records its SVG)::

    python tooling/bless_golden.py --add ../frameforge/tests/fixtures/table-rows.fg.yaml

Re-record fixtures already in the corpus, after an INTENDED pixel change::

    python tooling/bless_golden.py --rebless table-rows
    python tooling/bless_golden.py --rebless-all

List what is covered, and what the reference corpus still has that we do not::

    python tooling/bless_golden.py --status [--reference ../frameforge/tests/fixtures]

A re-bless rewrites the regression floor, so it is deliberately a separate,
explicit command: `make test` never refreshes a golden for you.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
FIXTURES = HERE / "tests" / "fixtures"
GOLDEN = HERE / "tests" / "golden"

sys.path.insert(0, str(HERE / "src"))


def render_pages(fixture: Path) -> list[str]:
    """The SVG pages a fixture solves to, through the public front door."""
    import yaml

    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    doc = normalize_doc(yaml.safe_load(fixture.read_text(encoding="utf-8")))
    renderer = Renderer(doc, str(HERE))
    pages: list[str] = []
    for page in doc.get("pages", []):
        if isinstance(page, dict):
            pages.extend(renderer.render_page(page))
    return pages


def write_golden(fixture: Path) -> int:
    """Record ``fixture``'s pages under ``tests/golden/<stem>/``. Returns pages."""
    stem = fixture.name.removesuffix(".fg.yaml")
    out = GOLDEN / stem
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    pages = render_pages(fixture)
    for index, svg in enumerate(pages, start=1):
        (out / f"page-{index:02d}.svg").write_text(svg, encoding="utf-8")
    return len(pages)


def add(source: Path) -> int:
    if not source.is_file():
        print(f"error: no such fixture: {source}", file=sys.stderr)
        return 2
    FIXTURES.mkdir(parents=True, exist_ok=True)
    target = FIXTURES / source.name
    shutil.copyfile(source, target)
    pages = write_golden(target)
    print(f"added {target.name} ({pages} page{'s' if pages != 1 else ''})")
    return 0


def rebless(stem: str) -> int:
    fixture = FIXTURES / f"{stem}.fg.yaml"
    if not fixture.is_file():
        print(f"error: {stem} is not in the corpus", file=sys.stderr)
        return 2
    print(f"reblessed {stem} ({write_golden(fixture)} pages)")
    return 0


def status(reference: Path | None) -> int:
    covered = sorted(p.name.removesuffix(".fg.yaml")
                     for p in FIXTURES.glob("*.fg.yaml"))
    print(f"golden corpus: {len(covered)} fixture(s)")
    for stem in covered:
        pages = len(list((GOLDEN / stem).glob("*.svg"))) if (GOLDEN / stem).is_dir() else 0
        flag = "  " if pages else "!!"
        print(f"  {flag} {stem} ({pages} page{'s' if pages != 1 else ''})")
    if reference and reference.is_dir():
        available = sorted(p.name.removesuffix(".fg.yaml")
                           for p in reference.glob("*.fg.yaml"))
        missing = [s for s in available if s not in set(covered)]
        print(f"\nreference corpus at {reference}: {len(available)} fixture(s)")
        print(f"not yet covered here: {len(missing)}")
        for stem in missing:
            print(f"     {stem}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--add", type=Path, metavar="FIXTURE",
                       help="copy a .fg.yaml into the corpus and record its SVG")
    group.add_argument("--rebless", metavar="STEM",
                       help="re-record one fixture after an INTENDED pixel change")
    group.add_argument("--rebless-all", action="store_true",
                       help="re-record every fixture in the corpus")
    group.add_argument("--status", action="store_true",
                       help="what is covered, and what the reference still has")
    parser.add_argument("--reference", type=Path,
                        default=HERE.parent / "frameforge" / "tests" / "fixtures",
                        help="a fixture corpus to compare coverage against")
    args = parser.parse_args(argv)

    if args.add:
        return add(args.add)
    if args.rebless:
        return rebless(args.rebless)
    if args.rebless_all:
        for fixture in sorted(FIXTURES.glob("*.fg.yaml")):
            rebless(fixture.name.removesuffix(".fg.yaml"))
        return 0
    return status(args.reference)


if __name__ == "__main__":
    raise SystemExit(main())
