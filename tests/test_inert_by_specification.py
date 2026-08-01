"""Fields that are inert BY SPECIFICATION, pinned so they stop reading as gaps.

WHY THIS FILE EXISTS
--------------------
`tooling/schema_inertness.py` reports every declared field whose deletion does
not change the render. That set contains two very different things:

1. **Defects** — a field the schema documents and the renderer ignores. Every
   one of these found in the 2026-08-01 audit has now been implemented.
2. **Fields the schema itself says do not render.** `Page.meta` is "never
   interpreted by the renderer". `Page.notes` is "not rendered". `Page.post`
   applies "to the rasterized PNG only; vector output unaffected". A `bind` is
   "resolved at expansion", before this engine sees the document.

Reporting the second group alongside the first is how a corpus-bounded audit
produces a permanent, irreducible backlog: every future reader re-derives that
`Page.meta` is fine, or worse, "fixes" it by emitting an annotation bag into the
artifact and breaking the guarantee that it is never interpreted.

So the second group is pinned HERE, as executable claims. A field in this file
is inert on purpose, the reason is the schema's own words, and if one of them
ever starts changing the render, a test fails and someone has to say why.

THIS IS NOT AN EXEMPTION LIST
-----------------------------
Nothing is excused from the audit by appearing here. Each clause asserts the
POSITIVE contract — the render is byte-identical with and without the field —
which is a stronger statement than "we decided not to look at it". A field that
quietly started rendering would fail, and so would one that was supposed to be
carried and stopped being.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import corpus_render as _corpus

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer

BODY = {"font_family": ["DejaVu Serif", "serif"], "size": 12,
        "color": "#1c2733", "line_height": 1.4}
RECT = {"type": "rect", "id": "r", "box": [20, 20, 120, 60], "fill": "#8c2f1f"}


def _render(doc: dict) -> tuple[str, Renderer]:
    document = normalize_doc(doc)
    r = Renderer(document, str(HERE), metrics_provider=_corpus.metrics_provider())
    return ("".join(p for page in document["pages"] for p in r.render_page(page)), r)


def _doc(*, page_extra=None, doc_extra=None, objects=None) -> dict:
    page = {"mode": "page", "id": "p",
            "canvas": {"size": [400, 300], "units": "px"},
            "layers": [{"objects": objects if objects is not None else [RECT]}]}
    page.update(page_extra or {})
    doc = {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
           "defs": {"tokens": {"text_styles": {"body": BODY}}},
           "pages": [page]}
    doc.update(doc_extra or {})
    return doc


# --------------------------------------------------------------------------- #
#  Annotation bags — "never interpreted by the renderer"                       #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("where,payload", [
    ("page", {"meta": {"author": "someone", "ticket": "FF-1"}}),
    ("document", {"meta": {"pipeline": "nightly"}}),
])
def test_an_annotation_bag_never_reaches_the_render(where: str, payload: dict) -> None:
    """`meta` is documented "Free-form annotation bag; never interpreted by the
    renderer". Emitting it would break exactly that promise — and unlike
    `semantic`, which the schema calls a semantic ANNOTATION and this engine now
    carries as `data-semantic-*`, `meta` is explicitly not for the artifact."""
    with_bag = _render(_doc(page_extra=payload) if where == "page"
                       else _doc(doc_extra=payload))[0]
    without = _render(_doc())[0]
    assert with_bag == without
    assert "someone" not in with_bag and "nightly" not in with_bag


def test_an_object_meta_bag_never_reaches_the_render() -> None:
    tagged = _render(_doc(objects=[{**RECT, "meta": {"role": "hero"}}]))[0]
    plain = _render(_doc())[0]
    assert tagged == plain


# --------------------------------------------------------------------------- #
#  Page.notes — "Author/presenter notes (not rendered)"                        #
# --------------------------------------------------------------------------- #
def test_presenter_notes_are_not_rendered() -> None:
    """The parenthetical in the schema is the whole specification. A deck's
    speaker notes appearing on the slide is the failure this prevents."""
    with_notes = _render(_doc(page_extra={
        "notes": ["Remember to mention the closure.", "Then pause."]}))[0]
    without = _render(_doc())[0]
    assert with_notes == without
    assert "Remember to mention" not in with_notes


# --------------------------------------------------------------------------- #
#  Raster post effects — "vector output unaffected"                            #
# --------------------------------------------------------------------------- #
def test_raster_post_effects_do_not_change_the_vector_output() -> None:
    """`Page.post` is "Raster-stage post effects ... applied to the rasterized
    PNG only; vector output unaffected". Bloom, grain and humanize are inert in
    SVG BECAUSE THAT IS THE CONTRACT, not because they were forgotten."""
    posted, r = _render(_doc(page_extra={
        "post": {"bloom": {"radius": 8, "strength": 0.6, "threshold": 0.7},
                 "grain": {"amount": 0.2, "seed": 7, "monochrome": True}}}))
    plain, _ = _render(_doc())
    stripped = posted.replace('<g data-semantic', '<g data-semantic')
    assert stripped == plain


def test_declaring_raster_post_effects_is_reported() -> None:
    """Inert-by-contract is not the same as silent. A vector consumer has to be
    told that the effects it declared are not in the file it is holding."""
    _, r = _render(_doc(page_extra={"post": {"bloom": {"radius": 8}}}))
    kinds = [w.get("kind") for w in (r.diagnostics.get("warnings") or [])]
    assert "post_raster_only" in kinds


# --------------------------------------------------------------------------- #
#  bind — "resolved at expansion"                                              #
# --------------------------------------------------------------------------- #
def test_a_data_binding_is_not_a_render_time_concern() -> None:
    """`bind` is "Data-binding expression/reference (resolved at expansion)".
    Expansion happens before this engine sees the document; a renderer that
    tried to resolve one would be doing the SDK's job with none of its data."""
    bound = _render(_doc(objects=[{**RECT, "bind": "$.items[0].colour"}]))[0]
    plain = _render(_doc())[0]
    assert bound == plain


# --------------------------------------------------------------------------- #
#  Document contract metadata                                                  #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("field,value", [
    ("version", "2.8.0"),
    ("profile", "print"),
])
def test_document_contract_metadata_does_not_paint(field: str, value: str) -> None:
    """`version` says which document revision the file speaks and `profile`
    which capability set it targets. Both are read by validation and neither is
    ink; a render that changed with the version string would mean the version
    string was a style."""
    changed = _render(_doc(doc_extra={field: value}))[0]
    baseline = _render(_doc())[0]
    assert changed == baseline


# --------------------------------------------------------------------------- #
#  The negative control                                                        #
# --------------------------------------------------------------------------- #
def test_this_file_does_not_excuse_a_field_that_should_render() -> None:
    """The guard against this file becoming a place to bury defects.

    `Page.semantic` reads like the bags above — "loose ... not deeply typed" —
    and is NOT in this file, because the schema calls it a semantic annotation
    for the page rather than something never interpreted. It must still change
    the render. If someone ever moves it here to silence the audit, this fails.
    """
    with_semantic = _render(_doc(page_extra={"semantic": {"role": "cover"}}))[0]
    without = _render(_doc())[0]
    assert with_semantic != without, (
        "Page.semantic stopped reaching the artifact; it is not inert by "
        "specification and must not be treated as such")
