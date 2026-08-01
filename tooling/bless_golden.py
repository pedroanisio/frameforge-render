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

WHAT A BLESSING RECORDS
-----------------------
Three things per fixture, not one:

``page-NN.svg``
    The SVG pages, as before.

``document.html``
    The same document through ``--to html``. HTML drives the same builder with
    ``HtmlPainter``, so in principle it cannot fall behind — but that is a claim
    about today's wiring, and it was false for the whole life of the standalone
    HTML transform, which drew 13 of the model's 34 object types and emitted the
    rest as placeholders. A format that ships is a format that is pinned.

``MANIFEST.json``
    The anti-drift ledger: the SHA-256 of the fixture, of every artifact
    recorded from it, and of the font closure it was measured through.

WHY THE MANIFEST, WHEN THE GOLDENS ARE ALREADY THE CHECK
--------------------------------------------------------
Byte comparison catches a renderer that moved. It cannot catch the three ways a
golden corpus rots from the *other* side:

* a golden edited by hand until the gate went quiet — the failure the gate was
  built to raise, deleted by editing the answer key;
* a fixture edited without a re-bless, which reads as a renderer regression and
  invites exactly that hand-edit;
* a re-bless recorded against a rebuilt font closure, where the pixels moved
  legitimately and no diff can say so.

Each of those now fails by name, at the fixture, with the command that fixes it.

USAGE
-----
Add a fixture to the corpus (copies the document in, then records SVG + HTML)::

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
sys.path.insert(0, str(HERE / "tooling"))


def render_pages(fixture: Path) -> list[str]:
    """The SVG pages a fixture solves to — through the corpus's ONE render path.

    Delegated to `tooling/corpus_render` so the recorder and the gate cannot
    drift apart. See that module for why that matters.
    """
    from corpus_render import render_pages as _render

    return _render(fixture)


def render_html(fixture: Path) -> str:
    """The HTML document a fixture solves to — same module, same reason."""
    from corpus_render import render_html as _render

    return _render(fixture)


#: The HTML document is one file for the whole document, not one per page: the
#: backend declares `one_file_per_page=False`, and a shell with head, hoisted
#: stylesheet and page navigation is a property of the document, not of a page.
HTML_ARTIFACT = "document.html"


def write_golden(fixture: Path) -> tuple[int, dict]:
    """Record ``fixture``'s pages and HTML under ``tests/golden/<stem>/``.

    Returns ``(page_count, manifest_entry)``. The directory is rebuilt from
    empty, so an artifact that a previous shape of this tool wrote — or a stray
    file someone dropped in — never survives a re-bless as phantom coverage.
    """
    import corpus_render as corpus

    stem = fixture.name.removesuffix(".fg.yaml")
    out = GOLDEN / stem
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    artifacts: dict[str, str] = {}
    pages = render_pages(fixture)
    for index, svg in enumerate(pages, start=1):
        name = f"page-{index:02d}.svg"
        (out / name).write_text(svg, encoding="utf-8")
        artifacts[name] = corpus.sha256(svg)

    document = render_html(fixture)
    (out / HTML_ARTIFACT).write_text(document, encoding="utf-8")
    artifacts[HTML_ARTIFACT] = corpus.sha256(document)

    entry = {
        "fixture_sha256": corpus.sha256(fixture.read_bytes()),
        # Recorded PER FIXTURE, not once for the corpus: `--rebless <stem>`
        # re-records one fixture, and a single corpus-wide field would then
        # claim the other fifteen had been measured through a closure they
        # never saw.
        "closure_sha256": corpus.closure_digest(),
        "pages": len(pages),
        "artifacts": artifacts,
    }
    return len(pages), entry


def write_manifest(entries: dict[str, dict], *, prune: bool = False) -> None:
    """Merge ``entries`` into the ledger and write it back canonically.

    Merging, because `--rebless <stem>` must not discard the fifteen fixtures it
    did not touch. `prune=True` (used by `--rebless-all`) rebuilds from scratch
    instead, which is what removes the entry of a fixture that has left the
    corpus.
    """
    import corpus_render as corpus

    manifest = {"schema": corpus.MANIFEST_SCHEMA, "note": corpus.MANIFEST_NOTE,
                "fixtures": {} if prune else dict(corpus.load_manifest().get(
                    "fixtures", {}))}
    manifest["fixtures"].update(entries)
    GOLDEN.mkdir(parents=True, exist_ok=True)
    corpus.MANIFEST.write_text(corpus.dumps_manifest(manifest), encoding="utf-8")


def _record(fixture: Path) -> int:
    """Bless one fixture and fold its entry into the ledger. Returns pages."""
    stem = fixture.name.removesuffix(".fg.yaml")
    pages, entry = write_golden(fixture)
    write_manifest({stem: entry})
    return pages


def add(source: Path) -> int:
    if not source.is_file():
        print(f"error: no such fixture: {source}", file=sys.stderr)
        return 2
    FIXTURES.mkdir(parents=True, exist_ok=True)
    target = FIXTURES / source.name
    shutil.copyfile(source, target)
    pages = _record(target)
    print(f"added {target.name} ({pages} page{'s' if pages != 1 else ''} + HTML)")
    return 0


def rebless(stem: str) -> int:
    fixture = FIXTURES / f"{stem}.fg.yaml"
    if not fixture.is_file():
        print(f"error: {stem} is not in the corpus", file=sys.stderr)
        return 2
    print(f"reblessed {stem} ({_record(fixture)} pages + HTML)")
    return 0


def rebless_all() -> int:
    """Re-record the whole corpus and REBUILD the ledger.

    The rebuild is the point: entries are collected as fixtures are rendered and
    written with `prune=True`, so a fixture deleted from `tests/fixtures/` loses
    its manifest entry here rather than lingering as a claim about a document
    that no longer exists.
    """
    entries: dict[str, dict] = {}
    for fixture in sorted(FIXTURES.glob("*.fg.yaml")):
        stem = fixture.name.removesuffix(".fg.yaml")
        pages, entries[stem] = write_golden(fixture)
        print(f"reblessed {stem} ({pages} pages + HTML)")
    write_manifest(entries, prune=True)
    print(f"manifest: {len(entries)} fixture(s) recorded")
    return 0


def status(reference: Path | None) -> int:
    covered = sorted(p.name.removesuffix(".fg.yaml")
                     for p in FIXTURES.glob("*.fg.yaml"))
    import corpus_render as corpus

    recorded = corpus.load_manifest().get("fixtures", {})
    print(f"golden corpus: {len(covered)} fixture(s)")
    for stem in covered:
        out = GOLDEN / stem
        pages = len(list(out.glob("page-*.svg"))) if out.is_dir() else 0
        html = "html" if (out / HTML_ARTIFACT).is_file() else "NO HTML"
        # `!!` means "not pinned": no pages, no HTML, or nothing in the ledger.
        # All three are the same condition from the gate's point of view —
        # this fixture is in the corpus without being locked.
        flag = "  " if (pages and html == "html" and stem in recorded) else "!!"
        ledger = "" if stem in recorded else ", NOT IN MANIFEST"
        print(f"  {flag} {stem} ({pages} page{'s' if pages != 1 else ''}, "
              f"{html}{ledger})")
    orphans = sorted(set(recorded) - set(covered))
    if orphans:
        print(f"\nmanifest entries with no fixture: {len(orphans)}")
        for stem in orphans:
            print(f"  !! {stem}")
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
                       help="copy a .fg.yaml in and record its SVG + HTML")
    group.add_argument("--rebless", metavar="STEM",
                       help="re-record one fixture after an INTENDED pixel change")
    group.add_argument("--rebless-all", action="store_true",
                       help="re-record every fixture and rebuild the manifest")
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
        return rebless_all()
    return status(args.reference)


if __name__ == "__main__":
    raise SystemExit(main())
