"""Declared-but-ignored detail on lists, blocks and figures (Group C, increment 3).

Four fields the schema declares and the renderer read with nothing:

* ``BulletList.indent`` — the absolute-object list hardcoded ``size * 1.1`` and
  never looked at the authored value. 51 occurrences in the inertness audit, the
  single most-declared inert field in the corpus.
* ``BlockFlow.role`` — "semantic role hint (e.g. note/aside) for tagged output".
  `emit_container` read only ``style``, so a note and an aside were the same
  anonymous group, and nothing downstream could tell them apart.
* ``FigureFlow.align`` — ``left | center | right``. Every figure was set flush
  left regardless.
* ``FigureFlow.id`` — "stable id for `ref` cross-references". Never emitted, so
  the id a reference is supposed to resolve against did not exist in the output —
  the same defect shape as `data-reading-order` naming ids no element carried.

Each is verified DIFFERENTIALLY: the authored value must change the render
against a control that omits it. A test asserting only "the output contains X"
would pass against a hardcoded default.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import corpus_render as _corpus

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer

BODY = {"font_family": ["DejaVu Serif", "serif"], "size": 12,
        "color": "#1c2733", "line_height": 1.4}


def _render(doc: dict) -> tuple[list[str], Renderer]:
    document = normalize_doc(doc)
    renderer = Renderer(document, str(HERE),
                        metrics_provider=_corpus.metrics_provider())
    pages = [p for page in document["pages"] for p in renderer.render_page(page)]
    return pages, renderer


def _page_doc(objects: list[dict]) -> dict:
    return {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
            "defs": {"tokens": {"text_styles": {"body": BODY}}},
            "pages": [{"mode": "page", "id": "p",
                       "canvas": {"size": [400, 400], "units": "px"},
                       "layers": [{"id": "m", "objects": objects}]}]}


def _flow_doc(story: list[dict]) -> dict:
    return {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
            "defs": {"tokens": {"text_styles": {"body": BODY}},
                     "masters": {"m": {"margin": [40, 40, 40, 40]}}},
            "pages": [{"mode": "flow", "id": "f", "master": "m",
                       "canvas": {"size": [400, 500], "units": "px"},
                       "story": story}]}


def _xs(svg: str) -> list[float]:
    """Every authored x origin, from either element the engine uses.

    `bullet_list` emits `<text x=...>` per item; wrapped prose emits
    `<tspan x=...>`. Matching only one of them made the first draft of these
    tests read an empty list and compare it against itself.
    """
    return [float(v) for v in re.findall(r'<(?:text|tspan) x="([-\d.]+)"', svg)]


# --------------------------------------------------------------------------- #
#  BulletList.indent                                                           #
# --------------------------------------------------------------------------- #
def _bullet_list(**extra) -> dict:
    return {"type": "bullet_list", "id": "bl", "box": [20, 20, 360, 200],
            "style": "body", "items": ["alpha", "beta"], **extra}


def test_bullet_list_indent_is_honoured() -> None:
    """The authored indent must move the item text away from the marker."""
    default, _ = _render(_page_doc([_bullet_list()]))
    wide, _ = _render(_page_doc([_bullet_list(indent=60)]))
    assert _xs(default[0]) != _xs(wide[0]), "indent=60 changed nothing"


def test_bullet_list_indent_moves_text_by_the_authored_amount() -> None:
    """Not merely different — the item text sits `indent` right of the box."""
    pages, _ = _render(_page_doc([_bullet_list(indent=60)]))
    xs = _xs(pages[0])
    # markers sit at the box left (20); item text at 20 + 60.
    assert 80.0 in xs, f"no run at the authored indent; got {sorted(set(xs))}"


def test_bullet_list_without_indent_keeps_the_documented_fallback() -> None:
    """Regression: absent `indent`, the existing `size * 1.1` behaviour holds."""
    pages, _ = _render(_page_doc([_bullet_list()]))
    xs = _xs(pages[0])
    assert pytest.approx(20 + 12 * 1.1, abs=0.01) in xs


def test_bullet_list_indent_zero_is_honoured_not_treated_as_absent() -> None:
    """0 is a legal indent and must not fall through to the default."""
    pages, _ = _render(_page_doc([_bullet_list(indent=0)]))
    assert pytest.approx(20 + 12 * 1.1, abs=0.01) not in _xs(pages[0])


# --------------------------------------------------------------------------- #
#  BlockFlow.role                                                              #
# --------------------------------------------------------------------------- #
def _block(**extra) -> dict:
    return {"type": "block", "style": "body", "padding": 8,
            "children": [{"type": "paragraph", "style": "body", "text": "inside"}],
            **extra}


def test_block_role_reaches_the_output() -> None:
    pages, _ = _render(_flow_doc([_block(role="note")]))
    assert 'role="note"' in pages[0]


def test_block_without_a_role_emits_none() -> None:
    """Regression: an unroled block must stay byte-identical."""
    with_role, _ = _render(_flow_doc([_block(role="note")]))
    without, _ = _render(_flow_doc([_block()]))
    assert "role=" not in without[0]
    assert with_role[0] != without[0]


def test_two_different_roles_are_distinguishable() -> None:
    """A note and an aside must not render as the same anonymous group."""
    note, _ = _render(_flow_doc([_block(role="note")]))
    aside, _ = _render(_flow_doc([_block(role="aside")]))
    assert note[0] != aside[0]


def test_block_id_reaches_the_output() -> None:
    """`BlockFlow.id` exists for the same reason `FigureFlow.id` does."""
    pages, _ = _render(_flow_doc([_block(id="sidebar")]))
    assert 'id="sidebar"' in pages[0]


# --------------------------------------------------------------------------- #
#  FigureFlow.align / id                                                       #
# --------------------------------------------------------------------------- #
def _figure(**extra) -> dict:
    return {"type": "figure", "size": [120, 60],
            "object": {"type": "rect", "box": [0, 0, 120, 60], "fill": "#8c2f1f"},
            **extra}


@pytest.mark.parametrize("align", ["center", "right"])
def test_figure_align_moves_the_object(align: str) -> None:
    left, _ = _render(_flow_doc([_figure(align="left")]))
    other, _ = _render(_flow_doc([_figure(align=align)]))
    assert left[0] != other[0], f"align={align} changed nothing"


def test_figure_align_center_is_centred_in_the_column() -> None:
    """The column is 400 - 40 - 40 = 320 wide starting at x=40; a 120-wide
    figure centres at 40 + (320 - 120) / 2 = 140."""
    pages, _ = _render(_flow_doc([_figure(align="center")]))
    # The figure is placed by a translate on its group, not by moving the
    # object's own x — the object keeps its authored coordinates.
    assert "translate(140," in pages[0], pages[0][:400]


def test_figure_align_right_is_flush_to_the_column_edge(  ) -> None:
    """40 + 320 - 120 = 240."""
    pages, _ = _render(_flow_doc([_figure(align="right")]))
    assert "translate(240," in pages[0], pages[0][:400]


def test_figure_without_align_stays_flush_left() -> None:
    """Regression: the pre-existing default is unchanged."""
    pages, _ = _render(_flow_doc([_figure()]))
    assert "translate(40," in pages[0], pages[0][:400]


def test_figure_id_reaches_the_output() -> None:
    """"Stable id for `ref` cross-references" — a reference cannot resolve
    against an id the render never emitted."""
    pages, _ = _render(_flow_doc([_figure(id="fig-one")]))
    assert 'id="fig-one"' in pages[0]


def test_an_unknown_figure_align_is_reported_and_ignored() -> None:
    pages, renderer = _render(_flow_doc([_figure(align="sideways")]))
    kinds = [w.get("kind") for w in (renderer.diagnostics.get("warnings") or [])]
    assert "unknown_figure_align" in kinds
    assert "translate(40," in pages[0], "an unknown align moved the figure"
