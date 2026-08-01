"""Inline runs must survive the line break.

THE DEFECT
----------
`text.spans` declares runs — an emphasised word, an aside, a link — and the
renderer resolved each one's style correctly. Then it threw the styles away the
moment the copy wrapped.

`render_text` gated the styled path on ``single_span_line``::

    single_span_line = spans and len(lines) == 1 and lines[0] == content

One line kept its runs. Two lines fell back to `text_block`, which sets the
whole paragraph in the parent style. So the feature worked exactly in the case
where it is least needed (a label short enough not to wrap) and silently
vanished in the case it exists for (a paragraph with emphasis in it).

Measured on `tests/fixtures/text-spans-inline.fg.yaml`, whose left panel
declares five runs of which two are styled: the golden contained **zero**
per-run style. Its own `description` says a regression that drops per-run style
"collapses the left panel into the right" — which is what had happened, with
the golden blessed from the collapsed output, so the gate was green over it.

WHY THE FIX IS SMALL
--------------------
The machinery already existed. `flow_layout.slice_runs` re-applies runs to one
laid-out line by character offset, and the span-aware JUSTIFY path already used
it. The ragged path could not, because `wrap_words` returns bare strings with no
offsets. `flow_layout.line_offsets` supplies them, and the two paths converge.

The second half of the defect only became reachable once the first was fixed:
the span-justify path flushed its lines with ``textLength lengthAdjust="spacing"``,
the letterspacing that `test_justification.py` removed from plain prose. Runs
that now survive justification must open WORD gaps like everything else.
"""
from __future__ import annotations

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
from frameforge_render.domain.services import flow_layout as fl

FIXTURE = HERE / "tests" / "fixtures" / "text-spans-inline.fg.yaml"
DOC = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
STYLES = DOC["defs"]["tokens"]["text_styles"]

#: The two run styles the fixture declares, read from the fixture so a rescale
#: or a palette change cannot leave this test asserting a stale literal.
EMPHASIS_COLOR = DOC["defs"]["tokens"]["colors"][STYLES["emphasis"]["color"]]
ASIDE_COLOR = DOC["defs"]["tokens"]["colors"][STYLES["aside"]["color"]]
BODY_COLOR = DOC["defs"]["tokens"]["colors"][STYLES["body"]["color"]]


@pytest.fixture(scope="module")
def corpus_svg() -> str:
    return "".join(_corpus.render_pages(FIXTURE))


def _group(svg: str, oid: str) -> str:
    """The `<g id="…">` subtree for one object, balanced.

    Non-greedy regex is not enough: the group nests a clip-path group, so
    `.*?</g>` stops at the inner close. And the opening tag now carries
    `aria-flowto`, so it is matched by prefix rather than exactly.
    """
    open_at = re.search(rf'<g id="{re.escape(oid)}"[^>]*>', svg)
    assert open_at, f"{oid} is not in the render"
    depth, i = 0, open_at.start()
    for tag in re.finditer(r"<g\b[^>]*>|</g>", svg[open_at.start():]):
        depth += 1 if tag.group(0) != "</g>" else -1
        if depth == 0:
            return svg[i:open_at.start() + tag.end()]
    raise AssertionError(f"unbalanced group for {oid}")


def _copy_a(svg: str) -> str:
    """The left panel's paragraph — the one carrying the five runs."""
    return _group(svg, "copy_a")


def _render(doc: dict) -> str:
    solved = normalize_doc(doc)
    renderer = Renderer(solved, str(HERE))
    return "".join(s for page in solved["pages"]
                   for s in renderer.render_page(page))


def _page(objects: list[dict], size=(300, 200)) -> dict:
    """The smallest document that reaches `render_text` with spans."""
    return {
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "spans", "lang": "en",
        "pages": [{
            "mode": "page", "id": "p1",
            "canvas": {"size": list(size), "units": "px"},
            "rendering": {"coordinate_mode": "absolute"},
            "layers": [{"id": "main", "z": 0, "objects": objects}],
        }],
    }


# --------------------------------------------------------------------------- #
#  1 · the offset map: wrapped lines can be located in their source            #
# --------------------------------------------------------------------------- #
def test_line_offsets_locates_each_wrapped_line_in_the_source() -> None:
    """`wrap_words` collapses whitespace, so the offsets must be recovered by
    walking tokens rather than by string search (which would mislocate a
    repeated word)."""
    source = "the cat sat on the mat"
    lines = ["the cat", "sat on the", "mat"]
    spans = fl.line_offsets(source, lines)
    assert spans == [(0, 7), (8, 18), (19, 22)]
    assert [source[a:b] for a, b in spans] == lines


def test_line_offsets_survives_a_repeated_word() -> None:
    """A naive `source.find(line)` maps the second "the" to the first."""
    source = "the the the"
    spans = fl.line_offsets(source, ["the", "the the"])
    assert spans == [(0, 3), (4, 11)]


def test_line_offsets_handles_a_hard_broken_overlong_token() -> None:
    """An unbreakable token wider than the column is split mid-word; each piece
    is still a contiguous slice of the source."""
    source = "supercalifragilistic"
    spans = fl.line_offsets(source, ["supercali", "fragilistic"])
    assert spans == [(0, 9), (9, 20)]


def test_line_offsets_refuses_lines_it_cannot_reconcile() -> None:
    """`None` — never a guess. An ellipsized or transformed line does not
    correspond to its source, and slicing runs against a wrong offset would
    paint the emphasis onto the wrong word, which is worse than not painting
    it at all."""
    assert fl.line_offsets("the cat sat", ["the cat", "sat…"]) is None
    assert fl.line_offsets("the cat sat", ["THE CAT", "SAT"]) is None


def test_line_offsets_of_a_single_line_is_the_whole_source() -> None:
    assert fl.line_offsets("one line", ["one line"]) == [(0, 8)]


# --------------------------------------------------------------------------- #
#  2 · the runs reach the wrapped render                                       #
# --------------------------------------------------------------------------- #
def test_a_wrapped_span_paragraph_keeps_its_run_styles(corpus_svg) -> None:
    """THE REGRESSION. The fixture declares two styled runs; before the fix the
    wrapped paragraph carried none."""
    block = _copy_a(corpus_svg)
    assert EMPHASIS_COLOR in block, (
        f"the emphasis run lost its colour ({EMPHASIS_COLOR}) on wrapping — "
        f"the paragraph was flattened to the parent style")
    assert ASIDE_COLOR in block, (
        f"the aside run lost its colour ({ASIDE_COLOR}) on wrapping")


def test_the_emphasis_run_keeps_its_weight_too(corpus_svg) -> None:
    """`emphasis` declares `font_weight: 700`; colour alone is not the run."""
    block = _copy_a(corpus_svg)
    emphasised = [m for m in re.findall(r"<tspan[^>]*>[^<]*</tspan>", block)
                  if EMPHASIS_COLOR in m]
    assert emphasised, "no run painted in the emphasis colour"
    assert any("font-weight:700" in m for m in emphasised), (
        f"the emphasis run kept its colour but lost its weight: {emphasised}")


def test_the_aside_run_keeps_its_italic(corpus_svg) -> None:
    block = _copy_a(corpus_svg)
    aside = [m for m in re.findall(r"<tspan[^>]*>[^<]*</tspan>", block)
             if ASIDE_COLOR in m]
    assert aside, "no run painted in the aside colour"
    assert any("font-style:italic" in m for m in aside), (
        f"the aside run kept its colour but lost its italic: {aside}")


def test_a_run_inherits_family_and_size_from_its_parent(corpus_svg) -> None:
    """GH P1-1: a run declaring only colour and weight must not re-materialise
    the document default family — the whole paragraph is one face."""
    block = _copy_a(corpus_svg)
    families = set(re.findall(r"font-family:([^;\"]+)", block))
    assert len(families) == 1, f"the paragraph broke into faces: {families}"
    sizes = set(re.findall(r"font-size:([\d.]+)px", block))
    assert len(sizes) == 1, f"the paragraph broke into sizes: {sizes}"


def test_the_run_texts_still_concatenate_to_the_sentence(corpus_svg) -> None:
    """Styling runs must not drop, duplicate or reorder a character.

    Each line is its own `<text>`, and the space the wrapper consumed at the
    break belongs to neither line's slice — so the lines are rejoined with one
    space, exactly as the source's collapsed whitespace reads.
    """
    block = _copy_a(corpus_svg)
    lines = ["".join(re.findall(r"<tspan[^>]*>([^<]*)</tspan>", node))
             for node in re.findall(r"<text [^>]*>.*?</text>", block)]
    declared = "".join(
        sp["text"] if isinstance(sp, dict) else sp
        for lay in DOC["pages"][0]["layers"] for o in lay["objects"]
        if o.get("id") == "copy_a" for sp in o["spans"])
    assert " ".join(" ".join(lines).split()) == " ".join(declared.split())


def test_the_two_panels_no_longer_render_identically(corpus_svg) -> None:
    """The fixture's stated purpose: three runs against one flat run. Before
    the fix the two panels were typographically identical."""
    a, b = _copy_a(corpus_svg), _group(corpus_svg, "copy_b")
    assert EMPHASIS_COLOR not in b, "the control panel is not flat"
    assert a != b, "the spans panel collapsed into the flat one"


def test_a_styled_run_that_straddles_a_line_break_is_split_not_dropped() -> None:
    """The hard case: one run's text spans two lines. It must be painted on
    both, not on the first only."""
    svg = _render(_page([{
        "type": "text", "id": "t", "box": [10, 10, 120, 80],
        "text_styles": None,
        "spans": [
            {"text": "plain start "},
            {"text": "an emphasised run long enough to cross the break",
             "style": {"color": "#8c2f1f"}},
            {"text": " plain end"},
        ],
    }]))
    lines = re.findall(r"<text [^>]*>.*?</text>", svg)
    assert len(lines) >= 2, "the fixture text did not wrap; widen the copy"
    carrying = [ln for ln in lines if "#8c2f1f" in ln]
    assert len(carrying) >= 2, (
        "the straddling run was painted on one line only — `slice_runs` was not "
        "applied per line")


def test_an_ellipsized_line_falls_back_rather_than_mispainting() -> None:
    """When the painted line no longer corresponds to its source, runs are NOT
    guessed. `plain emphasi…` has no honest offset — the ellipsis is a character
    the source never contained — so the line sets flat. That loses the emphasis,
    which is visible and recoverable; painting it onto the wrong word would be
    neither.
    """
    svg = _render(_page([{
        "type": "text", "id": "t", "box": [10, 10, 90, 24],
        "style": {"white_space": "nowrap", "text_overflow": "ellipsis"},
        "spans": [
            {"text": "plain "},
            {"text": "emphasised text truncated", "style": {"color": "#8c2f1f"}},
        ],
    }]))
    assert "…" in svg, "the fixture did not ellipsize; tighten the box"
    assert "#8c2f1f" not in svg, (
        "an ellipsized line was painted with run styles sliced against offsets "
        "that no longer describe it")


def test_a_line_capped_away_still_styles_the_lines_that_remain() -> None:
    """Clipping to the box height is NOT a reconciliation failure: the kept
    lines are still exact slices of the source, so they keep their runs."""
    svg = _render(_page([{
        "type": "text", "id": "t", "box": [10, 10, 90, 40],
        "style": {"max_lines": 2},
        "spans": [
            {"text": "plain "},
            {"text": "emphasised words that run on well past the box",
             "style": {"color": "#8c2f1f"}},
        ],
    }]))
    assert "#8c2f1f" in svg, "a clipped paragraph lost the runs it did keep"


def test_a_link_run_survives_the_wrap_as_a_real_anchor() -> None:
    """`kind: link` carries `href` on the run style as the reserved `link_href`
    key, which the backend turns into `<a href>`. Slicing runs per line must
    carry that key through — a link that wraps emits one anchor per line, which
    is what every consumer expects; dropping it on line two would leave half a
    link looking like a link and doing nothing.
    """
    svg = _render(_page([{
        "type": "text", "id": "t", "box": [10, 10, 120, 80],
        "spans": [
            {"text": "Read the "},
            {"kind": "link", "href": "https://example.org/spec",
             "text": "full specification of the wrapping rules"},
            {"text": " before filing."},
        ],
    }]))
    lines = re.findall(r"<text [^>]*>.*?</text>", svg)
    assert len(lines) >= 2, "the fixture text did not wrap; widen the copy"
    anchored = [ln for ln in lines if 'href="https://example.org/spec"' in ln]
    assert len(anchored) >= 2, (
        f"the link did not survive the line break: {len(anchored)} of "
        f"{len(lines)} lines carry the anchor")
    assert "<a href" in svg and "</a>" in svg


# --------------------------------------------------------------------------- #
#  3 · justified runs open word gaps, not letter gaps                          #
# --------------------------------------------------------------------------- #
def test_justified_spans_open_word_gaps_not_letter_gaps() -> None:
    """The span-justify path predates the letterspacing fix and kept
    `lengthAdjust="spacing"`. It was unreachable while spans never wrapped;
    fixing that made it reachable, so it must be fixed too."""
    svg = _render(_page([{
        "type": "text", "id": "t", "box": [10, 10, 200, 90],
        "style": {"align": "justify"},
        "spans": [
            {"text": "The shaper sets every line but the last to the full "},
            {"text": "column width", "style": {"color": "#8c2f1f"}},
            {"text": ", absorbing the slack in the word spaces."},
        ],
    }], size=(240, 120)))
    assert 'lengthAdjust="spacing"' not in svg, (
        "justified spans are letterspaced: the slack is spread across every "
        "glyph advance instead of the word gaps")
    assert "word-spacing:" in svg, (
        "a justified spans line must carry the per-gap slack as word-spacing")


def test_justified_spans_keep_their_run_styles() -> None:
    svg = _render(_page([{
        "type": "text", "id": "t", "box": [10, 10, 200, 90],
        "style": {"align": "justify"},
        "spans": [
            {"text": "The shaper sets every line but the last to the full "},
            {"text": "column width", "style": {"color": "#8c2f1f"}},
            {"text": ", absorbing the slack in the word spaces."},
        ],
    }], size=(240, 120)))
    assert "#8c2f1f" in svg, "justification dropped the run style"


# --------------------------------------------------------------------------- #
#  4 · nothing without spans moves                                             #
# --------------------------------------------------------------------------- #
def test_plain_wrapped_text_is_untouched_by_the_span_path() -> None:
    """A paragraph with no `spans` must still emit ONE `<text>` with one tspan
    per line — the span path must not become the default."""
    svg = _render(_page([{
        "type": "text", "id": "t", "box": [10, 10, 120, 80],
        "text": "the same copy with no spans at all, wrapped over several lines",
    }]))
    texts = re.findall(r"<text [^>]*>.*?</text>", svg)
    assert len(texts) == 1, f"plain wrapped text emitted {len(texts)} <text> nodes"
    assert texts[0].count("<tspan") >= 2, "the plain paragraph did not wrap"


def test_a_single_line_span_still_takes_the_one_text_path(corpus_svg) -> None:
    """The pre-existing `single_span_line` path is unchanged: one line, one
    `<text>`, runs inline."""
    svg = _render(_page([{
        "type": "text", "id": "t", "box": [10, 10, 260, 30],
        "spans": [{"text": "short "}, {"text": "run", "style": {"color": "#8c2f1f"}}],
    }]))
    assert len(re.findall(r"<text [^>]*>", svg)) == 1
    assert "#8c2f1f" in svg
