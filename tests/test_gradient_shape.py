"""`Gradient.shape` — "Radial gradients: end shape (default ellipse)" (inc 11).

THE GAP
-------
An SVG `<radialGradient>` in the default `objectBoundingBox` units is defined in
a space where the object's box is a unit square, so the circle it describes is
STRETCHED back to the box's aspect ratio when painted. In a 300x100 rect that is
a 3:1 ellipse. That is the correct default and the schema says so — `ellipse`.

`shape: circle` asks for the other one, and nothing read it. A document could
declare a circular ramp on a wide box and get the ellipse, with no signal.

HOW A CIRCLE IS MADE
--------------------
Not by a `gradientTransform` correction, which would also skew the stop offsets
of any spec that already set an explicit `radius` or `focal`. The circle is
emitted directly: `gradientUnits="userSpaceOnUse"` with `cx`/`cy` in the object's
own coordinates and a single `r`. The radius follows CSS's `farthest-corner`
default — the distance from the centre to the furthest corner of the box — which
is what `circle` means in `radial-gradient()` when no size is given.

That needs the object's BOX, which `gradient()` already receives and
`_gradient_geometry` did not. A `circle` declared where the box is unknown
cannot be honoured, and says so rather than quietly painting the ellipse.
"""
from __future__ import annotations

import math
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


def _ramp(**extra) -> dict:
    return {"kind": "radial",
            "stops": [{"offset": 0, "color": "#8c2f1f"},
                      {"offset": 1, "color": "#fdfcfa"}], **extra}


def _render(objects: list[dict]) -> tuple[str, Renderer]:
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "lang": "en",
        "defs": {"tokens": {"text_styles": {"body": BODY}}},
        "pages": [{"mode": "page", "id": "p",
                   "canvas": {"size": [400, 300], "units": "px"},
                   "layers": [{"objects": objects}]}]})
    renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return ("".join(p for page in doc["pages"] for p in renderer.render_page(page)),
            renderer)


def _radial(svg: str) -> str:
    match = re.search(r"<radialGradient[^>]*>", svg)
    return match.group(0) if match else ""


def _attr(tag: str, name: str) -> str | None:
    match = re.search(rf'\s{name}="([^"]*)"', tag)
    return match.group(1) if match else None


def _kinds(renderer: Renderer) -> list[str]:
    return [w.get("kind") for w in (renderer.diagnostics.get("warnings") or [])]


WIDE = [20, 20, 300, 100]          # a 3:1 box — where the two shapes differ most


# --------------------------------------------------------------------------- #
#  shape: circle                                                               #
# --------------------------------------------------------------------------- #
def test_a_circular_ramp_differs_from_the_default() -> None:
    circle, _ = _render([{"type": "rect", "box": WIDE, "fill": _ramp(shape="circle")}])
    default, _ = _render([{"type": "rect", "box": WIDE, "fill": _ramp()}])
    assert circle != default, "shape: circle changed nothing"


def test_a_circular_ramp_is_emitted_in_user_space() -> None:
    """objectBoundingBox units cannot express a circle on a non-square box —
    the unit square is stretched back to the box's aspect on paint."""
    svg, _ = _render([{"type": "rect", "box": WIDE, "fill": _ramp(shape="circle")}])
    assert _attr(_radial(svg), "gradientUnits") == "userSpaceOnUse"


def test_the_circle_is_centred_on_the_box() -> None:
    svg, _ = _render([{"type": "rect", "box": WIDE, "fill": _ramp(shape="circle")}])
    tag = _radial(svg)
    assert float(_attr(tag, "cx")) == 170.0        # 20 + 300/2
    assert float(_attr(tag, "cy")) == 70.0         # 20 + 100/2


def test_the_radius_is_the_css_farthest_corner() -> None:
    """`circle` with no size in `radial-gradient()` means farthest-corner."""
    svg, _ = _render([{"type": "rect", "box": WIDE, "fill": _ramp(shape="circle")}])
    expected = math.hypot(150.0, 50.0)
    assert abs(float(_attr(_radial(svg), "r")) - expected) < 0.01


def test_a_circular_ramp_on_a_square_box_is_still_a_circle() -> None:
    svg, _ = _render([{"type": "rect", "box": [20, 20, 100, 100],
                       "fill": _ramp(shape="circle")}])
    tag = _radial(svg)
    assert _attr(tag, "gradientUnits") == "userSpaceOnUse"
    assert abs(float(_attr(tag, "r")) - math.hypot(50.0, 50.0)) < 0.01


def test_an_authored_centre_moves_the_circle() -> None:
    """`at` positions the centre; the radius still reaches the farthest corner
    FROM THAT CENTRE, or an off-centre circle would clip its own last stop."""
    svg, _ = _render([{"type": "rect", "box": WIDE,
                       "fill": _ramp(shape="circle", at=[0, 0])}])
    tag = _radial(svg)
    assert float(_attr(tag, "cx")) == 20.0
    assert float(_attr(tag, "cy")) == 20.0
    assert abs(float(_attr(tag, "r")) - math.hypot(300.0, 100.0)) < 0.01


# --------------------------------------------------------------------------- #
#  shape: ellipse — the default, byte-identical                                #
# --------------------------------------------------------------------------- #
def test_an_explicit_ellipse_is_identical_to_the_default() -> None:
    """`ellipse` is what the engine already did. Declaring it must not change a
    single byte, or every document that spelled out the default would move."""
    explicit, _ = _render([{"type": "rect", "box": WIDE,
                            "fill": _ramp(shape="ellipse")}])
    implicit, _ = _render([{"type": "rect", "box": WIDE, "fill": _ramp()}])
    assert explicit == implicit


def test_a_ramp_without_a_shape_is_unchanged() -> None:
    svg, _ = _render([{"type": "rect", "box": WIDE, "fill": _ramp()}])
    assert "userSpaceOnUse" not in _radial(svg)


# --------------------------------------------------------------------------- #
#  Interaction with the explicit-geometry form                                 #
# --------------------------------------------------------------------------- #
def test_an_explicit_radius_wins_over_the_shape() -> None:
    """`radius` is exact geometry (A1). A `shape` cannot override a radius the
    author measured — it only chooses how an UNSIZED ramp ends."""
    svg, _ = _render([{"type": "rect", "box": WIDE,
                       "fill": _ramp(shape="circle", at=[0.5, 0.5], radius=40)}])
    assert abs(float(_attr(_radial(svg), "r")) - 40.0) < 0.01


def test_an_unknown_shape_is_reported_and_ignored() -> None:
    svg, renderer = _render([{"type": "rect", "box": WIDE,
                              "fill": _ramp(shape="squircle")}])
    assert "unknown_gradient_shape" in _kinds(renderer)
    assert "userSpaceOnUse" not in _radial(svg)


def test_a_shape_on_a_linear_ramp_is_reported() -> None:
    """`shape` is documented "Radial gradients:". On a linear ramp it is a
    declaration the engine cannot carry out, which is the defect this whole
    pass exists to stop being silent about."""
    _, renderer = _render([{"type": "rect", "box": WIDE,
                            "fill": {"kind": "linear", "shape": "circle",
                                     "stops": [{"offset": 0, "color": "#8c2f1f"},
                                               {"offset": 1, "color": "#fdfcfa"}]}}])
    assert "gradient_shape_ignored" in _kinds(renderer)


def test_a_circular_ramp_is_deterministic() -> None:
    a, _ = _render([{"type": "rect", "box": WIDE, "fill": _ramp(shape="circle")}])
    b, _ = _render([{"type": "rect", "box": WIDE, "fill": _ramp(shape="circle")}])
    assert a == b
