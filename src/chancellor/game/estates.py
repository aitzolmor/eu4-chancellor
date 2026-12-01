"""Estates and their privileges, from the game files (D-096).

The folders are ``common/estates`` and ``common/estate_privileges``. The save lists a
country's estates (``estate={ type=estate_nobles loyalty=… territory=…
granted_privileges={ { estate_nobles_land_rights 1460.7.18 } } }``) but not which
privileges each estate can be granted, nor what a privilege gives. Each estate's file
lists its privileges (``privileges = { … }``); each privilege's file gives its land share,
loyalty and influence (the rest of what it does is in modifiers the tooltips show), and
the conditions it can be granted under (``is_valid`` and ``can_select``, D-098).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from chancellor.game.cache import cached
from chancellor.save.parser import parse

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
class EstateRules:
    """The estates' privileges.

    Attributes:
        estates: Estate key → its privileges' keys, in the game's order.
        privileges: Privilege key → what it gives.
    """

    estates: dict[str, list[str]] = field(default_factory=dict)
    privileges: dict[str, Privilege] = field(default_factory=dict)


def estate_rules(game_dir: Path) -> EstateRules:
    """The estates' privileges from the game files (cached)."""
    common = game_dir / "common"
    sources = [common / "estates", common / "estate_privileges"]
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
    return rules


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
