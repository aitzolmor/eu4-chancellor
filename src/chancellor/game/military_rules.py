"""What raises an army's quality, from the game files (D-092).

The save keeps army tradition, professionalism and the military technology level, but
not discipline, morale or siege ability: the game sums them from modifiers. These are the
sources this reads, each as ``stat → value`` (``discipline = 0.05`` is +5%):

* ``common/technologies/mil.txt``: per level, the absolute land morale and military
  tactics it adds (summed up to the country's level);
* ``common/ideas``: each idea group's ``start``, its ideas in order and its ``bonus``
  (national ideas and idea groups alike);
* ``common/policies``: each policy's effects;
* ``common/advisortypes``: each advisor type's flat effects (``commandant`` gives
  discipline);
* ``common/static_modifiers``: ``army_tradition`` (at 100 tradition, scaled down with
  it) and ``high_army_professionalism`` (scaled by professionalism).

Event modifiers come from :class:`chancellor.game.modifiers.ModifierLibrary`. Government
reforms, estate privileges, age abilities and religion are not read.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from chancellor.game.cache import cached
from chancellor.game.modifiers import _decode
from chancellor.save.parser import get_all, parse

# The stats that make an army: what the military quality adds up (D-092).
MILITARY_STATS = (
    "discipline",
    "land_morale",
    "siege_ability",
    "infantry_power",
    "cavalry_power",
    "artillery_power",
    "fire_damage",
    "shock_damage",
    "fire_damage_received",
    "shock_damage_received",
    "military_tactics",
    "leader_land_fire",
    "leader_land_shock",
    "leader_siege",
)
_IDEA_META = {"start", "bonus", "trigger", "free", "category", "ai_will_do", "important"}
_POLICY_META = {"monarch_power", "potential", "allow", "effect", "removed_effect", "ai_will_do"}

Effects = dict[str, float]


@dataclass
class IdeaGroup:
    """An idea group: what it gives at the start, each idea in order, and when complete."""

    start: Effects = field(default_factory=dict)
    ideas: list[Effects] = field(default_factory=list)
    bonus: Effects = field(default_factory=dict)


@dataclass
class MilitaryRules:
    """Everything :mod:`chancellor.context.military` adds up.

    Attributes:
        tech_morale: Per military technology level, the land morale it adds (absolute).
        tech_tactics: Per level, the military tactics it adds (absolute).
        ideas: Idea group (and national ideas) key → its effects.
        policies: Policy key → its effects.
        advisors: Advisor type → its flat effects.
        tradition: ``army_tradition`` static effects at 100 tradition.
        professionalism: ``high_army_professionalism`` effects at full professionalism.
    """

    tech_morale: list[float] = field(default_factory=list)
    tech_tactics: list[float] = field(default_factory=list)
    ideas: dict[str, IdeaGroup] = field(default_factory=dict)
    policies: dict[str, Effects] = field(default_factory=dict)
    advisors: dict[str, Effects] = field(default_factory=dict)
    tradition: Effects = field(default_factory=dict)
    professionalism: Effects = field(default_factory=dict)

    @classmethod
    def load(cls, game_dir: Path) -> MilitaryRules:
        """Load from the game installation, reusing the on-disk cache when possible."""
        common = game_dir / "common"
        sources = [
            common / "technologies",
            common / "ideas",
            common / "policies",
            common / "advisortypes",
            common / "static_modifiers",
        ]
        return cached("military_rules", sources, lambda: cls.parse_game(game_dir))

    @classmethod
    def parse_game(cls, game_dir: Path) -> MilitaryRules:
        """Read the game files (empty parts where a folder is missing)."""
        common = game_dir / "common"
        rules = cls()
        mil = common / "technologies" / "mil.txt"
        if mil.is_file():
            for block in get_all(parse(_decode(mil.read_bytes())), "technology"):
                block = block if isinstance(block, dict) else {}
                rules.tech_morale.append(_number(block.get("land_morale")))
                rules.tech_tactics.append(_number(block.get("military_tactics")))
        for document in _documents(common / "ideas"):
            for key, block in document.items():
                if isinstance(block, dict) and ("start" in block or "bonus" in block):
                    rules.ideas[key] = _idea_group(block)
        for document in _documents(common / "policies"):
            for key, block in document.items():
                if isinstance(block, dict):
                    rules.policies[key] = _effects(block, _POLICY_META)
        for document in _documents(common / "advisortypes"):
            for key, block in document.items():
                if isinstance(block, dict):
                    rules.advisors[key] = _effects(block, set())
        for document in _documents(common / "static_modifiers"):
            if isinstance(document.get("army_tradition"), dict):
                rules.tradition = _effects(document["army_tradition"], set())
            if isinstance(document.get("high_army_professionalism"), dict):
                rules.professionalism = _effects(document["high_army_professionalism"], set())
        return rules


def _documents(folder: Path) -> list[dict[str, Any]]:
    return (
        [parse(_decode(path.read_bytes())) for path in sorted(folder.glob("*.txt"))]
        if folder.is_dir()
        else []
    )


def _idea_group(block: dict[str, Any]) -> IdeaGroup:
    group = IdeaGroup(
        start=_effects(block.get("start") or {}, set()),
        bonus=_effects(block.get("bonus") or {}, set()),
    )
    for key, value in block.items():
        if key not in _IDEA_META and isinstance(value, dict):
            group.ideas.append(_effects(value, set()))
    return group


def _effects(block: Any, meta: set[str]) -> Effects:
    """The block's numeric stats (nested blocks such as triggers are left out)."""
    if not isinstance(block, dict):
        return {}
    return {
        key: float(value)
        for key, value in block.items()
        if key not in meta and isinstance(value, int | float) and not isinstance(value, bool)
    }


def _number(value: Any) -> float:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0.0


def parse_military_files(game_dir: Path) -> MilitaryRules:
    """The military rules from a game folder, without the cache (for tests and tools)."""
    return MilitaryRules.parse_game(game_dir)
