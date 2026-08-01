"""The cursor, the columns and the leaf break — extracted from the flow builder.

WHY THIS IS A CLASS
-------------------
`Renderer._render_flow_pages` reached 1468 lines with ten variables shared
across roughly forty-five nested closures through ``nonlocal``. Seven of those
ten were one concern: where the next line goes, and what happens when it runs
out of room. ``cy`` alone was rebound from fifteen different closures, which
means fifteen places could move the cursor and no signature said so.

That concern is this object. The emitters stay in the builder and become
CALLERS of it rather than closures OVER it, which is the whole of the change:
the coupling is now an argument list instead of a scope.

WHAT IT DELIBERATELY DOES NOT KNOW
----------------------------------
Anything about what is being drawn — no text, fonts, flowables, notes, counters
or styles. It reports that a strip is closing and the builder paints its own
furniture through the three hooks. Without that line this would be the same
function with a ``class`` statement in front of it.

A COLUMN IS NOT A PAGE
----------------------
The distinction the old `newpage()` conflated, and the reason this extraction
was worth doing:

* **advance the column** — the cursor returns to the region top and moves right.
  Nothing is flushed, no furniture is painted, and ``bottom`` is *not*
  recomputed, because a footnote called in column one belongs to the foot of the
  LEAF and the space it reserved has to hold for every column on it.
* **advance the leaf** — only from the last column. The rules are drawn, the
  hooks fire, the page is flushed and the foot is released.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

__all__ = ["FlowPaginator"]


class FlowPaginator:
    """Lay a strip of content into columns and leaves.

    ``region(leaf_index)`` returns ``(x, top, width, bottom)`` for a NEW leaf —
    the builder owns the document-global leaf counter (recto/verso parity reads
    it), so the geometry is asked for rather than computed here.

    The hooks fire in this order at a strip boundary; each is optional:

    ``on_close(bottom)``
        the strip is ending — a straddling container paints its fragment.
    ``on_flush()``
        the LEAF is ending — the foot: notes, running furniture. Not called on a
        column advance.
    ``on_reopen()``
        a fresh strip has begun — a straddling container re-opens on it.
    """

    def __init__(
        self,
        painter: Any,
        size: tuple[float, float],
        *,
        region: Callable[[int], tuple[float, float, float, float]],
        columns: int = 1,
        gap: float = 0.0,
        rule: Any = None,
        background: str | None = None,
        document_kwargs: dict | None = None,
        compose: Callable[[str], str] | None = None,
        on_close: Callable[[float], None] | None = None,
        on_flush: Callable[[], None] | None = None,
        on_reopen: Callable[[], None] | None = None,
    ) -> None:
        self._p = painter
        self._w, self._h = size
        self._region = region
        self._background = background
        self._document_kwargs = document_kwargs or {}
        # The builder's last word on a leaf's markup before it becomes a page —
        # page-level metadata groups, which are its business and not the
        # paginator's. Identity when absent.
        self._compose = compose
        self._on_close = on_close
        self._on_flush = on_flush
        self._on_reopen = on_reopen

        self.columns = max(1, int(columns or 1))
        self.gap = float(gap or 0.0)
        self.rule = rule

        #: Completed leaves, in order.
        self.pages: list[str] = []
        #: The current leaf's parts, in paint order.
        self.body: list[str] = []
        #: Which column of the region the cursor is in.
        self.column_index = 0
        #: The leaf index handed to `region` — 0-based, bumped per leaf.
        self.leaf = 0
        #: Open id anchors: [(index into `body`, id)].
        self._anchors: list[tuple[int, str]] = []

        self._region_box = self._region(self.leaf)
        self.x, self.top, self.usable, self.bottom = self._column_box(0)
        self.cy = self.top

    # -- geometry ---------------------------------------------------------- #
    def _column_box(self, index: int) -> tuple[float, float, float, float]:
        """One column of the current region. A single column IS the region, so a
        document that declares none is byte-identical to before columns existed."""
        rx, rtop, rw, rbottom = self._region_box
        if self.columns <= 1:
            return rx, rtop, rw, rbottom
        width = (rw - (self.columns - 1) * self.gap) / self.columns
        return rx + index * (width + self.gap), rtop, width, rbottom

    @property
    def column_width(self) -> float:
        return self._column_box(0)[2]

    @property
    def at_top(self) -> bool:
        """True while nothing has been placed in the current strip.

        The guard that stops a forced break from emitting a blank column or a
        blank page.
        """
        return self.cy <= self.top

    def fits(self, height: float) -> bool:
        """Room for `height` more before the CURRENT foot."""
        return self.cy + height <= self.bottom

    # -- placing ----------------------------------------------------------- #
    def place(self, svg: str) -> None:
        if svg:
            self.body.append(svg)

    def insert(self, index: int, svg: str) -> None:
        """Put `svg` behind what was placed after `index` — a container's
        background rect, which has to sit under the children it already emitted."""
        if svg:
            self.body.insert(index, svg)

    @property
    def cursor(self) -> int:
        """The current insertion point, for a caller that will `insert` later."""
        return len(self.body)

    # -- anchors ----------------------------------------------------------- #
    def open_anchor(self, oid: str) -> None:
        if isinstance(oid, str) and oid.strip():
            self._anchors.append((len(self.body), oid.strip()))

    def close_anchors(self) -> None:
        """Wrap each open anchor's parts in a `<g id>` on the CURRENT leaf.

        An SVG id must be unique, so a flowable straddling a LEAF break carries
        it on one fragment only — and the one a `ref` resolves to is where the
        element begins. A COLUMN break does not close anchors: both columns are
        the same leaf, so the id legitimately spans them.
        """
        while self._anchors:
            index, oid = self._anchors.pop()
            if len(self.body) > index:
                wrapped = self._p.a11y_wrap("".join(self.body[index:]), {"id": oid})
                self.body[index:] = [wrapped]

    # -- breaks ------------------------------------------------------------ #
    def advance(self) -> None:
        """Ran out of room: next column, or next leaf from the last column."""
        if self._on_close is not None:
            self._on_close(self.bottom)
        if self.columns > 1 and self.column_index < self.columns - 1:
            self.column_index += 1
            self.x, self.top, self.usable, _ = self._column_box(self.column_index)
            self.cy = self.top
            if self._on_reopen is not None:
                self._on_reopen()
            return
        self._turn_leaf()

    def force_page(self) -> None:
        """Turn the LEAF from any column.

        `break_before: page` inside a two-column region means the page: leaving
        the rest of the leaf blank is what was asked for.
        """
        if self._on_close is not None:
            self._on_close(self.bottom)
        self._turn_leaf()

    def _turn_leaf(self) -> None:
        self.close_anchors()
        self._paint_rules()
        self.flush(_hooks=True)
        self._p.new_page((self._w, self._h))
        self.leaf += 1
        self.column_index = 0
        self._region_box = self._region(self.leaf)
        self.x, self.top, self.usable, self.bottom = self._column_box(0)
        self.cy = self.top
        if self._on_reopen is not None:
            self._on_reopen()

    # -- output ------------------------------------------------------------ #
    def _paint_rules(self) -> None:
        """The rule between columns, once per leaf.

        It spans the REGION rather than the filled height: a rule that stopped
        where the copy stopped would tell the reader the column ended there,
        which is only true of the last one.
        """
        if self.columns < 2 or self.rule is None or not self.body:
            return
        rx, rtop, rw, rbottom = self._region_box
        width = (rw - (self.columns - 1) * self.gap) / self.columns
        for index in range(1, self.columns):
            cx = rx + index * (width + self.gap) - self.gap / 2.0
            self.body.append(self._p.line(cx, rtop, cx, rbottom, self.rule))

    def flush(self, *, _hooks: bool = False) -> None:
        """Close the current leaf, if anything was placed on it.

        An empty body produces no page: a break where nothing has been drawn
        must not emit a blank leaf.
        """
        if not _hooks:
            # A direct flush (the end of the story) still has to close its
            # anchors and draw its rules — `_turn_leaf` did both already.
            self.close_anchors()
            self._paint_rules()
        if not self.body:
            return
        if self._on_flush is not None:
            self._on_flush()
        rendered = "".join(self.body)
        if self._compose is not None:
            rendered = self._compose(rendered)
        self.pages.append(self._p.document(
            self._w, self._h, rendered,
            background=self._background, **self._document_kwargs))
        self.body = []

    def finish(self) -> list[str]:
        """Flush the last leaf and return every page."""
        self.flush()
        return self.pages
