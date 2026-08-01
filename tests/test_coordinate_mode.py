"""`RenderingContract.coordinate_mode` — "absolute or flow-computed" (inc 14).

THE GAP
-------
`Page.rendering` was read for exactly one key (`text`, the fitting contract).
`coordinate_mode` — the field that says whether an object's `box` is a
PLACEMENT or merely a SIZE — was declared by four corpus documents and read by
nothing, so a page asking for computed boxes got absolute ones and every object
landed wherever its `box` happened to say.

THE IMPLEMENTATION, AND WHY IT IS NOT A NEW LAYOUT RULE
-------------------------------------------------------
`LayoutEngine.arrange` is already "the single source of truth for arrangement"
(its own words) and already backs `row`/`column`/`grid`/`wrap` on a group.
`coordinate_mode: flow` therefore delegates to it: a layer's top-level objects
are arranged as a `column` over the canvas, in document order, each keeping the
size it declared and receiving a computed origin.

Inventing a second stacking rule here — one for groups and one for pages —
would be the drift that produced two table renderers and two wrapping rules.
`absolute` is the default and changes nothing.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import corpus_render as _corpus

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer

BODY = {"font_family": ["DejaVu Serif", "serif"], "size": 12,
        "color": "#1c2733", "line_height": 1.4}


def _bar(y: float, h: float = 40, fill: str = "#8c2f1f") -> dict:
    """A rect whose authored ORIGIN is deliberately wrong for a flowed page."""
    return {"type": "rect", "box": [0, y, 200, h], "fill": fill}


def _render(objects: list[dict], rendering: dict | None = None) -> tuple[str, Renderer]:
    page: dict = {"mode": "page", "id": "p",
                  "canvas": {"size": [400, 300], "units": "px"},
                  "layers": [{"objects": objects}]}
    if rendering is not None:
        page["rendering"] = rendering
    doc = normalize_doc({"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
                         "defs": {"tokens": {"text_styles": {"body": BODY}}},
                         "pages": [page]})
    r = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return ("".join(p for pg in doc["pages"] for p in r.render_page(pg)), r)


def _rect_ys(svg: str) -> list[float]:
    return [float(m.group(1))
            for m in re.finditer(r'<rect[^>]*\sy="([-\d.]+)"[^>]*fill="#8c2f1f"', svg)]


def _kinds(r: Renderer) -> list[str]:
    return [w.get("kind") for w in (r.diagnostics.get("warnings") or [])]


# --------------------------------------------------------------------------- #
#  absolute — the default, unchanged                                           #
# --------------------------------------------------------------------------- #
def test_absolute_is_the_default_and_honours_the_authored_box() -> None:
    svg, _ = _render([_bar(10), _bar(120)])
    assert _rect_ys(svg) == [10.0, 120.0]


def test_declaring_absolute_explicitly_changes_nothing() -> None:
    """A document that spells out the default must not move a byte."""
    explicit, _ = _render([_bar(10), _bar(120)],
                          {"coordinate_mode": "absolute"})
    implicit, _ = _render([_bar(10), _bar(120)])
    assert explicit == implicit


def test_a_page_without_a_rendering_contract_is_unchanged() -> None:
    a, _ = _render([_bar(10), _bar(120)])
    b, _ = _render([_bar(10), _bar(120)], {})
    assert a == b


# --------------------------------------------------------------------------- #
#  flow — boxes are computed                                                   #
# --------------------------------------------------------------------------- #
def test_flow_computes_the_origins() -> None:
    """Both bars authored at the same y. Under `absolute` they overprint; under
    `flow` they stack, which is the whole difference the field names."""
    svg, _ = _render([_bar(0), _bar(0)], {"coordinate_mode": "flow"})
    ys = _rect_ys(svg)
    assert len(ys) == 2 and ys[0] != ys[1], f"the bars did not stack: {ys}"


def test_flow_stacks_in_document_order() -> None:
    svg, _ = _render([_bar(0, 40), _bar(0, 60)], {"coordinate_mode": "flow"})
    ys = _rect_ys(svg)
    assert ys == sorted(ys)


def test_flow_advances_by_each_object_s_own_height() -> None:
    """The second bar starts where the first ends — 40 units down."""
    svg, _ = _render([_bar(0, 40), _bar(0, 60)], {"coordinate_mode": "flow"})
    ys = _rect_ys(svg)
    assert abs((ys[1] - ys[0]) - 40.0) < 0.01, ys


def test_flow_ignores_the_authored_origin_but_keeps_the_size() -> None:
    """"Whether object boxes are absolute or flow-computed" — the ORIGIN is
    computed; the size is still the author's."""
    svg, _ = _render([_bar(250, 40), _bar(250, 40)],
                     {"coordinate_mode": "flow"})
    ys = _rect_ys(svg)
    assert ys[0] < 250.0, f"the authored origin survived: {ys}"
    heights = re.findall(r'<rect[^>]*height="([-\d.]+)"[^>]*fill="#8c2f1f"', svg)
    assert all(float(h) == 40.0 for h in heights)


def test_flow_differs_from_absolute() -> None:
    flowed, _ = _render([_bar(0), _bar(0)], {"coordinate_mode": "flow"})
    absolute, _ = _render([_bar(0), _bar(0)])
    assert flowed != absolute


def _effective_ys(svg: str) -> list[float]:
    """Each bar's y ON THE PAGE, following any enclosing `translate`.

    The two paths express the same placement differently: a `column` group emits
    the child unmoved inside `<g transform="translate(dx,dy)">`, while a flowed
    page rewrites the object's own box. Comparing raw `y` attributes would
    compare the spelling rather than the position.
    """
    out, offset = [], 0.0
    for token in re.finditer(
            r'<g transform="translate\(([-\d.]+),\s*([-\d.]+)\)"|'
            r'</g>|<rect[^>]*\sy="([-\d.]+)"[^>]*fill="#8c2f1f"', svg):
        if token.group(1) is not None:
            offset = float(token.group(2))
        elif token.group(3) is not None:
            out.append(offset + float(token.group(3)))
        else:
            offset = 0.0
    return out


def test_flow_uses_the_same_engine_as_a_group_column() -> None:
    """The clause that keeps this from becoming a second layout rule: a flowed
    PAGE and a `column` GROUP holding the same children must place them in the
    same places — whatever each path does to express it."""
    flowed, _ = _render([_bar(0, 40), _bar(0, 60)], {"coordinate_mode": "flow"})
    grouped, _ = _render([{"type": "group", "box": [0, 0, 400, 300],
                           "layout": {"kind": "column", "gap": 0},
                           "children": [_bar(0, 40), _bar(0, 60)]}])
    assert _effective_ys(flowed) == _effective_ys(grouped) == [0.0, 40.0]


# --------------------------------------------------------------------------- #
#  Reported rather than guessed                                                #
# --------------------------------------------------------------------------- #
def test_an_unknown_coordinate_mode_is_reported_and_ignored() -> None:
    svg, r = _render([_bar(10), _bar(120)], {"coordinate_mode": "polar"})
    assert "unknown_coordinate_mode" in _kinds(r)
    assert _rect_ys(svg) == [10.0, 120.0], "an unknown mode moved the objects"


def test_flow_is_deterministic() -> None:
    a, _ = _render([_bar(0, 40), _bar(0, 60)], {"coordinate_mode": "flow"})
    b, _ = _render([_bar(0, 40), _bar(0, 60)], {"coordinate_mode": "flow"})
    assert a == b
