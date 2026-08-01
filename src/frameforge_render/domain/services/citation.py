"""Citation formatting — the author–year rules behind `CiteInline` and
`BibliographyFlow`.

WHAT THIS IS, AND WHAT IT IS NOT
--------------------------------
This formats citations from CSL-JSON data. It is **not** a CSL processor. A real
one parses CSL style XML and locale files, and implements the disambiguation
rules that turn two Smiths in the same year into "Smith 2020a" and "Smith 2020b".
That is a large dependency and the wrong boundary for a render engine, so
`BibliographyFlow.csl` — which names a *style* — is reported by the caller
rather than honoured here.

Rendering a document's citations in a house format while claiming to have
applied its `csl` would look correct and be wrong, which is a worse failure than
the silence this replaces.

It lives in `domain/services` because it is string formatting over document
data: no SVG, no fonts, no geometry, and therefore exhaustively testable without
rendering anything.

THE CSL-JSON SUBSET READ
------------------------
``id``               the citation key
``author`` / ``editor``  ``[{family, given}]``; a ``literal`` name is taken whole
``issued``           ``{"date-parts": [[year, ...]]}``
``title``            the work's title
``container-title``  the journal/book it appeared in
``publisher``        for a book
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

__all__ = ["CITATION_MODES", "bibliography_entry", "format_citation",
           "index_entries", "sort_key"]

#: `CiteInline.mode`. `parenthetical` is the documented default.
CITATION_MODES = ("parenthetical", "textual", "author", "year", "note")


def _names(entry: Mapping[str, Any]) -> list[str]:
    """Family names of the entry's authors (else its editors), in order."""
    people = entry.get("author") or entry.get("editor") or []
    if not isinstance(people, Sequence) or isinstance(people, (str, bytes)):
        return []
    out = []
    for person in people:
        if not isinstance(person, Mapping):
            continue
        name = person.get("family") or person.get("literal") or person.get("name")
        if isinstance(name, str) and name.strip():
            out.append(name.strip())
    return out


def _year(entry: Mapping[str, Any]) -> str:
    issued = entry.get("issued")
    if isinstance(issued, Mapping):
        parts = issued.get("date-parts")
        if isinstance(parts, Sequence) and parts and isinstance(parts[0], Sequence):
            first = parts[0][0] if parts[0] else None
            if isinstance(first, (int, str)):
                return str(first)
        literal = issued.get("literal") or issued.get("raw")
        if isinstance(literal, str) and literal.strip():
            return literal.strip()
    return ""


def author_label(entry: Mapping[str, Any]) -> str:
    """The author part of an author–year citation.

    One name stands alone; two are joined with `&`; three or more take `et al.`,
    which is the near-universal author–year convention and the one thing here a
    real CSL style would most often override.
    """
    names = _names(entry)
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} & {names[1]}"
    return f"{names[0]} et al."


def _one(entry: Mapping[str, Any], mode: str, *, locator: str = "",
         suppress_author: bool = False) -> str:
    """The inner text of one key's citation, without the enclosing brackets."""
    author = "" if suppress_author else author_label(entry)
    year = _year(entry)
    if mode == "author":
        return author
    if mode == "year":
        return year
    body = " ".join(part for part in (author, year) if part)
    if locator:
        body = f"{body}, {locator}" if body else locator
    return body


def format_citation(spec: Mapping[str, Any], entries: Mapping[str, Mapping],
                    *, on_missing=None, on_bad_mode=None) -> str:
    """The text a `cite` span renders.

    `entries` maps citation key -> CSL-JSON entry. `on_missing(key)` and
    `on_bad_mode(mode)` are the caller's diagnostics channel.

    An unresolved key renders as the KEY ITSELF, never as nothing: the same rule
    `_resolve_reference` follows, because a citation that vanishes leaves a hole
    in a sentence and the reader cannot tell one was ever there.
    """
    keys = spec.get("key")
    if isinstance(keys, str):
        keys = [keys]
    elif not isinstance(keys, Sequence) or isinstance(keys, (str, bytes)):
        keys = []
    keys = [str(k) for k in keys if isinstance(k, (str, int))]
    if not keys:
        return ""

    mode = spec.get("mode") or "parenthetical"
    if mode not in CITATION_MODES:
        if on_bad_mode is not None:
            on_bad_mode(mode)
        mode = "parenthetical"

    locator = spec.get("locator")
    locator = locator.strip() if isinstance(locator, str) else ""
    prefix = spec.get("prefix")
    prefix = prefix.strip() if isinstance(prefix, str) else ""
    suppress = bool(spec.get("suppress_author"))

    parts = []
    for key in keys:
        entry = entries.get(key)
        if entry is None:
            if on_missing is not None:
                on_missing(key)
            parts.append(key)
            continue
        parts.append(_one(entry, mode, locator=locator, suppress_author=suppress))
    body = "; ".join(part for part in parts if part)
    if prefix:
        body = f"{prefix} {body}".strip()

    if mode in ("author", "year"):
        return body
    if mode == "textual":
        # "Knuth & Plass (1981)" — the author is running text and only the year
        # is bracketed, which is what `textual` means.
        if len(keys) == 1 and not suppress and not prefix:
            entry = entries.get(keys[0])
            if entry is not None:
                author = author_label(entry)
                inner = _one(entry, "year", locator=locator)
                if locator:
                    inner = f"{inner}, {locator}" if inner else locator
                return f"{author} ({inner})" if author else f"({inner})"
        return f"({body})"
    if mode == "note":
        # A note-style citation is set as running text inside the note the
        # author placed it in; the brackets belong to the note, not to this run.
        return body
    return f"({body})"


def index_entries(entries) -> dict[str, Mapping[str, Any]]:
    """CSL-JSON list (or id->entry mapping) to `{id: entry}`."""
    out: dict[str, Mapping[str, Any]] = {}
    if isinstance(entries, Mapping):
        for key, entry in entries.items():
            if isinstance(entry, Mapping):
                out[str(key)] = entry
        return out
    if isinstance(entries, Sequence) and not isinstance(entries, (str, bytes)):
        for entry in entries:
            if isinstance(entry, Mapping) and entry.get("id") is not None:
                out[str(entry["id"])] = entry
    return out


def sort_key(entry: Mapping[str, Any]) -> tuple:
    """Author, then year, then title — the author–year default ordering."""
    names = _names(entry)
    title = entry.get("title")
    return (names[0].casefold() if names else "￿",
            _year(entry),
            title.casefold() if isinstance(title, str) else "")


def bibliography_entry(entry: Mapping[str, Any]) -> str:
    """One line of the works-cited list.

    Deliberately plain — "Family, Given (Year). Title. Container/Publisher." —
    because the style that would decide otherwise is exactly what `csl` names
    and this engine does not process.
    """
    people = entry.get("author") or entry.get("editor") or []
    rendered = []
    if isinstance(people, Sequence) and not isinstance(people, (str, bytes)):
        for person in people:
            if not isinstance(person, Mapping):
                continue
            family = person.get("family") or person.get("literal") or person.get("name")
            given = person.get("given")
            if not isinstance(family, str) or not family.strip():
                continue
            rendered.append(f"{family.strip()}, {given.strip()}"
                            if isinstance(given, str) and given.strip()
                            else family.strip())
    head = "; ".join(rendered)
    year = _year(entry)
    bits = []
    if head:
        bits.append(head)
    if year:
        bits.append(f"({year})")
    title = entry.get("title")
    if isinstance(title, str) and title.strip():
        bits.append(f"{title.strip()}.")
    source = entry.get("container-title") or entry.get("publisher")
    if isinstance(source, str) and source.strip():
        bits.append(f"{source.strip()}.")
    return " ".join(bits).strip()
