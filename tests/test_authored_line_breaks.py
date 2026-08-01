"""An authored line break is content. Losing it silently reflows the page.

THE DEFECT
----------
`vitreous.fg.yaml`'s contents page sets a table of contents as FOUR PARALLEL
COLUMNS — roman numerals, titles, subtitles, page numbers — each authored as one
text object whose seven entries are separated by line breaks, and each given a
`line_height` tuned so that one entry occupies one row of a shared grid::

    numerals   11px x 3.05 = 33.55      titles     15px x 2.24 = 33.60
    subtitles   9px x 3.73 = 33.57      pages      11px x 3.05 = 33.55

None of the four declared `white_space`, so the default `normal` collapsed every
authored break (which is conformant — it is what CSS does) and each column was
then word-wrapped INDEPENDENTLY, to a different line count each::

    numerals  -> 3 lines   "I II III" / "IV V VI" / "VII"
    titles    -> 2 lines   "The Lamp The Lens The Prism The Mirror The Screen" / ...
    subtitles -> 4 lines
    pages     -> 4 lines   "11 58" / "104 151" / "203 266" / "318"

The row structure was gone: numeral `I` no longer sat beside *The Lamp* beside
page 11, and the title and subtitle columns interleaved instead of pairing.

The engine was not wrong — it reported the loss on the structured channel
(`collapsed_line_breaks`, `renderer.render_text`), 11 times across this
document, for 57 discarded breaks. The fixture ignored the warning, and the
warning could not say WHERE: it carried the object id (`None`, these objects
have no `id`) but not the page, so "12 breaks collapsed" named nothing findable
in an eight-page document. That is why it survived a golden re-bless.

TWO DEFECTS, NOT ONE
--------------------
Declaring `white_space` alone does not fix it. The TOC's entries are separated
by DOUBLE breaks, and the row pitch is already carried by `line_height` — so
preserving them gives 13 segments where the box has room for 12.5 rows, with
the entries double-spaced onto alternate rows. Measured across all four
readings, only `pre-wrap` PLUS single breaks puts one entry on one row:

    as authored (normal)          3 / 2 / 4 / 4 lines   rows destroyed
    white_space: pre-wrap         13 segments           double-spaced, overflows
    white_space: pre-line         13 segments           identical
    pre-wrap + single break        7 / 7 / 7 / 7        correct

The other seven objects (plate captions, the colophon, the imprint, the
appendix list, two body paragraphs) keep their authored breaks as-is and need
only the declaration: a single break between two caption lines, and a blank
line between two body paragraphs, are both exactly what was written.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import corpus_render as _corpus

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer

FIXTURES = HERE / "tests" / "fixtures"
VITREOUS = FIXTURES / "vitreous.fg.yaml"

#: An object separating its entries by this many breaks or more is a COLUMN of a
#: row grid, not a paragraph with a break in it. Six is the fixture's own
#: seven-entry contents column; nothing else in the corpus comes near it.
COLUMN_BREAKS = 6


def _doc() -> dict:
    return yaml.safe_load(VITREOUS.read_text(encoding="utf-8"))


def _text_objects(page: dict) -> list[dict]:
    return [o for layer in page.get("layers", [])
            for o in layer.get("objects", [])
            if o.get("type") == "text" and isinstance(o.get("text"), str)]


def _contents_page(doc: dict) -> dict:
    """The page whose objects carry the row-grid columns — found, not indexed, so
    inserting a page ahead of it does not silently retarget these tests."""
    pages = [p for p in doc["pages"]
             if any(o["text"].count("\n") >= COLUMN_BREAKS for o in _text_objects(p))]
    assert len(pages) == 1, f"expected exactly one contents page, found {len(pages)}"
    return pages[0]


def _columns(page: dict) -> list[dict]:
    return [o for o in _text_objects(page) if o["text"].count("\n") >= COLUMN_BREAKS]


def _render(page: dict, doc: dict) -> tuple[str, Renderer]:
    normalized = normalize_doc(yaml.safe_load(VITREOUS.read_text(encoding="utf-8")))
    renderer = Renderer(normalized, str(HERE), metrics_provider=_corpus.metrics_provider())
    index = doc["pages"].index(page)
    return "".join(renderer.render_page(normalized["pages"][index])), renderer


def _blocks(svg: str) -> list[tuple[float, list[str], list[float]]]:
    """Every emitted `<text>` as (y, its lines, its per-line advances)."""
    out = []
    for y, body in re.findall(r'<text y="([-\d.]+)"[^>]*>(.*?)</text>', svg, re.DOTALL):
        lines = re.findall(r"<tspan[^>]*>(.*?)</tspan>", body, re.DOTALL)
        dys = [float(v) for v in re.findall(r'dy="([-\d.]+)"', body)]
        out.append((float(y), lines, dys))
    return out


def _block_for(svg: str, obj: dict):
    """The emitted block that begins with this object's first authored entry."""
    head = next(s for s in obj["text"].split("\n") if s.strip()).strip()
    for y, lines, dys in _blocks(svg):
        if lines and lines[0].strip()[:14] == head[:14]:
            return y, lines, dys
    raise AssertionError(f"no emitted <text> begins with {head[:30]!r}")


# --------------------------------------------------------------------------- #
# 1. the rule, corpus-wide                                                    #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("fixture", sorted(FIXTURES.glob("*.fg.yaml")),
                         ids=lambda p: p.name)
def test_no_fixture_in_the_corpus_loses_an_authored_line_break(fixture: Path) -> None:
    """`collapsed_line_breaks` is not a stated limit like `post_raster_only` — it
    is content leaving the page. A fixture that provokes it is either mis-authored
    or is pinning reflowed output as correct, and either way the golden it blesses
    is a lie about what the document says."""
    doc = normalize_doc(yaml.safe_load(fixture.read_text(encoding="utf-8")))
    renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    for page in doc.get("pages", []):
        if isinstance(page, dict):
            renderer.render_page(page)

    collapsed = [w for w in renderer.diagnostics.get("warnings", [])
                 if isinstance(w, dict) and w.get("kind") == "collapsed_line_breaks"]
    lost = sum(w.get("line_breaks", 0) for w in collapsed)
    assert collapsed == [], (
        f"{fixture.name}: {len(collapsed)} object(s) had {lost} authored line "
        f"break(s) collapsed into running text. Declare `white_space: pre-wrap` "
        f"on those styles, or remove the breaks if they were not meant. "
        f"Pages: {sorted({w.get('page') for w in collapsed})}")


# --------------------------------------------------------------------------- #
# 2. the contents page: one entry, one row, four columns in step              #
# --------------------------------------------------------------------------- #
def test_every_contents_column_sets_one_entry_to_one_row() -> None:
    doc = _doc()
    page = _contents_page(doc)
    svg, _ = _render(page, doc)
    columns = _columns(page)
    assert len(columns) == 4, f"expected four contents columns, found {len(columns)}"

    for obj in columns:
        entries = [s for s in obj["text"].split("\n") if s.strip()]
        _, lines, _ = _block_for(svg, obj)
        assert len(lines) == len(entries), (
            f"column starting {entries[0]!r}: {len(entries)} authored entries set "
            f"as {len(lines)} line(s) — {lines[:3]}")


def test_the_contents_columns_advance_on_one_row_grid() -> None:
    """The columns do not share a first baseline (a subtitle sits below its title
    inside the same row band) — they share a PITCH. That is what keeps row n of
    the numerals beside row n of the titles beside row n of the page numbers all
    the way down the page."""
    doc = _doc()
    page = _contents_page(doc)
    svg, _ = _render(page, doc)

    pitches, rows = {}, {}
    for obj in _columns(page):
        head = next(s for s in obj["text"].split("\n") if s.strip())[:20]
        _, lines, dys = _block_for(svg, obj)
        assert dys, f"column {head!r} set as a single line — it has no row grid"
        assert len(set(dys)) == 1, f"column {head!r} has an irregular pitch: {set(dys)}"
        pitches[head], rows[head] = dys[0], len(lines)

    assert len(set(rows.values())) == 1, (
        f"the columns emit different row counts, so row n of one is not row n of "
        f"another: {rows}")
    spread = max(pitches.values()) - min(pitches.values())
    assert spread <= 0.1, (
        f"the columns advance at different pitches and drift apart down the page "
        f"(spread {spread:.3f} units per row, {spread * max(rows.values()):.2f} "
        f"units by the last row): {pitches}")


@pytest.mark.parametrize("index", [2, 3, 4, 7])
def test_a_two_line_block_is_still_two_lines(index: int) -> None:
    """The captions, colophon, imprint and appendix list are ordinary two-line
    blocks — the break between them is the whole point, and the fix for the
    columns must not have been a fix for the columns only."""
    doc = _doc()
    page = doc["pages"][index]
    svg, _ = _render(page, doc)
    two_liners = [o for o in _text_objects(page)
                  if 0 < o["text"].count("\n") < COLUMN_BREAKS]
    assert two_liners, f"page {index} has no short authored-break block to check"
    for obj in two_liners:
        entries = [s for s in obj["text"].split("\n") if s.strip()]
        _, lines, _ = _block_for(svg, obj)
        assert len(lines) >= len(entries), (
            f"{entries[0][:40]!r}: {len(entries)} authored line(s) set as "
            f"{len(lines)} — the break was dropped")


# --------------------------------------------------------------------------- #
# 3. the diagnostic that should have caught this                              #
# --------------------------------------------------------------------------- #
def test_a_collapsed_break_warning_names_the_page_it_happened_on() -> None:
    """This defect survived a golden re-bless because the warning named nothing
    findable: the objects carry no `id`, so `object` was None, and there was no
    page. A warning you cannot locate is a warning you cannot act on."""
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "collapse probe",
        "pages": [
            {"mode": "page", "id": "first", "canvas": {"size": [200, 100], "units": "px"},
             "layers": [{"id": "l", "z": 0, "objects": []}]},
            {"mode": "page", "id": "second", "canvas": {"size": [200, 100], "units": "px"},
             "layers": [{"id": "l", "z": 0, "objects": [
                 {"type": "text", "id": "ledger", "box": [10, 10, 180, 80],
                  "text": "one\ntwo\nthree"}]}]},
        ]})
    renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    for page in doc["pages"]:
        renderer.render_page(page)

    warned = [w for w in renderer.diagnostics["warnings"]
              if w.get("kind") == "collapsed_line_breaks"]
    assert len(warned) == 1, warned
    assert warned[0].get("page") == "second", (
        f"the warning does not say which page lost the breaks: {warned[0]}")
    assert warned[0].get("object") == "ledger"
    assert warned[0].get("line_breaks") == 2
