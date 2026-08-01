"""Counter series — the state machine behind `Number` and `number:`.

Numbering is document-order state, not a drawing concern: it has nothing to do
with SVG, fonts or geometry, so it lives here and is exercised without rendering
anything. That is also the only practical way to test reset and compound
semantics exhaustively.

THE SCHEMA CONTRACT (`$defs/Number`)
------------------------------------
``series``      the counter this element numbers into — the one required field
``parent``      a parent series, for compound numbers ("2.3")
``reset_with``  a series whose increment zeroes this one (figures per chapter)
``format``      decimal | lower-roman | upper-roman | lower-alpha | upper-alpha
``prefix``      literal text before the number ("Figure ")
``suffix``      literal text after it (" — ")

All six were declared and read by nothing: a document could ask for "Figure 2.3"
and get an unnumbered figure in silence.

RESETTABILITY IS NOT OPTIONAL
-----------------------------
`Renderer._render_flow` paginates TWICE when a story carries a `toc` or the
master carries running furniture: a dry pass records where headings land, then
the real pass emits with that telemetry. A counter that survived the dry pass
would number every element twice, so the real pass would start at 2. See
`reset_all`.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

__all__ = ["NUMBER_FORMATS", "Counters", "format_ordinal"]

#: The enum the schema allows. `decimal` is the documented default.
NUMBER_FORMATS = ("decimal", "lower-roman", "upper-roman",
                  "lower-alpha", "upper-alpha")

_ROMAN = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"),
          (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"),
          (5, "v"), (4, "iv"), (1, "i"))


def _roman(value: int) -> str:
    out = []
    for amount, glyph in _ROMAN:
        while value >= amount:
            out.append(glyph)
            value -= amount
    return "".join(out)


def _alpha(value: int) -> str:
    """1 -> a, 26 -> z, 27 -> aa — bijective base-26, as list markers number."""
    out = []
    while value > 0:
        value, remainder = divmod(value - 1, 26)
        out.append(chr(ord("a") + remainder))
    return "".join(reversed(out))


def format_ordinal(value: int, fmt: str | None) -> str:
    """Render `value` in `fmt`. An absent or unknown format is decimal.

    Roman and alphabetic numerals have no representation for zero or negatives,
    so a non-positive ordinal is rendered decimal whatever the format asks —
    falling back beats inventing a glyph.
    """
    if not isinstance(value, int) or value <= 0 or fmt in (None, "decimal"):
        return str(value)
    if fmt == "lower-roman":
        return _roman(value)
    if fmt == "upper-roman":
        return _roman(value).upper()
    if fmt == "lower-alpha":
        return _alpha(value)
    if fmt == "upper-alpha":
        return _alpha(value).upper()
    return str(value)


class Counters:
    """Document-order counters for every series a document numbers into.

    ``warn(kind, message, **details)`` is the builder's diagnostics channel; a
    bare instance stays silent so the service is usable standalone.
    """

    __slots__ = ("_resets", "_values", "_warn", "_warned_formats")

    def __init__(self, warn: Callable[..., Any] | None = None) -> None:
        self._values: dict[str, int] = {}
        # series -> the series whose increment zeroes it. `reset_with` lives on
        # the DEPENDENT's spec while `next` is called for the series being
        # incremented, so the dependency is remembered the first time each
        # dependent series is seen. INSTANCE state: a class-level dict would
        # leak one document's counter topology into the next.
        self._resets: dict[str, str] = {}
        self._warn = warn
        self._warned_formats: set[str] = set()

    def reset_all(self) -> None:
        """Zero every series. Called between the dry and real flow passes."""
        self._values.clear()
        self._resets.clear()

    def value(self, series: str) -> int:
        """The current count for `series` (0 before it has counted)."""
        return self._values.get(series, 0)

    def next(self, spec: Mapping[str, Any] | None) -> str | None:
        """Increment `spec["series"]` and return its formatted label.

        Returns ``None`` when there is nothing to number — no spec, or a spec
        with no ``series``, which is the one required field. A silent ``None``
        is correct here: the caller renders the element unnumbered, exactly as
        it did before this service existed.
        """
        if not isinstance(spec, Mapping):
            return None
        series = spec.get("series")
        if not isinstance(series, str) or not series.strip():
            return None
        series = series.strip()

        source = spec.get("reset_with")
        if isinstance(source, str) and source.strip():
            self._resets[series] = source.strip()

        count = self._values.get(series, 0) + 1
        self._values[series] = count
        # Anything that resets WITH this series restarts now. Done before the
        # label is composed so a parent's own increment cannot be seen as a
        # reset of itself.
        for name in list(self._values):
            if name != series and self._resets.get(name) == series:
                self._values[name] = 0

        fmt = spec.get("format")
        if fmt is not None and fmt not in NUMBER_FORMATS:
            if fmt not in self._warned_formats and self._warn is not None:
                self._warned_formats.add(str(fmt))
                self._warn("unknown_number_format",
                           f"number format {fmt!r} is not one of "
                           f"{', '.join(NUMBER_FORMATS)} — numbered as decimal",
                           value=fmt, series=series)
            fmt = None

        label = format_ordinal(count, fmt)
        parent = spec.get("parent")
        if isinstance(parent, str) and self._values.get(parent.strip(), 0) > 0:
            # A parent that has not counted yet is OMITTED, not rendered as 0:
            # "0.1" is a lie about a chapter that does not exist.
            label = f"{format_ordinal(self._values[parent.strip()], fmt)}.{label}"
        return f"{spec.get('prefix') or ''}{label}{spec.get('suffix') or ''}"

