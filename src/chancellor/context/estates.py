"""A country's estates and its forts, for ``get_estates`` and ``get_budget`` (D-096).

The save keeps each estate's loyalty, land share (``territory``) and granted privileges;
the crown land is what the estates do not hold. Below 30% crown land the crown loses
authority, an estate below 30 loyalty is disloyal, and seizing land costs every estate
loyalty.

Influence is not in the save as a total (D-115): it is the estate's base influence,
0.5 a percent of its land, its privileges, the save's temporary modifiers (a summoned
diet...), its conditional influence from the game files when the condition holds, and
the country's ``<estate>_influence_modifier``. An estate at 100 influence or more can
start its disaster when also loyal enough to grab power. The crown land interactions
(sale of titles, summon the diet, seize land) have a five-year cooldown the save keeps.

Forts cost maintenance every month; one whose neighbours are all the country's own (or
its subjects' or allies') protects nothing in peacetime, and mothballing it saves its
upkeep. With the map files the report says which forts are inland in that sense.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from chancellor.context.act import _estates, _granted, privilege_name
from chancellor.context.autonomy import add_months
from chancellor.context.campaign import Campaign, _date_key, as_list
from chancellor.save.parser import get_all

LOW_CROWN_LAND = 30.0
DISLOYAL = 30.0
INFLUENCE_PER_LAND = 0.5  # ESTATE_INFLUENCE_PER_DEV: a percent of land
DANGEROUS = 100.0  # ESTATE_DANGER_THRESHOLD
HIGH_INFLUENCE = 80.0  # worth a warning before it gets there
# The estates' names in modifiers (``nobles_influence_modifier``...).
MODIFIER_NAMES = {"estate_church": "clergy"}
INTERACTION_NAMES = {
    "sale_of_titles": "Sale of titles (crown land for ducats)",
    "summon_the_diet": "Summon the diet (an estate agenda)",
    "seize_land": "Seize land (crown land; every estate loses loyalty)",
}


@dataclass
class EstateView:
    """One estate of the country."""

    key: str
    name: str
    loyalty: float
    land: float
    granted: list[tuple[str, str]] = field(default_factory=list)  # (key, name)
    # (key, name, land share, whether its conditions hold: None when unknown)
    available: list[tuple[str, str, float, bool | None]] = field(default_factory=list)
    ruled_out: int = 0  # privileges whose conditions do not hold now (D-098)
    influence: float | None = None  # None without the game files (D-115)
    influence_parts: list[tuple[str, float]] = field(default_factory=list)
    unknown_conditions: int = 0  # conditional influence that could not be checked


@dataclass
class InteractionView:
    """One crown land interaction and when it can be used."""

    key: str
    name: str
    last_used: str | None
    ready_on: str | None  # None: it can be used now (cooldown over)
    possible: bool | None  # its conditions now (None: unknown)


@dataclass
class Fort:
    """One fort of the country."""

    province: int
    name: str
    building: str
    mothballed: bool
    inland: bool | None  # None without the map files


def estates_of(
    campaign: Campaign,
    tag: str,
    rules: Any = None,
    possible: Callable[[Any], bool | None] | None = None,
    condition: Callable[[Any], bool | None] | None = None,
    effects: dict[str, float] | None = None,
) -> list[EstateView]:
    """The country's estates, with their privileges (granted, and the rest with ``rules``).

    Args:
        campaign: The loaded save.
        tag: The country.
        rules: The estates' privileges from the game files (``game.estates``).
        possible: Whether a privilege's conditions hold for the country (``None`` when
            they cannot be checked); privileges ruled out are counted, not listed (D-098).
        condition: Whether a trigger holds for the country, for conditional influence.
        effects: The country's summed modifiers (``nobles_influence_modifier``...).
    """
    found = []
    for estate in _estates(campaign.country(tag) or {}):
        key = str(estate.get("type") or "")
        granted = _granted(estate)
        view = EstateView(
            key,
            campaign.loc.get(key, "") or key,
            float(estate.get("loyalty") or 0),
            float(estate.get("territory") or 0),
            [(p, privilege_name(campaign, p, key)) for p in granted],
        )
        if rules is not None:
            for privilege in rules.estates.get(key, []):
                if privilege not in granted and privilege in rules.privileges:
                    data = rules.privileges[privilege]
                    holds = possible(data) if possible is not None else None
                    if holds is False:
                        view.ruled_out += 1
                        continue
                    name = privilege_name(campaign, privilege, key)
                    view.available.append((privilege, name, data.land_share, holds))
            _influence(view, estate, granted, rules, condition, effects or {})
        found.append(view)
    return found


def _influence(
    view: EstateView,
    estate: dict[str, Any],
    granted: list[str],
    rules: Any,
    holds: Callable[[Any], bool | None] | None,
    effects: dict[str, float],
) -> None:
    """Sum an estate's influence from what the save and the game files give (D-115)."""
    key = view.key
    parts: list[tuple[str, float]] = [("base", rules.base_influence.get(key, 0.0))]
    land = view.land * INFLUENCE_PER_LAND * rules.land_weight.get(key, 1.0)
    parts.append(("land", land))
    privileges = sum(rules.privileges[p].influence * 100 for p in granted if p in rules.privileges)
    if privileges:
        parts.append(("privileges", privileges))
    temporary = sum(
        float(m.get("value") or 0)
        for m in get_all(estate, "influence_modifier")
        if isinstance(m, dict)
    )
    if temporary:
        parts.append(("events and diets", temporary))
    for rule in rules.influence_rules.get(key, []):
        truth = holds(rule.trigger) if holds is not None else None
        if truth is None:
            view.unknown_conditions += 1
        elif truth:
            parts.append((rule.desc or "conditions", rule.influence))
    short = MODIFIER_NAMES.get(key, key.removeprefix("estate_"))
    modifier = effects.get(f"{short}_influence_modifier", 0.0) + effects.get(
        "all_estate_influence_modifier", 0.0
    )
    if modifier:
        parts.append(("ideas, policies and other modifiers", modifier * 100))
    view.influence_parts = [(name, round(value, 1)) for name, value in parts if value]
    view.influence = round(sum(value for _name, value in parts), 1)


def interactions_of(
    campaign: Campaign,
    tag: str,
    rules: Any,
    holds: Callable[[Any], bool | None] | None = None,
) -> list[InteractionView]:
    """The crown land interactions, when each was last used and when it can be again."""
    country = campaign.country(tag) or {}
    last: dict[int, str] = {}
    for item in as_list(country.get("interactions_last_used")):
        values = (
            item
            if isinstance(item, list)
            else list(item.values())
            if isinstance(item, dict)
            else []
        )
        if len(values) >= 2 and isinstance(values[0], int | float):
            last[int(values[0])] = str(values[1])
    found = []
    for interaction in rules.interactions:
        used = last.get(interaction.index)
        ready = add_months(used, interaction.cooldown_months) if used else None
        if ready is not None and _date_key(ready) <= _date_key(campaign.date):
            ready = None
        possible = holds(interaction.trigger) if holds is not None and interaction.trigger else None
        found.append(
            InteractionView(
                interaction.key,
                INTERACTION_NAMES.get(interaction.key, interaction.key.replace("_", " ")),
                used,
                ready,
                possible,
            )
        )
    return found


def forts_of(campaign: Campaign, tag: str, province_map: Any = None) -> list[Fort]:
    """The country's forts, mothballed or not, and whether each is inland."""
    country = campaign.country(tag) or {}
    friends = {tag, *as_list(country.get("subjects")), *as_list(country.get("allies"))}
    owners = campaign.province_owners
    found = []
    for province in as_list(country.get("owned_provinces")):
        data = campaign.province(province) or {}
        building = next(
            (str(b) for b in data.get("buildings") or {} if str(b).startswith("fort_")), ""
        )
        if not building or not isinstance(province, int):
            continue
        inland = None
        if province_map is not None and province_map.neighbours.get(province):
            land = [n for n in province_map.neighbours[province] if province_map.is_land(n)]
            inland = all(owners.get(n) in friends for n in land) and not province_map.coastal(
                province
            )
        found.append(
            Fort(
                province,
                str(data.get("name") or campaign.loc.province(province)),
                building,
                "mothball_status" in data,
                inland,
            )
        )
    return found


def render_estates(
    campaign: Campaign,
    tag: str,
    estates: list[EstateView],
    listed: int = 8,
    interactions: list[InteractionView] | None = None,
) -> str:
    """Markdown for ``get_estates``."""
    lines = [f"# Estates: {campaign.label(tag)}, {campaign.date}", ""]
    if not estates:
        return "\n".join([*lines, "No estates (the government has none)."]) + "\n"
    crown = max(100.0 - sum(e.land for e in estates), 0.0)
    warning = (
        f" (below {LOW_CROWN_LAND:.0f}%: the crown loses authority)"
        if crown < LOW_CROWN_LAND
        else ""
    )
    lines += [f"- Crown land: {crown:.0f}%{warning}", ""]
    for estate in estates:
        mood = " — disloyal" if estate.loyalty < DISLOYAL else ""
        lines += [
            f"## {estate.name} (`{estate.key}`)",
            "",
            f"- Loyalty {estate.loyalty:.0f}%{mood}; land {estate.land:.0f}%",
        ]
        if estate.influence is not None:
            parts = ", ".join(f"{name} {value:+.0f}" for name, value in estate.influence_parts)
            danger = ""
            if estate.influence >= DANGEROUS:
                danger = " — **dangerous**: at 100+ it can take over (its disaster)"
            elif estate.influence >= HIGH_INFLUENCE:
                danger = " — high: keep it below 100"
            unknown = (
                f"; {estate.unknown_conditions} conditions not checked"
                if estate.unknown_conditions
                else ""
            )
            lines.append(f"- Influence about {estate.influence:.0f}%{danger} ({parts}{unknown})")
        if estate.granted:
            lines.append(
                "- Granted: " + "; ".join(f"{name} (`{key}`)" for key, name in estate.granted)
            )
        if estate.available:
            shown = sorted(estate.available, key=lambda p: p[3] is not True)[:listed]
            lines.append(
                "- Can be granted: "
                + "; ".join(
                    f"{name} (`{key}`{f', {share:+.0f}% land' if share else ''})"
                    + (" [?]" if holds is None else "")
                    for key, name, share, holds in shown
                )
                + (
                    f"; {len(estate.available) - listed} more"
                    if len(estate.available) > listed
                    else ""
                )
            )
        if estate.ruled_out:
            lines.append(f"- {estate.ruled_out} more whose conditions do not hold now")
        lines.append("")
    if interactions:
        lines += ["## Crown land interactions", ""]
        for item in interactions:
            when = f"used {item.last_used}" if item.last_used else "never used"
            if item.ready_on:
                state = f"on cooldown until {item.ready_on}"
            elif item.possible is False:
                state = "its conditions do not hold now"
            else:
                state = "can be used now" + (" [?]" if item.possible is None else "")
            lines.append(f"- {item.name}: {state} ({when})")
        lines.append("")
    lines.append(
        "_Privileges are checked against their conditions in the game files; [?] marks "
        "one with a condition that could not be checked (the estates' screen greys it out "
        "if it fails). Influence is summed from the game's rules (base, land, privileges, "
        "modifiers), not read from the screen. To act: prepare_action "
        "grant_privilege or revoke_privilege (the privilege's key), seize_land (every "
        "estate loses land and loyalty)._"
    )
    return "\n".join(lines) + "\n"


def render_forts(campaign: Campaign, forts: list[Fort]) -> str:
    """A ``## Forts`` section for ``get_budget``."""
    if not forts:
        return ""
    active = [f for f in forts if not f.mothballed]
    lines = [
        "",
        f"## Forts ({len(forts)}; {len(forts) - len(active)} mothballed)",
        "",
    ]
    for fort in forts:
        state = "mothballed" if fort.mothballed else "active"
        where = (
            " — inland: mothball it at peace to save its upkeep"
            if fort.inland and not fort.mothballed
            else ""
        )
        lines.append(
            f"- {fort.name} ({fort.province}): {fort.building.replace('fort_', '')}, {state}{where}"
        )
    lines.append(
        "\n_A mothballed fort has no garrison: reactivate it before a war reaches it "
        "(prepare_action mothball_fort / reactivate_fort)._"
    )
    return "\n".join(lines) + "\n"
