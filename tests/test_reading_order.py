"""A declared reading order must reach assistive technology.

THE DEFECT
----------
`page.reading_order` is the author saying "traverse these objects in this
sequence, not in document order". The renderer emitted it as::

    <g data-reading-order="title label_a copy_a figure_a metric_a">

`data-*` is a custom attribute. No screen reader reads it, no ARIA mapping
consumes it, and no consumer of the SVG can act on it. The page therefore
declared an alternate reading order and shipped none: assistive technology kept
traversing document order, which is the order the attribute exists to override.

`tests/fixtures/a11y-reading-order.fg.yaml` makes the claim out loud — its left
panel reads *"Assistive technology traverses these four objects in the sequence
the page declares, not in document order."* That sentence was false about the
artifact printing it. It happened to look true only because the fixture's
document order already matched its declared order, so nothing visibly
contradicted it.

An earlier fix (2026-08-01) made the *references* resolve — before it, the ids
named by `data-reading-order` pointed at no element at all. That was necessary
and not sufficient: a resolvable pointer to an inert attribute is still inert.

THE FIX
-------
`aria-flowto` is the ARIA property for exactly this — "an alternate reading
order, overriding the general default" (WAI-ARIA 1.2 §6.6.9). It is a *global*
property, so it is valid on any element including an SVG `<g>`, and it takes
element ids. Chaining each object in the declared order to its successor makes
the order the author declared the order a reader is given.

`data-reading-order` stays: it is the whole sequence in one place, which is what
a tagged-PDF export or a diffing consumer wants, and removing it would break
`test_corpus_standard`'s resolvability gate for no gain.
"""
from __future__ import annotations

import itertools
import re
import sys
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import corpus_render as _corpus

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer

FIXTURE = HERE / "tests" / "fixtures" / "a11y-reading-order.fg.yaml"
DOC = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
ORDER = DOC["pages"][0]["reading_order"]


@pytest.fixture(scope="module")
def corpus_svg() -> str:
    return "".join(_corpus.render_pages(FIXTURE))


def _render(page: dict) -> str:
    doc = {
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "order", "lang": "en", "pages": [page],
    }
    solved = normalize_doc(doc)
    renderer = Renderer(solved, str(HERE))
    return "".join(s for p in solved["pages"] for s in renderer.render_page(p))


def _page(objects: list[dict], order: list[str] | None) -> dict:
    page = {
        "mode": "page", "id": "p1",
        "canvas": {"size": [300, 200], "units": "px"},
        "rendering": {"coordinate_mode": "absolute"},
        "layers": [{"id": "main", "z": 0, "objects": objects}],
    }
    if order is not None:
        page["reading_order"] = order
    return page


def _flowto(svg: str) -> dict[str, str]:
    """id -> the id it flows to, read back out of the emitted markup."""
    out = {}
    for group in re.finditer(r"<g\b[^>]*>", svg):
        tag = group.group(0)
        oid = re.search(r'\bid="([^"]+)"', tag)
        nxt = re.search(r'\baria-flowto="([^"]+)"', tag)
        if oid and nxt:
            out[oid.group(1)] = nxt.group(1)
    return out


# --------------------------------------------------------------------------- #
#  1 · the order is expressed in something a reader consumes                   #
# --------------------------------------------------------------------------- #
def test_the_declared_order_is_chained_with_aria_flowto(corpus_svg) -> None:
    """THE REGRESSION. Every object but the last points at its successor."""
    chain = _flowto(corpus_svg)
    expected = dict(itertools.pairwise(ORDER))
    assert chain == expected, (
        f"the reading order is not expressed as aria-flowto; got {chain}")


def test_the_last_object_in_the_order_ends_the_chain(corpus_svg) -> None:
    """A cycle would trap a screen reader in the page."""
    assert f'id="{ORDER[-1]}" aria-flowto' not in corpus_svg
    assert ORDER[-1] not in _flowto(corpus_svg)


def test_the_whole_sequence_is_still_declared_in_one_place(corpus_svg) -> None:
    """`aria-flowto` is pairwise; a consumer that wants the sequence (a tagged
    PDF exporter, a diff) still gets it whole."""
    assert f'data-reading-order="{" ".join(ORDER)}"' in corpus_svg


def test_every_flowto_target_exists_in_the_document(corpus_svg) -> None:
    """`aria-flowto` naming a missing id is worse than absent: the reader is
    sent nowhere and the traversal stops."""
    for source, target in _flowto(corpus_svg).items():
        assert f'id="{target}"' in corpus_svg, (
            f"{source} flows to {target}, which no element carries")


def test_the_chain_is_a_path_not_a_fork(corpus_svg) -> None:
    """One successor per node, each id a successor at most once."""
    chain = _flowto(corpus_svg)
    targets = list(chain.values())
    assert len(targets) == len(set(targets)), f"forked reading order: {chain}"


# --------------------------------------------------------------------------- #
#  2 · paint order is untouched                                                #
# --------------------------------------------------------------------------- #
def test_declaring_an_order_does_not_reorder_the_paint(corpus_svg) -> None:
    """The 2026-07-02 regression this must never repeat: emission was reordered
    to match `reading_order`, which painted listed objects UNDER an unlisted
    background. Semantics ride along; ink does not move."""
    without = _render(_page([
        {"type": "rect", "id": "back", "box": [0, 0, 300, 200], "fill": "#eeeeee"},
        {"type": "text", "id": "front", "box": [10, 10, 200, 20], "text": "over"},
    ], order=None))
    with_order = _render(_page([
        {"type": "rect", "id": "back", "box": [0, 0, 300, 200], "fill": "#eeeeee"},
        {"type": "text", "id": "front", "box": [10, 10, 200, 20], "text": "over"},
    ], order=["front", "back"]))
    strip = lambda s: re.sub(r' (?:aria-flowto|data-reading-order)="[^"]*"', "", s)
    assert strip(with_order).replace("<g>", "").replace("</g>", "") == \
           without.replace("<g>", "").replace("</g>", ""), (
        "declaring a reading order changed the painted output")


def test_a_page_with_no_reading_order_gains_no_flowto() -> None:
    svg = _render(_page([
        {"type": "text", "id": "a", "box": [10, 10, 100, 20], "text": "a"},
        {"type": "text", "id": "b", "box": [10, 40, 100, 20], "text": "b"},
    ], order=None))
    assert "aria-flowto" not in svg


# --------------------------------------------------------------------------- #
#  3 · the order is only as good as what it names                              #
# --------------------------------------------------------------------------- #
def test_an_order_naming_a_missing_object_is_reported() -> None:
    """Silence here is how the original defect survived: an order full of names
    that resolve to nothing looks exactly like an order that works."""
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "order", "pages": [_page(
            [{"type": "text", "id": "a", "box": [10, 10, 100, 20], "text": "a"}],
            order=["a", "ghost"])],
    })
    renderer = Renderer(doc, str(HERE))
    for page in doc["pages"]:
        renderer.render_page(page)
    kinds = [w.get("kind") for w in renderer.diagnostics.get("warnings") or []]
    assert "reading_order_unresolved" in kinds, (
        f"an unresolvable reading-order reference was not reported: {kinds}")


def test_an_order_naming_a_decorative_object_is_reported() -> None:
    """`decorative: true` emits `aria-hidden`, which removes the object from the
    accessibility tree — so naming it in the reading order asks a reader to
    traverse to something that is not there. The two declarations contradict."""
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "order", "pages": [_page([
            {"type": "text", "id": "a", "box": [10, 10, 100, 20], "text": "a"},
            {"type": "rect", "id": "chrome", "box": [0, 0, 300, 200],
             "fill": "#eeeeee", "decorative": True},
        ], order=["a", "chrome"])],
    })
    renderer = Renderer(doc, str(HERE))
    for page in doc["pages"]:
        renderer.render_page(page)
    kinds = [w.get("kind") for w in renderer.diagnostics.get("warnings") or []]
    assert "reading_order_hidden" in kinds, (
        f"a decorative object in the reading order was not reported: {kinds}")


def test_a_hidden_object_is_skipped_rather_than_chained_into(corpus_svg) -> None:
    """The chain must not route a reader into an `aria-hidden` subtree."""
    hidden = set(re.findall(r'<g id="([^"]+)" aria-hidden="true"', corpus_svg))
    assert hidden, "the fixture's right panel must be aria-hidden"
    assert not (set(_flowto(corpus_svg).values()) & hidden), (
        "the reading order flows into an aria-hidden object")
