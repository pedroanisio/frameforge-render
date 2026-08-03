"""Hyphenation follows the document's language, not the renderer's hard-coded one.

THE GAP
-------
``flow_layout._hyphenator`` built ONE hyphenator, ``pyphen.Pyphen(lang="en_US")``,
and every justified paragraph in every document was broken with it. Liang's
patterns are *language* patterns (F. M. Liang, *Word Hy-phen-a-tion by Com-pu-ter*,
1983): applying English patterns to Portuguese yields breaks that are simply
wrong — a 32-axis pt-BR essay came out with ``dom-inante`` and
``Vocab-ulário``, where Portuguese breaks ``do-mi-nan-te`` and ``Vo-ca-bu-lá-rio``.

Nothing detected it. The line fits, the column is justified, the page is full,
and every geometric gate passes — the defect lives entirely in the letters. The
model has always carried ``lang`` (document, section, and paragraph); only the
hyphenator ignored it.

These tests pin: the tag reaches the hyphenator, an unknown tag degrades instead
of raising, and a Portuguese paragraph is never broken at an English-only point.
"""
from __future__ import annotations

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from frameforge_render.domain.services import flow_layout  # noqa: E402

pyphen = pytest.importorskip("pyphen", reason="hyphenation is optional")

#: the word the defect was found on, and what each language does with it
WORD = "dominante"


def _points(lang):
    hyph = flow_layout._hyphenator(lang)
    assert hyph is not None, f"no hyphenator for {lang}"
    return set(hyph.positions(WORD))


def test_the_language_tag_reaches_the_hyphenator():
    """en_US and pt_BR do not break `dominante` in the same places. If the tag
    were ignored, these two sets would be identical — which is exactly what the
    bug looked like."""
    assert _points("en_US") != _points("pt_BR")


def test_portuguese_does_not_break_dominante_after_dom():
    """`dom-inante` is the English pattern's answer, and it is wrong in
    Portuguese: the break belongs after a vowel (do-mi-nan-te)."""
    assert 3 not in _points("pt_BR"), "pt_BR must not offer the `dom-` break"
    assert 3 in _points("en_US"), "guard: en_US is what produced `dom-inante`"


def test_a_bcp47_tag_with_a_hyphen_resolves():
    """Documents carry BCP-47 (`pt-BR`); pyphen wants `pt_BR`. The lookup
    normalises rather than silently falling back to English."""
    assert _points("pt-BR") == _points("pt_BR")


def test_an_unknown_tag_degrades_to_the_language_then_to_default():
    """An unknown region must not raise mid-render, and must not lose the
    language: `pt-XX` still hyphenates as Portuguese."""
    assert flow_layout._hyphenator("pt-XX") is not None
    assert _points("pt-XX") == _points("pt")
    assert flow_layout._hyphenator("zz-ZZ") is not None      # falls back, never None


def test_a_justified_portuguese_paragraph_is_not_broken_at_an_english_point():
    """End to end through the layout: the same copy, the same column, two
    languages — and the Portuguese setting never ends a line with `dom-`."""
    text = ("A proposta separa o dominante dos secundários porque quase todo "
            "livro mistura modos de discurso ao mesmo tempo.")

    def measure(s, size, avg):
        return len(s) * size * 0.5          # deterministic: no font needed

    def ends(lang):
        para = flow_layout.layout_paragraph(
            text, size=10, avg=0.5, lh=1.4, width=78.0, measure=measure,
            align="justify", lang=lang)
        return [line.text for line in para.lines]

    pt_lines = ends("pt-BR")
    assert any(line.endswith("-") for line in pt_lines), (
        "the column is narrow enough that hyphenation must have happened; "
        "otherwise this test proves nothing")
    assert not any(line.endswith("dom-") for line in pt_lines), pt_lines


def test_the_cache_is_keyed_by_language():
    """One hyphenator per tag, built once — a document is not slower for being
    multilingual, and two languages cannot share one pattern set."""
    flow_layout._HYPH_CACHE.clear()
    flow_layout._hyphenator("pt-BR")
    flow_layout._hyphenator("en_US")
    assert {"pt_BR", "en_US"} <= set(flow_layout._HYPH_CACHE)
    assert flow_layout._hyphenator("pt-BR") is flow_layout._HYPH_CACHE["pt_BR"]
