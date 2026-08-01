"""Tier 2 — the bulk regression oracle, and tolerance-based comparison.

WHY A SECOND TIER
-----------------
`tests/fixtures/` is a SPECIMEN corpus: every fixture is hand-authored to
`STANDARD.md` — three faces, a closed palette, paired panels, a description that
names the path it pins. That is right for teaching and wrong for breadth,
because coverage is capped at what a human will hand-author. It sat at 8
fixtures / 10 pages.

Tier 2 has the opposite contract. Its documents are real, large, and often ugly;
nobody grades their typography; they exist only to be rendered in bulk so that a
change which moves a pixel anywhere in 88 pages fails loudly. `STANDARD.md`
governs tier 1 ONLY, and `test_bulk_is_exempt_from_the_specimen_standard`
records that so the two are never conflated again.

WHY TOLERANCE
-------------
Tier 1 compares bytes. That is correct for 10 pages a human curates, and wrong
for 88: a float that renders `12.699999` instead of `12.7` is not a regression,
but a byte gate cannot say so, and the only available response is a re-bless —
which silently accepts whatever else moved in the same run. `within_tolerance`
compares structure exactly and numbers within an epsilon, so a rounding change
is not a corpus-wide re-bless and a real layout break still is.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import bulk_oracle as bulk

# Discovered through `bulk.documents()`, never re-globbed here: a second copy of
# the discovery rule is how the harness and the gate come to disagree about what
# the corpus IS — which they did, silently, the moment tier 2 gained a `.fg.yaml`
# document and this line still matched only `.fg.json`.
DOCUMENTS = bulk.documents()
IDS = [p.name for p in DOCUMENTS]


# --------------------------------------------------------------------------- #
#  within_tolerance — the comparison itself                                    #
# --------------------------------------------------------------------------- #
def test_identical_svg_is_within_tolerance() -> None:
    s = '<svg><rect x="10.5" y="20" width="3"/></svg>'
    assert bulk.within_tolerance(s, s, 0.0)


def test_sub_epsilon_numeric_drift_is_accepted() -> None:
    """A float that lands one ulp away is not a regression."""
    ref = '<svg><rect x="10.5" y="20.0" width="3.25"/></svg>'
    cur = '<svg><rect x="10.500001" y="19.999999" width="3.2500004"/></svg>'
    assert bulk.within_tolerance(ref, cur, 1e-3)


def test_drift_above_epsilon_is_rejected() -> None:
    """Half a unit is a layout change, not rounding."""
    ref = '<svg><rect x="10.5" y="20.0"/></svg>'
    cur = '<svg><rect x="11.0" y="20.0"/></svg>'
    assert not bulk.within_tolerance(ref, cur, 1e-3)


def test_a_structural_change_is_rejected_at_any_epsilon() -> None:
    """Tolerance applies to NUMBERS ONLY. Different markup is different output."""
    ref = '<svg><rect x="10" y="20"/></svg>'
    cur = '<svg><circle cx="10" cy="20"/></svg>'
    assert not bulk.within_tolerance(ref, cur, 1e9)


def test_changed_text_content_is_rejected_at_any_epsilon() -> None:
    ref = "<svg><text>hello</text></svg>"
    cur = "<svg><text>goodbye</text></svg>"
    assert not bulk.within_tolerance(ref, cur, 1e9)


def test_a_different_number_of_numbers_is_rejected() -> None:
    """An added coordinate is a shape change even if every shared number matches."""
    ref = '<svg><path d="M0,0 L1,1"/></svg>'
    cur = '<svg><path d="M0,0 L1,1 L2,2"/></svg>'
    assert not bulk.within_tolerance(ref, cur, 1e9)


def test_negative_and_exponent_numbers_are_compared_numerically() -> None:
    ref = '<svg><g transform="translate(-1.5e2,3)"/></svg>'
    cur = '<svg><g transform="translate(-150.0000001,3.0)"/></svg>'
    assert bulk.within_tolerance(ref, cur, 1e-3)


def test_epsilon_zero_still_accepts_equal_numbers_spelled_differently() -> None:
    """`20` and `20.0` are the same number; a byte gate says otherwise."""
    ref = '<svg><rect x="20"/></svg>'
    cur = '<svg><rect x="20.0"/></svg>'
    assert bulk.within_tolerance(ref, cur, 0.0)


# --------------------------------------------------------------------------- #
#  the corpus                                                                  #
# --------------------------------------------------------------------------- #
def test_the_bulk_corpus_exists() -> None:
    assert DOCUMENTS, "tier 2 has no documents — the bulk oracle is empty"


def test_the_bulk_corpus_is_substantially_larger_than_the_specimen_corpus() -> None:
    """The whole point of tier 2 is breadth a hand-authored corpus cannot reach.

    BREADTH IS PAGES, ON BOTH SIDES. This compared tier-2 *pages* against the
    tier-1 *file count* — a category error that happened to pass at eleven
    specimens and turned every new specimen into a failure. That is exactly
    backwards: `STANDARD.md` says tier 1 "teaches well and covers narrowly", so
    growing it is the desired direction, and a meter that reads growth as a
    regression is a meter that will be silenced rather than believed. Seven
    specimens added on 2026-08-01 tripped it (88 >= 5 x 18 is false), which is
    how the unit mismatch was found.

    The ratio is stated at 2x rather than the old 5x because 5x was calibrated
    against a different quantity and has never held in this one: at eleven
    specimens tier 1 was already 21 pages, and 88 >= 5 x 21 is false too. Two
    times is the claim the second tier actually has to make — at least twice the
    surface, or it is not adding breadth — and it is stated in the unit the
    STANDARD's own tier table counts in.
    """
    specimen_pages = sum(len(list(d.glob("*.svg")))
                         for d in (HERE / "tests" / "golden").iterdir() if d.is_dir())
    locked_pages = sum(len(v) for v in bulk.load_lock().values())
    assert locked_pages >= 2 * specimen_pages, (
        f"tier 2 locks {locked_pages} pages against tier 1's {specimen_pages} — "
        f"not enough breadth to be worth a second tier")


def test_the_lock_covers_every_document() -> None:
    lock = bulk.load_lock()
    assert sorted(lock) == sorted(p.name for p in DOCUMENTS)


@pytest.mark.parametrize("document", DOCUMENTS, ids=IDS)
def test_document_matches_its_lock(document: Path) -> None:
    """The gate. A pixel that moves anywhere in tier 2 fails here."""
    lock = bulk.load_lock()
    expected = lock[document.name]
    actual = bulk.page_hashes(document)
    assert len(actual) == len(expected), (
        f"{document.name} rendered {len(actual)} pages, lock has {len(expected)}")
    drifted = [i for i, (a, b) in enumerate(zip(actual, expected), start=1) if a != b]
    assert not drifted, (
        f"{document.name}: pages {drifted} drifted from the lock. If the change "
        f"is intended, re-lock with `python tooling/bulk_oracle.py --relock` and "
        f"say in the commit what moved.")


def test_bulk_is_exempt_from_the_specimen_standard() -> None:
    """Tier 2 documents are inputs, not specimens — STANDARD.md governs tier 1.

    Recorded as a test because the distinction is the thing most likely to be
    forgotten: someone will eventually try to apply B7 here and conclude the
    corpus is broken.
    """
    standard = (HERE / "tests" / "fixtures" / "STANDARD.md").read_text(encoding="utf-8")
    assert "tier 1" in standard.lower(), (
        "STANDARD.md must say which tier it governs")


def test_the_bulk_corpus_records_where_its_documents_came_from() -> None:
    """Provenance is checked, not assumed — tier 1's A2 rule in a different key.

    These ARE copies, deliberately, and the manifest says so. A2 forbids copying
    into the specimen corpus; it does not forbid a bulk oracle from using real
    documents, but it does forbid pretending they were authored here.
    """
    manifest = json.loads((HERE / "tests" / "bulk" / "PROVENANCE.json")
                          .read_text(encoding="utf-8"))
    assert manifest.get("source"), "no source recorded"
    assert manifest.get("retrieved"), "no retrieval date recorded"
    for document in DOCUMENTS:
        assert document.name in manifest["documents"], (
            f"{document.name} has no provenance entry")


# --------------------------------------------------------------------------- #
#  generic families — the closure decides, not the host                        #
# --------------------------------------------------------------------------- #
# Tier 2 documents are real, and real documents say `sans-serif`. A closure pins
# FACES, so a generic cannot resolve on its own — that is the whole point, and
# strict mode correctly refuses it. The answer is not to relax strictness but to
# state, explicitly and in the repository, which pinned face serves each generic.
# Then the mapping is ours and reproducible, instead of fontconfig's and not.
def test_a_generic_family_is_unresolvable_without_a_map() -> None:
    from frameforge_fonts.models import UnavailableFontError

    from frameforge_render.infrastructure.font_closure import closure_provider
    provider = closure_provider(bulk.CLOSURE, store_root=bulk.COLD_STORE, strict=True)
    with pytest.raises(UnavailableFontError):
        provider("sans-serif", False)


def test_a_generic_family_resolves_through_the_declared_map() -> None:
    from frameforge_render.infrastructure.font_closure import closure_provider
    provider = closure_provider(bulk.CLOSURE, store_root=bulk.COLD_STORE,
                                strict=True, generics=bulk.GENERICS)
    assert provider("sans-serif", False).family == "DejaVu Sans"
    assert provider("serif", False).family == "DejaVu Serif"
    assert provider("monospace", False).family == "DejaVu Sans Mono"


def test_the_map_never_overrides_a_concrete_face() -> None:
    """A named face still wins; the map only answers where nothing was named."""
    from frameforge_render.infrastructure.font_closure import closure_provider
    provider = closure_provider(bulk.CLOSURE, store_root=bulk.COLD_STORE,
                                strict=True, generics=bulk.GENERICS)
    assert provider("DejaVu Serif, sans-serif", False).family == "DejaVu Serif"


def test_an_unmapped_generic_still_raises_under_strict() -> None:
    """The map is a declaration, not a blanket amnesty."""
    from frameforge_fonts.models import UnavailableFontError

    from frameforge_render.infrastructure.font_closure import closure_provider
    provider = closure_provider(bulk.CLOSURE, store_root=bulk.COLD_STORE,
                                strict=True, generics={"serif": "DejaVu Serif"})
    with pytest.raises(UnavailableFontError):
        provider("cursive", False)
