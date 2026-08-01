"""What each backend does with a conic, and with glyph paint — stated per backend.

A capability that exists in one backend and silently degrades in another is the
family's most expensive kind of defect, because the degradation is invisible
from the side you are looking at. Three backends consume the same document here:

* **SVG** synthesises the sweep (`domain/services/conic.py`) — the real thing.
* **HTML** delegates its text style to the SVG painter, so glyph paint must
  arrive there for free; that "for free" is worth a test, because it is only
  true while the delegation holds.
* **TikZ** cannot: pgf has no conic shading, and this repository has no LaTeX
  gate that would catch a wrong one. It declines and says so.

Before this, TikZ drew a **radial** for a conic with no warning at all — a
different function of position, substituted in silence, in the one backend
nobody was looking at. The SVG painter at least announced its substitution.
These tests pin the decline, so "TikZ has no conic" stays a stated limit rather
than drifting back into a silent one.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "src"))

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer
from frameforge_render.domain.services.paint_resolver import ColorResolver
from frameforge_render.infrastructure.painters.html import HtmlPainter
from frameforge_render.infrastructure.painters.svg import SvgPainter
from frameforge_render.infrastructure.painters.tikz import TikzPainter

CONIC = {"kind": "conic", "stops": [
    {"color": "#ff0000", "position": "0%"},
    {"color": "#0000ff", "position": "100%"},
]}


def _Colors():
    """The real resolver over an empty palette: literals pass through."""
    return ColorResolver({})


def _painter_warnings():
    seen: list[tuple] = []
    return seen, lambda kind, message, **details: seen.append((kind, details))


# --------------------------------------------------------------------------- #
# SVG — the backend that can
# --------------------------------------------------------------------------- #

def test_svg_synthesises_the_sweep_and_says_nothing():
    seen, warn = _painter_warnings()
    painter = SvgPainter(_Colors(), warn=warn)
    painter.new_page((200, 200))
    handle = painter.gradient(CONIC)
    assert handle.startswith("url(#")
    assert [k for k, _ in seen] == [], f"unexpected warnings: {seen}"


def test_svg_conic_is_a_paint_server_usable_as_fill_or_stroke():
    """`<pattern>` and not `<*Gradient>` — that is what makes stroke work."""
    painter = SvgPainter(_Colors())
    painter.new_page((200, 200))
    painter.gradient(CONIC)
    defs = "".join(painter._defs)
    assert "<pattern" in defs
    assert "Gradient" not in defs


# --------------------------------------------------------------------------- #
# TikZ — the backend that cannot, and now admits it
# --------------------------------------------------------------------------- #

def test_tikz_declines_a_conic_instead_of_drawing_a_radial():
    seen, warn = _painter_warnings()
    painter = TikzPainter(color_resolver=_Colors(), warn=warn)
    shade = painter._gradient_shade(CONIC, 0, 0, 100, 100)
    assert shade is None, "TikZ emitted a shading for a conic it cannot draw"
    assert "gradient_conic_unsupported" in [k for k, _ in seen]


def test_tikz_still_draws_the_gradients_it_can():
    """The decline must be surgical — radial and linear are untouched."""
    painter = TikzPainter(color_resolver=_Colors())
    for kind in ("radial", "linear"):
        spec = {**CONIC, "kind": kind}
        assert painter._gradient_shade(spec, 0, 0, 100, 100) is not None, kind


def test_tikz_declares_its_limit_as_a_capability_flag():
    """`supports_filters` set the precedent: a backend states what it cannot do."""
    assert TikzPainter.supports_conic is False
    assert getattr(SvgPainter, "supports_conic", True) is True


def test_tikz_new_page_accepts_the_page_size_it_does_not_need():
    """The port grew an optional argument; every painter must still take it."""
    TikzPainter().new_page((200, 300))
    TikzPainter().new_page()


# --------------------------------------------------------------------------- #
# HTML — glyph paint must survive the delegation
# --------------------------------------------------------------------------- #

def _render(painter_cls, style: dict) -> str:
    doc = {
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "parity",
        "pages": [{
            "mode": "page", "id": "p1",
            "canvas": {"size": [300, 100], "units": "px"},
            "rendering": {"coordinate_mode": "absolute"},
            "layers": [{"id": "main", "z": 0, "objects": [
                {"type": "text", "id": "t1", "box": [10, 10, 280, 40],
                 "text": "HELLO", "style": {"font_size": 20, **style}},
            ]}],
        }],
    }
    solved = normalize_doc(doc)
    renderer = Renderer(solved, str(HERE), painter_factory=painter_cls)
    return "".join(s for p in solved["pages"] for s in renderer.render_page(p))


def test_html_backend_carries_glyph_fill_through():
    """`style.fill` resolves to the text colour in the DOMAIN, so every backend
    that renders a resolved style gets it. If HTML ever stops delegating
    `font_style`, this fails rather than silently dropping the colour."""
    out = _render(HtmlPainter, {"fill": "#ff0000"})
    assert "#ff0000" in out


def test_html_and_svg_agree_on_which_of_color_and_fill_wins():
    both = {"fill": "#ff0000", "color": "#00ff00"}
    assert "#00ff00" in _render(HtmlPainter, both)
    assert "#00ff00" in _render(SvgPainter, both)
    assert "#ff0000" not in _render(SvgPainter, both)


def test_html_glyph_paint_is_the_svg_declaration_plus_theming():
    """HTML delegates to `SvgPainter.font_style` and then makes the colour
    themeable. The delegation is the reason `fill` arrives here at all, so pin
    it: the emitted declaration must still carry the literal, whatever the
    theming layer wraps around it."""
    style = {"family": "serif", "color": "#ff0000", "weight": "normal",
             "italic": False}
    assert "fill:#ff0000" in SvgPainter.font_style(style, 12)
    assert "#ff0000" in HtmlPainter(_Colors()).font_style(style, 12)


def test_conic_handles_differ_by_backend_but_both_are_honest():
    """SVG returns a usable paint reference; TikZ returns its neutral value
    object and refuses to shade. Neither pretends to be the other."""
    svg = SvgPainter(_Colors())
    svg.new_page((200, 200))
    assert re.fullmatch(r"url\(#[\w-]+\)", svg.gradient(CONIC))
    tikz_handle = TikzPainter(color_resolver=_Colors()).gradient(CONIC)
    assert not isinstance(tikz_handle, str)
