"""Justified type needs a WIDER minimum measure than ragged type.

THE GAP
-------
`LegibilityPolicy.min_measure_ch` is 25 and applies to every run alike. That
encodes Bringhurst 2.1.2, which describes the *readable* band for running prose
— but justification adds a second, independent constraint that Bringhurst's
band does not cover: a justified line must contain enough word gaps to absorb
its slack without the spacing becoming visible.

The corpus states the number:

    "A minimum of about 40 to 50 characters per line (or 8 to 10 words, or
     more, in an average line) is required to create a consistent texture in
     a block of justified type."
        — The Art of Type and Typography

Below that, there is nothing wrong with the *reading* — the line is perfectly
trackable — but there are too few gaps to share the slack, so every gap opens
visibly and the block gains rivers. The engine could not say so: a 30-character
justified column passed the gate silently, and the only signal came afterwards,
from `justification_relaxed`, once the breaker had already failed to find a fit.

This is the rule that would have PREDICTED the failure we hit at a 292-unit
column instead of reporting it after the fact.
"""
from __future__ import annotations

from _svg_helpers import WHITE_PAGE, svg

from frameforge_render.domain.services.legibility import (
    DEFAULT_POLICY,
    LegibilityPolicy,
    assess_pages,
)

# 8 lines of ~34 characters: comfortably prose (clears prose_min_lines and
# prose_min_chars), comfortably above the 25ch readability floor, and below the
# 45ch justification floor. The whole point is that only the justified variant
# is a defect.
NARROW_LINES = [
    "the slack has too few gaps to hide",
    "in, so every word space opens wide",
    "and the block grows rivers of white",
    "running down through the paragraph",
    "which is why a justified column is",
    "held to a wider minimum measure than",
    "a ragged one is ever held to at all",
    "as the manuals have said for years.",
]
WIDE_LINES = [
    "a justified column with enough word gaps to share its slack quietly",
    "keeps an even texture because no single space has to give very much",
    "and the eye reads down a clean edge without noticing the mechanism",
    "which is the whole reason the wider minimum measure exists at all in",
]


def _run(lines: list[str], *, justified: bool, size: float = 15.0,
         x: float = 40, y: float = 100, dy: float = 21.0) -> str:
    """A multi-line text run, optionally carrying the justification mechanism.

    The painter marks a justified line with `word-spacing` (the slack divided
    over its gaps), so that is what the assessor must key on — not a guess.
    """
    spans = []
    for i, line in enumerate(lines):
        dy_attr = f' dy="{dy}"' if i else ""
        ws = ' style="word-spacing:1.4px"' if justified else ""
        spans.append(f'<tspan x="{x}"{dy_attr}{ws}>{line}</tspan>')
    return (f'<text y="{y}" style="font-family:Inter;font-size:{size}px;'
            f'fill:#1c1c1c">{"".join(spans)}</text>')


def _codes(page_svg: str, policy: LegibilityPolicy | None = None) -> list[str]:
    return [s.code for s in assess_pages([page_svg], policy=policy or DEFAULT_POLICY)]


# --------------------------------------------------------------------------- #
#  the policy surface                                                          #
# --------------------------------------------------------------------------- #
def test_the_policy_declares_a_separate_justified_measure_floor() -> None:
    """Justified setting is held to a wider minimum than ragged setting."""
    assert hasattr(DEFAULT_POLICY, "min_measure_justified_ch")
    assert DEFAULT_POLICY.min_measure_justified_ch == 45.0


def test_the_justified_floor_is_wider_than_the_readability_floor() -> None:
    """The two floors answer different questions and must not be conflated."""
    assert DEFAULT_POLICY.min_measure_justified_ch > DEFAULT_POLICY.min_measure_ch


# --------------------------------------------------------------------------- #
#  the signal                                                                  #
# --------------------------------------------------------------------------- #
def test_narrow_justified_prose_is_flagged() -> None:
    page = svg(WHITE_PAGE + _run(NARROW_LINES, justified=True))
    assert "justified-measure-too-short" in _codes(page)


def test_narrow_RAGGED_prose_at_the_same_measure_is_not_flagged() -> None:
    """The identical column, set ragged, is correct — this is the control.

    Without it the test above would pass for a rule that simply raised the
    readability floor for everyone.
    """
    page = svg(WHITE_PAGE + _run(NARROW_LINES, justified=False))
    assert "justified-measure-too-short" not in _codes(page)


def test_wide_justified_prose_is_quiet() -> None:
    page = svg(WHITE_PAGE + _run(WIDE_LINES, justified=True))
    assert "justified-measure-too-short" not in _codes(page)


def test_the_signal_reports_the_measure_and_the_floor_it_failed() -> None:
    page = svg(WHITE_PAGE + _run(NARROW_LINES, justified=True))
    signal = next(s for s in assess_pages([page])
                  if s.code == "justified-measure-too-short")
    assert signal.threshold == DEFAULT_POLICY.min_measure_justified_ch
    assert signal.unit == "characters"
    assert signal.level == "warn"
    assert 25 <= signal.value < 45, "the fixture must sit between the two floors"


def test_the_justified_floor_is_policy_controlled() -> None:
    """An operator with a house minimum overrides rather than argues."""
    page = svg(WHITE_PAGE + _run(NARROW_LINES, justified=True))
    lenient = LegibilityPolicy(min_measure_justified_ch=10.0)
    assert "justified-measure-too-short" not in _codes(page, lenient)


# --------------------------------------------------------------------------- #
#  edge cases                                                                  #
# --------------------------------------------------------------------------- #
def test_a_short_justified_run_is_not_prose_and_is_not_flagged() -> None:
    """The prose gate still applies: two lines is a callout, not a paragraph."""
    page = svg(WHITE_PAGE + _run(NARROW_LINES[:2], justified=True))
    assert "justified-measure-too-short" not in _codes(page)


def test_a_single_line_carrying_word_spacing_is_not_flagged() -> None:
    """One line has no texture to be inconsistent with."""
    page = svg(WHITE_PAGE + _run(NARROW_LINES[:1], justified=True))
    assert "justified-measure-too-short" not in _codes(page)


def test_a_lone_token_justified_by_textLength_also_counts_as_justified() -> None:
    """The painter falls back to textLength when a line has no word gap.

    That is still justification, so the assessor must recognise it — otherwise
    the one case with NO gaps to share slack is the one case we do not check.
    """
    dy = ' dy="21"'
    spans = "".join(
        f'<tspan x="40"{dy if i else ""} textLength="150" '
        f'lengthAdjust="spacing">{line}</tspan>'
        for i, line in enumerate(NARROW_LINES))
    page = svg(WHITE_PAGE + f'<text y="100" style="font-family:Inter;'
                            f'font-size:15px;fill:#1c1c1c">{spans}</text>')
    assert "justified-measure-too-short" in _codes(page)


def test_the_existing_readability_floor_is_unchanged() -> None:
    """Regression: adding a floor must not move the one that was already there."""
    assert DEFAULT_POLICY.min_measure_ch == 25.0
    assert DEFAULT_POLICY.max_measure_ch == 100.0


def test_a_very_narrow_justified_column_reports_both_defects() -> None:
    """Below BOTH floors, both signals fire — they are independent findings."""
    # Median under 25 (the readability floor) AND at least prose_min_chars=120
    # total, or the prose gate suppresses both signals and the test proves
    # nothing — which is exactly what the first draft of it did.
    tiny = ["one two three", "four five six", "seven eight nine",
            "ten eleven twelve", "thirteen fourteen", "fifteen sixteen more",
            "seventeen eighteen", "nineteen twenty one", "twenty two three"]
    page = svg(WHITE_PAGE + _run(tiny, justified=True))
    codes = _codes(page)
    assert "justified-measure-too-short" in codes
    assert "measure-too-short" in codes


# --------------------------------------------------------------------------- #
#  integration — the whole engine, not just the assessor                       #
# --------------------------------------------------------------------------- #
def test_a_real_document_set_too_narrow_to_justify_is_flagged(tmp_path) -> None:
    """End to end: author a justified column narrower than the floor and the
    render's own diagnostics must say so."""
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "tooling"))
    import corpus_render as _corpus

    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "lang": "en",
        "defs": {"tokens": {"text_styles": {
            "body": {"font_family": ["DejaVu Serif", "serif"], "size": 12,
                     "color": "#1c2733", "line_height": 1.4, "align": "justify"}}}},
        "pages": [{"mode": "page", "id": "p", "canvas": {"size": [400, 400], "units": "px"},
                   "layers": [{"id": "m", "objects": [
                       {"type": "text", "id": "t", "box": [20, 20, 170, 340],
                        "style": "body",
                        "text": ("A justified column this narrow has too few word "
                                 "gaps to absorb its slack, so the spacing opens "
                                 "visibly and the block grows rivers of white that "
                                 "run down through the whole paragraph as it is set.")}]}]}],
    })
    renderer = Renderer(doc, str(tmp_path), metrics_provider=_corpus.metrics_provider())
    pages = [p for pg in doc["pages"] for p in renderer.render_page(pg)]
    codes = [s.code for s in assess_pages(pages)]
    assert "justified-measure-too-short" in codes, (
        f"a 170-unit justified column was not flagged; got {codes}")


# --------------------------------------------------------------------------- #
#  the API surface — the signal must reach every consumer, not just the gate   #
# --------------------------------------------------------------------------- #
def test_the_new_code_reaches_the_audit_payload(tmp_path) -> None:
    """`audit()` is the public diagnostics surface (MCP `design_audit`, the CLI).

    A signal the assessor raises but the payload drops is a signal no consumer
    can act on, which is the same class of defect as `data-reading-order`
    pointing at ids that were never emitted.
    """
    import sys
    from pathlib import Path as _P
    sys.path.insert(0, str(_P(__file__).resolve().parents[1] / "tooling"))
    import corpus_render as _corpus

    from frameforge_render.application.audit import audit_document
    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "lang": "en",
        "defs": {"tokens": {"text_styles": {
            "body": {"font_family": ["DejaVu Serif", "serif"], "size": 12,
                     "color": "#1c2733", "line_height": 1.4, "align": "justify"}}}},
        "pages": [{"mode": "page", "id": "p",
                   "canvas": {"size": [400, 400], "units": "px"},
                   "layers": [{"id": "m", "objects": [
                       {"type": "text", "id": "t", "box": [20, 20, 170, 340],
                        "style": "body",
                        "text": ("A justified column this narrow has too few word "
                                 "gaps to absorb its slack, so the spacing opens "
                                 "visibly and the block grows rivers of white that "
                                 "run down through the whole paragraph as it is "
                                 "set.")}]}]}],
    })
    renderer = Renderer(doc, str(tmp_path), metrics_provider=_corpus.metrics_provider())
    pages = [p for pg in doc["pages"] for p in renderer.render_page(pg)]
    payload = audit_document(doc, pages)
    codes = [entry["code"] for entry in payload["legibility"]]
    assert "justified-measure-too-short" in codes


def test_the_signal_survives_its_wire_form() -> None:
    """Round-trip: a consumer reading JSON must see the same verdict."""
    from frameforge_render.domain.services.legibility import LegibilitySignal

    page = svg(WHITE_PAGE + _run(NARROW_LINES, justified=True))
    original = next(s for s in assess_pages([page])
                    if s.code == "justified-measure-too-short")
    restored = LegibilitySignal.from_dict(original.to_dict())
    assert restored == original
