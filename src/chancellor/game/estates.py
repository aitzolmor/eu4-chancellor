"""Estates and their privileges, from the game files (D-096).

The folders are ``common/estates`` and ``common/estate_privileges``. The save lists a
country's estates (``estate={ type=estate_nobles loyalty=… territory=…
granted_privileges={ { estate_nobles_land_rights 1460.7.18 } } }``) but not which
privileges each estate can be granted, nor what a privilege gives. Each estate's file
lists its privileges (``privileges = { … }``); each privilege's file gives its land share,
loyalty and influence (the rest of what it does is in modifiers the tooltips show).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from chancellor.game.cache import cached

_TOP = re.compile(r"^([A-Za-z_][\w]*)\s*=\s*\{", re.MULTILINE)
_PRIVILEGES = re.compile(r"\n\tprivileges\s*=\s*\{([^}]*)\}")
_NUMBER = r"\n\t{0}\s*=\s*(-?[\d.]+)"


@dataclass
class Privilege:
    """One estate privilege.

    Attributes:
        key: Its key (``estate_nobles_land_rights``).
        estate: The estate it belongs to (``estate_nobles``).
        land_share: The crown land it hands to the estate, in percent.
        loyalty: The estate's loyalty it adds (0.05 is 5%).
        influence: The estate's influence it adds.
    """

    key: str
    estate: str
    land_share: float = 0.0
    loyalty: float = 0.0
    influence: float = 0.0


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
        for key, body in _blocks(_read(path)):
            rules.privileges[key] = Privilege(
                key,
                owner.get(key, ""),
                _number(body, "land_share"),
                _number(body, "loyalty"),
                _number(body, "influence"),
            )
    return rules


def _files(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.txt")) if folder.is_dir() else []


def _read(path: Path) -> str:
    data = path.read_bytes()
    text = data.decode("utf-8-sig", errors="replace") if data[:3] == b"\xef\xbb\xbf" else None
    return text if text is not None else data.decode("cp1252", errors="replace")


def _blocks(text: str) -> list[tuple[str, str]]:
    """Top-level ``key = { … }`` blocks: each key with the text up to the next one."""
    text = re.sub(r"#[^\n]*", "", text)
    starts = list(_TOP.finditer(text))
    return [
        (m.group(1), text[m.end() : starts[i + 1].start() if i + 1 < len(starts) else None])
        for i, m in enumerate(starts)
    ]


def _number(body: str, name: str) -> float:
    found = re.search(_NUMBER.format(name), body)
    return float(found.group(1)) if found else 0.0
