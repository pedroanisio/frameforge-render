"""`CodeFlow` detail the paginator declared and ignored (increment 7).

THE GAP
-------
The whole of the code branch was five lines:

    text = fl.get("code") or fl.get("source") or text_of(fl)
    mono = styled("code", {...})
    for ln in str(text).splitlines() or [""]:
        emit(ln, mono, gap_after=1)

so three of `CodeFlow`'s four content fields did nothing:

* ``style`` — "Listing style: a tokens key or an inline Style". The listing
  always took the reserved `code` style, and a document could not set one
  listing differently from another.
* ``line_numbers`` — "Render line numbers". Never read.
* ``language`` — "Language tag for syntax highlighting". Never read.

ON ``language``, PLAINLY
------------------------
This engine ships no lexer and this change does not add one, so `language` does
not colourise anything. What it does is reach the artifact: the listing group
carries `data-language`, so a consumer that DOES highlight — the viewer, a
downstream HTML pass — has the tag the author declared instead of having to
guess. That is the honest scope. Claiming highlighting here would be worse than
the silence it replaces, and dropping the tag on the floor is what we are
fixing.

ON THE NUMBER GUTTER
--------------------
Line numbers cost horizontal space, so the code measure narrows by the gutter —
the same rule the indent fix established for `emit()`. A gutter that did not
narrow the measure would push long lines past the right margin, which is the
defect this repository has now found three times.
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

BODY = {"font_family": ["DejaVu Serif", "serif"], "size": 12,
        "color": "#1c2733", "line_height": 1.4}
CODE = {"font_family": ["DejaVu Sans Mono", "monospace"], "size": 10,
        "color": "#5a6672", "line_height": 1.4}
LOUD = {"font_family": ["DejaVu Sans Mono", "monospace"], "size": 10,
        "color": "#8c2f1f", "line_height": 1.4}

SOURCE = "def measure(text, size):\n    return face.width(text, size)\n"


def _flow(story: list[dict], styles: dict | None = None) -> tuple[list[str], Renderer]:
    doc = normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "lang": "en",
        "defs": {"tokens": {"text_styles": {"body": BODY, "code": CODE,
                                            **(styles or {})}},
                 "masters": {"m": {"margin": [40, 40, 40, 40]}}},
        "pages": [{"mode": "flow", "id": "f", "master": "m",
                   "canvas": {"size": [420, 560], "units": "px"},
                   "story": story}]})
    renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return [p for page in doc["pages"] for p in renderer.render_page(page)], renderer


def _runs(svg: str) -> list[str]:
    return [m.group(1) for m in re.finditer(r">([^<>]*)</(?:text|tspan)>", svg)]


def _xs(svg: str) -> list[float]:
    return [float(v) for v in re.findall(r'<(?:text|tspan) x="([-\d.]+)"', svg)]


# --------------------------------------------------------------------------- #
#  CodeFlow.style                                                              #
# --------------------------------------------------------------------------- #
def test_a_listing_style_overrides_the_reserved_code_style() -> None:
    styled, _ = _flow([{"type": "code", "source": SOURCE, "style": "loud"}],
                      styles={"loud": LOUD})
    plain, _ = _flow([{"type": "code", "source": SOURCE}], styles={"loud": LOUD})
    assert styled[0] != plain[0], "the listing style changed nothing"
    assert "#8c2f1f" in styled[0]


def test_a_listing_style_accepts_an_inline_style() -> None:
    pages, _ = _flow([{"type": "code", "source": SOURCE,
                       "style": {"color": "#8c2f1f"}}])
    assert "#8c2f1f" in pages[0]


def test_two_listings_can_differ() -> None:
    """The reason the field exists: one listing emphasised against another."""
    pages, _ = _flow([{"type": "code", "source": "a = 1", "style": "loud"},
                      {"type": "code", "source": "b = 2"}],
                     styles={"loud": LOUD})
    assert "#8c2f1f" in pages[0] and "#5a6672" in pages[0]


def test_a_listing_without_a_style_keeps_the_reserved_code_style() -> None:
    """Regression: the ADR-0006 cascade is unchanged for style-silent code."""
    pages, _ = _flow([{"type": "code", "source": SOURCE}])
    assert "#5a6672" in pages[0]


# --------------------------------------------------------------------------- #
#  CodeFlow.line_numbers                                                       #
# --------------------------------------------------------------------------- #
def test_line_numbers_are_rendered() -> None:
    pages, _ = _flow([{"type": "code", "source": SOURCE, "line_numbers": True}])
    runs = _runs(pages[0])
    assert "1" in runs and "2" in runs


def test_line_numbers_count_every_line_including_blank_ones() -> None:
    """A blank line is a line. Numbering only the non-empty ones would make the
    gutter disagree with the file it came from, which is the one thing a line
    number must never do."""
    pages, _ = _flow([{"type": "code", "line_numbers": True,
                       "source": "one\n\nthree"}])
    runs = _runs(pages[0])
    assert "3" in runs


def test_line_numbers_indent_the_code() -> None:
    numbered, _ = _flow([{"type": "code", "source": SOURCE, "line_numbers": True}])
    plain, _ = _flow([{"type": "code", "source": SOURCE}])
    assert max(_xs(numbered[0])) > max(_xs(plain[0])), \
        "the code did not move right of a gutter"


def test_the_gutter_narrows_the_code_measure() -> None:
    """A gutter that did not narrow the measure would push long lines past the
    right margin — the defect already fixed for indented list items."""
    long_line = "x = " + " + ".join(f"term_{i}" for i in range(40))
    pages, renderer = _flow([{"type": "code", "source": long_line,
                             "line_numbers": True}])
    st = renderer.text_style("code")
    xs = _xs(pages[0])
    gutter_x, code_x = min(xs), max(xs)
    # Without this the clause below is vacuously true at gutter width 0.
    assert code_x > gutter_x, "there is no gutter; the measure test proves nothing"
    widest = max(renderer.measure(r, st["size"], st.get("avg") or 0.52, st)
                 for r in _runs(pages[0]) if r.strip() and not r.strip().isdigit())
    assert code_x + widest <= gutter_x + 340.0 + 0.5, (
        "a code line reaches past the column")


def test_line_numbers_are_flush_right_in_their_gutter() -> None:
    """Ten lines and above: `9` and `10` must align on their right edge, or the
    gutter is a left-aligned column of numbers pretending to be one."""
    pages, _ = _flow([{"type": "code", "line_numbers": True,
                       "source": "\n".join(f"line {i}" for i in range(1, 13))}])
    assert 'text-anchor="end"' in pages[0]


def test_a_listing_without_line_numbers_is_unchanged() -> None:
    """Regression: the feature must not touch listings that do not use it."""
    a, _ = _flow([{"type": "code", "source": SOURCE}])
    b, _ = _flow([{"type": "code", "source": SOURCE, "line_numbers": False}])
    assert a == b


# --------------------------------------------------------------------------- #
#  CodeFlow.language                                                           #
# --------------------------------------------------------------------------- #
def test_the_language_tag_reaches_the_output() -> None:
    """No lexer ships with this engine, so the tag does not colourise. It must
    still reach the artifact, where a highlighting consumer can use it."""
    pages, _ = _flow([{"type": "code", "source": SOURCE, "language": "python"}])
    assert 'data-language="python"' in pages[0]


def test_a_listing_without_a_language_emits_no_attribute() -> None:
    pages, _ = _flow([{"type": "code", "source": SOURCE}])
    assert "data-language" not in pages[0]


def test_the_language_tag_is_escaped() -> None:
    pages, _ = _flow([{"type": "code", "source": SOURCE,
                       "language": 'x"><script>'}])
    assert "<script>" not in pages[0]


# --------------------------------------------------------------------------- #
#  Regressions                                                                 #
# --------------------------------------------------------------------------- #
def test_a_plain_listing_still_renders_its_source() -> None:
    pages, _ = _flow([{"type": "code", "source": SOURCE}])
    runs = " ".join(_runs(pages[0]))
    assert "def measure(text, size):" in runs


def test_the_legacy_code_key_still_works() -> None:
    """`fl.get("code")` predates `source` and is still accepted."""
    pages, _ = _flow([{"type": "code", "code": "a = 1"}])
    assert "a = 1" in " ".join(_runs(pages[0]))


def test_a_listing_is_deterministic() -> None:
    a, _ = _flow([{"type": "code", "source": SOURCE, "line_numbers": True,
                   "language": "python"}])
    b, _ = _flow([{"type": "code", "source": SOURCE, "line_numbers": True,
                   "language": "python"}])
    assert a == b
