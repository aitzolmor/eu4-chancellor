"""Military quality: what a regiment is worth, not only how many there are (D-092).

War decisions counted regiments. The user asked for discipline, army tradition, siege
ability and the like to count too. The save keeps army tradition, professionalism and the
military technology level; the rest is summed here from the game files
(:class:`chancellor.game.military_rules.MilitaryRules`), the way the game does:

* **discipline**: 100% plus ideas, policies, advisors (the commandant) and modifiers;
* **morale**: the technology's land morale times (1 + land morale from ideas, army
  tradition, modifiers);
* **military tactics**: the technology's tactics times discipline;
* **siege ability**, **fire and shock damage** and **unit power** (infantry, cavalry,
  artillery): summed, army tradition and professionalism scaled by their values;
* **the best general**: the leader with the most pips.

:attr:`Quality.strength` folds them into one factor per regiment, so two sides compare
as ``regiments × strength``. Since D-104 the sums include the country's government
reforms, its estates' privileges, its age abilities and its religion, the best general's
trait, and the strength weighs the pips of the country's current unit types and the
damage its regiments take. Terrain, rivers and the enemy's units are not counted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from chancellor.context.campaign import Campaign, as_list
from chancellor.context.country_effects import country_effects
from chancellor.context.power import _history_records, _id
from chancellor.game.military_rules import MILITARY_STATS as _MILITARY
from chancellor.game.military_rules import MilitaryRules

# A regiment's weight in an army by kind, for the unit power bonuses.
UNIT_SHARES = {"infantry_power": 0.6, "cavalry_power": 0.25, "artillery_power": 0.15}
GENERAL_PIP = 0.03  # strength per fire or shock pip of the best general (an estimate)
BASE_TACTICS = 0.5  # the game's tooltip: «Base: 0.50» before technology (D-109)
UNIT_PIP = 0.02  # strength per pip of the country's unit types (an estimate; D-104)
_UNIT_KINDS = {"infantry": "infantry_power", "cavalry": "cavalry_power",
               "artillery": "artillery_power"}  # fmt: skip


@dataclass
class General:
    """A general's pips."""

    name: str
    fire: int = 0
    shock: int = 0
    maneuver: int = 0
    siege: int = 0
    trait: str = ""

    @property
    def pips(self) -> int:
        """All four added."""
        return self.fire + self.shock + self.maneuver + self.siege


@dataclass
class Quality:
    """A country's military quality.

    Attributes:
        tag: The country.
        discipline: 1.0 is 100%.
        morale: Land morale (the technology's, raised by ideas, tradition, modifiers).
        tactics: Military tactics (the technology's, times discipline).
        siege_ability: 0.2 is +20%.
        stats: Every military stat summed (``infantry_power``, ``fire_damage``...).
        army_tradition: From the save, 0 to 100.
        professionalism: From the save, 0 to 1.
        mil_tech: The military technology level.
        general: The best general, if any.
        sources: Stat → where it comes from, ``(source, value)``.
    """

    tag: str
    discipline: float = 1.0
    morale: float = 0.0
    tactics: float = 0.0
    siege_ability: float = 0.0
    stats: dict[str, float] = field(default_factory=dict)
    army_tradition: float = 0.0
    professionalism: float = 0.0
    mil_tech: int = 0
    general: General | None = None
    sources: dict[str, list[tuple[str, float]]] = field(default_factory=dict)
    unit_pips: dict[str, int] = field(default_factory=dict)

    @property
    def strength(self) -> float:
        """What a regiment is worth, as one factor.

        Discipline, morale, fire and shock damage, unit power and the best general's
        fire and shock pips, multiplied.
        """
        damage = 1 + (self.stats.get("fire_damage", 0) + self.stats.get("shock_damage", 0)) / 2
        units = 1 + sum(self.stats.get(k, 0) * w for k, w in UNIT_SHARES.items())
        general = 1 + GENERAL_PIP * (
            (self.general.fire + self.general.shock) if self.general else 0
        )
        pips = 1 + UNIT_PIP * sum(
            self.unit_pips.get(kind, 0) * UNIT_SHARES[stat] for kind, stat in _UNIT_KINDS.items()
        )
        taken = (
            self.stats.get("fire_damage_received", 0)
            + self.stats.get("shock_damage_received", 0)
            + self.stats.get("morale_damage_received", 0)
        )
        resilience = 1 - taken / 4  # less damage taken is worth more (received is negative)
        return (
            self.discipline * max(self.morale, 0.1) * damage * units * general * pips * resilience
        )


def military_quality(
    campaign: Campaign,
    tag: str,
    rules: MilitaryRules,
    *,
    advisor_types: list[str] | None = None,
    modifiers: Any = None,
) -> Quality:
    """Sum a country's military quality from its save and the game files.

    Args:
        campaign: The loaded save.
        tag: The country.
        rules: The game's military rules.
        advisor_types: The hired advisors' types (``commandant``...), when known.
        modifiers: The game's modifier definitions (``ModifierLibrary``), for the
            country's active modifiers.
    """
    country = campaign.country(tag) or {}
    level = int((country.get("technology") or {}).get("mil_tech", 0) or 0)
    tradition = float(country.get("army_tradition") or 0.0)
    professionalism = float(country.get("army_professionalism") or 0.0)
    quality = Quality(
        tag, army_tradition=tradition, professionalism=professionalism, mil_tech=level
    )
    totals: dict[str, float] = {}
    sources = country_effects(
        campaign, tag, rules, advisor_types=advisor_types, modifiers=modifiers
    )
    general = best_general(country)
    if general is not None and general.trait in rules.personalities:
        sources.append((f"{general.name}'s trait", rules.personalities[general.trait]))
    for name, effects in sources:
        for stat in _MILITARY:
            value = effects.get(stat, 0.0)
            if value:
                totals[stat] = totals.get(stat, 0.0) + value
                quality.sources.setdefault(stat, []).append((name, round(value, 4)))
    units = country.get("sub_unit") or {}
    if isinstance(units, dict):
        quality.unit_pips = {
            kind: rules.unit_pips[str(units[kind])]
            for kind in _UNIT_KINDS
            if str(units.get(kind)) in rules.unit_pips
        }

    base_morale = sum(rules.tech_morale[: level + 1])
    base_tactics = sum(rules.tech_tactics[: level + 1])
    quality.discipline = 1.0 + totals.get("discipline", 0.0)
    quality.morale = base_morale * (1.0 + totals.get("land_morale", 0.0))
    tactics = BASE_TACTICS + base_tactics + totals.get("military_tactics", 0.0)
    quality.tactics = tactics * quality.discipline
    quality.siege_ability = totals.get("siege_ability", 0.0)
    quality.stats = totals
    quality.general = general
    return quality


def best_general(country: dict[str, Any]) -> General | None:
    """The country's general with the most pips."""
    wanted = {_id(ref) for ref in as_list(country.get("leader"))} - {None}
    best = None
    for record in _history_records(country, "leader", wanted):
        if record.get("type") != "general":
            continue
        general = General(
            str(record.get("name", "?")),
            *(int(record.get(k, 0) or 0) for k in ("fire", "shock", "maneuver", "siege")),
            trait=str(record.get("personality") or ""),
        )
        if best is None or general.pips > best.pips:
            best = general
    return best


def side_strength(qualities: list[Quality], regiments: list[int]) -> float:
    """A side's strength per regiment, weighted by each country's regiments."""
    total = sum(regiments)
    if not total:
        return 1.0
    return sum(q.strength * r for q, r in zip(qualities, regiments, strict=True)) / total


def describe(quality: Quality) -> str:
    """One line: ``discipline 105%, morale 3.4, tactics 1.1, siege +25%, ...``."""
    parts = [
        f"discipline {quality.discipline:.0%}",
        f"morale {quality.morale:.2f}",
        f"tactics {quality.tactics:.2f}",
        f"siege {quality.siege_ability:+.0%}",
        f"army tradition {quality.army_tradition:.0f}",
        f"mil tech {quality.mil_tech}",
    ]
    for stat, label in (
        ("infantry_power", "infantry"),
        ("cavalry_power", "cavalry"),
        ("artillery_power", "artillery"),
    ):
        if quality.stats.get(stat):
            parts.append(f"{label} {quality.stats[stat]:+.0%}")
    if quality.unit_pips:
        pips = "/".join(str(quality.unit_pips.get(k, 0)) for k in _UNIT_KINDS)
        parts.append(f"unit pips {pips} (inf/cav/art)")
    if quality.general:
        g = quality.general
        parts.append(f"best general {g.name} ({g.fire}/{g.shock}/{g.maneuver}/{g.siege})")
    return ", ".join(parts)
