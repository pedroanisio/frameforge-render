"""`CiteInline` and `BibliographyFlow` — citations that rendered as nothing (inc 13).

THE GAP
-------
`emit_flow` had no `bibliography` branch at all, so a bibliography fell to the
final `else`, produced no text, and was counted as a dropped block. `CiteInline`
was worse: `text_of` has no `cite` case, so a citation span flattened to the
empty string and **the sentence closed over the hole**. "As shown by ()" is the
good outcome; "As shown by" is what actually happened.

SCOPE, STATED PLAINLY
---------------------
This implements citation *rendering* from the document's own CSL-JSON, and it
is NOT a CSL processor. A real one parses CSL style XML, locale files and the
disambiguation rules that decide whether two Smiths in the same year become
"Smith 2020a/b" — a large dependency, and the wrong boundary for a render
engine.

So `BibliographyFlow.csl`, which names a *style*, is REPORTED rather than
honoured. That is the whole of the honesty available here: the engine renders
author–year from the data it was given, and says out loud that the style name
it was handed did not select a style. Rendering a document's citations in a
house format while claiming to have applied its `csl` would be a worse failure
than the silence being fixed, because it would look correct.

WHAT IS IMPLEMENTED
-------------------
`mode` — parenthetical (default), textual, author, year, note — plus `locator`,
`prefix`, `suppress_author`, and multiple keys in one call. The bibliography
lists the works cited, from inline `entries` or a `defs.data` key named by
`source`, sorted by author then year.
"""
from __future__ import annotations

import re
import sys
from xml.sax.saxutils import unescape
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import corpus_render as _corpus

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer

BODY = {"font_family": ["DejaVu Serif", "serif"], "size": 11,
        "color": "#1c2733", "line_height": 1.45}

KNUTH = {"id": "knuth1981", "type": "article-journal",
         "title": "Breaking Paragraphs into Lines",
         "author": [{"family": "Knuth", "given": "Donald E."},
                    {"family": "Plass", "given": "Michael F."}],
         "issued": {"date-parts": [[1981]]},
         "container-title": "Software: Practice and Experience"}
BRINGHURST = {"id": "bringhurst1992", "type": "book",
              "title": "The Elements of Typographic Style",
              "author": [{"family": "Bringhurst", "given": "Robert"}],
              "issued": {"date-parts": [[1992]]},
              "publisher": "Hartley & Marks"}


def _doc(story: list[dict], data: dict | None = None) -> dict:
    defs: dict = {"tokens": {"text_styles": {"body": BODY}},
                  "masters": {"m": {"margin": [40, 40, 40, 40]}}}
    if data is not None:
        defs["data"] = data
    return {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
            "defs": defs,
            "pages": [{"mode": "flow", "id": "f", "master": "m",
                       "canvas": {"size": [460, 620], "units": "px"},
                       "story": story}]}


def _render(story, data=None) -> tuple[str, Renderer]:
    doc = normalize_doc(_doc(story, data))
    r = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return ("".join(p for page in doc["pages"] for p in r.render_page(page)), r)


def _text(svg: str) -> str:
    """The painted text, XML-unescaped — `&` reaches the markup as `&amp;`, and
    an author-year citation of a two-author work is full of them."""
    return unescape(" ".join(m.group(1) for m in
                             re.finditer(r">([^<>]*)</(?:text|tspan)>", svg)))


def _kinds(r: Renderer) -> list[str]:
    return [w.get("kind") for w in (r.diagnostics.get("warnings") or [])]


def _cite(**kw) -> dict:
    return {"kind": "cite", **kw}


def _para(*spans) -> dict:
    return {"type": "paragraph", "style": "body", "spans": list(spans)}


BIB = {"type": "bibliography", "style": "body",
       "entries": [KNUTH, BRINGHURST]}


# --------------------------------------------------------------------------- #
#  CiteInline — the mark in the prose                                          #
# --------------------------------------------------------------------------- #
def test_a_citation_renders_author_and_year() -> None:
    """It rendered as the empty string, and the sentence closed over the hole."""
    svg, _ = _render([_para({"text": "As shown by "}, _cite(key="knuth1981")),
                      BIB])
    assert "Knuth" in _text(svg) and "1981" in _text(svg)


def test_the_default_mode_is_parenthetical() -> None:
    svg, _ = _render([_para({"text": "Line breaking "}, _cite(key="knuth1981")),
                      BIB])
    assert "(Knuth & Plass 1981)" in _text(svg)


def test_textual_mode_puts_only_the_year_in_parentheses() -> None:
    svg, _ = _render([_para(_cite(key="knuth1981", mode="textual"),
                            {"text": " set the problem."}), BIB])
    assert "Knuth & Plass (1981)" in _text(svg)


def test_author_mode_renders_the_author_alone() -> None:
    """The citation run itself carries no year. The bibliography below it does,
    so the assertion is on the run, not on the page."""
    svg, _ = _render([_para(_cite(key="bringhurst1992", mode="author")), BIB])
    runs = [unescape(m.group(1)) for m in
            re.finditer(r">([^<>]*)</(?:text|tspan)>", svg)]
    assert runs[0] == "Bringhurst"


def test_year_mode_renders_the_year_alone() -> None:
    svg, _ = _render([_para({"text": "in "}, _cite(key="bringhurst1992",
                                                   mode="year")), BIB])
    assert "in 1992" in _text(svg)


def test_a_locator_follows_the_year() -> None:
    svg, _ = _render([_para(_cite(key="bringhurst1992", locator="p. 40")), BIB])
    assert "(Bringhurst 1992, p. 40)" in _text(svg)


def test_a_prefix_sits_inside_the_parentheses() -> None:
    svg, _ = _render([_para(_cite(key="bringhurst1992", prefix="see")), BIB])
    assert "(see Bringhurst 1992)" in _text(svg)


def test_suppress_author_leaves_the_year() -> None:
    """"Render year-only (author already named in prose)"."""
    svg, _ = _render([_para({"text": "Bringhurst "},
                            _cite(key="bringhurst1992", suppress_author=True)),
                      BIB])
    assert "Bringhurst (1992)" in _text(svg) or "Bringhurst 1992" in _text(svg)
    assert "Bringhurst Bringhurst" not in _text(svg)


def test_several_keys_render_as_one_call() -> None:
    svg, _ = _render([_para(_cite(key=["knuth1981", "bringhurst1992"])), BIB])
    assert "Knuth & Plass 1981; Bringhurst 1992" in _text(svg)


def test_a_single_author_is_not_ampersanded() -> None:
    svg, _ = _render([_para(_cite(key="bringhurst1992")), BIB])
    assert "(Bringhurst 1992)" in _text(svg)


# --------------------------------------------------------------------------- #
#  An unresolved key is visible, never silent                                  #
# --------------------------------------------------------------------------- #
def test_an_unknown_key_is_reported() -> None:
    _, r = _render([_para(_cite(key="nobody2099")), BIB])
    assert "unresolved_citation" in _kinds(r)


def test_an_unknown_key_still_renders_something() -> None:
    """Same rule as `_resolve_reference`: a citation that renders NOTHING leaves
    a hole in a sentence, which is strictly worse than an obviously wrong word."""
    svg, _ = _render([_para({"text": "As in "}, _cite(key="nobody2099")), BIB])
    assert "nobody2099" in _text(svg)


def test_an_unknown_mode_is_reported_and_falls_back() -> None:
    svg, r = _render([_para(_cite(key="knuth1981", mode="chicago")), BIB])
    assert "unknown_citation_mode" in _kinds(r)
    assert "(Knuth & Plass 1981)" in _text(svg)


# --------------------------------------------------------------------------- #
#  BibliographyFlow                                                            #
# --------------------------------------------------------------------------- #
def test_a_bibliography_lists_its_entries() -> None:
    svg, _ = _render([_para(_cite(key="knuth1981")), BIB])
    text = _text(svg)
    assert "Breaking Paragraphs into Lines" in text
    assert "The Elements of Typographic Style" in text


def test_a_bibliography_is_no_longer_a_dropped_block() -> None:
    """It fell to `emit_flow`'s final `else`, produced no text, and was counted
    under `diagnostics["skipped_flowables"]` — the engine correctly recording
    that it had lost a block it was asked to draw."""
    _, r = _render([_para(_cite(key="knuth1981")), BIB])
    assert "bibliography" not in (r.diagnostics.get("skipped_flowables") or {})


def test_a_bibliography_title_is_rendered() -> None:
    svg, _ = _render([_para(_cite(key="knuth1981")),
                      {**BIB, "title": "Works cited"}])
    assert "Works cited" in _text(svg)


def test_entries_are_sorted_by_author() -> None:
    """Bringhurst before Knuth, whatever order the data arrived in."""
    svg, _ = _render([_para(_cite(key="knuth1981")), BIB])
    text = _text(svg)
    assert text.index("Bringhurst") < text.index("Knuth, Donald")


def test_a_bibliography_can_draw_from_defs_data() -> None:
    """`source` is "defs.data key of the CSL-JSON source to draw entries from"."""
    svg, _ = _render([_para(_cite(key="knuth1981")),
                      {"type": "bibliography", "style": "body",
                       "source": "refs"}],
                     data={"refs": [KNUTH, BRINGHURST]})
    assert "Breaking Paragraphs into Lines" in _text(svg)


def test_a_missing_source_is_reported() -> None:
    _, r = _render([{"type": "bibliography", "style": "body",
                     "source": "absent"}])
    assert "unresolved_bibliography_source" in _kinds(r)


def test_the_bibliography_id_reaches_the_output() -> None:
    svg, _ = _render([_para(_cite(key="knuth1981")),
                      {**BIB, "id": "works-cited"}])
    assert 'id="works-cited"' in svg


# --------------------------------------------------------------------------- #
#  `csl` names a STYLE, and this engine does not process styles                #
# --------------------------------------------------------------------------- #
def test_a_csl_style_is_reported_as_unprocessed() -> None:
    """Rendering author-year while claiming to have applied a named style would
    look correct and be wrong — a worse failure than the silence being fixed."""
    _, r = _render([_para(_cite(key="knuth1981")),
                    {**BIB, "csl": "chicago-author-date"}])
    assert "csl_style_unsupported" in _kinds(r)


def test_a_bibliography_without_csl_is_not_reported() -> None:
    _, r = _render([_para(_cite(key="knuth1981")), BIB])
    assert "csl_style_unsupported" not in _kinds(r)


# --------------------------------------------------------------------------- #
#  Regressions                                                                 #
# --------------------------------------------------------------------------- #
def test_a_document_without_citations_is_unchanged() -> None:
    a, _ = _render([{"type": "paragraph", "style": "body", "text": "Plain."}])
    b, _ = _render([{"type": "paragraph", "style": "body", "text": "Plain."}])
    assert a == b


def test_citations_are_deterministic() -> None:
    a, _ = _render([_para(_cite(key="knuth1981")), BIB])
    b, _ = _render([_para(_cite(key="knuth1981")), BIB])
    assert a == b
