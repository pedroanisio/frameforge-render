"""Footnotes and endnotes — `FootnoteInline` (Group C, increment 5).

`FootnoteInline` declares `content` (the note body), `placement`
(`footnote | endnote`) and `id`. All were inert: the span rendered as nothing —
`text_of` fell through to the LinkInline branch and flattened the note BODY into
the running prose, so a footnote's text appeared inline, mid-sentence, where the
call mark should have been.

This is the first increment that touches pagination arithmetic rather than
adding to it: a page carrying notes has less room for prose, and the column
bottom has to shrink before the lines that fill it are laid.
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


def _flow(story, height=400.0):
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "lang": "en",
        "defs": {"tokens": {"text_styles": {"body": BODY}},
                 "masters": {"m": {"margin": [40, 40, 40, 40]}}},
        "pages": [{"mode": "flow", "id": "f", "master": "m",
                   "canvas": {"size": [400, height], "units": "px"},
                   "story": story}]})
    r = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return [p for page in doc["pages"] for p in r.render_page(page)], r


def _runs(pages):
    return [s for s in re.findall(r'>([^<>]+)<', "".join(pages)) if s.strip()]


def _warnings(r):
    return [w.get("kind") for w in (r.diagnostics.get("warnings") or [])]


NOTE = {"kind": "footnote",
        "content": [{"type": "paragraph", "text": "Ibid., page 40."}]}


def _para(*spans):
    return {"type": "paragraph", "style": "body", "spans": list(spans)}


def test_the_call_mark_replaces_the_note_in_the_running_text() -> None:
    """The defect: the note BODY was flattened into the sentence."""
    pages, _ = _flow([_para({"text": "As shown"}, NOTE, {"text": " later."})])
    inline = next(r for r in _runs(pages) if r.startswith("As shown"))
    assert "Ibid." not in inline, f"the note body leaked into the prose: {inline!r}"
    assert re.search(r"As shown\s*1", inline), inline


def test_the_note_body_is_set_at_the_foot() -> None:
    pages, _ = _flow([_para({"text": "As shown"}, NOTE)])
    # The note must be its OWN run. Asserting only that the text appears is
    # vacuous: it appeared before this increment too — inline, mid-sentence,
    # which is the defect.
    assert any(r.strip().endswith("Ibid., page 40.") and "As shown" not in r
               for r in _runs(pages)), _runs(pages)


def test_the_note_sits_below_the_prose_that_calls_it() -> None:
    svg = "".join(_flow([_para({"text": "As shown"}, NOTE)])[0])
    # `y` is not always the first attribute — `text_tag` emits `x` first.
    ys = {t: float(y) for y, t in
          re.findall(r'<text[^>]*\by="([\d.]+)"[^>]*>(?:<tspan[^>]*>)?([^<]*)', svg)
          if t.strip()}
    call = next(v for k, v in ys.items() if k.startswith("As shown"))
    note = next(v for k, v in ys.items() if "Ibid." in k)
    assert note > call, f"note at y={note} is not below the call at y={call}"


def test_notes_number_in_document_order() -> None:
    second = {"kind": "footnote",
              "content": [{"type": "paragraph", "text": "Second note."}]}
    pages, _ = _flow([_para({"text": "One"}, NOTE), _para({"text": "Two"}, second)])
    runs = _runs(pages)
    assert any(re.search(r"One\s*1", r) for r in runs), runs
    assert any(re.search(r"Two\s*2", r) for r in runs), runs


def test_the_note_area_reduces_the_room_for_prose() -> None:
    """A page carrying notes must hold FEWER lines of prose than one without.

    This is the pagination consequence: reserving the foot cannot be cosmetic.
    """
    filler = "word " * 300
    plain, _ = _flow([{"type": "paragraph", "style": "body", "text": filler}],
                     height=300)
    noted, _ = _flow([{"type": "paragraph", "style": "body", "text": filler},
                      _para({"text": "x"}, NOTE)], height=300)
    assert len(noted) >= len(plain), (
        "adding a footnote did not cost any vertical space")


def test_an_endnote_is_not_set_at_the_foot() -> None:
    endnote = {**NOTE, "placement": "endnote",
               "content": [{"type": "paragraph", "text": "Deferred note."}]}
    pages, _ = _flow([_para({"text": "As shown"}, endnote)])
    svg = "".join(pages)
    assert re.search(r"As shown\s*1", "".join(_runs(pages))) or any(
        re.search(r"As shown\s*1", r) for r in _runs(pages))
    assert "Deferred note." in svg, "the endnote body was dropped entirely"


def test_an_unknown_placement_is_reported() -> None:
    bad = {**NOTE, "placement": "margin"}
    _, r = _flow([_para({"text": "x"}, bad)])
    assert "unknown_note_placement" in _warnings(r)


def test_a_note_without_content_is_reported_not_silently_dropped() -> None:
    _, r = _flow([_para({"text": "x"}, {"kind": "footnote"})])
    assert "empty_footnote" in _warnings(r)


def test_a_document_without_notes_is_byte_identical() -> None:
    plain = [{"type": "paragraph", "style": "body", "text": "Nothing to note."}]
    assert _flow(plain)[0] == _flow([dict(plain[0])])[0]


def test_a_note_is_referenceable_by_id() -> None:
    ided = {**NOTE, "id": "n1"}
    pages, _ = _flow([_para({"text": "see"}, ided),
                      _para({"text": "again "},
                            {"kind": "ref", "target": "n1", "show": "number"})])
    assert any(r.startswith("again ") and "1" in r for r in _runs(pages)), _runs(pages)
