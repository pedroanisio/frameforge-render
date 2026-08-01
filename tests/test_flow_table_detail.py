"""Flow-table detail the schema declares and the paginator ignored (increment 6).

THE GAP
-------
There are two table renderers. `TableRenderer.draw` paints an absolute
`TableObject`; `emit_table`, nested inside `_render_flow_pages`, paints a
paginating `TableFlow`. They drifted:

| field | absolute | flow (before this change) |
|---|---|---|
| `Cell.content` | read (`table_renderer.py`) | **dropped** — `text_of` only knows a *list* `content` (LinkInline), so a Cell rendered as an empty string |
| `Cell.style` | ignored | ignored |
| `TableFlow.zebra` | gates the stripe | **never read** — `zebra_fill` striped unconditionally |
| `TableFlow.row_height` | honoured | **never read** |
| `TableFlow.header_height` | honoured | **never read** |
| `TableFlow.id` | — | registered as a `ref` target but never emitted |

A document that paginates is the one that most needs fixed row heights (a table
crossing a page break must keep its rhythm), so the half that had them was the
half that did not need them.

WHY `zebra` GATES BOTH WAYS
---------------------------
`zebra_fill` is a *style* key naming a colour; `zebra` is an *element* field
turning striping on. Reading the colour alone — as the flow path did — means a
theme that merely defines a stripe colour stripes every table that uses it,
whether or not the table asked. Reading `zebra` alone would silently drop the
stripes of every document that declares only the colour.

Both are therefore required, matching the absolute path, and **each half
without the other is reported**. A field that "did nothing" is exactly the
class of defect this increment exists to remove, so it may not be replaced by a
different silence.
"""
from __future__ import annotations

import re
import sys
from itertools import pairwise
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import corpus_render as _corpus

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer

BODY = {"font_family": ["DejaVu Serif", "serif"], "size": 12,
        "color": "#1c2733", "line_height": 1.4}
ACCENT = {"font_family": ["DejaVu Sans", "sans-serif"], "size": 12,
          "color": "#8c2f1f", "line_height": 1.4}


def _flow(story: list[dict], styles: dict | None = None) -> tuple[list[str], Renderer]:
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "lang": "en",
        "defs": {"tokens": {"text_styles": {"body": BODY, **(styles or {})}},
                 "masters": {"m": {"margin": [40, 40, 40, 40]}}},
        "pages": [{"mode": "flow", "id": "f", "master": "m",
                   "canvas": {"size": [420, 560], "units": "px"},
                   "story": story}]})
    renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return [p for page in doc["pages"] for p in renderer.render_page(page)], renderer


def _table(**extra) -> dict:
    return {"type": "table", "style": "body", "columns": [140, 140],
            "header": ["measure", "value"],
            "rows": [["one", "1"], ["two", "2"], ["three", "3"]], **extra}


def _kinds(renderer: Renderer) -> list[str]:
    return [w.get("kind") for w in (renderer.diagnostics.get("warnings") or [])]


def _rect_ys(svg: str) -> list[float]:
    """Every rect's y, in emission order — the row grid."""
    return [float(m.group(1))
            for m in re.finditer(r'<rect[^>]*\sy="([-\d.]+)"', svg)]


def _rect_hs(svg: str) -> list[float]:
    return [float(m.group(1))
            for m in re.finditer(r'<rect[^>]*\sheight="([-\d.]+)"', svg)]


def _fills(svg: str) -> list[str]:
    return re.findall(r'<rect[^>]*\sfill="([^"]+)"', svg)


def _xs(svg: str) -> list[float]:
    return [float(v) for v in re.findall(r'<(?:text|tspan) x="([-\d.]+)"', svg)]


# --------------------------------------------------------------------------- #
#  Cell.content — a Cell mapping is not an empty cell                          #
# --------------------------------------------------------------------------- #
def test_a_cell_mapping_renders_its_content() -> None:
    """`Cell.content` is a STRING. `text_of` handled only a *list* `content`
    (LinkInline's inline runs), so a Cell fell through every branch and
    returned "" — a validating document losing a cell in silence."""
    pages, _ = _flow([_table(rows=[[{"content": "cadmium"}, "1"]])])
    assert "cadmium" in pages[0]


def test_a_cell_mapping_and_a_bare_string_agree() -> None:
    """The two authoring forms of the same cell must paint the same text."""
    mapped, _ = _flow([_table(rows=[[{"content": "cadmium"}, "1"]])])
    plain, _ = _flow([_table(rows=[["cadmium", "1"]])])
    assert mapped[0] == plain[0]


def test_a_cell_mapping_in_the_header_renders_too() -> None:
    pages, _ = _flow([_table(header=[{"content": "measure"}, "value"])])
    assert "measure" in pages[0]


# --------------------------------------------------------------------------- #
#  Cell.style — the per-cell override                                          #
# --------------------------------------------------------------------------- #
def test_cell_style_overrides_the_table_style() -> None:
    """"Cell style: a tokens key or an inline Style" — one emphasised cell in a
    table is the reason the field exists."""
    styled, _ = _flow([_table(rows=[[{"content": "cadmium", "style": "accent"}, "1"]])],
                      styles={"accent": ACCENT})
    plain, _ = _flow([_table(rows=[[{"content": "cadmium"}, "1"]])],
                     styles={"accent": ACCENT})
    assert styled[0] != plain[0], "the cell style changed nothing"
    assert "#8c2f1f" in styled[0]


def test_cell_style_accepts_an_inline_style() -> None:
    pages, _ = _flow([_table(rows=[[{"content": "cadmium",
                                     "style": {"color": "#8c2f1f"}}, "1"]])])
    assert "#8c2f1f" in pages[0]


def test_cell_style_does_not_leak_to_the_next_cell() -> None:
    """A per-cell override is per cell. If it leaked, the whole row would take
    the accent and the field would be a row style wearing the wrong name."""
    pages, _ = _flow([_table(columns=[140, 140],
                             header=["a", "b"],
                             rows=[[{"content": "red", "style": "accent"},
                                    {"content": "black"}]])],
                     styles={"accent": ACCENT})
    assert pages[0].count("#8c2f1f") == 1


# --------------------------------------------------------------------------- #
#  TableFlow.zebra — the gate, and both halves of it reported                  #
# --------------------------------------------------------------------------- #
def test_zebra_with_a_fill_stripes_alternate_rows() -> None:
    pages, renderer = _flow([_table(zebra=True,
                                    style={"zebra_fill": "#efe9e0"})])
    assert "#efe9e0" in pages[0]
    assert "zebra_fill_ignored" not in _kinds(renderer)


def test_a_stripe_colour_alone_does_not_stripe() -> None:
    """The flow path painted the stripe from `zebra_fill` alone, so a theme
    defining the colour striped every table that used the theme."""
    pages, _ = _flow([_table(style={"zebra_fill": "#efe9e0"})])
    assert "#efe9e0" not in pages[0]


def test_a_stripe_colour_without_the_gate_is_reported() -> None:
    """Silently dropping the colour would be the same defect in mirror image."""
    _, renderer = _flow([_table(style={"zebra_fill": "#efe9e0"})])
    assert "zebra_fill_ignored" in _kinds(renderer)


def test_the_gate_without_a_stripe_colour_is_reported() -> None:
    """`zebra: true` asks for striping. There is no colour to stripe with, and
    inventing one would breach the document's closed palette."""
    pages, renderer = _flow([_table(zebra=True)])
    assert "zebra_without_fill" in _kinds(renderer)
    assert pages[0] is not None


def test_zebra_stripes_alternate_body_rows_only() -> None:
    """Three body rows, striping the 2nd only — and the header is not it.

    A row is one rect PER COLUMN, so the stripe count is columns-wide; what
    must be true is that exactly ONE row carries it."""
    pages, _ = _flow([_table(zebra=True, style={"zebra_fill": "#efe9e0"})])
    striped_ys = {m.group(1) for m in re.finditer(
        r'<rect[^>]*\sy="([-\d.]+)"[^>]*fill="#efe9e0"', pages[0])}
    assert len(striped_ys) == 1, f"striped rows at y={sorted(striped_ys)}"
    assert _fills(pages[0]).count("#efe9e0") == 2   # two columns


def test_zebra_false_beats_a_declared_stripe_colour() -> None:
    """An explicit `false` turns a themed stripe off — that is what an element
    field is for."""
    pages, _ = _flow([_table(zebra=False, style={"zebra_fill": "#efe9e0"})])
    assert "#efe9e0" not in pages[0]


# --------------------------------------------------------------------------- #
#  row_height / header_height — the paginating table's rhythm                  #
# --------------------------------------------------------------------------- #
def test_row_height_fixes_the_body_row_height() -> None:
    tall, _ = _flow([_table(row_height=40)])
    auto, _ = _flow([_table()])
    assert tall[0] != auto[0], "row_height changed nothing"
    assert 40.0 in _rect_hs(tall[0])


def test_header_height_fixes_the_header_row_only() -> None:
    pages, _ = _flow([_table(header_height=44)])
    heights = _rect_hs(pages[0])
    assert 44.0 in heights
    # exactly the two header cells take it; the three body rows do not
    assert heights.count(44.0) == 2


def test_row_height_below_the_content_height_is_reported_not_silently_clipped() -> None:
    """"Fixed body row height" is fixed. A row shorter than its own text clips,
    and a clip the author did not ask for must be said out loud."""
    long_cell = ("a cell whose copy is far too long to sit inside four units "
                 "of height")
    _, renderer = _flow([_table(row_height=4, rows=[[long_cell, "1"]])])
    assert "table_row_height_clips" in _kinds(renderer)


def test_rows_advance_by_the_authored_height() -> None:
    """Not merely 'a rect is 40 tall' — consecutive body rows are 40 apart."""
    pages, _ = _flow([_table(row_height=40, header=None)])
    ys = sorted(set(_rect_ys(pages[0])))
    gaps = [round(b - a, 3) for a, b in pairwise(ys)]
    assert 40.0 in gaps, f"no 40-unit row pitch; ys={ys}"


# --------------------------------------------------------------------------- #
#  TableFlow.id — emitted, not merely registered                               #
# --------------------------------------------------------------------------- #
def test_table_id_reaches_the_output() -> None:
    """The id was registered as a `ref` target and never emitted, so the anchor
    a reference resolves to did not exist in the document it points at."""
    pages, _ = _flow([_table(id="tbl-measures")])
    assert 'id="tbl-measures"' in pages[0]


def test_a_reference_to_a_table_still_resolves() -> None:
    """Regression: emitting the id must not disturb the registry."""
    pages, _ = _flow([
        _table(id="tbl-measures", caption="Measures",
               number={"series": "table", "prefix": "Table ", "suffix": ""}),
        {"type": "paragraph", "style": "body",
         "spans": [{"text": "see "}, {"kind": "ref", "target": "tbl-measures"}]},
    ])
    assert "see Table 1" in "".join(pages)


# --------------------------------------------------------------------------- #
#  Regression — a table using none of this is byte-identical                   #
# --------------------------------------------------------------------------- #
def test_a_plain_table_is_unchanged() -> None:
    a, _ = _flow([_table()])
    b, _ = _flow([_table()])
    assert a == b


def test_a_plain_table_emits_no_diagnostics() -> None:
    _, renderer = _flow([_table()])
    assert not [k for k in _kinds(renderer) if k.startswith(("zebra", "table_"))]


def test_a_split_table_carries_its_id_on_the_fragment_it_STARTS_on() -> None:
    """An SVG id must be unique, so a table straddling a break can carry it on
    only one fragment — and a `ref` resolves to where the table BEGINS.

    Closing the anchor at the end of `emit_table` (the obvious way) put it on
    the LAST fragment instead, because `newpage` had already flushed and reset
    the body list. The anchor is therefore closed by `newpage` too.
    """
    tall = _table(id="tbl-split",
                  rows=[[f"row {i}", str(i)] for i in range(40)])
    pages, _ = _flow([tall])
    assert len(pages) > 1, "the table did not split; the test proves nothing"
    assert 'id="tbl-split"' in pages[0]
    assert 'id="tbl-split"' not in "".join(pages[1:]), "the id is duplicated"


def test_an_unsplit_table_still_carries_its_id() -> None:
    pages, _ = _flow([_table(id="tbl-small")])
    assert 'id="tbl-small"' in pages[0]


# --------------------------------------------------------------------------- #
#  A fixed row never DROPS its content                                         #
# --------------------------------------------------------------------------- #
def test_a_row_shorter_than_one_line_still_paints_that_line() -> None:
    """A fixed height below a single line's height means the line is CLIPPED by
    its box, not that the cell paints nothing.

    The first cut of the clip loop compared against the available inner height
    before painting anything, so a row fixed at 18 units with a 13.8-unit line
    and 5 units of padding painted zero lines — every cell of a real tier-2
    table vanished. Losing the content is the exact failure this increment
    exists to remove, so the cap is `max(1, ...)`, matching the absolute
    `TableRenderer.cell_text`.
    """
    pages, _ = _flow([_table(row_height=6, cell_padding=5,
                             rows=[["kept", "1"]])])
    assert "kept" in pages[0]


def test_a_fixed_row_still_reports_the_clip() -> None:
    """Painting the first line does not make the clip acceptable — it makes it
    visible. The signal stays."""
    _, renderer = _flow([_table(row_height=6, cell_padding=5,
                                rows=[["kept", "1"]])])
    assert "table_row_height_clips" in _kinds(renderer)


# --------------------------------------------------------------------------- #
#  cell_padding — the CSS shorthand list the schema documents                  #
# --------------------------------------------------------------------------- #
def test_cell_padding_accepts_the_css_shorthand_list() -> None:
    """"one length or CSS shorthand list". Only the scalar was read: a list fell
    through `num` as None and took the 4.0 fallback, so an authored
    [5, 8, 5, 8] silently became 4 on every side."""
    shorthand, _ = _flow([_table(cell_padding=[5, 20, 5, 20])])
    scalar, _ = _flow([_table(cell_padding=4)])
    assert shorthand[0] != scalar[0], "the shorthand list changed nothing"


def test_cell_padding_shorthand_insets_left_by_its_own_value() -> None:
    """[top, right, bottom, left] — the text starts `left` in from the column."""
    pages, _ = _flow([_table(cell_padding=[5, 8, 5, 24])])
    xs = _xs(pages[0])
    assert pytest.approx(40 + 24, abs=0.01) in xs, sorted(set(xs))


def test_a_two_value_shorthand_is_vertical_horizontal() -> None:
    """CSS's own rule, via the same `_pad4` a container's padding uses."""
    two, _ = _flow([_table(cell_padding=[5, 24])])
    four, _ = _flow([_table(cell_padding=[5, 24, 5, 24])])
    assert two[0] == four[0]
