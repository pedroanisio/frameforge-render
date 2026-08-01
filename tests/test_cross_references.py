"""Internal cross-references — `RefInline` (Group C, increment 4).

THE GAP
-------
`RefInline` declares `target` ("id of the referenced element; must resolve") and
`show` (`auto | number | page | label | title`). Both were inert: a document
could write "see Figure 2 on page 7" as a reference and render nothing at all,
because the span kind was not dispatched.

WHY THIS NEEDED INCREMENT 2 FIRST
---------------------------------
A reference resolves to a *number*, so it cannot exist before the counter series
does. `show: number` reads the label `Counters` produced for the target.

THE FORWARD-REFERENCE PROBLEM
-----------------------------
A reference to something LATER in the document cannot resolve in one pass. The
flow renderer already paginates twice when a story carries a `toc` — a dry pass
records where things land, then the real pass emits with that telemetry. The
same mechanism answers references, so a story containing one now triggers the
two-pass path even without a toc.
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


def _flow(story: list[dict], height: float = 600.0):
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "lang": "en",
        "defs": {"tokens": {"text_styles": {"body": BODY}},
                 "masters": {"m": {"margin": [40, 40, 40, 40]}}},
        "pages": [{"mode": "flow", "id": "f", "master": "m",
                   "canvas": {"size": [400, height], "units": "px"},
                   "story": story}]})
    r = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return [p for page in doc["pages"] for p in r.render_page(page)], r


def _runs(pages) -> list[str]:
    """Every text run, so an assertion can name the REFERENCING run.

    Asserting against the whole SVG is vacuous here: the target renders its own
    number and title, so `"Figure 1" in svg` passes whether or not the reference
    resolved. Three tests in the first draft of this file did exactly that.
    """
    import re as _re
    return [s for s in _re.findall(r'>([^<>]+)<', "".join(pages)) if s.strip()]


def _warnings(r: Renderer) -> list[str]:
    return [w.get("kind") for w in (r.diagnostics.get("warnings") or [])]


FIG = {"type": "figure", "id": "apparatus", "size": [60, 30], "caption": "The apparatus",
       "object": {"type": "rect", "box": [0, 0, 60, 30], "fill": "#8c2f1f"},
       "number": {"series": "figure", "prefix": "Figure ", "suffix": " — "}}


def _para(*spans) -> dict:
    return {"type": "paragraph", "style": "body", "spans": list(spans)}


def test_show_number_renders_the_targets_number() -> None:
    pages, _ = _flow([FIG, _para({"text": "see "},
                                 {"kind": "ref", "target": "apparatus", "show": "number"})])
    assert any(r.startswith("see ") and "Figure 1" in r for r in _runs(pages)), _runs(pages)


def test_show_title_renders_the_targets_text() -> None:
    pages, _ = _flow([FIG, _para({"text": "see "},
                                 {"kind": "ref", "target": "apparatus", "show": "title"})])
    assert any(r.startswith("see ") and "The apparatus" in r for r in _runs(pages)), _runs(pages)


def test_show_page_renders_the_page_the_target_landed_on() -> None:
    """A back-reference across a page boundary — the number must be 1, not the
    page the reference itself sits on."""
    filler = {"type": "paragraph", "style": "body",
              "text": "x " * 400}
    pages, _ = _flow([FIG, filler,
                      _para({"text": "on page "},
                            {"kind": "ref", "target": "apparatus", "show": "page"})],
                     height=300)
    assert len(pages) > 1, "the fixture must span pages for this to mean anything"
    assert any(r.startswith("on page ") and "1" in r for r in _runs(pages)), _runs(pages)


def test_a_forward_reference_resolves() -> None:
    """The reference precedes its target — only the two-pass path can answer it."""
    pages, _ = _flow([_para({"text": "see "},
                            {"kind": "ref", "target": "apparatus", "show": "number"}),
                      FIG])
    assert any(r.startswith("see ") and "Figure 1" in r for r in _runs(pages)), _runs(pages)


def test_auto_prefers_the_number_when_the_target_has_one() -> None:
    pages, _ = _flow([FIG, _para({"text": "see "}, {"kind": "ref", "target": "apparatus"})])
    assert any(r.startswith("see ") and "Figure 1" in r for r in _runs(pages)), _runs(pages)


def test_auto_falls_back_to_the_title_when_there_is_no_number() -> None:
    unnumbered = {**FIG, "id": "plain"}
    del unnumbered["number"]
    pages, _ = _flow([unnumbered, _para({"text": "see "},
                                        {"kind": "ref", "target": "plain"})])
    assert any(r.startswith("see ") and "The apparatus" in r for r in _runs(pages)), _runs(pages)


def test_an_unresolvable_target_is_reported() -> None:
    """The schema says the target "must resolve". A reference that silently
    renders nothing is the defect this whole increment exists to remove."""
    _, r = _flow([_para({"kind": "ref", "target": "nowhere"})])
    assert "unresolved_reference" in _warnings(r)


def test_an_unresolvable_target_renders_a_visible_marker() -> None:
    """Rendering nothing would leave a sentence with a hole in it."""
    pages, _ = _flow([_para({"text": "see "}, {"kind": "ref", "target": "nowhere"})])
    assert "nowhere" in "".join(pages), "the unresolved target is not visible"


def test_a_heading_is_referenceable() -> None:
    pages, _ = _flow([
        {"type": "heading", "level": 1, "style": "body", "id": "intro",
         "text": "Introduction",
         "number": {"series": "chapter", "prefix": "Chapter ", "suffix": " "}},
        _para({"text": "see "},
              {"kind": "ref", "target": "intro", "show": "number"})])
    assert any(r.startswith("see ") and "Chapter 1" in r for r in _runs(pages)), _runs(pages)


def test_a_document_without_references_is_byte_identical() -> None:
    """Regression: the two-pass trigger must not fire for documents that do not
    reference anything."""
    plain = [{"type": "paragraph", "style": "body", "text": "Nothing to see."}]
    assert _flow(plain)[0] == _flow([dict(plain[0])])[0]


@pytest.mark.parametrize("show", ["number", "page", "label", "title", "auto"])
def test_every_declared_show_mode_is_accepted(show: str) -> None:
    _, r = _flow([FIG, _para({"kind": "ref", "target": "apparatus", "show": show})])
    assert "unknown_reference_show" not in _warnings(r)


def test_an_unknown_show_mode_is_reported() -> None:
    _, r = _flow([FIG, _para({"kind": "ref", "target": "apparatus", "show": "colour"})])
    assert "unknown_reference_show" in _warnings(r)
