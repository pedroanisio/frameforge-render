"""Hand-built SVG fragments for the legibility tests.

The legibility pass reads the EMITTED SVG rather than the model, so its tests
are most precise when they hand it exactly the markup under discussion — a
`fill="none"` frame over a dark ground, a `<g transform>` scope, an `rgba()`
ink. These builders keep that markup readable at the call site.
"""
from __future__ import annotations

WHITE_PAGE = '<rect width="100%" height="100%" fill="white"/>'
DARK_PAGE = '<rect width="100%" height="100%" fill="#101010"/>'


def svg(body: str, *, w: float = 794, h: float = 1123) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}">{body}</svg>')


def text(s: str, *, size: float = 15, fill: str = "#1c1c1c", x: float = 40,
         y: float = 100, weight: str | None = None, dy: float | None = None,
         lines: list[str] | None = None) -> str:
    weight_decl = f";font-weight:{weight}" if weight else ""
    runs = lines or [s]

    def dy_attr(i: int) -> str:
        return f' dy="{dy}"' if dy is not None and i else ""

    spans = "".join(f'<tspan x="{x}"{dy_attr(i)}>{t}</tspan>'
                    for i, t in enumerate(runs))
    return (f'<text y="{y}" style="font-family:Inter;font-size:{size}px;'
            f'fill:{fill}{weight_decl}">{spans}</text>')
