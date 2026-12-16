"""A war before it is declared, for the panel's War tab (D-122).

The user wanted the war room's comparison before a war too: pick a country and see both
sides as they would line up, the player's allies and the enemy's included. The war check
(:func:`chancellor.context.war_check.check_war`) says who would join and how likely; this
module adds each country's forces and quality the way the war room shows them
(:mod:`chancellor.context.war_room`), as plain values the page draws.
"""

from __future__ import annotations

from typing import Any

from chancellor.context.campaign import Campaign, as_list
from chancellor.context.war_check import Participant, WarCheck
from chancellor.context.war_room import _total, _with_quality, forces
from chancellor.save.parser import get_all

# Who counts in each total: "expected" is what the war check calls likely, "worst" adds
# whoever might still come. The player's side is judged on the expected, the enemy's on
# the worst case too, as the war check's balance does.
EXPECTED = ("certain", "likely")
LIKELIHOOD_ORDER = {"certain": 0, "likely": 1, "possible": 2, "unlikely": 3}
CANDIDATES_SHOWN = 30


def war_simulation(
    campaign: Campaign,
    check: WarCheck,
    kinds: dict[str, str] | None = None,
    qualities: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A hypothetical war as plain values: both sides, their totals and the warnings.

    Args:
        campaign: The loaded save.
        check: The war check of the player against the target.
        kinds: Unit type → category, from the game files.
        qualities: Each country's military quality (D-092).
    """
    ours = [_entry(campaign, p, kinds, qualities) for p in check.attackers]
    theirs = [_entry(campaign, p, kinds, qualities) for p in check.defenders]

    def expected(side: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [f for f in side if f["likelihood"] in EXPECTED]

    risk = check.coalition_risk
    truce = check.truce
    return {
        "target": check.target,
        "name": campaign.name(check.target),
        "date": check.date,
        "ours": ours,
        "theirs": theirs,
        "totals": {"ours": _total(expected(ours)), "theirs": _total(expected(theirs))},
        "worst": {"ours": _total(expected(ours)), "theirs": _total(theirs)},
        "truce": (
            {"since": truce.last_war, "ends": truce.estimated_end} if truce is not None else None
        ),
        "coalition": (
            {
                "level": risk.level,
                "target_ae": round(risk.target_ae),
                "at_threshold": risk.at_threshold,
                "in_coalition": risk.in_coalition,
            }
            if risk is not None
            else None
        ),
        "allies_against": [campaign.name(t) for t in check.allied_defenders],
        "neutral": [p.name for p in check.neutral],
    }


def war_candidates(campaign: Campaign, tag: str | None = None) -> list[dict[str, Any]]:
    """Countries worth simulating a war against: rivals, neighbours, those rivalling us.

    The player's allies and subjects are left out; each country comes once, with every
    reason it is listed (``rival``, ``rivals you``, ``neighbour``; the page translates them).
    """
    tag = tag or campaign.player
    country = campaign.country(tag) or {}
    skip = {tag, *as_list(country.get("allies")), *as_list(country.get("subjects"))}
    reasons: dict[str, list[str]] = {}

    def add(tags: list[Any], why: str) -> None:
        for other in tags:
            other = str(other)
            if other not in skip and campaign.exists(other):
                reasons.setdefault(other, []).append(why)

    add(
        [r["country"] for r in get_all(country, "rival") if isinstance(r, dict) and "country" in r],
        "rival",
    )
    add(get_all(country, "enemy"), "rivals you")
    add(as_list(country.get("neighbours")), "neighbour")
    found = [
        {"tag": other, "name": campaign.name(other), "why": why} for other, why in reasons.items()
    ]
    return found[:CANDIDATES_SHOWN]


def _entry(
    campaign: Campaign,
    participant: Participant,
    kinds: dict[str, str] | None,
    qualities: dict[str, Any] | None,
) -> dict[str, Any]:
    entry = _with_quality(forces(campaign, participant.tag, kinds), qualities)
    entry["likelihood"] = participant.likelihood
    entry["roles"] = participant.roles
    return entry
