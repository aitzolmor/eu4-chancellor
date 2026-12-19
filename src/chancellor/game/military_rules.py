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

Event modifiers come from :class:`chancellor.game.modifiers.ModifierLibrary`. Since D-104
also:

* ``common/government_reforms``: each reform's ``modifiers``;
* ``common/estate_privileges``: each privilege's ``benefits``;
* ``common/ages``: each age ability's ``modifier``;
* ``common/religions``: each religion's ``country`` modifiers;
* ``common/leader_personalities``: each general's trait;
* ``common/units``: each unit type's pips (offensive and defensive morale, fire, shock).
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
    "defensiveness",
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
    "morale_damage",
    "morale_damage_received",
)
_PIPS = ("offensive_morale", "defensive_morale", "offensive_fire", "defensive_fire",
         "offensive_shock", "defensive_shock")  # fmt: skip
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
        reforms: Government reform → its modifiers (D-104).
        privileges: Estate privilege → its benefits.
        age_abilities: Age ability → its modifier.
        religions: Religion → the modifiers it gives a country.
        personalities: General's trait → its effects.
        unit_pips: Unit type → its pips (offensive and defensive morale, fire, shock).
        absolutism: The ``absolutism`` static modifier at 100 absolutism (D-105).
        statics: Every static modifier (``prestige``, ``power_projection``,
            ``legitimacy``, ``over_extension``, ``member_in_hre``...), at full value (D-109).
        privilege_conditions: Estate privilege → its ``conditional_modifier`` blocks,
            ``(trigger, effects)``: «Religious diplomats» gives its +1 diplomatic
            reputation that way.
    """

    tech_morale: list[float] = field(default_factory=list)
    tech_tactics: list[float] = field(default_factory=list)
    ideas: dict[str, IdeaGroup] = field(default_factory=dict)
    policies: dict[str, Effects] = field(default_factory=dict)
    advisors: dict[str, Effects] = field(default_factory=dict)
    tradition: Effects = field(default_factory=dict)
    professionalism: Effects = field(default_factory=dict)
    reforms: dict[str, Effects] = field(default_factory=dict)
    privileges: dict[str, Effects] = field(default_factory=dict)
    age_abilities: dict[str, Effects] = field(default_factory=dict)
    religions: dict[str, Effects] = field(default_factory=dict)
    personalities: dict[str, Effects] = field(default_factory=dict)
    unit_pips: dict[str, int] = field(default_factory=dict)
    absolutism: Effects = field(default_factory=dict)
    statics: dict[str, Effects] = field(default_factory=dict)
    privilege_conditions: dict[str, list[tuple[dict[str, Any], Effects]]] = field(
        default_factory=dict
    )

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
            common / "government_reforms",
            common / "estate_privileges",
            common / "ages",
            common / "religions",
            common / "leader_personalities",
            common / "units",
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
            if isinstance(document.get("absolutism"), dict):
                rules.absolutism = _effects(document["absolutism"], set())
            for key, block in document.items():
                if isinstance(block, dict):
                    rules.statics[key] = _effects(block, set())
        for document in _documents(common / "government_reforms"):
            for key, block in document.items():
                if isinstance(block, dict) and isinstance(block.get("modifiers"), dict):
                    rules.reforms[key] = _effects(block["modifiers"], set())
        for document in _documents(common / "estate_privileges"):
            for key, block in document.items():
                if not isinstance(block, dict):
                    continue
                # Benefits and penalties alike: «Control over monetary policy» costs +5%
                # technology (its penalty), as the game's tooltip showed (D-109).
                found: Effects = {}
                for part in ("benefits", "penalties"):
                    for stat, value in _effects(block.get(part) or {}, set()).items():
                        found[stat] = found.get(stat, 0.0) + value
                if found:
                    rules.privileges[key] = found
                conditional = [
                    (part.get("trigger") or {}, _effects(part.get("modifier") or {}, set()))
                    for part in get_all(block, "conditional_modifier")
                    if isinstance(part, dict) and isinstance(part.get("modifier"), dict)
                ]
                conditional = [(t, e) for t, e in conditional if e and isinstance(t, dict)]
                if conditional:
                    rules.privilege_conditions[key] = conditional
        for document in _documents(common / "ages"):
            for age in document.values():
                abilities = age.get("abilities") if isinstance(age, dict) else None
                for key, block in (abilities or {}).items() if isinstance(abilities, dict) else []:
                    if isinstance(block, dict) and isinstance(block.get("modifier"), dict):
                        rules.age_abilities[key] = _effects(block["modifier"], set())
        for document in _documents(common / "religions"):
            for group in document.values():
                for key, block in group.items() if isinstance(group, dict) else []:
                    if isinstance(block, dict) and isinstance(block.get("country"), dict):
                        rules.religions[key] = _effects(block["country"], set())
        for document in _documents(common / "leader_personalities"):
            for key, block in document.items():
                if isinstance(block, dict):
                    rules.personalities[key] = _effects(block, set())
        units = common / "units"
        for path in sorted(units.glob("*.txt")) if units.is_dir() else []:
            block = parse(_decode(path.read_bytes()))
            if any(p in block for p in _PIPS):
                rules.unit_pips[path.stem] = int(sum(_number(block.get(p)) for p in _PIPS))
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
