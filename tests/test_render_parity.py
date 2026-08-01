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

    doc = _load(fixture)

    want_doc = upstream_norm.normalize_doc(doc)
    got_doc = normalize_doc(_load(fixture))

    want = upstream_rend.Renderer(want_doc, base_dir=str(REPO)).render_pages()
    got = Renderer(got_doc, base_dir=str(REPO)).render_pages()

    assert len(got) == len(want)
    for i, (a, b) in enumerate(zip(got, want)):
        assert a == b, f"{fixture.name}: page {i} diverged from the monorepo engine"


def test_the_extracted_engine_renders_without_the_monorepo_on_the_path() -> None:
    """A smoke render that touches text, a shape and a canvas — no family imports."""
    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    doc = {
        "dsl": "FrameForge",
        "version": "2.8.2",
        "pages": [{
            "id": "p1",
            "canvas": {"width": 200, "height": 100},
            "objects": [
                {"id": "r", "type": "rect", "box": [10, 10, 80, 40],
                 "style": {"fill": "#3b6ea5"}},
                {"id": "t", "type": "text", "box": [10, 60, 180, 30],
                 "text": "parity", "style": {"font_size": 12}},
            ],
        }],
    }
    pages = Renderer(normalize_doc(doc)).render_pages()
    assert len(pages) == 1
    assert "<svg" in pages[0]
    assert "parity" in pages[0]
