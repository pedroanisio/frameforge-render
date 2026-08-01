"""Architectural invariants of the render engine — true of THIS package alone.

WHAT THIS REPLACED
------------------
`test_extraction_fidelity.py` asserted that `src/frameforge_render/` was
byte-identical to a fresh extraction of the monorepo's `frameforge.rendering`
subtree. That was the right gate while the monorepo was the source of truth.

It no longer is: `frameforge` now DEPENDS on this distribution
(`frameforge-render` is in its `pyproject.toml`) and its own test suite imports
`frameforge_render`, while the `src/frameforge/rendering/` subtree it used to
own has been withdrawn. A gate asserting equality with a tree that is no longer
authoritative reports drift for every fix that lands here first — which is now
every fix. It is retired, along with the "a patch here is a fork" rule in the
README that depended on it.

`tooling/extract_render.py` is kept for provenance and for a one-off re-import,
but it is no longer wired into `make check`.

The invariants below survive because they were never claims about upstream —
they are claims about what this package is allowed to depend on and emit, and
they are exactly what keeps the engine consumable from any document source.
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
SRC = HERE / "src"


def _modules() -> list[Path]:
    return [p for p in SRC.rglob("*.py") if "__pycache__" not in p.parts]


def test_no_residual_monorepo_import_path() -> None:
    """The identity rewire is complete: nothing still imports `frameforge.rendering`."""
    offenders = [
        str(p.relative_to(HERE))
        for p in _modules()
        if "frameforge.rendering" in p.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_the_package_never_imports_the_family() -> None:
    """THE ENGINE TAKES A `dict`.

    It must not reach for the contract, the authoring SDK, or pydantic. This is
    the property that lets any producer — the SDK, a JSON file, an LLM, another
    language — render through this package, and it is what makes the one-line
    dependency list in pyproject.toml true rather than aspirational.
    """
    forbidden = ("frameforge_api", "frameforge_sdk", "frameforge.model",
                 "import pydantic", "from pydantic")
    offenders: list[str] = []
    for path in _modules():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped.startswith(("import ", "from ")):
                continue
            if any(token in stripped for token in forbidden):
                offenders.append(f"{path.relative_to(HERE)}: {stripped}")
    assert offenders == []


def test_rendered_output_strings_are_stable() -> None:
    """`DEFAULT_TOOL` and the HTML generator tag are OUTPUT, not identity.

    They are written into every artifact the engine emits. Renaming them along
    with the package would have silently changed every rendered file and broken
    the golden corpus, so they are pinned here directly rather than by
    comparison with an upstream tree.
    """
    expected = [
        (SRC / "frameforge_render" / "provenance.py",
         'DEFAULT_TOOL = "frameforge"'),
        (SRC / "frameforge_render" / "infrastructure" / "backends" / "html.py",
         '<meta name="generator" content="frameforge (html backend)">'),
    ]
    missing = [f"{path.relative_to(HERE)}: {needle}"
               for path, needle in expected
               if needle not in path.read_text(encoding="utf-8")]
    assert missing == []


def test_the_engine_needs_only_pyphen_at_import_time() -> None:
    """Every heavy dependency is an extra that degrades gracefully. Importing
    the front door must not require fontTools, playwright, cairosvg, PIL, numpy,
    yaml or jsonschema — a caller with a document dict gets a renderer."""
    import subprocess
    import sys

    probe = (
        "import sys;"
        "blocked={'fontTools','playwright','cairosvg','PIL','numpy',"
        "'yaml','jsonschema'};"
        "import builtins;"
        "_real=builtins.__import__\n"
        "def guard(name,*a,**k):\n"
        "    if name.split('.')[0] in blocked: raise ImportError(name)\n"
        "    return _real(name,*a,**k)\n"
        "builtins.__import__=guard\n"
        "from frameforge_render.application.normalize import normalize_doc\n"
        "from frameforge_render.application.renderer import Renderer\n"
        "print('ok')\n"
    )
    result = subprocess.run([sys.executable, "-c", probe],
                            capture_output=True, text=True, check=False, cwd=str(HERE))
    assert result.returncode == 0 and "ok" in result.stdout, (
        f"import pulled in an optional dependency:\n{result.stderr}")
