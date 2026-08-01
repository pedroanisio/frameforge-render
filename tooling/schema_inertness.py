#!/usr/bin/env python3
"""Find schema fields to which the SVG renderer is observationally inert.

This is a differential, corpus-bounded probe.  For every schema property that
actually occurs in the supplied FrameForge documents it renders:

1. the baseline document;
2. a copy with every occurrence of that contract field deleted; and
3. a copy with every occurrence changed to a schema-guided alternative.

A field is called ``inert`` only when both perturbations leave the rendered SVG
and the renderer's structured observations unchanged in every document that
exercises it.  A field absent from the corpus is ``unexercised``, never inert.
Fields for which no meaningful replacement can be made are ``indeterminate``
unless deletion already proves that the renderer responds.

The result is evidence about this renderer and this corpus, not a proof over all
valid FrameForge documents.  Grow the corpus to make the assertion stronger.

Examples::

    uv run python tooling/schema_inertness.py
    uv run python tooling/schema_inertness.py tests/fixtures/vitreous.fg.yaml
    uv run python tooling/schema_inertness.py --json > /tmp/inertness.json
    uv run python tooling/schema_inertness.py --fail-on-inert \
        --allow-inert '#/properties/meta'
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import enum
import fnmatch
import json
import math
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA = (
    HERE.parent
    / "frameforge-api"
    / "src"
    / "frameforge_api"
    / "schema"
    / "frameforge-v2.schema.json"
)
DEFAULT_DOCUMENTS = (HERE / "tests" / "fixtures", HERE / "tests" / "bulk" / "documents")
DOCUMENT_SUFFIXES = (".json", ".yaml", ".yml")

if str(HERE / "src") not in sys.path:
    sys.path.insert(0, str(HERE / "src"))


JsonPath = tuple[str | int, ...]
Observer = Callable[[dict[str, Any], Path], object]
_NO_ALTERNATIVE = object()


@dataclass(frozen=True)
class Occurrence:
    """One authored property associated with its canonical schema pointer."""

    field_pointer: str
    instance_path: JsonPath


@dataclass
class InertnessReport:
    """Differential classifications for one schema and document corpus."""

    schema_fields: set[str]
    responsive: set[str] = field(default_factory=set)
    inert: set[str] = field(default_factory=set)
    indeterminate: set[str] = field(default_factory=set)
    unexercised: set[str] = field(default_factory=set)
    occurrence_counts: dict[str, int] = field(default_factory=dict)
    documents_by_field: dict[str, set[str]] = field(default_factory=dict)
    evidence: dict[str, list[str]] = field(default_factory=dict)

    @property
    def exercised(self) -> set[str]:
        return self.responsive | self.inert | self.indeterminate


def _escape_pointer(part: str) -> str:
    return part.replace("~", "~0").replace("/", "~1")


def _pointer_child(pointer: str, *parts: str) -> str:
    suffix = "/".join(_escape_pointer(part) for part in parts)
    return f"{pointer}/{suffix}" if pointer != "#" else f"#/{suffix}"


def _pointer_parts(pointer: str) -> list[str]:
    if pointer == "#":
        return []
    if not pointer.startswith("#/"):
        raise ValueError(f"only local JSON pointers are supported: {pointer}")
    return [
        part.replace("~1", "/").replace("~0", "~") for part in pointer[2:].split("/")
    ]


def _pointer_get(root: Any, pointer: str) -> Any:
    value = root
    for part in _pointer_parts(pointer):
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def schema_property_pointers(schema: Mapping[str, Any]) -> set[str]:
    """Return every explicit property declaration in a JSON Schema."""
    found: set[str] = set()

    def walk(value: Any, pointer: str) -> None:
        if isinstance(value, dict):
            properties = value.get("properties")
            if isinstance(properties, dict):
                for name in properties:
                    found.add(_pointer_child(pointer, "properties", name))
            for key, child in value.items():
                walk(child, _pointer_child(pointer, str(key)))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, _pointer_child(pointer, str(index)))

    walk(schema, "#")
    return found


def _json_type_matches(expected: Any, value: Any) -> bool:
    if isinstance(expected, list):
        return any(_json_type_matches(item, value) for item in expected)
    if expected is None:
        return True
    checks = {
        "null": value is None,
        "boolean": isinstance(value, bool),
        "integer": isinstance(value, int) and not isinstance(value, bool),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
        "string": isinstance(value, str),
        "array": isinstance(value, list),
        "object": isinstance(value, dict),
    }
    return checks.get(str(expected), True)


def _variant_matches(
    schema: Mapping[str, Any], value: Any, root: Mapping[str, Any], depth: int = 0
) -> bool:
    """Cheap branch selection for Pydantic's ref/nullable JSON Schema shape."""
    if depth > 20:
        return True
    ref = schema.get("$ref")
    if isinstance(ref, str):
        target = _pointer_get(root, ref)
        return isinstance(target, dict) and _variant_matches(
            target, value, root, depth + 1
        )
    if not _json_type_matches(schema.get("type"), value):
        return False
    if "const" in schema and value != schema["const"]:
        return False
    enum_values = schema.get("enum")
    if isinstance(enum_values, list) and value not in enum_values:
        return False
    if isinstance(value, dict):
        required = schema.get("required")
        if isinstance(required, list) and any(key not in value for key in required):
            return False
        properties = schema.get("properties")
        if isinstance(properties, dict):
            for key, child in properties.items():
                if key in value and isinstance(child, dict):
                    if "const" in child and value[key] != child["const"]:
                        return False
                    child_enum = child.get("enum")
                    if isinstance(child_enum, list) and value[key] not in child_enum:
                        return False
    return True


def _selected_variants(
    node: Mapping[str, Any], value: Any, root: Mapping[str, Any], schema_pointer: str
) -> list[tuple[Mapping[str, Any], str]]:
    """Select a discriminator branch, otherwise all plausible union branches."""
    discriminator = node.get("discriminator")
    if isinstance(discriminator, dict) and isinstance(value, dict):
        property_name = discriminator.get("propertyName")
        mapping = discriminator.get("mapping")
        if isinstance(property_name, str) and isinstance(mapping, dict):
            ref = mapping.get(value.get(property_name))
            if isinstance(ref, str):
                target = _pointer_get(root, ref)
                if isinstance(target, dict):
                    return [(target, ref)]

    selected: list[tuple[Mapping[str, Any], str]] = []
    for keyword in ("allOf", "oneOf", "anyOf"):
        variants = node.get(keyword)
        if not isinstance(variants, list):
            continue
        plausible = [
            (variant, _pointer_child(schema_pointer, keyword, str(index)))
            for index, variant in enumerate(variants)
            if isinstance(variant, dict) and _variant_matches(variant, value, root)
        ]
        # allOf constraints all apply.  For unions, prefer a unique plausible
        # branch but retain all ties so we never silently lose a schema mapping.
        selected.extend(plausible)
    return selected


def schema_occurrences(
    schema: Mapping[str, Any], document: dict[str, Any]
) -> list[Occurrence]:
    """Map authored instance properties to canonical schema property pointers."""
    occurrences: set[Occurrence] = set()

    def walk(
        node: Any,
        value: Any,
        schema_pointer: str,
        instance_path: JsonPath,
        ref_stack: tuple[str, ...] = (),
    ) -> None:
        if not isinstance(node, dict):
            return

        ref = node.get("$ref")
        if isinstance(ref, str):
            if ref in ref_stack:
                return
            target = _pointer_get(schema, ref)
            walk(target, value, ref, instance_path, (*ref_stack, ref))
            return

        variants = _selected_variants(node, value, schema, schema_pointer)
        for variant, fallback_pointer in variants:
            variant_ref = variant.get("$ref")
            pointer = variant_ref if isinstance(variant_ref, str) else fallback_pointer
            walk(variant, value, pointer, instance_path, ref_stack)

        if isinstance(value, dict):
            properties = node.get("properties")
            if isinstance(properties, dict):
                for key, child_value in value.items():
                    child_schema = properties.get(key)
                    if not isinstance(child_schema, dict):
                        continue
                    field_pointer = _pointer_child(
                        schema_pointer, "properties", str(key)
                    )
                    occurrences.add(Occurrence(field_pointer, (*instance_path, key)))
                    walk(
                        child_schema,
                        child_value,
                        field_pointer,
                        (*instance_path, key),
                        ref_stack,
                    )

            additional = node.get("additionalProperties")
            if isinstance(additional, dict):
                known = set(properties) if isinstance(properties, dict) else set()
                for key, child_value in value.items():
                    if key not in known:
                        walk(
                            additional,
                            child_value,
                            _pointer_child(schema_pointer, "additionalProperties"),
                            (*instance_path, key),
                            ref_stack,
                        )

        elif isinstance(value, list):
            items = node.get("items")
            if isinstance(items, dict):
                pointer = _pointer_child(schema_pointer, "items")
                for index, child_value in enumerate(value):
                    walk(
                        items, child_value, pointer, (*instance_path, index), ref_stack
                    )

    walk(schema, document, "#", ())
    return sorted(
        occurrences, key=lambda item: (item.field_pointer, item.instance_path)
    )


def _at_path(document: Any, path: JsonPath) -> Any:
    value = document
    for part in path:
        value = value[part]
    return value


def _delete_paths(document: dict[str, Any], paths: Iterable[JsonPath]) -> None:
    for path in sorted(paths, key=len, reverse=True):
        if not path or not isinstance(path[-1], str):
            continue
        parent = _at_path(document, path[:-1])
        if isinstance(parent, dict):
            parent.pop(path[-1], None)


def _dereference(node: Mapping[str, Any], root: Mapping[str, Any]) -> Mapping[str, Any]:
    seen: set[str] = set()
    while isinstance(node.get("$ref"), str) and node["$ref"] not in seen:
        ref = node["$ref"]
        seen.add(ref)
        target = _pointer_get(root, ref)
        if not isinstance(target, dict):
            break
        node = target
    return node


def _alternative(value: Any, node: Mapping[str, Any], root: Mapping[str, Any]) -> Any:
    """Return a deterministic, same-shape alternative or ``_NO_ALTERNATIVE``."""
    node = _dereference(node, root)
    if "const" in node:
        return _NO_ALTERNATIVE

    for keyword in ("oneOf", "anyOf"):
        variants = node.get(keyword)
        if isinstance(variants, list):
            matches = [
                variant
                for variant in variants
                if isinstance(variant, dict) and _variant_matches(variant, value, root)
            ]
            if matches:
                alternative = _alternative(value, matches[0], root)
                if alternative is not _NO_ALTERNATIVE:
                    return alternative

    enum_values = node.get("enum")
    if isinstance(enum_values, list):
        for candidate in enum_values:
            if candidate != value and type(candidate) is type(value):
                return copy.deepcopy(candidate)
        return _NO_ALTERNATIVE

    if isinstance(value, bool):
        return not value
    if isinstance(value, str):
        return f"{value}__frameforge_probe__" if value else "__frameforge_probe__"
    if isinstance(value, int):
        candidates = [
            node.get("maximum"),
            node.get("minimum"),
            value + 997,
            value - 997,
        ]
        return next(
            (
                int(candidate)
                for candidate in candidates
                if isinstance(candidate, int) and candidate != value
            ),
            value + 997,
        )
    if isinstance(value, float):
        if not math.isfinite(value):
            return 1.0
        candidates = [
            node.get("maximum"),
            node.get("minimum"),
            value + 997.25,
            value - 997.25,
        ]
        return next(
            (
                float(candidate)
                for candidate in candidates
                if isinstance(candidate, (int, float)) and candidate != value
            ),
            value + 997.25,
        )
    if isinstance(value, list):
        if not value:
            return _NO_ALTERNATIVE
        if len(value) > 1 and value != list(reversed(value)):
            return list(reversed(copy.deepcopy(value)))
        item_schema = node.get("items") if isinstance(node.get("items"), dict) else {}
        changed = _alternative(value[0], item_schema, root)
        if changed is not _NO_ALTERNATIVE:
            out = copy.deepcopy(value)
            out[0] = changed
            return out
        minimum = node.get("minItems", 0)
        return [] if minimum == 0 else _NO_ALTERNATIVE
    if isinstance(value, dict):
        properties = (
            node.get("properties") if isinstance(node.get("properties"), dict) else {}
        )
        for key, child_value in value.items():
            child_schema = properties.get(key)
            if isinstance(child_schema, dict):
                changed = _alternative(child_value, child_schema, root)
                if changed is not _NO_ALTERNATIVE:
                    out = copy.deepcopy(value)
                    out[key] = changed
                    return out
        required = set(node.get("required") or [])
        for key in value:
            if key not in required:
                out = copy.deepcopy(value)
                del out[key]
                return out
        return _NO_ALTERNATIVE
    return _NO_ALTERNATIVE


def _replace_paths(
    document: dict[str, Any],
    paths: Iterable[JsonPath],
    node: Mapping[str, Any],
    schema: Mapping[str, Any],
) -> int:
    changed = 0
    for path in paths:
        if not path or not isinstance(path[-1], str):
            continue
        parent = _at_path(document, path[:-1])
        if not isinstance(parent, dict) or path[-1] not in parent:
            continue
        alternative = _alternative(parent[path[-1]], node, schema)
        if alternative is _NO_ALTERNATIVE:
            continue
        parent[path[-1]] = alternative
        changed += 1
    return changed


def _freeze(value: Any) -> Any:
    """Convert renderer observations into deterministic equality values."""
    if dataclasses.is_dataclass(value):
        return _freeze(dataclasses.asdict(value))
    if isinstance(value, enum.Enum):
        return _freeze(value.value)
    if isinstance(value, Mapping):
        return tuple(sorted((str(key), _freeze(item)) for key, item in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, set):
        return tuple(sorted((_freeze(item) for item in value), key=repr))
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, float, bool, type(None), bytes)):
        return value
    return repr(value)


def render_observation(document: dict[str, Any], _source: Path) -> object:
    """Render through the package front door and capture all stable observations."""
    from frameforge_render.application.normalize import normalize_doc
    from frameforge_render.application.renderer import Renderer

    solved = normalize_doc(document)
    renderer = Renderer(solved, str(HERE), real_metrics=False)
    pages: list[str] = []
    for page in solved.get("pages", []):
        if isinstance(page, dict):
            pages.extend(renderer.render_page(page))
    return {
        "pages": pages,
        "diagnostics": renderer.diagnostics,
        "flow_headings": renderer.flow_headings,
        "flow_links": renderer.flow_links,
        "running_log": renderer.running_log,
        "skipped": renderer.skipped,
        "text_stats": renderer.tstats,
    }


def _observe(
    observe: Observer, document: dict[str, Any], source: Path
) -> tuple[str, Any]:
    try:
        return "ok", _freeze(observe(document, source))
    except Exception as exc:  # noqa: BLE001 - mutant crashes are observations
        return "error", (type(exc).__name__, str(exc))


def analyse_documents(
    schema: Mapping[str, Any],
    documents: Sequence[tuple[Path, dict[str, Any]]],
    *,
    observe: Observer = render_observation,
) -> InertnessReport:
    """Differentially classify every schema property exercised by ``documents``."""
    schema_fields = schema_property_pointers(schema)
    by_field: dict[str, dict[int, list[JsonPath]]] = defaultdict(
        lambda: defaultdict(list)
    )
    sources_by_field: dict[str, set[str]] = defaultdict(set)
    occurrence_counts: dict[str, int] = defaultdict(int)

    for doc_index, (source, document) in enumerate(documents):
        for occurrence in schema_occurrences(schema, document):
            by_field[occurrence.field_pointer][doc_index].append(
                occurrence.instance_path
            )
            sources_by_field[occurrence.field_pointer].add(str(source))
            occurrence_counts[occurrence.field_pointer] += 1

    report = InertnessReport(
        schema_fields=schema_fields,
        occurrence_counts=dict(occurrence_counts),
        documents_by_field={key: set(value) for key, value in sources_by_field.items()},
    )
    report.unexercised = schema_fields - set(by_field)

    baselines: dict[int, Any] = {}
    for doc_index, (source, document) in enumerate(documents):
        status, value = _observe(observe, copy.deepcopy(document), source)
        if status != "ok":
            name, message = value
            raise RuntimeError(
                f"baseline render failed for {source}: {name}: {message}"
            )
        baselines[doc_index] = value

    for field_pointer, occurrences_by_doc in sorted(by_field.items()):
        evidence: list[str] = []
        responsive = False
        replacement_complete = True
        field_schema = _pointer_get(schema, field_pointer)

        for doc_index, paths in occurrences_by_doc.items():
            source, document = documents[doc_index]
            baseline = baselines[doc_index]

            deleted = copy.deepcopy(document)
            _delete_paths(deleted, paths)
            status, observed = _observe(observe, deleted, source)
            if status != "ok" or observed != baseline:
                suffix = "error" if status != "ok" else "changed"
                evidence.append(f"{source}:aggregate-delete-{suffix}")
                responsive = True
                break

            replaced = copy.deepcopy(document)
            replaced_count = _replace_paths(replaced, paths, field_schema, schema)
            if replaced_count != len(paths):
                replacement_complete = False
                evidence.append(
                    f"{source}:aggregate-replacement-partial"
                    f"({replaced_count}/{len(paths)})"
                )
            elif replaced_count:
                status, observed = _observe(observe, replaced, source)
                if status != "ok" or observed != baseline:
                    suffix = "error" if status != "ok" else "changed"
                    evidence.append(f"{source}:aggregate-replace-{suffix}")
                    responsive = True
                    break

            # Aggregate perturbations are fast, but can preserve relationships:
            # adding one to every layer z keeps the ordering unchanged.  Only an
            # unchanged aggregate needs this per-occurrence proof floor.
            individually_probed = 0
            for path in paths:
                deleted = copy.deepcopy(document)
                _delete_paths(deleted, [path])
                status, observed = _observe(observe, deleted, source)
                if status != "ok" or observed != baseline:
                    suffix = "error" if status != "ok" else "changed"
                    evidence.append(f"{source}:{path!r}:delete-{suffix}")
                    responsive = True
                    break

                replaced = copy.deepcopy(document)
                count = _replace_paths(replaced, [path], field_schema, schema)
                if not count:
                    replacement_complete = False
                    continue
                individually_probed += 1
                status, observed = _observe(observe, replaced, source)
                if status != "ok" or observed != baseline:
                    suffix = "error" if status != "ok" else "changed"
                    evidence.append(f"{source}:{path!r}:replace-{suffix}")
                    responsive = True
                    break
            if responsive:
                break
            evidence.append(
                f"{source}:aggregate+{individually_probed}-individual-unchanged"
            )

        report.evidence[field_pointer] = evidence
        if responsive:
            report.responsive.add(field_pointer)
        elif replacement_complete:
            report.inert.add(field_pointer)
        else:
            report.indeterminate.add(field_pointer)

    return report


def _load_document(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        value = json.loads(text)
    else:
        try:
            import yaml
        except ImportError as exc:
            raise RuntimeError(
                f"{path}: YAML input requires the loader extra (uv sync --all-extras)"
            ) from exc
        value = yaml.safe_load(text)
    if not isinstance(value, dict):
        raise TypeError(f"{path}: expected a JSON/YAML object at the document root")
    return value


def discover_documents(paths: Sequence[Path]) -> list[Path]:
    """Resolve files/directories into a stable, duplicate-free corpus list."""
    discovered: set[Path] = set()
    for path in paths:
        path = path.resolve()
        if path.is_file() and path.suffix.lower() in DOCUMENT_SUFFIXES:
            discovered.add(path)
        elif path.is_dir():
            discovered.update(
                candidate
                for candidate in path.rglob("*")
                if candidate.is_file() and candidate.suffix.lower() in DOCUMENT_SUFFIXES
            )
        else:
            raise FileNotFoundError(
                f"document path does not exist or is unsupported: {path}"
            )
    return sorted(discovered)


def report_dict(
    report: InertnessReport, *, schema: Path, documents: Sequence[Path]
) -> dict[str, Any]:
    def details(fields: set[str]) -> list[dict[str, Any]]:
        return [
            {
                "field": pointer,
                "occurrences": report.occurrence_counts.get(pointer, 0),
                "documents": sorted(report.documents_by_field.get(pointer, set())),
                "evidence": report.evidence.get(pointer, []),
            }
            for pointer in sorted(fields)
        ]

    return {
        "method": "delete-and-schema-guided-replace",
        "scope": "SVG plus structured renderer observations; corpus-bounded",
        "schema": str(schema),
        "documents": [str(path) for path in documents],
        "counts": {
            "schema_fields": len(report.schema_fields),
            "exercised": len(report.exercised),
            "responsive": len(report.responsive),
            "inert": len(report.inert),
            "indeterminate": len(report.indeterminate),
            "unexercised": len(report.unexercised),
        },
        "responsive": details(report.responsive),
        "inert": details(report.inert),
        "indeterminate": details(report.indeterminate),
        "unexercised": sorted(report.unexercised),
    }


def _print_text(
    report: InertnessReport,
    *,
    schema: Path,
    documents: Sequence[Path],
    include_unexercised: bool,
) -> None:
    print("FrameForge renderer schema inertness (differential, corpus-bounded)")
    print(f"  schema:        {schema}")
    print(f"  documents:     {len(documents)}")
    print(f"  schema fields: {len(report.schema_fields)}")
    print(f"  exercised:     {len(report.exercised)}")
    print(f"  responsive:    {len(report.responsive)}")
    print(f"  inert:         {len(report.inert)}")
    print(f"  indeterminate: {len(report.indeterminate)}")
    print(f"  unexercised:   {len(report.unexercised)}")

    print("\nOBSERVATIONALLY INERT")
    if not report.inert:
        print("  (none)")
    for pointer in sorted(report.inert):
        count = report.occurrence_counts[pointer]
        docs = len(report.documents_by_field[pointer])
        print(f"  {pointer}  [{count} occurrence(s), {docs} document(s)]")

    if report.indeterminate:
        print("\nINDETERMINATE (delete unchanged; no complete replacement probe)")
        for pointer in sorted(report.indeterminate):
            print(f"  {pointer}")

    if include_unexercised:
        print("\nUNEXERCISED (not evidence of inertness)")
        for pointer in sorted(report.unexercised):
            print(f"  {pointer}")


def _unexpected_inert(report: InertnessReport, allowed: Sequence[str]) -> set[str]:
    return {
        pointer
        for pointer in report.inert
        if not any(fnmatch.fnmatchcase(pointer, pattern) for pattern in allowed)
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "documents",
        nargs="*",
        type=Path,
        help="document file(s) or directories (default: both test corpora)",
    )
    parser.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA,
        help=f"FrameForge JSON Schema (default: {DEFAULT_SCHEMA})",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="emit the complete machine-readable report",
    )
    parser.add_argument(
        "--include-unexercised",
        action="store_true",
        help="list schema fields absent from the corpus",
    )
    parser.add_argument(
        "--fail-on-inert",
        action="store_true",
        help="exit 1 when an observed inert field is not allowed",
    )
    parser.add_argument(
        "--allow-inert",
        action="append",
        default=[],
        metavar="GLOB",
        help="schema-pointer glob allowed with --fail-on-inert (repeatable)",
    )
    args = parser.parse_args(argv)

    try:
        schema_path = args.schema.resolve()
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        input_paths = tuple(args.documents) if args.documents else DEFAULT_DOCUMENTS
        document_paths = discover_documents(input_paths)
        if not document_paths:
            raise RuntimeError("the document corpus is empty")
        documents = [(path, _load_document(path)) for path in document_paths]
        report = analyse_documents(schema, documents)
    except (OSError, TypeError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        print(
            json.dumps(
                report_dict(report, schema=schema_path, documents=document_paths),
                indent=2,
                sort_keys=True,
            )
        )
    else:
        _print_text(
            report,
            schema=schema_path,
            documents=document_paths,
            include_unexercised=args.include_unexercised,
        )

    unexpected = _unexpected_inert(report, args.allow_inert)
    if args.fail_on_inert and unexpected:
        print(
            f"error: {len(unexpected)} unexpected inert schema field(s)",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
