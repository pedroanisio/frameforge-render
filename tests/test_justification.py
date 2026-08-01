"""Justification must open WORD SPACES, and only as far as they can give.

Three defects, written as tests before the fix (TDD):

1. The painter emitted ``textLength=... lengthAdjust="spacing"``. SVG's
   ``spacing`` mode distributes slack across EVERY glyph gap, so the slack
   letterspaces the words. Letterspacing lowercase text is a defect in any
   typographic tradition — Johnston tracks capitals, never minuscules — and it
   is what made the corpus's justified panel look loose and gappy while the
   ragged panel beside it looked correct.

2. ``_linebreak`` ran at ``tolerance=3.0``, admitting a line stretched to three
   times its own declared stretchability. Knuth's threshold is 1.0: a line may
   not be pulled further than its spaces can give. At 3.0 the model cannot tell
   a well-set line from a badly loose one, so it picked a first line needing
   +28.41px of stretch when a break needing +3.58px was legal and measured.

3. Interword elasticity was two bare literals in the middle of a function.
   They are a real typographic convention (TeX's fontdimen3/fontdimen4), so
   they stay — but named, documented, and pinned by a test, not anonymous.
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

from frameforge_render.domain.services import flow_layout as fl

# Derived from the fixture, never hardcoded: the fixture was rescaled once
# already, and a test that pins geometry by literal fails for the wrong reason.
_FIXTURE = HERE / "tests/fixtures/text-measure-pair.fg.yaml"
_DOC = yaml.safe_load(_FIXTURE.read_text(encoding="utf-8"))
SIZE = float(_DOC["defs"]["tokens"]["text_styles"]["body"]["size"])
COLUMN = float(next(o["box"][2] for lay in _DOC["pages"][0]["layers"]
                    for o in lay["objects"] if o.get("id") == "copy_a"))
COPY = ("The shaper sets every line but the last to the full column width, "
        "absorbing the slack in the word spaces, so both edges stand square "
        "against the margin.")


@pytest.fixture(scope="module")
def measure():
    metrics = _corpus.metrics_provider()("DejaVu Serif, serif", False)
    return lambda s, size=SIZE: metrics.width(s, size)


def _paragraph(measure, width=COLUMN):
    return fl.layout_paragraph(COPY, size=SIZE, avg=0.52, lh=1.45, width=width,
                               measure=lambda s, z, a: measure(s, z),
                               align="justify")


# --------------------------------------------------------------------------- #
#  1 · slack goes into word gaps, never between letters                        #
# --------------------------------------------------------------------------- #
def test_no_justified_line_is_letterspaced() -> None:
    """`lengthAdjust="spacing"` stretches every glyph gap, not the word gaps."""
    svg = "".join(_corpus.render_pages(_FIXTURE))
    assert 'lengthAdjust="spacing"' not in svg, (
        "justification is letterspacing: SVG `spacing` mode spreads slack across "
        "every glyph advance, not just the word spaces")


def test_justified_line_declares_word_spacing() -> None:
    """The replacement mechanism: slack divided over the line's word gaps."""
    svg = "".join(_corpus.render_pages(_FIXTURE))
    assert "word-spacing:" in svg, (
        "a justified line must carry the per-gap slack as word-spacing")


def test_word_spacing_equals_slack_divided_by_gaps(measure) -> None:
    """The arithmetic is checkable: gap = (column - natural) / word gaps."""
    svg = "".join(_corpus.render_pages(_FIXTURE))
    block = next((b for b in re.findall(r"<text [^>]*>.*?</text>", svg)
                  if "The shaper sets every line" in b and "word-spacing:" in b), None)
    assert block, "no justified paragraph found in the render"
    for tspan in re.finditer(
            r'<tspan[^>]*?style="word-spacing:([\d.-]+)px"[^>]*>([^<]*)</tspan>',
            block):
        declared, text = float(tspan.group(1)), tspan.group(2)
        gaps = text.count(" ")
        assert gaps, f"a line with no word gap cannot be justified: {text!r}"
        expected = (COLUMN - measure(text)) / gaps
        assert declared == pytest.approx(expected, abs=0.01), (
            f"{text!r}: declared {declared}, slack/gaps is {expected}")


# --------------------------------------------------------------------------- #
#  2 · no line is stretched past what its spaces can give                      #
# --------------------------------------------------------------------------- #
def test_every_justified_line_stays_within_its_stretchability(measure) -> None:
    """Knuth's adjustment ratio |r| <= 1 for every justified line."""
    offenders = []
    for line in _paragraph(measure).lines:
        if not line.justify:
            continue                       # the last line is ragged by design
        natural = measure(line.text)
        stretchability = line.text.count(" ") * measure(" ") * fl.SPACE_STRETCH_RATIO
        ratio = (line.width - natural) / stretchability if stretchability else 0.0
        if ratio > 1.0:
            offenders.append(f"{line.text!r}: r={ratio:.2f} "
                             f"(needs {line.width - natural:.2f}px, "
                             f"spaces give {stretchability:.2f}px)")
    assert not offenders, "\n".join(offenders)


def test_the_break_uses_the_column_it_was_given(measure) -> None:
    """A first line 28px short of a column that measured a legal tighter break
    is the exact symptom the tolerance change fixes."""
    first = _paragraph(measure).lines[0]
    natural = measure(first.text)
    assert natural / COLUMN >= 0.93, (
        f"first line fills only {natural / COLUMN:.0%} of the column "
        f"({natural:.2f} of {COLUMN}) — a tighter legal break was available")


def test_tolerance_is_knuths_threshold() -> None:
    """Pinned: a line may not be pulled past its declared stretchability."""
    assert fl.JUSTIFY_TOLERANCE == 1.0


# --------------------------------------------------------------------------- #
#  3 · the elasticity constants are named and pinned                           #
# --------------------------------------------------------------------------- #
def test_space_elasticity_is_named_and_derived_from_the_measured_space() -> None:
    """TeX's fontdimen3/4 convention, applied to the MEASURED space advance.

    The ratios are a convention and may be argued with; what must not happen
    again is their living as bare literals inside a function body.
    """
    assert fl.SPACE_STRETCH_RATIO == pytest.approx(0.6)
    assert fl.SPACE_SHRINK_RATIO == pytest.approx(0.35)
    assert fl.SPACE_SHRINK_RATIO < fl.SPACE_STRETCH_RATIO, (
        "a space compresses less willingly than it opens")


def test_elasticity_scales_with_the_font_not_a_constant(measure) -> None:
    """A wider space must yield a wider stretch: the model reads the font."""
    serif = _corpus.metrics_provider()("DejaVu Serif, serif", False)
    mono = _corpus.metrics_provider()("DejaVu Sans Mono, monospace", False)
    assert mono.width(" ", SIZE) != serif.width(" ", SIZE), (
        "fixture assumption: the two faces have different space advances")
    serif_items = fl._build_items("a b", lambda s: serif.width(s, SIZE),
                                  serif.width(" ", SIZE))
    mono_items = fl._build_items("a b", lambda s: mono.width(s, SIZE),
                                 mono.width(" ", SIZE))
    serif_glue = next(i for i in serif_items if i[0] == "glue")
    mono_glue = next(i for i in mono_items if i[0] == "glue")
    assert serif_glue[2] != mono_glue[2], "stretch is not reading the font"


# --------------------------------------------------------------------------- #
#  regression · the two panels must still differ, and both must be sane        #
# --------------------------------------------------------------------------- #
def test_justified_and_ragged_remain_distinguishable() -> None:
    """The fixture's whole point: same copy, same measure, different align.

    Fixing the letterspacing must not accidentally make justify a no-op.
    """
    svg = "".join(_corpus.render_pages(_FIXTURE))
    blocks = [b for b in re.findall(r"<text [^>]*>.*?</text>", svg)
              if "The shaper sets every line" in b]
    assert len(blocks) == 2, "expected the justified and ragged panels"
    assert blocks[0] != blocks[1], "justify collapsed into ragged"
    assert "word-spacing:" in blocks[0], "the justified panel lost its justification"
    assert "word-spacing:" not in blocks[1], "the ragged panel must not be justified"
