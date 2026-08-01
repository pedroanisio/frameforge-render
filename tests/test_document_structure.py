"""Declared structure that never reached the artifact (increment 8).

FOUR FIELDS, ONE SHAPE OF DEFECT
--------------------------------
* ``Layer.id`` — `SvgPainter.layer_group` returns `inner` untouched, with the
  comment that a `<g data-layer>` "would shift every golden byte for zero visual
  gain". That is a cost argument, not a correctness one, and it is answered
  rather than overruled: the group is emitted **only when a layer actually
  declares an id**, so every document that does not is byte-identical and only
  documents that ask pay anything.
* ``Page.semantic`` / ``FlowSection.semantic`` — "loose semantic annotations
  (not deeply typed)". Loose is not the same as ignorable; the bag reaches the
  output as `data-semantic-*` so a tagged export or a diffing consumer can read
  what the author declared.
* ``FlowSection.lang`` — "BCP-47 language of the section".

AND THE ONE FOUND ON THE WAY
----------------------------
`render_page` passes `lang`, `title` and `desc` to `document()` for a PAGE, and
`_render_flow_pages` calls `document()` with none of them. Every page of every
flow section therefore shipped without `xml:lang`, `<title>` or `<desc>` — not
because the document failed to declare them, but because the flow branch never
asked. The document-level accessibility surface existed for fixed pages only,
which is the half that needs it least.
"""
from __future__ import annotations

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


def _render(doc: dict) -> list[str]:
    document = normalize_doc(doc)
    renderer = Renderer(document, str(HERE),
                        metrics_provider=_corpus.metrics_provider())
    return [p for page in document["pages"] for p in renderer.render_page(page)]


def _page_doc(*, layers=None, page_extra=None, doc_extra=None) -> dict:
    page = {"mode": "page", "id": "p",
            "canvas": {"size": [400, 300], "units": "px"},
            "layers": layers if layers is not None else [{"objects": [RECT]}]}
    page.update(page_extra or {})
    doc = {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
           "defs": {"tokens": {"text_styles": {"body": BODY}}},
           "pages": [page]}
    doc.update(doc_extra or {})
    return doc


def _flow_doc(**page_extra) -> dict:
    page = {"mode": "flow", "id": "f", "master": "m",
            "canvas": {"size": [400, 300], "units": "px"},
            "story": [{"type": "paragraph", "style": "body",
                       "text": "The section sets its own language."}]}
    page.update(page_extra)
    return {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
            "title": "A flow document", "description": "With a description.",
            "defs": {"tokens": {"text_styles": {"body": BODY}},
                     "masters": {"m": {"margin": [40, 40, 40, 40]}}},
            "pages": [page]}


# --------------------------------------------------------------------------- #
#  Layer.id                                                                    #
# --------------------------------------------------------------------------- #
def test_an_authored_layer_id_reaches_the_output() -> None:
    svg = _render(_page_doc(layers=[{"id": "annotations",
                                     "objects": [RECT]}]))[0]
    assert 'id="annotations"' in svg


def test_a_layer_without_an_id_emits_no_group() -> None:
    """The answer to `layer_group`'s cost objection: a document that declares no
    layer id is byte-identical to before this change."""
    svg = _render(_page_doc(layers=[{"objects": [RECT]}]))[0]
    assert "<g id=" not in svg


def test_two_layers_keep_their_own_ids() -> None:
    svg = _render(_page_doc(layers=[
        {"id": "under", "z": 0, "objects": [RECT]},
        {"id": "over", "z": 1, "objects": [dict(RECT, box=[40, 40, 80, 40])]},
    ]))[0]
    assert 'id="under"' in svg and 'id="over"' in svg


def test_the_layer_group_does_not_disturb_paint_order() -> None:
    """A structural group must not reorder ink. `under` is emitted before
    `over`, which is what z-order means."""
    svg = _render(_page_doc(layers=[
        {"id": "under", "z": 0, "objects": [RECT]},
        {"id": "over", "z": 1, "objects": [dict(RECT, box=[40, 40, 80, 40])]},
    ]))[0]
    assert svg.index('id="under"') < svg.index('id="over"')


def test_a_layer_id_is_escaped() -> None:
    svg = _render(_page_doc(layers=[{"id": 'x"><script>', "objects": [RECT]}]))[0]
    assert "<script>" not in svg


# --------------------------------------------------------------------------- #
#  Page.semantic                                                               #
# --------------------------------------------------------------------------- #
def test_page_semantic_reaches_the_output() -> None:
    svg = _render(_page_doc(page_extra={"semantic": {"role": "cover"}}))[0]
    assert 'data-semantic-role="cover"' in svg


def test_page_semantic_carries_every_key() -> None:
    svg = _render(_page_doc(page_extra={
        "semantic": {"role": "cover", "part": "front-matter"}}))[0]
    assert 'data-semantic-role="cover"' in svg
    assert 'data-semantic-part="front-matter"' in svg


def test_a_page_without_semantic_is_unchanged() -> None:
    with_it = _render(_page_doc(page_extra={"semantic": {"role": "cover"}}))[0]
    without = _render(_page_doc())[0]
    assert "data-semantic" not in without
    assert with_it != without


def test_a_semantic_key_is_escaped() -> None:
    svg = _render(_page_doc(page_extra={"semantic": {"role": 'a"><script>'}}))[0]
    assert "<script>" not in svg


# --------------------------------------------------------------------------- #
#  FlowSection.lang / semantic                                                 #
# --------------------------------------------------------------------------- #
def test_a_flow_section_language_reaches_the_page() -> None:
    svg = _render(_flow_doc(lang="fr"))[0]
    assert 'xml:lang="fr"' in svg


def test_a_flow_section_without_a_language_inherits_the_document() -> None:
    """The defect found on the way: `_render_flow_pages` called `document()`
    with no lang at all, so EVERY flow page shipped without `xml:lang` — the
    document declared one and the flow branch never asked for it."""
    svg = _render(_flow_doc())[0]
    assert 'xml:lang="en"' in svg


def test_a_flow_page_carries_the_document_title_and_description() -> None:
    """Same omission, same fix: the document-level accessibility surface was
    emitted for fixed pages only."""
    svg = _render(_flow_doc())[0]
    assert "<title>A flow document</title>" in svg
    assert "<desc>With a description.</desc>" in svg


def test_a_flow_section_semantic_reaches_the_output() -> None:
    svg = _render(_flow_doc(semantic={"role": "chapter"}))[0]
    assert 'data-semantic-role="chapter"' in svg


def test_a_flow_section_semantic_is_on_every_page_of_the_section() -> None:
    """A section's semantics belong to the whole section, not to its first leaf."""
    doc = _flow_doc(semantic={"role": "chapter"})
    doc["pages"][0]["story"] = [
        {"type": "paragraph", "style": "body", "text": "filler " * 200},
        {"type": "paragraph", "style": "body", "text": "more " * 200},
    ]
    pages = _render(doc)
    assert len(pages) > 1, "the section did not paginate; the test proves nothing"
    assert all('data-semantic-role="chapter"' in p for p in pages)
