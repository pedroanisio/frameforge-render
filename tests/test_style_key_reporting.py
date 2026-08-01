"""`inert_style_key` must be true when it fires, and must still fire.

THE DEFECT
----------
`inert_style_key` exists for a good reason: a fixture wrote `lh: 1.45` (the
resolver's *output* field name) instead of `line_height: 1.45`, got the 1.4
default, and said nothing. The warning closes that silence.

It decides what is inert by testing the key against `_KNOWN_KEYS`, which is
documented as "every key `resolve()` actually consumes". But the dict it is
handed is the object's WHOLE `style` block, and `resolve()` is not its only
reader. `Renderer.obj` passes the same dict through `_with_style_compositing`,
`_with_effects`, `_with_transform`, `_with_outline`, `_with_style_clip` and
`_with_side_borders` — 45 further keys, read and rendered.

So the warning fired on keys that work::

    style: {opacity: 0.55}        -> <g style="opacity:0.55">          + WARNED
    style: {mix_blend_mode: screen} -> <g style="mix-blend-mode:screen"> + WARNED
    style: {filter: [...]}        -> <g filter="url(#fx1)">            + WARNED

Each says "the declaration has no effect on the render" about a declaration
that visibly did. That is worse than silence: a warning channel that cries wolf
is one authors learn to skip, and `test_corpus_standard`'s no-warnings gate
fails for documents that are entirely correct.

`fill` was the one genuine case. `Renderer._obj` says so in a comment — "an
authored `style.fill` is glyph paint in SVG semantics, never a box background"
— and then excludes it from the background chain without ever handing it to the
glyphs. Text declaring `fill: '#ff0000'` rendered in the default `#1c1c1c`.

THE FIX
-------
Two separate things, deliberately not conflated:

* the inert check consults every reader of the style dict, not just the text
  resolver (`STYLE_KEYS_READ_ELSEWHERE`, kept honest by
  `test_no_style_key_read_by_the_renderer_is_called_inert`);
* `fill` becomes what the comment always said it was — glyph paint, ranking
  below an explicit `color`.

WHAT THESE TESTS PIN
--------------------
Both directions. A key that renders must not be called inert, AND a key that
renders nothing must still be caught — the second is the whole point of the
warning, and the cheapest wrong fix here is to widen the set until it never
fires.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "src"))

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer
from frameforge_render.domain.services.text_style_resolver import (
    _KNOWN_KEYS,
    STYLE_KEYS_READ_ELSEWHERE,
)


def _render(style: dict, *, text: str = "HELLO") -> tuple[str, list[dict]]:
    doc = {
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "style-keys",
        "pages": [{
            "mode": "page", "id": "p1",
            "canvas": {"size": [300, 100], "units": "px"},
            "rendering": {"coordinate_mode": "absolute"},
            "layers": [{"id": "main", "z": 0, "objects": [
                {"type": "text", "id": "t1", "box": [10, 10, 280, 40],
                 "text": text, "style": {"font_size": 20, **style}},
            ]}],
        }],
    }
    solved = normalize_doc(doc)
    renderer = Renderer(solved, str(HERE))
    svg = "".join(s for p in solved["pages"] for s in renderer.render_page(p))
    return svg, list(renderer.diagnostics.get("warnings") or [])


def _inert_keys(warnings: list[dict]) -> set[str]:
    return {w.get("key") for w in warnings if w.get("kind") == "inert_style_key"}


def _glyph_fill(svg: str) -> str | None:
    """The `fill:` inside the `<text>` element's own style — the glyph paint."""
    m = re.search(r"<text\b[^>]*style=\"([^\"]*)\"", svg)
    if not m:
        return None
    m2 = re.search(r"(?:^|;)fill:([^;]+)", m.group(1))
    return m2.group(1).strip().lower() if m2 else None


# --------------------------------------------------------------------------- #
# the false positives: keys that render, wrongly called inert
# --------------------------------------------------------------------------- #

class TestKeysThatRenderAreNotCalledInert:
    def test_opacity_renders_and_is_not_reported_inert(self):
        svg, warnings = _render({"opacity": 0.55})
        assert "opacity:0.55" in svg, "regression: opacity stopped rendering"
        assert "opacity" not in _inert_keys(warnings)

    def test_mix_blend_mode_renders_and_is_not_reported_inert(self):
        svg, warnings = _render({"mix_blend_mode": "screen"})
        assert "mix-blend-mode:screen" in svg
        assert "mix_blend_mode" not in _inert_keys(warnings)

    def test_filter_renders_and_is_not_reported_inert(self):
        svg, warnings = _render({"filter": [{"fn": "blur", "radius": 2}]})
        assert re.search(r'filter="url\(#[\w-]+\)"', svg)
        assert "filter" not in _inert_keys(warnings)

    @pytest.mark.parametrize("key,value", [
        ("visibility", "hidden"),
        ("isolation", "isolate"),
        ("clip_path", "circle(40%)"),
        ("transform", "rotate(3deg)"),
        ("background_color", "#eeeeee"),
        ("border_radius", 4),
        ("box_shadow", "0 1px 2px #00000033"),
        ("outline", "1px solid #333333"),
        ("padding", 4),
        ("z_index", 2),
    ])
    def test_no_compositing_or_box_key_is_reported_inert(self, key, value):
        """The renderer reads all of these off the same dict."""
        _, warnings = _render({key: value})
        assert key not in _inert_keys(warnings)


# --------------------------------------------------------------------------- #
# the gate must still bite — this is what the warning is FOR
# --------------------------------------------------------------------------- #

class TestTheWarningStillFires:
    def test_a_genuinely_unknown_key_is_still_reported(self):
        _, warnings = _render({"flurb": 3})
        assert "flurb" in _inert_keys(warnings)

    def test_the_lh_typo_that_motivated_the_warning_still_fires(self):
        """`lh` is the resolver's OUTPUT name; declaring it changes no leading."""
        _, warnings = _render({"lh": 1.45})
        inert = [w for w in warnings if w.get("key") == "lh"]
        assert inert, "the original motivating defect stopped being caught"
        assert inert[0].get("suggestion") == "line_height"

    def test_the_suggestion_channel_survives(self):
        _, warnings = _render({"font_siz": 11})
        inert = [w for w in warnings if w.get("key") == "font_siz"]
        assert inert and inert[0].get("suggestion") == "font_size"

    def test_the_widened_set_is_not_simply_everything(self):
        """A fix that silences the warning by accepting all keys is not a fix."""
        assert "flurb" not in STYLE_KEYS_READ_ELSEWHERE
        assert not (_KNOWN_KEYS & STYLE_KEYS_READ_ELSEWHERE), (
            "a key cannot be both the text resolver's and only-read-elsewhere; "
            "overlap means one of the two sets is lying about who reads it")


class TestTheKeySetsStayHonest:
    def test_no_style_key_read_by_the_renderer_is_called_inert(self):
        """The sync gate. Every `style.get("x")` in the engine must be covered.

        This is the test that keeps the fix from rotting: adding a new
        `style.get("blur_radius")` to the renderer without listing it here
        re-creates exactly the false positive this module removes.
        """
        covered = _KNOWN_KEYS | STYLE_KEYS_READ_ELSEWHERE
        pattern = re.compile(r'style\.get\("([a-z_]+)"')
        missing: dict[str, set[str]] = {}
        for path in sorted((HERE / "src").rglob("*.py")):
            found = set(pattern.findall(path.read_text(encoding="utf-8")))
            uncovered = found - covered
            if uncovered:
                missing[str(path.relative_to(HERE))] = uncovered
        assert not missing, (
            "these style keys are read by the engine but would be reported "
            f"inert: {missing}")


# --------------------------------------------------------------------------- #
# the one genuine inert key: `fill` as glyph paint
# --------------------------------------------------------------------------- #

class TestFillIsGlyphPaint:
    def test_fill_paints_the_glyphs(self):
        """The defect: `Renderer._obj` documents this and never did it."""
        svg, _ = _render({"fill": "#ff0000"})
        assert _glyph_fill(svg) == "#ff0000"

    def test_fill_is_no_longer_reported_inert(self):
        _, warnings = _render({"fill": "#ff0000"})
        assert "fill" not in _inert_keys(warnings)

    def test_an_explicit_color_outranks_fill(self):
        """`color` is FrameForge's text-colour property; `fill` is the SVG
        spelling. When a document says both, the FrameForge one wins — and that
        is the behaviour that already shipped, so it must not move."""
        svg, _ = _render({"fill": "#ff0000", "color": "#00ff00"})
        assert _glyph_fill(svg) == "#00ff00"

    def test_fill_does_not_become_a_box_background(self):
        """`_obj` excludes `fill` from the background chain on purpose."""
        svg, _ = _render({"fill": "#ff0000"})
        assert not re.search(r'<rect[^>]*fill="#ff0000"', svg), (
            "fill leaked into a background rect behind the glyphs")

    def test_a_gradient_fill_on_text_is_still_declined_honestly(self):
        """Glyph-clipped gradient fill is an open engine feature. It must not
        silently paint the default ink and claim success."""
        _, warnings = _render({"fill": {"kind": "linear", "stops": [
            {"color": "#ff0000", "position": "0%"},
            {"color": "#0000ff", "position": "100%"}]}})
        kinds = {w.get("kind") for w in warnings}
        assert kinds & {"inert_style_key", "text_fill_unsupported"}, (
            "a gradient glyph fill rendered nothing and said nothing")

    def test_an_inline_run_may_declare_its_own_fill(self):
        """`text.spans` resolves against the parent style as its base, so glyph
        paint has to work per run, not only per object."""
        doc = {
            "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
            "title": "spans",
            "pages": [{
                "mode": "page", "id": "p1",
                "canvas": {"size": [400, 100], "units": "px"},
                "rendering": {"coordinate_mode": "absolute"},
                "layers": [{"id": "main", "z": 0, "objects": [
                    {"type": "text", "id": "t1", "box": [10, 10, 380, 40],
                     "style": {"font_size": 16, "color": "#111111"},
                     "spans": [{"text": "plain "},
                               {"text": "red", "style": {"fill": "#ff0000"}}]},
                ]}],
            }],
        }
        solved = normalize_doc(doc)
        renderer = Renderer(solved, str(HERE))
        svg = "".join(s for p in solved["pages"] for s in renderer.render_page(p))
        assert "#ff0000" in svg, "a run's own fill never reached its tspan"
        assert "#111111" in svg, "the unstyled run lost the parent colour"

    def test_object_opacity_is_not_applied_twice_to_a_run(self):
        """`opacity` is a GROUP property: the `<g>` around the object already
        composites every run inside it. Re-emitting it per run would square it
        (0.5 parent x 0.5 inherited = 0.25), so it must not be inherited into
        the run's own declaration."""
        doc = {
            "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
            "title": "spans",
            "pages": [{
                "mode": "page", "id": "p1",
                "canvas": {"size": [400, 100], "units": "px"},
                "rendering": {"coordinate_mode": "absolute"},
                "layers": [{"id": "main", "z": 0, "objects": [
                    {"type": "text", "id": "t1", "box": [10, 10, 380, 40],
                     "style": {"font_size": 16, "opacity": 0.5},
                     "spans": [{"text": "a "}, {"text": "b",
                                                "style": {"font_weight": 700}}]},
                ]}],
            }],
        }
        solved = normalize_doc(doc)
        renderer = Renderer(solved, str(HERE))
        svg = "".join(s for p in solved["pages"] for s in renderer.render_page(p))
        assert svg.count("opacity:0.5") == 1, (
            f"opacity emitted {svg.count('opacity:0.5')} times; runs must not "
            "re-declare a group property")

    def test_flow_prose_honours_fill_too(self):
        """Absolute text is not the only text surface."""
        doc = {
            "dsl": "FrameForge", "version": "2.2.0", "title": "flow",
            "defs": {
                "masters": {"text-page": {"margin": [30, 30, 30, 30]}},
                "tokens": {"styles": {
                    "body": {"font_family": ["serif"], "font_size": 11,
                             "fill": "#ff0000"}}},
            },
            "pages": [{
                "mode": "flow", "id": "f1", "master": "text-page",
                "canvas": {"size": [300, 200], "units": "px"},
                "story": [{"type": "paragraph", "style": "body",
                           "text": "Prose in red ink."}],
            }],
        }
        solved = normalize_doc(doc)
        renderer = Renderer(solved, str(HERE))
        svg = "".join(s for p in solved["pages"] for s in renderer.render_page(p))
        assert "#ff0000" in svg, "a flow body style's fill never reached the glyphs"
