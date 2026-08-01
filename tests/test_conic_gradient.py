"""A conic gradient must be a conic gradient.

THE DEFECT
----------
`kind: conic` was emitted as a `<radialGradient>`::

    <radialGradient id="g1" cx="100%" cy="100%" ...>

with a warning saying so ("approximated as a radial gradient in the SVG proxy
... verify against the raster"). A radial gradient is not an approximation of a
conic one — it is a different function of position. A conic sweeps colour with
the *angle* around a centre; a radial sweeps it with the *distance* from one.
A document asking for a colour wheel got concentric rings, and the honesty of
the warning did not make the pixels any less wrong.

The centre was wrong as well, and independently. `_gradient_geometry` resolved
`at` through `_radial_center`, which reads a numeric pair as a **bbox
fraction**, but the conic specs that reach it carry **user-space page
coordinates** (`at: [397.0, 612.0]`). A centre meant for the middle of a page
was emitted as `cx="39700%"`. The radial branch had a user-space path for
exactly this; the conic branch was excluded from it by
`if kind == "radial"`.

THE FIX
-------
SVG has no conic primitive, so one is synthesised: `domain/services/conic.py`
subdivides the turn into wedges and interpolates the declared stops across
them, and the painter emits that fan into a `<pattern>`. The result is a real
angular sweep, so the warning is gone rather than reworded.

WHAT THESE TESTS PIN
--------------------
The domain half is pure and is tested exactly (angles, interpolation, clamping,
repetition, alpha). The painter half is tested through the emitted markup, with
the wedge geometry read back out of the `d` attributes — so a wedge drawn at the
wrong angle fails here rather than looking plausible in a diff.
"""
from __future__ import annotations

import itertools
import math
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "src"))

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer
from frameforge_render.domain.services.conic import (
    ConicStop,
    conic_wedges,
    mix_color,
    parse_color,
)

# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

RED, GREEN, BLUE = "#ff0000", "#00ff00", "#0000ff"


def _stops(*pairs: tuple[float, str]) -> list[ConicStop]:
    return [ConicStop(position=p, color=c, alpha=1.0) for p, c in pairs]


def _render(spec: dict, *, prop: str = "fill") -> tuple[str, list[str]]:
    """Render a 200x200 page with one rect painted by `spec`; SVG + warning kinds."""
    doc = {
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "conic",
        "pages": [{
            "mode": "page", "id": "p1",
            "canvas": {"size": [200, 200], "units": "px"},
            "rendering": {"coordinate_mode": "absolute"},
            "layers": [{"id": "main", "z": 0, "objects": [
                {"type": "rect", "id": "r1", "box": [0, 0, 200, 200],
                 "style": {prop: spec}},
            ]}],
        }],
    }
    solved = normalize_doc(doc)
    renderer = Renderer(solved, str(HERE))
    svg = "".join(s for p in solved["pages"] for s in renderer.render_page(p))
    kinds = [w.get("kind") for w in renderer.diagnostics.get("warnings") or []]
    return svg, kinds


_WEDGE = re.compile(
    r'<path d="M(?P<cx>-?[\d.]+),(?P<cy>-?[\d.]+)'
    r'L(?P<x0>-?[\d.]+),(?P<y0>-?[\d.]+)'
    r'L(?P<x1>-?[\d.]+),(?P<y1>-?[\d.]+)Z"'
    r'(?:\s+fill="(?P<fill>[^"]+)")?'
    r'(?:\s+fill-opacity="(?P<alpha>[^"]+)")?'
    r'\s*/>'
)


def _emitted_wedges(svg: str) -> list[dict]:
    """The wedge fan read back out of the markup, with angles recovered.

    Angle convention (CSS `conic-gradient`, and SVG's y-down space): 0 deg
    points up, and the sweep runs clockwise on screen. A point at angle t sits
    at (cx + r*sin t, cy - r*cos t), so t = atan2(dx, -dy).
    """
    def angle(match, x: str, y: str, cx: float, cy: float) -> float:
        dx, dy = float(match[x]) - cx, float(match[y]) - cy
        return math.degrees(math.atan2(dx, -dy)) % 360.0

    out = []
    for m in _WEDGE.finditer(svg):
        cx, cy = float(m["cx"]), float(m["cy"])
        out.append({
            "centre": (cx, cy),
            "radius": math.hypot(float(m["x0"]) - cx, float(m["y0"]) - cy),
            "start": angle(m, "x0", "y0", cx, cy),
            "end": angle(m, "x1", "y1", cx, cy),
            "fill": (m["fill"] or "").lower(),
            "alpha": float(m["alpha"]) if m["alpha"] else 1.0,
        })
    return out


def _fill_at(wedges: list[dict], deg: float) -> str:
    """The colour the emitted fan paints at `deg` (0 = up, clockwise).

    Wedges OVERLAP by `SvgPainter._CONIC_SEAM_OVERLAP_DEG` — abutting opaque
    polygons leave an antialiasing hairline, so each is widened to hide the
    join. Overlap means a boundary angle is inside two wedges, and the one
    painted LAST wins: document order is z-order in SVG. Taking the first match
    would read the fan a rasterizer never draws.
    """
    deg %= 360.0
    found = None
    for w in wedges:
        span = (w["end"] - w["start"]) % 360.0 or 360.0
        if (deg - w["start"]) % 360.0 < span:
            found = w["fill"]
    if found is None:
        raise AssertionError(f"no wedge covers {deg} deg; fan has {len(wedges)}")
    return found


def _rgb(hex_color: str) -> tuple[int, int, int]:
    parsed = parse_color(hex_color)
    assert parsed is not None, f"unparseable: {hex_color!r}"
    return parsed[0], parsed[1], parsed[2]


# --------------------------------------------------------------------------- #
# the domain half — pure, exact
# --------------------------------------------------------------------------- #

class TestColorParsing:
    @pytest.mark.parametrize("value,expected", [
        ("#f00", (255, 0, 0, 255)),
        ("#ff0000", (255, 0, 0, 255)),
        ("#ff000080", (255, 0, 0, 128)),
        ("#FF0000", (255, 0, 0, 255)),
        ("  #ff0000  ", (255, 0, 0, 255)),
    ])
    def test_hex_forms_parse(self, value, expected):
        assert parse_color(value) == expected

    @pytest.mark.parametrize("value", ["red", "url(#g1)", "rgb(1,2,3)", "", None, "#12345"])
    def test_non_hex_is_declined_rather_than_guessed(self, value):
        """A colour this module cannot read must not be silently turned into one."""
        assert parse_color(value) is None

    def test_mix_is_linear_and_ordered(self):
        assert mix_color(RED, BLUE, 0.0) == "#ff0000"
        assert mix_color(RED, BLUE, 1.0) == "#0000ff"
        assert _rgb(mix_color(RED, BLUE, 0.5)) == (128, 0, 128)

    def test_mix_carries_alpha_through(self):
        assert mix_color("#ff000000", "#ff0000ff", 0.5) == "#ff000080"

    def test_mix_falls_back_to_an_endpoint_when_a_colour_is_unreadable(self):
        """`currentColor`/named/`url()` must degrade to the nearer stop, not crash."""
        assert mix_color("red", BLUE, 0.2) == "red"
        assert mix_color("red", BLUE, 0.8) == "#0000ff"


class TestConicWedges:
    def test_the_fan_closes_the_full_turn(self):
        wedges = conic_wedges(_stops((0.0, RED), (1.0, BLUE)), segments=8)
        assert len(wedges) == 8
        assert wedges[0].start_deg == pytest.approx(0.0)
        assert wedges[-1].end_deg == pytest.approx(360.0)
        for a, b in itertools.pairwise(wedges):
            assert a.end_deg == pytest.approx(b.start_deg)

    def test_colour_follows_the_angle(self):
        """The defining property: colour is a function of angle, not radius."""
        wedges = conic_wedges(_stops((0.0, RED), (0.5, GREEN), (1.0, RED)), segments=360)
        at = {round(w.start_deg): w.color for w in wedges}
        assert _rgb(at[0]) == (255, 0, 0)
        assert _rgb(at[180])[1] > 250          # green at the half turn
        assert _rgb(at[180])[0] < 5
        assert _rgb(at[90])[0] == pytest.approx(_rgb(at[270])[0], abs=3)   # symmetric

    def test_stops_before_and_after_the_ramp_are_clamped(self):
        """CSS clamps outside the declared ramp — it does not wrap or repeat."""
        wedges = conic_wedges(_stops((0.25, RED), (0.75, BLUE)), segments=360)
        at = {round(w.start_deg): w.color for w in wedges}
        assert _rgb(at[0]) == (255, 0, 0)      # before the first stop
        assert _rgb(at[350]) == (0, 0, 255)    # after the last

    def test_start_angle_rotates_the_whole_sweep(self):
        base = conic_wedges(_stops((0.0, RED), (1.0, BLUE)), segments=8)
        turned = conic_wedges(_stops((0.0, RED), (1.0, BLUE)), segments=8, start_deg=90.0)
        assert turned[0].color == base[0].color
        assert turned[0].start_deg == pytest.approx(90.0)
        assert turned[-1].end_deg == pytest.approx(450.0)

    def test_repeating_repeats_the_ramp_around_the_turn(self):
        once = conic_wedges(_stops((0.0, RED), (0.25, BLUE)), segments=360)
        four = conic_wedges(_stops((0.0, RED), (0.25, BLUE)), segments=360, repeating=True)
        at_once = {round(w.start_deg): w.color for w in once}
        at_four = {round(w.start_deg): w.color for w in four}
        assert _rgb(at_once[180]) == (0, 0, 255)          # clamped past the ramp
        assert _rgb(at_four[5])[0] > _rgb(at_four[85])[0]  # ramp restarts each quarter
        assert _rgb(at_four[5]) == pytest.approx(_rgb(at_four[95]), abs=3)

    def test_a_single_stop_paints_one_flat_colour(self):
        wedges = conic_wedges(_stops((0.0, RED)), segments=8)
        assert {w.color for w in wedges} == {RED}

    def test_no_stops_yields_no_fan(self):
        """The caller falls back to a solid paint rather than emitting an empty def."""
        assert conic_wedges([], segments=8) == []

    def test_unordered_stops_are_sorted_not_trusted(self):
        wedges = conic_wedges(_stops((1.0, BLUE), (0.0, RED)), segments=360)
        at = {round(w.start_deg): w.color for w in wedges}
        assert _rgb(at[0]) == (255, 0, 0)
        assert _rgb(at[359]) == pytest.approx((0, 0, 255), abs=3)

    def test_stop_alpha_survives_interpolation(self):
        stops = [ConicStop(0.0, RED, 0.0), ConicStop(1.0, RED, 1.0)]
        wedges = conic_wedges(stops, segments=4)
        assert wedges[0].alpha < 0.3
        assert wedges[-1].alpha > 0.7

    def test_segments_must_be_enough_to_read_as_a_sweep(self):
        """A fan too coarse is banding, not a gradient — the default is not 4."""
        assert len(conic_wedges(_stops((0.0, RED), (1.0, BLUE)))) >= 64


# --------------------------------------------------------------------------- #
# the painter half — through the emitted SVG
# --------------------------------------------------------------------------- #

SIMPLE = {"kind": "conic", "stops": [
    {"color": RED, "position": "0%"},
    {"color": GREEN, "position": "50%"},
    {"color": RED, "position": "100%"},
]}


class TestEmittedConic:
    def test_a_conic_is_no_longer_emitted_as_a_radial_gradient(self):
        """The original defect, stated directly."""
        svg, _ = _render(SIMPLE)
        assert "<radialGradient" not in svg

    def test_the_conic_fallback_warning_is_gone(self):
        _svg, kinds = _render(SIMPLE)
        assert "gradient_conic_fallback" not in kinds

    def test_the_paint_is_referenced_and_defined(self):
        svg, _ = _render(SIMPLE)
        ref = re.search(r'fill="url\(#([\w-]+)\)"', svg)
        assert ref, "the rect is not painted with the conic paint"
        assert f'id="{ref.group(1)}"' in svg, "the referenced paint is never defined"

    def test_it_emits_an_angular_fan(self):
        svg, _ = _render(SIMPLE)
        wedges = _emitted_wedges(svg)
        assert len(wedges) >= 64, f"only {len(wedges)} wedges — that is banding"

    def test_the_emitted_colour_follows_the_declared_angle(self):
        """Sampled a couple of degrees INSIDE a wedge, not on its boundary: the
        seam overlap means a boundary angle sits in two wedges and the later one
        wins, which is a fact about paint order rather than about the sweep."""
        svg, _ = _render(SIMPLE)
        wedges = _emitted_wedges(svg)
        assert _rgb(_fill_at(wedges, 2))[0] > 250      # red at the top
        assert _rgb(_fill_at(wedges, 182))[1] > 250    # green at the bottom
        assert _rgb(_fill_at(wedges, 182))[0] < 5

    def test_a_user_space_centre_is_honoured_not_read_as_a_percentage(self):
        """`at: [100, 100]` is the middle of a 200x200 page, not `cx="100%"`."""
        svg, _ = _render({**SIMPLE, "at": [100.0, 100.0]})
        assert 'cx="100%"' not in svg
        wedges = _emitted_wedges(svg)
        assert wedges, "no fan emitted"
        assert wedges[0]["centre"] == (100.0, 100.0)

    def test_the_from_angle_rotates_the_emitted_sweep(self):
        turned, _ = _render({**SIMPLE, "from": "180deg"})
        wedges = _emitted_wedges(turned)
        assert _rgb(_fill_at(wedges, 182))[0] > 250    # red now at the bottom
        assert _rgb(_fill_at(wedges, 2))[1] > 250      # green at the top

    def test_it_works_as_a_stroke_paint_too(self):
        """`vitreous.fg.yaml` strokes with a conic; a fill-only fix is half a fix."""
        svg, kinds = _render(SIMPLE, prop="stroke")
        assert "gradient_conic_fallback" not in kinds
        assert re.search(r'stroke="url\(#[\w-]+\)"', svg), svg[:400]

    def test_stop_alpha_reaches_the_markup(self):
        spec = {"kind": "conic", "stops": [
            {"color": RED, "position": "0%", "opacity": 0.0},
            {"color": RED, "position": "100%", "opacity": 1.0},
        ]}
        svg, _ = _render(spec)
        assert 'fill-opacity="' in svg

    def test_a_conic_with_no_stops_paints_nothing_and_does_not_crash(self):
        """Degenerate input reached a paint server that used to be an empty
        `<radialGradient>`. It must stay non-fatal."""
        svg, _ = _render({"kind": "conic"})
        assert "<svg" in svg
        assert _emitted_wedges(svg) == []

    def test_a_single_stop_conic_is_a_flat_colour(self):
        svg, _ = _render({"kind": "conic", "stops": [{"color": RED, "position": "0%"}]})
        assert {w["fill"] for w in _emitted_wedges(svg)} == {RED}

    def test_repeating_reaches_the_markup(self):
        once, _ = _render({"kind": "conic", "stops": [
            {"color": RED, "position": "0%"}, {"color": BLUE, "position": "25%"}]})
        many, _ = _render({"kind": "conic", "repeating": True, "stops": [
            {"color": RED, "position": "0%"}, {"color": BLUE, "position": "25%"}]})
        assert _fill_at(_emitted_wedges(once), 180) == BLUE     # clamped
        assert _fill_at(_emitted_wedges(many), 180) != BLUE     # ramp restarted

    def test_a_named_colour_degrades_without_inventing_a_colour(self):
        """A stop may hold a CSS name the resolver passes through untouched.
        The fan must fall back to whole endpoints rather than interpolating
        toward a colour the document never declared.

        (`currentColor` is NOT such a case — the resolver maps it to `#222`, so
        it interpolates like any other hex, which is right.)"""
        svg, _ = _render({"kind": "conic", "stops": [
            {"color": "rebeccapurple", "position": "0%"},
            {"color": BLUE, "position": "100%"}]})
        painted = {w["fill"] for w in _emitted_wedges(svg)}
        assert painted <= {"rebeccapurple", BLUE}, painted

    def test_a_conic_mask_still_resolves(self):
        """`Renderer` accepts conic in `style.mask` too — a different call path
        into the same painter method."""
        doc = {
            "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
            "title": "mask",
            "pages": [{
                "mode": "page", "id": "p1",
                "canvas": {"size": [200, 200], "units": "px"},
                "rendering": {"coordinate_mode": "absolute"},
                "layers": [{"id": "main", "z": 0, "objects": [
                    {"type": "rect", "id": "r1", "box": [0, 0, 200, 200],
                     "style": {"fill": "#888888", "mask": SIMPLE}},
                ]}],
            }],
        }
        solved = normalize_doc(doc)
        renderer = Renderer(solved, str(HERE))
        svg = "".join(s for p in solved["pages"] for s in renderer.render_page(p))
        assert "<mask" in svg
        assert "gradient_conic_fallback" not in [
            w.get("kind") for w in renderer.diagnostics.get("warnings") or []]

    def test_the_page_size_reaches_the_painter_for_a_user_space_sweep(self):
        """The tile must cover the page. Sized from the centre alone it would
        repeat across a page whose centre sits near the origin."""
        svg, _ = _render({**SIMPLE, "at": [2.0, 2.0]})
        tile = re.search(r'<pattern[^>]*patternUnits="userSpaceOnUse"[^>]*>', svg)
        assert tile, "expected a user-space tile for an out-of-fraction centre"
        assert 'width="200"' in tile.group(0) and 'height="200"' in tile.group(0)

    def test_linear_and_radial_gradients_are_untouched(self):
        """The fix must not reach a gradient kind that was already correct."""
        linear, _ = _render({"kind": "linear", "angle": 90,
                             "stops": [{"color": RED, "position": "0%"},
                                       {"color": BLUE, "position": "100%"}]})
        assert "<linearGradient" in linear
        radial, _ = _render({"kind": "radial",
                             "stops": [{"color": RED, "position": "0%"},
                                       {"color": BLUE, "position": "100%"}]})
        assert "<radialGradient" in radial
