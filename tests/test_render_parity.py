"""Byte-for-byte parity with the monorepo engine.

Fidelity-by-diff (test_extraction_fidelity) proves the SOURCE matches upstream.
This proves the BEHAVIOUR does: the same document, rendered by both engines in
the same interpreter, must produce identical bytes. That is the claim the whole
extraction rests on — "extracted unchanged" is a statement about pixels, not
about a diff.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
REPO = Path(os.environ.get("FRAMEFORGE_REPO", HERE.parent / "frameforge"))
FIXTURES = REPO / "tests" / "fixtures"

pytestmark = pytest.mark.skipif(
    not FIXTURES.is_dir(), reason=f"monorepo fixtures not found at {FIXTURES}")


def _load(path: Path) -> dict:
    import json
    text = path.read_text(encoding="utf-8")
    if path.suffix in (".yaml", ".yml"):
        yaml = pytest.importorskip("yaml")
        return yaml.safe_load(text)
    return json.loads(text)


def _fixture_docs() -> list[Path]:
    """A spread of the committed corpus — enough to exercise text, tables,
    connectors, flow layout and canvas resolution, without rendering all of it."""
    return sorted(FIXTURES.glob("*.fg.yaml"))[:12]


@pytest.mark.parametrize("fixture", _fixture_docs(), ids=lambda p: p.name)
def test_svg_is_byte_identical_to_the_monorepo_engine(fixture: Path) -> None:
    """Same doc, both engines, identical SVG."""
    upstream_norm = pytest.importorskip(
        "frameforge.rendering.application.normalize")
    upstream_rend = pytest.importorskip(
        "frameforge.rendering.application.renderer")

    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    want_doc = upstream_norm.normalize_doc(_load(fixture))
    got_doc = normalize_doc(_load(fixture))

    # Mirror `frameforge.conform.render_page_svgs`: one Renderer, `render_page`
    # per page, results extended — a page can emit more than one SVG.
    def pages(renderer, doc) -> list[str]:
        out: list[str] = []
        for page in doc.get("pages", []):
            if isinstance(page, dict):
                out.extend(renderer.render_page(page))
        return out

    want = pages(upstream_rend.Renderer(want_doc, str(REPO)), want_doc)
    got = pages(Renderer(got_doc, str(REPO)), got_doc)

    assert len(got) == len(want)
    for i, (a, b) in enumerate(zip(got, want)):
        assert a == b, f"{fixture.name}: page {i} diverged from the monorepo engine"


def test_the_extracted_engine_renders_without_the_monorepo_on_the_path() -> None:
    """A smoke render that touches text, a shape and a canvas — no family imports."""
    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    doc = {
        "dsl": "FrameForge",
        "version": "2.2.0",
        "profile": "diagram",
        "title": "smoke",
        "pages": [{
            "mode": "page",
            "id": "p1",
            "canvas": {"size": [200, 100], "units": "px"},
            "rendering": {"coordinate_mode": "absolute"},
            "layers": [{
                "id": "main",
                "z": 0,
                "objects": [
                    {"type": "rect", "box": [10, 10, 80, 40], "fill": "#3b6ea5"},
                    {"type": "text", "box": [10, 60, 180, 30], "text": "parity"},
                ],
            }],
        }],
    }
    solved = normalize_doc(doc)
    renderer = Renderer(solved, ".")
    svgs = [s for page in solved["pages"] for s in renderer.render_page(page)]
    assert len(svgs) == 1
    assert "<svg" in svgs[0]
    assert "parity" in svgs[0]
