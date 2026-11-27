"""Casus belli read from the save when the probe mod is not running (D-101).

The save does not list casus belli, but most types say in ``common/cb_types`` when they
apply: ``cb_core`` when the attacker has a core in the target's land (``core_claim =
FROM``), ``cb_conquest`` for a claim, ``cb_humiliate_rotw`` against a rival, holy wars
against neighbours of another religion... Those conditions are checked with the
condition evaluator, ``FROM`` replaced by the target. A type is counted only when every
condition holds; one with a condition the evaluator cannot read is left out (the probe
mod's check stays the complete one). Types only events, missions or diplomatic actions
grant (fabricated claims among them) are not in the conditions.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from chancellor.context.campaign import Campaign, as_list
from chancellor.game.cb_types import CbType, against
from chancellor.live.casus_belli import CasusBelli, CasusBelliLookup


def holds(evaluator: Any, cb: CbType, attacker: str, target: str) -> bool | None:
    """Whether ``attacker`` has the casus belli ``cb`` against ``target`` (``None``: unknown)."""
    found = []
    if cb.attacker:
        found.append(evaluator.country(cb.attacker, attacker))
    if cb.target:
        found.append(evaluator.country(against(cb.target, target), attacker))
    return False if False in found else None if None in found else True


def from_save(
    campaign: Campaign,
    types: dict[str, CbType],
    evaluator_for: Callable[[str], Any],
    targets: list[str],
    tag: str | None = None,
) -> CasusBelli:
    """The casus belli the save shows for ``tag`` (the player) and its subjects.

    Args:
        campaign: The loaded save.
        types: The casus belli types from the game files.
        evaluator_for: Builds a condition evaluator with ``ROOT`` the given country.
        targets: The countries to check.
        tag: The attacker; the player by default.
    """
    tag = tag or campaign.player
    country = campaign.country(tag) or {}
    subjects = [str(s) for s in as_list(country.get("subjects")) if campaign.exists(str(s))]
    data = CasusBelli(
        date=campaign.date,
        checked={t: campaign.name(t) for t in targets},
        subjects={s: campaign.name(s) for s in subjects},
        source="save",
    )
    own = evaluator_for(tag)
    for target in targets:
        found = [k for k, cb in types.items() if holds(own, cb, tag, target) is True]
        if found:
            data.own[target] = found
    for subject in subjects:
        theirs = evaluator_for(subject)
        for target in targets:
            if target == tag:
                continue
            found = [
                k
                for k, cb in types.items()
                if cb.for_subjects and holds(theirs, cb, subject, target) is True
            ]
            if found:
                data.by_subject.setdefault(subject, {})[target] = found
    return data


def lookup_or_save(
    probe: CasusBelliLookup,
    campaign: Campaign,
    types: dict[str, CbType] | None,
    evaluator_for: Callable[[str], Any],
    targets: list[str],
) -> CasusBelliLookup:
    """The probe mod's check when it can be used, else the casus belli read from the save."""
    if probe.data is not None or not types or not targets:
        return probe
    return CasusBelliLookup(from_save(campaign, types, evaluator_for, targets))
