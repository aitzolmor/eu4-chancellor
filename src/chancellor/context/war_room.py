"""The war room: one war at a glance, for the panel's War tab (D-091).

The user wanted the panel to earn its place while at war: how each country on both sides
stands in armies and fleets, the war score, when to ask for peace and what it would
take, and the war's objectives in order: what to do now, then the sieges by priority with the
closest army. :func:`war_room` puts :mod:`chancellor.context.war_plan` and the armies into
plain values the page draws.
"""

from __future__ import annotations

import re
from typing import Any

from chancellor.context.armies import CATEGORIES, armies_of
from chancellor.context.campaign import Campaign
from chancellor.context.war_plan import HARSH_WINTER, WarPlan
from chancellor.save.parser import get_all

SHIP_KINDS = ("heavy_ship", "light_ship", "galley", "transport")
SIEGES_SHOWN = 8
# The plan's hints to Claude (tool names) mean nothing to the player reading the panel.
_TOOL_HINT = re.compile(r" \((?:get_\w+|prepare_action)[^)]*\)")


def forces(campaign: Campaign, tag: str, kinds: dict[str, str] | None = None) -> dict[str, Any]:
    """A country's land and sea forces: regiments by category, men, ships by kind."""
    armies = armies_of(campaign, tag, kinds)
    regiments = {c: sum(a.regiments.get(c, 0) for a in armies) for c in CATEGORIES}
    country = campaign.country(tag) or {}
    known = dict(kinds or {})
    sub_units = country.get("sub_unit") or {}
    if isinstance(sub_units, dict):
        for kind in SHIP_KINDS:
            if isinstance(sub_units.get(kind), str):
                known.setdefault(sub_units[kind], kind)
    ships = dict.fromkeys(SHIP_KINDS, 0)
    for navy in get_all(country, "navy"):
        if not isinstance(navy, dict):
            continue
        for ship in get_all(navy, "ship"):
            kind = known.get(str(ship.get("type"))) if isinstance(ship, dict) else None
            if kind in ships:
                ships[kind] += 1
    return {
        "tag": tag,
        "name": campaign.name(tag),
        **regiments,
        "regiments": sum(regiments.values()),
        "men": sum(a.men for a in armies),
        "ships": ships,
        "fleet": sum(ships.values()),
    }


def war_room(
    campaign: Campaign,
    plan: WarPlan,
    kinds: dict[str, str] | None = None,
    qualities: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One war for the War tab, as plain values.

    Args:
        campaign: The loaded save.
        plan: The war's plan.
        kinds: Unit type → category, from the game files.
        qualities: Each country's military quality (D-092), shown beside its forces.
    """
    war = plan.war
    score = plan.peace.score
    ours = [
        _with_quality(forces(campaign, t, kinds), qualities)
        for t in war.our_side
        if campaign.exists(t)
    ]
    theirs = [
        _with_quality(forces(campaign, t, kinds), qualities)
        for t in war.their_side
        if campaign.exists(t)
    ]
    advice = [_for_the_player(line) for line in plan.advice]
    sieges = []
    for siege in plan.sieges[:SIEGES_SHOWN]:
        closest = ""
        if siege.army:
            name, moves = siege.army
            closest = (
                f"{name}, already there"
                if moves == 0
                else f"{name}, {moves} move" + ("s" if moves != 1 else "")
            )
        elif siege.by_sea:
            closest = "by sea only"
        sieges.append(
            {
                "name": siege.name,
                "owner": campaign.name(siege.owner),
                "why": siege.why,
                "garrison": round(siege.garrison),
                "harsh_winter": siege.winter >= HARSH_WINTER,
                "closest": closest,
            }
        )
    return {
        "name": war.name,
        "side": war.side,
        "score": score,
        "score_source": plan.peace.source,
        "ask_peace": bool(plan.advice) and plan.advice[0].startswith("Ask for peace"),
        "covered": [
            {"name": d.name, "cost": round(d.cost), "war_goal": d.war_goal} for d in plan.covered
        ],
        "ours": ours,
        "theirs": theirs,
        "totals": {
            "ours": _total(ours),
            "theirs": _total(theirs),
        },
        "held_by_us": len(war.occupied_by_us),
        "held_by_them": len(war.occupied_by_them),
        "advice": advice,
        "sieges": sieges,
    }


def _total(side: list[dict[str, Any]]) -> dict[str, Any]:
    """A side's sums, and its quality weighted by each country's regiments (D-110).

    ``force`` is regiments times strength, what the war check compares; discipline,
    morale and strength are the side's averages per regiment. Countries without a
    quality count at strength 1 for the force and are left out of the averages.
    """
    keys = (*CATEGORIES, "regiments", "men", "fleet")
    found: dict[str, Any] = {k: sum(int(f[k]) for f in side) for k in keys}
    rated = [f for f in side if f.get("quality") and f["regiments"]]
    weight = sum(f["regiments"] for f in rated)
    for stat in ("discipline", "morale", "strength"):
        found[stat] = (
            round(sum(f["quality"][stat] * f["regiments"] for f in rated) / weight, 3)
            if weight
            else None
        )
    found["force"] = round(
        sum(f["regiments"] * (f["quality"]["strength"] if f.get("quality") else 1.0) for f in side),
        1,
    )
    return found


def _with_quality(entry: dict[str, Any], qualities: dict[str, Any] | None) -> dict[str, Any]:
    """A country's forces with its quality: discipline, morale, tactics, siege, strength."""
    quality = (qualities or {}).get(entry["tag"])
    if quality is not None:
        entry["force"] = round(entry["regiments"] * quality.strength, 1)
        entry["quality"] = {
            "discipline": round(quality.discipline, 3),
            "morale": round(quality.morale, 2),
            "tactics": round(quality.tactics, 2),
            "siege": round(quality.siege_ability, 3),
            "strength": round(quality.strength, 2),
            "tradition": round(quality.army_tradition),
        }
    return entry


def _for_the_player(line: str) -> str:
    """An advice line without the hints meant for Claude."""
    return _TOOL_HINT.sub("", line)
