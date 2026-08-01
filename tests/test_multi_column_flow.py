"""Multi-column flow — `FlowRegion.columns` and everything gated behind it (inc 12).

THE GAP
-------
`FlowRegion` declares `columns`, `column_gap`, `column_rule`, `column_fill` and
`id`, and the paginator laid one column regardless. The engine was honest about
it in exactly one place — `break_policy` mapped `break_before: column` to a page
break and warned `column_break_fallback`, "this engine lays a single column
(FlowRegion.columns is not implemented), so there is no column boundary to break"
— which is the right way to be wrong, and is now obsolete.

It also propped up a documented exemption in STANDARD.md B7: flow fixtures pair
across adjacent PAGES rather than side-by-side panels, "because
`flow_layout.content_box` resolves the prose column from `regions[0]` only, so a
`mode: flow` page has exactly one column and *cannot* hold two panels side by
side". A two-column flow page can.

THE MODEL
---------
A column is not a page. `newpage()` did two things at once — end the current
strip of content, and end the leaf — and columns need those separated:

* **advance the column**: the cursor returns to `top` and moves right by
  `column width + gap`. Nothing is flushed, no furniture is painted, no footnote
  foot is closed, because the reader is still on the same leaf.
* **advance the page**: only when the LAST column is full.

Everything that was per-page stays per-page. Footnotes are the sharp case: a
note called in column one belongs to the foot of the *page*, under both columns,
and its reservation shrinks `bottom` for every column on that leaf — not just
the one that called it.

ON `column_fill: balance`
-------------------------
Not implemented, and it says so (`column_fill_unsupported`). Balancing means
laying the story twice to find the height that divides evenly, which is a real
feature and not a side effect of this one. A silent fallback to `auto` here
would be precisely the defect this whole pass exists to remove, so the fallback
is loud.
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

BODY = {"font_family": ["DejaVu Serif", "serif"], "size": 11,
        "color": "#1c2733", "line_height": 1.45}

COPY = ("The column is the unit of the page that the reader actually crosses. "
        "A measure too wide tires the eye at the turn, and the classical answer "
        "is not smaller type but a second column. ")


def _doc(story: list[dict], region: dict | None = None,
         *, size=(600, 400)) -> dict:
    master: dict = {"margin": [60, 90, 120, 45]}
    if region is not None:
        master = {"regions": [region]}
    return {"dsl": "FrameForge", "version": "2.2.0", "lang": "en",
            "defs": {"tokens": {"text_styles": {"body": BODY}},
                     "masters": {"m": master}},
            "pages": [{"mode": "flow", "id": "f", "master": "m",
                       "canvas": {"size": list(size), "units": "px"},
                       "story": story}]}


def _render(story, region=None, **kw) -> tuple[list[str], Renderer]:
    doc = normalize_doc(_doc(story, region, **kw))
    r = Renderer(doc, str(HERE), metrics_provider=_corpus.metrics_provider())
    return [p for page in doc["pages"] for p in r.render_page(page)], r


def _xs(svg: str) -> list[float]:
    return [float(v) for v in re.findall(r'<(?:text|tspan) x="([-\d.]+)"', svg)]


def _kinds(r: Renderer) -> list[str]:
    return [w.get("kind") for w in (r.diagnostics.get("warnings") or [])]


#: A region 470 wide at x=45, tall enough that two columns fit on one page.
REGION = {"id": "prose", "box": [45, 60, 470, 220]}
PROSE = [{"type": "paragraph", "style": "body", "text": COPY * 6}]


# --------------------------------------------------------------------------- #
#  columns — the second column exists and is used                              #
# --------------------------------------------------------------------------- #
def test_two_columns_put_text_at_two_x_origins() -> None:
    pages, _ = _render(PROSE, {**REGION, "columns": 2})
    origins = sorted(set(_xs(pages[0])))
    assert len(origins) >= 2, f"all text at one origin: {origins}"


def test_the_second_column_starts_right_of_the_first() -> None:
    """470 wide, 2 columns, default gap 0 → each column 235; the second starts
    at 45 + 235 = 280."""
    pages, _ = _render(PROSE, {**REGION, "columns": 2, "column_gap": 0})
    origins = sorted(set(_xs(pages[0])))
    assert origins[0] == 45.0
    assert 280.0 in origins, f"no run at the second column origin: {origins}"


def test_a_column_gap_narrows_the_columns_and_moves_the_second() -> None:
    """470 wide, 2 columns, gap 30 → each column 220; the second at 45+220+30."""
    pages, _ = _render(PROSE, {**REGION, "columns": 2, "column_gap": 30})
    origins = sorted(set(_xs(pages[0])))
    assert 295.0 in origins, f"second column not at 295: {origins}"


def test_the_measure_narrows_to_the_column_not_the_region() -> None:
    """The whole point. If the measure stayed at the region width, the copy
    would run straight through the gap and over the second column."""
    pages, renderer = _render(PROSE, {**REGION, "columns": 2, "column_gap": 30})
    st = renderer.text_style("body")
    runs = [m.group(1) for m in re.finditer(r">([^<>]*)</(?:text|tspan)>", pages[0])]
    widest = max(renderer.measure(r, st["size"], st.get("avg") or 0.52, st)
                 for r in runs if r.strip())
    assert widest <= 220.5, f"a line is {widest:.1f} wide in a 220 column"


def test_one_column_is_byte_identical_to_no_columns() -> None:
    """Regression: `columns: 1` and an absent `columns` are the same document."""
    one, _ = _render(PROSE, {**REGION, "columns": 1})
    none, _ = _render(PROSE, REGION)
    assert one == none


def test_two_columns_do_not_change_how_much_copy_a_leaf_holds() -> None:
    """Columns narrow the MEASURE; they do not create capacity.

    Halving the width halves the words per line and doubles the lines, while
    the leaf gains a second column of the same height — so the same copy fills
    about the same number of leaves. This is the honest claim, and it is worth
    pinning: an implementation that reset `bottom` per column, or reused the
    region height for each one, would show up here as a leaf count that
    suddenly halved.
    """
    single, _ = _render(PROSE, REGION)
    double, _ = _render(PROSE, {**REGION, "columns": 2})
    assert abs(len(double) - len(single)) <= 1, (
        f"{len(single)} leaves at one column, {len(double)} at two")


def test_both_columns_are_filled_before_the_leaf_turns() -> None:
    """The capacity claim that IS true: a leaf is not turned while a column on
    it is still empty."""
    pages, _ = _render(PROSE, {**REGION, "columns": 2, "column_gap": 0})
    assert len(pages) > 1, "the copy did not paginate; the test proves nothing"
    origins = sorted(set(_xs(pages[0])))
    assert 45.0 in origins and 280.0 in origins


def test_the_first_column_fills_before_the_second_starts() -> None:
    """`column_fill: auto` is sequential. If the second column began before the
    first was full, the copy would read across rather than down."""
    pages, _ = _render(PROSE, {**REGION, "columns": 2, "column_gap": 0})
    ys_by_x: dict[float, list[float]] = {}
    for m in re.finditer(r'<(?:text|tspan) x="([-\d.]+)" y="([-\d.]+)"', pages[0]):
        ys_by_x.setdefault(float(m.group(1)), []).append(float(m.group(2)))
    assert 280.0 in ys_by_x and 45.0 in ys_by_x
    # the first column reaches the foot before the second column starts at the top
    assert max(ys_by_x[45.0]) > min(ys_by_x[280.0])


# --------------------------------------------------------------------------- #
#  column_rule                                                                 #
# --------------------------------------------------------------------------- #
def test_a_column_rule_is_drawn_between_the_columns() -> None:
    with_rule, _ = _render(PROSE, {**REGION, "columns": 2, "column_gap": 30,
                                   "column_rule": {"color": "#8c2f1f",
                                                   "width": 0.5}})
    without, _ = _render(PROSE, {**REGION, "columns": 2, "column_gap": 30})
    assert with_rule[0] != without[0]
    assert "#8c2f1f" in with_rule[0]


def test_the_rule_sits_in_the_middle_of_the_gap() -> None:
    """Columns 220 wide with a 30 gap: the gap runs 265..295, centre 280."""
    pages, _ = _render(PROSE, {**REGION, "columns": 2, "column_gap": 30,
                               "column_rule": {"color": "#8c2f1f", "width": 0.5}})
    xs = {float(m.group(1)) for m in re.finditer(r'<line x1="([-\d.]+)"', pages[0])}
    assert 280.0 in xs, f"no rule at the gap centre: {sorted(xs)}"


def test_no_rule_is_drawn_for_a_single_column() -> None:
    """There is no boundary to rule."""
    pages, _ = _render(PROSE, {**REGION, "columns": 1,
                               "column_rule": {"color": "#8c2f1f", "width": 0.5}})
    assert "#8c2f1f" not in pages[0]


# --------------------------------------------------------------------------- #
#  break_before: column                                                        #
# --------------------------------------------------------------------------- #
def test_a_column_break_moves_to_the_next_column_not_the_next_page() -> None:
    """`break_policy` used to map `column` onto a page break and warn that the
    engine had no columns. It has them now."""
    pages, renderer = _render(
        [{"type": "paragraph", "style": "body", "text": COPY},
         {"type": "heading", "level": 2, "style": "body", "text": "Forced across",
          "break_before": "column"},
         {"type": "paragraph", "style": "body", "text": COPY}],
        {**REGION, "columns": 2, "column_gap": 0})
    assert len(pages) == 1, "the column break turned the leaf"
    assert "column_break_fallback" not in _kinds(renderer)
    assert 280.0 in _xs(pages[0]), "nothing was set in the second column"


def test_a_column_break_without_columns_still_falls_back_and_says_so() -> None:
    """Regression: the honest fallback survives for a single-column region."""
    _, renderer = _render(
        [{"type": "paragraph", "style": "body", "text": COPY},
         {"type": "heading", "level": 2, "style": "body", "text": "Forced",
          "break_before": "column"}],
        REGION)
    assert "column_break_fallback" in _kinds(renderer)


def test_a_column_break_in_the_last_column_turns_the_page() -> None:
    """There is no third column to move into, so the only place left is a new
    leaf — and it must not emit a blank one on the way."""
    pages, _ = _render(
        [{"type": "paragraph", "style": "body", "text": COPY},
         {"type": "heading", "level": 2, "style": "body", "text": "One",
          "break_before": "column"},
         {"type": "paragraph", "style": "body", "text": COPY},
         {"type": "heading", "level": 2, "style": "body", "text": "Two",
          "break_before": "column"},
         {"type": "paragraph", "style": "body", "text": COPY}],
        {**REGION, "columns": 2, "column_gap": 0})
    assert len(pages) == 2
    assert all("<text" in p or "<tspan" in p for p in pages), "a blank page"


# --------------------------------------------------------------------------- #
#  Everything per-page stays per-page                                          #
# --------------------------------------------------------------------------- #
def test_a_footnote_called_in_the_first_column_sets_once_at_the_page_foot() -> None:
    """A note belongs to the LEAF, not the column. Two columns must not produce
    two feet, and the note must not repeat when the cursor changes column."""
    pages, _ = _render(
        [{"type": "paragraph", "style": "body",
          "spans": [{"text": COPY},
                    {"kind": "footnote",
                     "content": [{"type": "paragraph", "style": "body",
                                  "text": "Set once, under both columns."}]}]},
         {"type": "paragraph", "style": "body", "text": COPY * 4}],
        {**REGION, "columns": 2, "column_gap": 0})
    assert "".join(pages).count("Set once, under both columns.") == 1


def test_the_region_id_reaches_the_output() -> None:
    """`FlowRegion.id` — "Region id (referenced by another region's `next`)".
    Declared by four documents in the corpus and emitted by nothing."""
    pages, _ = _render(PROSE, {**REGION, "columns": 2})
    assert 'data-region="prose"' in pages[0]


# --------------------------------------------------------------------------- #
#  Reported rather than guessed                                                #
# --------------------------------------------------------------------------- #
def test_column_fill_balance_is_reported_as_unsupported() -> None:
    """Balancing needs a second layout pass to find the dividing height. Falling
    back to `auto` in silence is the defect this pass exists to remove."""
    _, renderer = _render(PROSE, {**REGION, "columns": 2,
                                  "column_fill": "balance"})
    assert "column_fill_unsupported" in _kinds(renderer)


def test_column_fill_auto_is_not_reported() -> None:
    _, renderer = _render(PROSE, {**REGION, "columns": 2, "column_fill": "auto"})
    assert "column_fill_unsupported" not in _kinds(renderer)


def test_a_nonsense_column_count_is_reported_and_ignored() -> None:
    pages, renderer = _render(PROSE, {**REGION, "columns": 0})
    assert "invalid_column_count" in _kinds(renderer)
    single, _ = _render(PROSE, REGION)
    assert pages == single


def test_columns_wider_than_the_region_are_reported() -> None:
    """Nine columns in a 470-unit region leaves ~52 units each, below any
    readable measure. The engine lays what it was asked for and says so."""
    _, renderer = _render(PROSE, {**REGION, "columns": 9, "column_gap": 20})
    assert "column_measure_too_narrow" in _kinds(renderer)


def test_columns_are_deterministic() -> None:
    a, _ = _render(PROSE, {**REGION, "columns": 2, "column_gap": 30})
    b, _ = _render(PROSE, {**REGION, "columns": 2, "column_gap": 30})
    assert a == b
