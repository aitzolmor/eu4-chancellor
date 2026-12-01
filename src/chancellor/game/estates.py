"""Estates and their privileges, from the game files (D-096).

The folders are ``common/estates`` and ``common/estate_privileges``. The save lists a
country's estates (``estate={ type=estate_nobles loyalty=… territory=…
granted_privileges={ { estate_nobles_land_rights 1460.7.18 } } }``) but not which
privileges each estate can be granted, nor what a privilege gives. Each estate's file
lists its privileges (``privileges = { … }``); each privilege's file gives its land share,
loyalty and influence (the rest of what it does is in modifiers the tooltips show), and
the conditions it can be granted under (``is_valid`` and ``can_select``, D-098).

Each estate's file also gives its base influence and the influence it gains or loses
under conditions (``influence_modifier``), and how much its land counts
(``influence_from_dev_modifier``); ``common/estate_crown_land`` holds the three
interactions (sale of titles, summon the diet, seize land) with their cooldowns and
conditions (D-115).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from chancellor.game.cache import cached
from chancellor.save.parser import get_all, parse

_TOP = re.compile(r"^([A-Za-z_][\w]*)\s*=\s*\{", re.MULTILINE)
_PRIVILEGES = re.compile(r"\n\tprivileges\s*=\s*\{([^}]*)\}")


@dataclass
class Privilege:
    """One estate privilege.

    Attributes:
        key: Its key (``estate_nobles_land_rights``).
        estate: The estate it belongs to (``estate_nobles``).
        land_share: The crown land it hands to the estate, in percent.
        loyalty: The estate's loyalty it adds (0.05 is 5%).
        influence: The estate's influence it adds.
        conditions: Its ``is_valid`` and ``can_select`` triggers as parsed: all must hold
            (empty when it has none).
    """

    key: str
    estate: str
    land_share: float = 0.0
    loyalty: float = 0.0
    influence: float = 0.0
    conditions: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class InfluenceRule:
    """Influence an estate gains or loses while a condition holds."""

    desc: str
    trigger: dict[str, Any]
    influence: float


@dataclass
class Interaction:
    """One crown land interaction (sale of titles, summon the diet, seize land).

    Attributes:
        key: Its key (``sale_of_titles``).
        index: Its place in the file: the save's ``interactions_last_used`` names it so.
        cooldown_months: Months before it can be used again.
        trigger: The conditions it needs.
    """

    key: str
    index: int
    cooldown_months: int
    trigger: dict[str, Any] = field(default_factory=dict)


@dataclass
class EstateRules:
    """The estates' privileges, influence and the crown land interactions.

    Attributes:
        estates: Estate key → its privileges' keys, in the game's order.
        privileges: Privilege key → what it gives.
        base_influence: Estate key → its base influence.
        influence_rules: Estate key → influence under conditions.
        land_weight: Estate key → how much its land counts (``influence_from_dev_modifier``).
        interactions: The crown land interactions, in the file's order.
    """

    estates: dict[str, list[str]] = field(default_factory=dict)
    privileges: dict[str, Privilege] = field(default_factory=dict)
    base_influence: dict[str, float] = field(default_factory=dict)
    influence_rules: dict[str, list[InfluenceRule]] = field(default_factory=dict)
    land_weight: dict[str, float] = field(default_factory=dict)
    interactions: list[Interaction] = field(default_factory=list)


def estate_rules(game_dir: Path) -> EstateRules:
    """The estates' privileges from the game files (cached)."""
    common = game_dir / "common"
    sources = [common / "estates", common / "estate_privileges", common / "estate_crown_land"]
    return cached("estate_rules", sources, lambda: parse_estate_files(game_dir))


def parse_estate_files(game_dir: Path) -> EstateRules:
    """Read the estates and privileges folders (empty rules without them)."""
    common = game_dir / "common"
    rules = EstateRules()
    for path in _files(common / "estates"):
        for key, body in _blocks(_read(path)):
            found = _PRIVILEGES.search(body)
            if found:
                rules.estates[key] = found.group(1).split()
            _influence(rules, key, body)
    owner = {p: e for e, keys in rules.estates.items() for p in keys}
    for path in _files(common / "estate_privileges"):
        for key, body in parse(_read(path)).items():
            if not isinstance(body, dict):
                continue
            parts = [body[p] for p in ("is_valid", "can_select") if isinstance(body.get(p), dict)]
            rules.privileges[key] = Privilege(
                key,
                owner.get(key, ""),
                _float(body.get("land_share")),
                _float(body.get("loyalty")),
                _float(body.get("influence")),
                parts,
            )
    for path in _files(common / "estate_crown_land"):
        for block in get_all(parse(_read(path)), "interaction"):
            if isinstance(block, dict) and block.get("key"):
                trigger = block.get("trigger")
                rules.interactions.append(
                    Interaction(
                        str(block["key"]),
                        len(rules.interactions),
                        int(_float(block.get("cooldown_months"))),
                        trigger if isinstance(trigger, dict) else {},
                    )
                )
    return rules


def _influence(rules: EstateRules, key: str, body: str) -> None:
    """An estate's base influence, its conditional influence and its land's weight."""
    try:
        data = parse(body.rsplit("}", 1)[0])
    except (ValueError, IndexError):
        return
    if not isinstance(data, dict):
        return
    rules.base_influence[key] = _float(data.get("base_influence"))
    rules.land_weight[key] = (
        _float(data.get("influence_from_dev_modifier"))
        if "influence_from_dev_modifier" in data
        else 1.0
    )
    found = []
    for block in get_all(data, "influence_modifier"):
        if isinstance(block, dict) and isinstance(block.get("trigger"), dict):
            found.append(
                InfluenceRule(
                    str(block.get("desc") or ""), block["trigger"], _float(block.get("influence"))
                )
            )
    rules.influence_rules[key] = found


def _files(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.txt")) if folder.is_dir() else []


def _read(path: Path) -> str:
    data = path.read_bytes()
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", errors="replace")
    return data.decode("cp1252", errors="replace")


def _blocks(text: str) -> list[tuple[str, str]]:
    """Top-level ``key = { … }`` blocks: each key with the text up to the next one."""
    text = re.sub(r"#[^\n]*", "", text)
    starts = list(_TOP.finditer(text))
    return [
        (m.group(1), text[m.end() : starts[i + 1].start() if i + 1 < len(starts) else None])
        for i, m in enumerate(starts)
    ]


def _float(value: Any) -> float:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0.0
