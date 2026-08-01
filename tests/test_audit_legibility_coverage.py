"""`audit_document` must qualify its contrast verdict with its coverage.

The design audit already carries the legibility channel. The gate never guesses
a backdrop, so "no contrast failures" is only as strong as the share of type it
could actually resolve one for — and until now that share was invisible in the
report. An agent reading a clean audit had no way to tell a genuinely accessible
page from one where two thirds of the text was unscoreable.

This pins the coverage figure into the report and into the health list, using
the same population the gate scored.
"""
from __future__ import annotations

from _svg_helpers import WHITE_PAGE, svg, text

from frameforge_render.application.audit import audit_document

DOC: dict = {"dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
             "title": "audit probe", "pages": []}


def test_the_report_carries_a_coverage_block():
    page = svg(WHITE_PAGE + text("resolvable copy", size=20, fill="#111111"),
               w=400, h=200)
    report = audit_document(DOC, [page])
    coverage = report["legibility_coverage"]
    assert coverage["subjects"] == 1
    assert coverage["verified"] == 1
    assert coverage["fraction"] == 1.0


def test_coverage_is_present_even_when_nothing_is_wrong():
    """Always present: an empty channel means checked-and-clean, and the
    coverage says how much of the page that verdict actually covers."""
    page = svg(WHITE_PAGE + text("clean copy", size=20, fill="#111111"),
               w=400, h=200)
    report = audit_document(DOC, [page])
    assert report["legibility"] == []
    assert report["legibility_coverage"]["fraction"] == 1.0


def test_partial_coverage_raises_a_health_flag():
    """A clean contrast result over unverifiable ground must not read as a
    pass. Below the floor the audit says so in `health`, where a reviewer looks."""
    page = svg('<rect width="100%" height="100%" fill="url(#grad)"/>'
               + text("over a gradient", size=20, fill="#111111"), w=400, h=200)
    report = audit_document(DOC, [page])
    assert report["legibility_coverage"]["fraction"] == 0.0
    codes = {flag["code"] for flag in report["health"]}
    assert "contrast-coverage-low" in codes


def test_full_coverage_raises_no_flag():
    page = svg(WHITE_PAGE + text("all resolvable", size=20, fill="#111111"),
               w=400, h=200)
    report = audit_document(DOC, [page])
    codes = {flag["code"] for flag in report["health"]}
    assert "contrast-coverage-low" not in codes


def test_a_page_with_no_text_is_not_reported_as_uncovered():
    """Vacuous coverage is 1.0 — nothing was left unverified, so there is
    nothing to warn about."""
    report = audit_document(DOC, [svg(WHITE_PAGE, w=400, h=200)])
    assert report["legibility_coverage"]["fraction"] == 1.0
    assert "contrast-coverage-low" not in {f["code"] for f in report["health"]}
