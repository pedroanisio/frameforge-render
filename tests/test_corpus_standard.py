"""The golden corpus grades itself against `tests/fixtures/STANDARD.md`.

A standard nobody executes is a wish. Each test here is one clause of that
document, asserted over every fixture, so a corpus that drifts from its own
rules fails rather than quietly stops meaning anything.

The clause each test enforces is named in its docstring.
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
from frameforge_render.domain.services import conic
from frameforge_render.domain.services.legibility import assess_pages

FIXTURES = sorted((HERE / "tests" / "fixtures").glob("*.fg.yaml"))
IDS = [p.name for p in FIXTURES]

#: The generic CSS families. A closure pins FACES; a generic is a request for
#: whatever the host thinks it means, which is the thing the closure removes.
_GENERICS = {"serif", "sans-serif", "sans", "monospace", "mono", "cursive",
             "fantasy", "system-ui"}


def _svg(fixture: Path) -> str:
    return "".join(_corpus.render_pages(fixture))


def _doc(fixture: Path) -> dict:
    return yaml.safe_load(fixture.read_text(encoding="utf-8"))


#: The keys a C2/A5 sidecar may declare, each mapped to a gate that reads it.
#: `paint` is deliberately absent: this tree has no paint report to assert
#: against, and accepting the key would make a sidecar look enforced when the
#: only thing checking it is the reader's optimism. `role` earns its place by
#: the same test — `test_a3_a_gauge_only_fixture_declares_itself` validates it
#: and `_is_gauge` acts on it.
_EXPECT_KEYS = {"legibility", "overflow", "warnings", "role"}

#: The clauses a `role: gauge` fixture is excused from — STANDARD.md A5.
#:
#: Data, not an `if` buried in a gate, so widening the carve-out is a one-line
#: diff a reviewer can see. Both entries grade CRAFT. Nothing that protects the
#: lock is here: C1's legibility and overflow reports still apply (declared
#: through the sidecar rather than switched off), and so do C5, D, E and the
#: byte floor.
_GAUGE_EXEMPT = frozenset({"b1_palette", "b7_pairing"})


def _is_gauge(fixture: Path) -> bool:
    """True when the fixture declares itself gauge-only (STANDARD.md A5).

    Read from the sidecar and nowhere else. Inferring the role from a fixture's
    shape would let any document earn the exemption by failing harder.
    """
    return ((_expected(fixture) or {}).get("role")) == "gauge"


def _skip_if_gauge(fixture: Path, clause: str) -> None:
    """Stand down for a declared gauge-only fixture, saying so out loud.

    A visible skip, not a silent early return: the corpus's own history is that
    a gate which quietly declined to run (`pytest.importorskip` in the retired
    parity module) read as coverage for months. The reason names the clause and
    the fixture, so a reader of the run sees exactly what was not graded.
    """
    if clause in _GAUGE_EXEMPT and _is_gauge(fixture):
        pytest.skip(f"{fixture.name} declares role: gauge — STANDARD.md A5 "
                    f"excuses {clause}; every lock clause still applies")


def _expected(fixture: Path) -> dict | None:
    """The C2 sidecar for `fixture`, or None where the fixture is positive.

    STANDARD.md C2: some engine paths can only be pinned by tripping a
    diagnostic. Such a fixture is legitimate, but it declares exactly which
    signals it provokes — an undeclared signal is a defect, a declared one is a
    specification. Until 2026-08-01 the clause was prose: nothing read a
    sidecar, so C1 asserted emptiness over the whole corpus and a negative
    fixture simply could not be admitted.
    """
    sidecar = fixture.with_name(fixture.name.removesuffix(".fg.yaml") + ".expect.yaml")
    if not sidecar.is_file():
        return None
    declared = yaml.safe_load(sidecar.read_text(encoding="utf-8")) or {}
    unknown = set(declared) - _EXPECT_KEYS
    assert not unknown, (
        f"{sidecar.name} declares {sorted(unknown)}, which no gate reads; "
        f"a sidecar key nothing enforces is worse than no sidecar at all")
    return declared


def _declared(expected: dict | None, key: str, *fields: str) -> list[tuple]:
    return sorted(tuple(entry.get(f) for f in fields)
                  for entry in ((expected or {}).get(key) or []))


@pytest.fixture(scope="module")
def rendered() -> dict[str, str]:
    return {p.name: _svg(p) for p in FIXTURES}


def test_the_corpus_is_not_empty() -> None:
    assert FIXTURES, "no fixtures — the regression floor is the empty set"


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_c1_renders_with_an_empty_legibility_report(fixture: Path) -> None:
    """C1 — a positive fixture renders clean; C2 — a negative one renders EXACTLY
    what its sidecar declares.

    A fixture that trips the engine's own readability gate is teaching the
    wrong lesson while claiming to be a reference — unless tripping it is the
    point, in which case the trip is a specification and is written down.
    """
    signals = assess_pages(_corpus.render_pages(fixture))
    observed = sorted((s.page, s.code, s.level) for s in signals)
    declared = _declared(_expected(fixture), "legibility", "page", "code", "level")
    assert observed == declared, "\n".join(
        [f"declared {declared}", "observed:"] +
        [f"  {s.level}: {s.code} — {s.value} vs {s.threshold} ({s.detail or ''})"
         for s in signals])


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_c1_renders_without_losing_content_to_its_own_boxes(fixture: Path) -> None:
    """C1 — "`overflow_report` and `paint_report` return none", executed.

    Only the legibility half of C1 was ever asserted. The overflow half was
    written down and trusted, and it does not hold by luck: editing a fixture's
    copy — to describe a feature more accurately, say — silently pushes a line
    past the box it was measured for, and the render clips it mid-sentence while
    every other gate stays green. That happened while writing this suite, which
    is why the clause is now code.
    """
    doc = normalize_doc(_doc(fixture))
    renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    for page in doc.get("pages", []):
        if isinstance(page, dict):
            renderer.render_page(page)
    truncations = renderer.diagnostics.get("truncations") or []
    observed = sorted((t.get("id"), t.get("kind")) for t in truncations)
    declared = _declared(_expected(fixture), "overflow", "id", "kind")
    losses = [f"{t.get('id')}: {t.get('kind')} — kept {t.get('lines_kept')}, "
              f"dropped {t.get('lines_dropped')} ({t.get('dropped_text') or ''!r})"
              for t in truncations]
    assert observed == declared, "\n".join([f"declared {declared}"] + losses)


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_b7_uses_at_least_three_type_families(fixture: Path, rendered) -> None:
    """B7 — three families with distinct duties: text / label / data."""
    families = set(re.findall(r"font-family:([^;\"]+)", rendered[fixture.name]))
    assert len(families) >= 3, f"only {sorted(families)}"


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_b7_uses_at_least_three_colours(fixture: Path, rendered) -> None:
    """B7 — three colours beyond the ground, so the paint path does real work."""
    svg = rendered[fixture.name]
    colours = ({c.lower() for c in re.findall(r"fill:(#[0-9a-fA-F]{3,6})", svg)}
               | {c.lower() for c in re.findall(r'(?:fill|stroke)="(#[0-9a-fA-F]{3,6})"', svg)})
    assert len(colours) >= 4, f"only {sorted(colours)}"


#: A synthesised paint server — the wedge fan the SVG painter emits for a conic
#: gradient (`domain/services/conic.py`), or a `<pattern>` tile.
_SYNTHESISED_PAINT = re.compile(r"<pattern\b.*?</pattern>", re.DOTALL)


def _hexes(svg: str) -> set[str]:
    return {c.lower() for c in re.findall(r"#[0-9a-fA-F]{3,8}", svg)}


def _on_a_declared_ramp(color: str, declared: set[str], tol: int = 2) -> bool:
    """True when `color` lies on the segment between two DECLARED colours.

    This is what makes an interpolated gradient step palette-owned. A
    `<linearGradient>` gets to emit only its stops and let the rasterizer
    interpolate; a conic has no primitive, so the engine interpolates and the
    intermediate steps appear in the markup. They are no less owned — every one
    is determined entirely by two colours the document declared — but a literal
    set-membership test cannot see that.

    The constraint stays tight: a colour off every declared segment still fails,
    so an engine inventing a `#999` divider is caught exactly as before.
    """
    target = conic.parse_color(color)
    if target is None:
        return False
    palette = [c for c in (conic.parse_color(d) for d in declared) if c is not None]
    for i, c0 in enumerate(palette):
        for c1 in palette[i:]:
            # Solve t on the channel with the most travel, then verify the rest.
            spread = [(abs(b - a), k) for k, (a, b) in enumerate(zip(c0, c1))]
            travel, axis = max(spread)
            if travel == 0:
                continue
            t = (target[axis] - c0[axis]) / (c1[axis] - c0[axis])
            if not -0.01 <= t <= 1.01:
                continue
            if all(abs(a + (b - a) * t - v) <= tol
                   for a, b, v in zip(c0, c1, target)):
                return True
    return False


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_b1_paints_only_the_declared_palette(fixture: Path, rendered) -> None:
    """B1 — closed palette: every colour in the render was declared.

    B1 says the palette is declared once in `defs.tokens.colors` and no object
    carries inline hex. It said nothing about the colours the ENGINE invents,
    because until 2026-08-01 nobody had counted them — and `UmlRenderer` was
    inventing two, a `#999` compartment divider and `#222` member text, in the
    one fixture whose object type reached that code. A document cannot be
    themed, printed in another ink, or checked for contrast against a palette
    it does not fully own.

    White is exempt: it is the page ground the SVG root always paints, not a
    palette entry (`svg` emits `fill="white"` before any object exists).

    A5: a gauge-only fixture is excused. B1 asks a document to OWN its palette —
    one ground, one ink, one accent, and a seventh colour earning its place. A
    generated atlas of manufactured light has seventy, and declaring all seventy
    would satisfy the letter of the clause while emptying it: the teeth of B1
    are that someone CHOSE the palette, and a list scraped back out of the
    render is not a choice.

    SYNTHESISED PAINT SERVERS are held to ownership rather than membership.
    A conic gradient has no SVG primitive, so the engine interpolates the ramp
    itself and every step lands in the markup — where a `<linearGradient>` would
    have emitted two stops and let the rasterizer do it. Judging those steps by
    set membership would ban conic gradients from the corpus outright, which is
    an accidental prohibition rather than a decision. So inside a `<pattern>` a
    colour must lie ON A SEGMENT between two declared colours; everywhere else
    it must be declared outright.
    """
    _skip_if_gauge(fixture, "b1_palette")
    svg = rendered[fixture.name]
    doc = _doc(fixture)
    declared = {str(v).lower()
                for v in ((doc.get("defs") or {}).get("tokens") or {})
                .get("colors", {}).values()}
    exempt = declared | {"#fff", "#ffffff"}

    leaked = _hexes(_SYNTHESISED_PAINT.sub("", svg)) - exempt
    assert not leaked, (
        f"{sorted(leaked)} painted but never declared; the fixture's palette is "
        f"{sorted(declared)}")

    stray = {c for c in _hexes("".join(_SYNTHESISED_PAINT.findall(svg))) - exempt
             if not _on_a_declared_ramp(c, declared)}
    assert not stray, (
        f"{sorted(stray)} painted inside a synthesised paint server but lies on "
        f"no ramp between two declared colours; the palette is {sorted(declared)}")


def test_b1_the_ramp_exemption_does_not_blunt_the_gate() -> None:
    """The negative control for `_on_a_declared_ramp`.

    Relaxing B1 for synthesised paint is only safe if the relaxed rule still
    rejects the colours B1 was written to catch. `#999999` and `#222222` are the
    two `UmlRenderer` was inventing; neither sits on a segment between the
    palette below, so both must still fail.
    """
    palette = {"#f4f1ea", "#1f2933", "#9c3d10"}
    assert _on_a_declared_ramp("#9c3d10", palette)          # a declared colour
    assert _on_a_declared_ramp("#5e6621", palette) is False  # off every segment
    assert _on_a_declared_ramp("#999999", palette) is False  # the UML divider
    assert _on_a_declared_ramp("#00ff00", palette) is False  # nothing like it
    assert _on_a_declared_ramp("not-a-colour", palette) is False
    # a genuine midpoint of two declared colours IS owned
    midpoint = conic.mix_color("#f4f1ea", "#1f2933", 0.5)
    assert _on_a_declared_ramp(midpoint, palette)


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_e4_the_render_names_no_unpinnable_generic_face(fixture: Path, rendered) -> None:
    """E4, on the RENDER rather than the fixture.

    `test_e_every_face_is_pinned_by_the_closure` checks what the fixture
    declares. It cannot see a face the engine injects: `UmlRenderer` hardcoded
    `font-family:sans-serif`, a generic the closure cannot pin, so those runs
    measured by estimate while the page around them measured exactly — a
    silent split in the determinism guarantee the closure exists to give.
    """
    families = {f.strip() for f in re.findall(r"font-family:([^;\"]+)",
                                              rendered[fixture.name])}
    bare = {f for f in families if f in _GENERICS}
    assert not bare, (
        f"the render names the bare generic {sorted(bare)}, which no closure "
        f"pins — every emitted family must carry a concrete face first")


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_b7_pairs_two_renders(fixture: Path) -> None:
    """B7 — two side-by-side panels, or (flow exemption) two pages.

    `flow_layout.content_box` resolves the column from `regions[0]` only, so a
    flow page has exactly one column and cannot hold two panels. Flow fixtures
    pair across adjacent pages instead; everything else pairs in-page.

    A5: a gauge-only fixture is excused. Pairing exists so a behaviour is
    *visible in the diff* to a reviewer comparing two panels — a duty of a
    specimen. A document that is only ever a byte gauge has no reviewer to serve
    here, and an atlas is not a comparison sheet.
    """
    _skip_if_gauge(fixture, "b7_pairing")
    doc = _doc(fixture)
    pages = doc.get("pages") or []
    is_flow = any(p.get("mode") == "flow" for p in pages if isinstance(p, dict))
    rendered_pages = _corpus.render_pages(fixture)
    if is_flow:
        assert len(rendered_pages) >= 2, (
            "a flow fixture pairs across pages; this one renders "
            f"{len(rendered_pages)}")
    else:
        ids = set(re.findall(r'id="([a-z0-9_]+)"', "".join(rendered_pages)))
        panelled = {i for i in ids if i.endswith(("_a", "_b"))}
        assert {i for i in panelled if i.endswith("_a")} and \
               {i for i in panelled if i.endswith("_b")}, (
            f"expected an _a/_b panel pair; found ids {sorted(ids)}")


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_reading_order_references_all_resolve(fixture: Path, rendered) -> None:
    """The a11y contract: every id named in data-reading-order exists.

    This is the defect that motivated the test. Before 2026-08-01 the renderer
    emitted `data-reading-order` and dropped the ids, so 0 of 35 references
    across the corpus pointed at an element — a well-formed, completely inert
    attribute, which reads as an implemented feature.
    """
    svg = rendered[fixture.name]
    for order in re.findall(r'data-reading-order="([^"]*)"', svg):
        for oid in order.split():
            assert f'id="{oid}"' in svg, (
                f"reading_order names {oid!r}, which no element carries")


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_e_every_face_is_pinned_by_the_closure(fixture: Path) -> None:
    """E — a fixture may only name faces the corpus closure pins.

    `corpus_render` renders strict, but strict only fires when a face is
    actually MEASURED: a fixture that never wraps or justifies never invokes
    the provider and could name anything. This closes that gap statically.
    """
    from frameforge_render.infrastructure.font_closure import load_closure

    pinned = {family for family, _ in load_closure(_corpus.CLOSURE, _corpus.COLD_STORE)}
    text = fixture.read_text(encoding="utf-8")
    for chain in re.findall(r"font_family:\s*\[([^\]]+)\]", text):
        names = [n.strip().strip("'\"") for n in chain.split(",")]
        concrete = [n for n in names if n.lower() not in _GENERICS]
        assert concrete, f"{chain!r} names no concrete face"
        assert any(n.casefold() in pinned for n in concrete), (
            f"{concrete} is not pinned by the closure, which holds {sorted(pinned)}")


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_a3_references_no_asset_outside_the_repository(fixture: Path) -> None:
    """A3 — self-contained.

    The fixture this replaced referenced a `diagram.png` that is not in this
    repository, so the engine drew a missing-asset placeholder and the golden
    recorded it as correct output.
    """
    for src in re.findall(r"^\s*src:\s*(\S+)", fixture.read_text(encoding="utf-8"), re.MULTILINE):
        src = src.strip("'\"")
        if src.startswith(("http://", "https://", "data:")):
            pytest.fail(f"{src} is not self-contained")
        assert (HERE / src).exists(), f"{src} does not exist in this repository"


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_a1_description_names_what_it_pins(fixture: Path) -> None:
    """A1/D2 — the description says which engine path it pins, in prose."""
    doc = _doc(fixture)
    description = (doc.get("description") or "").strip()
    assert len(description) >= 120, "too short to name a path and a reason"
    assert "Pins" in description or "pins" in description


def test_the_corpus_renders_with_no_warnings() -> None:
    """C1 — no render warning anywhere in the corpus, except where a C2 sidecar
    declares one.

    Includes `inert_style_key`, which fires when a fixture declares a style key
    no resolver reads — the failure that made `lh: 1.45` silently render at the
    1.4 default.

    A warning IS a signal, so C2 governs it on the same terms as a legibility
    finding: `legibility-justified-measure` provokes `justification_relaxed` on
    purpose — it is the after-the-fact half of the rule it pins — and declares
    it. An undeclared warning still fails, and so does declaring one that stops
    firing.
    """
    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    offences: list[str] = []
    for fixture in FIXTURES:
        doc = normalize_doc(_doc(fixture))
        renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
        for page in doc.get("pages", []):
            if isinstance(page, dict):
                renderer.render_page(page)
        warnings = renderer.diagnostics.get("warnings") or []
        observed = sorted((w.get("kind"),) for w in warnings)
        declared = _declared(_expected(fixture), "warnings", "kind")
        if observed != declared:
            offences.append(f"{fixture.name}: declared {declared}")
            offences += [f"  {w.get('kind')} — {w.get('message')}" for w in warnings]
    assert not offences, "\n".join(offences)


# --------------------------------------------------------------------------- #
# C5 — nothing the fixture authored may vanish without saying so               #
# --------------------------------------------------------------------------- #
def test_no_fixture_silently_loses_an_object() -> None:
    """C5 — an object the fixture authored either renders or is DECLARED lost.

    THE GATE THAT WAS MISSING, AND WHAT IT COST
    -------------------------------------------
    `Renderer` files an object it could not draw under
    `diagnostics["skipped_objects"]` and draws nothing. That is a reasonable
    thing for a renderer to do. What was unreasonable is that no gate in this
    repository ever read that key: C1 reads `warnings`, C2 reads the sidecar,
    the legibility report grades what IS on the page, and the byte floor pins
    whatever came out — so an object that disappears takes its evidence with it.

    `vitreous.fg.yaml` lost ALL FIFTY-SIX of its text objects this way. Eight
    pages of an atlas rendered with no type on them at all, the golden pinned
    that, and the entire suite stayed green. The one gate that noticed was B7,
    which reported `only []` — a complaint about *craft*, three clauses away
    from the truth, which is that the document had been silently emptied.

    A byte golden cannot catch this on its own: it pins the loss as faithfully
    as it would pin the content. STANDARD.md already says exactly this about the
    overflow half of C1 — the floor "cheerfully pins the truncated text" — and
    the same reasoning applies with more force here, because a truncation leaves
    a visible stump and a skip leaves nothing.
    """
    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    offences: list[str] = []
    for fixture in FIXTURES:
        doc = normalize_doc(_doc(fixture))
        renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
        for page in doc.get("pages", []):
            if isinstance(page, dict):
                renderer.render_page(page)
        skipped = renderer.diagnostics.get("skipped_objects") or []
        if skipped:
            offences.append(f"{fixture.name}: {len(skipped)} object(s) skipped")
            offences += [f"  {s.get('type')} {s.get('id') or ''} — {s.get('error')}"
                         for s in skipped[:3]]
    assert not offences, "\n".join(offences)


def test_both_tiers_resolve_a_generic_family_the_same_way() -> None:
    """E1 — one closure, one resolution policy, across both tiers.

    `tooling/bulk_oracle.py` states the invariant in its own header: "Tier 2
    measures through the SAME pinned closure as tier 1 — same bytes, same cold
    store — so the two tiers can never disagree about what a face is."

    It was not true. Both tiers loaded the same `corpus.fp` into the same cold
    store, and then tier 2 passed `generics=` and tier 1 did not. A closure pins
    FACES, so a bare `serif` resolves only through that map: the same document
    typeset in tier 2 and vanished in tier 1, and the difference was one keyword
    argument two files apart.

    Sameness is asserted on the MAP, not on a rendered sample, because a sample
    only covers the generics it happens to name. Both tiers must read the one
    definition — importing it is what makes the invariant structural instead of
    a pair of dicts someone remembers to keep in step.
    """
    import bulk_oracle

    assert bulk_oracle.GENERICS is _corpus.GENERICS, (
        "tier 2 has its own copy of the generic-to-face map; two copies drift, "
        "and the drift is invisible until a fixture's text disappears")
    assert set(_GENERICS) >= set(_corpus.GENERICS), (
        "the corpus maps a name that is not a CSS generic family")
    faces = _corpus.closure_faces()
    for generic, face in _corpus.GENERICS.items():
        assert face.lower() in faces, (
            f"{generic!r} maps to {face!r}, which the closure does not pin — "
            f"strict mode would refuse it and the object would be skipped")


# --------------------------------------------------------------------------- #
# A5 — the gauge-only carve-out, and the rails that keep it narrow             #
# --------------------------------------------------------------------------- #
def test_a5_a_gauge_only_fixture_declares_itself() -> None:
    """A5 — the exemption is a DECLARATION, never an inference.

    STANDARD.md opens by saying a fixture has two duties: it is a **gauge** that
    pins bytes, and a **specimen** that teaches. Almost every fixture serves
    both. `vitreous` serves only the first — 58,545 lines of generated atlas
    whose watermark title is a deliberate 0.55-opacity ghost — and the tier
    table already admitted as much with "(+ `vitreous`, see below)" while never
    writing the below.

    An exemption inferred from a fixture's shape would be an exemption that
    grows quietly: any fixture that failed B1 could be reclassified by failing
    it harder. So the carve-out is claimed in the sidecar, in one word, where a
    reviewer reading the diff sees it.
    """
    for fixture in FIXTURES:
        expected = _expected(fixture)
        role = (expected or {}).get("role")
        assert role in (None, "gauge"), (
            f"{fixture.name}: unknown role {role!r}; the only declarable role is "
            f"'gauge' (see STANDARD.md A5)")


def test_a5_the_gauge_exemption_is_narrow_and_enumerated() -> None:
    """A5 — a gauge fixture is excused from TWO clauses, and no others.

    The exempt set is written here as data so that widening it is a visible,
    reviewable edit rather than a new `if` inside a gate. B1 (closed palette)
    and B7's pairing half are excused because they grade *craft*; everything
    that protects the LOCK still applies — C1's legibility and overflow reports
    (declared through the sidecar, not switched off), C5's no-silent-loss, D, E,
    and the byte floor itself.

    B7's *other* half is deliberately NOT excused: three type families with
    distinct duties is a claim about what the render contains, and `vitreous`
    satisfies it. An exemption that swallowed the whole clause would have hidden
    the very defect that started this — 56 text objects skipped, which surfaced
    as `only []` families.
    """
    assert _GAUGE_EXEMPT == frozenset({"b1_palette", "b7_pairing"}), (
        "widening the gauge exemption is a decision, not a refactor — say so "
        "in STANDARD.md A5 and change this line deliberately")


def test_a5_the_gauge_exemption_does_not_blunt_the_gate() -> None:
    """A5 — the negative control, on the pattern `test_b1_the_ramp_exemption_
    does_not_blunt_the_gate` established.

    An exemption is only safe if it is inert for everyone who did not claim it.
    Most of the corpus must still be graded: if a future edit made `_is_gauge`
    return True broadly — a truthy default, a sidecar key typo swallowed — every
    craft clause would pass vacuously and nothing would say so.
    """
    gauges = [f.name for f in FIXTURES if _is_gauge(f)]
    graded = [f.name for f in FIXTURES if not _is_gauge(f)]
    assert graded, "every fixture claims the gauge exemption; the gate is inert"
    assert len(gauges) <= 1, (
        f"{len(gauges)} gauge-only fixtures ({gauges}). The carve-out exists for "
        f"a document that cannot be a specimen; a second one is a sign the "
        f"corpus is drifting away from being graded at all")
