"""A country's estates and its forts, for ``get_estates`` and ``get_budget`` (D-096).

The save keeps each estate's loyalty, land share (``territory``) and granted privileges;
the crown land is what the estates do not hold. Influence is summed by the game from
modifiers and is not in the save, so the report gives loyalty and land, which the
game's rules turn on: below 30% crown land the crown loses authority, an estate below 30
loyalty is disloyal, and seizing land costs every estate loyalty.

Forts cost maintenance every month; one whose neighbours are all the country's own (or
its subjects' or allies') protects nothing in peacetime, and mothballing it saves its
upkeep. With the map files the report says which forts are inland in that sense.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from chancellor.context.act import _estates, _granted, privilege_name
from chancellor.context.campaign import Campaign, as_list

LOW_CROWN_LAND = 30.0
DISLOYAL = 30.0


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
) -> list[EstateView]:
    """The country's estates, with their privileges (granted, and the rest with ``rules``).

    Args:
        campaign: The loaded save.
        tag: The country.
        rules: The estates' privileges from the game files (``game.estates``).
        possible: Whether a privilege's conditions hold for the country (``None`` when
            they cannot be checked); privileges ruled out are counted, not listed (D-098).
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
        found.append(view)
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


def render_estates(campaign: Campaign, tag: str, estates: list[EstateView], listed: int = 8) -> str:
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
    lines.append(
        "_Privileges are checked against their conditions in the game files; [?] marks "
        "one with a condition that could not be checked (the estates' screen greys it out "
        "if it fails). Influence is not in the save. To act: prepare_action "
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
