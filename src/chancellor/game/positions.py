"""Where each province sits on the map, from ``map/positions.txt`` (D-097).

Each province lists the positions of its models (``position = { x y x y … }``); the first
pair is its city, which is where an army stands. The distance between two provinces'
cities is what marching days are estimated from (the save keeps only the path).
"""

from __future__ import annotations

import re
from pathlib import Path

from chancellor.game.cache import cached

_PROVINCE = re.compile(r"^(\d+)\s*=\s*\{\s*position\s*=\s*\{\s*([-\d.]+)\s+([-\d.]+)", re.MULTILINE)


def province_positions(game_dir: Path) -> dict[int, tuple[float, float]]:
    """Province id → its city's position on the map (cached; empty without the file)."""
    path = game_dir / "map" / "positions.txt"
    return cached("positions", [path], lambda: parse_positions(path))


def parse_positions(path: Path) -> dict[int, tuple[float, float]]:
    """Read ``positions.txt``."""
    if not path.is_file():
        return {}
    text = re.sub(r"#[^\n]*", "", path.read_bytes().decode("cp1252", errors="replace"))
    return {
        int(m.group(1)): (float(m.group(2)), float(m.group(3))) for m in _PROVINCE.finditer(text)
    }
