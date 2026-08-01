"""The legibility channel as its CONSUMERS see it.

`test_legibility_signals.py` pins the verdicts. This pins the surface: the
public import path, the JSON wire form that `frameforge.conform` forwards
verbatim into `diagnostics["legibility"]` (and from there into the MCP render
result), and the coverage figure that qualifies every clean contrast claim.

These are the integration paths the four legibility corrections touch. They are
here rather than upstream because the wire form is produced here — both
downstream surfaces forward `LegibilitySignal.to_dict()` without re-projecting
it, so a key added here reaches them with no code change there.
"""
from __future__ import annotations

import json

import pytest
from _svg_helpers import DARK_PAGE, WHITE_PAGE, svg, text

import frameforge_render
from frameforge_render import (
    LegibilityPolicy,
    LegibilitySignal,
    Renderer,
    assess_pages,
    contrast_coverage,
    normalize_doc,
)


# --------------------------------------------------------------------------- #
#  public API                                                                 #
# --------------------------------------------------------------------------- #
def test_the_channel_is_reachable_from_the_package_root():
    """Consumers should not have to reach through `domain.services.*`."""
    for name in ("assess_pages", "contrast_coverage", "LegibilityPolicy",
                 "LegibilitySignal"):
        assert name in frameforge_render.__all__
        assert hasattr(frameforge_render, name)


def test_importing_the_package_root_pulls_in_no_optional_dependency():
    """The root import is the front door; it must stay as cheap as the engine."""
    import subprocess
    import sys

    probe = (
        "import builtins\n"
        "blocked={'fontTools','playwright','cairosvg','PIL','numpy','jsonschema'}\n"
        "_real=builtins.__import__\n"
        "def guard(name,*a,**k):\n"
        "    if name.split('.')[0] in blocked: raise ImportError(name)\n"
        "    return _real(name,*a,**k)\n"
        "builtins.__import__=guard\n"
        "import frameforge_render\n"
        "print(frameforge_render.contrast_coverage([]))\n"
    )
    done = subprocess.run([sys.executable, "-c", probe],
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


# --------------------------------------------------------------------------- #
#  the wire form both downstream surfaces forward verbatim                    #
# --------------------------------------------------------------------------- #
def test_every_signal_survives_a_json_round_trip():
    """`conform.render_pages_with_stats` does `[s.to_dict() for s in ...]` and the
    MCP result is JSON — so every field must be JSON-native."""
    body = (DARK_PAGE
            + '<rect x="10" y="10" width="380" height="180" fill="none"/>'
            + text("dark on dark", size=6, fill="rgba(20,20,20,0.9)"))
    signals = assess_pages([svg(body, w=400, h=200)])
    assert signals

    payload = json.loads(json.dumps([s.to_dict() for s in signals]))
    for raw, original in zip(payload, signals):
        assert LegibilitySignal.from_dict(raw) == original


def test_the_denominator_is_machine_readable_not_prose():
    """An agent must be able to compute coverage without parsing `basis`."""
    body = (WHITE_PAGE
            + text("resolvable", size=20, fill="#111111", y=60)
            + text("unresolvable", size=20, fill="currentColor", y=120))
    hit = next(s for s in assess_pages([svg(body, w=400, h=200)])
               if s.code == "contrast-unverified")
    raw = hit.to_dict()
    assert raw["total"] == 2 and raw["count"] == 1
    assert 1 - raw["count"] / raw["total"] == pytest.approx(0.5)


def test_signals_without_a_denominator_report_total_as_null():
    """`total` is meaningful only where a population exists; everywhere else it
    must be an explicit null rather than a misleading zero."""
    hit = next(s for s in assess_pages([svg(WHITE_PAGE + text("tiny", size=6))])
               if s.code == "type-too-small")
    assert hit.to_dict()["total"] is None


# --------------------------------------------------------------------------- #
#  contrast_coverage                                                          #
# --------------------------------------------------------------------------- #
def test_coverage_is_total_when_every_backdrop_resolves():
    body = WHITE_PAGE + text("plain readable copy", size=20, fill="#111111")
    assert contrast_coverage([svg(body, w=400, h=200)])["fraction"] == 1.0


def test_coverage_reports_the_shortfall_when_a_ground_is_unresolvable():
    body = ('<rect width="100%" height="100%" fill="url(#grad)"/>'
            + text("over a gradient", size=20, fill="#111111"))
    report = contrast_coverage([svg(body, w=400, h=200)])
    assert report["subjects"] == 1
    assert report["verified"] == 0
    assert report["unverified"] == 1
    assert report["fraction"] == 0.0


def test_coverage_denominator_matches_what_the_gate_scored():
    """THE ANTI-DRIFT PROPERTY. Coverage and the gate must count the same
    population, or the reported fraction describes a different document."""
    body = (WHITE_PAGE
            + text("first", size=20, fill="#111111", y=40)
            + text("second", size=20, fill="currentColor", y=80)
            + text("third", size=20, fill="rgb(10,10,10)", y=120))
    page = svg(body, w=400, h=200)
    report = contrast_coverage([page])
    hit = next(s for s in assess_pages([page]) if s.code == "contrast-unverified")
    assert report["subjects"] == hit.total
    assert report["unverified"] == hit.count


def test_coverage_of_an_empty_page_set_is_not_a_division_by_zero():
    assert contrast_coverage([])["fraction"] == 1.0
    assert contrast_coverage([svg(WHITE_PAGE, w=400, h=200)])["fraction"] == 1.0


def test_coverage_honours_a_custom_policy_object():
    body = WHITE_PAGE + text("copy", size=20, fill="#111111")
    assert contrast_coverage([svg(body, w=400, h=200)],
                             policy=LegibilityPolicy())["fraction"] == 1.0


# --------------------------------------------------------------------------- #
#  end to end, through the real renderer                                      #
# --------------------------------------------------------------------------- #
def _render(doc: dict) -> list[str]:
    solved = normalize_doc(doc)
    renderer = Renderer(solved, ".")
    return [s for page in solved["pages"] for s in renderer.render_page(page)]


def test_a_real_render_is_assessable_and_reports_coverage():
    """The whole path an SDK/MCP caller takes: dict -> SVG -> signals + coverage."""
    doc = {
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "legibility probe",
        "pages": [{
            "mode": "page", "id": "p1",
            "canvas": {"size": [794, 1123], "units": "px"},
            "rendering": {"coordinate_mode": "absolute"},
            "layers": [{"id": "main", "z": 0, "objects": [
                {"type": "rect", "box": [0, 0, 794, 1123], "fill": "#ffffff"},
                {"type": "text", "box": [40, 60, 600, 24],
                 "text": "Body copy an author believed was 10 pt.",
                 "style": {"font_size": 10, "color": "#999999"}},
            ]}],
        }],
    }
    svgs = _render(doc)
    codes = {s.code for s in assess_pages(svgs)}
    assert "type-too-small" in codes

    report = contrast_coverage(svgs)
    assert report["pages"] == len(svgs)
    assert report["subjects"] >= 1
    assert 0.0 <= report["fraction"] <= 1.0


def test_a_clean_render_emits_no_signals_at_all():
    """QUIET WHEN CLEAN — consumers branch on content, never on key presence."""
    doc = {
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "clean",
        "pages": [{
            "mode": "page", "id": "p1",
            "canvas": {"size": [794, 1123], "units": "px"},
            "rendering": {"coordinate_mode": "absolute"},
            "layers": [{"id": "main", "z": 0, "objects": [
                {"type": "rect", "box": [0, 0, 794, 1123], "fill": "#ffffff"},
                {"type": "text", "box": [40, 60, 600, 30],
                 "text": "Readable body copy on white paper.",
                 "style": {"font_size": 16, "color": "#1c1c1c"}},
            ]}],
        }],
    }
    assert assess_pages(_render(doc)) == []
