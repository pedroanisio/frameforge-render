"""Human-legibility signals — "the render succeeded, but nobody can read it".

FrameForge already reports what a render *lost*: clipped text (``truncations``),
provable layout overflow (``overflow``), accidental ink overlap (``collisions``).
This module reports the other failure mode — content that was rendered
faithfully and is still unreadable:

  * ``type-too-small``          type below the legible floor for the page;
  * ``low-contrast``            text fails WCAG 2.1 SC 1.4.3 against the ink
                                actually painted behind it;
  * ``contrast-unverified``     a backdrop the pass refuses to guess at;
  * ``measure-too-long/short``  line length outside the trackable range;
  * ``leading-too-tight``       successive baselines too close to separate;
  * ``print-scale-mismatch``    the canvas exports at a different physical size
                                than its name suggests.

DRIFT-PROOF BY CONSTRUCTION
---------------------------
Every check reads the **emitted SVG**, not the model — the same sink the design
audit uses (``rendering.application.audit``). A feature added later that draws
text is measured with no new instrumentation here, because it must pass through
``<text>``/``<tspan>`` to be seen at all.

THE UNIT PROBLEM (why type size is judged as a fraction of the page)
-------------------------------------------------------------------
A canvas unit has no fixed physical meaning. The same "10" is 10 pt on a
595x842 points-based canvas and 7.5 pt on a 794x1123 CSS-pixel canvas — and an
authoring agent that conflates the two ships a document ~25% smaller than
intended. The only dpi-independent statement is proportional: *this glyph is
1/N of the page width*. That is the gate. The pt equivalent is reported in
``basis`` for the SVG->PDF export path, where one canvas unit is 0.75 pt
(CairoSVG ``svg2pdf(dpi=96)``, pinned in ``frameforge.mcp.pipeline._export_pdf``;
measured: a 595x842 canvas yields a 446.2x631.5 pt page).

NO GUESSING (PALS's Law)
------------------------
A backdrop that cannot be resolved — a transform in scope, a gradient/pattern
paint, an unknown colour keyword — is never assumed to be white. It is counted
and reported as ``contrast-unverified`` so the gap is visible rather than
silently scored as a pass.

The wire form is ``to_dict()`` (JSON-safe dicts inside
``diagnostics["legibility"]``); ``from_dict`` restores the typed value.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Optional

__all__ = [
    "LegibilityPolicy",
    "LegibilitySignal",
    "assess_pages",
    "contrast_coverage",
]


# --------------------------------------------------------------------------- #
#  Policy — every threshold explicit, sourced, and overridable                #
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LegibilityPolicy:
    """Thresholds for the legibility gate.

    The contrast numbers are normative (W3C WCAG 2.1 SC 1.4.3,
    https://www.w3.org/TR/WCAG21/#contrast-minimum). The measure range follows
    Bringhurst, *The Elements of Typographic Style*, 2.1.2 (45-75 characters,
    66 as the satisfactory single-column line); the gate's bounds are set wider
    than the ideal so only genuinely untrackable lines are flagged.

    The type-size fractions are a FrameForge convention, not a standard: 1/70
    of the page width reproduces ~8.5 pt on ISO A4 and ~27 px on a 1920-wide
    deck, which are the conventional floors for those media. Operators who set
    a house minimum should override them rather than argue with the default.
    """

    #: warn below this fraction of the page width
    min_size_fraction: float = 1 / 70
    #: escalate to error below this fraction of the page width
    hard_size_fraction: float = 1 / 95
    #: WCAG 2.1 SC 1.4.3 minimum for normal text
    contrast_normal: float = 4.5
    #: WCAG 2.1 SC 1.4.3 minimum for large text
    contrast_large: float = 3.0
    #: WCAG "large text" floor in CSS px (18 pt = 24 px)
    large_px: float = 24.0
    #: WCAG "large text" floor in CSS px when bold (14 pt = 18.66 px)
    large_bold_px: float = 18.66
    #: font-weight at or above which text counts as bold
    bold_weight: int = 700
    #: warn above this many characters per line (multi-line text only)
    max_measure_ch: float = 100.0
    #: warn below this many characters per line (prose-like runs only)
    min_measure_ch: float = 25.0
    #: JUSTIFIED TYPE IS HELD WIDER, and for a different reason.
    #:
    #: `min_measure_ch` encodes Bringhurst's READABILITY band: can the eye track
    #: the line? Justification adds an independent constraint Bringhurst does not
    #: cover — are there enough word gaps to absorb the slack without the spacing
    #: becoming visible? A 30-character justified column is perfectly trackable
    #: and still wrong: too few gaps share the stretch, each opens far, and the
    #: block grows rivers.
    #:
    #: "A minimum of about 40 to 50 characters per line (or 8 to 10 words, or
    #:  more, in an average line) is required to create a consistent texture in
    #:  a block of justified type."  — The Art of Type and Typography
    #:
    #: 45 is the midpoint, and it coincides with the bottom of Bringhurst's own
    #: 45-75 satisfactory range, so the two authorities agree at the boundary.
    min_measure_justified_ch: float = 45.0
    #: MEASURE IS A PROSE RULE. Bringhurst's band describes *continuous copy*;
    #: a speech balloon, a calendar cell or a two-line callout set to a few
    #: short lines is correct by design, and reporting it as "too short" is
    #: noise. A run must clear BOTH of these to be judged as running prose.
    #: (`measure-too-long` is deliberately NOT gated: a line too long to track
    #: is a defect whether or not the run is continuous copy.)
    #:
    #: 120 characters is ~2.7x Bringhurst's 45-character working minimum: enough
    #: text that the run reads as a paragraph rather than a label. Measured over
    #: the committed corpus this keeps every starved prose column and drops the
    #: comic balloons and calendar cells that were the rule's only other hits.
    prose_min_lines: int = 3
    prose_min_chars: int = 120
    #: warn below this baseline-to-baseline distance, in ems
    min_leading_em: float = 1.15
    #: SVG canvas unit -> PostScript point, on the CairoSVG dpi=96 export path
    pt_per_unit: float = 0.75


DEFAULT_POLICY = LegibilityPolicy()


# --------------------------------------------------------------------------- #
#  Signal                                                                     #
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LegibilitySignal:
    """One provable readability failure, measured on the emitted SVG.

    Fields:
      * ``page``      — 1-based page index within the rendered set.
      * ``code``      — the failing check (see the module docstring).
      * ``level``     — ``"error"`` (unreadable), ``"warn"`` (below the floor),
        or ``"info"`` (worth knowing; never nags the render warning).
      * ``value`` / ``threshold`` / ``unit`` — the measurement, what it had to
        beat, and the scale it is stated in.
      * ``count``     — how many text runs share this exact signal (signals are
        aggregated per page and per offending value, so a page of 400 captions
        is one line of feedback, not 400).
      * ``detail``    — a short head of an offending run, for locating it.
      * ``basis``     — how the number was arrived at, including the physical
        equivalent where one is defensible.
      * ``total``     — the denominator ``count`` was measured against, when one
        exists (``None`` otherwise). ``contrast-unverified`` sets it to every
        contrast subject on the page, so a consumer can state coverage as
        ``1 - count/total`` without parsing prose out of ``basis``.
    """

    page: Optional[int]
    code: str
    level: str
    value: float
    threshold: float
    unit: str
    count: int = 1
    detail: str = ""
    basis: str = ""
    # Additive since 1.1.0. Appended last so existing positional construction
    # keeps its meaning, and `from_dict` tolerates payloads written before it.
    total: Optional[int] = None

    def to_dict(self) -> dict[str, Any]:
        """The JSON-safe wire form used in ``diagnostics["legibility"]``."""
        return {
            "page": self.page,
            "code": self.code,
            "level": self.level,
            "value": float(self.value),
            "threshold": float(self.threshold),
            "unit": self.unit,
            "count": int(self.count),
            "detail": self.detail,
            "basis": self.basis,
            "total": None if self.total is None else int(self.total),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LegibilitySignal":
        """Restore a typed signal from its ``to_dict`` wire form."""
        return cls(
            page=data.get("page"),
            code=str(data.get("code", "")),
            level=str(data.get("level", "")),
            value=float(data.get("value", 0.0)),
            threshold=float(data.get("threshold", 0.0)),
            unit=str(data.get("unit", "")),
            count=int(data.get("count", 1)),
            detail=str(data.get("detail", "")),
            basis=str(data.get("basis", "")),
            total=(None if data.get("total") is None else int(data["total"])),
        )


# --------------------------------------------------------------------------- #
#  SVG reading (the drift-proof sink)                                         #
# --------------------------------------------------------------------------- #
_TOKEN = re.compile(r"<(/?)([A-Za-z][\w:-]*)\b([^>]*?)(/?)>", re.S)
_ATTR = re.compile(r'([\w:-]+)\s*=\s*"([^"]*)"')
_NUM = re.compile(r"-?(?:\d+\.?\d*|\.\d+)")
_ENTITY = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'"}

# The colour keywords the renderer itself emits (page ground, default inks) plus
# the CSS basic set. Anything outside this map is UNRESOLVED, never guessed.
_KEYWORDS = {
    "white": "#ffffff", "black": "#000000", "silver": "#c0c0c0",
    "gray": "#808080", "grey": "#808080", "red": "#ff0000", "maroon": "#800000",
    "yellow": "#ffff00", "olive": "#808000", "lime": "#00ff00",
    "green": "#008000", "aqua": "#00ffff", "cyan": "#00ffff", "teal": "#008080",
    "blue": "#0000ff", "navy": "#000080", "fuchsia": "#ff00ff",
    "magenta": "#ff00ff", "purple": "#800080", "orange": "#ffa500",
}
# Inherited presentation properties this pass cares about.
_INHERITED = ("font-size", "fill", "font-weight", "fill-opacity", "opacity")


def _decls(attr_str: str) -> dict[str, str]:
    """Presentation attributes and ``style=""`` declarations as one map
    (style wins, mirroring CSS)."""
    props: dict[str, str] = {}
    for key, value in _ATTR.findall(attr_str):
        if key == "style":
            for decl in value.split(";"):
                if ":" in decl:
                    pk, pv = decl.split(":", 1)
                    props[pk.strip().lower()] = pv.strip()
        else:
            props[key.strip().lower()] = value.strip()
    return props


def _num(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value is None:
        return default
    match = _NUM.search(str(value))
    return float(match.group()) if match else default


def _unescape(text: str) -> str:
    for entity, char in _ENTITY.items():
        text = text.replace(entity, char)
    return text


#: ``rgb(...)`` / ``rgba(...)`` / ``hsl(...)`` / ``hsla(...)``, in either the
#: comma form or the modern space+slash form.
_FUNC = re.compile(r"^(rgba?|hsla?)\(([^)]*)\)$")


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _channel(token: str) -> Optional[float]:
    """One 0-255 colour channel from ``20`` or ``7.8%``, clamped. None if junk."""
    token = token.strip()
    if not token:
        return None
    try:
        if token.endswith("%"):
            return _clamp(float(token[:-1]) * 255.0 / 100.0, 0.0, 255.0)
        return _clamp(float(token), 0.0, 255.0)
    except ValueError:
        return None


def _alpha(token: str) -> Optional[float]:
    """An alpha from ``0.55`` or ``55%``, clamped to 0-1. None if junk."""
    token = token.strip()
    if not token:
        return None
    try:
        if token.endswith("%"):
            return _clamp(float(token[:-1]) / 100.0, 0.0, 1.0)
        return _clamp(float(token), 0.0, 1.0)
    except ValueError:
        return None


def _hsl_to_rgb(h: float, s: float, lightness: float) -> tuple[int, int, int]:
    """CSS Color 3 HSL -> RGB. ``h`` in degrees, ``s``/``lightness`` in 0-1."""
    hue = (h % 360.0) / 360.0
    if s == 0.0:
        level = round(lightness * 255)
        return level, level, level
    q = (lightness * (1 + s) if lightness < 0.5
         else lightness + s - lightness * s)
    p = 2 * lightness - q

    def component(t: float) -> int:
        t %= 1.0
        if t < 1 / 6:
            value = p + (q - p) * 6 * t
        elif t < 1 / 2:
            value = q
        elif t < 2 / 3:
            value = p + (q - p) * (2 / 3 - t) * 6
        else:
            value = p
        return round(_clamp(value, 0.0, 1.0) * 255)

    return component(hue + 1 / 3), component(hue), component(hue - 1 / 3)


def _rgba(color: Optional[str]) -> Optional[tuple[tuple[int, int, int], float]]:
    """A colour as ``((r, g, b), alpha)``, or None when it does not resolve.

    Accepts ``#rgb`` / ``#rgba`` / ``#rrggbb`` / ``#rrggbbaa``, the basic CSS
    keywords, and the ``rgb()``/``rgba()``/``hsl()``/``hsla()`` functional forms
    the renderer actually emits. Anything else is *unresolved* — and every
    caller must treat that as unknown rather than substituting a default
    (PALS's Law).
    """
    if not color:
        return None
    value = str(color).strip().lower()
    value = _KEYWORDS.get(value, value)

    if value.startswith("#"):
        digits = value[1:]
        if len(digits) in (3, 4):
            digits = "".join(c * 2 for c in digits)
        if len(digits) not in (6, 8) or any(c not in "0123456789abcdef"
                                            for c in digits):
            return None
        rgb = (int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16))
        alpha = int(digits[6:8], 16) / 255.0 if len(digits) == 8 else 1.0
        return rgb, alpha

    match = _FUNC.match(value)
    if match is None:
        return None
    name, body = match.group(1), match.group(2)
    parts = [p for p in body.replace(",", " ").replace("/", " ").split() if p]
    if len(parts) not in (3, 4):
        return None
    alpha = 1.0 if len(parts) == 3 else _alpha(parts[3])
    if alpha is None:
        return None

    if name.startswith("rgb"):
        channels = [_channel(p) for p in parts[:3]]
        if any(c is None for c in channels):
            return None
        return (round(channels[0]), round(channels[1]), round(channels[2])), alpha  # type: ignore[arg-type]

    try:
        hue = float(parts[0].removesuffix("deg"))
    except ValueError:
        return None
    saturation, lightness = _alpha(parts[1]), _alpha(parts[2])
    if saturation is None or lightness is None:
        return None
    return _hsl_to_rgb(hue, saturation, lightness), alpha


def _rgb(color: Optional[str]) -> Optional[tuple[int, int, int]]:
    """The RGB of a colour, ignoring its alpha. None means *unresolved*."""
    resolved = _rgba(color)
    return None if resolved is None else resolved[0]


def _luminance(rgb: tuple[int, int, int]) -> float:
    """WCAG 2.1 relative luminance
    (https://www.w3.org/TR/WCAG21/#dfn-relative-luminance)."""
    def linear(channel: int) -> float:
        c = channel / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b)


def _contrast(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    """WCAG 2.1 contrast ratio, 1.0-21.0
    (https://www.w3.org/TR/WCAG21/#dfn-contrast-ratio)."""
    lf, lb = _luminance(fg), _luminance(bg)
    lighter, darker = max(lf, lb), min(lf, lb)
    return (lighter + 0.05) / (darker + 0.05)


def _over(fg: tuple[int, int, int], bg: tuple[int, int, int],
          alpha: float) -> tuple[int, int, int]:
    """Source-over composite — a translucent ink is judged at the colour the
    reader actually sees, not at its nominal value."""
    if alpha >= 1.0:
        return fg
    return tuple(round(f * alpha + b * (1 - alpha)) for f, b in zip(fg, bg))  # type: ignore[return-value]


@dataclass(frozen=True)
class _Rect:
    x: float
    y: float
    w: float
    h: float
    rgb: Optional[tuple[int, int, int]]
    resolved: bool
    #: Does this rect put ANY ink on the page? A `fill="none"` frame does not,
    #: so it cannot hide what is under it; a gradient ground does, so it must
    #: stop the backdrop search even though the pass cannot name its colour.
    #: This distinction is the whole difference between an honest "unverified"
    #: and a silently suppressed contrast failure.
    paints: bool = True

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x <= self.x + self.w and self.y <= y <= self.y + self.h


@dataclass(frozen=True)
class _Line:
    """One LAID LINE — not one ``<tspan>``.

    A single justified line is emitted as several inline ``<tspan>``s when the
    author styled words inside it (an italic term, a coloured lead-in). Those
    continuation spans carry no ``x``/``y``/``dy``, so they are appended to the
    line in progress instead of starting a new one; treating each as its own
    line would report a paragraph's measure as a handful of characters.
    """
    text: str
    x: float
    y: float
    dy: Optional[float]
    size: float
    fill: Optional[str]
    weight: str
    opacity: float
    #: True when the painter marked this line as flushed to its column — either
    #: `word-spacing` (slack divided over the word gaps, the normal mechanism)
    #: or `textLength`/`lengthAdjust` (the fallback for a line with no gap).
    #: Read off the EMITTED markup, never guessed from geometry.
    justified: bool = False


@dataclass(frozen=True)
class _Run:
    """One ``<text>`` element as read off the SVG.

    ``lines`` are the laid lines; ``inline`` holds differently-inked spans
    within those lines, which are their own contrast subjects (a grey lead-in
    inside dark body copy fails on its own) but are not separate lines for the
    measure and leading checks.
    """
    lines: tuple[_Line, ...]
    inline: tuple[_Line, ...]
    transformed: bool
    backdrops: tuple[_Rect, ...]


#: Every function in an SVG ``transform`` list, as (name, arguments).
_TRANSFORM_FN = re.compile(r"([A-Za-z]+)\s*\(([^)]*)\)")

#: Container elements that open an inheritance (and transform) scope.
_CONTAINERS = ("g", "svg", "a", "defs", "clippath", "mask", "pattern",
               "lineargradient", "radialgradient", "symbol", "marker")


def _translation_of(value: Optional[str]) -> Optional[tuple[float, float]]:
    """The pure translation a ``transform`` describes, or None if it is not one.

    A ``translate()`` moves geometry without touching colour or containment, so
    the pass can apply it and keep scoring. Anything else — rotate, scale, skew,
    or a ``matrix()`` this deliberately does not try to decompose — returns None
    and the run is surrendered as unverified rather than scored at a guessed
    coordinate (PALS's Law).
    """
    if not value:
        return 0.0, 0.0
    dx = dy = 0.0
    seen = False
    for match in _TRANSFORM_FN.finditer(value):
        seen = True
        if match.group(1).strip().lower() != "translate":
            return None
        numbers = [float(n) for n in _NUM.findall(match.group(2))]
        if len(numbers) == 1:
            dx += numbers[0]
        elif len(numbers) == 2:
            dx += numbers[0]
            dy += numbers[1]
        else:
            return None
    return (dx, dy) if seen else (0.0, 0.0)


def _compose(current: Optional[tuple[float, float]],
             transform: Optional[str]) -> Optional[tuple[float, float]]:
    """Accumulate a child ``transform`` onto the translation already in scope.
    None is absorbing: once something unresolvable applies, so does everything
    nested inside it."""
    if current is None:
        return None
    step = _translation_of(transform)
    if step is None:
        return None
    return current[0] + step[0], current[1] + step[1]


def _parse_page(svg: str) -> tuple[float, float, list[_Run]]:
    """Read a page SVG into (width, height, text runs), with each run carrying
    the rects painted before it (painter's order = document order)."""
    width = height = 0.0
    rects: list[_Rect] = []
    runs: list[_Run] = []
    stack: list[dict[str, str]] = [{}]
    # The pure translation in scope, or None once an unresolvable transform
    # applies. Pushed and popped in lockstep with `stack`.
    offsets: list[Optional[tuple[float, float]]] = [(0.0, 0.0)]
    in_text: Optional[dict[str, Any]] = None
    pos = 0

    for token in _TOKEN.finditer(svg):
        closing, tag, attrs, self_closing = (
            token.group(1), token.group(2).lower(), token.group(3), token.group(4))

        # text content of the element that just closed / the span we are inside
        if in_text is not None and in_text.get("open_span") is not None:
            chunk = _unescape(svg[pos:token.start()])
            span = in_text["open_span"]
            if chunk.strip():
                if span["continuation"] and in_text["lines"]:
                    # an inline span mid-line: extend the line, keep its origin
                    # and the SMALLEST size/worst ink seen on it
                    last = in_text["lines"][-1]
                    in_text["lines"][-1] = _Line(
                        text=last.text + chunk, x=last.x, y=last.y, dy=last.dy,
                        size=min(last.size, span["size"]),
                        fill=last.fill, weight=last.weight, opacity=last.opacity,
                        justified=last.justified or bool(span.get("justified")))
                    if span["fill"] != last.fill:
                        # a differently-inked span is its own contrast subject
                        in_text["extra"].append(_Line(
                            text=chunk.strip(), x=last.x, y=last.y, dy=None,
                            size=span["size"], fill=span["fill"],
                            weight=span["weight"], opacity=span["opacity"]))
                else:
                    in_text["lines"].append(_Line(
                        text=chunk.strip(), x=span["x"], y=span["y"], dy=span["dy"],
                        size=span["size"], fill=span["fill"],
                        weight=span["weight"], opacity=span["opacity"],
                        justified=bool(span.get("justified"))))
            in_text["open_span"] = None
        pos = token.end()

        if closing:
            if tag in _CONTAINERS:
                if len(stack) > 1:
                    stack.pop()
                    offsets.pop()
            elif tag == "text" and in_text is not None:
                runs.append(_Run(
                    lines=tuple(in_text["lines"]),
                    inline=tuple(in_text["extra"]),
                    transformed=in_text["transformed"],
                    backdrops=tuple(rects),
                ))
                in_text = None
            continue

        props = _decls(attrs)
        inherited = dict(stack[-1])
        for key in _INHERITED:
            if key in props:
                inherited[key] = props[key]

        if tag == "svg" and width == 0.0:
            width = _num(props.get("width"), 0.0) or 0.0
            height = _num(props.get("height"), 0.0) or 0.0
            if not width:
                box = [float(v) for v in _NUM.findall(props.get("viewbox", ""))]
                if len(box) == 4:
                    width, height = box[2], box[3]

        if tag == "text":
            css = {k: v for k, v in inherited.items() if k in _INHERITED}
            # The translation in scope is BAKED INTO the coordinates here, so
            # every downstream containment test compares like with like.
            offset = _compose(offsets[-1], props.get("transform"))
            off_x, off_y = offset if offset is not None else (0.0, 0.0)
            in_text = {
                "css": css,
                "lines": [],
                "extra": [],
                "transformed": offset is None,
                "off": (off_x, off_y),
                "open_span": {"x": (_num(props.get("x"), 0.0) or 0.0) + off_x,
                              "y": (_num(props.get("y"), 0.0) or 0.0) + off_y,
                              "dy": _num(props.get("dy")),
                              "continuation": False,
                              "justified": _is_flushed(props),
                              **_style_of(css)},
                "y": (_num(props.get("y"), 0.0) or 0.0) + off_y,
                "x": (_num(props.get("x"), 0.0) or 0.0) + off_x,
            }
        elif tag == "tspan" and in_text is not None:
            dy = _num(props.get("dy"))
            base_y = in_text["lines"][-1].y if in_text["lines"] else in_text["y"]
            # SVG: a span WITHOUT its own x/y/dy flows inline — it continues the
            # current line rather than starting a new one.
            continuation = not ({"x", "y", "dy"} & set(props))
            span_css = {**in_text["css"],
                        **{k: props[k] for k in _INHERITED if k in props}}
            # An own x/y on the span is authored in the parent's coordinates,
            # so it takes the run's offset; `dy` is relative and must not.
            span_off_x, span_off_y = in_text["off"]
            own_x = _num(props.get("x"))
            own_y = _num(props.get("y"))
            in_text["open_span"] = {
                "x": (own_x + span_off_x) if own_x is not None else in_text["x"],
                "y": ((base_y + dy) if dy is not None
                      else (own_y + span_off_y) if own_y is not None else base_y),
                "dy": dy,
                "continuation": continuation,
                # The two shapes the painter emits for a flushed line.
                "justified": _is_flushed(props),
                **_style_of(span_css),
            }
        elif tag == "rect" and in_text is None:
            rects.append(_rect_of(props, inherited, width, height,
                                  _compose(offsets[-1], props.get("transform"))))

        if tag in _CONTAINERS and not self_closing:
            stack.append(inherited)
            offsets.append(_compose(offsets[-1], props.get("transform")))

    return width, height, runs


def _is_flushed(props: dict[str, str]) -> bool:
    """True when this span carries the painter's mark for a JUSTIFIED line.

    `props` is already `_decls(attrs)` — presentation attributes and `style=`
    declarations merged — so both mechanisms are visible here:

      * ``word-spacing`` — the slack divided over the line's word gaps, which is
        what the painter emits for any line that has a gap to give.
      * ``textLength`` / ``lengthAdjust`` — the fallback for a line with no word
        gap at all (one unbreakable token), where the glyph advance is the only
        lever left.

    Read off the emitted markup, never inferred from geometry: a line that
    happens to reach the column edge is not the same claim as a line the painter
    flushed there.
    """
    return ("word-spacing" in props
            or "textLength" in props or "textlength" in props
            or "lengthAdjust" in props or "lengthadjust" in props)


def _style_of(css: dict[str, str]) -> dict[str, Any]:
    """The four properties a legibility verdict needs, resolved from a CSS map."""
    return {
        "size": _num(css.get("font-size"), 16.0) or 16.0,
        "fill": css.get("fill", "#000000"),
        "weight": str(css.get("font-weight", "400")),
        "opacity": _opacity(css),
    }


def _opacity(props: dict[str, str]) -> float:
    alpha = 1.0
    for key in ("opacity", "fill-opacity"):
        value = _num(props.get(key))
        if value is not None:
            alpha *= max(0.0, min(1.0, value))
    return alpha


def _rect_of(props: dict[str, str], inherited: dict[str, str],
             page_w: float, page_h: float, offset: Optional[tuple[float, float]],
             ) -> _Rect:
    """A painted rect as a candidate backdrop. ``100%`` sizing (the renderer's
    page-ground rect) resolves against the canvas.

    ``offset`` is the accumulated pure translation in scope, or ``None`` when a
    transform the pass cannot reduce to a translation applies — in which case
    the rect's position is unknown, so it is treated as painting something
    unresolvable rather than being placed at a guessed coordinate.
    """
    def dim(key: str, full: float) -> float:
        raw = props.get(key, "0")
        if raw.strip().endswith("%"):
            return full * (_num(raw, 0.0) or 0.0) / 100.0
        return _num(raw, 0.0) or 0.0

    fill = props.get("fill", inherited.get("fill"))
    ink = _rgba(fill)

    # Does it put ink down at all? `fill="none"`, an empty fill, and an absent
    # fill on a rect the renderer stroked all paint NOTHING.
    paints = fill not in (None, "none", "")

    alpha = _opacity({**inherited, **props}) * (ink[1] if ink else 1.0)
    resolved = (
        paints
        and ink is not None
        and offset is not None
        and alpha >= 1.0            # a scrim is not the colour beneath it
    )
    dx, dy = offset if offset is not None else (0.0, 0.0)
    return _Rect(
        x=dim("x", page_w) + dx, y=dim("y", page_h) + dy,
        w=dim("width", page_w), h=dim("height", page_h),
        rgb=ink[0] if resolved and ink else None,
        resolved=resolved,
        paints=paints,
    )


def _backdrop(run: _Run, line: _Line) -> tuple[Optional[tuple[int, int, int]], bool]:
    """The ink behind a line: the topmost rect painted before this text whose
    box contains the baseline anchor. Returns ``(rgb, resolved)`` — an occluding
    but unresolvable ground yields ``(None, False)``, never a substituted white.

    Walking top-down, a covering rect ends the search in one of two ways:

    * it resolves to a colour   -> that is the ground, score against it;
    * it paints something the pass cannot name (gradient, pattern, scrim,
      unknown keyword) -> refuse, because scoring against a lower rect would
      judge text against a ground the reader never sees.

    A rect that paints NOTHING (``fill="none"``, an empty or absent fill) is
    neither: it is transparent to the search and the walk continues beneath it.
    Treating those as occluders silently downgraded real contrast failures to
    ``contrast-unverified`` wherever an unfilled frame happened to overlap.
    """
    if run.transformed:
        return None, False
    for rect in reversed(run.backdrops):
        if rect.w <= 0 or rect.h <= 0:
            continue
        if not rect.contains(line.x, line.y):
            continue
        if rect.resolved:
            return rect.rgb, True
        if rect.paints:
            return None, False
        # paints nothing — see straight through it
    return None, False


# --------------------------------------------------------------------------- #
#  Standard sheets (for the physical-scale note)                              #
# --------------------------------------------------------------------------- #
#: nominal trim sizes in inches, for naming a canvas' real export size
_SHEETS_IN = {
    "ISO A3": (11.693, 16.535), "ISO A4": (8.268, 11.693), "ISO A5": (5.827, 8.268),
    "US Letter": (8.5, 11.0), "US Legal": (8.5, 14.0), "US Tabloid": (11.0, 17.0),
}
#: canvas sizes FrameForge presets emit in POINTS, with the paper they are named
#: after — the source of the "my body text is 25% too small" class of bug.
_POINT_PRESETS = {
    (842.0, 1191.0): "ISO A3", (595.0, 842.0): "ISO A4", (419.5, 595.3): "ISO A5",
    (612.0, 792.0): "US Letter", (612.0, 1008.0): "US Legal",
    (792.0, 1224.0): "US Tabloid",
}


def _sheet_note(w: float, h: float, policy: LegibilityPolicy) -> Optional[LegibilitySignal]:
    """Name the page's real export size when the canvas is a points-based paper
    preset — those export ~25% smaller than the paper they are named after."""
    key = next((k for k in _POINT_PRESETS
                if abs(k[0] - w) < 0.6 and abs(k[1] - h) < 0.6), None)
    if key is None:
        return None
    named = _POINT_PRESETS[key]
    in_w = w * policy.pt_per_unit / 72.0
    in_h = h * policy.pt_per_unit / 72.0
    sheet_w, sheet_h = _SHEETS_IN[named]
    if abs(in_w - sheet_w) < sheet_w * 0.01:
        return None
    ratio = sheet_w / in_w if in_w else 0.0
    return LegibilitySignal(
        page=None,
        code="print-scale-mismatch",
        level="info",
        value=round(in_w, 2),
        threshold=round(sheet_w, 2),
        unit="in",
        detail=named,
        basis=(f"canvas {_g(w)}x{_g(h)} units exports to {in_w:.2f}x{in_h:.2f} in "
               f"through the SVG->PDF path (1 unit = {policy.pt_per_unit} pt), not "
               f"{named} ({sheet_w:.2f}x{sheet_h:.2f} in) — every size on this page "
               f"prints {ratio:.2f}x smaller than its number suggests; author the "
               f"canvas as {_g(w / policy.pt_per_unit)}x{_g(h / policy.pt_per_unit)} "
               f"units (or with explicit `units`) for true {named}"),
    )


def _g(value: float) -> str:
    return f"{value:g}"


# --------------------------------------------------------------------------- #
#  The gate                                                                   #
# --------------------------------------------------------------------------- #
def assess_pages(svg_pages: Iterable[str],
                 *, policy: Optional[LegibilityPolicy] = None) -> list[LegibilitySignal]:
    """Assess rendered page SVGs for human legibility.

    Returns the signals, most severe first, aggregated per page and per
    offending value so a page of 400 small captions is one line of feedback.
    An empty list means every readable-content check passed.
    """
    pol = policy or DEFAULT_POLICY
    signals: list[LegibilitySignal] = []
    seen_scale: set[tuple[float, float]] = set()

    for index, svg in enumerate(svg_pages, start=1):
        width, height, runs = _parse_page(svg)
        if width <= 0:
            continue
        if (width, height) not in seen_scale:
            seen_scale.add((width, height))
            note = _sheet_note(width, height, pol)
            if note is not None:
                signals.append(note)
        signals.extend(_assess_page(index, width, runs, pol))

    order = {"error": 0, "warn": 1, "info": 2}
    signals.sort(key=lambda s: (order.get(s.level, 3), s.code, s.page or 0))
    return signals


def _contrast_subjects(run: _Run) -> list[_Line]:
    """Every line on a run that a contrast verdict applies to.

    One definition, used by both the gate and :func:`contrast_coverage`, so the
    reported denominator can never drift from the population actually scored.
    Inline spans count: a grey lead-in inside dark body copy fails on its own.
    """
    return [line for line in run.lines + run.inline if line.text.strip()]


def contrast_coverage(svg_pages: Iterable[str], *,
                      policy: Optional[LegibilityPolicy] = None) -> dict[str, Any]:
    """How much of the type on these pages the contrast gate could actually score.

    The gate refuses to guess (PALS's Law), so a clean ``low-contrast`` result
    is only as strong as the fraction of text it was able to resolve a backdrop
    for. This states that fraction outright::

        >>> from frameforge_render.domain.services.legibility import contrast_coverage
        >>> contrast_coverage(svg_pages)          # doctest: +SKIP
        {'subjects': 6607, 'verified': 5431, 'unverified': 1176,
         'fraction': 0.822, 'pages': 185}

    ``fraction`` is 1.0 when every subject was scored, and 1.0 for a page with
    no text at all (nothing was left unverified). Use it to qualify an
    accessibility claim: "no contrast failures, 82% of type verified" is honest;
    "no contrast failures" alone is not.
    """
    pol = policy or DEFAULT_POLICY
    subjects = verified = 0
    pages = 0
    for svg in svg_pages:
        _width, _height, runs = _parse_page(svg)
        pages += 1
        for run in runs:
            for line in _contrast_subjects(run):
                subjects += 1
                background, resolved = _backdrop(run, line)
                if _rgba(line.fill) is not None and background is not None and resolved:
                    verified += 1
    return {
        "subjects": subjects,
        "verified": verified,
        "unverified": subjects - verified,
        "fraction": round(verified / subjects, 4) if subjects else 1.0,
        "pages": pages,
    }


def _assess_page(page: int, width: float, runs: list[_Run],
                 pol: LegibilityPolicy) -> list[LegibilitySignal]:
    small: dict[float, list[str]] = {}
    low: dict[tuple[float, float], list[str]] = {}
    unverified: list[str] = []
    long_measure: list[tuple[float, str]] = []
    short_measure: list[tuple[float, str]] = []
    short_justified: list[tuple[float, str]] = []
    tight: list[tuple[float, str]] = []
    subjects = 0          # every contrast subject on the page — the denominator

    for run in runs:
        text = " ".join(line.text for line in run.lines).strip()
        if not text:
            continue
        head = text[:48]

        # Type size and contrast are per SUBJECT — every laid line, plus every
        # differently-inked inline span, so a grey lead-in or a 6-unit
        # superscript inside otherwise healthy body copy is not averaged away.
        for line in _contrast_subjects(run):
            subject = line.text.strip()[:48] or head

            # --- type size (proportional; dpi-independent) ---
            if line.size / width < pol.min_size_fraction:
                small.setdefault(round(line.size, 3), []).append(subject)

            # --- contrast (WCAG 2.1 SC 1.4.3) ---
            subjects += 1
            ink = _rgba(line.fill)
            bg, resolved = _backdrop(run, line)
            if ink is None or bg is None or not resolved:
                if subject not in unverified:
                    unverified.append(subject)
                continue
            fg, ink_alpha = ink
            need = (pol.contrast_large if _is_large(line, pol)
                    else pol.contrast_normal)
            # A translucent ink is judged at the colour the reader sees. Alpha
            # can arrive as `fill-opacity`/`opacity` OR inside `rgba()`/`#rrggbbaa`,
            # and the two multiply.
            ratio = _contrast(_over(fg, bg, line.opacity * ink_alpha), bg)
            if ratio < need:
                low.setdefault((round(ratio, 2), need), []).append(subject)

        # --- measure and leading (multi-line text only) ---
        lines = [line for line in run.lines if line.text.strip()]
        if len(lines) >= 2:
            lengths = sorted(len(line.text) for line in lines)
            median = lengths[len(lengths) // 2]
            if median > pol.max_measure_ch:
                long_measure.append((float(median), head))
            elif median < pol.min_measure_ch and _is_prose(lines, pol):
                short_measure.append((float(median), head))
            # INDEPENDENT of the readability floor above: a justified run needs
            # enough word gaps to share its slack, and that threshold is wider.
            # Checked separately (not `elif`) because a very narrow justified
            # column fails BOTH, and they are two different findings.
            if (any(line.justified for line in lines)
                    and median < pol.min_measure_justified_ch
                    and _is_prose(lines, pol)):
                short_justified.append((float(median), head))
            leads = [line.dy for line in lines[1:] if line.dy]
            size = max((line.size for line in lines), default=0.0)
            if leads and size > 0:
                em = min(leads) / size
                if em < pol.min_leading_em:
                    tight.append((round(em, 3), head))

    out: list[LegibilitySignal] = []
    for size, heads in sorted(small.items()):
        fraction = size / width
        level = "error" if fraction < pol.hard_size_fraction else "warn"
        out.append(LegibilitySignal(
            page=page, code="type-too-small", level=level,
            value=round(size, 3), threshold=round(width * pol.min_size_fraction, 2),
            unit="canvas units", count=len(heads), detail=heads[0],
            basis=(f"{_g(size)} units on a {_g(width)}-unit-wide page = 1/{1/fraction:.0f} "
                   f"of the measure ({size * pol.pt_per_unit:.1f} pt if this page "
                   f"exports at {pol.pt_per_unit} pt/unit); the floor is "
                   f"1/{1/pol.min_size_fraction:.0f} "
                   f"(>= {width * pol.min_size_fraction:.1f} units)"),
        ))
    for (ratio, need), heads in sorted(low.items()):
        out.append(LegibilitySignal(
            page=page, code="low-contrast",
            level="error" if ratio < need / 1.5 else "warn",
            value=ratio, threshold=need, unit="contrast ratio",
            count=len(heads), detail=heads[0],
            basis=(f"{ratio:.2f}:1 against the ink painted behind it; WCAG 2.1 "
                   f"SC 1.4.3 requires {need}:1 "
                   f"({'large' if need == pol.contrast_large else 'normal'} text)"),
        ))
    if unverified:
        verified = max(0, subjects - len(unverified))
        pct = (100.0 * verified / subjects) if subjects else 0.0
        out.append(LegibilitySignal(
            page=page, code="contrast-unverified", level="info",
            value=float(len(unverified)), threshold=0.0, unit="runs",
            count=len(unverified), total=subjects, detail=unverified[0],
            basis=(f"{len(unverified)}/{subjects} contrast subjects on this page "
                   f"could not be scored ({pct:.0f}% verified): backdrop not "
                   "resolvable from the emitted SVG (a non-translate transform in "
                   "scope, a gradient/pattern/image ground, a translucent scrim, "
                   "or an unknown colour keyword); NOT scored as a pass — verify "
                   "these by eye or against the raster"),
        ))
    for values, code, unit, note in (
        (long_measure, "measure-too-long", "characters",
         f"longer than {pol.max_measure_ch:g} characters; the eye loses the "
         f"line return (Bringhurst 2.1.2 puts the satisfactory range at 45-75)"),
        (short_measure, "measure-too-short", "characters",
         f"shorter than {pol.min_measure_ch:g} characters; the rhythm breaks up "
         f"(Bringhurst 2.1.2 puts the satisfactory range at 45-75)"),
        (short_justified, "justified-measure-too-short", "characters",
         f"JUSTIFIED and shorter than {pol.min_measure_justified_ch:g} characters; "
         f"too few word gaps to absorb the slack, so the spacing opens visibly "
         f"and the block grows rivers — set it ragged or widen the column"),
        (tight, "leading-too-tight", "em",
         f"baseline-to-baseline below {pol.min_leading_em:g} em; ascenders and "
         f"descenders of adjacent lines collide"),
    ):
        if not values:
            continue
        worst_value, head = (max(values) if code == "measure-too-long" else min(values))
        threshold = (pol.max_measure_ch if code == "measure-too-long"
                     else pol.min_measure_justified_ch
                     if code == "justified-measure-too-short"
                     else pol.min_measure_ch if code == "measure-too-short"
                     else pol.min_leading_em)
        out.append(LegibilitySignal(
            page=page, code=code, level="warn", value=float(worst_value),
            threshold=float(threshold), unit=unit, count=len(values),
            detail=head, basis=f"{worst_value:g} {unit} — {note}",
        ))
    return out


def _is_prose(lines: list[_Line], pol: LegibilityPolicy) -> bool:
    """Is this run continuous copy, rather than a label or a speech balloon?

    ``measure-too-short`` encodes Bringhurst 2.1.2, which describes *running
    prose*. A caption, a calendar cell or a line of comic dialogue is short by
    design, and flagging it produced only noise on the committed corpus. A run
    qualifies only when it has enough lines AND enough total text to be read as
    a paragraph.
    """
    if len(lines) < pol.prose_min_lines:
        return False
    return sum(len(line.text) for line in lines) >= pol.prose_min_chars


def _is_large(line: _Line, pol: LegibilityPolicy) -> bool:
    """WCAG 2.1 "large scale" text: >= 18 pt, or >= 14 pt bold — expressed in
    CSS px, which is what a canvas unit is on the SVG path."""
    weight = _num(line.weight)
    bold = (weight is not None and weight >= pol.bold_weight) or \
        line.weight.strip().lower() in ("bold", "bolder")
    return line.size >= (pol.large_bold_px if bold else pol.large_px)
