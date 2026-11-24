"""Unit types and their category, from the game's ``common/units`` (D-071).

A regiment in the save names its unit type (``italian_condotta``, ``culverin``...);
whether it is infantry, cavalry or artillery is in that type's file (``type =
infantry``). Ships are listed too (``heavy_ship``, ``galley``...).
"""

from __future__ import annotations

import re
from pathlib import Path

from chancellor.game.cache import cached

_TYPE = re.compile(r"^\s*type\s*=\s*([A-Za-z_]+)", re.MULTILINE)


def unit_kinds(game_dir: Path) -> dict[str, str]:
    """Unit type → its category (``infantry``, ``cavalry``, ``artillery``, ships...)."""
    folder = game_dir / "common" / "units"
    return cached("unit_kinds", [folder], lambda: parse_units(folder))


def parse_units(folder: Path) -> dict[str, str]:
    """Read each unit file's ``type`` (the file name is the unit's key)."""
    kinds: dict[str, str] = {}
    for path in sorted(folder.glob("*.txt")) if folder.is_dir() else []:
        match = _TYPE.search(path.read_bytes().decode("cp1252", errors="replace"))
        if match:
            kinds[path.stem] = match.group(1)
    return kinds
