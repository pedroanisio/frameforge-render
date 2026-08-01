"""The flow paginator measures through frameforge-fonts — every surface, not one.

THE GAP
-------
`Renderer.wrap_words` / `Renderer.measure` delegate to `TextFitter`, which
consults the injected metrics provider — HarfBuzz over the closure's exact
SHA-256-pinned bytes — and falls back to a per-character estimate only when no
provider is present. That is the contract `tooling/corpus_render.py` relies on
and the one STANDARD.md §E4 states: *the RENDER is what is counted*.

`_render_flow_pages` did not use it. It carried three private wrappers that
count CHARACTERS at a flat 0.52 em and never look at the provider:

| site | surface it wraps |
|---|---|
| `wrap(text, size)` | headings, list items, code lines, captions, table captions, footnote bodies — everything `emit()` paints |
| `_wrap_cell(value, w)` | every flow-table cell |
| `emit_linked` | any paragraph containing a `link` run |

Only `emit_para` — the justified/Knuth–Plass path — measured for real. So a
document rendered against a pinned closure had its paragraphs shaped and
everything else guessed, and the two disagreed inside a single page. A closure
that pins bytes cannot deliver determinism through a code path that never asks
it anything.

`emit_toc` called `self.measure` but passed `avg=0.52` and **no style**, and
`TextFitter._fm` returns ``None`` without a style — so the provider-aware call
took the estimate branch anyway. A measurement API that silently degrades when
you omit an optional argument is the same defect wearing a better signature.

HOW THIS IS TESTED
------------------
Comparing "shaped output" against "estimated output" is a weak probe: for most
copy the two rules happen to break in the same places, so the test passes
whether or not the provider was consulted. The primary assertion here is
therefore direct — a spy face records every string the closure is asked to
measure, and each surface must appear in that log. `WIDE`/`NARROW` keep a
differential control alongside it, on copy chosen (by search) to break
differently under the two rules.

THE SECOND DEFECT, FOUND ON THE WAY
-----------------------------------
`emit()` wrapped to the FULL column width and then painted at `x + indent` with
width `usable - indent`. Every indented surface — list items above all — was
measured against a column wider than the one it was drawn into, so its last
word could sit past the right margin. Wrapping to the measure it is actually
painted into is not a separate feature; it is what "measure" means.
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

# DejaVu Serif / DejaVu Sans Mono are pinned in tests/fonts/corpus.fp.
BODY = {"font_family": ["DejaVu Serif", "serif"], "size": 12,
        "color": "#1c2733", "line_height": 1.4}
MONO = {"font_family": ["DejaVu Sans Mono", "monospace"], "size": 10,
        "color": "#5a6672", "line_height": 1.4}

#: Copy whose shaped and estimated line breaks DIFFER at a 340-unit measure.
#: Found by search over the i/l/m/w-heavy vocabulary where a flat per-character
#: average is furthest from the real advances; the last word falls to its own
#: line under the estimate and fits under the closure.
SPLITS = ("limn milliwatt millimetre milliwatt typographic wimpled imbrications "
          "wimbling wimpled typographic minimise quantification imbrications "
          "typographic liliaceous minimise quantification quantification illiquid")

COPY = ("Willimantic mill illumination minimises wimpled little liliaceous "
        "illiquid millimetre williwaw imbrications, while immiscible "
        "millwrights limn wimbling limitless illimitable wilderness. ")

#: A word that appears in no other surface, so finding it in the measure log
#: proves THAT surface was measured.
TRACER = "Willimantic"


class _SpyFace:
    """Wraps a closure face and records every string it is asked to measure."""

    def __init__(self, inner, log: list[str]) -> None:
        self._inner, self._log = inner, log

    def width(self, text, size):
        self._log.append(str(text))
        return self._inner.width(text, size)

    def __getattr__(self, name):
        return getattr(self._inner, name)


def _spy_provider() -> tuple:
    """(provider, measured) — `measured` collects every measured string."""
    inner = _corpus.metrics_provider()
    measured: list[str] = []

    def provider(family, bold):
        face = inner(family, bold)
        return None if face is None else _SpyFace(face, measured)

    return provider, measured


def _doc(story: list[dict], styles: dict | None = None) -> dict:
    return {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
            "defs": {"tokens": {"text_styles": {"body": BODY, "code": MONO,
                                                **(styles or {})}},
                     "masters": {"m": {"margin": [40, 40, 40, 40]}}},
            "pages": [{"mode": "flow", "id": "f", "master": "m",
                       "canvas": {"size": [420, 620], "units": "px"},
                       "story": story}]}


def _render(story: list[dict], *, provider) -> str:
    doc = normalize_doc(_doc(story))
    renderer = Renderer(doc, str(HERE), metrics_provider=provider)
    return "".join(p for page in doc["pages"] for p in renderer.render_page(page))


def _measured(story: list[dict]) -> list[str]:
    provider, log = _spy_provider()
    _render(story, provider=provider)
    return log


def _renderer(story: list[dict]) -> tuple[str, Renderer]:
    doc = normalize_doc(_doc(story))
    r = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return "".join(p for page in doc["pages"] for p in r.render_page(page)), r


def _runs(svg: str) -> list[str]:
    """The text of every painted run, in emission order."""
    return [m.group(1) for m in re.finditer(r">([^<>]*)</(?:text|tspan)>", svg)]


def _saw(log: list[str], tracer: str = TRACER) -> bool:
    return any(tracer in entry for entry in log)


# --------------------------------------------------------------------------- #
#  Every wrapping surface asks the closure                                     #
# --------------------------------------------------------------------------- #
def test_a_list_item_is_measured_by_the_closure() -> None:
    """A list is painted by `emit()`, which used the private character wrap and
    never touched the provider."""
    assert _saw(_measured([{"type": "list", "style": "body", "items": [COPY]}]))


def test_a_heading_is_measured_by_the_closure() -> None:
    assert _saw(_measured([{"type": "heading", "level": 2, "style": "body",
                            "text": COPY}]))


def test_a_table_cell_is_measured_by_the_closure() -> None:
    assert _saw(_measured([{"type": "table", "style": "body",
                            "columns": [170, 170], "header": ["measure", "copy"],
                            "rows": [["one", COPY]]}]))


def test_a_linked_paragraph_is_measured_by_the_closure() -> None:
    assert _saw(_measured([{"type": "paragraph", "style": "body",
                            "spans": [{"text": COPY},
                                      {"kind": "link",
                                       "href": "https://example.invalid",
                                       "text": "the illimitable wilderness"}]}]))


def test_a_toc_entry_and_its_leader_are_measured_by_the_closure() -> None:
    """`emit_toc` called the provider-aware `measure` but passed no style, and
    `TextFitter._fm` returns None without one — so it took the estimate branch
    while looking like it did not."""
    log = _measured([{"type": "toc", "title": "Contents", "leader": "."},
                     {"type": "heading", "level": 1, "style": "body",
                      "text": f"{TRACER} illumination"}])
    assert _saw(log)
    assert any(entry.strip() == "." for entry in log), "the leader unit was estimated"


def test_a_footnote_body_is_measured_by_the_closure() -> None:
    assert _saw(_measured([{"type": "paragraph", "style": "body",
                            "spans": [{"text": "As shown "},
                                      {"kind": "footnote",
                                       "content": [{"type": "paragraph",
                                                    "style": "body",
                                                    "text": COPY}]}]}]))


def test_a_code_listing_is_measured_by_the_closure() -> None:
    assert _saw(_measured([{"type": "code", "source": COPY.strip()}]))


# --------------------------------------------------------------------------- #
#  Differential control — the two rules really do disagree on this copy        #
# --------------------------------------------------------------------------- #
def test_shaped_and_estimated_list_breaks_differ() -> None:
    story = [{"type": "list", "style": "body", "items": [SPLITS]}]
    shaped = _runs(_render(story, provider=_corpus.metrics_provider()))
    estimated = _runs(_render(story, provider=None))
    assert shaped != estimated


def test_shaped_and_estimated_table_cell_breaks_differ() -> None:
    story = [{"type": "table", "style": "body", "columns": [348],
              "rows": [[SPLITS]]}]
    shaped = _runs(_render(story, provider=_corpus.metrics_provider()))
    estimated = _runs(_render(story, provider=None))
    assert shaped != estimated


# --------------------------------------------------------------------------- #
#  ONE wrapping rule — the flow's breaks equal the public fitter's             #
# --------------------------------------------------------------------------- #
def test_flow_line_breaks_equal_renderer_wrap_words() -> None:
    """The strongest form of the contract: the flow paginator must not have a
    wrapping rule of its own. Whatever `Renderer.wrap_words` says for the
    column, the painted lines are. A `list` is used rather than a heading
    because its style is `text_style(...)` verbatim, with no size heuristic
    between the document and the measure."""
    story = [{"type": "list", "style": "body", "indent": 0, "items": [SPLITS]}]
    svg, renderer = _renderer(story)
    painted = [r for r in _runs(svg) if r.strip()]
    st = renderer.text_style("body")
    expected = renderer.wrap_words(f"• {SPLITS}", 340.0, st["size"],
                                   st.get("avg") or 0.52, st)
    assert painted == expected


def test_table_cell_line_breaks_equal_renderer_wrap_words() -> None:
    story = [{"type": "table", "style": "body", "columns": [340],
              "rows": [[SPLITS]]}]
    svg, renderer = _renderer(story)
    painted = [r for r in _runs(svg) if r.strip()]
    st = renderer.text_style("body")
    # cell measure = column width - 2 * cell_padding (documented fallback 4)
    expected = renderer.wrap_words(SPLITS, 340.0 - 8, st["size"],
                                   st.get("avg") or 0.52, st)
    assert painted == expected


# --------------------------------------------------------------------------- #
#  The indent defect — measured against the column it is painted into          #
# --------------------------------------------------------------------------- #
def test_an_indented_item_wraps_to_the_indented_measure() -> None:
    """`emit()` wrapped to the full column and painted at `x + indent`, so an
    indented run could reach past the right margin by exactly `indent`."""
    story = [{"type": "list", "style": "body", "indent": 60, "items": [COPY]}]
    svg, renderer = _renderer(story)
    painted = [r for r in _runs(svg) if r.strip()]
    st = renderer.text_style("body")
    longest = max(renderer.measure(ln, st["size"], st.get("avg") or 0.52, st)
                  for ln in painted)
    assert longest <= 340.0 - 60 + 0.5, (
        f"a line is {longest:.2f} wide in a {340 - 60}-wide indented measure")


def test_a_deep_indent_narrows_the_measure_and_adds_lines() -> None:
    """Differential control for the clause above: if the indent were still
    ignored, both indents would produce the same number of lines."""
    shallow = _runs(_render([{"type": "list", "style": "body", "indent": 8,
                              "items": [COPY]}],
                            provider=_corpus.metrics_provider()))
    deep = _runs(_render([{"type": "list", "style": "body", "indent": 140,
                           "items": [COPY]}],
                         provider=_corpus.metrics_provider()))
    assert len(deep) > len(shallow)


# --------------------------------------------------------------------------- #
#  Regressions                                                                 #
# --------------------------------------------------------------------------- #
def test_the_estimate_path_still_works_without_a_provider() -> None:
    """No provider is a supported mode (the SDK's portable default), not an
    error. It must still wrap, and to the same measure."""
    svg = _render([{"type": "list", "style": "body", "items": [COPY]}],
                  provider=None)
    assert len([r for r in _runs(svg) if r.strip()]) > 1


def test_a_monospace_surface_uses_its_own_face_not_the_body_face() -> None:
    """The closure pins the serif and the mono face separately. Wrapping the
    code face against the serif's advances is the same class of error as not
    measuring at all."""
    provider, log = _spy_provider()
    _render([{"type": "code", "source": COPY.strip()}], provider=provider)
    _, renderer = _renderer([{"type": "code", "source": COPY.strip()}])
    st = renderer.text_style("code")
    assert "Mono" in str(st.get("family")), "the code style is not the mono face"
    assert _saw(log)


def test_rendering_is_deterministic_under_the_closure() -> None:
    story = [{"type": "list", "style": "body", "items": [COPY]},
             {"type": "table", "style": "body", "columns": [170, 170],
              "header": ["a", "b"], "rows": [["one", COPY]]}]
    assert (_render(story, provider=_corpus.metrics_provider())
            == _render(story, provider=_corpus.metrics_provider()))


# --------------------------------------------------------------------------- #
#  The footnote foot — reserve exactly what is painted                         #
# --------------------------------------------------------------------------- #
def _note(text: str) -> dict:
    return {"type": "paragraph", "style": "body",
            "spans": [{"text": "As shown "},
                      {"kind": "footnote",
                       "content": [{"type": "paragraph", "style": "body",
                                    "text": text}]}]}


def test_a_long_note_body_is_wrapped_not_set_as_one_run() -> None:
    """`paint_notes` emitted `f"{mark} {text}"` as a single `text_tag` at the
    column width and reserved one line for it, so a two-line note ran off the
    page edge and the prose above overprinted what was left."""
    svg, renderer = _renderer([_note(COPY)])
    st = renderer.text_style("caption")
    foot = [r for r in _runs(svg) if r.strip().startswith("1 ")]
    assert foot, "no note body was painted"
    widest = max(renderer.measure(r, 9.0, st.get("avg") or 0.52,
                                  {**st, "size": 9.0}) for r in _runs(svg)
                 if r.strip().startswith("1 ") or "millwrights" in r)
    assert widest <= 340.5, f"a note line is {widest:.2f} wide in a 340 column"


def test_a_long_note_reserves_more_foot_than_a_short_one() -> None:
    """The reservation is what keeps the prose off the notes. If it stayed flat
    at one line, a long note would not push the text block up at all."""
    short = _runs(_render([_note("Ibid.")], provider=_corpus.metrics_provider()))
    long_ = _runs(_render([_note(COPY)], provider=_corpus.metrics_provider()))
    assert len(long_) > len(short)


def test_a_one_line_note_is_still_one_run() -> None:
    """Regression: the common case must not gain a line."""
    svg = _render([_note("Ibid., page 40.")],
                  provider=_corpus.metrics_provider())
    assert len([r for r in _runs(svg) if r.strip().startswith("1 ")]) == 1
