"""THE one way the golden corpus is rendered.

Both the blessing tool (`tooling/bless_golden.py`) and the gate
(`tests/test_render_golden.py`) import this. They must, because a golden is a
byte-for-byte claim: if the recorder and the checker built their `Renderer`
differently — a different metrics mode, a different base_dir — every golden
would be a false failure, and the natural "fix" would be to re-bless until the
noise stopped, which silently destroys the gate.

MEASUREMENT IS PINNED, NOT DISCOVERED
-------------------------------------
The corpus renders through `tests/fonts/corpus.fp`, a `frameforge-fonts`
closure carrying the exact font bytes content-addressed by SHA-256. It is
imported into a cold store under `tests/fonts/.store/` — *not* the developer's
shared store — so the corpus measures the same on a laptop and in CI, and the
host's installed fonts are never consulted.

`strict=True`: a fixture naming a face the closure does not pin fails loudly.
The alternative is measuring it with an estimate and pinning the wrong pixels
forever, which is precisely the failure a golden corpus exists to prevent
(`tests/fixtures/STANDARD.md` §E).

TWO TARGETS, ONE RENDER PATH
----------------------------
A fixture is pinned in BOTH shipped web formats: the SVG pages *and* the HTML
document that embeds them. `--to html` is not a second renderer — it drives the
same builder with `HtmlPainter` — but "not a second renderer" is a claim about
today's code, not a property the type system holds. It was already false once:
the HTML output used to be a 1462-line standalone transform that drew 13 of the
model's 34 object types. Pinning SVG alone measures the backend that was never
going to drift and leaves the one that did unwatched, so `render_html` is here,
beside `render_pages`, measuring through the same pinned provider.
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
FIXTURES = HERE / "tests" / "fixtures"
GOLDEN = HERE / "tests" / "golden"
CLOSURE = HERE / "tests" / "fonts" / "corpus.fp"
COLD_STORE = HERE / "tests" / "fonts" / ".store"

if str(HERE / "src") not in sys.path:
    sys.path.insert(0, str(HERE / "src"))

#: WHICH PINNED FACE SERVES EACH CSS GENERIC — for BOTH tiers.
#:
#: A closure pins faces. A generic (`serif`, `sans-serif`, `monospace`) is not a
#: face: it is a request for whatever the host thinks it means, which is exactly
#: the thing a closure removes. So a generic cannot resolve on its own, and
#: strict mode refuses it — correctly. The mapping has to be declared somewhere,
#: and the only honest somewhere is here: ours, reviewable, identical on every
#: machine. Changing a line moves pixels across BOTH tiers and requires a
#: re-bless and a re-lock.
#:
#: THIS DEFINITION IS SHARED, AND THAT IS THE POINT.
#: It lived in `tooling/bulk_oracle.py` and tier 1 had no equivalent, so tier 2
#: passed `generics=` and tier 1 did not. Same closure, same cold store, two
#: different answers to "what is `serif`" — while bulk_oracle's own header
#: promised "the two tiers can never disagree about what a face is". A tier-1
#: fixture naming a generic raised `UnavailableFontError`, the renderer filed
#: the object under `diagnostics["skipped_objects"]`, and nothing read that key:
#: `vitreous.fg.yaml` lost all 56 of its text objects, the golden pinned eight
#: pages with no type on them, and the suite stayed green. `bulk_oracle` now
#: imports this name rather than holding a second copy, and
#: `test_both_tiers_resolve_a_generic_family_the_same_way` asserts they are the
#: same object, so the two can no longer drift apart quietly.
GENERICS = {
    "serif": "DejaVu Serif",
    "sans-serif": "DejaVu Sans",
    "sans": "DejaVu Sans",
    "monospace": "DejaVu Sans Mono",
    "mono": "DejaVu Sans Mono",
}

_PROVIDER = None


def closure_faces() -> set[str]:
    """The family names the closure actually pins, folded to lower case.

    Read from the closure rather than hard-coded, so a `GENERICS` entry naming a
    face that was never exported fails at the gate instead of at the first
    fixture unlucky enough to request it. The closure maps `(family, weight)` to
    face bytes and already lower-cases the family, which is why callers compare
    case-insensitively.
    """
    from frameforge_render.infrastructure.font_closure import load_closure

    return {str(family).lower() for family, _weight in load_closure(CLOSURE)}


def metrics_provider():
    """The corpus's pinned metrics provider, built once per process.

    `strict=True` with `generics=GENERICS`: the closure is the only source of
    glyph advances, and the generic names resolve through a map this repository
    owns. Strictness without the map is not stricter — it just moves the failure
    from "measured with an estimate" to "silently not drawn at all".
    """
    global _PROVIDER
    if _PROVIDER is None:
        from frameforge_render.infrastructure.font_closure import closure_provider

        if not CLOSURE.is_file():
            raise FileNotFoundError(
                f"the corpus font closure is missing: {CLOSURE}\n"
                f"Rebuild it with:  python tooling/build_closure.py")
        _PROVIDER = closure_provider(CLOSURE, store_root=COLD_STORE, strict=True,
                                     generics=GENERICS)
    return _PROVIDER


def render_pages(fixture: Path) -> list[str]:
    """The SVG pages a fixture solves to, through the public front door."""
    import yaml

    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    doc = normalize_doc(yaml.safe_load(Path(fixture).read_text(encoding="utf-8")))
    renderer = Renderer(doc, str(HERE), metrics_provider=metrics_provider())
    pages: list[str] = []
    for page in doc.get("pages", []):
        if isinstance(page, dict):
            pages.extend(renderer.render_page(page))
    return pages


def render_html(fixture: Path) -> str:
    """The HTML document a fixture solves to, through the public front door.

    The SAME pinned provider `render_pages` uses. The HTML backend accepts a
    provider precisely so its lock can be measured identically to the SVG one;
    passing anything else here — or letting it fall back to host fontconfig —
    would make the HTML golden reproduce only on the machine that recorded it.
    """
    import yaml

    from frameforge_render.infrastructure.backends.html import render_document

    doc = yaml.safe_load(Path(fixture).read_text(encoding="utf-8"))
    return render_document(doc, str(HERE), metrics_provider=metrics_provider())


#: One `<svg>` per rendered page, non-greedy. Safe because the backend never
#: nests an `<svg>` inside another — every page is one top-level element inside
#: its `<figure>`. `test_html_backend_parity` asserts that, so this pattern
#: cannot quietly become wrong.
_PAGE_SVG = re.compile(r"<svg\b.*?</svg>", re.DOTALL)


def page_svgs(html: str) -> list[str]:
    """The page marks embedded in an HTML document, in document order.

    This is what makes the two locks comparable: without it, "HTML renders the
    same document" is a claim about two opaque blobs.
    """
    return _PAGE_SVG.findall(html)


def sha256(data: str | bytes) -> str:
    """The corpus's ONE digest function — used for fixtures, goldens and the
    font closure alike, so a hash in the manifest means the same thing
    everywhere. Text is hashed as UTF-8, which is how every artifact is written.
    """
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def closure_digest() -> str:
    """The SHA-256 of the pinned font closure the corpus measures through.

    Recorded per fixture at bless time. If the closure is rebuilt with a
    different face, every golden recorded against the old one is measuring
    something that no longer exists — a drift no pixel comparison can name,
    because the pixels legitimately moved and the diff cannot say why.
    """
    if not CLOSURE.is_file():
        raise FileNotFoundError(
            f"the corpus font closure is missing: {CLOSURE}\n"
            f"Rebuild it with:  python tooling/build_closure.py")
    return sha256(CLOSURE.read_bytes())


#: The anti-drift ledger. `bless_golden.py` is its only writer; every gate reads
#: it. See `tests/test_golden_manifest.py` for what it makes impossible.
MANIFEST = GOLDEN / "MANIFEST.json"

MANIFEST_SCHEMA = 1

MANIFEST_NOTE = (
    "Written ONLY by tooling/bless_golden.py. Hand-editing this file to quiet a "
    "failing gate defeats its entire purpose: it exists so that a golden edited "
    "by hand, a fixture edited without a re-bless, and a golden recorded "
    "against a different font closure each fail by NAME instead of surfacing "
    "as an unexplained pixel diff."
)


def dumps_manifest(manifest: dict) -> str:
    """The manifest's ONE serialization — canonical, so it diffs like a ledger.

    Sorted keys and a fixed indent mean a re-bless that changed one fixture
    produces a one-fixture diff. `test_the_manifest_is_canonically_serialized`
    re-serializes what is on disk and compares, so a hand-edit that reflows the
    file is caught even when every hash inside it is still correct.
    """
    import json

    return json.dumps(manifest, indent=2, sort_keys=True) + "\n"


def load_manifest() -> dict:
    """The manifest as written, or an empty one when the corpus has never been
    blessed. Never repairs what it reads — a gate cannot both check a file and
    silently fix it."""
    import json

    if not MANIFEST.is_file():
        return {"schema": MANIFEST_SCHEMA, "note": MANIFEST_NOTE, "fixtures": {}}
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def fixtures() -> list[Path]:
    return sorted(FIXTURES.glob("*.fg.yaml"))
