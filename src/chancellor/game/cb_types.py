"""Casus belli types and their conditions, from ``common/cb_types`` (D-101).

Each type has ``prerequisites_self`` (about the attacker) and ``prerequisites`` (about the
attacker against ``FROM``, the target). Types that only events, missions or diplomatic
actions grant (``is_triggered_only``) cannot be read from conditions and are left out.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from chancellor.game.cache import cached
from chancellor.game.modifiers import _decode
from chancellor.save.parser import parse


@dataclass
class CbType:
    """One casus belli type whose conditions can be checked.

    Attributes:
        key: Its key (``cb_core``).
        attacker: ``prerequisites_self``, as parsed.
        target: ``prerequisites``, as parsed, with ``FROM`` for the target.
        for_subjects: Whether a subject's casus belli of this type serves its overlord.
    """

    key: str
    attacker: dict[str, Any] = field(default_factory=dict)
    target: dict[str, Any] = field(default_factory=dict)
    for_subjects: bool = True


def cb_types(game_dir: Path) -> dict[str, CbType]:
    """The casus belli types that conditions decide (cached)."""
    folder = game_dir / "common" / "cb_types"
    return cached("cb_types", [folder], lambda: parse_cb_types(folder))


def parse_cb_types(folder: Path) -> dict[str, CbType]:
    """Read ``common/cb_types`` (empty without it)."""
    found: dict[str, CbType] = {}
    for path in sorted(folder.glob("*.txt")) if folder.is_dir() else []:
        for key, block in parse(_decode(path.read_bytes())).items():
            if not isinstance(block, dict) or block.get("is_triggered_only") is True:
                continue
            found[key] = CbType(
                key,
                block["prerequisites_self"]
                if isinstance(block.get("prerequisites_self"), dict)
                else {},
                block["prerequisites"] if isinstance(block.get("prerequisites"), dict) else {},
                block.get("valid_for_subject") is not False,
            )
    return found


def against(script: Any, target: str) -> Any:
    """``script`` with ``FROM`` (any case) replaced by the target's tag, keys and values."""
    if isinstance(script, dict):
        return {
            (target if k in ("FROM", "from") else k): against(v, target) for k, v in script.items()
        }
    if isinstance(script, list):
        return [against(v, target) for v in script]
    return target if script in ("FROM", "from") else script
