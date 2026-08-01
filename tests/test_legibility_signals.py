"""test_legibility_signals.py — the human-legibility gate, owned here.

`frameforge-render` is now the source of truth for the render engine (the
monorepo's `frameforge.rendering` subtree is gone and `frameforge` depends on
this package), so the legibility contract is pinned here rather than upstream.

These tests pin four corrections found by auditing the gate against the
committed fixture corpus, plus the behaviour that must NOT regress:

  * AN UNFILLED FRAME IS NOT A BACKDROP — `fill="none"` paints no ink, so it
    cannot hide the ground beneath it. It previously did, silently downgrading
    real WCAG failures to `contrast-unverified`.
  * CSS FUNCTIONAL COLOUR IS INK — `rgb()`, `rgba()`, `hsl()`, `hsla()` resolve.
    The engine emits `rgba(...)`; the gate used to drop it as unknown.
  * A TRANSLATE IS NOT AN UNKNOWN — a pure `translate()` moves geometry without
    changing colour or containment, so it is applied, not surrendered to.
    Anything else (rotate/scale/matrix/skew) is still refused, never guessed.
  * MEASURE IS A PROSE RULE — Bringhurst's 45-75 band describes continuous
    copy. A speech balloon or a calendar cell set to three short lines is
    correct by design, and must not be reported as too short.

NO GUESSING (PALS's Law) survives all four: anything genuinely unresolvable is
still counted and reported, never assumed. What changed is the definition of
"unresolvable" — it no longer includes cases the pass can actually decide.
"""
from __future__ import annotations

import pytest
from _svg_helpers import DARK_PAGE, WHITE_PAGE, svg, text

from frameforge_render.domain.services.legibility import (
    LegibilityPolicy,
    LegibilitySignal,
    assess_pages,
)


# --------------------------------------------------------------------------- #
#  helpers                                                                    #
# --------------------------------------------------------------------------- #
def codes(signals: list[LegibilitySignal]) -> set[str]:
    return {s.code for s in signals}


def one(signals: list[LegibilitySignal], code: str) -> LegibilitySignal:
    hits = [s for s in signals if s.code == code]
    assert hits, f"expected a {code!r} signal, got {sorted(codes(signals))}"
    return hits[0]


# =========================================================================== #
#  FINDING 1 — an unfilled frame must not occlude the ground beneath it       #
# =========================================================================== #
def test_unfilled_frame_does_not_hide_a_low_contrast_failure():
    """THE ORIGINAL DEFECT, exactly as found.

    A dark page, an unfilled framing rect drawn over it, near-black text. The
    text is unreadable (1.03:1). Before the fix the frame occluded the ground
    and the error was downgraded to an advisory `contrast-unverified`.
    """
    body = (DARK_PAGE
            + '<rect x="10" y="10" width="380" height="180" fill="none" stroke="#888"/>'
            + text("barely visible on black", size=20, fill="#141414"))
    signals = assess_pages([svg(body, w=400, h=200)])
    assert "low-contrast" in codes(signals), \
        "an unfilled frame paints no ink and cannot hide the ground"
    assert "contrast-unverified" not in codes(signals)
    assert one(signals, "low-contrast").value == pytest.approx(1.03, abs=0.05)


def test_unfilled_frame_still_lets_a_passing_contrast_pass():
    """The correction must not invert: readable text stays quiet."""
    body = (DARK_PAGE
            + '<rect x="10" y="10" width="380" height="180" fill="none"/>'
            + text("clearly legible on black", size=20, fill="#f4f4f4"))
    assert assess_pages([svg(body, w=400, h=200)]) == []


@pytest.mark.parametrize("frame_fill", ['fill="none"', 'fill=""', ""])
def test_every_spelling_of_paints_nothing_is_transparent_to_the_search(frame_fill):
    """`fill="none"`, an empty fill, and no fill attribute at all: none of them
    puts ink on the page, so none may stop the backdrop search."""
    body = (DARK_PAGE
            + f'<rect x="0" y="0" width="400" height="200" {frame_fill} stroke="#555"/>'
            + text("dark on dark", size=20, fill="#161616"))
    assert "low-contrast" in codes(assess_pages([svg(body, w=400, h=200)]))


def test_an_unresolvable_but_painting_rect_still_occludes():
    """The exemption is for rects that paint NOTHING. A gradient ground paints
    something the pass cannot name, so it must still stop the search rather
    than let a lower rect be scored as the visible ground (PALS's Law)."""
    body = (DARK_PAGE
            + '<rect x="0" y="0" width="400" height="200" fill="url(#grad1)"/>'
            + text("over a gradient", size=20, fill="#161616"))
    signals = assess_pages([svg(body, w=400, h=200)])
    assert "contrast-unverified" in codes(signals)
    assert "low-contrast" not in codes(signals), "must not score through a gradient"


def test_a_semi_transparent_rect_still_occludes():
    """A tinted scrim changes the ink the reader sees and the pass does not
    composite rect stacks — so it must refuse, not score the rect beneath."""
    body = (DARK_PAGE
            + '<rect x="0" y="0" width="400" height="200" fill="#ffffff" opacity="0.5"/>'
            + text("under a scrim", size=20, fill="#161616"))
    signals = assess_pages([svg(body, w=400, h=200)])
    assert "contrast-unverified" in codes(signals)
    assert "low-contrast" not in codes(signals)


def test_unfilled_frame_with_nothing_beneath_is_still_unverified():
    """Transparency to the search is not an invitation to guess: with no
    resolvable ground underneath, the verdict is still `unverified`."""
    body = ('<rect x="0" y="0" width="400" height="200" fill="none"/>'
            + text("no ground at all", size=20, fill="#161616"))
    signals = assess_pages([svg(body, w=400, h=200)])
    assert "contrast-unverified" in codes(signals)
    assert "low-contrast" not in codes(signals)


# =========================================================================== #
#  FINDING 2 — CSS functional colour notation is ink, not an unknown          #
# =========================================================================== #
@pytest.mark.parametrize("ink", [
    "rgb(20,20,20)",
    "rgb(20, 20, 20)",
    "RGB(20,20,20)",
    "rgb(7.8%, 7.8%, 7.8%)",
    "hsl(0, 0%, 8%)",
    "hsla(0, 0%, 8%, 1.0)",
    "rgba(20,20,20,1)",
])
def test_functional_colour_notation_resolves_as_ink(ink):
    """The engine emits `rgba(...)` in the committed corpus; the gate used to
    drop every functional form as an unknown keyword and refuse to score."""
    body = WHITE_PAGE + text("dark ink on white", size=20, fill=ink)
    signals = assess_pages([svg(body, w=400, h=200)])
    assert "contrast-unverified" not in codes(signals), f"{ink} must resolve"
    assert "low-contrast" not in codes(signals), f"{ink} on white is ~19:1"


def test_functional_colour_resolves_as_a_backdrop_too():
    body = ('<rect width="100%" height="100%" fill="rgb(16,16,16)"/>'
            + text("dark on dark", size=20, fill="#181818"))
    assert "low-contrast" in codes(assess_pages([svg(body, w=400, h=200)]))


def test_rgba_alpha_is_composited_against_the_ground():
    """A 10% black ink on white is pale grey to the reader, not black. The
    alpha in `rgba()` must reach the same compositing path as `fill-opacity`."""
    body = WHITE_PAGE + text("faint ink", size=20, fill="rgba(0,0,0,0.10)")
    signals = assess_pages([svg(body, w=400, h=200)])
    assert "low-contrast" in codes(signals)
    assert one(signals, "low-contrast").value < 1.5


def test_out_of_range_channels_clamp_rather_than_wrap():
    body = ('<rect width="100%" height="100%" fill="rgb(300, -20, 999)"/>'
            + text("on clamped magenta", size=20, fill="#ff00ff"))
    signals = assess_pages([svg(body, w=400, h=200)])
    assert "contrast-unverified" not in codes(signals)
    assert "low-contrast" in codes(signals), "#f0f on #f0f is 1:1"


@pytest.mark.parametrize("bad", [
    "rgb(20,20)", "rgb()", "hsl(0,0%)", "rgb(a,b,c)", "notacolour",
    "url(#g)", "currentColor",
])
def test_malformed_colour_is_unresolved_never_guessed(bad):
    body = WHITE_PAGE + text("unknown ink", size=20, fill=bad)
    signals = assess_pages([svg(body, w=400, h=200)])
    assert "contrast-unverified" in codes(signals), f"{bad} must not resolve"
    assert "low-contrast" not in codes(signals)


# =========================================================================== #
#  FINDING 3 — a pure translate is resolvable; anything else is not           #
# =========================================================================== #
def test_text_under_a_pure_translate_is_scored():
    """A `translate()` moves geometry without touching colour, so refusing to
    score under one surrendered ~20% of the corpus for no reason."""
    body = (DARK_PAGE
            + '<g transform="translate(20, 30)">'
            + '<rect x="0" y="0" width="380" height="160" fill="#111111"/>'
            + text("dark on dark, shifted", size=20, fill="#191919", y=70)
            + '</g>')
    signals = assess_pages([svg(body, w=400, h=200)])
    assert "low-contrast" in codes(signals)
    assert "contrast-unverified" not in codes(signals)


def test_nested_translates_accumulate():
    body = (DARK_PAGE
            + '<g transform="translate(10,10)"><g transform="translate(10 20)">'
            + '<rect x="0" y="0" width="360" height="140" fill="#111111"/>'
            + text("still inside the panel", size=20, fill="#191919", y=60)
            + '</g></g>')
    assert "low-contrast" in codes(assess_pages([svg(body, w=400, h=200)]))


def test_a_translate_actually_moves_the_containment_test():
    """Correctness, not just coverage: if the panel is translated far away the
    text is no longer over it, and the pass must notice rather than score it."""
    body = (DARK_PAGE
            + '<g transform="translate(0, 900)">'
            + '<rect x="0" y="0" width="380" height="160" fill="#f0f0f0"/>'
            + '</g>'
            + text("not over the panel", size=20, fill="#0e0e0e", y=70))
    signals = assess_pages([svg(body, w=400, h=1123)])
    # scored against the dark PAGE, not the translated pale panel
    assert "low-contrast" in codes(signals)


@pytest.mark.parametrize("tf", [
    "rotate(15)", "scale(2)", "matrix(1,0,0,1,5,5)", "skewX(10)",
    "translate(10,10) rotate(15)",
])
def test_non_translate_transforms_are_still_refused(tf):
    """No guessing: a transform the pass cannot reduce to a translation keeps
    the run unverified rather than scored at the wrong place."""
    body = (DARK_PAGE
            + f'<g transform="{tf}">'
            + '<rect x="0" y="0" width="380" height="160" fill="#111111"/>'
            + text("transformed", size=20, fill="#191919", y=70)
            + '</g>')
    signals = assess_pages([svg(body, w=400, h=200)])
    assert "contrast-unverified" in codes(signals), f"{tf} must not be scored"
    assert "low-contrast" not in codes(signals)


def test_unverified_signal_reports_its_denominator():
    """Coverage must be machine-readable: `count` unverified out of `total`
    contrast subjects, so a consumer can state '62% verified' without parsing
    prose out of `basis`."""
    body = (WHITE_PAGE
            + text("resolvable ink", size=20, fill="#111111", y=60)
            + text("unresolvable ink", size=20, fill="currentColor", y=120))
    hit = one(assess_pages([svg(body, w=400, h=200)]), "contrast-unverified")
    assert hit.count == 1
    assert hit.total == 2, "denominator = every contrast subject on the page"
    assert "1/2" in hit.basis or "50" in hit.basis


# =========================================================================== #
#  FINDING 5 — measure is a rule about continuous prose                       #
# =========================================================================== #
def test_a_short_speech_balloon_is_not_a_measure_defect():
    """Straight from the corpus (`king-kong-manga`): dialogue set to a few short
    lines is correct by design. Bringhurst's band describes continuous copy."""
    body = WHITE_PAGE + text("", size=20, lines=[
        "ANN: I am not a gift.",
        "KONG: Then stay.",
    ])
    assert "measure-too-short" not in codes(assess_pages([svg(body)]))


def test_a_calendar_cell_is_not_a_measure_defect():
    body = WHITE_PAGE + text("", size=20, lines=["School run", "Gym", "Dinner"])
    assert "measure-too-short" not in codes(assess_pages([svg(body)]))


def test_genuine_prose_in_too_narrow_a_column_is_still_flagged():
    """The rule must keep its teeth: a real paragraph starved into a thin
    column is the defect it exists to catch."""
    narrow = ["a fragment of running", "prose broken far too", "early by a column",
              "that is much too thin", "to track comfortably", "for any reader",
              "across many lines", "of continuous copy"]
    hit = one(assess_pages([svg(WHITE_PAGE + text("", size=20, lines=narrow))]),
              "measure-too-short")
    assert hit.value < 25


def test_overlong_measure_is_flagged_regardless_of_prose_likeness():
    """Asymmetric on purpose: a line too long to track is a defect whether or
    not the run is continuous copy, so this rule keeps its two-line trigger."""
    long_line = "word " * 26
    hit = one(assess_pages([svg(WHITE_PAGE + text("", size=15,
                                                  lines=[long_line, long_line]))]),
              "measure-too-long")
    assert hit.value > 100


def test_prose_thresholds_are_policy_controlled():
    body = WHITE_PAGE + text("", size=20, lines=["tiny one", "tiny two", "tiny three"])
    assert "measure-too-short" not in codes(assess_pages([svg(body)]))
    loose = LegibilityPolicy(prose_min_lines=2, prose_min_chars=0)
    assert "measure-too-short" in codes(assess_pages([svg(body)], policy=loose))


def test_leading_is_not_gated_on_prose_likeness():
    """Colliding ascenders are a defect in a two-word label just as much as in
    a paragraph, so the leading rule must NOT inherit the prose gate."""
    body = WHITE_PAGE + text("", size=20, dy=20, lines=["one", "two"])
    assert "leading-too-tight" in codes(assess_pages([svg(body)]))


# =========================================================================== #
#  REGRESSION FLOOR — behaviour that must not move                           #
# =========================================================================== #
def test_body_type_below_the_floor_is_flagged():
    hit = one(assess_pages([svg(WHITE_PAGE + text("Body copy set far too small",
                                                  size=10))]), "type-too-small")
    assert hit.page == 1 and hit.level in {"warn", "error"}
    assert "7.5" in hit.basis and "pt" in hit.basis


def test_well_set_body_type_is_quiet():
    assert "type-too-small" not in codes(
        assess_pages([svg(WHITE_PAGE + text("Body copy at a readable size", size=15))]))


def test_type_floor_is_dpi_independent():
    page = svg(WHITE_PAGE + text("Body copy", size=11.25, y=60), w=595, h=842)
    assert "type-too-small" not in codes(assess_pages([page]))


def test_severely_small_type_escalates_to_error():
    hit = one(assess_pages([svg(WHITE_PAGE + text("Micro caption", size=6))]),
              "type-too-small")
    assert hit.level == "error"


def test_repeated_small_type_is_aggregated_not_repeated():
    body = WHITE_PAGE + "".join(
        text(f"tiny line {i}", size=8, y=100 + 20 * i) for i in range(12))
    hits = [s for s in assess_pages([svg(body)]) if s.code == "type-too-small"]
    assert len(hits) == 1 and hits[0].count == 12


def test_low_contrast_text_on_page_background_is_flagged():
    hit = one(assess_pages([svg(WHITE_PAGE + text("Grey on white", fill="#999999"))]),
              "low-contrast")
    assert hit.threshold == pytest.approx(4.5)
    assert 2.5 < hit.value < 3.2


def test_contrast_is_judged_against_the_rect_actually_painted_behind():
    good = (WHITE_PAGE + '<rect x="0" y="80" width="794" height="120" fill="#222222"/>'
            + text("White on the dark band", fill="#ffffff", y=140))
    assert "low-contrast" not in codes(assess_pages([svg(good)]))
    bad = (WHITE_PAGE + '<rect x="0" y="80" width="794" height="120" fill="#222222"/>'
           + text("Dark on the dark band", fill="#333333", y=140))
    assert "low-contrast" in codes(assess_pages([svg(bad)]))


def test_large_text_uses_the_3_to_1_threshold():
    assert not [s for s in assess_pages(
        [svg(WHITE_PAGE + text("Big grey heading", size=30, fill="#949494"))])
        if s.code == "low-contrast"]
    assert "low-contrast" in codes(assess_pages(
        [svg(WHITE_PAGE + text("Small grey label", size=15, fill="#949494"))]))


def test_unresolvable_backdrop_is_reported_not_assumed():
    body = ('<rect width="100%" height="100%" fill="url(#grad1)"/>'
            + text("Over an unknown ground", fill="#999999"))
    signals = assess_pages([svg(body)])
    assert "contrast-unverified" in codes(signals)
    assert "low-contrast" not in codes(signals)


def test_tight_leading_is_flagged():
    hit = one(assess_pages([svg(WHITE_PAGE + text("", size=20, dy=20,
                                                  lines=["one", "two", "three"]))]),
              "leading-too-tight")
    assert hit.value == pytest.approx(1.0)


def test_normal_leading_is_quiet():
    assert "leading-too-tight" not in codes(assess_pages(
        [svg(WHITE_PAGE + text("", size=20, dy=28, lines=["one", "two", "three"]))]))


def test_points_canvas_named_as_paper_reports_its_real_export_size():
    page = svg(WHITE_PAGE + text("Body", size=11.25, y=60), w=595, h=842)
    hit = one(assess_pages([page]), "print-scale-mismatch")
    assert hit.level == "info" and "6.2" in hit.basis and "8.7" in hit.basis


def test_true_a4_canvas_has_no_scale_mismatch():
    assert "print-scale-mismatch" not in codes(
        assess_pages([svg(WHITE_PAGE + text("Body", size=15))]))


def test_clean_page_emits_nothing():
    body = WHITE_PAGE + text("A properly set line of body copy on white paper.",
                             size=15, fill="#1c1c1c")
    assert assess_pages([svg(body)]) == []


def test_policy_thresholds_are_overridable():
    page = svg(WHITE_PAGE + text("Body copy", size=15))
    assert "type-too-small" in codes(
        assess_pages([page], policy=LegibilityPolicy(min_size_fraction=1 / 30)))


# --------------------------------------------------------------------------- #
#  wire form                                                                  #
# --------------------------------------------------------------------------- #
def test_signal_round_trips_through_its_wire_form():
    hit = one(assess_pages([svg(WHITE_PAGE + text("tiny", size=8))]), "type-too-small")
    assert LegibilitySignal.from_dict(hit.to_dict()) == hit
    assert set(hit.to_dict()) == {
        "page", "code", "level", "value", "threshold", "unit", "count",
        "detail", "basis", "total"}


def test_wire_form_tolerates_a_payload_without_the_new_field():
    """`total` is additive — a consumer replaying an older payload must still
    restore a valid signal rather than raising."""
    legacy = {"page": 1, "code": "type-too-small", "level": "warn", "value": 8.0,
              "threshold": 11.3, "unit": "canvas units", "count": 3,
              "detail": "x", "basis": "y"}
    assert LegibilitySignal.from_dict(legacy).total is None


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
