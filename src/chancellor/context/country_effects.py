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

from collections.abc import Callable
from typing import Any

from chancellor.context.campaign import Campaign, as_list
from chancellor.game.military_rules import MilitaryRules
from chancellor.save.parser import LazyBlock, get_all

Source = tuple[str, dict[str, float]]


def country_effects(
    campaign: Campaign,
    tag: str,
    rules: MilitaryRules,
    *,
    advisor_types: list[str] | None = None,
    modifiers: Any = None,
    imperial: Any = None,
    holds: Callable[[dict[str, Any]], bool | None] | None = None,
) -> list[Source]:
    """Each source of the country's modifiers, ``(name, effects)``, scaled where it scales.

    Args:
        campaign: The loaded save.
        tag: The country.
        rules: The modifiers of ideas, policies, reforms... from the game files.
        advisor_types: The hired advisors' types (``commandant``...), when known.
        modifiers: The game's modifier definitions (``ModifierLibrary``), for the
            country's active modifiers; ``None`` leaves them out.
        imperial: The imperial reforms (``ImperialReformLibrary``): the passed ones'
            modifiers for the Emperor or the members (D-109).
        holds: Whether a trigger holds for the country, for privileges' conditional
            modifiers; ``None`` leaves them out.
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
    # Static modifiers scaled by the country's value, as the game's tooltips show (D-109).
    statics = rules.statics
    prestige = float(country.get("prestige") or 0.0)
    add(f"prestige {prestige:.0f}", statics.get("prestige", {}), prestige / 100)
    projection = float(country.get("current_power_projection") or 0.0)
    add(f"power projection {projection:.0f}", statics.get("power_projection", {}), projection / 100)
    legitimacy = country.get("legitimacy")
    if isinstance(legitimacy, int | float):
        # Around 50: 100 legitimacy gives half the static modifier (+1 diplomatic
        # reputation of its 2, as the game's tooltip showed; D-109).
        scale = (legitimacy - 50) / 100
        add(f"legitimacy {legitimacy:.0f}", statics.get("legitimacy", {}), scale)
    overextension = float(country.get("overextension_percentage") or 0.0)
    add(f"overextension {overextension:.0%}", statics.get("over_extension", {}), overextension)
    emperor = campaign.emperor == tag
    if campaign.in_hre(tag) and campaign.emperor is not None and not emperor:
        add("member of the Empire", statics.get("member_in_hre", {}))
    if imperial is not None and (emperor or campaign.in_hre(tag)):
        for reform in as_list(campaign.empire.get("passed_reform")):
            reform_rules = imperial.get(str(reform))
            if reform_rules is None:
                continue
            scopes = ("emperor", "all") if emperor else ("member", "all")
            effects = {
                stat: float(value)
                for scope in scopes
                for stat, value in reform_rules.modifiers.get(scope, [])
                if isinstance(value, int | float) and not isinstance(value, bool)
            }
            add(f"imperial reform {campaign.loc.get(str(reform), '') or reform}", effects)
    if _in_crusade(campaign, tag, country):
        # Not in the files: the game's tooltip showed «Cruzada +10%» land morale for a
        # Catholic country at war with the crusade's target (D-109).
        add("crusade", {"land_morale": 0.1})
    reforms = ((country.get("government") or {}).get("reform_stack") or {}).get("reforms")
    for reform in as_list(reforms):
        if str(reform) in rules.reforms:
            add(f"reform {campaign.loc.get(str(reform), '') or reform}", rules.reforms[str(reform)])
    for estate in get_all(country, "estate"):
        for item in as_list(estate.get("granted_privileges") if isinstance(estate, dict) else None):
            key = str(item[0]) if isinstance(item, list) and item else str(item)
            if key in rules.privileges:
                name = (campaign.loc.get(key, "") or key).split("$")[0].strip() or key
                add(f"privilege {name}", rules.privileges[key])
            for trigger, effects in rules.privilege_conditions.get(key, []) if holds else []:
                if holds(trigger) is True:
                    name = (campaign.loc.get(key, "") or key).split("$")[0].strip() or key
                    add(f"privilege {name}", effects)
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


def _in_crusade(campaign: Campaign, tag: str, country: dict[str, Any]) -> bool:
    """Whether a Catholic country is at war with the Pope's crusade target."""
    if country.get("religion") != "catholic":
        return False
    religions = campaign.gamestate.get("religion_instance_data")
    block = religions.parse() if isinstance(religions, LazyBlock) else religions
    catholic = block.get("catholic") if isinstance(block, dict) else None
    target = (
        catholic.get("papacy", {}).get("crusade_target") if isinstance(catholic, dict) else None
    )
    if not isinstance(target, str):
        return False
    return any(
        target in as_list(w.get("attackers")) + as_list(w.get("defenders"))
        and tag in as_list(w.get("attackers")) + as_list(w.get("defenders"))
        and (tag in as_list(w.get("attackers"))) != (target in as_list(w.get("attackers")))
        for w in campaign.wars_of(tag)
    )
