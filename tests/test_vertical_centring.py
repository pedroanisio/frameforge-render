"""A line seated on the box centre must declare the baseline that seats it.

THE DEFECT
----------
`render_text` centres a lone line *optically*. Instead of the fixed 0.82em
line-box ratio it emits the BOX CENTRE as ``y`` and asks the consumer to seat
the line on the font's own ascent/descent midpoint::

    dom_baseline = None
    if centered and len(lines) == 1 and h > 0:
        base, dom_baseline = y + h / 2, "central"

The ``y`` and the attribute are ONE decision. The box centre is not a baseline;
it is only a correct ``y`` under ``dominant-baseline: central``. Emit it without
the attribute and every consumer reads it as the ALPHABETIC baseline and lifts
the whole line by the central offset — ``(ascender + descender) / 2``, which is
0.346em for DejaVu Serif.

Two of the five emit branches did exactly that. Both are the justified ones:

  * ``justify and not single_span_line`` — plain justified prose;
  * ``justify and spans and not single_span_line and not clipped`` — a
    justified line carrying inline runs.

Both called the painter with no ``baseline=`` argument at all, so the pair was
broken in silence. The three non-justified branches passed it, which is why the
defect is invisible until two panels of the same copy are set side by side —
the ragged one is seated correctly and the justified one is not.

WHAT IT LOOKED LIKE
-------------------
On ``tests/fixtures/text-measure-pair.fg.yaml``: the 23.4px title resolves to
``align: justify`` (it inherits from the document's body style), so it took the
plain-justified branch. ``y=48`` — the centre of its ``[40, 32, 820, 32]`` box —
was read as the alphabetic baseline, lifting the line 8.1 units. Its ascenders
climbed above the top of their own box, and because a single 23.4px line at
``line_height: 1.45`` has a 33.93-unit line box that does NOT fit a 32-unit box,
`render_text` wraps the element in a containment clip-path — which then shaved
the ascenders flat. Rasterised at 8x, ink began at exactly y=32.0: the clip
edge, cutting 1.875 units off the tops of "O", "l", "t" and "g".

The clip-path is not the bug. It is a correct containment response to a line box
that exceeds its box, and once the line is seated where the renderer intended it
to be, the ink is comfortably inside it. The bug is that the geometry was
computed for one baseline model and emitted under another.

WHAT THESE TESTS PIN
--------------------
1. The pairing invariant, per branch and corpus-wide: an emitted ``y`` at the
   box centre implies ``dominant-baseline="central"``.
2. Alignment must not move the vertical seat — the justified panel and the
   ragged panel of the same copy sit on the same line.
3. The measured consequence: a centred line's real glyph ink, computed from the
   pinned font's own glyph bounding boxes, stays inside its own clip-path.
4. The other two backends: TikZ seats the node on ``mid`` rather than ``base``,
   and HTML (which subclasses the SVG painter) inherits the attribute.
"""
from __future__ import annotations

import re
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))
import corpus_render as _corpus

from frameforge_render.application.normalize import normalize_doc
from frameforge_render.application.renderer import Renderer
from frameforge_render.infrastructure.painters.html import HtmlPainter
from frameforge_render.infrastructure.painters.svg import SvgPainter
from frameforge_render.infrastructure.painters.tikz import TikzPainter

FIXTURES = HERE / "tests" / "fixtures"
MEASURE_PAIR = FIXTURES / "text-measure-pair.fg.yaml"

#: The face every probe document sets, so measurement comes from the corpus's
#: pinned closure and never from a host font.
FACE = "DejaVu Serif, serif"

#: One box, one line, deliberately taller than the line box so the vertical
#: seat is a real decision rather than a degenerate one.
BOX = (20.0, 20.0, 360.0, 60.0)


# --------------------------------------------------------------------------- #
# probe documents                                                             #
# --------------------------------------------------------------------------- #
def _probe_doc(objects: list[dict]) -> dict:
    return normalize_doc({
        "dsl": "FrameForge", "version": "2.2.0", "profile": "diagram",
        "title": "vertical-centring probe",
        "pages": [{
            "mode": "page", "id": "probe",
            "canvas": {"size": [400, 40 + 100 * len(objects)], "units": "px"},
            "layers": [{"id": "main", "z": 0, "objects": objects}],
        }],
    })


def _text_obj(oid: str, align: str, top: float, *, spans: bool = False) -> dict:
    obj = {
        "type": "text", "id": oid,
        "box": [BOX[0], top, BOX[2], BOX[3]],
        "style": {"align": align, "size": 20, "line_height": 1.45,
                  "font_family": ["DejaVu Serif", "serif"]},
    }
    if spans:
        # A trailing run of pure whitespace makes the laid line differ from the
        # flattened span text, so `single_span_line` is False and the object
        # takes the span-aware branch rather than the single-run one.
        obj["spans"] = [{"text": "Hello "},
                        {"text": "world", "style": {"weight": 700}},
                        {"text": " "}]
    else:
        obj["text"] = "Hello world"
    return obj


def _render(doc: dict) -> str:
    renderer = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return "".join(renderer.render_page(doc["pages"][0]))


def _text_tags(svg: str) -> list[str]:
    return re.findall(r"<text[^>]*>", svg)


def _attr(tag: str, name: str) -> str | None:
    m = re.search(rf'\b{name}="([^"]*)"', tag)
    return m.group(1) if m else None


#: (label, align, spans) — every combination that can put a lone line in a box.
#: The two `justify` rows are the defect; the rest are the control that proves
#: the renderer already knew the right answer everywhere else.
SEATINGS = [
    ("left", "left", False),
    ("center", "center", False),
    ("right", "right", False),
    ("justify", "justify", False),
    ("left+spans", "left", True),
    ("justify+spans", "justify", True),
]


@pytest.mark.parametrize("label,align,spans", SEATINGS, ids=[s[0] for s in SEATINGS])
def test_a_lone_line_on_the_box_centre_declares_the_central_baseline(
        label: str, align: str, spans: bool) -> None:
    """The pairing invariant, one emit branch at a time.

    `y` at the box centre is meaningless without `dominant-baseline: central` —
    it is not a baseline, it is a box coordinate. Whichever branch places the
    line, both halves of the decision must reach the output.
    """
    svg = _render(_probe_doc([_text_obj("probe", align, BOX[1], spans=spans)]))
    tags = _text_tags(svg)
    assert len(tags) == 1, f"{label}: expected one <text>, got {len(tags)}"
    tag = tags[0]

    centre = BOX[1] + BOX[3] / 2
    assert float(_attr(tag, "y")) == pytest.approx(centre), (
        f"{label}: this test only means anything while the renderer seats a lone "
        f"line on the box centre; it emitted y={_attr(tag, 'y')}, centre={centre}")
    assert _attr(tag, "dominant-baseline") == "central", (
        f"{label}: y={centre} is the BOX CENTRE, emitted with no "
        f"dominant-baseline. Every consumer will read it as the alphabetic "
        f"baseline and lift the line by the central offset (0.346em for "
        f"DejaVu Serif). Pass `baseline=dom_baseline` on this branch's painter "
        f"call.")


def test_alignment_does_not_move_the_vertical_seat() -> None:
    """Same copy, same box, two alignments: one line, not two.

    This is the shape the reported defect actually had — a justified panel and a
    ragged panel of identical copy at identical measure, where only one of them
    was seated correctly. `align` is a HORIZONTAL decision; it may not reach the
    vertical seat at all.
    """
    doc = _probe_doc([_text_obj("ragged", "left", 20.0),
                      _text_obj("justified", "justify", 120.0)])
    ragged, justified = _text_tags(_render(doc))

    assert _attr(ragged, "dominant-baseline") == _attr(justified, "dominant-baseline"), (
        "the ragged line and the justified line declare different baseline "
        "models for the same box, so they sit on different lines: "
        f"ragged={_attr(ragged, 'dominant-baseline')!r} "
        f"justified={_attr(justified, 'dominant-baseline')!r}")
    # Same offset within their own boxes.
    assert float(_attr(ragged, "y")) - 20.0 == pytest.approx(
        float(_attr(justified, "y")) - 120.0)


def test_an_explicit_middle_valign_is_seated_the_same_way_when_justified() -> None:
    """`vertical_align: middle` reaches the same `base = y + h/2` by a different
    route (the explicit branch rather than the lone-line default). It must carry
    the attribute too — the seat does not know which branch chose it."""
    obj = _text_obj("mid", "justify", BOX[1])
    obj["style"]["vertical_align"] = "middle"
    tag = _text_tags(_render(_probe_doc([obj])))[0]
    assert float(_attr(tag, "y")) == pytest.approx(BOX[1] + BOX[3] / 2)
    assert _attr(tag, "dominant-baseline") == "central"


# --------------------------------------------------------------------------- #
# the inverse invariant: the fix must not over-reach                          #
# --------------------------------------------------------------------------- #
#: Copy long enough to wrap at the probe measure, so the object is a PARAGRAPH.
WRAPPING = ("The shaper sets every line but the last to the full column width, "
            "absorbing the slack in the word spaces, so both edges stand square "
            "against the margin, which takes rather more than one line to say.")


@pytest.mark.parametrize("spans", [False, True], ids=["prose", "spans"])
def test_a_wrapped_justified_paragraph_is_not_given_the_central_baseline(
        spans: bool) -> None:
    """`central` centres ONE line in its box. Applied to the first baseline of a
    multi-line block it would push the whole paragraph down by the central
    offset, which is a second defect in the opposite direction.

    Forwarding `baseline` on the justified branches is therefore not
    unconditional: `base` is only the box centre while the paragraph is a single
    line, and the span branch re-lays its own paragraph, so it re-checks the
    line count rather than trusting the caller's.
    """
    obj = {"type": "text", "id": "para", "box": [20, 20, 200, 200],
           "style": {"align": "justify", "size": 12, "line_height": 1.45,
                     "font_family": ["DejaVu Serif", "serif"]}}
    if spans:
        obj["spans"] = [{"text": WRAPPING[:40]},
                        {"text": WRAPPING[40:60], "style": {"weight": 700}},
                        {"text": WRAPPING[60:] + " "}]
    else:
        obj["text"] = WRAPPING

    svg = _render(_probe_doc([obj]))
    tags = _text_tags(svg)
    assert svg.count("<tspan") > 1 or len(tags) > 1, (
        "this test only means anything while the copy actually wraps")
    for tag in tags:
        assert _attr(tag, "dominant-baseline") is None, (
            "a wrapped paragraph was seated as if it were a lone centred line; "
            f"its whole block will sit low: {tag}")


# --------------------------------------------------------------------------- #
# corpus-wide: the invariant at the painter seam                              #
# --------------------------------------------------------------------------- #
@contextmanager
def _recording_seats():
    """Record every (object box, base_y, baseline) the builder hands a painter.

    Reading the emitted SVG cannot do this: a `<text>` does not carry the box it
    was placed in, and not every object has an authored `id` to correlate
    through. The painter seam has both, so the invariant is checked where the
    decision is actually made — which also means it holds for backends whose
    output is not SVG at all.
    """
    seats: list[tuple] = []
    current: dict = {}
    render_text = Renderer.render_text
    text_block, text_runs = SvgPainter.text_block, SvgPainter.text_runs

    def _render_text(self, x, y, w, h, content, st, spans=None, oid=None):
        outer = current.get("box")
        current["box"] = (oid, (x, y, w, h))
        try:
            return render_text(self, x, y, w, h, content, st, spans=spans, oid=oid)
        finally:
            current["box"] = outer

    def _seat(base_y, baseline):
        if current.get("box") is not None:          # skip flow-mode/table callers
            oid, box = current["box"]
            seats.append((oid, box, base_y, baseline))

    def _text_block(self, base_y, *args, **kwargs):
        _seat(base_y, kwargs.get("baseline"))
        return text_block(self, base_y, *args, **kwargs)

    def _text_runs(self, base_y, *args, **kwargs):
        _seat(base_y, kwargs.get("baseline"))
        return text_runs(self, base_y, *args, **kwargs)

    Renderer.render_text = _render_text
    SvgPainter.text_block, SvgPainter.text_runs = _text_block, _text_runs
    try:
        yield seats
    finally:
        Renderer.render_text = render_text
        SvgPainter.text_block, SvgPainter.text_runs = text_block, text_runs


@pytest.mark.parametrize("fixture", sorted(FIXTURES.glob("*.fg.yaml")),
                         ids=lambda p: p.name)
def test_the_pairing_invariant_holds_across_the_whole_corpus(fixture: Path) -> None:
    """No object in the gated corpus may be seated on its box centre silently.

    The unit probes above pin the branches this fix touches. This one pins the
    RULE, so a sixth emit branch added later cannot reintroduce the defect in a
    case nobody thought to parametrize.
    """
    with _recording_seats() as seats:
        _corpus.render_pages(fixture)

    broken = [(oid, box, base_y) for oid, box, base_y, baseline in seats
              if box[3] > 0
              and base_y == pytest.approx(box[1] + box[3] / 2)
              and baseline is None]
    assert broken == [], (
        f"{fixture.name}: seated on the box centre with no baseline declared — "
        f"each of these lines will render ~0.35em high: {broken}")


# --------------------------------------------------------------------------- #
# the measured consequence: real glyph ink against the real clip-path          #
# --------------------------------------------------------------------------- #
def _face_path() -> Path:
    return _corpus.metrics_provider()(FACE, False).handle.path


def _font():
    ttlib = pytest.importorskip("fontTools.ttLib",
                                reason="glyph bounding boxes need fontTools")
    return ttlib.TTFont(_face_path())


def _ink_top_em(font, text: str) -> float:
    """How far the tallest glyph in `text` reaches above the alphabetic baseline,
    in em — the font's OWN outline extent, not the ascender metric (which for
    DejaVu Serif overstates Latin ink by 0.16em and would make this test lie)."""
    upem = font["head"].unitsPerEm
    cmap, glyf = font.getBestCmap(), font["glyf"]
    tops = [glyf[cmap[ord(ch)]].yMax for ch in set(text)
            if ord(ch) in cmap and glyf[cmap[ord(ch)]].numberOfContours != 0]
    assert tops, f"no measurable glyph in {text!r}"
    return max(tops) / upem


def _central_offset_em(font) -> float:
    """The distance `dominant-baseline: central` moves the alphabetic baseline
    DOWN from the alignment point: halfway between ascender and descender."""
    hhea, upem = font["hhea"], font["head"].unitsPerEm
    return (hhea.ascender + hhea.descender) / 2 / upem


def _clip_rects(svg: str) -> dict[str, tuple[float, float, float, float]]:
    return {cid: (float(x), float(y), float(w), float(h)) for cid, x, y, w, h in
            re.findall(r'<clipPath id="([^"]+)"><rect x="([-\d.]+)" y="([-\d.]+)" '
                       r'width="([-\d.]+)" height="([-\d.]+)"/></clipPath>', svg)}


#: (object id, its single line) — the three objects the reported defect showed,
#: read off the fixture rather than retyped, so a rescale cannot leave this
#: asserting a stale string.
_PAIR_DOC = yaml.safe_load(MEASURE_PAIR.read_text(encoding="utf-8"))
_PAIR_OBJECTS = {o["id"]: o for lay in _PAIR_DOC["pages"][0]["layers"]
                 for o in lay["objects"] if o.get("type") == "text"}
SHAVED = ["title", "label_a", "label_b", "metric_a", "metric_b"]


@pytest.mark.parametrize("oid", SHAVED)
def test_a_centred_line_is_not_shaved_by_its_own_containment_clip(oid: str) -> None:
    """The reported failure, measured in font units.

    Each of these objects is a single line whose LINE BOX (size x line_height)
    exceeds its authoring box, so `render_text` correctly wraps it in a
    containment clip-path at exactly the box. Seated as the renderer intends —
    on the central baseline — the glyph ink clears the clip's top edge. Seated
    on the alphabetic baseline it does not, and the consumer cuts the ascenders
    off flat.
    """
    svg = "".join(_corpus.render_pages(MEASURE_PAIR))
    group = re.search(rf'<g id="{oid}"[^>]*>(.*?)(?=<g id=|</g></svg>)', svg)
    assert group, f"{oid} is not in the rendered page"
    fragment = group.group(1)

    clip = re.search(r'clip-path="url\(#([^)]+)\)"', fragment)
    assert clip, (f"{oid} is expected to carry a containment clip-path — its "
                  f"line box exceeds its box. Without one this test proves "
                  f"nothing, so the fixture, not the assertion, has moved.")
    _, clip_top, _, _ = _clip_rects(svg)[clip.group(1)]

    tag = _text_tags(fragment)[0]
    y, size = float(_attr(tag, "y")), float(re.search(r"font-size:([\d.]+)px", tag).group(1))
    line = re.search(r"<tspan[^>]*>([^<]*)</tspan>", fragment).group(1)

    font = _font()
    baseline = y + (_central_offset_em(font) * size
                    if _attr(tag, "dominant-baseline") == "central" else 0.0)
    ink_top = baseline - _ink_top_em(font, line) * size

    assert ink_top >= clip_top, (
        f"{oid}: glyph ink starts at y={ink_top:.3f}, above its own clip-path "
        f"top edge y={clip_top} — the consumer shaves {clip_top - ink_top:.3f} "
        f"units off the tops of {line!r}.")


# --------------------------------------------------------------------------- #
# the other two backends                                                      #
# --------------------------------------------------------------------------- #
def _painter_renderer(doc: dict, factory):
    return Renderer(doc, str(HERE), painter_factory=factory,
                    metrics_provider=_corpus.metrics_provider())


def test_tikz_seats_a_justified_lone_line_on_its_mid_anchor() -> None:
    """TikZ has no `dominant-baseline`; its answer to the same request is to
    anchor the node on `mid` instead of `base`. That translation only happens
    when the builder tells it the line is centred — so a dropped `baseline`
    mis-seats TikZ output exactly as it mis-seats SVG."""
    doc = _probe_doc([_text_obj("justified", "justify", BOX[1])])
    out = "".join(_painter_renderer(doc, lambda *a, **k: TikzPainter(*a, **k))
                  .render_page(doc["pages"][0]))
    assert "anchor=mid west" in out, (
        "the justified lone line reached TikZ with no centring request, so it "
        f"was anchored on its baseline instead of its middle:\n{out}")


def test_html_inherits_the_central_baseline_from_the_svg_painter() -> None:
    """`HtmlPainter` subclasses `SvgPainter` for typography, so the attribute is
    inherited rather than reimplemented. That inheritance is only worth anything
    while the builder passes the argument in the first place."""
    doc = _probe_doc([_text_obj("justified", "justify", BOX[1])])
    out = "".join(_painter_renderer(doc, lambda *a, **k: HtmlPainter(*a, **k))
                  .render_page(doc["pages"][0]))
    assert 'dominant-baseline="central"' in out, (
        f"HTML lost the centred seat that SVG carries:\n{out}")
