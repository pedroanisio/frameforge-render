"""Behavioral contract tests for ``tooling/schema_inertness.py``.

The probe must distinguish an exercised declaration that has no observable
effect from a schema field the supplied documents never exercise.  Calling
both of those "inert" would turn a corpus gap into a renderer claim.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))

from schema_inertness import analyse_documents


def _flat_schema() -> dict:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "active": {"type": "string"},
            "default_equal": {"type": "boolean"},
            "annotation": {"type": "string"},
            "never_authored": {"type": "string"},
        },
    }


def test_probe_separates_responsive_inert_and_unexercised_fields() -> None:
    schema = _flat_schema()
    documents = [
        {
            "active": "red",
            "default_equal": True,
            "annotation": "editor note",
        }
    ]

    def observe(doc: dict, _source: Path) -> object:
        # ``default_equal`` deliberately equals the fallback.  A delete-only
        # probe would misclassify it; the same-type replacement must catch it.
        return {
            "paint": doc.get("active"),
            "default_equal": doc.get("default_equal", True),
        }

    report = analyse_documents(
        schema,
        [(Path("specimen.json"), documents[0])],
        observe=observe,
    )

    assert report.responsive == {
        "#/properties/active",
        "#/properties/default_equal",
    }
    assert report.inert == {"#/properties/annotation"}
    assert "#/properties/never_authored" in report.unexercised


def test_probe_resolves_discriminated_schema_references() -> None:
    schema = {
        "type": "object",
        "properties": {
            "objects": {
                "type": "array",
                "items": {
                    "discriminator": {
                        "propertyName": "type",
                        "mapping": {
                            "rect": "#/$defs/Rect",
                            "text": "#/$defs/Text",
                        },
                    },
                    "oneOf": [
                        {"$ref": "#/$defs/Rect"},
                        {"$ref": "#/$defs/Text"},
                    ],
                },
            },
        },
        "$defs": {
            "Rect": {
                "type": "object",
                "properties": {
                    "type": {"const": "rect"},
                    "fill": {"type": "string"},
                    "meta": {"type": "object", "additionalProperties": True},
                },
            },
            "Text": {
                "type": "object",
                "properties": {
                    "type": {"const": "text"},
                    "text": {"type": "string"},
                },
            },
        },
    }
    doc = {"objects": [{"type": "rect", "fill": "blue", "meta": {"x": 1}}]}

    def observe(value: dict, _source: Path) -> object:
        obj = value["objects"][0]
        return obj.get("type"), obj.get("fill")

    report = analyse_documents(
        schema,
        [(Path("rect.json"), doc)],
        observe=observe,
    )

    assert "#/$defs/Rect/properties/fill" in report.responsive
    assert "#/$defs/Rect/properties/meta" in report.inert
    assert "#/$defs/Text/properties/text" in report.unexercised


def test_probe_groups_repeated_occurrences_of_one_contract_field() -> None:
    schema = {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {"$ref": "#/$defs/Item"},
            },
        },
        "$defs": {
            "Item": {
                "type": "object",
                "properties": {
                    "paint": {"type": "string"},
                    "note": {"type": "string"},
                },
            },
        },
    }
    doc = {
        "items": [
            {"paint": "red", "note": "first"},
            {"paint": "blue", "note": "second"},
        ],
    }
    calls = 0

    def observe(value: dict, _source: Path) -> object:
        nonlocal calls
        calls += 1
        return [item.get("paint", "black") for item in value["items"]]

    report = analyse_documents(
        schema,
        [(Path("repeated.json"), doc)],
        observe=observe,
    )

    assert "#/$defs/Item/properties/paint" in report.responsive
    assert "#/$defs/Item/properties/note" in report.inert
    assert report.occurrence_counts["#/$defs/Item/properties/note"] == 2
    # Responsive aggregate probes short-circuit. Inert aggregate probes also
    # check occurrences individually so relationship-preserving mutations
    # (such as adding one to every z) cannot create false inertness.
    assert calls <= 9


def test_inline_union_fields_keep_their_full_schema_pointer() -> None:
    schema = {
        "type": "object",
        "properties": {
            "optional": {
                "anyOf": [
                    {
                        "type": "object",
                        "properties": {"note": {"type": "string"}},
                    },
                    {"type": "null"},
                ],
            },
        },
    }
    doc = {"optional": {"note": "annotation"}}

    report = analyse_documents(
        schema,
        [(Path("inline.json"), doc)],
        observe=lambda _doc, _source: "constant",
    )

    pointer = "#/properties/optional/anyOf/0/properties/note"
    assert pointer in report.inert
    assert pointer not in report.unexercised


def test_individual_probe_catches_relationship_preserved_by_aggregate_change() -> None:
    schema = {
        "type": "object",
        "properties": {
            "layers": {
                "type": "array",
                "items": {"$ref": "#/$defs/Layer"},
            },
        },
        "$defs": {
            "Layer": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "z": {"type": "integer"},
                },
            },
        },
    }
    doc = {"layers": [{"id": "back", "z": 0}, {"id": "front", "z": 100}]}

    def observe(value: dict, _source: Path) -> object:
        return [
            layer["id"]
            for layer in sorted(value["layers"], key=lambda layer: layer.get("z", 0))
        ]

    report = analyse_documents(
        schema,
        [(Path("layers.json"), doc)],
        observe=observe,
    )

    assert "#/$defs/Layer/properties/z" in report.responsive
