"""Figures set flush right — and the corpus proves the column contract exists.

THE GAP
-------
`TableRenderer.draw` reads `columns[i].align` and overrides the cell style with
it. Nothing in the golden corpus exercised that: `table-zebra-header.fg.yaml`
declared `columns: [150, 84, 90]` — bare widths — so every column, including a
column of decimal figures, set flush left. The capability was implemented,
documented nowhere, unpinned by any golden, and free to rot.

It is also a craft defect in the specimen itself. A column of figures is read by
comparing magnitudes down the column, which requires the units to line up; set
flush left, `131.86` and `1.2` put their units three characters apart. Every
typographic authority on tabular matter says the same thing, and the corpus's
most-copied table said the opposite.

So this is one change with two duties, exactly as STANDARD.md §"A fixture has
two duties" describes: the gauge gains a pinned path, and the specimen stops
teaching the wrong thing.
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

FIXTURE = HERE / "tests" / "fixtures" / "table-zebra-header.fg.yaml"
DOC = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))

#: Every table object the fixture declares, by id.
TABLES = {o["id"]: o for lay in DOC["pages"][0]["layers"] for o in lay["objects"]
          if o.get("type") == "table"}


@pytest.fixture(scope="module")
def corpus_svg() -> str:
    return "".join(_corpus.render_pages(FIXTURE))


def _cells(svg: str) -> list[tuple[float, str, str]]:
    """(x, anchor, text) for every `<text x=…>` — the table cell form."""
    out = []
    for m in re.finditer(
            r'<text x="([\d.]+)"[^>]*text-anchor="([a-z]+)"[^>]*>([^<]*)</text>', svg):
        out.append((float(m.group(1)), m.group(2), m.group(3)))
    return out


def _render(table: dict) -> str:
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "table", "lang": "en",
        "pages": [{
            "mode": "page", "id": "p1",
            "canvas": {"size": [400, 200], "units": "px"},
            "rendering": {"coordinate_mode": "absolute"},
            "layers": [{"id": "main", "z": 0, "objects": [table]}],
        }],
    })
    renderer = Renderer(doc, str(HERE))
    return "".join(s for page in doc["pages"] for s in renderer.render_page(page))


# --------------------------------------------------------------------------- #
#  1 · the corpus declares an aligned column at all                            #
# --------------------------------------------------------------------------- #
def test_the_fixture_declares_a_per_column_alignment() -> None:
    """The coverage gap, asserted on the fixture: bare widths reach no align
    code at all, so a regression in `columns[i].align` was undetectable."""
    for tid, table in TABLES.items():
        aligned = [c for c in table["columns"]
                   if isinstance(c, dict) and c.get("align")]
        assert aligned, (
            f"{tid} declares `columns: {table['columns']}` — bare widths never "
            f"reach the per-column alignment path")


def test_both_panels_align_identically() -> None:
    """The pair is the assertion (B7): chrome on vs chrome off. If only one
    panel aligned its figures, the diff would read as an alignment bug."""
    specs = [[(c.get("width"), c.get("align")) if isinstance(c, dict) else (c, None)
              for c in t["columns"]] for t in TABLES.values()]
    assert len(set(map(tuple, specs))) == 1, (
        f"the two panels declare different columns: {specs}")


# --------------------------------------------------------------------------- #
#  2 · it reaches the render                                                   #
# --------------------------------------------------------------------------- #
def test_the_figure_column_sets_flush_right(corpus_svg) -> None:
    """THE REGRESSION. Every value in the figures column is `end`-anchored."""
    figures = [c for c in _cells(corpus_svg)
               if re.fullmatch(r"\d+\.\d+", c[2])]
    assert len(figures) == 6, (
        f"expected 3 figures in each of the two panels, found {figures}")
    assert all(anchor == "end" for _, anchor, _ in figures), (
        f"a figure did not set flush right: {figures}")


def test_the_figures_share_one_right_edge_per_panel(corpus_svg) -> None:
    """Flush right is only useful if the edge is common: that is what puts the
    decimal points in a line."""
    edges = sorted({x for x, anchor, t in _cells(corpus_svg)
                    if anchor == "end" and re.fullmatch(r"\d+\.\d+", t)})
    assert len(edges) == 2, f"expected one right edge per panel, got {edges}"


def test_the_figure_header_sits_over_its_own_column(corpus_svg) -> None:
    """A right-set column with a left-set heading reads as a mistake. The align
    override applies to the header cell too — the same code path, and the reason
    it is asserted separately is that header and cell styles are built apart."""
    header = DOC["pages"][0]["layers"][0]["objects"]
    label = next(o for o in header if o.get("type") == "table")["header"][-1]
    heads = [c for c in _cells(corpus_svg) if c[2] == label]
    assert len(heads) == 2, f"expected the {label!r} heading in both panels"
    assert all(anchor == "end" for _, anchor, _ in heads), (
        f"the figures heading did not follow its column: {heads}")
    right_edges = {x for x, anchor, t in _cells(corpus_svg)
                   if anchor == "end" and re.fullmatch(r"\d+\.\d+", t)}
    assert {x for x, _, _ in heads} == right_edges, (
        "the heading's right edge is not the column's right edge")


def test_the_text_column_is_untouched(corpus_svg) -> None:
    """Only the declared column moves. Prose stays flush left."""
    faces = [c for c in _cells(corpus_svg) if c[2].startswith("DejaVu")]
    assert faces, "the face column is missing"
    assert all(anchor == "start" for _, anchor, _ in faces), (
        f"an undeclared column changed alignment: {faces}")


# --------------------------------------------------------------------------- #
#  3 · the contract, unit-level                                                #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("align,anchor", [
    ("left", "start"), ("center", "middle"), ("right", "end"),
])
def test_each_column_alignment_reaches_the_anchor(align, anchor) -> None:
    svg = _render({
        "type": "table", "id": "t", "box": [10, 10, 300, 60],
        "columns": [{"width": 150}, {"width": 150, "align": align}],
        "row_height": 20, "header_height": 20,
        "header": ["left", "aligned"], "rows": [["a", "b"]],
    })
    aligned = [c for c in _cells(svg) if c[2] in ("aligned", "b")]
    assert aligned and all(a == anchor for _, a, _ in aligned), (
        f"align={align!r} did not resolve to anchor={anchor!r}: {aligned}")


def test_a_bare_width_column_still_sets_flush_left() -> None:
    """The default is unchanged: this is an opt-in, not a new default."""
    svg = _render({
        "type": "table", "id": "t", "box": [10, 10, 300, 60],
        "columns": [150, 150], "row_height": 20, "header_height": 20,
        "header": ["one", "two"], "rows": [["a", "b"]],
    })
    assert all(a == "start" for _, a, _ in _cells(svg)), _cells(svg)
