"""UML / annotation-glyph sub-renderer (the out-of-core "UML zoo").

Drawing routines for the out-of-core-profile UML object family — class boxes,
lifelines, activation bars, actors, legends, chip rows, marker glyphs —
extracted from the Renderer (SRP, codebase-standards.md §13) to keep this niche
surface out of the core orchestrator.

These routines need the rendering context (the painter and the builder's
shape/text primitives), so they depend on the `RenderContext` port (ADR 0001
slice 3a) — a named, mockable contract injected as ``self._ctx`` — rather than
reaching into the concrete Renderer.
"""
from __future__ import annotations

from frameforge_render.domain.geometry import fnum, is_point, num
from frameforge_render.domain.ports import RenderContext
from frameforge_render.domain.services.stroke_resolver import Stroke

#: UML 2.5.1 §9.5.4 — visibility is written as ONE glyph, not as its keyword.
#:
#: FrameForge's document language spells visibility in words, because a document
#: is authored and read by people. UML renders it in symbols, because a class
#: diagram is read by scanning a column. The renderer is where the two meet, and
#: it used to concatenate the keyword straight onto the member name:
#: ``publicsha256: str``, which is neither language and which no round-trip can
#: parse back. A value already written as a glyph passes through untouched, and
#: a value in neither vocabulary is kept verbatim behind a space — visible and
#: unfused, never guessed at and never dropped.
#:
#: THE VOCABULARY IS THE FAMILY'S, NOT THIS MODULE'S. `frameforge_sdk`'s
#: `uml_models.Visibility` is `Literal["public", "private", "protected",
#: "package"]` and its docstring already said "Composer maps these to `+/-/#/~`
#: prefixes" — so the map below restores agreement with a contract the rest of
#: the family had been keeping alone.
VISIBILITY_GLYPHS = {
    "public": "+",
    "private": "-",
    "protected": "#",
    "package": "~",
}

#: The glyphs themselves, so an author who already writes UML is not translated
#: a second time.
_VISIBILITY_SYMBOLS = frozenset(VISIBILITY_GLYPHS.values())


def visibility_prefix(value) -> str:
    """The member-row prefix for an authored `visibility`, ready to concatenate.

    Returns "" for nothing declared, ``"<glyph> "`` for a keyword or an authored
    glyph, and ``"<token> "`` for anything else.

    THE SEPARATING SPACE IS A CROSS-REPO CONTRACT, not a preference.
    `frameforge_sdk.uml.class_diagram._format_attribute_for_width` builds
    ``f"{vis} {name}"`` and measures it to decide how wide a classifier box must
    be; this renderer then fills that box. Disagreeing by one character means
    every SDK-composed class diagram is sized against a string that is never
    drawn. (That function's docstring claims to mirror `frameforge.renderers.uml`
    — a module that no longer exists — so the mirror is now
    `tests/test_uml_notation.py`.)
    """
    if value is None:
        return ""
    token = str(value).strip()
    if not token:
        return ""
    if token in _VISIBILITY_SYMBOLS:
        return f"{token} "
    glyph = VISIBILITY_GLYPHS.get(token.casefold())
    if glyph is not None:
        return f"{glyph} "
    return f"{token} "


class UmlRenderer:
    def __init__(self, ctx: "RenderContext"):
        self._ctx = ctx

    # ---- the document's own type and palette ------------------------------- #
    # THE UML ZOO USED TO INVENT BOTH.
    #
    # Every routine below carried its own `{"family": "sans-serif", …,
    # "color": "#222"}` and its own `Stroke(color="#999")`. The class box beside
    # them resolved `fill` and `stroke` from the document's tokens correctly, so
    # a single object painted half in the author's palette and half in the
    # renderer's — and the generic `sans-serif` is a face no font closure can
    # pin, so those runs measured by estimate while the page around them
    # measured exactly.
    #
    # B0 / ADR-0006 already says what the answer is: `body` is the reserved
    # style every text surface cascades from, UML compartments included. These
    # two helpers are that cascade, stated once.

    def _text_base(self, **overrides):
        """The document's `body` cascade, as a UML row style.

        Family and colour come from the document. SIZE DOES NOT: the compartment
        ranks are UML's own scale, deliberately independent of the running text
        (a class box set at body size would not fit its own box), and each call
        site names the size it wants. What must never again be local is *which
        ink and which face* — those belong to the document.
        """
        body = self._ctx.text_style({})
        st = {"family": body.get("family") or "sans-serif",
              "family_primary": body.get("family_primary") or "sans-serif",
              "size": 11, "weight": "normal", "italic": False,
              "color": body.get("color") or "#222", "align": "center", "lh": 1.1}
        st.update(overrides)
        return st

    def _chrome_stroke(self, o, style, *, width=1.0, dash=None):
        """The stroke for chrome the object did not name individually.

        A compartment divider, a lifeline's dashed stem and the box outline are
        one rank of chrome, so they are one colour: whatever the object declared
        as its `stroke`, else the document's `rule` token, else — and only then —
        the engine's sanctioned neutral.
        """
        declared = self._ctx.shape_stroke(o, style)
        color = (declared.color if declared is not None
                 else self._ctx.color("rule") or "#999")
        return Stroke(color=color, width=width, dash=dash)

    def box(self, o, style, fill):
        box = o.get("box")
        if not (isinstance(box, list) and len(box) >= 4):
            self._ctx.note_skip()
            return ""
        x, y, w, h = (num(v, 0) for v in box[:4])
        p = self._ctx.painter
        fill = fill if fill not in (None, "") else "#fff"
        stroke = self._ctx.shape_stroke(o, style) or self._chrome_stroke(o, style)
        radius = 10 if o.get("type") == "uml.action" else self._ctx.shape_radius(o, style)
        out = [p.rect(x, y, w, h, fill, stroke, radius=radius)]

        title_rows = []
        stereotype = o.get("stereotype")
        if stereotype:
            title_rows.append(f"<<{stereotype}>>")
        if o.get("kind") and o.get("type") == "uml.node_box":
            title_rows.append(f"<<{o.get('kind')}>>")
        title_rows.append(str(o.get("name") or o.get("label") or o.get("id") or o.get("type")))

        base = self._text_base()
        cy = y + 5
        for i, text in enumerate(title_rows):
            st = {**base, "size": 10 if text.startswith("<<") else 12,
                  "weight": "bold" if i == len(title_rows) - 1 else "normal",
                  "italic": bool(o.get("abstract")) and i == len(title_rows) - 1}
            row_h = st["size"] * 1.35
            out.append(p.text_tag(x + 5, cy, max(1, w - 10), row_h,
                                  self._ctx.ellipsize(text, max(1, w - 10), st["size"], 0.58),
                                  st, vcenter=True))
            cy += row_h

        divider = self._chrome_stroke(o, style)

        def add_separator():
            out.append(p.line(x, cy + 3, x + w, cy + 3, divider))

        def add_body_rows(rows):
            nonlocal cy
            if not rows:
                return
            add_separator()
            cy += 7
            row_st = {**base, "size": 10, "align": "left", "lh": 1.05}
            for row in rows:
                if cy + row_st["size"] * 1.3 > y + h - 3:
                    break
                out.append(p.text_tag(x + 7, cy, max(1, w - 14), row_st["size"] * 1.25,
                                      self._ctx.ellipsize(row, max(1, w - 14), row_st["size"], 0.55),
                                      row_st, vcenter=False))
                cy += row_st["size"] * 1.25

        add_body_rows(self.box_attribute_rows(o))
        add_body_rows(self.box_operation_rows(o))
        return p.group("".join(out))

    def box_attribute_rows(self, o):
        t = o.get("type")
        if t == "uml.state_box":
            rows = []
            if o.get("entry"):
                rows.append(f"entry / {o.get('entry')}")
            if o.get("do"):
                rows.append(f"do / {o.get('do')}")
            return rows
        if t == "uml.component_box":
            rows = []
            provided = o.get("provided_interfaces") or []
            required = o.get("required_interfaces") or []
            if provided:
                rows.append("provides: " + ", ".join(map(str, provided)))
            if required:
                rows.append("requires: " + ", ".join(map(str, required)))
            return rows
        attrs = o.get("attributes") or []
        rows = []
        for attr in attrs:
            if not isinstance(attr, dict):
                rows.append(str(attr))
                continue
            prefix = visibility_prefix(attr.get("visibility"))
            name = attr.get("name") or attr.get("label") or ""
            typ = attr.get("type")
            mult = attr.get("multiplicity")
            default = attr.get("default")
            row = f"{prefix}{name}"
            if typ:
                row += f": {typ}"
            if mult:
                row += f" [{mult}]"
            if default is not None:
                row += f" = {default}"
            if attr.get("readonly"):
                row += " {readOnly}"
            rows.append(row)
        return rows

    def box_operation_rows(self, o):
        ops = o.get("operations") or []
        rows = []
        for op in ops:
            if not isinstance(op, dict):
                rows.append(str(op))
                continue
            prefix = visibility_prefix(op.get("visibility"))
            name = op.get("name") or op.get("label") or ""
            params = op.get("params") or op.get("parameters") or []
            if isinstance(params, list):
                params = ", ".join(p.get("name", str(p)) if isinstance(p, dict) else str(p) for p in params)
            ret = op.get("return_type") or op.get("returns")
            row = f"{prefix}{name}({params})"
            if ret:
                row += f": {ret}"
            rows.append(row)
        return rows

    def lifeline(self, o, style):
        box = o.get("box")
        if not (isinstance(box, list) and len(box) >= 4):
            self._ctx.note_skip()
            return ""
        x, y, w, h = (num(v, 0) for v in box[:4])
        head_h = max(18, min(h, num(o.get("head_height"), 42) or 42))
        p = self._ctx.painter
        stroke = self._ctx.shape_stroke(o, style) or self._chrome_stroke(o, style)
        fill = self._ctx.shape_fill(o, style) or "#fff"
        cx = x + w / 2
        ink = self._text_base()["color"]
        out = [
            p.rect(x, y, w, head_h, fill, stroke, radius=self._ctx.shape_radius(o, style)),
            p.line(cx, y + head_h, cx, y + h,
                   self._chrome_stroke(o, style, dash="5 5")),
        ]
        if o.get("actor"):
            out.extend(self.actor_glyph(cx, y + head_h / 2 - 2, min(18, head_h * 0.42), ink))
        label_x = x + (22 if o.get("actor") else 5)
        label_w = max(1, w - (27 if o.get("actor") else 10))
        st = self._text_base(size=11, weight="bold")
        rows = [str(o.get("name") or o.get("id") or "")]
        if o.get("type_name"):
            rows.append(str(o.get("type_name")))
        row_h = min(head_h / max(1, len(rows)), 15)
        start_y = y + max(3, (head_h - row_h * len(rows)) / 2)
        for i, row in enumerate(rows):
            row_st = {**st, "size": 10 if i else 11, "weight": "normal" if i else "bold"}
            out.append(p.text_tag(label_x, start_y + i * row_h, label_w, row_h,
                                  self._ctx.ellipsize(row, label_w, row_st["size"], 0.56),
                                  row_st, vcenter=True))
        return p.group("".join(out))

    def actor_glyph(self, cx, cy, size, color):
        p = self._ctx.painter
        r = size * 0.22
        head_y = cy - size * 0.42
        body_top = cy - size * 0.16
        body_bottom = cy + size * 0.32
        arm_y = cy + size * 0.02
        stroke = Stroke(color=color, width=1.1)
        # The <line> elements carry an inert fill="none" (historical); preserved
        # via `extra` for byte-identity.
        return [
            p.circle(cx, head_y, r, "none", Stroke(color=color, width=1.1)),
            p.line(cx, body_top, cx, body_bottom, stroke, extra=' fill="none"'),
            p.line(cx - size * 0.32, arm_y, cx + size * 0.32, arm_y, stroke, extra=' fill="none"'),
            p.line(cx, body_bottom, cx - size * 0.28, cy + size * 0.62, stroke, extra=' fill="none"'),
            p.line(cx, body_bottom, cx + size * 0.28, cy + size * 0.62, stroke, extra=' fill="none"'),
        ]

    def activation_bar(self, o, style, fill):
        box = o.get("box")
        if not (isinstance(box, list) and len(box) >= 4):
            self._ctx.note_skip()
            return ""
        x, y, w, h = (num(v, 0) for v in box[:4])
        fill = fill if fill not in (None, "") else "#fff"
        stroke = self._ctx.shape_stroke(o, style) or self._chrome_stroke(o, style)
        return self._ctx.painter.rect(x, y, w, h, fill, stroke)

    def glyph_box(self, o, style):
        box = o.get("box")
        if not (isinstance(box, list) and len(box) >= 4):
            self._ctx.note_skip()
            return ""
        x, y, w, h = (num(v, 0) for v in box[:4])
        t = o.get("type")
        p = self._ctx.painter
        color = self._ctx.color(o.get("color") or o.get("stroke") or "ink") or "#222"
        stroke = self._ctx.shape_stroke(o, style) or Stroke(color=color, width=1.2)
        cx, cy = x + w / 2, y + h / 2
        out = []
        if t == "uml.actor":
            out.extend(self.actor_glyph(cx, y + h * 0.42, min(w * 0.62, h * 0.55), color))
            name = o.get("name")
            if name:
                st = self._text_base(size=10, color=color, lh=1.0)
                out.append(p.text_tag(x, y + h - 18, w, 14, str(name), st, vcenter=True))
        elif t == "uml.lollipop":
            r = max(2, min(w, h) / 2 - 2)
            out.append(p.circle(cx, cy, r, "#fff", stroke))
            if o.get("name"):
                st = self._text_base(size=9, color=color, lh=1.0)
                out.append(p.text_tag(x, y + h, max(w, 48), 12, str(o.get("name")), st, vcenter=True))
        elif t == "uml.socket":
            r = max(2, min(w, h) / 2 - 2)
            d = f"M {fnum(cx + r)} {fnum(cy - r)} A {fnum(r)} {fnum(r)} 0 0 0 {fnum(cx + r)} {fnum(cy + r)}"
            out.append(p.path(d, "none", stroke))
            if o.get("name"):
                st = self._text_base(size=9, color=color, lh=1.0)
                out.append(p.text_tag(x - max(w, 48), y + h, max(w, 64), 12, str(o.get("name")), st, vcenter=True))
        else:
            kind = o.get("kind")
            if kind == "decision":
                pts = f"{fnum(cx)},{fnum(y)} {fnum(x + w)},{fnum(cy)} {fnum(cx)},{fnum(y + h)} {fnum(x)},{fnum(cy)}"
                out.append(p.poly("polygon", pts, "#fff", stroke))
                if o.get("name"):
                    st = self._text_base(size=10, color=color, lh=1.0)
                    out.append(p.text_tag(x + 4, y + h / 2 - 6, max(1, w - 8), 12, str(o.get("name")), st, vcenter=True))
            elif kind == "final":
                r = max(2, min(w, h) / 2 - 1)
                out.append(p.circle(cx, cy, r, "none", stroke))
                out.append(p.circle(cx, cy, max(1, r - 4), color, None))
            else:
                r = max(2, min(w, h) / 2 - 1)
                out.append(p.circle(cx, cy, r, color, stroke))
        return p.group("".join(out))

    def legend(self, o):
        out = []
        for item in o.get("items") or []:
            if not isinstance(item, dict):
                continue
            sample = item.get("sample")
            if isinstance(sample, dict):
                sample_obj = dict(sample)
                if sample_obj.get("type") == "rounded_rect":
                    sample_obj["type"] = "rect"
                out.append(self._ctx.obj(sample_obj))
            label = item.get("label")
            if isinstance(label, dict) and isinstance(label.get("box"), list):
                bx = label["box"]
                out.append(self._ctx.render_text(num(bx[0], 0), num(bx[1], 0), num(bx[2], 0), num(bx[3], 0),
                                            label.get("text", ""), self._ctx.text_style(label.get("style"))))
        return self._ctx.painter.group("".join(out))

    def chip_row(self, o):
        origin = o.get("origin") or o.get("position")
        if not is_point(origin):
            self._ctx.note_skip()
            return ""
        p = self._ctx.painter
        x, y = num(origin[0], 0), num(origin[1], 0)
        gap = num(o.get("gap"), 6) or 0
        height = num(o.get("height"), 18) or 18
        fill = self._ctx.color(o.get("fill") or "paper") or "#fff"
        stroke = self._ctx.color(o.get("stroke") or "rule") or "#d0d0d0"
        color = self._ctx.color(o.get("color") or "text_muted") or "#555"
        st = self._text_base(size=max(9, min(12, height - 5)), color=color, lh=1.0)
        out = []
        cursor = x
        for item in o.get("items") or []:
            if not isinstance(item, dict):
                item = {"text": str(item)}
            text = item.get("text") or item.get("label") or ""
            width = num(item.get("width"), None)
            if width is None:
                width = max(height * 1.6, self._ctx.measure(text, st["size"], 0.58) + 14)
            item_fill = self._ctx.color(item.get("fill")) or fill
            item_stroke = self._ctx.color(item.get("stroke")) or stroke
            item_color = self._ctx.color(item.get("color")) or color
            item_st = {**st, "color": item_color}
            out.append(p.rect(cursor, y, width, height, item_fill,
                              Stroke(color=item_stroke, width=1), radius=height / 2))
            out.append(p.text_tag(cursor, y, width, height, text, item_st, vcenter=True))
            cursor += width + gap
        return p.group("".join(out)) if out else ""

    def marker_glyph(self, o):
        pos = o.get("position") or o.get("origin")
        if not is_point(pos):
            self._ctx.note_skip()
            return ""
        size = num(o.get("size"), None)
        if size is None:
            meta = o.get("meta") if isinstance(o.get("meta"), dict) else {}
            migration = meta.get("_fg1_migration") if isinstance(meta.get("_fg1_migration"), dict) else {}
            size = num(migration.get("size"), 12) or 12
        x, y = num(pos[0], 0), num(pos[1], 0)
        half = size / 2
        color = self._ctx.color(o.get("color") or o.get("stroke") or "ink") or "#111"
        fill = color if "filled" in str(o.get("kind") or "") else "none"
        points = (
            f"{fnum(x)},{fnum(y - half)} {fnum(x + half)},{fnum(y)} "
            f"{fnum(x)},{fnum(y + half)} {fnum(x - half)},{fnum(y)}"
        )
        return self._ctx.painter.poly("polygon", points, fill,
                                  Stroke(color=color, width=1.4))
