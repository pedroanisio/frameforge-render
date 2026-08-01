"""SvgPainter — the SVG backend (a ScenePainter adapter).

All SVG string construction extracted verbatim from the monolithic Renderer in
tooling/render_fixtures.py (DDD migration, step 4): the per-page <defs>/id state,
gradient + clip registration, every element constructor (rect/ellipse/circle/
line/poly/path/image/text), grouping, and document assembly.

The builder (Renderer) now holds one of these and emits by calling its methods,
in the same document order as before — so the gradient/clip id sequence and the
exact byte output are unchanged. Colour-token dereference is delegated to the
injected ColorResolver (needed to emit gradient stops); no other token/style
knowledge lives here.
"""
from __future__ import annotations

import math

from frameforge_render.domain.geometry import esc, fnum, num
from frameforge_render.domain.services.conic import ConicStop, conic_wedges
from frameforge_render.domain.services.stroke_resolver import (
    DEFAULT_ARROW_MARKER, StrokeResolver)

# Arrowhead `<marker>` shapes. Kind names are the v2 marker refs the grammar
# allows for `arrow_start` / `arrow_end` (grammar/frameforge-v2-style.ebnf
# L190-191; glyph set in frameforge-v2.ebnf L631). Each entry is
# (path_d, viewBox, markerWidth, markerHeight, refX, refY, mode):
#   mode "fill"   — colour fill (solid arrowhead)
#   mode "hollow" — white fill + colour stroke (UML generalization/aggregation)
#   mode "open"   — colour stroke, no fill (open V)
_MARKER_SHAPES: dict[str, tuple[str, str, float, float, float, float, str]] = {
    "filled_triangle": ("M0,0 L8,2.5 L0,5 Z", "0 0 8 5", 8, 5, 8, 2.5, "fill"),
    "hollow_triangle": ("M0,0 L10,5 L0,10 Z", "0 0 10 10", 10, 10, 10, 5, "hollow"),
    "filled_diamond": ("M0,5 L6,0 L12,5 L6,10 Z", "0 0 12 10", 12, 10, 12, 5, "fill"),
    "hollow_diamond": ("M0,5 L6,0 L12,5 L6,10 Z", "0 0 12 10", 12, 10, 12, 5, "hollow"),
    "open_arrow": ("M0,0 L10,5 L0,10", "0 0 10 10", 10, 10, 10, 5, "open"),
}
_DEFAULT_MARKER = DEFAULT_ARROW_MARKER   # single default, defined in the domain


class SvgPainter:
    #: This backend composites shadow/glow/blur via SVG `<filter>` chains, so
    #: an effect is really rendered (the Renderer emits no unsupported-effect
    #: warning). Backends that cannot (TikZ) set this False so the loss is
    #: reported, never silent (#44 / #53).
    supports_filters = True

    def __init__(self, color_resolver, warn=None):
        self._color = color_resolver
        # Optional structured-warning sink: `warn(kind, message, **details)`.
        # The Renderer injects its diagnostics recorder; a bare painter stays
        # silent (None) so the adapter remains usable standalone.
        self._warn = warn
        self._gid = 0
        self._defs = []          # per-page <defs> entries (gradients, clip paths, markers, filters)
        self._ids: set[str] = set()                      # def ids allocated on this page
        self._markers: dict[tuple[str, str], str] = {}   # (kind, colour) -> marker id
        self._filters: dict[tuple, str] = {}             # effect signature -> filter id
        # The page's (width, height) when the builder knows it. Only the
        # synthesised conic sweep reads it — a page-covering `<pattern>` tile
        # has to be sized to the page, and a paint server registered before
        # `document()` has no other way to learn it. None keeps every existing
        # caller working; `_conic_centre` falls back to a centre-relative tile.
        self._page_size: tuple[float, float] | None = None

    # ---- per-page backend state ------------------------------------------- #
    def new_page(self, size=None):
        self._defs = []
        self._ids = set()
        self._markers = {}
        self._filters = {}
        self._page_size = (
            (float(size[0]), float(size[1]))
            if isinstance(size, (list, tuple)) and len(size) >= 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                    for v in size[:2]) else None)

    def has_def_id(self, def_id: str) -> bool:
        """True when this page has already allocated a `<defs>` entry with `def_id`.

        Used by the builder to flag string `mask`/`url(#...)` references that
        point at nothing (silent no-ops in the rendered SVG)."""
        return def_id in self._ids

    def _note_warning(self, kind, message, **details):
        if self._warn is not None:
            self._warn(kind, message, **details)

    # ---- small attribute / style helpers ---------------------------------- #
    @staticmethod
    def fill_attr(fill, fill_opacity=None, fill_rule=None):
        """The SVG `fill` attribute for a resolved paint value (None ⇒ 'none')."""
        attr = f' fill="{esc(fill)}"' if fill is not None else ' fill="none"'
        if fill_opacity is not None:
            attr += f' fill-opacity="{fnum(num(fill_opacity, 1))}"'
        if fill_rule:
            attr += f' fill-rule="{esc(fill_rule)}"'
        return attr

    @staticmethod
    def anchor(align):
        return {"center": "middle", "right": "end", "end": "middle"}.get(align, "start")

    # `white-space` (emitted in font_style) is CSS-Text/SVG2: Chromium honours it,
    # SVG 1.1 consumers do not. cairosvg — the `--to pdf` backend — therefore ran
    # XML whitespace processing and collapsed every authored run to one space, so
    # a monospace ledger kept its columns through `--to png` and lost them through
    # `--to pdf` from the IDENTICAL SVG. `xml:space="preserve"` is the SVG 1.1
    # mechanism every consumer implements; emit it on the text element (never on
    # the root, which would change the layout of every other text element).
    PRESERVING_WHITE_SPACE = ("pre", "pre-wrap", "break-spaces")

    @classmethod
    def space_attr(cls, st):
        ws = st.get("white_space") if hasattr(st, "get") else None
        return ' xml:space="preserve"' if ws in cls.PRESERVING_WHITE_SPACE else ""

    @staticmethod
    def font_style(st, size):
        style = f'font-family:{esc(st["family"])};font-size:{fnum(size)}px;fill:{esc(st["color"])}'
        if str(st["weight"]) not in ("normal", "400"):
            style += f';font-weight:{esc(st["weight"])}'
        if st["italic"]:
            style += ";font-style:italic"
        for key, css_name in (
            ("font_stretch", "font-stretch"),
            ("font_variant", "font-variant"),
            ("font_variant_caps", "font-variant-caps"),
            ("font_variant_numeric", "font-variant-numeric"),
            ("font_variant_ligatures", "font-variant-ligatures"),
            ("font_feature_settings", "font-feature-settings"),
            ("font_variation_settings", "font-variation-settings"),
            ("font_kerning", "font-kerning"),
            ("letter_spacing", "letter-spacing"),
            ("word_spacing", "word-spacing"),
            ("text_align_last", "text-align-last"),
            ("text_indent", "text-indent"),
            ("text_decoration", "text-decoration"),
            ("text_transform", "text-transform"),
            ("text_shadow", "text-shadow"),
            ("white_space", "white-space"),
            ("word_break", "word-break"),
            ("overflow_wrap", "overflow-wrap"),
            ("hyphens", "hyphens"),
            ("hanging_punctuation", "hanging-punctuation"),
            ("hyphenate_character", "hyphenate-character"),
            ("hyphenate_limit_chars", "hyphenate-limit-chars"),
            ("tab_size", "tab-size"),
            ("writing_mode", "writing-mode"),
            ("direction", "direction"),
            ("unicode_bidi", "unicode-bidi"),
        ):
            if st.get(key):
                style += f';{css_name}:{esc(st[key])}'
        if st.get("css"):
            style += ";" + esc(str(st["css"]).strip().rstrip(";"))
        return style

    # ---- paint registry (gradients + clips share the id counter) ---------- #
    @staticmethod
    def _angle_deg(value):
        """A CSS Angle ("<n>deg|rad|grad|turn" or a bare number = degrees) to
        degrees, or None when absent/unparseable."""
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value)
        s = str(value).strip().lower()
        for unit, factor in (("deg", 1.0), ("grad", 0.9), ("rad", 180.0 / math.pi),
                             ("turn", 360.0)):
            if s.endswith(unit):
                try:
                    return float(s[: -len(unit)].strip()) * factor
                except ValueError:
                    return None
        try:
            return float(s)
        except ValueError:
            return None

    _AT_KEYWORDS = {"left": ("x", 0.0), "right": ("x", 1.0), "top": ("y", 0.0),
                    "bottom": ("y", 1.0), "center": (None, 0.5)}

    @classmethod
    def _radial_center(cls, at):
        """A Gradient `at` (keywords, "x% y%", or a point) to (cx, cy) unit
        fractions of the bounding box, or None when absent/unparseable."""
        if at is None:
            return None
        if isinstance(at, (list, tuple)) and len(at) >= 2:
            vals = [num(v, None) for v in at[:2]]
            if any(v is None for v in vals):
                return None
            return tuple(v / 100.0 if v > 1 else float(v) for v in vals)
        if not isinstance(at, str):
            return None
        cx = cy = None
        for token in at.strip().lower().split():
            if token in cls._AT_KEYWORDS:
                axis, frac = cls._AT_KEYWORDS[token]
                if axis == "x" or (axis is None and cx is None):
                    cx = frac
                elif axis == "y" or axis is None:
                    cy = frac
            elif token.endswith("%"):
                v = num(token[:-1], None)
                if v is None:
                    return None
                if cx is None:
                    cx = v / 100.0
                elif cy is None:
                    cy = v / 100.0
            else:
                return None
        if cx is None and cy is None:
            return None
        return (0.5 if cx is None else cx, 0.5 if cy is None else cy)

    @staticmethod
    def _user_point(value):
        """A numeric [x, y] pair to (x, y) floats, or None (defensive: the
        painter draws raw dicts, so model validation may not have run)."""
        if (isinstance(value, (list, tuple)) and len(value) == 2
                and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                        for v in value)):
            return float(value[0]), float(value[1])
        return None

    @staticmethod
    def _box4(box):
        """A painted object's [x, y, w, h] as floats, or None."""
        if (isinstance(box, (list, tuple)) and len(box) >= 4
                and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                        for v in box[:4])):
            return tuple(float(v) for v in box[:4])
        return None

    def _gradient_geometry(self, g, kind, box=None):
        """The geometry attribute string for one gradient spec (possibly "").

        * linear `line` → gradientUnits="userSpaceOnUse" + x1/y1/x2/y2 in the
          object's LOCAL coordinate space (A1 exact geometry: the fitted-ramp
          form — bbox-relative angles cannot place a sampled ramp exactly).
        * linear `angle` → x1/y1/x2/y2 (CSS convention: 0 = up, 90 = right,
          180 = down; the gradient line runs through the box centre). This is a
          centre-line mapping, not the CSS corner-projection — exact for the
          axis-aligned angles and a close approximation for diagonals.
        * radial `at`+`radius` (+`focal`) → gradientUnits="userSpaceOnUse" +
          cx/cy/r (+ fx/fy — the off-centre gloss focus; default = centre).
        * radial/conic `at` → cx/cy (+ fx/fy focus at the same point).
        * `repeating` → spreadMethod="repeat".

        * radial `shape: circle` → gradientUnits="userSpaceOnUse" + cx/cy/r, with
          `r` at CSS's `farthest-corner` default. The default `objectBoundingBox`
          space defines the ramp on a UNIT SQUARE that is stretched back to the
          object's aspect on paint, so it cannot express a circle on a non-square
          box at all — which is why `ellipse` is the schema default and why
          `circle` has to leave that space. Not done with a `gradientTransform`
          correction: that would also skew a spec which already set an explicit
          `radius` or `focal`.

        A spec with none of those fields returns "" so its emitted bytes are
        identical to the pre-geometry renderer (golden protection)."""
        attrs = ""
        shape = g.get("shape")
        if shape is not None and shape not in ("circle", "ellipse"):
            self._note_warning("unknown_gradient_shape",
                               f"gradient shape: {shape!r} is not one of circle, "
                               f"ellipse — the declaration is ignored, not guessed at",
                               value=shape)
            shape = None
        elif shape is not None and kind != "radial":
            # "Radial gradients: end shape". On any other family it is a
            # declaration the engine cannot carry out, and saying nothing is the
            # exact defect this pass exists to remove.
            self._note_warning("gradient_shape_ignored",
                               f"gradient shape: {shape!r} applies to radial "
                               f"gradients; this one is {kind!r}, so the "
                               f"declaration does nothing",
                               value=shape, gradient_kind=kind)
            shape = None
        if kind == "linear":
            line = g.get("line")
            p0 = self._user_point(line[0]) if isinstance(line, (list, tuple)) and len(line) == 2 else None
            p1 = self._user_point(line[1]) if p0 is not None else None
            if p1 is not None:
                attrs += (f' gradientUnits="userSpaceOnUse"'
                          f' x1="{fnum(p0[0])}" y1="{fnum(p0[1])}"'
                          f' x2="{fnum(p1[0])}" y2="{fnum(p1[1])}"')
            else:
                angle = self._angle_deg(g.get("angle"))
                if angle is not None:
                    rad = math.radians(angle % 360.0)
                    dx, dy = math.sin(rad), -math.cos(rad)
                    pct = lambda v: fnum(round(v, 3))  # noqa: E731 — local formatter
                    attrs += (f' x1="{pct(50 - 50 * dx)}%" y1="{pct(50 - 50 * dy)}%"'
                              f' x2="{pct(50 + 50 * dx)}%" y2="{pct(50 + 50 * dy)}%"')
        else:
            radius = g.get("radius")
            centre = self._user_point(g.get("at")) if kind == "radial" else None
            if (kind == "radial" and centre is not None
                    and isinstance(radius, (int, float)) and not isinstance(radius, bool)
                    and radius > 0):
                fx, fy = self._user_point(g.get("focal")) or centre
                attrs += (f' gradientUnits="userSpaceOnUse"'
                          f' cx="{fnum(centre[0])}" cy="{fnum(centre[1])}" r="{fnum(radius)}"'
                          f' fx="{fnum(fx)}" fy="{fnum(fy)}"')
            elif shape == "circle" and self._box4(box) is not None:
                # An explicit `radius` above already won: `shape` chooses how an
                # UNSIZED ramp ends, and cannot override geometry the author
                # measured (A1).
                bx, by, bw, bh = self._box4(box)
                unit = self._radial_center(g.get("at")) or (0.5, 0.5)
                cx, cy = bx + unit[0] * bw, by + unit[1] * bh
                # CSS `farthest-corner`: the radius reaches the corner furthest
                # FROM THIS CENTRE, so an off-centre circle does not clip its own
                # last stop.
                r = max(math.hypot(cx - x, cy - y)
                        for x in (bx, bx + bw) for y in (by, by + bh))
                fx, fy = self._user_point(g.get("focal")) or (cx, cy)
                attrs += (f' gradientUnits="userSpaceOnUse"'
                          f' cx="{fnum(cx)}" cy="{fnum(cy)}" r="{fnum(r)}"'
                          f' fx="{fnum(fx)}" fy="{fnum(fy)}"')
            else:
                if shape == "circle":
                    # Without the object's box there is no user-space circle to
                    # draw. Painting the ellipse and saying nothing would make an
                    # unhonoured declaration look honoured.
                    self._note_warning("gradient_shape_unresolved",
                                       "gradient shape: circle needs the painted "
                                       "object's box to place a user-space circle, "
                                       "and none was supplied — the default "
                                       "ellipse is painted")
                center = self._radial_center(g.get("at"))
                if center is not None:
                    cx, cy = (fnum(round(v * 100, 3)) for v in center)
                    attrs += f' cx="{cx}%" cy="{cy}%" fx="{cx}%" fy="{cy}%"'
        if g.get("repeating"):
            attrs += ' spreadMethod="repeat"'
        return attrs

    def gradient(self, g, box=None):
        """`box` is the painted object's [x, y, w, h] when the builder knows it.

        Only the synthesised conic reads it, to multiply a bounding-box-relative
        centre out into page coordinates (see `_conic_centre`). Optional, so
        every existing call site and backend is unaffected.
        """
        self._gid += 1
        gid = f"g{self._gid}"
        self._ids.add(gid)
        kind = g.get("kind")
        stops = []
        n = max(1, len(g.get("stops", [])))
        for i, st in enumerate(g.get("stops", [])):
            off = st.get("position")
            o = num(off)
            if o is None and isinstance(off, str) and off.strip().endswith("%"):
                o = num(off.strip()[:-1])
            if o is None:
                o = i / (n - 1) * 100 if n > 1 else 0
            col = self._color.resolve(st.get("color")) or "#000"
            op = st.get("opacity")
            o_attr = (f' stop-opacity="{fnum(op)}"'
                      if isinstance(op, (int, float)) and not isinstance(op, bool) else "")
            stops.append(f'<stop offset="{fnum(o)}%" stop-color="{esc(col)}"{o_attr}/>')
        if kind == "conic":
            self._defs.append(self._conic_pattern(gid, g, box))
            return f"url(#{gid})"
        body = "".join(stops)
        geo = self._gradient_geometry(g, kind, box)
        if kind == "radial":
            self._defs.append(f'<radialGradient id="{gid}"{geo}>{body}</radialGradient>')
        else:
            self._defs.append(f'<linearGradient id="{gid}"{geo}>{body}</linearGradient>')
        return f"url(#{gid})"

    # ---- conic: synthesised, because SVG has no primitive for it ----------- #
    #: Angular overlap between neighbouring wedges, in degrees. Abutting opaque
    #: polygons do not composite to a solid edge: each is antialiased against
    #: the transparent tile, the two half-covered edge pixels sum to less than
    #: full coverage, and the ground shows through as a hairline seam radiating
    #: from the centre. Overlapping them hides the join. Neighbouring wedges
    #: differ by at most one interpolation step, so the overlap is invisible.
    _CONIC_SEAM_OVERLAP_DEG = 0.35

    def _conic_stops(self, g):
        """Model stops → `ConicStop`s with colours resolved and positions in 0..1.

        Mirrors the position handling of the gradient path above (a bare number
        or a `"<n>%"` string, else an even distribution) so a conic and a linear
        gradient read the same authored stop list the same way.
        """
        raw = g.get("stops") or []
        n = max(1, len(raw))
        out = []
        for i, st in enumerate(raw):
            pos = st.get("position")
            value = num(pos)
            if value is None and isinstance(pos, str) and pos.strip().endswith("%"):
                value = num(pos.strip()[:-1])
            if value is None:
                value = i / (n - 1) * 100 if n > 1 else 0.0
            alpha = st.get("opacity")
            out.append(ConicStop(
                position=float(value) / 100.0,
                color=self._color.resolve(st.get("color")) or "#000",
                alpha=(float(alpha) if isinstance(alpha, (int, float))
                       and not isinstance(alpha, bool) else 1.0)))
        return out

    def _conic_centre(self, g, box=None):
        """(centre, reach, pattern-head) for one conic spec, all in USER SPACE.

        TWO COORDINATE READINGS, and the ambiguity is real. `at: [0.4, 0.6]` is
        a bounding-box fraction; `at: [397.0, 612.0]` is a point on the page.
        The radial branch disambiguates by requiring an explicit `radius` for
        the user-space reading, but the conic specs in the wild carry a centre
        and no radius (a sweep has no radius to declare), and reading those as
        fractions is what emitted `cx="39700%"`. So: a component outside 0..1
        cannot be a fraction and is read as a page coordinate; an explicit
        `radius` says the same thing.

        BOTH READINGS RESOLVE TO PAGE COORDINATES HERE, and deliberately.
        The obvious encoding for the fraction case is a tile in
        `patternContentUnits="objectBoundingBox"` — no page knowledge needed,
        and it is what the radial branch does with `cx="50%"`. It renders wrong:
        cairosvg, which is this package's `--to pdf`/`--to png` path, does not
        implement bounding-box pattern CONTENT units. It tiles the fan instead
        of clipping it, so a sweep came out as a mirrored kaleidoscope. (Gradient
        elements are fine — `gradientUnits` is well supported. It is patterns.)
        A bounding-box fraction is therefore multiplied out against the object's
        own box here, and every conic emits one page-sized user-space tile.

        Falling back when `box` is absent (a mask, a backend that does not pass
        one): the page rect stands in for the box, so `at: [0.5, 0.5]` centres on
        the page rather than silently landing at the origin.
        """
        page = self._page_size
        frame = None
        if isinstance(box, (list, tuple)) and len(box) >= 4:
            values = [num(v, None) for v in box[:4]]
            if all(v is not None for v in values):
                frame = (values[0], values[1], values[2], values[3])
        if frame is None:
            frame = (0.0, 0.0, page[0], page[1]) if page else None

        point = self._user_point(g.get("at"))
        radius = g.get("radius")
        explicit = (isinstance(radius, (int, float)) and not isinstance(radius, bool)
                    and radius > 0)
        if point is not None and (explicit or point[0] > 1.0 or point[1] > 1.0):
            cx, cy = point
        elif frame is not None:
            fx, fy = self._radial_center(g.get("at")) or (0.5, 0.5)
            cx, cy = frame[0] + fx * frame[2], frame[1] + fy * frame[3]
        else:
            cx, cy = self._radial_center(g.get("at")) or (0.5, 0.5)

        if page:
            w, h = page
            reach = max(math.hypot(cx - x, cy - y) for x in (0.0, w) for y in (0.0, h))
            head = (f'<pattern id="%s" patternUnits="userSpaceOnUse" '
                    f'x="0" y="0" width="{fnum(w)}" height="{fnum(h)}">')
        else:
            # No page extent to cover: bound the tile to the centre's own scale.
            # Big enough for the object that declared it, and never the
            # multi-thousand-unit tile a rasterizer would allocate a surface for.
            reach = 2.0 * max(abs(cx), abs(cy), 1.0)
            head = (f'<pattern id="%s" patternUnits="userSpaceOnUse" '
                    f'x="{fnum(cx - reach)}" y="{fnum(cy - reach)}" '
                    f'width="{fnum(2 * reach)}" height="{fnum(2 * reach)}">')
        return (cx, cy), reach, head

    def _conic_pattern(self, gid, g, box=None):
        """A `<pattern>` holding the wedge fan for one conic spec.

        A pattern rather than a gradient because `<pattern>` is the only other
        SVG paint server: the result is usable as `fill` OR `stroke`, which a
        conic used as a stroke (as `vitreous.fg.yaml` does) needs.

        The sweep is exact in angle; its one approximation is the angular
        quantisation (`conic.DEFAULT_SEGMENTS`), 3.75 degrees per wedge.
        """
        start = self._angle_deg(g.get("from"))
        if start is None:
            start = self._angle_deg(g.get("angle")) or 0.0
        wedges = conic_wedges(self._conic_stops(g), start_deg=start,
                              repeating=bool(g.get("repeating")))
        (cx, cy), reach, head = self._conic_centre(g, box)
        body = []
        for wedge in wedges:
            a0 = math.radians(wedge.start_deg)
            a1 = math.radians(wedge.end_deg + self._CONIC_SEAM_OVERLAP_DEG)
            x0, y0 = cx + reach * math.sin(a0), cy - reach * math.cos(a0)
            x1, y1 = cx + reach * math.sin(a1), cy - reach * math.cos(a1)
            alpha = (f' fill-opacity="{fnum(round(wedge.alpha, 4))}"'
                     if wedge.alpha < 1.0 else "")
            body.append(f'<path d="M{fnum(cx)},{fnum(cy)}L{fnum(x0)},{fnum(y0)}'
                        f'L{fnum(x1)},{fnum(y1)}Z" fill="{esc(wedge.color)}"{alpha}/>')
        return (head % gid) + "".join(body) + "</pattern>"

    # Pattern tile geometry per kind: which primitives one `spacing`-sized tile
    # draws (lines centred in the tile so tile-edge clipping never halves them),
    # and the default rotation. The SDK's `hatch()` passes angle=45 explicitly;
    # these defaults mirror it for raw model dicts.
    _PATTERN_DEFAULT_ANGLE = {"hatch": 45.0, "cross_hatch": 45.0, "dots": 0.0, "grid": 0.0}

    def pattern(self, spec):
        """Register a tiled `<pattern>` def for a Pattern paint
        (`kind: pattern`, `pattern: hatch|cross_hatch|dots|grid`) and return its
        `url(#...)` fill value. Honours the model fields: `spacing` sizes the
        tile, `angle` rotates it (patternTransform), `stroke` draws the motif,
        `background` fills the tile behind it."""
        self._gid += 1
        pid = f"pat{self._gid}"
        self._ids.add(pid)
        kind = spec.get("pattern")
        s = num(spec.get("spacing"), None) or 8.0
        fg = self._color.resolve(spec.get("stroke")) or "#333333"
        bg = self._color.resolve(spec.get("background"))
        angle = self._angle_deg(spec.get("angle"))
        if angle is None:
            angle = self._PATTERN_DEFAULT_ANGLE.get(kind, 0.0)
        half, size = fnum(s / 2), fnum(s)
        body = ""
        if bg and bg != "none":
            body += f'<rect width="{size}" height="{size}" fill="{esc(bg)}"/>'
        line_v = (f'<line x1="{half}" y1="0" x2="{half}" y2="{size}" '
                  f'stroke="{esc(fg)}" stroke-width="1"/>')
        line_h = (f'<line x1="0" y1="{half}" x2="{size}" y2="{half}" '
                  f'stroke="{esc(fg)}" stroke-width="1"/>')
        if kind == "hatch":
            body += line_v
        elif kind in ("cross_hatch", "grid"):
            body += line_v + line_h
        elif kind == "dots":
            r = max(0.75, s * 0.15)
            body += f'<circle cx="{half}" cy="{half}" r="{fnum(r)}" fill="{esc(fg)}"/>'
        else:                       # unknown pattern arm: background-only tile
            self._note_warning("pattern_unknown", f"unknown pattern kind {kind!r}; "
                               "tile renders background only")
        transform = f' patternTransform="rotate({fnum(angle)})"' if angle % 360 else ""
        self._defs.append(
            f'<pattern id="{pid}" patternUnits="userSpaceOnUse" '
            f'width="{size}" height="{size}"{transform}>{body}</pattern>'
        )
        return f"url(#{pid})"

    def mask_def(self, body):
        """Register a generated `<mask>` def (luminance mask) and return its id."""
        self._gid += 1
        mid = f"mask{self._gid}"
        self._ids.add(mid)
        self._defs.append(f'<mask id="{mid}">{body}</mask>')
        return mid

    def image_pattern(self, href, x, y, w, h, preserve_aspect_ratio="xMidYMid slice"):
        self._gid += 1
        pid = f"pat{self._gid}"
        self._ids.add(pid)
        self._defs.append(
            f'<pattern id="{pid}" patternUnits="userSpaceOnUse" '
            f'x="{fnum(x)}" y="{fnum(y)}" width="{fnum(w)}" height="{fnum(h)}">'
            f'<image x="{fnum(x)}" y="{fnum(y)}" width="{fnum(w)}" height="{fnum(h)}" '
            f'href="{esc(href)}" preserveAspectRatio="{esc(preserve_aspect_ratio)}"/>'
            f'</pattern>'
        )
        return f"url(#{pid})"

    def clip_rect(self, x, y, w, h):
        self._gid += 1
        cid = f"clip{self._gid}"
        self._ids.add(cid)
        self._defs.append(f'<clipPath id="{cid}">'
                          f'<rect x="{fnum(x)}" y="{fnum(y)}" width="{fnum(w)}" height="{fnum(h)}"/></clipPath>')
        return cid

    def clip_ellipse(self, cx, cy, rx, ry):
        self._gid += 1
        cid = f"clip{self._gid}"
        self._ids.add(cid)
        self._defs.append(f'<clipPath id="{cid}">'
                          f'<ellipse cx="{fnum(cx)}" cy="{fnum(cy)}" '
                          f'rx="{fnum(rx)}" ry="{fnum(ry)}"/></clipPath>')
        return cid

    def clip_polygon(self, points):
        self._gid += 1
        cid = f"clip{self._gid}"
        self._ids.add(cid)
        pts = " ".join(f"{fnum(x)},{fnum(y)}" for x, y in points)
        self._defs.append(f'<clipPath id="{cid}"><polygon points="{esc(pts)}"/></clipPath>')
        return cid

    def clip_path_d(self, d):
        self._gid += 1
        cid = f"clip{self._gid}"
        self._ids.add(cid)
        self._defs.append(f'<clipPath id="{cid}"><path d="{esc(d)}"/></clipPath>')
        return cid

    def clip_wrap(self, inner, clip_id):
        return f'<g clip-path="url(#{clip_id})">{inner}</g>'

    def marker(self, color: str, kind: str = _DEFAULT_MARKER) -> str:
        """Register an arrowhead `<marker>` for (kind, colour); return its id.

        Deduped per page by (kind, colour): repeated calls reuse one `<defs>`
        entry. Unknown kinds fall back to the default filled triangle. This is
        additive — no marker is registered unless a stroke requests an arrow."""
        if kind not in _MARKER_SHAPES:
            kind = _DEFAULT_MARKER
        key = (kind, color)
        mid = self._markers.get(key)
        if mid is not None:
            return mid
        mid = f"ah{len(self._markers) + 1}"
        self._ids.add(mid)
        self._markers[key] = mid
        self._defs.append(self._marker_def(mid, color, kind))
        return mid

    @staticmethod
    def _marker_def(mid: str, color: str, kind: str) -> str:
        d, vb, mw, mh, refx, refy, mode = _MARKER_SHAPES[kind]
        if mode == "hollow":
            paint = f'fill="#FFFFFF" stroke="{esc(color)}" stroke-width="1"'
        elif mode == "open":
            paint = f'fill="none" stroke="{esc(color)}" stroke-width="1.5"'
        else:
            paint = f'fill="{esc(color)}"'
        return (f'<marker id="{esc(mid)}" viewBox="{vb}" markerWidth="{fnum(mw)}" '
                f'markerHeight="{fnum(mh)}" refX="{fnum(refx)}" refY="{fnum(refy)}" '
                f'orient="auto-start-reverse" markerUnits="userSpaceOnUse">'
                f'<path d="{d}" {paint}/></marker>')

    def filter_effect(self, kind: str, params: dict) -> str:
        """Register a shadow/glow `<filter>` for params; return its id (deduped).

        Additive — only called for objects/styles that declare supported effects."""
        if kind in {"turbulence", "displacement_map", "diffuse_lighting", "specular_lighting"}:
            key = (kind, tuple(sorted((k, str(v)) for k, v in params.items())))
            fid = self._filters.get(key)
            if fid is not None:
                return fid
            fid = f"fx{len(self._filters) + 1}"
            self._ids.add(fid)
            self._filters[key] = fid
            self._defs.append(self._filter_def(fid, kind, params))
            return fid
        if kind == "blur":
            blur = fnum(num(params.get("blur"), 0))
            key = ("blur", blur)
            fid = self._filters.get(key)
            if fid is not None:
                return fid
            fid = f"fx{len(self._filters) + 1}"
            self._ids.add(fid)
            self._filters[key] = fid
            self._defs.append(self._filter_def(fid, kind, params))
            return fid
        color = params.get("color") or ("#000000" if kind == "shadow" else "#FFD700")
        blur = fnum(num(params.get("blur"), 4))
        opacity = fnum(num(params.get("opacity"), 0.14 if kind == "shadow" else 0.55))
        if kind == "shadow":
            dx = fnum(num(params.get("dx"), 0))
            dy = fnum(num(params.get("dy"), 2))
            key = ("shadow", dx, dy, blur, color, opacity)
        else:
            key = ("glow", blur, color, opacity)
        fid = self._filters.get(key)
        if fid is not None:
            return fid
        fid = f"fx{len(self._filters) + 1}"
        self._ids.add(fid)
        self._filters[key] = fid
        self._defs.append(self._filter_def(fid, kind, params))
        return fid

    def filter_wrap(self, inner: str, filter_id: str) -> str:
        return f'<g filter="url(#{filter_id})">{inner}</g>'

    @staticmethod
    def format_transform(ops) -> str:
        """Format a neutral transform op list (StyleValues.transform_ops) to an SVG
        transform string — `fn(arg arg ...)` joined by spaces; `raw` passes through."""
        parts = []
        for fn, args in ops:
            s = (args[0] if args else "") if fn == "raw" else f"{fn}({' '.join(args)})"
            if s:
                parts.append(s)
        return " ".join(parts)

    def transform_group(self, inner: str, transform) -> str:
        return f'<g transform="{esc(self.format_transform(transform))}">{inner}</g>'

    def embedded_svg(self, x, y, w, h, *, viewbox, color, title, body) -> str:
        """Embed a foreign SVG fragment (e.g. a MathJax render) as a sized,
        titled `<svg>` element. Backend-specific: a non-SVG backend would
        implement this differently (or fall back)."""
        return (f'<svg x="{fnum(x)}" y="{fnum(y)}" width="{fnum(w)}" '
                f'height="{fnum(h)}" viewBox="{esc(viewbox)}" '
                f'preserveAspectRatio="xMidYMid meet" role="img" focusable="false" '
                f'color="{color}" data-frameforge-math="true">'
                f'<title>{esc(title)}</title>{body}</svg>')

    @staticmethod
    def metadata_group(inner: str, attrs: dict[str, str]) -> str:
        """Wrap ``inner`` in a ``<g>`` carrying non-visual metadata attributes
        (e.g. ``data-reading-order``). Purely structural: no paint effect."""
        rendered = "".join(f' {name}="{esc(str(value))}"'
                           for name, value in attrs.items() if value)
        return f"<g{rendered}>{inner}</g>" if rendered else inner

    @staticmethod
    def style_group(inner: str, attrs: dict[str, str], raw: str = "") -> str:
        # `raw` carries the bounded `css` escape (§8.4) for non-text objects, which
        # have no inline style of their own; text emits its css via font_style().
        style = ";".join(f"{name}:{value}" for name, value in attrs.items() if value)
        if raw:
            raw = str(raw).strip().rstrip(";")
            style = f"{style};{raw}" if style else raw
        return f'<g style="{esc(style)}">{inner}</g>' if style else inner

    @staticmethod
    def _filter_def(fid: str, kind: str, p: dict) -> str:
        if kind == "turbulence":
            return SvgPainter._turbulence_filter_def(fid, p)
        if kind == "displacement_map":
            return SvgPainter._displacement_filter_def(fid, p)
        if kind == "diffuse_lighting":
            return SvgPainter._lighting_filter_def(fid, p, specular=False)
        if kind == "specular_lighting":
            return SvgPainter._lighting_filter_def(fid, p, specular=True)
        if kind == "blur":
            blur = fnum(num(p.get("blur"), 0))
            return (f'<filter id="{esc(fid)}" x="-20%" y="-20%" width="140%" height="140%">'
                    f'<feGaussianBlur in="SourceGraphic" stdDeviation="{blur}"/>'
                    f'</filter>')
        color = p.get("color") or ("#000000" if kind == "shadow" else "#FFD700")
        blur = fnum(num(p.get("blur"), 4))
        if kind == "shadow":
            dx = fnum(num(p.get("dx"), 0))
            dy = fnum(num(p.get("dy"), 2))
            opacity = fnum(num(p.get("opacity"), 0.14))
            # Region padded so the offset blur is not clipped at the edges.
            return (f'<filter id="{esc(fid)}" x="-20%" y="-20%" width="140%" height="140%">'
                    f'<feGaussianBlur in="SourceAlpha" stdDeviation="{blur}"/>'
                    f'<feOffset dx="{dx}" dy="{dy}" result="off"/>'
                    f'<feFlood flood-color="{esc(color)}" flood-opacity="{opacity}"/>'
                    f'<feComposite in2="off" operator="in" result="shadow"/>'
                    f'<feMerge><feMergeNode in="shadow"/><feMergeNode in="SourceGraphic"/></feMerge>'
                    f'</filter>')
        opacity = fnum(num(p.get("opacity"), 0.55))
        return (f'<filter id="{esc(fid)}" x="-50%" y="-50%" width="200%" height="200%">'
                f'<feGaussianBlur in="SourceAlpha" stdDeviation="{blur}"/>'
                f'<feFlood flood-color="{esc(color)}" flood-opacity="{opacity}"/>'
                f'<feComposite in2="SourceAlpha" operator="in" result="glow"/>'
                f'<feMerge><feMergeNode in="glow"/><feMergeNode in="SourceGraphic"/></feMerge>'
                f'</filter>')

    @staticmethod
    def _turbulence_filter_def(fid: str, p: dict) -> str:
        base = SvgPainter._base_frequency(p.get("base_frequency", p.get("value", 0.035)))
        octaves = int(num(p.get("num_octaves"), 2) or 2)
        seed = int(num(p.get("seed"), 0) or 0)
        noise_type = p.get("type") or "fractalNoise"
        stitch = p.get("stitch_tiles") or "noStitch"
        opacity = fnum(num(p.get("opacity"), 0.35))
        return (f'<filter id="{esc(fid)}" x="-20%" y="-20%" width="140%" height="140%">'
                f'<feTurbulence type="{esc(noise_type)}" baseFrequency="{esc(base)}" '
                f'numOctaves="{octaves}" seed="{seed}" stitchTiles="{esc(stitch)}" result="noise"/>'
                f'<feComponentTransfer in="noise" result="texture">'
                f'<feFuncA type="linear" slope="{opacity}"/></feComponentTransfer>'
                f'<feBlend in="SourceGraphic" in2="texture" mode="{esc(p.get("mode") or "multiply")}"/>'
                f'</filter>')

    @staticmethod
    def _displacement_filter_def(fid: str, p: dict) -> str:
        base = SvgPainter._base_frequency(p.get("base_frequency", 0.035))
        octaves = int(num(p.get("num_octaves"), 2) or 2)
        seed = int(num(p.get("seed"), 0) or 0)
        scale = fnum(num(p.get("scale", p.get("value")), 12))
        return (f'<filter id="{esc(fid)}" x="-20%" y="-20%" width="140%" height="140%">'
                f'<feTurbulence type="{esc(p.get("type") or "fractalNoise")}" baseFrequency="{esc(base)}" '
                f'numOctaves="{octaves}" seed="{seed}" result="noise"/>'
                f'<feDisplacementMap in="SourceGraphic" in2="noise" scale="{scale}" '
                f'xChannelSelector="{esc(p.get("x_channel") or "R")}" '
                f'yChannelSelector="{esc(p.get("y_channel") or "G")}"/>'
                f'</filter>')

    @staticmethod
    def _lighting_filter_def(fid: str, p: dict, *, specular: bool) -> str:
        surface = fnum(num(p.get("surface_scale"), 2))
        color = p.get("lighting_color") or "#ffffff"
        light = SvgPainter._light_node(p)
        if specular:
            constant = fnum(num(p.get("specular_constant"), 0.8))
            exponent = fnum(num(p.get("specular_exponent"), 20))
            primitive = (f'<feSpecularLighting in="SourceAlpha" surfaceScale="{surface}" '
                         f'specularConstant="{constant}" specularExponent="{exponent}" '
                         f'lighting-color="{esc(color)}" result="light">{light}</feSpecularLighting>'
                         f'<feComposite in="light" in2="SourceAlpha" operator="in" result="spec"/>'
                         f'<feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="spec"/></feMerge>')
        else:
            constant = fnum(num(p.get("diffuse_constant"), p.get("value", 1)))
            primitive = (f'<feDiffuseLighting in="SourceAlpha" surfaceScale="{surface}" '
                         f'diffuseConstant="{constant}" lighting-color="{esc(color)}" '
                         f'result="light">{light}</feDiffuseLighting>'
                         f'<feComposite in="light" in2="SourceGraphic" operator="arithmetic" '
                         f'k1="1" k2="0" k3="0" k4="0"/>')
        return f'<filter id="{esc(fid)}" x="-30%" y="-30%" width="160%" height="160%">{primitive}</filter>'

    @staticmethod
    def _light_node(p: dict) -> str:
        if p.get("x") is not None or p.get("y") is not None or p.get("z") is not None:
            attrs = (
                f'x="{fnum(num(p.get("x"), 0))}" '
                f'y="{fnum(num(p.get("y"), 0))}" '
                f'z="{fnum(num(p.get("z"), 80))}"'
            )
            if p.get("points_at_x") is not None or p.get("points_at_y") is not None or p.get("points_at_z") is not None:
                attrs += (
                    f' pointsAtX="{fnum(num(p.get("points_at_x"), 0))}"'
                    f' pointsAtY="{fnum(num(p.get("points_at_y"), 0))}"'
                    f' pointsAtZ="{fnum(num(p.get("points_at_z"), 0))}"'
                )
                return f"<feSpotLight {attrs}/>"
            return f"<fePointLight {attrs}/>"
        return (f'<feDistantLight azimuth="{fnum(num(p.get("azimuth"), 225))}" '
                f'elevation="{fnum(num(p.get("elevation"), 45))}"/>')

    @staticmethod
    def _base_frequency(value) -> str:
        if isinstance(value, (list, tuple)):
            return " ".join(fnum(num(v, 0.035)) for v in value[:2])
        n = num(value, None)
        return fnum(n) if n is not None else str(value)

    # ---- primitives ------------------------------------------------------- #
    @staticmethod
    def _stroke(stroke):
        """Format a neutral `Stroke` value object (or None) to an SVG fragment."""
        return StrokeResolver.format_attr(stroke)

    def _marker_attrs(self, markers):
        """Format a neutral `Markers` value object (or None) to SVG marker-ref
        attributes, registering the needed `<marker>` defs in document order."""
        if markers is None:
            return ""
        out = ""
        if markers.start:
            out += f' marker-start="url(#{self.marker(markers.color, markers.start)})"'
        if markers.end:
            out += f' marker-end="url(#{self.marker(markers.color, markers.end)})"'
        return out

    def rect(self, x, y, w, h, fill, stroke, radius=0, fill_opacity=None):
        rr = f' rx="{fnum(radius)}"' if radius else ""
        return (f'<rect x="{fnum(x)}" y="{fnum(y)}" width="{fnum(w)}" '
                f'height="{fnum(h)}"{rr}{self.fill_attr(fill, fill_opacity)}{self._stroke(stroke)}/>')

    def ellipse(self, cx, cy, rx, ry, fill, stroke, fill_opacity=None):
        return (f'<ellipse cx="{fnum(cx)}" cy="{fnum(cy)}" rx="{fnum(rx)}" '
                f'ry="{fnum(ry)}"{self.fill_attr(fill, fill_opacity)}{self._stroke(stroke)}/>')

    def circle(self, cx, cy, r, fill, stroke, fill_opacity=None):
        return (f'<circle cx="{fnum(cx)}" cy="{fnum(cy)}" r="{fnum(r)}"'
                f'{self.fill_attr(fill, fill_opacity)}{self._stroke(stroke)}/>')

    def line(self, x1, y1, x2, y2, stroke, markers=None, extra=""):
        return (f'<line x1="{fnum(x1)}" y1="{fnum(y1)}" '
                f'x2="{fnum(x2)}" y2="{fnum(y2)}"{self._stroke(stroke)}'
                f'{self._marker_attrs(markers)}{extra}/>')

    def poly(self, tag, points, fill, stroke, fill_opacity=None, fill_rule=None,
             markers=None, extra=""):
        return (f'<{tag} points="{points}"{self.fill_attr(fill, fill_opacity, fill_rule)}'
                f'{self._stroke(stroke)}{self._marker_attrs(markers)}{extra}/>')

    def path(self, d, fill, stroke, fill_opacity=None, fill_rule=None,
             markers=None, extra=""):
        return (f'<path d="{esc(d)}"{self.fill_attr(fill, fill_opacity, fill_rule)}'
                f'{self._stroke(stroke)}{self._marker_attrs(markers)}{extra}/>')

    def image(self, x, y, w, h, href, preserve_aspect_ratio="xMidYMid meet"):
        return (f'<image x="{fnum(x)}" y="{fnum(y)}" width="{fnum(w)}" height="{fnum(h)}" '
                f'href="{esc(href)}" preserveAspectRatio="{esc(preserve_aspect_ratio)}"/>')

    def _text_class_attr(self, st):
        """Extension point: extra attributes for a `<text>` element.

        Returns "" here — the SVG backend puts every text rule in the inline
        `style` attribute, so its bytes are unchanged. A subclass whose medium
        has a style-sharing mechanism (HtmlPainter's CSS classes) overrides this
        to reference the hoisted rule via the style's `style_ref` provenance.
        """
        return ""

    def text_tag(self, x, y, w, h, content, st, vcenter=None, text_len=None):
        if content is None or content == "":
            return ""
        a = self.anchor(st["align"])
        tx = x + (w / 2 if a == "middle" else (w if a == "end" else 0))
        if vcenter is None:
            vcenter = h <= st["size"] * 2.4            # heuristic: small box ⇒ centre
        if vcenter:
            ty = y + h / 2
            baseline = ' dominant-baseline="central"'
        else:
            ty = y + st["size"] * 0.92
            baseline = ""
        # Justify a left-set line to a target length: a compliant shaper (browser/
        # PDF) distributes the slack across spaces with its own metrics (ADR-0003).
        fit = (f' textLength="{fnum(text_len)}" lengthAdjust="spacing"'
               if text_len is not None and a == "start" else "")
        style = self.font_style(st, st["size"])
        return (f'<text x="{fnum(tx)}" y="{fnum(ty)}" text-anchor="{a}"{baseline}'
                f'{fit}{self.space_attr(st)}{self._text_class_attr(st)} '
                f'style="{style}">{esc(content)}</text>')

    def text_block(self, base_y, anchor, st, size, lines, tx, line_dy,
                   justify_width=None, justifies=None, baseline=None):
        style = self.font_style(st, size)
        dom = f' dominant-baseline="{baseline}"' if baseline else ""
        n = len(lines)
        # JUSTIFICATION OPENS WORD SPACES, NOT LETTER SPACES.
        #
        # This used to emit `textLength=W lengthAdjust="spacing"`, which asks the
        # SVG renderer to distribute the slack across EVERY glyph advance — so a
        # loose line came out letterspaced inside its words. Letterspacing
        # lowercase text is a defect in every typographic tradition (Johnston
        # tracks capitals, never minuscules), and it is what made a justified
        # column read as gappy beside an identical ragged one.
        #
        # `justifies[i]` now carries the per-gap adjustment in px (the renderer
        # measured the line, so it knows the slack and the gap count), or None
        # for a line that is set naturally. Negative values compress, which is
        # the correct answer for an overfull line too.
        def adjust(i, ln):
            if justify_width is None or not ln.strip():
                return None
            if justifies is not None:
                return justifies[i] if i < len(justifies) else None
            return None

        def span(i, ln):
            dy = f' dy="{fnum(line_dy)}"' if i else ""
            gap = adjust(i, ln)
            if gap is None:
                fit = ""
            elif ln.count(" "):
                fit = f' style="word-spacing:{fnum(gap)}px"'
            else:
                # A single unbreakable token: it has no word gap to give, so the
                # only lever left is the glyph advance. Deliberate and rare.
                fit = f' textLength="{fnum(justify_width)}" lengthAdjust="spacing"'
            return f'<tspan x="{fnum(tx)}"{dy}{fit}>{esc(ln)}</tspan>'
        spans = "".join(span(i, ln) for i, ln in enumerate(lines))
        return (f'<text y="{fnum(base_y)}" text-anchor="{anchor}"{dom}'
                f'{self.space_attr(st)}{self._text_class_attr(st)} '
                f'style="{style}">{spans}</text>')

    def text_runs(self, base_y, anchor, tx, base_st, size, runs, text_len=None,
                  baseline=None, word_gap=None):
        """A single baseline of inline styled runs (rich `text.spans`).

        `runs` is a list of (text, run_style_dict) pairs — the neutral style dicts;
        this backend formats each at `size`. The first run carries the anchor x; the
        rest flow inline. Each run's style overrides the base. A run style carrying
        the reserved `link_href` key (a LinkInline span) gets its tspan wrapped in
        an SVG `<a href>` so the link is real in every SVG consumer.

        Justification (span-aware) arrives as `word_gap`: the per-gap adjustment in
        px, applied to the whole line — the same mechanism `text_block` uses, for
        the same reason (SVG's `lengthAdjust="spacing"` letterspaces the words).
        `text_len` remains for the one case a word gap cannot serve: a line with
        no interior space, where the glyph advance is the only lever left.
        """
        base_style = self.font_style(base_st, size)
        segs = []
        for i, (text, run_st) in enumerate(runs):
            xa = f' x="{fnum(tx)}"' if i == 0 else ""
            seg = f'<tspan{xa} style="{self.font_style(run_st, size)}">{esc(text)}</tspan>'
            href = run_st.get("link_href")
            if href:
                seg = f'<a href="{esc(href)}">{seg}</a>'
            segs.append(seg)
        fit = ""
        if word_gap is not None and anchor == "start":
            # Merged into the element's own style rather than emitted as a second
            # `style` attribute — `<text>` already carries one, and a duplicate
            # attribute is not well-formed XML.
            base_style = f"{base_style};word-spacing:{fnum(word_gap)}px"
        elif text_len is not None and anchor == "start":
            fit = f' textLength="{fnum(text_len)}" lengthAdjust="spacing"'
        dom = f' dominant-baseline="{baseline}"' if baseline else ""
        return (f'<text y="{fnum(base_y)}" text-anchor="{anchor}"{fit}{dom}'
                f'{self.space_attr(base_st)}{self._text_class_attr(base_st)} '
                f'style="{base_style}">{"".join(segs)}</text>')

    def text_line_runs(self, x, y, w, h, groups, st):
        """One flow-text line as href-aware inline runs.

        `groups` is a list of (text, href_or_None) pairs whose texts concatenate
        to the full line (the caller keeps the separating spaces inside the
        texts). Linked groups are wrapped in `<a href>`; positioning matches
        `text_tag`'s non-centred path so unlinked flow lines stay byte-identical
        through the plain `text_tag` route."""
        if not groups:
            return ""
        a = self.anchor(st["align"])
        tx = x + (w / 2 if a == "middle" else (w if a == "end" else 0))
        ty = y + st["size"] * 0.92
        style = self.font_style(st, st["size"])
        segs = []
        for text, href in groups:
            seg = f"<tspan>{esc(text)}</tspan>"
            if href:
                seg = f'<a href="{esc(href)}">{seg}</a>'
            segs.append(seg)
        return (f'<text x="{fnum(tx)}" y="{fnum(ty)}" text-anchor="{a}" '
                f'style="{style}">{"".join(segs)}</text>')

    def link_wrap(self, inner, href, title=None):
        """Wrap one object's SVG in an `<a href>` (SVG2 `href`; consumed by both
        the Chromium rasteriser and CairoSVG's PDF link annotations). `title`
        becomes a child `<title>` (tooltip/AT label) — no xlink namespace, which
        the emitted document does not declare."""
        if not inner or not href:
            return inner
        t = f"<title>{esc(title)}</title>" if title else ""
        return f'<a href="{esc(href)}">{t}{inner}</a>'

    # ---- grouping / document ---------------------------------------------- #
    def group(self, inner, translate=None):
        if translate is not None:
            tx, ty = translate
            return f'<g transform="translate({fnum(tx)},{fnum(ty)})">{inner}</g>'
        return f"<g>{inner}</g>"

    def opacity_group(self, inner, opacity):
        return f'<g opacity="{fnum(opacity)}">{inner}</g>'

    # ---- structural seams (identity on this backend) ---------------------- #
    @staticmethod
    def layer_group(inner, layer):
        """SVG has no layer element, so this backend emits one only for identity.

        The previous rule returned `inner` untouched on the grounds that a
        `<g data-layer>` per layer "would shift every golden byte for zero
        visual gain". That is a cost argument, and it is ANSWERED rather than
        overruled: `Layer.id` — declared by the schema and reaching nothing —
        now produces a group, and a layer that declares no id still returns
        `inner` unchanged. Documents that never named a layer pay nothing;
        documents that did stop having the name discarded.

        Structural only: the group paints nothing and inherits everything, so it
        cannot alter ink or reorder it."""
        if not inner or not isinstance(layer, dict):
            return inner
        lid = layer.get("id")
        if not (isinstance(lid, str) and lid.strip()):
            return inner
        return f'<g id="{esc(lid.strip())}">{inner}</g>' 

    @staticmethod
    def object_group(inner, obj):
        """Object identity rides in SVG through `a11y_wrap`'s semantic group when
        the object carries accessibility fields; there is no separate id/class
        channel worth an extra `<g>` per object. Identity passthrough."""
        return inner

    @staticmethod
    def a11y_wrap(inner, obj, flow_to=None):
        """Wrap one object's SVG with accessibility markup when it carries any.

        Additive and minimal: objects with no accessibility semantics are returned
        byte-for-byte unchanged. `decorative` nodes become `aria-hidden`; any
        object with `role`, `alt`, or `actual_text` gets a semantic group. `alt`
        is the short label; `actual_text` is the verbatim content.

        `flow_to` is the id of this object's successor in the page's declared
        reading order, emitted as `aria-flowto` — the ARIA property for "an
        alternate reading order, overriding the general default" (WAI-ARIA 1.2
        §6.6.9). It is a global property, so it is valid here regardless of role.
        Without it the declared order reached no reader at all: `data-reading-
        order` is a custom attribute that no assistive technology consumes.

        The parameter is named `inner` to match the `ScenePainter` port and the
        sibling wrap methods — this is the one seam where a painter still sees
        the authored object, so the name must not be backend-specific."""
        if not inner or not isinstance(obj, dict):
            return inner
        # IDENTITY IS PART OF THE ACCESSIBILITY SURFACE, not decoration.
        #
        # `render_page` emits `data-reading-order="a b c"` naming objects in the
        # sequence assistive technology should traverse. Until this line existed,
        # those names resolved to NOTHING — measured across the golden corpus,
        # 0 of 35 references pointed at an element that was in the document. The
        # attribute was well-formed and completely inert, which is worse than
        # absent: it reads as an implemented feature.
        #
        # So an authored `id` is emitted wherever it appears, on the same group
        # that carries the object's other semantics when it has any.
        oid = obj.get("id")
        id_attr = f' id="{esc(oid)}"' if isinstance(oid, str) and oid.strip() else ""
        # A decorative object is `aria-hidden`, i.e. absent from the accessibility
        # tree — so it can neither be flowed to nor flow onward. The renderer
        # already refuses to chain one and says so; this is the backend half of
        # the same rule.
        flow = (f' aria-flowto="{esc(flow_to)}"'
                if isinstance(flow_to, str) and flow_to.strip()
                and not obj.get("decorative") else "")
        # `CodeFlow.language` — "Language tag for syntax highlighting". This
        # engine ships no lexer, so the tag does not colourise; carrying it onto
        # the group is what lets a consumer that DOES highlight use what the
        # author declared, instead of the tag being dropped on the floor.
        lang = obj.get("language")
        lang_attr = (f' data-language="{esc(lang)}"'
                     if isinstance(lang, str) and lang.strip() else "")
        id_attr += lang_attr
        if obj.get("decorative"):
            return f'<g{id_attr} aria-hidden="true">{inner}</g>'
        role = obj.get("role")
        alt, actual = obj.get("alt"), obj.get("actual_text")
        if role or alt or actual:
            semantic_role = role or "img"
            title = f"<title>{esc(alt)}</title>" if alt else ""
            desc = f"<desc>{esc(actual)}</desc>" if actual else ""
            label = f' aria-label="{esc(alt)}"' if alt else ""
            return (f'<g{id_attr}{flow} role="{esc(semantic_role)}"{label}>'
                    f'{title}{desc}{inner}</g>')
        if flow:
            return f'<g{id_attr}{flow}>{inner}</g>'
        if id_attr:
            # No other semantics: a bare identity (or language) group. Structural
            # only — it paints nothing and inherits everything, so it cannot
            # alter ink.
            return f'<g{id_attr}>{inner}</g>'
        return inner

    def document(self, w, h, body, lang=None, title=None, desc=None,
                 background=None, navigation=None):
        """Assemble the page `<svg>`. `lang`/`title`/`desc` are the document-level
        accessibility surface; each is omitted when absent, so a document without
        them renders byte-for-byte as before. `background` is the resolved
        CanvasObject.background; absent, the documented `white` fallback holds
        (ADR-0006's one sanctioned page-paint constant — kept byte-identical).

        `navigation` is the page's resolved `PageLink` list. It goes in
        `<metadata>` — the SVG element whose whole purpose is non-rendered
        document data — and NOT in an `<a href>`: a page-level link has no
        geometry, so wrapping ink in one would invent a hit target the author
        never placed, which is the opposite of the defect being fixed. The
        vocabulary is unprefixed and this engine's own; no namespace URI is
        minted, because minting one means claiming a domain that then has to go
        on meaning this, and an unnamespaced child of `<metadata>` is already
        valid XML."""
        defs = f"<defs>{''.join(self._defs)}</defs>" if self._defs else ""
        lang_attr = f' xml:lang="{esc(lang)}"' if lang else ""
        nav = ""
        if navigation:
            entries = "".join(
                "<link" + "".join(f' {name}="{esc(str(value))}"'
                                  for name, value in link.items()) + "/>"
                for link in navigation)
            nav = f"<metadata><links>{entries}</links></metadata>"
        meta = (nav
                + (f"<title>{esc(title)}</title>" if title else "")
                + (f"<desc>{esc(desc)}</desc>" if desc else ""))
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{fnum(w)}" height="{fnum(h)}" '
                f'viewBox="0 0 {fnum(w)} {fnum(h)}"{lang_attr}>'
                f'{meta}<rect width="100%" height="100%" fill="{esc(background) if background else "white"}"/>'
                f'{defs}{body}</svg>\n')
