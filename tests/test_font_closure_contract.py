"""The renderer compatibility module must not fork font-closure semantics."""

from frameforge_fonts import (
    ClosureMetrics as CanonicalClosureMetrics,
)
from frameforge_fonts import (
    closure_provider as canonical_closure_provider,
)
from frameforge_fonts import (
    load_closure as canonical_load_closure,
)

from frameforge_render.application.renderer import Renderer
from frameforge_render.infrastructure import font_closure


def test_renderer_reexports_the_canonical_closure_provider():
    assert font_closure.ClosureMetrics is CanonicalClosureMetrics
    assert font_closure.closure_provider is canonical_closure_provider
    assert font_closure.load_closure is canonical_load_closure


def test_renderer_compatibility_module_keeps_the_public_surface_narrow():
    assert font_closure.__all__ == [
        "ClosureMetrics",
        "closure_provider",
        "load_closure",
    ]


def test_renderer_reports_closure_evidence_separately_from_host_metrics():
    renderer = Renderer({}, ".", metrics_provider=lambda _family, _bold: None)

    assert renderer.metrics_mode == "closure"
    assert renderer.diagnostics["metrics_mode"] == "closure"
