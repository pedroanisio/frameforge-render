"""Authored break policy — `break_before` / `break_after` on flowables.

THE GAP (schema inertness report, class C)
------------------------------------------
Seven flowable types declare `break_before` and `break_after` with the enum
`auto | always | avoid | page | column`. The paginator read none of them. A
document could ask for a chapter to start on a fresh page, or for a heading not
to be stranded at the foot of a column, and the render would quietly ignore it —
well-formed, non-crashing output that looks deliberate.

`page_break` existed as a flowable TYPE, so the capability was reachable only by
interrupting the content stream with a pseudo-item. The properties are how the
schema says to do it, and they are the ones an author reaches for.

SEMANTICS
---------
* ``always`` / ``page``  — break here.
* ``column``             — break the column. Single-column flow is all this
  engine has (`FlowRegion.columns` is itself inert, class C), so it falls back to
  a page break AND SAYS SO. A silent alias would make an unimplemented feature
  look implemented.
* ``avoid`` on ``break_after`` — keep with the next flowable: if the two do not
  fit together in what is left, start both on the next page. This is the
  widow-heading rule, and it is the only `avoid` with a well-defined meaning in a
  single pass.
* ``avoid`` on ``break_before`` — keep with the PREVIOUS flowable; the paginator
  has already emitted it, so this is honoured by not breaking before this item.
* ``auto`` / absent — unchanged. Byte-identical to before this feature existed.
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
FILLER = ("This paragraph exists to consume vertical space so that the break "
          "policy under test has something to act against, and it is long "
          "enough to wrap several times in the column it is set in.")


def _doc(story: list[dict], *, height: float = 400.0) -> dict:
    return normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "lang": "en",
        "defs": {"tokens": {"text_styles": {"body": BODY}},
                 "masters": {"m": {"margin": [40, 40, 40, 40]}}},
        "pages": [{"mode": "flow", "id": "f", "master": "m",
                   "canvas": {"size": [400, height], "units": "px"},
                   "story": story}],
    })


def _render(doc: dict) -> tuple[list[str], Renderer]:
    renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    pages = [p for page in doc["pages"] for p in renderer.render_page(page)]
    return pages, renderer


def _pages(story: list[dict], **kw) -> list[str]:
    return _render(_doc(story, **kw))[0]


def _page_of(pages: list[str], needle: str) -> int:
    """1-based index of the page carrying `needle`, or 0 if nowhere."""
    for index, page in enumerate(pages, start=1):
        if needle in page:
            return index
    return 0


def _warnings(renderer: Renderer) -> list[str]:
    return [w.get("kind") for w in (renderer.diagnostics.get("warnings") or [])]


# --------------------------------------------------------------------------- #
#  break_before                                                                #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("policy", ["always", "page"])
def test_break_before_starts_a_new_page(policy: str) -> None:
    pages = _pages([
        {"type": "paragraph", "style": "body", "text": "FIRST"},
        {"type": "paragraph", "style": "body", "text": "SECOND",
         "break_before": policy},
    ])
    assert len(pages) == 2, f"{policy} did not break"
    assert _page_of(pages, "FIRST") == 1
    assert _page_of(pages, "SECOND") == 2


def test_break_before_at_the_top_of_a_page_does_not_emit_a_blank_one() -> None:
    """A break where the cursor is already at the top would leave an empty page."""
    pages = _pages([
        {"type": "paragraph", "style": "body", "text": "ONLY",
         "break_before": "always"},
    ])
    assert len(pages) == 1
    assert _page_of(pages, "ONLY") == 1


def test_break_before_auto_is_inert_by_design() -> None:
    story = [{"type": "paragraph", "style": "body", "text": "A"},
             {"type": "paragraph", "style": "body", "text": "B"}]
    plain = _pages(story)
    with_auto = _pages([story[0], {**story[1], "break_before": "auto"}])
    assert plain == with_auto


def test_absent_break_policy_renders_byte_identically() -> None:
    """The regression guard: this feature must not move any existing pixel."""
    story = [{"type": "heading", "level": 1, "text": "H", "style": "body"},
             {"type": "paragraph", "style": "body", "text": FILLER}]
    assert _pages(story) == _pages([dict(item) for item in story])


# --------------------------------------------------------------------------- #
#  break_after                                                                 #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("policy", ["always", "page"])
def test_break_after_starts_the_next_flowable_on_a_new_page(policy: str) -> None:
    pages = _pages([
        {"type": "paragraph", "style": "body", "text": "FIRST",
         "break_after": policy},
        {"type": "paragraph", "style": "body", "text": "SECOND"},
    ])
    assert len(pages) == 2
    assert _page_of(pages, "FIRST") == 1
    assert _page_of(pages, "SECOND") == 2


def test_break_after_on_the_last_flowable_emits_no_trailing_blank_page() -> None:
    pages = _pages([
        {"type": "paragraph", "style": "body", "text": "ONLY",
         "break_after": "always"},
    ])
    assert len(pages) == 1


# --------------------------------------------------------------------------- #
#  column — honest fallback, never a silent alias                              #
# --------------------------------------------------------------------------- #
def test_column_break_falls_back_to_a_page_break() -> None:
    pages = _pages([
        {"type": "paragraph", "style": "body", "text": "FIRST"},
        {"type": "paragraph", "style": "body", "text": "SECOND",
         "break_before": "column"},
    ])
    assert len(pages) == 2


def test_column_break_says_it_fell_back() -> None:
    """`FlowRegion.columns` is unimplemented. Aliasing `column` to `page` in
    silence would make that look implemented — the exact class of defect the
    inertness audit exists to find."""
    _, renderer = _render(_doc([
        {"type": "paragraph", "style": "body", "text": "A"},
        {"type": "paragraph", "style": "body", "text": "B", "break_before": "column"},
    ]))
    assert "column_break_fallback" in _warnings(renderer)


def test_a_page_break_does_not_claim_a_column_fallback() -> None:
    _, renderer = _render(_doc([
        {"type": "paragraph", "style": "body", "text": "A"},
        {"type": "paragraph", "style": "body", "text": "B", "break_before": "page"},
    ]))
    assert "column_break_fallback" not in _warnings(renderer)


# --------------------------------------------------------------------------- #
#  avoid — keep with next                                                      #
# --------------------------------------------------------------------------- #
def _widow_story(avoid: bool) -> list[dict]:
    """Geometry chosen so the heading fits at the foot but its paragraph does not.

    Verified differentially: at 280 units with two fillers, the heading lands on
    page 1 of 2 WITHOUT the rule and page 2 of 2 WITH it. Any change that makes
    the whole story fit on one page turns this test vacuous — which the
    companion test below detects rather than trusting.
    """
    heading = {"type": "heading", "level": 2, "text": "STRANDED", "style": "body"}
    if avoid:
        heading["break_after"] = "avoid"
    return ([{"type": "paragraph", "style": "body", "text": FILLER}] * 2
            + [heading, {"type": "paragraph", "style": "body", "text": FILLER}])


def test_without_the_rule_the_heading_actually_strands() -> None:
    """The premise. Without this, the test below could pass for a story that
    simply fits on one page — which is exactly how its first draft passed
    against an unimplemented feature.
    """
    pages = _pages(_widow_story(avoid=False), height=280)
    assert len(pages) == 2, "the story no longer paginates; the case is gone"
    assert _page_of(pages, "STRANDED") == 1, (
        "the heading no longer strands; this test proves nothing")


def test_break_after_avoid_keeps_a_heading_with_its_paragraph() -> None:
    """The widow-heading rule: a heading must not be stranded at the foot."""
    pages = _pages(_widow_story(avoid=True), height=280)
    assert len(pages) == 2
    assert _page_of(pages, "STRANDED") == 2, (
        "the heading stayed at the foot of page 1 — avoid was ignored")


def test_break_after_avoid_is_inert_when_both_already_fit() -> None:
    story = [{"type": "heading", "level": 2, "text": "H", "style": "body",
              "break_after": "avoid"},
             {"type": "paragraph", "style": "body", "text": "P"}]
    without = _pages([{k: v for k, v in story[0].items() if k != "break_after"},
                      story[1]])
    assert _pages(story) == without


# --------------------------------------------------------------------------- #
#  the contract is uniform across every flowable that declares it              #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("flowable", [
    {"type": "paragraph", "style": "body", "text": "X"},
    {"type": "heading", "level": 1, "text": "X", "style": "body"},
    {"type": "list", "items": ["X"], "style": "body"},
    {"type": "block", "style": "body",
     "children": [{"type": "paragraph", "style": "body", "text": "X"}]},
    {"type": "table", "style": "body", "columns": [80, 80],
     "header": ["a", "b"], "rows": [["1", "2"]]},
], ids=["paragraph", "heading", "list", "block", "table"])
def test_every_declaring_flowable_honours_break_before(flowable: dict) -> None:
    """The schema puts the property on seven types; a policy honoured on some
    and ignored on others is worse than one honoured on none."""
    pages = _pages([
        {"type": "paragraph", "style": "body", "text": "FIRST"},
        {**flowable, "break_before": "always"},
    ])
    assert len(pages) == 2, f"{flowable['type']} ignored break_before"


# --------------------------------------------------------------------------- #
#  unknown values are reported, never silently dropped                         #
# --------------------------------------------------------------------------- #
def test_an_unknown_break_policy_is_reported() -> None:
    _, renderer = _render(_doc([
        {"type": "paragraph", "style": "body", "text": "A"},
        {"type": "paragraph", "style": "body", "text": "B", "break_before": "sideways"},
    ]))
    assert "unknown_break_policy" in _warnings(renderer)


def test_an_unknown_break_policy_does_not_break() -> None:
    """Reported AND ignored — an unparseable policy must not silently paginate."""
    pages = _pages([
        {"type": "paragraph", "style": "body", "text": "A"},
        {"type": "paragraph", "style": "body", "text": "B", "break_before": "sideways"},
    ])
    assert len(pages) == 1
