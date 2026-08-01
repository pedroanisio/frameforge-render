"""The UML box must speak UML, and it must speak the document's palette.

TWO DEFECTS, ONE CAUSE
----------------------
`UmlRenderer.box` was written as a self-contained drawing routine. It knew how
to lay compartments out and nothing about the document it was drawing into, so
it invented both its notation and its colours.

**Notation.** The member row was built as ``f"{prefix}{name}"`` where `prefix`
is the authored `visibility` value verbatim. FrameForge spells visibility with
the UML *keyword* (`public`, `private`, `protected`, `package`); UML renders it
as a single glyph (`+`, `-`, `#`, `~`, UML 2.5.1 §9.5.4). Concatenating the
keyword produced ``publicsha256: str {readOnly}`` — a member name no reader
recognises and no round-trip can parse.

**Palette.** The compartment dividers were `Stroke(color="#999")` and every
row of member text was `fill:#222` in a generic `sans-serif`. Both are
literals. The class box beside them correctly resolved `fill: card` and
`stroke: rule` from the document's tokens, so a single object painted half in
the author's palette and half in the renderer's — measured on the corpus, the
UML fixture was the only one of eight emitting colours outside its own declared
`tokens.colors`. Under any theme but light-on-white the text is unreadable, and
the generic family is a face the corpus font closure cannot pin, so the members
measured by estimate while everything around them measured exactly.

`tests/fixtures/uml-class-compartments.fg.yaml` states the contract this
restores, in its own comment on the reserved `body` style: *"The UML renderer
resolves member text through it."* It now does.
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
from frameforge_render.application.uml_renderer import VISIBILITY_GLYPHS

FIXTURE = HERE / "tests" / "fixtures" / "uml-class-compartments.fg.yaml"
DOC = yaml.safe_load(FIXTURE.read_text(encoding="utf-8"))
PALETTE = {v.lower() for v in DOC["defs"]["tokens"]["colors"].values()}
BODY = DOC["defs"]["tokens"]["text_styles"]["body"]
INK = DOC["defs"]["tokens"]["colors"][BODY["color"]].lower()


@pytest.fixture(scope="module")
def corpus_svg() -> str:
    return "".join(_corpus.render_pages(FIXTURE))


def _render(objects: list[dict], *, tokens: dict | None = None) -> str:
    doc = {
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "uml", "lang": "en",
        "defs": {"tokens": tokens} if tokens else {},
        "pages": [{
            "mode": "page", "id": "p1",
            "canvas": {"size": [400, 300], "units": "px"},
            "rendering": {"coordinate_mode": "absolute"},
            "layers": [{"id": "main", "z": 0, "objects": objects}],
        }],
    }
    solved = normalize_doc(doc)
    renderer = Renderer(solved, str(HERE))
    return "".join(s for page in solved["pages"]
                   for s in renderer.render_page(page))


def _texts(svg: str) -> list[str]:
    return re.findall(r"<text[^>]*>([^<]*)</text>", svg)


def _hexes(svg: str) -> set[str]:
    return {c.lower() for c in re.findall(r"#[0-9a-fA-F]{3,8}", svg)}


# --------------------------------------------------------------------------- #
#  1 · visibility is a glyph, not a keyword                                    #
# --------------------------------------------------------------------------- #
def test_the_glyph_map_is_the_uml_one() -> None:
    """UML 2.5.1 §9.5.4. Pinned so a future edit cannot quietly re-spell them."""
    assert VISIBILITY_GLYPHS == {
        "public": "+", "private": "-", "protected": "#", "package": "~",
    }


@pytest.mark.parametrize("keyword,glyph", sorted(VISIBILITY_GLYPHS.items()))
def test_each_visibility_keyword_renders_as_its_glyph(keyword, glyph) -> None:
    svg = _render([{
        "type": "uml.classifier_box", "id": "c", "box": [20, 20, 240, 120],
        "name": "Thing",
        "attributes": [{"name": "field", "type": "str", "visibility": keyword}],
    }])
    assert f"{glyph} field: str" in svg, (
        f"visibility {keyword!r} did not render as {glyph!r}: {_texts(svg)}")
    assert keyword not in svg, (
        f"the keyword {keyword!r} leaked into the drawing as literal text")


def test_operations_take_the_glyph_too() -> None:
    """The two row builders are separate functions and drifted independently."""
    svg = _render([{
        "type": "uml.classifier_box", "id": "c", "box": [20, 20, 240, 120],
        "name": "Thing",
        "operations": [{"name": "run", "return_type": "None",
                        "visibility": "protected"}],
    }])
    assert "# run(): None" in svg, _texts(svg)


def test_the_glyph_is_separated_from_the_name_by_one_space() -> None:
    """THE FAMILY'S FORMAT, not this renderer's preference.

    `frameforge_sdk.uml.class_diagram._format_attribute_for_width` builds
    `f"{vis} {name}"` and measures it to decide how wide a classifier box must
    be. The renderer then fills that box. If the two disagree by a character,
    every SDK-composed class diagram is sized against a string the renderer
    never draws — so the separator is a cross-repo contract, not a taste.

    (That function's docstring says it mirrors `frameforge.renderers.uml`,
    a module that no longer exists; the mirror is now this test.)
    """
    svg = _render([{
        "type": "uml.classifier_box", "id": "c", "box": [20, 20, 240, 120],
        "name": "Thing",
        "attributes": [{"name": "field", "type": "str", "visibility": "public"}],
    }])
    assert "+ field: str" in svg, _texts(svg)
    assert "+field" not in svg, "the glyph fused onto the member name"


def test_a_glyph_authored_directly_is_passed_through() -> None:
    """An author who already writes UML notation is not double-translated."""
    svg = _render([{
        "type": "uml.classifier_box", "id": "c", "box": [20, 20, 240, 120],
        "name": "Thing",
        "attributes": [{"name": "field", "type": "str", "visibility": "+"}],
    }])
    assert "+ field: str" in svg, _texts(svg)
    assert "++" not in svg


def test_an_unknown_visibility_is_kept_verbatim_and_separated() -> None:
    """Never guess, never silently drop. An unrecognised token stays visible —
    with a space, so it cannot fuse into the member name the way `public` did."""
    svg = _render([{
        "type": "uml.classifier_box", "id": "c", "box": [20, 20, 240, 120],
        "name": "Thing",
        "attributes": [{"name": "field", "type": "str", "visibility": "internal"}],
    }])
    assert "internal field: str" in svg, _texts(svg)


def test_no_visibility_renders_a_bare_member() -> None:
    """The common case must gain no stray prefix or space."""
    svg = _render([{
        "type": "uml.classifier_box", "id": "c", "box": [20, 20, 240, 120],
        "name": "Thing",
        "attributes": [{"name": "field", "type": "str"}],
    }])
    assert ">field: str<" in svg, _texts(svg)


def test_the_corpus_fixture_reads_as_uml(corpus_svg) -> None:
    """THE REGRESSION, on the committed specimen."""
    assert "+ sha256: str {readOnly}" in corpus_svg
    assert "- face_index: int" in corpus_svg
    assert "+ verify(): None" in corpus_svg
    assert "publicsha256" not in corpus_svg


# --------------------------------------------------------------------------- #
#  2 · every colour the box paints comes from the document                     #
# --------------------------------------------------------------------------- #
def test_the_uml_fixture_paints_only_its_declared_palette(corpus_svg) -> None:
    """THE REGRESSION. `#999` (dividers) and `#222` (member text) were the only
    two colours in the whole corpus outside a fixture's own tokens."""
    leaked = _hexes(corpus_svg) - PALETTE
    assert not leaked, (
        f"the UML box painted {sorted(leaked)}, which the document never "
        f"declared; its palette is {sorted(PALETTE)}")


def test_compartment_dividers_take_the_boxs_own_stroke(corpus_svg) -> None:
    """A divider is chrome of the same rank as the box outline, so it is the
    same colour — not a second, browner grey the author never chose."""
    rule = DOC["defs"]["tokens"]["colors"]["rule"].lower()
    dividers = re.findall(r"<line[^>]*/>", corpus_svg)
    assert dividers, "the left panel must draw two compartment dividers"
    for line in dividers:
        assert rule in line.lower(), f"divider not in the rule colour: {line}"


def test_member_text_takes_the_documents_ink(corpus_svg) -> None:
    members = [t for t in re.findall(r"<text[^>]*>", corpus_svg)
               if "sha256" in corpus_svg[corpus_svg.index(t):corpus_svg.index(t) + 200]]
    assert members, "no member row found"
    body_rows = re.findall(r'<text[^>]*fill:(#[0-9a-fA-F]{3,6})[^>]*>[^<]*sha256',
                           corpus_svg)
    assert body_rows and all(c.lower() == INK for c in body_rows), (
        f"member text painted {body_rows}, the document's ink is {INK}")


def test_the_box_cascades_from_body_rather_than_a_generic_family(corpus_svg) -> None:
    """B0 / ADR-0006: `body` is the default every text surface cascades from,
    and the fixture's own comment says the UML renderer honours it. A generic
    `sans-serif` is also a face no font closure can pin (STANDARD E4), so the
    members measured by estimate while the page around them measured exactly.
    """
    declared = ", ".join(BODY["font_family"])
    families = set(re.findall(r"font-family:([^;\"]+)", corpus_svg))
    assert declared in families, (
        f"the UML box did not cascade from body ({declared}); it emitted {families}")
    bare_generics = {f for f in families
                     if f.strip() in ("sans-serif", "serif", "monospace")}
    assert not bare_generics, (
        f"the UML box emitted the unpinnable generic {bare_generics}")


def test_a_document_with_no_body_style_still_renders() -> None:
    """The cascade must degrade to the engine's sanctioned constant, never
    crash and never emit an empty family."""
    svg = _render([{
        "type": "uml.classifier_box", "id": "c", "box": [20, 20, 240, 120],
        "name": "Thing", "attributes": [{"name": "f", "type": "int"}],
    }])
    assert "Thing" in svg and "f: int" in svg
    assert "font-family:;" not in svg and 'font-family:"' not in svg


def test_the_whole_uml_zoo_respects_the_palette() -> None:
    """Not just the class box. Every UML routine carried its own literals, and
    a fix that reached only the one the corpus covers leaves the rest wrong.
    """
    tokens = {"colors": {"ground": "#fdfcfa", "ink": "#1c2733",
                         "rule": "#d8d2c8", "card": "#f4f1ec"},
              "text_styles": {"body": {"font_family": ["DejaVu Serif", "serif"],
                                       "size": 11, "color": "ink"}}}
    zoo = [
        {"type": "uml.classifier_box", "id": "a", "box": [10, 10, 160, 90],
         "name": "C", "attributes": [{"name": "f", "type": "int"}],
         "fill": "card", "stroke": "rule"},
        {"type": "uml.lifeline", "id": "b", "box": [180, 10, 100, 120],
         "name": "L", "fill": "card", "stroke": "rule"},
        {"type": "uml.component_box", "id": "c", "box": [10, 120, 160, 70],
         "name": "Cmp", "fill": "card", "stroke": "rule",
         "provided_interfaces": ["IFoo"]},
        {"type": "uml.state_box", "id": "d", "box": [180, 140, 120, 60],
         "name": "S", "entry": "open", "fill": "card", "stroke": "rule"},
        {"type": "uml.activation_bar", "id": "e", "box": [300, 20, 10, 80],
         "fill": "card", "stroke": "rule"},
    ]
    leaked = _hexes(_render(zoo, tokens=tokens)) - {
        v.lower() for v in tokens["colors"].values()} - {"#fff", "#ffffff"}
    assert not leaked, f"the UML zoo painted undeclared colours: {sorted(leaked)}"


def test_an_out_of_profile_type_still_paints_its_loud_placeholder() -> None:
    """The palette rule governs CONTENT, not error markers.

    An unknown object type draws a dashed `?type` placeholder in the engine's
    own greys, deliberately outside any document palette — it is the renderer
    saying "I could not draw this", and making it blend in would hide it. The
    distinction matters because the fix above must not be over-applied.
    """
    svg = _render([{"type": "uml.not_a_real_type", "id": "x",
                    "box": [10, 10, 120, 40], "name": "n"}])
    assert "?uml.not_a_real_type" in svg
    assert "#f3f3f3" in svg and "3 3" in svg, "the placeholder lost its markings"


# --------------------------------------------------------------------------- #
#  3 · the compartment structure the fixture exists to pin is unchanged        #
# --------------------------------------------------------------------------- #
def test_a_class_with_no_members_draws_no_divider(corpus_svg) -> None:
    """The fixture's right panel. Fixing notation must not start emitting
    dividers for an empty class."""
    assert corpus_svg.count("<line") == 2, (
        "expected exactly the left panel's two dividers")


def test_the_stereotype_and_name_still_head_the_box(corpus_svg) -> None:
    assert "&lt;&lt;value object&gt;&gt;" in corpus_svg
    assert ">FontHandle<" in corpus_svg and ">FontQuery<" in corpus_svg
