"""The pixel-level regression floor — self-contained, and honest about its size.

WHAT THIS REPLACED, AND WHY
---------------------------
`test_render_parity.py` rendered monorepo fixtures with both this engine and
`frameforge.rendering` and asserted byte-identical SVG. It was the right idea
with two defects that made a green suite meaningless:

  * IT SKIPPED ITSELF. The comparison ran behind `pytest.importorskip`, so in
    any checkout without the monorepo installed all 12 cases skipped and
    `make check` still reported success. The claim "extracted unchanged is a
    statement about pixels" was not being checked at all.
  * IT SILENTLY CAPPED ITSELF at `sorted(...)[:12]` of 53 fixtures. 41 were
    never compared, and nothing said so.

Both are gone. Fixtures and their expected SVG live in this repository, so the
floor needs no sibling checkout and has nothing to skip; a fixture whose golden
is missing FAILS rather than passing quietly; and `test_corpus_coverage_is_
reported` prints the corpus size every run so it can never look bigger than it
is. The corpus is grown deliberately with `tooling/bless_golden.py --add`.
"""
from __future__ import annotations

from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
FIXTURES = HERE / "tests" / "fixtures"
GOLDEN = HERE / "tests" / "golden"


def _fixtures() -> list[Path]:
    return sorted(FIXTURES.glob("*.fg.yaml"))


def _render(fixture: Path) -> list[str]:
    import yaml as _yaml

    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    doc = normalize_doc(_yaml.safe_load(fixture.read_text(encoding="utf-8")))
    renderer = Renderer(doc, str(HERE))
    pages: list[str] = []
    for page in doc.get("pages", []):
        if isinstance(page, dict):
            pages.extend(renderer.render_page(page))
    return pages


@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_fixture_renders_to_its_golden_svg(fixture: Path) -> None:
    """Byte-for-byte. A drift here means rendered pixels moved."""
    stem = fixture.name.removesuffix(".fg.yaml")
    golden_dir = GOLDEN / stem
    assert golden_dir.is_dir(), (
        f"{stem} is in the corpus with no golden. Record it:\n"
        f"    python tooling/bless_golden.py --rebless {stem}")

    expected = sorted(golden_dir.glob("page-*.svg"))
    produced = _render(fixture)

    assert len(produced) == len(expected), (
        f"{stem}: rendered {len(produced)} page(s), {len(expected)} golden(s) on "
        f"disk — the page count itself moved")

    for page_svg, golden in zip(produced, expected):
        want = golden.read_text(encoding="utf-8")
        assert page_svg == want, (
            f"{stem}: {golden.name} diverged. If the change is INTENDED:\n"
            f"    python tooling/bless_golden.py --rebless {stem}")


def test_every_golden_has_a_fixture() -> None:
    """No orphans: a golden whose fixture was removed is dead weight that would
    otherwise sit in the tree looking like coverage."""
    stems = {p.name.removesuffix(".fg.yaml") for p in _fixtures()}
    orphans = sorted(d.name for d in GOLDEN.glob("*") if d.is_dir()
                     and d.name not in stems)
    assert orphans == [], f"golden directories with no fixture: {orphans}"


def test_corpus_coverage_is_reported(capsys: pytest.CaptureFixture[str]) -> None:
    """NO SILENT CAPS. The corpus is being rebuilt incrementally, so every run
    states its actual size. This test cannot fail on size — it exists so the
    number is never invisible, which is exactly how the old `[:12]` cap hid 41
    uncompared fixtures.
    """
    fixtures = _fixtures()
    pages = sum(len(list((GOLDEN / f.name.removesuffix('.fg.yaml')).glob("*.svg")))
                for f in fixtures)
    with capsys.disabled():
        print(f"\n  golden corpus: {len(fixtures)} fixture(s), {pages} page(s) pinned")
    assert all((GOLDEN / f.name.removesuffix(".fg.yaml")).is_dir() for f in fixtures)


def test_the_engine_renders_without_the_monorepo_on_the_path() -> None:
    """A smoke render that touches text, a shape and a canvas — no family imports.

    Kept verbatim from the retired parity module: it is the one assertion there
    that never depended on the monorepo.
    """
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
