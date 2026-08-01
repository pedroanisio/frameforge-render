"""frameforge_render — the FrameForge render engine.

Solve a FrameForge document (a plain ``dict``) into SVG, HTML or TikZ/PDF, and
report what the render actually did.

Layering (hexagonal), dependencies flowing one way::

  domain/         pure, backend-agnostic core — geometry, resolvers, layout,
                  and the diagnostics services (overflow, legibility,
                  paint intent, a11y)
  application/    use cases — Renderer, normalize, audit, table/UML/dimension
  infrastructure/ adapters — SVG / HTML / TikZ painters, LaTeX engine,
                  Chromium + cairo rasterizers, font metrics, raster post

THE ENGINE TAKES A ``dict``
---------------------------
No pydantic, no ``frameforge_api``, no ``frameforge_sdk``::

    from frameforge_render import Renderer, normalize_doc

    svgs = Renderer(normalize_doc(doc)).render_pages()

Anything that can produce a FrameForge document — the SDK, a JSON file, an LLM,
another language — can render it here. Validation is deliberately *not* this
package's job; that lives in ``frameforge_sdk``.

READING THE RENDER
------------------
The quality channels are observation-only: they never change a rendered byte.

    from frameforge_render import assess_pages, contrast_coverage

    signals = assess_pages(svgs)               # unreadable-but-rendered content
    coverage = contrast_coverage(svgs)         # how much of it could be scored

``assess_pages`` reports type below the legible floor, WCAG 2.1 contrast
failures against the ink actually painted behind the text, untrackable measure
and colliding leading. ``contrast_coverage`` reports the fraction of type the
contrast gate was able to resolve a backdrop for — the gate never guesses, so a
clean result should always be quoted with its coverage.
"""
from __future__ import annotations

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer
from frameforge_render.domain.services.citation import (
    CITATION_MODES,
    format_citation,
)
from frameforge_render.domain.services.legibility import (
    LegibilityPolicy,
    LegibilitySignal,
    assess_pages,
    contrast_coverage,
)
from frameforge_render.domain.services.numbering import (
    NUMBER_FORMATS,
    format_ordinal,
)
from frameforge_render.domain.services.overflow import OverflowSignal
from frameforge_render.domain.services.paint_intent import PaintSignal

# `format_citation` / `format_ordinal` and their enums are exported because a
# caller that composes a document has to be able to ASK what the engine will
# render for a citation or a counter, rather than reimplementing the rule and
# discovering the disagreement in the artifact. Both are pure functions over
# document data — no SVG, no fonts, no geometry.
__all__ = [
    "CITATION_MODES",
    "LegibilityPolicy",
    "LegibilitySignal",
    "NUMBER_FORMATS",
    "OverflowSignal",
    "PaintSignal",
    "Renderer",
    "assess_pages",
    "contrast_coverage",
    "format_citation",
    "format_ordinal",
    "normalize_doc",
]
