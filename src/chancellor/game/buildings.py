"""Buildings and their base cost, from the game's ``common/buildings`` (D-070).

Enough for the autonomous mode to check a building's key and whether the treasury
covers its base cost; the real price also depends on modifiers (ideas, advisors...),
which the game applies on the province's buildings screen.
"""

from __future__ import annotations

from pathlib import Path

from chancellor.game.modifiers import _decode
from chancellor.save.parser import parse


def building_costs(game_dir: Path) -> dict[str, float]:
    """Building key → its base cost in ducats, in the order of the game's files."""
    folder = game_dir / "common" / "buildings"
    costs: dict[str, float] = {}
    for path in sorted(folder.glob("*.txt")) if folder.is_dir() else []:
        for key, block in parse(_decode(path.read_bytes())).items():
            cost = block.get("cost") if isinstance(block, dict) else None
            if isinstance(cost, int | float) and not isinstance(cost, bool):
                costs.setdefault(key, float(cost))
    return costs
