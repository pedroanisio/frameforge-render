"""`defs.tokens.fonts` — named faces the style resolver never looked up (inc 10).

THE GAP
-------
`Tokens.fonts` is "Named fonts (family string or FontDef; src+hash = pinned)",
and `FontDef` carries `family` ("as resolved by fontconfig") and `fallback`
("Fallback family names, in preference order"). `TextStyleResolver` resolved
`font_family` through `FONT_MAP` — the three CSS role words — and nothing else.

So a document that did the thing the schema invites:

    defs.tokens.fonts.display = {family: "DejaVu Sans", fallback: ["sans-serif"]}
    defs.tokens.text_styles.h1.font_family = "display"

got the literal string `display` treated as a family name. The resolver then
appended `sans-serif` (its portability rule), producing `font-family:display,
sans-serif` — a face that exists nowhere, silently falling through to the
viewer's default sans. Under a pinned closure it is worse than silent: `display`
matches nothing in the closure, so strict mode raises and the object is skipped.

The whole point of a font token is one place to change a face. Reading it
nowhere meant every style repeated the family, and the indirection the schema
offers was decoration.

WHY THE FALLBACK LIST MATTERS SEPARATELY
----------------------------------------
`FontDef.fallback` is the token's own portability stack. Dropping it and letting
the resolver append its default `sans-serif` would substitute the engine's
opinion for the author's — a serif token would acquire a sans fallback, which is
the wrong kind of wrong: invisible, plausible, and only visible on a machine
that lacks the primary face.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import corpus_render as _corpus

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer

RECT = {"type": "rect", "box": [10, 10, 40, 20], "fill": "#8c2f1f"}


def _doc(fonts: dict | None, styles: dict) -> dict:
    tokens: dict = {"text_styles": styles}
    if fonts is not None:
        tokens["fonts"] = fonts
    return {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
            "defs": {"tokens": tokens},
            "pages": [{"mode": "page", "id": "p",
                       "canvas": {"size": [400, 200], "units": "px"},
                       "layers": [{"objects": [
                           RECT,
                           {"type": "text", "id": "t", "box": [10, 40, 380, 40],
                            "text": "Specimen", "style": "body"}]}]}]}


def _render(fonts, styles) -> tuple[str, Renderer]:
    document = normalize_doc(_doc(fonts, styles))
    renderer = Renderer(document, str(HERE),
                        metrics_provider=_corpus.metrics_provider())
    return ("".join(p for page in document["pages"]
                    for p in renderer.render_page(page)), renderer)


def _families(svg: str) -> list[str]:
    return re.findall(r"font-family:([^;\"]+)", svg)


BODY_SERIF = {"font_family": ["DejaVu Serif", "serif"], "size": 14,
              "color": "#1c2733", "line_height": 1.4}


# --------------------------------------------------------------------------- #
#  A token name resolves to its family                                         #
# --------------------------------------------------------------------------- #
def test_a_font_token_resolves_to_its_family() -> None:
    svg, _ = _render({"display": {"family": "DejaVu Sans",
                                  "fallback": ["sans-serif"]}},
                     {"body": {**BODY_SERIF, "font_family": "display"}})
    assert "DejaVu Sans" in " ".join(_families(svg))


def test_the_token_name_itself_never_reaches_the_output() -> None:
    """`display` is a token name, not a family. Emitting it produces a
    `font-family` that resolves nowhere and falls through to the viewer's
    default — plausible, invisible, and wrong."""
    svg, _ = _render({"display": {"family": "DejaVu Sans",
                                  "fallback": ["sans-serif"]}},
                     {"body": {**BODY_SERIF, "font_family": "display"}})
    assert "display" not in svg


def test_a_bare_string_token_resolves_too() -> None:
    """The schema allows `fonts: {name: "Family"}` as well as a FontDef."""
    svg, _ = _render({"display": "DejaVu Sans"},
                     {"body": {**BODY_SERIF, "font_family": "display"}})
    families = " ".join(_families(svg))
    assert "DejaVu Sans" in families and "display" not in families


def test_the_token_fallback_stack_is_used_verbatim() -> None:
    """`FontDef.fallback` is the token's OWN portability stack. Dropping it and
    letting the resolver append its default `sans-serif` would put the engine's
    opinion where the author's belongs."""
    svg, _ = _render({"text": {"family": "DejaVu Serif",
                               "fallback": ["DejaVu Sans", "serif"]}},
                     {"body": {**BODY_SERIF, "font_family": "text"}})
    family = _families(svg)[0]
    assert family.startswith("DejaVu Serif")
    assert "DejaVu Sans" in family
    assert family.rstrip().endswith("serif")


def test_a_token_without_a_fallback_still_terminates_in_a_generic() -> None:
    """The resolver's portability rule still applies — it just does not
    override a stack the token declared."""
    svg, _ = _render({"display": {"family": "DejaVu Sans"}},
                     {"body": {**BODY_SERIF, "font_family": "display"}})
    assert _families(svg)[0].rstrip().endswith(("serif", "monospace"))


def test_a_token_inside_a_list_resolves_in_place() -> None:
    """`font_family` may be a list; a token name is legal at any position."""
    svg, _ = _render({"display": {"family": "DejaVu Sans"}},
                     {"body": {**BODY_SERIF,
                               "font_family": ["display", "serif"]}})
    family = _families(svg)[0]
    assert "DejaVu Sans" in family and "display" not in family


def test_one_token_changes_every_style_that_names_it() -> None:
    """The whole point of the indirection: one place to change a face."""
    styles = {"body": {**BODY_SERIF, "font_family": "display"},
              "label": {**BODY_SERIF, "font_family": "display", "size": 12}}
    svg, _ = _render({"display": {"family": "DejaVu Sans"}}, styles)
    assert all("DejaVu Sans" in f for f in _families(svg))


# --------------------------------------------------------------------------- #
#  Regressions and reporting                                                   #
# --------------------------------------------------------------------------- #
def test_a_family_that_is_not_a_token_is_unchanged() -> None:
    """Regression: a document with no `fonts` token, or naming a real family
    directly, renders exactly as before."""
    with_tokens, _ = _render({"display": {"family": "DejaVu Sans"}},
                             {"body": BODY_SERIF})
    without, _ = _render(None, {"body": BODY_SERIF})
    assert with_tokens == without


def test_the_css_role_words_still_map(  ) -> None:
    """`FONT_MAP`'s three role words are not shadowed by the token lookup."""
    svg, _ = _render({"display": {"family": "DejaVu Sans"}},
                     {"body": {**BODY_SERIF, "font_family": "mono"}})
    assert "monospace" in " ".join(_families(svg))


def test_a_token_shadowing_a_role_word_wins_and_is_not_warned_about() -> None:
    """A token named `serif` makes `font_family: serif` mean the token.

    That is the right precedence — a document's own declaration outranks an
    engine default — and it is what real documents do: 7 of the 9 tier-2
    documents define a token called `serif`, `sans` or `mono`. An earlier cut of
    this change warned on the collision; it fired on the majority of CORRECT
    usage, which is how a real signal gets ignored. There is no ambiguity to
    report either: a document that defines `fonts.serif` and then writes
    `font_family: serif` can only mean the thing it just defined.
    """
    svg, renderer = _render({"serif": {"family": "DejaVu Sans"}},
                            {"body": {**BODY_SERIF, "font_family": "serif"}})
    assert "DejaVu Sans" in " ".join(_families(svg))
    assert not (renderer.diagnostics.get("warnings") or [])


def test_a_fallback_entry_is_not_re_expanded_as_a_token() -> None:
    """`fonts.serif` exists AND the token's own fallback ends in the generic
    `serif`. The fallback must stay the generic, or the stack would recurse into
    the token it came from."""
    svg, _ = _render({"serif": {"family": "DejaVu Sans", "fallback": ["serif"]}},
                     {"body": {**BODY_SERIF, "font_family": "serif"}})
    assert _families(svg)[0] == "DejaVu Sans, serif"


def test_a_font_token_is_deterministic() -> None:
    a, _ = _render({"display": {"family": "DejaVu Sans"}},
                   {"body": {**BODY_SERIF, "font_family": "display"}})
    b, _ = _render({"display": {"family": "DejaVu Sans"}},
                   {"body": {**BODY_SERIF, "font_family": "display"}})
    assert a == b
