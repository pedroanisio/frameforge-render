"""`outer_ring` — "Decorative ring drawn around the object at a gap/offset" (inc 15).

THE GAP
-------
Every `VisualObject` declares `outer_ring`, and `OuterRing` declares `color`,
`width` and `gap`. Nothing drew one. The field survived the first inertness
audit only because no document in the corpus at that time used it; it surfaced
the moment tier 2 grew from 9 documents to 14, which is the second tier doing
exactly the job it exists for.

WHAT A RING IS
--------------
A stroked outline of the object's own shape, offset outwards by `gap`. It is
decoration, so:

* it is painted BEHIND the object — a ring is a surround, not an overlay, and
  drawing it after would let a 4-unit ring eat the object's own border;
* it takes no fill, ever. A filled "ring" is a backing plate, and the schema
  has `fill` for that;
* it inherits nothing. A ring with no `color` is not drawn at all, rather than
  drawn in the object's stroke: guessing a colour would put ink on the page
  that the document never asked for, and `ADR-0006` is the rule against exactly
  that.

`gap` is the distance from the object's edge to the ring's INNER edge, so the
ring's own `width` grows outward from there. That is the reading that makes
`gap: 0` mean "touching", which is the only reading a reader can predict.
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
BOX = [40, 40, 120, 80]


def _render(objects: list[dict]) -> tuple[str, Renderer]:
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "lang": "en",
        "defs": {"tokens": {"text_styles": {"body": BODY},
                            "colors": {"ink": "#1c2733", "accent": "#8c2f1f"}}},
        "pages": [{"mode": "page", "id": "p",
                   "canvas": {"size": [400, 300], "units": "px"},
                   "layers": [{"objects": objects}]}]})
    r = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return ("".join(p for pg in doc["pages"] for p in r.render_page(pg)), r)


def _rects(svg: str) -> list[dict]:
    out = []
    for tag in re.findall(r"<rect\b[^>]*/?>", svg):
        attrs = dict(re.findall(r'(\w[\w-]*)="([^"]*)"', tag))
        if "width" in attrs and attrs["width"] != "100%":
            out.append(attrs)
    return out


def _rect(**extra) -> dict:
    return {"type": "rect", "id": "r", "box": list(BOX), "fill": "#8c2f1f",
            **extra}


def _ring(**kw) -> dict:
    return {"color": "#1c2733", "width": 2, "gap": 6, **kw}


def _kinds(r: Renderer) -> list[str]:
    return [w.get("kind") for w in (r.diagnostics.get("warnings") or [])]


# --------------------------------------------------------------------------- #
#  The ring is drawn                                                           #
# --------------------------------------------------------------------------- #
def test_an_outer_ring_is_drawn() -> None:
    ringed, _ = _render([_rect(outer_ring=_ring())])
    plain, _ = _render([_rect()])
    assert ringed != plain, "outer_ring drew nothing"


def test_the_ring_takes_its_declared_colour_and_width() -> None:
    svg, _ = _render([_rect(outer_ring=_ring(color="#1c2733", width=3))])
    ring = [r for r in _rects(svg) if r.get("stroke") == "#1c2733"]
    assert ring, f"no ring stroke; rects were {_rects(svg)}"
    assert ring[0].get("stroke-width") == "3"


def test_the_gap_offsets_the_ring_outwards() -> None:
    """`gap` is the distance from the object's edge to the ring's INNER edge,
    so a 6-unit gap on a box at x=40 puts the ring path at 40 - 6 - width/2."""
    svg, _ = _render([_rect(outer_ring=_ring(gap=6, width=2))])
    ring = [r for r in _rects(svg) if r.get("stroke") == "#1c2733"][0]
    assert float(ring["x"]) == 40 - 6 - 1.0
    assert float(ring["y"]) == 40 - 6 - 1.0
    assert float(ring["width"]) == 120 + 2 * (6 + 1.0)
    assert float(ring["height"]) == 80 + 2 * (6 + 1.0)


def test_a_larger_gap_pushes_the_ring_further_out() -> None:
    near, _ = _render([_rect(outer_ring=_ring(gap=4))])
    far, _ = _render([_rect(outer_ring=_ring(gap=20))])
    nx = float([r for r in _rects(near) if r.get("stroke") == "#1c2733"][0]["x"])
    fx = float([r for r in _rects(far) if r.get("stroke") == "#1c2733"][0]["x"])
    assert fx < nx


def test_a_zero_gap_means_touching() -> None:
    svg, _ = _render([_rect(outer_ring=_ring(gap=0, width=2))])
    ring = [r for r in _rects(svg) if r.get("stroke") == "#1c2733"][0]
    assert float(ring["x"]) == 40 - 1.0


def test_the_ring_is_painted_behind_the_object() -> None:
    """A ring is a surround, not an overlay. Painted after, a wide one would eat
    the object's own edge."""
    svg, _ = _render([_rect(outer_ring=_ring())])
    ring_at = svg.index('stroke="#1c2733"')
    object_at = svg.index('fill="#8c2f1f"')
    assert ring_at < object_at


def test_the_ring_carries_no_fill() -> None:
    """A filled ring is a backing plate; the schema has `fill` for that."""
    svg, _ = _render([_rect(outer_ring=_ring())])
    ring = [r for r in _rects(svg) if r.get("stroke") == "#1c2733"][0]
    assert ring.get("fill") in (None, "none")


def test_the_ring_follows_the_corner_radius() -> None:
    """A ring around a rounded rect that came back square would read as a second
    object rather than a surround."""
    svg, _ = _render([_rect(radius=10, outer_ring=_ring(gap=6, width=2))])
    ring = [r for r in _rects(svg) if r.get("stroke") == "#1c2733"][0]
    assert ring.get("rx") is not None and float(ring["rx"]) > 10


def test_a_colour_token_resolves() -> None:
    svg, _ = _render([_rect(outer_ring=_ring(color="ink"))])
    assert any(r.get("stroke") == "#1c2733" for r in _rects(svg))


# --------------------------------------------------------------------------- #
#  Nothing invented                                                            #
# --------------------------------------------------------------------------- #
def test_a_ring_without_a_colour_is_not_drawn() -> None:
    """Inheriting the object's stroke would put ink on the page the document
    never asked for — the defect ADR-0006 exists to prevent."""
    svg, _ = _render([_rect(stroke="#8c2f1f", outer_ring={"width": 2, "gap": 6})])
    plain, _ = _render([_rect(stroke="#8c2f1f")])
    assert svg == plain


def test_a_ring_without_a_colour_is_reported() -> None:
    """Not drawing it is right; doing so in silence is the class of defect this
    whole pass removes."""
    _, r = _render([_rect(outer_ring={"width": 2, "gap": 6})])
    assert "outer_ring_without_color" in _kinds(r)


def test_an_object_without_a_ring_is_unchanged() -> None:
    a, _ = _render([_rect()])
    b, _ = _render([_rect()])
    assert a == b


def test_a_ring_on_an_ellipse_follows_the_ellipse() -> None:
    svg, _ = _render([{"type": "ellipse", "id": "e", "box": list(BOX),
                       "fill": "#8c2f1f", "outer_ring": _ring()}])
    assert "<ellipse" in svg
    assert svg.count("<ellipse") >= 2, "the ring did not follow the shape"


def test_a_ring_is_deterministic() -> None:
    a, _ = _render([_rect(outer_ring=_ring())])
    b, _ = _render([_rect(outer_ring=_ring())])
    assert a == b
