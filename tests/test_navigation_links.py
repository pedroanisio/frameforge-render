"""`Page.links` / `FlowSection.links` — declared navigation that went nowhere.

THE GAP
-------
`Page.links` is "Page-level navigation links", each a `PageLink` with `to`,
`label`, `relation` and `external`. `FlowSection.links` "mirrors Page.links".
Nothing read any of them: a document could declare its own reading sequence —
next, previous, parent, the canonical source of a chapter — and the render
carried none of it.

WHERE IT GOES, AND WHY NOT AN `<a>`
-----------------------------------
A page-level link has no geometry. There is nothing on the canvas to click, so
wrapping ink in `<a href>` would be inventing a hit target the author did not
place — the opposite of the defect being fixed. SVG has an element for exactly
this case: `<metadata>`, whose whole purpose is non-rendered document data.

The vocabulary is unprefixed and the engine's own — `<links><link …/></links>`.
No namespace URI is minted for it, because minting one means claiming a domain
that has to keep meaning this, and an unnamespaced child of `<metadata>` is
already valid XML.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import corpus_render as _corpus

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer

BODY = {"font_family": ["DejaVu Serif", "serif"], "size": 12,
        "color": "#1c2733", "line_height": 1.4}
RECT = {"type": "rect", "box": [20, 20, 80, 40], "fill": "#8c2f1f"}


def _render(doc: dict) -> tuple[list[str], Renderer]:
    document = normalize_doc(doc)
    renderer = Renderer(document, str(HERE),
                        metrics_provider=_corpus.metrics_provider())
    return ([p for page in document["pages"] for p in renderer.render_page(page)],
            renderer)


def _page_doc(**page_extra) -> dict:
    page = {"mode": "page", "id": "p1",
            "canvas": {"size": [400, 300], "units": "px"},
            "layers": [{"objects": [RECT]}]}
    page.update(page_extra)
    return {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
            "defs": {"tokens": {"text_styles": {"body": BODY}}},
            "pages": [page]}


def _flow_doc(**page_extra) -> dict:
    page = {"mode": "flow", "id": "s1", "master": "m",
            "canvas": {"size": [400, 300], "units": "px"},
            "story": [{"type": "paragraph", "style": "body", "text": "Copy."}]}
    page.update(page_extra)
    return {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
            "defs": {"tokens": {"text_styles": {"body": BODY}},
                     "masters": {"m": {"margin": [40, 40, 40, 40]}}},
            "pages": [page]}


def _links(svg: str) -> list[str]:
    return re.findall(r"<link\b[^>]*/>", svg)


def _kinds(renderer: Renderer) -> list[str]:
    return [w.get("kind") for w in (renderer.diagnostics.get("warnings") or [])]


# --------------------------------------------------------------------------- #
#  Page.links                                                                  #
# --------------------------------------------------------------------------- #
def test_a_page_link_reaches_the_output() -> None:
    svg, _ = _render(_page_doc(links=[{"to": "p2", "relation": "next",
                                       "label": "Next"}]))
    assert "<metadata>" in svg[0]
    assert 'to="p2"' in svg[0]


def test_a_page_link_carries_every_declared_field() -> None:
    svg, _ = _render(_page_doc(links=[{"to": "p2", "relation": "next",
                                       "label": "Chapter two"}]))
    link = _links(svg[0])[0]
    assert 'to="p2"' in link
    assert 'relation="next"' in link
    assert 'label="Chapter two"' in link


def test_an_external_link_says_so() -> None:
    svg, _ = _render(_page_doc(links=[
        {"to": "https://example.invalid/spec", "relation": "canonical",
         "external": True}]))
    link = _links(svg[0])[0]
    assert 'external="true"' in link
    assert 'to="https://example.invalid/spec"' in link


def test_several_links_are_all_carried_in_order() -> None:
    svg, _ = _render(_page_doc(links=[
        {"to": "p0", "relation": "prev"},
        {"to": "p2", "relation": "next"},
    ]))
    links = _links(svg[0])
    assert len(links) == 2
    assert 'to="p0"' in links[0] and 'to="p2"' in links[1]


def test_a_page_without_links_emits_no_metadata() -> None:
    """Regression: a document that declares none is byte-identical."""
    with_links, _ = _render(_page_doc(links=[{"to": "p2", "relation": "next"}]))
    without, _ = _render(_page_doc())
    assert "<metadata>" not in without[0]
    assert with_links[0] != without[0]


def test_a_link_is_escaped() -> None:
    svg, _ = _render(_page_doc(links=[{"to": 'x"><script>', "relation": "next"}]))
    assert "<script>" not in svg[0]


def test_the_navigation_block_paints_nothing() -> None:
    """`<metadata>` is non-rendered by definition, and the point of using it is
    that a page-level link has no geometry to hang a hit target on. Stripping
    the block must leave the page byte-identical to one that never had it."""
    with_links, _ = _render(_page_doc(links=[{"to": "p2", "relation": "next"}]))
    without, _ = _render(_page_doc())
    stripped = re.sub(r"<metadata>.*?</metadata>", "", with_links[0], flags=re.DOTALL)
    assert stripped == without[0]


# --------------------------------------------------------------------------- #
#  A link that names nothing is reported                                       #
# --------------------------------------------------------------------------- #
def test_an_internal_link_to_an_unknown_page_is_reported() -> None:
    """`to` names a page id. A link pointing at a page the document does not
    contain is exactly the class of defect this repository has already found
    twice — a well-formed declaration resolving to nothing."""
    _, renderer = _render(_page_doc(links=[{"to": "nowhere", "relation": "next"}]))
    assert "unresolved_page_link" in _kinds(renderer)


def test_an_internal_link_to_a_real_page_is_not_reported() -> None:
    doc = _page_doc(links=[{"to": "p2", "relation": "next"}])
    doc["pages"].append({"mode": "page", "id": "p2",
                         "canvas": {"size": [400, 300], "units": "px"},
                         "layers": [{"objects": [RECT]}]})
    _, renderer = _render(doc)
    assert "unresolved_page_link" not in _kinds(renderer)


def test_an_external_link_is_not_checked_against_page_ids() -> None:
    """An external target is a URL, not a page id; resolving it against the
    document would report every correct external link as broken."""
    _, renderer = _render(_page_doc(links=[
        {"to": "https://example.invalid/spec", "external": True}]))
    assert "unresolved_page_link" not in _kinds(renderer)


# --------------------------------------------------------------------------- #
#  FlowSection.links                                                           #
# --------------------------------------------------------------------------- #
def test_a_flow_section_link_reaches_every_page_of_the_section() -> None:
    doc = _flow_doc(links=[{"to": "s2", "relation": "next", "label": "Next"}])
    doc["pages"][0]["story"] = [
        {"type": "paragraph", "style": "body", "text": "filler " * 200},
        {"type": "paragraph", "style": "body", "text": "more " * 200},
    ]
    pages, _ = _render(doc)
    assert len(pages) > 1, "the section did not paginate; the test proves nothing"
    assert all('to="s2"' in p for p in pages)


def test_a_flow_section_without_links_emits_no_metadata() -> None:
    pages, _ = _render(_flow_doc())
    assert "<metadata>" not in pages[0]
