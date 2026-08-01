"""The HTML lock, and the claim that HTML draws what SVG draws.

`src/frameforge_render/infrastructure/backends/html.py` has said this since the
standalone transform was deleted:

    Object-type parity is now *structural*: HTML is driven by the same builder
    as SVG, so it cannot support fewer types than SVG does.
    `tests/test_html_backend_parity.py` asserts it by comparing the marks the
    two targets emit for every oracle fixture.

That file did not exist. The architectural argument is sound — `HtmlPainter`
subclasses `SvgPainter` and the builder is shared — but "cannot" was doing work
no test was holding up, and the module citing a gate by filename is exactly how
an unwatched backend looks watched. This is that file.

WHY THE ARGUMENT NEEDS A GATE ANYWAY
------------------------------------
Structural parity holds while the delegation holds, and the delegation is
ordinary Python. An override added to `HtmlPainter` that returns early, a
`super()` call dropped from one primitive, a builder change that reaches the
painter through a hook HTML overrides — each keeps the subclass relationship
intact and silently stops drawing something. The failure mode is specific and
has happened here before: the previous HTML renderer drew 13 of the model's 34
object types and emitted the other 21 as "unsupported type" placeholders, and
that was visible only to someone opening the HTML output and looking.

THREE CLAIMS, IN ORDER OF STRENGTH
----------------------------------
1. `document.html` is byte-identical to what was blessed — the plain lock, the
   same kind of statement the SVG goldens make.
2. HTML embeds one `<svg>` per SVG golden page — the two locks describe the same
   document, so comparing them means something.
3. The MARKS agree: every drawing primitive, its geometry, its paint and its
   text, in order, in both. This is the claim the backend module makes, and the
   one that fails when a primitive quietly stops reaching HTML.

WHAT IS DELIBERATELY NOT COMPARED
---------------------------------
HTML adds structure SVG has no place for and the goldens should not pretend
otherwise: `<g class="fg-layer">` for the authored layer tree, `<g id=… class=
"fg-obj fg-…">` for object identity, derived a11y wrappers, `class="fg-ts-…"`
hooks, and the document shell. Marks are collected by walking through those
wrappers, so added structure is free and a lost primitive is not.

`<defs>` is skipped: the two backends' generated ids need not agree, and a
gradient that failed to reach a mark shows up as a changed `fill` on the mark,
which IS compared.

THE ONE PAINT DIFFERENCE, PINNED RATHER THAN EXCUSED
----------------------------------------------------
`HtmlPainter.font_style` rewrites a palette colour as `var(--fg-navy, #14213f)`
so the document is themeable with the literal as fallback. That is the only
divergence the comparison tolerates, it is tolerated only where the fallback
equals what SVG emitted, and `test_the_only_paint_difference_is_the_documented_
var_wrapper` asserts nothing else hides behind that allowance.
"""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tooling"))
import corpus_render as corpus

HERE = Path(__file__).resolve().parents[1]
FIXTURES = HERE / "tests" / "fixtures"
GOLDEN = HERE / "tests" / "golden"
HTML_ARTIFACT = "document.html"

_SVG_NS = "{http://www.w3.org/2000/svg}"
_XLINK_NS = "{http://www.w3.org/1999/xlink}"

#: The primitives a backend can fail to draw. Containers (`g`, `svg`) are walked
#: through, never recorded: HTML legitimately adds them and SVG legitimately
#: does not.
_MARKS = frozenset({"rect", "circle", "ellipse", "line", "polyline", "polygon",
                    "path", "text", "tspan", "image", "use", "foreignObject"})

#: Geometry AND paint. Paint belongs here because "drew the shape somewhere
#: invisible" and "did not draw the shape" are the same defect to a reader.
_COMPARED = ("x", "y", "cx", "cy", "r", "rx", "ry", "x1", "y1", "x2", "y2",
             "width", "height", "points", "d", "dx", "dy", "text-anchor",
             "transform", "href", _XLINK_NS + "href",
             "fill", "stroke", "stroke-width", "stroke-dasharray",
             "stroke-linecap", "stroke-linejoin", "fill-rule", "fill-opacity",
             "stroke-opacity", "opacity", "style", "clip-path", "filter", "mask")

#: `var(--fg-token, #literal)` → `#literal`. See the module docstring.
_VAR = re.compile(r"var\(--fg-[A-Za-z0-9_-]+,\s*([^)]*)\)")


def _fixtures() -> list[Path]:
    return sorted(FIXTURES.glob("*.fg.yaml"))


def _devar(value: str) -> str:
    return _VAR.sub(lambda m: m.group(1).strip(), value)


def _marks(svg: str, *, devar: bool = True) -> list[tuple]:
    """Every drawing primitive in one page, in document order.

    A mark is `(tag, ((attr, value), …), text)`. Wrappers are walked through;
    `<defs>` is skipped whole.
    """
    out: list[tuple] = []

    def walk(element: ET.Element) -> None:
        tag = element.tag.replace(_SVG_NS, "")
        if tag == "defs":
            return
        if tag in _MARKS:
            attrs = tuple(
                (name.replace(_XLINK_NS, ""),
                 _devar(element.get(name)) if devar else element.get(name))
                for name in _COMPARED if element.get(name) is not None)
            out.append((tag, attrs, (element.text or "").strip()))
        for child in element:
            walk(child)

    walk(ET.fromstring(svg))
    return out


def _golden_html(stem: str) -> str:
    path = GOLDEN / stem / HTML_ARTIFACT
    if not path.is_file():
        pytest.fail(f"{stem} has no HTML golden. Record it:\n"
                    f"    python tooling/bless_golden.py --rebless {stem}")
    return path.read_text(encoding="utf-8")


def _golden_svgs(stem: str) -> list[str]:
    return [p.read_text(encoding="utf-8")
            for p in sorted((GOLDEN / stem).glob("page-*.svg"))]


# --------------------------------------------------------------------------- #
# 1 — the lock                                                                 #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_fixture_renders_to_its_golden_html(fixture: Path) -> None:
    """Byte-for-byte, through the same pinned closure the SVG lock uses.

    The shell is inside the lock deliberately: the hoisted stylesheet, the
    `:root` palette and the page navigation are output this backend is
    responsible for, and a token that stops reaching the sheet is a real defect
    with no other gate.
    """
    stem = fixture.name.removesuffix(".fg.yaml")
    produced = corpus.render_html(fixture)
    assert produced == _golden_html(stem), (
        f"{stem}: document.html diverged. If the change is INTENDED:\n"
        f"    python tooling/bless_golden.py --rebless {stem}")


@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_the_html_golden_is_a_whole_document(fixture: Path) -> None:
    """The backend declares `one_file_per_page=False`; the artifact must be the
    document it promises, not a fragment that happens to contain marks."""
    stem = fixture.name.removesuffix(".fg.yaml")
    document = _golden_html(stem)
    assert document.startswith("<!DOCTYPE html>")
    assert document.rstrip().endswith("</html>")


# --------------------------------------------------------------------------- #
# 2 — the two locks describe the same document                                 #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_html_embeds_one_svg_per_golden_page(fixture: Path) -> None:
    """Pagination is the builder's, so both targets must reach the same page
    count. If they do not, the mark comparison below would be comparing pages
    that are not the same page — a green run that proves nothing."""
    stem = fixture.name.removesuffix(".fg.yaml")
    pages = _golden_svgs(stem)
    embedded = corpus.page_svgs(_golden_html(stem))
    assert len(embedded) == len(pages), (
        f"{stem}: {len(pages)} SVG golden page(s) but {len(embedded)} <svg> "
        f"block(s) in the HTML golden — the two targets paginated differently")


@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_the_embedded_svg_blocks_are_not_nested(fixture: Path) -> None:
    """`corpus.page_svgs` matches non-greedily, which is correct exactly while
    no `<svg>` contains another. Pin the assumption rather than trusting it."""
    stem = fixture.name.removesuffix(".fg.yaml")
    for index, block in enumerate(corpus.page_svgs(_golden_html(stem)), start=1):
        assert "<svg" not in block[len("<svg"):], (
            f"{stem} page {index}: a nested <svg> would make every page split "
            f"at the wrong boundary")


# --------------------------------------------------------------------------- #
# 3 — the claim the backend module makes                                       #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_html_draws_the_same_marks_as_the_svg_golden(fixture: Path) -> None:
    """OBJECT-TYPE PARITY, ASSERTED RATHER THAN ARGUED.

    Same primitives, same geometry, same paint, same text, same order. A type
    the builder learns is covered here the day it renders, with no edit — which
    is what makes the claim survive a future object type.
    """
    stem = fixture.name.removesuffix(".fg.yaml")
    pages = _golden_svgs(stem)
    embedded = corpus.page_svgs(_golden_html(stem))

    for index, (page, block) in enumerate(zip(pages, embedded), start=1):
        want, got = _marks(page), _marks(block)
        if want == got:
            continue
        for position, (a, b) in enumerate(zip(want, got)):
            if a != b:
                pytest.fail(
                    f"{stem} page {index}: mark {position} differs between the "
                    f"targets.\n  svg :  {a}\n  html:  {b}")
        missing = want[len(got):]
        extra = got[len(want):]
        pytest.fail(
            f"{stem} page {index}: {len(want)} mark(s) in SVG, {len(got)} in "
            f"HTML.\n  only in svg:   {missing[:3]}\n  only in html:  "
            f"{extra[:3]}")


@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_the_only_paint_difference_is_the_documented_var_wrapper(
        fixture: Path) -> None:
    """The tolerance above is narrow, and this is what keeps it narrow.

    Marks are re-collected WITHOUT the `var()` normalization. Every remaining
    difference must be an HTML value that wraps the SVG value in a `--fg-`
    custom property — the themeable-with-fallback trade `HtmlPainter.font_style`
    documents. Anything else means the normalization is absorbing a real
    divergence.
    """
    stem = fixture.name.removesuffix(".fg.yaml")
    pages = _golden_svgs(stem)
    embedded = corpus.page_svgs(_golden_html(stem))

    for index, (page, block) in enumerate(zip(pages, embedded), start=1):
        raw_want = _marks(page, devar=False)
        raw_got = _marks(block, devar=False)
        for position, (a, b) in enumerate(zip(raw_want, raw_got)):
            for (name, svg_value), (_, html_value) in zip(a[1], b[1]):
                if svg_value == html_value:
                    continue
                assert "var(--fg-" in html_value, (
                    f"{stem} page {index} mark {position}: `{name}` differs "
                    f"between the targets and it is not the documented theming "
                    f"wrapper.\n  svg :  {svg_value}\n  html:  {html_value}")
                assert _devar(html_value) == svg_value, (
                    f"{stem} page {index} mark {position}: `{name}` wraps a "
                    f"fallback that is not what SVG paints — a consumer without "
                    f"the stylesheet would render a different colour.\n"
                    f"  svg fallback:   {svg_value}\n  html:  {html_value}")


# --------------------------------------------------------------------------- #
# The corpus is not empty                                                      #
# --------------------------------------------------------------------------- #
def test_the_parity_gate_has_something_to_compare() -> None:
    """A parametrized suite over an empty list is a green suite that ran nothing
    — the exact shape of the `importorskip` failure this corpus replaced."""
    assert _fixtures(), "no fixtures: every parity assertion above was vacuous"
