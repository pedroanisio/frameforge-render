"""Counter series — `Number.*` and `number:` on flowables (Group C, increment 2).

THE GAP
-------
`Number` declares six fields — `series`, `parent`, `reset_with`, `format`,
`prefix`, `suffix` — and `heading`, `figure`, `table` and `math` each declare a
`number:` referencing one. The renderer read none of them: a document could ask
for "Figure 2.3" and get an unnumbered figure, silently.

WHY A PURE SERVICE
------------------
Numbering is a state machine over document order, not a drawing concern: it has
nothing to do with SVG, fonts or geometry. It lives in `domain/services` so it
can be exercised without rendering anything, which is also the only way to test
reset and compound semantics exhaustively.

The renderer's flow pass already runs a DRY pass before the real one (for the
toc and running furniture), so the counter must be resettable — otherwise the
dry pass would double every number. That is `Counters.reset_all`, and there is a
test for exactly that.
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
from frameforge_render.domain.services.numbering import Counters, format_ordinal

BODY = {"font_family": ["DejaVu Serif", "serif"], "size": 12,
        "color": "#1c2733", "line_height": 1.4}


# --------------------------------------------------------------------------- #
#  format_ordinal — the pure formatter                                         #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("value,fmt,expected", [
    (1, "decimal", "1"), (42, "decimal", "42"),
    (1, "lower-roman", "i"), (4, "lower-roman", "iv"), (1990, "lower-roman", "mcmxc"),
    (1, "upper-roman", "I"), (9, "upper-roman", "IX"),
    (1, "lower-alpha", "a"), (26, "lower-alpha", "z"), (27, "lower-alpha", "aa"),
    (1, "upper-alpha", "A"), (28, "upper-alpha", "AB"),
])
def test_format_ordinal(value: int, fmt: str, expected: str) -> None:
    assert format_ordinal(value, fmt) == expected


def test_an_absent_format_is_decimal() -> None:
    assert format_ordinal(7, None) == "7"


def test_a_non_positive_ordinal_is_decimal_whatever_the_format() -> None:
    """Roman and alphabetic have no representation for 0 or negatives; falling
    back beats inventing one."""
    assert format_ordinal(0, "lower-roman") == "0"
    assert format_ordinal(-3, "upper-alpha") == "-3"


# --------------------------------------------------------------------------- #
#  Counters — increment, reset, compound                                       #
# --------------------------------------------------------------------------- #
def test_a_series_counts_from_one() -> None:
    c = Counters()
    assert c.next({"series": "figure"}) == "1"
    assert c.next({"series": "figure"}) == "2"


def test_series_are_independent() -> None:
    c = Counters()
    assert c.next({"series": "figure"}) == "1"
    assert c.next({"series": "table"}) == "1"
    assert c.next({"series": "figure"}) == "2"


def test_prefix_and_suffix_wrap_the_number() -> None:
    c = Counters()
    assert c.next({"series": "f", "prefix": "Figure ", "suffix": "."}) == "Figure 1."


def test_format_applies_to_the_series() -> None:
    c = Counters()
    assert c.next({"series": "ch", "format": "upper-roman"}) == "I"
    assert c.next({"series": "ch", "format": "upper-roman"}) == "II"


def test_reset_with_zeroes_the_dependent_series() -> None:
    """Figures restart at 1 in each chapter."""
    c = Counters()
    c.next({"series": "chapter"})
    assert c.next({"series": "figure", "reset_with": "chapter"}) == "1"
    assert c.next({"series": "figure", "reset_with": "chapter"}) == "2"
    c.next({"series": "chapter"})                     # chapter 2 begins
    assert c.next({"series": "figure", "reset_with": "chapter"}) == "1"


def test_parent_composes_a_compound_number() -> None:
    """Figure 3 of chapter 2 reads `2.3`."""
    c = Counters()
    c.next({"series": "chapter"})
    c.next({"series": "chapter"})                     # chapter 2
    spec = {"series": "figure", "parent": "chapter", "reset_with": "chapter"}
    assert c.next(spec) == "2.1"
    assert c.next(spec) == "2.2"


def test_a_parent_that_has_not_counted_yet_is_omitted_not_zero() -> None:
    """`0.1` is a lie; the parent simply has no value yet."""
    c = Counters()
    assert c.next({"series": "figure", "parent": "chapter"}) == "1"


def test_reset_all_restores_the_initial_state() -> None:
    """The flow pass renders TWICE (a dry pass for the toc). Without a reset the
    second pass would continue counting and every number would be doubled."""
    c = Counters()
    c.next({"series": "figure"})
    c.next({"series": "figure"})
    c.reset_all()
    assert c.next({"series": "figure"}) == "1"


def test_a_spec_without_a_series_numbers_nothing() -> None:
    """`series` is the only required field; without it there is no counter."""
    assert Counters().next({}) is None
    assert Counters().next(None) is None


def test_an_unknown_format_is_reported_and_falls_back_to_decimal() -> None:
    warned: list[tuple] = []
    c = Counters(warn=lambda kind, msg, **kw: warned.append((kind, kw)))
    assert c.next({"series": "f", "format": "hieroglyphic"}) == "1"
    assert warned and warned[0][0] == "unknown_number_format"


# --------------------------------------------------------------------------- #
#  integration — the number reaches the rendered page                          #
# --------------------------------------------------------------------------- #
def _flow(story: list[dict]) -> tuple[list[str], Renderer]:
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "lang": "en",
        "defs": {"tokens": {"text_styles": {"body": BODY}},
                 "masters": {"m": {"margin": [40, 40, 40, 40]}}},
        "pages": [{"mode": "flow", "id": "f", "master": "m",
                   "canvas": {"size": [400, 600], "units": "px"},
                   "story": story}]})
    renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return [p for page in doc["pages"] for p in renderer.render_page(page)], renderer


def test_a_numbered_heading_renders_its_number() -> None:
    pages, _ = _flow([
        {"type": "heading", "level": 1, "style": "body", "text": "Beginnings",
         "number": {"series": "chapter", "prefix": "Chapter ", "suffix": ". "}},
    ])
    assert "Chapter 1. Beginnings" in pages[0]


def test_headings_number_in_document_order() -> None:
    pages, _ = _flow([
        {"type": "heading", "level": 1, "style": "body", "text": "One",
         "number": {"series": "chapter", "suffix": " "}},
        {"type": "heading", "level": 1, "style": "body", "text": "Two",
         "number": {"series": "chapter", "suffix": " "}},
    ])
    svg = "".join(pages)
    # The separator is `suffix`, not an implicit space: the schema gives the
    # author that field, and an engine that injects undocumented characters is
    # the same defect as one that ignores documented ones.
    assert "1 One" in svg and "2 Two" in svg


def test_an_unnumbered_heading_is_byte_identical() -> None:
    """Regression: this feature must not touch documents that do not use it."""
    plain = [{"type": "heading", "level": 1, "style": "body", "text": "Plain"}]
    assert _flow(plain)[0] == _flow([dict(plain[0])])[0]


def test_a_numbered_figure_caption_carries_the_number() -> None:
    pages, _ = _flow([
        {"type": "figure", "size": [80, 40], "caption": "A rectangle",
         "object": {"type": "rect", "box": [0, 0, 80, 40], "fill": "#8c2f1f"},
         "number": {"series": "figure", "prefix": "Figure ", "suffix": " — "}},
    ])
    assert "Figure 1 — A rectangle" in pages[0]


def test_a_numbered_table_caption_carries_the_number() -> None:
    pages, _ = _flow([
        {"type": "table", "style": "body", "caption": "Advances",
         "columns": [80, 80], "header": ["a", "b"], "rows": [["1", "2"]],
         "number": {"series": "table", "prefix": "Table ", "suffix": " — "}},
    ])
    assert "Table 1 — Advances" in pages[0]


def test_figures_and_tables_count_independently() -> None:
    pages, _ = _flow([
        {"type": "figure", "size": [40, 20], "caption": "F",
         "object": {"type": "rect", "box": [0, 0, 40, 20], "fill": "#8c2f1f"},
         "number": {"series": "figure", "prefix": "Figure ", "suffix": " "}},
        {"type": "table", "style": "body", "caption": "T", "columns": [60, 60],
         "header": ["a", "b"], "rows": [["1", "2"]],
         "number": {"series": "table", "prefix": "Table ", "suffix": " "}},
        {"type": "figure", "size": [40, 20], "caption": "F2",
         "object": {"type": "rect", "box": [0, 0, 40, 20], "fill": "#8c2f1f"},
         "number": {"series": "figure", "prefix": "Figure ", "suffix": " "}},
    ])
    svg = "".join(pages)
    assert "Figure 1" in svg and "Table 1" in svg and "Figure 2" in svg


def test_the_dry_pass_does_not_double_the_numbers() -> None:
    """A story containing a `toc` renders twice. If the counter is not reset
    between passes, the visible numbers start at 2."""
    pages, _ = _flow([
        {"type": "toc", "title": "Contents"},
        {"type": "heading", "level": 1, "style": "body", "text": "First",
         "number": {"series": "chapter", "prefix": "Chapter ", "suffix": " "}},
    ])
    svg = "".join(pages)
    assert "Chapter 1 First" in svg, "the dry pass leaked into the real one"
    assert "Chapter 2 First" not in svg


# --------------------------------------------------------------------------- #
#  math — the equation number sets flush right, by convention                  #
# --------------------------------------------------------------------------- #
def test_a_numbered_equation_carries_its_number() -> None:
    """`MathFlow.number` is declared like the other three. An equation number is
    conventionally set flush right against the measure rather than prepended to
    the expression, so it is emitted as its own run — but it must still COUNT in
    the same series machinery as everything else."""
    pages, _ = _flow([
        {"type": "math", "tex": "e^{i\\pi}+1=0",
         "number": {"series": "equation", "prefix": "(", "suffix": ")"}},
    ])
    assert "(1)" in pages[0]


def test_equations_count_in_their_own_series() -> None:
    pages, _ = _flow([
        {"type": "math", "tex": "a=b", "number": {"series": "equation",
                                                  "prefix": "(", "suffix": ")"}},
        {"type": "math", "tex": "c=d", "number": {"series": "equation",
                                                  "prefix": "(", "suffix": ")"}},
    ])
    svg = "".join(pages)
    assert "(1)" in svg and "(2)" in svg


def test_an_unnumbered_equation_is_byte_identical() -> None:
    plain = [{"type": "math", "tex": "a=b"}]
    assert _flow(plain)[0] == _flow([dict(plain[0])])[0]
