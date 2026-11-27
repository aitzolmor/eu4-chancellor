"""Everything that modifies a country, source by source (D-105).

The game sums a country's modifiers from many places; the save keeps where each comes
from (the ideas taken, the policies, the advisors, the reforms, the estates' privileges,
the age abilities, the religion, the active modifiers, army tradition, professionalism,
absolutism) but not the sums. :func:`country_effects` lists each source with its
modifiers, read from the game files (``game.military_rules``, which reads them all); a
caller sums the stats it needs with :func:`total`. Military quality (D-092, D-104),
technology costs and administrative efficiency (D-105) use it.
"""

from __future__ import annotations

from typing import Any

from chancellor.context.campaign import Campaign, as_list
from chancellor.game.military_rules import MilitaryRules
from chancellor.save.parser import get_all

Source = tuple[str, dict[str, float]]


def country_effects(
    campaign: Campaign,
    tag: str,
    rules: MilitaryRules,
    *,
    advisor_types: list[str] | None = None,
    modifiers: Any = None,
) -> list[Source]:
    """Each source of the country's modifiers, ``(name, effects)``, scaled where it scales.

    Args:
        campaign: The loaded save.
        tag: The country.
        rules: The modifiers of ideas, policies, reforms... from the game files.
        advisor_types: The hired advisors' types (``commandant``...), when known.
        modifiers: The game's modifier definitions (``ModifierLibrary``), for the
            country's active modifiers; ``None`` leaves them out.
    """
    country = campaign.country(tag) or {}
    found: list[Source] = []

    def add(name: str, effects: dict[str, float], scale: float = 1.0) -> None:
        if effects and scale:
            found.append((name, {k: v * scale for k, v in effects.items()}))

    for group, taken in (country.get("active_idea_groups") or {}).items():
        ideas = rules.ideas.get(group)
        if ideas is None or not isinstance(taken, int | float):
            continue
        name = campaign.loc.get(group, "") or group
        add(f"{name} (traditions)", ideas.start)
        for index, idea in enumerate(ideas.ideas[: int(taken)]):
            add(f"{name} ({index + 1})", idea)
        if ideas.ideas and int(taken) >= len(ideas.ideas):
            add(f"{name} (complete)", ideas.bonus)
    for entry in get_all(country, "active_policy"):
        policy = entry.get("policy") if isinstance(entry, dict) else entry
        if isinstance(policy, str) and policy in rules.policies:
            add(f"policy {campaign.loc.get(policy, '') or policy}", rules.policies[policy])
    for kind in advisor_types or []:
        if kind in rules.advisors:
            add(f"advisor ({kind.replace('_', ' ')})", rules.advisors[kind])
    if modifiers is not None:
        for entry in get_all(country, "modifier"):
            name = entry.get("modifier") if isinstance(entry, dict) else None
            if isinstance(name, str):
                effects = modifiers.effects(name)
                if effects:
                    add(campaign.text(name), dict(effects))
    tradition = float(country.get("army_tradition") or 0.0)
    professionalism = float(country.get("army_professionalism") or 0.0)
    absolutism = float(country.get("absolutism") or 0.0)
    add(f"army tradition {tradition:.0f}", rules.tradition, tradition / 100)
    add(f"professionalism {professionalism:.0%}", rules.professionalism, professionalism)
    add(f"absolutism {absolutism:.0f}", rules.absolutism, absolutism / 100)
    reforms = ((country.get("government") or {}).get("reform_stack") or {}).get("reforms")
    for reform in as_list(reforms):
        if str(reform) in rules.reforms:
            add(f"reform {campaign.loc.get(str(reform), '') or reform}", rules.reforms[str(reform)])
    for estate in get_all(country, "estate"):
        for item in as_list(estate.get("granted_privileges") if isinstance(estate, dict) else None):
            key = str(item[0]) if isinstance(item, list) and item else str(item)
            if key in rules.privileges:
                add(f"privilege {key}", rules.privileges[key])
    for ability in get_all(country, "active_age_ability"):
        if isinstance(ability, str) and ability in rules.age_abilities:
            name = campaign.loc.get(ability, "") or ability
            add(f"age ability {name}", rules.age_abilities[ability])
    religion = country.get("religion")
    if isinstance(religion, str) and religion in rules.religions:
        add(f"religion {campaign.loc.get(religion, '') or religion}", rules.religions[religion])
    return found


def total(sources: list[Source], *stats: str) -> tuple[float, list[tuple[str, float]]]:
    """The sum of ``stats`` over the sources, and each source's share of it."""
    parts = []
    for name, effects in sources:
        share = sum(effects.get(stat, 0.0) for stat in stats)
        if share:
            parts.append((name, round(share, 4)))
    return sum(share for _, share in parts), parts
