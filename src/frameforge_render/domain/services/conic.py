"""Conic gradients, synthesised — the angular sweep SVG has no primitive for.

WHY THIS EXISTS
---------------
SVG defines two paint servers that interpolate colour, `<linearGradient>` and
`<radialGradient>`, and neither is conic. The painter's response used to be to
emit a `<radialGradient>` and warn that it had::

    conic gradient approximated as a radial gradient in the SVG proxy
    (no native SVG conic primitive); verify against the raster

A radial gradient is not a coarse conic — it is a different function. Conic
colour varies with the ANGLE around a centre; radial colour varies with the
DISTANCE from one. A document asking for a colour wheel got concentric rings.
The warning was honest about the substitution and did nothing about the pixels.

So the sweep is built instead of borrowed: subdivide the turn into wedges and
give each the colour the declared stops reach at its angle. The painter renders
that fan into a `<pattern>`, which IS a paint server, so a conic can fill or
stroke anything a gradient could.

THE ANGLE CONVENTION
--------------------
CSS `conic-gradient`: **0 degrees points up, and the sweep runs clockwise.**
SVG's y axis points down, so the point at angle t and radius r sits at
`(cx + r*sin t, cy - r*cos t)` — the same mapping `SvgPainter._gradient_geometry`
already uses for a linear gradient's `angle`.

WHERE EACH WEDGE'S COLOUR IS SAMPLED
------------------------------------
At its **start** angle, not its midpoint. Midpoint sampling is marginally more
accurate on average and makes every stop boundary slightly wrong: a ramp
declared to be exactly `#ff0000` at 0deg renders 254 instead. Start sampling
puts the declared colour exactly where the document declared it, and pays for it
only in the final wedge, which stops one segment short of the closing stop. At
the default 96 segments that is 3.75 degrees of a turn.

PURITY
------
No SVG, no model dicts, no colour tokens. The painter resolves stop colours
through its ColorResolver and hands this module plain strings, so the whole
angular/interpolation contract is testable without rendering anything
(`tests/test_conic_gradient.py`).
"""
from __future__ import annotations

from typing import NamedTuple

#: Wedges per turn. Coarse enough to keep the emitted `<pattern>` small, fine
#: enough that the bands are not the thing you see: 96 wedges is 3.75 degrees
#: each. Raising it costs roughly 60 bytes per wedge per conic paint.
DEFAULT_SEGMENTS = 96


class ConicStop(NamedTuple):
    """One declared stop: `position` is a fraction of the turn (0..1)."""
    position: float
    color: str
    alpha: float = 1.0


class ConicWedge(NamedTuple):
    """One emitted segment of the fan, in degrees clockwise from up."""
    start_deg: float
    end_deg: float
    color: str
    alpha: float


def parse_color(value) -> tuple[int, int, int, int] | None:
    """`#rgb` / `#rgba` / `#rrggbb` / `#rrggbbaa` to (r, g, b, a), else None.

    Declining is deliberate and load-bearing. A stop may legitimately hold a
    named colour, `currentColor`, `rgb(...)`, or a `url(#...)` reference this
    module has no business guessing at; interpolating a guess would invent
    colours the document never declared. Callers fall back to an endpoint.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text.startswith("#"):
        return None
    digits = text[1:]
    if len(digits) not in (3, 4, 6, 8):
        return None
    try:
        parts = ([int(c * 2, 16) for c in digits] if len(digits) in (3, 4)
                 else [int(digits[i:i + 2], 16) for i in range(0, len(digits), 2)])
    except ValueError:
        return None
    if len(parts) == 3:
        parts.append(255)
    return parts[0], parts[1], parts[2], parts[3]


def _format_color(r: int, g: int, b: int, a: int) -> str:
    body = f"#{r:02x}{g:02x}{b:02x}"
    return body if a >= 255 else f"{body}{a:02x}"


def mix_color(c0: str, c1: str, t: float) -> str:
    """`c0` to `c1` at `t` in 0..1, componentwise in sRGB.

    An endpoint is returned VERBATIM at t=0 and t=1 so a colour that round-trips
    through this function is byte-identical to the one the document declared.
    When either endpoint is not readable hex, the nearer endpoint is returned
    whole rather than interpolated — see `parse_color`.
    """
    if t <= 0.0:
        return c0
    if t >= 1.0:
        return c1
    a, b = parse_color(c0), parse_color(c1)
    if a is None or b is None:
        return c0 if t < 0.5 else c1
    return _format_color(*(int(x + (y - x) * t + 0.5) for x, y in zip(a, b)))


def _sample(stops: list[ConicStop], fraction: float) -> tuple[str, float]:
    """The (colour, alpha) the ramp reaches at `fraction` of the turn.

    Outside the declared ramp the endpoints are CLAMPED, which is what CSS does
    — a ramp from 25% to 75% paints its first colour across everything before it
    and its last across everything after, rather than wrapping around.
    """
    if fraction <= stops[0].position:
        return stops[0].color, stops[0].alpha
    if fraction >= stops[-1].position:
        return stops[-1].color, stops[-1].alpha
    for lo, hi in zip(stops, stops[1:]):
        if lo.position <= fraction <= hi.position:
            span = hi.position - lo.position
            t = 0.0 if span <= 0 else (fraction - lo.position) / span
            return mix_color(lo.color, hi.color, t), lo.alpha + (hi.alpha - lo.alpha) * t
    return stops[-1].color, stops[-1].alpha


def conic_wedges(stops, *, start_deg: float = 0.0,
                 segments: int = DEFAULT_SEGMENTS,
                 repeating: bool = False) -> list[ConicWedge]:
    """The declared stops as a fan of `segments` wedges covering one full turn.

    `start_deg` offsets the whole sweep (CSS `from <angle>`); the returned
    angles carry the offset, so the fan spans `start_deg .. start_deg + 360`.

    `repeating` tiles the declared ramp around the turn instead of clamping it
    (CSS `repeating-conic-gradient`): a ramp declared over the first quarter
    paints four times rather than once plus three quarters of flat colour.

    An empty `stops` yields an empty fan — the caller has nothing to paint and
    should fall back to a solid colour rather than emit an empty paint server.
    """
    ordered = sorted((s for s in stops if isinstance(s.color, str) and s.color),
                     key=lambda s: s.position)
    if not ordered or segments < 1:
        return []
    first, last = ordered[0].position, ordered[-1].position
    span = last - first
    step = 360.0 / segments
    out: list[ConicWedge] = []
    for i in range(segments):
        fraction = i / segments
        if repeating and span > 0:
            fraction = first + (fraction - first) % span
        color, alpha = _sample(ordered, fraction)
        out.append(ConicWedge(start_deg=start_deg + i * step,
                              end_deg=start_deg + (i + 1) * step,
                              color=color, alpha=alpha))
    return out
