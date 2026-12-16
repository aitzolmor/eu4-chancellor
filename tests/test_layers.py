"""The layers only depend downward: nothing below the app imports it (D-127)."""

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1] / "src" / "chancellor"


@pytest.mark.parametrize("layer", ["save", "game", "context", "player", "live", "wiki"])
def test_a_layer_does_not_import_the_app(layer: str):
    found = []
    for path in (PACKAGE / layer).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names = [f"{node.module}.{a.name}" for a in node.names]
            found += [f"{path.name}: {n}" for n in names if f"{n}.".startswith("chancellor.app.")]
    assert not found
