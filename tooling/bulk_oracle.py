#!/usr/bin/env python3
"""Tier 2 — the bulk regression oracle.

`tests/fixtures/` (tier 1) is a specimen corpus: hand-authored, graded against
`STANDARD.md`, read by people learning the engine. Its breadth is capped by how
many documents a human will craft.

This is the other half. Tier 2 documents are real, large and frequently ugly;
their typography is nobody's concern. They exist to be rendered in bulk so a
change that moves a pixel anywhere in ~90 pages fails loudly. They are COPIES,
recorded as such in `tests/bulk/PROVENANCE.json` — tier 1's "never copy" rule
(A2) protects specimens from inheriting another project's purposes, and does not
apply to input data used as a regression oracle.

TOLERANCE, AND WHY IT IS NOT A LOOPHOLE
---------------------------------------
Tier 1 compares bytes, which is right for ten curated pages. Applied to ninety
it produces a specific failure: a float that renders `12.699999` instead of
`12.7` fails the gate, the only available response is a re-bless, and the
re-bless silently accepts everything ELSE that moved in the same run. The gate
becomes a habit instead of a check.

`within_tolerance` compares the two renders' non-numeric skeletons EXACTLY and
their numbers within an epsilon. A rounding change passes; a moved box, a
changed tag, a different glyph, or an added coordinate does not. The primary
gate is still the hash — tolerance is the tool for classifying a hash miss, not
a replacement for it.

    python tooling/bulk_oracle.py --status     # what is locked
    python tooling/bulk_oracle.py --check      # verify against the lock
    python tooling/bulk_oracle.py --relock     # re-record — INTENDED changes only
    python tooling/bulk_oracle.py --classify   # for a miss: rounding, or real?
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
BULK = HERE / "tests" / "bulk"
DOCUMENTS = BULK / "documents"
LOCK = BULK / "oracle.lock.json"
PROVENANCE = BULK / "PROVENANCE.json"
#: Tier 2 measures through the SAME pinned closure as tier 1 — same bytes, same
#: cold store, and (since 2026-08-01) the same generic-to-face map — so the two
#: tiers cannot disagree about what a face is. The map is the part that used to
#: be missing; see `GENERICS` below.
CLOSURE = HERE / "tests" / "fonts" / "corpus.fp"
COLD_STORE = HERE / "tests" / "fonts" / ".store"

if str(HERE / "src") not in sys.path:
    sys.path.insert(0, str(HERE / "src"))
# `corpus_render` is the shared definition of how this corpus renders. Importing
# it by name requires tooling/ on the path even when this module is imported
# rather than run as a script.
if str(HERE / "tooling") not in sys.path:
    sys.path.insert(0, str(HERE / "tooling"))

#: WHICH PINNED FACE SERVES EACH CSS GENERIC — IMPORTED, NOT REDECLARED.
#:
#: Tier 2 documents are real, and real documents say `sans-serif`. A closure
#: pins faces, so a generic cannot resolve on its own — strict mode refuses it,
#: correctly. Rather than relax strictness (which would silently fall back to
#: the estimate and pin the wrong pixels), the mapping is declared once, in
#: `tooling/corpus_render.py`, beside the provider both tiers build.
#:
#: It used to be declared HERE, and tier 1 had no equivalent — which made the
#: header's promise above ("the two tiers can never disagree about what a face
#: is") false in the one way that matters: same closure, same cold store, two
#: different answers to "what is `serif`". A tier-1 fixture naming a generic
#: raised `UnavailableFontError` and the renderer skipped the object silently.
#: `vitreous.fg.yaml` lost all 56 of its text objects to that gap.
#:
#: Re-exported under the old name so this module's readers still find it where
#: they expect. Changing a line in the shared dict moves pixels across BOTH
#: tiers and requires a re-bless and a re-lock.
from corpus_render import GENERICS

#: Default epsilon for `--classify`. One thousandth of a canvas unit is far
#: below anything a human can see and far above float-repr noise.
DEFAULT_EPSILON = 1e-3

#: A signed decimal, with optional exponent. Deliberately NOT anchored to
#: attribute values: numbers appear inside `d=`, `transform=`, `viewBox=` and
#: bare text, and all of them must compare numerically.
_NUMBER = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


_PROVIDER = None


def metrics_provider():
    """Tier 2's provider: the corpus closure, strict, plus the generic map.

    Strict for the same reason tier 1 is strict — a face measured by estimate
    pins the wrong pixels — and mapped because real documents say `sans-serif`
    and the mapping must be ours rather than the host's.
    """
    global _PROVIDER
    if _PROVIDER is None:
        from frameforge_render.infrastructure.font_closure import closure_provider

        if not CLOSURE.is_file():
            raise FileNotFoundError(
                f"the corpus font closure is missing: {CLOSURE}\n"
                f"Rebuild it with:  python tooling/build_closure.py")
        _PROVIDER = closure_provider(CLOSURE, store_root=COLD_STORE,
                                     strict=True, generics=GENERICS)
    return _PROVIDER


def documents() -> list[Path]:
    """Every tier-2 document, in either spelling.

    Tier 2 is REAL documents copied with provenance, and real documents come as
    both `.fg.json` and `.fg.yaml`. Globbing only the first silently ignored
    every YAML copy — the lock stayed at nine documents while fourteen sat in
    the directory, which is the same class of quiet omission this corpus exists
    to catch.
    """
    if not DOCUMENTS.is_dir():
        return []
    return sorted(list(DOCUMENTS.glob("*.fg.json"))
                  + list(DOCUMENTS.glob("*.fg.yaml")))


def _load(path: Path):
    """Parse a tier-2 document from either spelling."""
    text = path.read_text(encoding="utf-8")
    if path.name.endswith(".fg.yaml"):
        import yaml
        return yaml.safe_load(text)
    return json.loads(text)


def _skeleton_and_numbers(svg: str) -> tuple[str, list[float]]:
    """Split an SVG into its non-numeric skeleton and its numbers, in order.

    The skeleton keeps every tag, attribute name, delimiter and character of
    text content — only the numeric literals are lifted out. Two renders whose
    skeletons differ are structurally different and no epsilon can reconcile
    them.
    """
    numbers: list[float] = []

    def take(match: re.Match) -> str:
        numbers.append(float(match.group()))
        return "\0"

    return _NUMBER.sub(take, svg), numbers


def within_tolerance(ref: str, cur: str, eps: float = DEFAULT_EPSILON) -> bool:
    """True when `cur` differs from `ref` only by numbers within `eps`."""
    ref_skeleton, ref_numbers = _skeleton_and_numbers(ref)
    cur_skeleton, cur_numbers = _skeleton_and_numbers(cur)
    if ref_skeleton != cur_skeleton:
        return False
    if len(ref_numbers) != len(cur_numbers):
        return False
    return all(abs(a - b) <= eps for a, b in zip(ref_numbers, cur_numbers))


def render_pages(document: Path) -> list[str]:
    """The SVG pages a tier-2 document solves to.

    Rendered through the SAME pinned-closure path as tier 1 (`corpus_render`),
    so a lock recorded on a laptop reproduces in CI and the host's fonts are
    never consulted.
    """
    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    doc = normalize_doc(_load(Path(document)))
    renderer = Renderer(doc, str(HERE), metrics_provider=metrics_provider())
    pages: list[str] = []
    for page in doc.get("pages", []):
        if isinstance(page, dict):
            pages.extend(renderer.render_page(page))
    return pages


def page_hashes(document: Path) -> list[str]:
    return [hashlib.sha256(svg.encode("utf-8")).hexdigest()
            for svg in render_pages(document)]


def load_lock() -> dict[str, list[str]]:
    if not LOCK.is_file():
        return {}
    return json.loads(LOCK.read_text(encoding="utf-8"))


def relock() -> int:
    manifest = {d.name: page_hashes(d) for d in documents()}
    BULK.mkdir(parents=True, exist_ok=True)
    LOCK.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    pages = sum(len(v) for v in manifest.values())
    print(f"locked {len(manifest)} document(s), {pages} page(s) -> "
          f"{LOCK.relative_to(HERE)}")
    return 0


def status() -> int:
    lock = load_lock()
    docs = documents()
    print(f"tier 2: {len(docs)} document(s), {sum(len(v) for v in lock.values())} "
          f"page(s) locked")
    for document in docs:
        n = len(lock.get(document.name, []))
        print(f"  {'  ' if n else '!!'} {document.name:38s} {n:3d} pages")
    return 0


def check() -> int:
    lock = load_lock()
    failures = 0
    for document in documents():
        expected, actual = lock.get(document.name, []), page_hashes(document)
        if expected == actual:
            continue
        failures += 1
        print(f"DRIFT {document.name}: "
              f"{sum(1 for a, b in zip(actual, expected) if a != b)} page(s) differ "
              f"({len(actual)} rendered, {len(expected)} locked)")
    print("tier 2 clean" if not failures else f"{failures} document(s) drifted")
    return 1 if failures else 0


def classify(eps: float) -> int:
    """For a drifted document, say whether the drift is rounding or real.

    Requires reference SVGs (`--relock --with-refs`); without them the hash
    alone cannot be classified, and this says so rather than guessing.
    """
    refs = BULK / "refs"
    if not refs.is_dir():
        print(f"no reference SVGs at {refs.relative_to(HERE)} — "
              f"run `--relock --with-refs` first", file=sys.stderr)
        return 2
    verdict = 0
    for document in documents():
        stem = document.name.removesuffix(".fg.json").removesuffix(".fg.yaml")
        for index, svg in enumerate(render_pages(document), start=1):
            ref_path = refs / stem / f"page-{index:02d}.svg"
            if not ref_path.is_file():
                print(f"  {stem} p{index}: NO REFERENCE")
                verdict = 1
                continue
            ref = ref_path.read_text(encoding="utf-8")
            if ref == svg:
                continue
            if within_tolerance(ref, svg, eps):
                print(f"  {stem} p{index}: numeric drift within {eps:g} — rounding")
            else:
                print(f"  {stem} p{index}: STRUCTURAL or >{eps:g} — a real change")
                verdict = 1
    return verdict


def write_refs() -> None:
    refs = BULK / "refs"
    for document in documents():
        out = refs / document.name.removesuffix(".fg.json").removesuffix(".fg.yaml")
        out.mkdir(parents=True, exist_ok=True)
        for index, svg in enumerate(render_pages(document), start=1):
            (out / f"page-{index:02d}.svg").write_text(svg, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--status", action="store_true", help="what is locked")
    group.add_argument("--check", action="store_true", help="verify against the lock")
    group.add_argument("--relock", action="store_true",
                       help="re-record the lock — INTENDED changes only")
    group.add_argument("--classify", action="store_true",
                       help="rounding drift or a real change?")
    parser.add_argument("--with-refs", action="store_true",
                        help="also write reference SVGs (enables --classify)")
    parser.add_argument("--epsilon", type=float, default=DEFAULT_EPSILON)
    args = parser.parse_args(argv)

    if args.status:
        return status()
    if args.check:
        return check()
    if args.classify:
        return classify(args.epsilon)
    code = relock()
    if args.with_refs:
        write_refs()
        print(f"wrote reference SVGs to {(BULK / 'refs').relative_to(HERE)}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
