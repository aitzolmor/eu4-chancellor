"""The idea groups a country can choose, from ``common/ideas`` (D-103).

The basic groups (``category = ADM``, ``DIP`` or ``MIL``) are what a country picks for its
idea slots; national and group ideas without a category are not. Each group has a
``trigger`` (who may pick it, checked with the condition evaluator), seven ideas in
order and a ``bonus`` once complete; each idea is a block of modifiers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from chancellor.game.cache import cached
from chancellor.game.modifiers import _decode
from chancellor.save.parser import parse

CATEGORIES = ("ADM", "DIP", "MIL")
_META = {"category", "bonus", "trigger", "free", "ai_will_do", "important", "start"}


@dataclass
class Idea:
    """One idea of a group: its key and its modifiers (``yes`` counts as 1)."""

    key: str
    effects: dict[str, float] = field(default_factory=dict)


@dataclass
class IdeaGroupInfo:
    """A basic idea group.

    Attributes:
        key: Its key (``quality_ideas``).
        category: ``ADM``, ``DIP`` or ``MIL``: the power its ideas cost.
        ideas: Its ideas in order.
        bonus: What the complete group adds.
        trigger: Who may pick it, as parsed (empty: anyone).
    """

    key: str
    category: str
    ideas: list[Idea] = field(default_factory=list)
    bonus: dict[str, float] = field(default_factory=dict)
    trigger: dict[str, Any] = field(default_factory=dict)

    def effects(self) -> dict[str, float]:
        """Everything the complete group gives, summed."""
        total: dict[str, float] = {}
        for block in [*(i.effects for i in self.ideas), self.bonus]:
            for key, value in block.items():
                total[key] = total.get(key, 0.0) + value
        return total


def idea_groups(game_dir: Path) -> dict[str, IdeaGroupInfo]:
    """The basic idea groups from the game files (cached)."""
    folder = game_dir / "common" / "ideas"
    return cached("idea_groups", [folder], lambda: parse_idea_groups(folder))


def parse_idea_groups(folder: Path) -> dict[str, IdeaGroupInfo]:
    """Read the groups with a category from ``common/ideas`` (empty without it)."""
    found: dict[str, IdeaGroupInfo] = {}
    for path in sorted(folder.glob("*.txt")) if folder.is_dir() else []:
        for key, block in parse(_decode(path.read_bytes())).items():
            if not isinstance(block, dict) or block.get("category") not in CATEGORIES:
                continue
            group = IdeaGroupInfo(
                key,
                str(block["category"]),
                bonus=_effects(block.get("bonus")),
                trigger=block["trigger"] if isinstance(block.get("trigger"), dict) else {},
            )
            for name, value in block.items():
                if name not in _META and isinstance(value, dict):
                    group.ideas.append(Idea(name, _effects(value)))
            found[key] = group
    return found


def _effects(block: Any) -> dict[str, float]:
    """A block's modifiers: numbers, and ``yes`` as 1 (``cb_on_religious_enemies``)."""
    if not isinstance(block, dict):
        return {}
    found = {}
    for key, value in block.items():
        if isinstance(value, bool):
            if value:
                found[key] = 1.0
        elif isinstance(value, int | float):
            found[key] = float(value)
    return found
