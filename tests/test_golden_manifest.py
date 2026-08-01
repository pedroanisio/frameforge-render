"""Anti-drift: the gates that watch the answer key, not the answer.

WHAT BYTE COMPARISON CANNOT SEE
-------------------------------
`test_render_golden.py` renders a fixture and compares it to what is on disk.
That catches a renderer that moved. It is blind, by construction, to every way
the corpus rots from the other side — because every one of them changes the
comparison itself rather than failing it:

  * **A GOLDEN EDITED BY HAND.** The gate says `page-01.svg` diverged; someone
    pastes the produced bytes into the file. The suite goes green and the
    regression ships. This is not a hypothetical about carelessness — it is the
    single cheapest way to make a failing pixel gate stop failing, and nothing
    in a byte comparison distinguishes it from a legitimate re-bless.

  * **A FIXTURE EDITED WITHOUT A RE-BLESS.** The document changed, so of course
    the render no longer matches. The failure reads as a renderer regression,
    which sends the reader hunting through `src/` for a defect that is not
    there — and lands them on the hand-edit above.

  * **A GOLDEN RECORDED THROUGH A DIFFERENT FONT CLOSURE.** `tests/fonts/
    corpus.fp` pins the exact bytes every measurement runs through. Rebuild it
    with one face at a different version and the pixels move legitimately,
    everywhere, at once. A diff can show that they moved; it cannot say why,
    and "re-bless until green" is the only response the diff supports.

  * **A FORMAT SILENTLY DROPPING OUT OF THE LOCK.** A fixture pinned in SVG but
    not in HTML looks exactly like a fixture pinned in both — one directory
    listing away from a coverage claim that is half true.

`tests/golden/MANIFEST.json` is the ledger that makes each of those fail BY
NAME. It records, per fixture, the SHA-256 of the document, of every artifact
recorded from it, and of the closure it was measured through. Its only writer is
`tooling/bless_golden.py`, so agreement between the ledger and the tree is
evidence that the tree was produced by the recorder rather than by a text
editor.

WHY A HASH AND NOT A TIMESTAMP
------------------------------
mtimes do not survive a clone, a checkout, or a CI cache restore, so a
freshness check built on them fails constantly for reasons that have nothing to
do with drift — and a gate that cries wolf is a gate that gets deleted. Content
hashes travel with the content.

WHAT THIS FILE DOES NOT CLAIM
-----------------------------
The ledger proves the tree is self-consistent and recorder-produced. It cannot
prove the recorded pixels are *correct* — that is `tests/fixtures/STANDARD.md`'s
job, graded by `test_corpus_standard.py`. A blessed defect is still a defect;
it is merely one that can no longer change without saying so.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tooling"))
import corpus_render as corpus

HERE = Path(__file__).resolve().parents[1]
FIXTURES = HERE / "tests" / "fixtures"
GOLDEN = HERE / "tests" / "golden"

#: Every fixture must be pinned in BOTH shipped web formats. Named here rather
#: than inferred from what happens to be on disk: inferring the requirement from
#: the tree makes a missing artifact self-justifying.
REQUIRED_ARTIFACTS = ("document.html",)

REBLESS = "    python tooling/bless_golden.py --rebless {stem}"


def _fixtures() -> list[Path]:
    return sorted(FIXTURES.glob("*.fg.yaml"))


def _entry(stem: str) -> dict:
    entry = corpus.load_manifest().get("fixtures", {}).get(stem)
    if entry is None:
        pytest.fail(f"{stem} is in the corpus with no manifest entry. "
                    f"Record it:\n{REBLESS.format(stem=stem)}")
    return entry


# --------------------------------------------------------------------------- #
# The ledger and the corpus describe the same set of fixtures                   #
# --------------------------------------------------------------------------- #
def test_the_manifest_exists() -> None:
    """Its absence is not "no drift yet" — it is no ledger, and every gate below
    would vacuously pass."""
    assert corpus.MANIFEST.is_file(), (
        f"the golden manifest is missing: {corpus.MANIFEST}\n"
        f"Rebuild it:  make golden")


def test_the_manifest_declares_the_schema_this_gate_reads() -> None:
    """A future field layout must announce itself rather than being read with
    the wrong assumptions and passing for the wrong reason."""
    assert corpus.load_manifest().get("schema") == corpus.MANIFEST_SCHEMA


def test_every_fixture_has_a_manifest_entry() -> None:
    recorded = set(corpus.load_manifest().get("fixtures", {}))
    missing = sorted(p.name.removesuffix(".fg.yaml") for p in _fixtures()
                     if p.name.removesuffix(".fg.yaml") not in recorded)
    assert missing == [], (
        f"fixtures in the corpus with nothing recorded about them: {missing}\n"
        f"Record them:  make golden")


def test_the_manifest_has_no_orphan_entries() -> None:
    """A fixture that left the corpus must lose its ledger entry too, or the
    manifest keeps asserting facts about a document that no longer exists."""
    stems = {p.name.removesuffix(".fg.yaml") for p in _fixtures()}
    orphans = sorted(s for s in corpus.load_manifest().get("fixtures", {})
                     if s not in stems)
    assert orphans == [], (
        f"manifest entries whose fixture is gone: {orphans}\n"
        f"Rebuild the ledger:  make golden")


# --------------------------------------------------------------------------- #
# Per fixture: the document, the artifacts, and the measurement basis           #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_the_fixture_is_the_document_that_was_blessed(fixture: Path) -> None:
    """THE STALE-ANSWER-KEY GATE.

    Edit a fixture and the render legitimately stops matching its golden — but
    the byte gate reports that as a renderer regression, which is the wrong
    place to look and the shortest path to editing the golden by hand. Naming
    the real cause here turns a confusing pixel diff into one line.
    """
    stem = fixture.name.removesuffix(".fg.yaml")
    recorded = _entry(stem)["fixture_sha256"]
    assert corpus.sha256(fixture.read_bytes()) == recorded, (
        f"{stem}.fg.yaml changed since its golden was recorded — the golden is "
        f"stale, the renderer is not necessarily at fault. If the document "
        f"change is INTENDED:\n{REBLESS.format(stem=stem)}")


@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_the_golden_files_are_the_bytes_that_were_blessed(fixture: Path) -> None:
    """THE HAND-EDITED-GOLDEN GATE.

    Every file in the fixture's golden directory must be listed in the ledger
    and hash to what was recorded, and nothing may be listed that is not on
    disk. A golden pasted over by hand fails here even though the render gate it
    was pasted to satisfy now passes — which is the whole point: the two gates
    cannot be satisfied by the same edit.
    """
    stem = fixture.name.removesuffix(".fg.yaml")
    recorded = _entry(stem)["artifacts"]
    out = GOLDEN / stem
    assert out.is_dir(), (f"{stem} has a manifest entry and no golden "
                          f"directory:\n{REBLESS.format(stem=stem)}")

    on_disk = sorted(p.name for p in out.iterdir() if p.is_file())
    assert on_disk == sorted(recorded), (
        f"{stem}: the golden directory and the manifest list different files.\n"
        f"  on disk:   {on_disk}\n  recorded:  {sorted(recorded)}\n"
        f"{REBLESS.format(stem=stem)}")

    tampered = [name for name, digest in sorted(recorded.items())
                if corpus.sha256((out / name).read_bytes()) != digest]
    assert tampered == [], (
        f"{stem}: golden file(s) {tampered} do not hash to what "
        f"tooling/bless_golden.py recorded. A golden is written by the recorder "
        f"and never by hand. If the change is INTENDED:\n"
        f"{REBLESS.format(stem=stem)}")


@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_the_fixture_is_pinned_in_every_shipped_format(fixture: Path) -> None:
    """BOTH web formats, or the coverage claim is half true.

    SVG pages are required by count — a fixture that solves to nothing has no
    lock at all — and each named artifact by presence. A re-bless that recorded
    only SVG fails here rather than leaving HTML quietly unwatched.
    """
    stem = fixture.name.removesuffix(".fg.yaml")
    entry = _entry(stem)
    artifacts = entry["artifacts"]

    svg_pages = sorted(n for n in artifacts if n.endswith(".svg"))
    assert svg_pages, f"{stem} pins no SVG page:\n{REBLESS.format(stem=stem)}"
    assert len(svg_pages) == entry["pages"], (
        f"{stem}: manifest says {entry['pages']} page(s) but records "
        f"{len(svg_pages)} SVG file(s)")

    missing = [name for name in REQUIRED_ARTIFACTS if name not in artifacts]
    assert missing == [], (
        f"{stem} is pinned in SVG but not in {missing} — the HTML backend "
        f"renders this document and nothing is watching it.\n"
        f"{REBLESS.format(stem=stem)}")


@pytest.mark.parametrize("fixture", _fixtures(), ids=lambda p: p.name)
def test_the_golden_was_measured_through_the_pinned_closure(fixture: Path) -> None:
    """THE MOVED-MEASUREMENT-BASIS GATE.

    Every advance in the corpus comes from `tests/fonts/corpus.fp`. Rebuild it
    and the pixels move everywhere at once, for a reason no pixel diff can
    state. This says it in one line, at the fixture, before anyone starts
    bisecting `src/`.
    """
    stem = fixture.name.removesuffix(".fg.yaml")
    assert _entry(stem)["closure_sha256"] == corpus.closure_digest(), (
        f"{stem} was recorded through a different tests/fonts/corpus.fp. The "
        f"font closure moved, so every measurement in this fixture moved with "
        f"it. If the closure change is INTENDED, re-record the whole corpus so "
        f"one basis holds across it:\n    make golden")


# --------------------------------------------------------------------------- #
# The ledger itself                                                            #
# --------------------------------------------------------------------------- #
def test_the_manifest_is_canonically_serialized() -> None:
    """The ledger is machine-written, so its shape is checkable too.

    Catches the edit that is invisible to every hash above: someone opening
    MANIFEST.json, changing a value, and re-saving it. Re-serializing what is on
    disk and comparing byte-for-byte also keeps the file diffing as a ledger —
    one fixture re-blessed is a one-fixture diff.
    """
    text = corpus.MANIFEST.read_text(encoding="utf-8")
    assert text == corpus.dumps_manifest(corpus.load_manifest()), (
        "tests/golden/MANIFEST.json is not in the canonical form "
        "tooling/bless_golden.py writes — it has been hand-edited or written "
        "by something else. Rebuild it:  make golden")


def test_the_manifest_carries_its_own_warning() -> None:
    """The note travels with the file, where someone about to hand-edit it will
    actually be looking — not only in this docstring, which they will not open."""
    assert corpus.load_manifest().get("note") == corpus.MANIFEST_NOTE
