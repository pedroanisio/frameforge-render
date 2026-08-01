"""`FlowPaginator` — the cursor, the columns and the leaf break, on their own.

WHY THIS EXISTS
---------------
`_render_flow_pages` grew to 1468 lines with ten shared variables threaded
through ~45 nested closures by `nonlocal`. Seven of those ten are one thing:
where the next line goes and what happens when it runs out of room. `cy` alone
was rebound from 15 different closures.

That state is now an object. The ~25 emitters stay where they are and talk to
it, which is the inversion that matters: they were closures OVER the pagination
state, and they become callers OF it.

The point is not tidiness. Until now the only way to test "does a column advance
leave the footnote foot alone" was to render a document and read the SVG. Every
clause below is a direct assertion on the mechanics.

WHAT IT DOES NOT KNOW
---------------------
Anything about what is being drawn. No text, no fonts, no flowables, no notes,
no counters. It reports that a leaf is closing and the renderer paints its own
furniture — otherwise this would be `_render_flow_pages` with a class statement
in front of it.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))

from frameforge_render.application.flow_paginator import FlowPaginator
from frameforge_render.domain.services.stroke_resolver import Stroke


class FakePainter:
    """The four painter calls the paginator makes, recorded."""

    def __init__(self) -> None:
        self.new_pages: list[tuple] = []
        self.lines: list[tuple] = []

    def new_page(self, size) -> None:
        self.new_pages.append(size)

    def document(self, w, h, body, **kw) -> str:
        return f"<svg w={w} h={h}>{body}</svg>"

    def line(self, x1, y1, x2, y2, stroke) -> str:
        self.lines.append((x1, y1, x2, y2))
        return f"<line {x1},{y1}-{x2},{y2}/>"

    @staticmethod
    def a11y_wrap(inner, obj, flow_to=None) -> str:
        return f'<g id="{obj["id"]}">{inner}</g>'


#: A 400-wide region at x=40, running 60..260 on every leaf.
def _region(_leaf: int) -> tuple[float, float, float, float]:
    return (40.0, 60.0, 400.0, 260.0)


def _pg(**kw) -> tuple[FlowPaginator, FakePainter]:
    painter = FakePainter()
    return FlowPaginator(painter, (500, 300), region=_region, **kw), painter


# --------------------------------------------------------------------------- #
#  A single column: advancing is a page turn                                   #
# --------------------------------------------------------------------------- #
def test_the_cursor_starts_at_the_region_origin() -> None:
    pg, _ = _pg()
    assert (pg.x, pg.top, pg.usable, pg.bottom) == (40.0, 60.0, 400.0, 260.0)
    assert pg.cy == 60.0


def test_advancing_a_single_column_region_turns_the_leaf() -> None:
    pg, painter = _pg()
    pg.place("<a/>")
    pg.advance()
    assert len(pg.pages) == 1
    assert painter.new_pages == [(500, 300)]
    assert pg.cy == 60.0


def test_a_turned_leaf_starts_an_empty_body() -> None:
    pg, _ = _pg()
    pg.place("<a/>")
    pg.advance()
    pg.place("<b/>")
    pg.flush()
    assert "<a/>" in pg.pages[0] and "<b/>" not in pg.pages[0]
    assert "<b/>" in pg.pages[1]


def test_an_empty_body_does_not_produce_a_page() -> None:
    """A break where nothing has been placed must not emit a blank leaf."""
    pg, _ = _pg()
    pg.flush()
    assert pg.pages == []


# --------------------------------------------------------------------------- #
#  Two columns: advancing moves right, and does NOT close the leaf             #
# --------------------------------------------------------------------------- #
def test_advancing_the_first_of_two_columns_moves_right() -> None:
    pg, painter = _pg(columns=2, gap=20)
    pg.place("<a/>")
    pg.advance()
    assert pg.pages == [], "the leaf was flushed on a column advance"
    assert painter.new_pages == []
    assert pg.x == 40.0 + 190.0 + 20.0          # (400 - 20) / 2 = 190
    assert pg.usable == 190.0
    assert pg.cy == 60.0


def test_advancing_the_last_column_turns_the_leaf() -> None:
    pg, _ = _pg(columns=2, gap=20)
    pg.place("<a/>")
    pg.advance()                                 # into column 2
    pg.place("<b/>")
    pg.advance()                                 # out of column 2 -> new leaf
    assert len(pg.pages) == 1
    assert pg.x == 40.0
    assert pg.column_index == 0


def test_a_column_advance_keeps_the_body_open() -> None:
    """Both columns of a leaf paint into the SAME page."""
    pg, _ = _pg(columns=2, gap=20)
    pg.place("<a/>")
    pg.advance()
    pg.place("<b/>")
    pg.flush()
    assert "<a/>" in pg.pages[0] and "<b/>" in pg.pages[0]


def test_one_column_is_the_whole_region() -> None:
    pg, _ = _pg(columns=1, gap=20)
    assert pg.usable == 400.0


# --------------------------------------------------------------------------- #
#  The footnote-foot invariant                                                 #
# --------------------------------------------------------------------------- #
def test_a_column_advance_does_not_reset_the_foot() -> None:
    """A note called in column one belongs to the foot of the LEAF, so the space
    it reserved has to hold for every column on that leaf. Recomputing `bottom`
    on a column advance would let column two print over the notes."""
    pg, _ = _pg(columns=2, gap=20)
    pg.bottom -= 30.0                            # a note reserves its space
    pg.advance()
    assert pg.bottom == 230.0


def test_a_leaf_turn_does_reset_the_foot() -> None:
    """The next leaf has its own notes, and starts with none."""
    pg, _ = _pg(columns=2, gap=20)
    pg.place("<a/>")
    pg.bottom -= 30.0
    pg.advance()                                 # column 2, foot held
    pg.advance()                                 # new leaf, foot released
    assert pg.bottom == 260.0


# --------------------------------------------------------------------------- #
#  force_page — the leaf, whatever column                                      #
# --------------------------------------------------------------------------- #
def test_force_page_turns_the_leaf_from_the_first_column() -> None:
    """`break_before: page` in a two-column region means the PAGE. Leaving the
    rest of the leaf blank is what was asked for."""
    pg, _ = _pg(columns=2, gap=20)
    pg.place("<a/>")
    pg.force_page()
    assert len(pg.pages) == 1
    assert pg.column_index == 0
    assert pg.x == 40.0


def test_force_page_on_a_single_column_region_is_an_ordinary_turn() -> None:
    pg, _ = _pg()
    pg.place("<a/>")
    pg.force_page()
    assert len(pg.pages) == 1


# --------------------------------------------------------------------------- #
#  Column rules                                                                #
# --------------------------------------------------------------------------- #
def test_the_rule_is_drawn_once_per_leaf_in_the_gap_centre() -> None:
    pg, painter = _pg(columns=2, gap=20, rule=Stroke(color="#000", width=0.5))
    pg.place("<a/>")
    pg.advance()                                 # column 2 — no rule yet
    assert painter.lines == []
    pg.place("<b/>")
    pg.flush()
    # Columns are (400 - 20) / 2 = 190 wide: column one runs 40..230, the gap
    # 230..250, column two 250..440. The rule sits at the gap's centre, 240.
    assert painter.lines == [(240.0, 60.0, 240.0, 260.0)]


def test_the_rule_spans_the_region_not_the_filled_height() -> None:
    """A rule stopping where the copy stopped would tell the reader the column
    ended there, which is only true of the last one."""
    pg, painter = _pg(columns=2, gap=20, rule=Stroke(color="#000", width=0.5))
    pg.place("<a/>")
    pg.cy = 90.0                                 # barely any copy
    pg.flush()
    assert painter.lines[0][1] == 60.0 and painter.lines[0][3] == 260.0


def test_no_rule_is_drawn_for_one_column() -> None:
    pg, painter = _pg(columns=1, rule=Stroke(color="#000", width=0.5))
    pg.place("<a/>")
    pg.flush()
    assert painter.lines == []


def test_no_rule_is_drawn_on_an_empty_leaf() -> None:
    pg, painter = _pg(columns=2, gap=20, rule=Stroke(color="#000", width=0.5))
    pg.flush()
    assert painter.lines == []


# --------------------------------------------------------------------------- #
#  Anchors close at a LEAF boundary, not a column one                          #
# --------------------------------------------------------------------------- #
def test_an_anchor_spans_both_columns_of_a_leaf() -> None:
    """A flowable that runs from column one into column two is still on one
    leaf, so its id covers both fragments."""
    pg, _ = _pg(columns=2, gap=20)
    pg.open_anchor("t")
    pg.place("<a/>")
    pg.advance()
    pg.place("<b/>")
    pg.close_anchors()
    pg.flush()
    assert '<g id="t"><a/><b/></g>' in pg.pages[0]


def test_an_anchor_closes_on_the_leaf_it_started_on() -> None:
    """An SVG id must be unique, so the continuation cannot repeat it — and the
    fragment a `ref` resolves to is where the element BEGINS."""
    pg, _ = _pg()
    pg.open_anchor("t")
    pg.place("<a/>")
    pg.advance()
    pg.place("<b/>")
    pg.flush()
    assert 'id="t"' in pg.pages[0]
    assert 'id="t"' not in pg.pages[1]


def test_an_unopened_anchor_closes_harmlessly() -> None:
    pg, _ = _pg()
    pg.place("<a/>")
    pg.close_anchors()
    pg.flush()
    assert pg.pages[0] == "<svg w=500 h=300><a/></svg>"


# --------------------------------------------------------------------------- #
#  The hooks — the paginator reports, the renderer paints                      #
# --------------------------------------------------------------------------- #
def test_the_hooks_fire_in_order_on_a_leaf_turn() -> None:
    calls: list[str] = []
    painter = FakePainter()
    pg = FlowPaginator(painter, (500, 300), region=_region,
                       on_close=lambda bottom: calls.append(f"close@{bottom}"),
                       on_flush=lambda: calls.append("flush"),
                       on_reopen=lambda: calls.append("reopen"))
    pg.place("<a/>")
    pg.advance()
    assert calls == ["close@260.0", "flush", "reopen"]


def test_a_column_advance_closes_and_reopens_but_never_flushes() -> None:
    """The foot is a LEAF event. A column advance must not paint one."""
    calls: list[str] = []
    painter = FakePainter()
    pg = FlowPaginator(painter, (500, 300), region=_region, columns=2, gap=20,
                       on_close=lambda bottom: calls.append("close"),
                       on_flush=lambda: calls.append("flush"),
                       on_reopen=lambda: calls.append("reopen"))
    pg.place("<a/>")
    pg.advance()
    assert calls == ["close", "reopen"]


# --------------------------------------------------------------------------- #
#  Room                                                                        #
# --------------------------------------------------------------------------- #
def test_fits_measures_against_the_current_foot() -> None:
    pg, _ = _pg()
    pg.cy = 200.0
    assert pg.fits(50.0)
    assert not pg.fits(70.0)


def test_fits_follows_a_shrinking_foot() -> None:
    pg, _ = _pg()
    pg.cy = 200.0
    pg.bottom -= 30.0
    assert not pg.fits(50.0)


def test_at_top_is_true_only_before_anything_is_placed() -> None:
    """The guard that stops a forced break emitting a blank strip."""
    pg, _ = _pg()
    assert pg.at_top
    pg.cy += 1
    assert not pg.at_top


def test_compose_gets_the_last_word_on_a_leaf() -> None:
    """Page-level metadata groups are the builder's business, not the
    paginator's. It hands over the finished markup and takes back whatever the
    builder wants written."""
    painter = FakePainter()
    pg = FlowPaginator(painter, (500, 300), region=_region,
                       compose=lambda s: f"<g data-semantic-role='cover'>{s}</g>")
    pg.place("<a/>")
    pg.flush()
    assert pg.pages[0] == "<svg w=500 h=300><g data-semantic-role='cover'><a/></g></svg>"


def test_compose_is_not_called_for_an_empty_leaf() -> None:
    calls: list[str] = []
    painter = FakePainter()
    pg = FlowPaginator(painter, (500, 300), region=_region,
                       compose=lambda s: calls.append(s) or s)
    pg.flush()
    assert calls == []
