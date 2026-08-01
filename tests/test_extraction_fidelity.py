"""The extraction is a function of upstream — assert it still is.

`src/frameforge_render/` is written by `tooling/extract_render.py` and by
nothing else. These tests fail when the committed tree drifts from what a fresh
extraction of the monorepo would produce, which is the only thing standing
between "vendored" and "forked".
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tooling"))

import extract_render  # noqa: E402

REPO = Path(os.environ.get("FRAMEFORGE_REPO", HERE.parent / "frameforge"))
SRC_ROOT = REPO / extract_render.SRC_REL

upstream = pytest.mark.skipif(
    not SRC_ROOT.is_dir(),
    reason=f"monorepo not checked out at {REPO}; set FRAMEFORGE_REPO")


@upstream
def test_committed_tree_matches_a_fresh_extraction() -> None:
    """The gate: zero drift between `src/` and upstream."""
    tree = extract_render.build(SRC_ROOT)
    assert extract_render.check(tree) == 0, (
        "src/frameforge_render drifted from the monorepo. Run: make extract")


@upstream
def test_every_upstream_module_moved() -> None:
    """`rendering/` is a leaf — nothing stays behind."""
    upstream_modules = {
        p.relative_to(SRC_ROOT)
        for p in SRC_ROOT.rglob("*.py")
        if "__pycache__" not in p.parts
    }
    extracted = {
        p.relative_to(HERE / "src" / "frameforge_render")
        for p in (HERE / "src" / "frameforge_render").rglob("*.py")
        if "__pycache__" not in p.parts
    }
    assert upstream_modules == extracted


def test_no_residual_monorepo_import_path() -> None:
    """The identity rewire is complete: nothing still imports `frameforge.rendering`."""
    offenders = [
        str(p.relative_to(HERE))
        for p in (HERE / "src").rglob("*.py")
        if "frameforge.rendering" in p.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_the_package_never_imports_the_family() -> None:
    """The engine takes a dict. It must not reach for the contract or the SDK.

    This is the property that makes the whole split one rewire wide; if it ever
    stops holding, the dependency list in pyproject.toml is a lie.
    """
    forbidden = ("frameforge_api", "frameforge_sdk", "frameforge.model",
                 "import pydantic", "from pydantic")
    offenders: list[str] = []
    for path in (HERE / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            stripped = line.strip()
            if not (stripped.startswith("import ") or stripped.startswith("from ")):
                continue
            if any(token in stripped for token in forbidden):
                offenders.append(f"{path.relative_to(HERE)}: {stripped}")
    assert offenders == []


def test_rendered_output_strings_survived_the_rename() -> None:
    """`DEFAULT_TOOL` and the HTML generator tag are OUTPUT, not identity.

    Rewriting them would change every emitted artifact and silently break the
    b1 golden oracle, so the extraction asserts they came through untouched.
    """
    tree = extract_render.build(SRC_ROOT) if SRC_ROOT.is_dir() else None
    if tree is None:
        pytest.skip("monorepo not available")
    assert extract_render.verify_output_strings(tree) == []
