"""Trim a real save to a small text fixture for the tests (D-107).

Real saves are 40-60 MB; the tests need a few countries with their real numbers. A
trimmed save keeps the gamestate's scalar header (date, player, campaign id...), the
chosen countries (without the bulky blocks no tool reads: the ledger, the history of
inflation and statistics, the AI's memory), their provinces (without their history),
the wars they fight and the diplomacy between them. The result is plain gamestate text
that :func:`chancellor.save.parser.parse` reads, a few hundred kilobytes at most, and
holds no player data beyond the campaign itself.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from chancellor.save.parser import LazyBlock, get_all, parse_lazy

# Country blocks no tool reads, and the largest ones (D-107).
DROP_COUNTRY = frozenset(
    {
        "ledger",
        "inflation_history",
        "historic_stats_cache",
        "losses",
        "adm_spent_indexed",
        "dip_spent_indexed",
        "mil_spent_indexed",
        "opinion_cache",
        "ai",
        "interesting_countries",
        "variables",
        "border_pct",
        "border_sit",
        "num_of_buildings_indexed",
        "produced_goods_value",
        "num_of_goods_produced",
        "traded",
        "num_of_religions_indexed",
        "num_of_religions_dev",
        "num_of_subject_count_indexed",
        "num_subunits_type_and_cat",
        "institutions_penalty",
    }
)
# The province fields the tools read; the rest (history, discoveries, units) is left out.
KEEP_PROVINCE = frozenset(
    {
        "name", "owner", "controller", "previous_controller", "cores", "claims",
        "base_tax", "base_production", "base_manpower", "buildings", "culture", "religion",
        "trade", "garrison", "winter", "is_city", "capital", "mothball_status", "modifier",
        "center_of_trade", "hre", "trade_goods", "local_autonomy", "devastation",
        "territorial_core", "seat_in_parliament", "estate",
    }
)  # fmt: skip
_KEY = re.compile(r"\s*([^\s={}]+)\s*=\s*")


def blocks(text: str) -> list[tuple[str, int, int]]:
    """The top-level ``key = value`` entries of a block's text: ``(key, start, end)``."""
    found = []
    i, size = 0, len(text)
    while i < size:
        match = _KEY.match(text, i)
        if not match:
            i += 1
            continue
        key, start, j = match.group(1), match.start(1), match.end()
        if j < size and text[j] == "{":
            depth, j = 0, j
            quoted = False
            while j < size:
                char = text[j]
                if char == '"':
                    quoted = not quoted
                elif not quoted and char == "{":
                    depth += 1
                elif not quoted and char == "}":
                    depth -= 1
                    if depth == 0:
                        j += 1
                        break
                j += 1
        elif j < size and text[j] == '"':
            j = text.index('"', j + 1) + 1
        else:
            while j < size and not text[j].isspace() and text[j] not in "{}":
                j += 1
        found.append((key, start, j))
        i = j
    return found


def prune(text: str, drop: Iterable[str], keep_inner: dict[str, set[str]] | None = None) -> str:
    """A block's text without the ``drop`` entries; ``keep_inner`` filters nested blocks.

    Args:
        text: The block's inner text (between its braces).
        drop: Keys to leave out.
        keep_inner: Key → the inner keys to keep in that entry (``active_relations`` →
            the kept countries).
    """
    dropped = set(drop)
    lines = []
    for key, start, end in blocks(text):
        if key in dropped:
            continue
        entry = text[start:end]
        if keep_inner and key in keep_inner:
            inner = entry[entry.index("{") + 1 : entry.rindex("}")]
            kept = [inner[s:e] for k, s, e in blocks(inner) if k in keep_inner[key]]
            entry = key + "={\n" + "\n".join(kept) + "\n}"
        lines.append(entry)
    return "\n".join(lines)


def keep_only(text: str, keys: Iterable[str]) -> str:
    """A block's text with only the ``keys`` entries."""
    wanted = set(keys)
    return "\n".join(text[s:e] for k, s, e in blocks(text) if k in wanted)


def trim_save(gamestate: str, countries: list[str], extra_provinces: Iterable[int] = ()) -> str:
    """A small gamestate with ``countries``, their provinces and what joins them."""
    document = parse_lazy(gamestate)
    keep = set(countries)
    out = []
    players = document.get("players_countries")
    if isinstance(players, LazyBlock):  # first: the loader finds the gamestate by it
        # The player's name (a Steam name, say) is replaced: a fixture holds none.
        names = re.sub(r'"(?![A-Z][A-Z0-9]{2}")[^"]*"', '"Player"', players.raw)
        out.append("players_countries={\n" + names + "\n}")
    out += [
        f"{key}={_scalar(value)}"
        for key, value in document.items()
        if not isinstance(value, LazyBlock | list | dict)
    ]
    country_blocks = document.get("countries")
    country_map = country_blocks.lazy() if isinstance(country_blocks, LazyBlock) else {}
    provinces: set[int] = set(extra_provinces)
    parts = []
    for tag in countries:
        block = country_map.get(tag) if isinstance(country_map, dict) else None
        if not isinstance(block, LazyBlock):
            continue
        body = prune(block.raw, DROP_COUNTRY, {"active_relations": keep})
        parts.append(f"{tag}={{\n{body}\n}}")
        owned = re.search(r"owned_provinces=\s*\{([^}]*)\}", block.raw)
        if owned:
            provinces |= {int(p) for p in owned.group(1).split() if p.isdigit()}
    out.append("countries={\n" + "\n".join(parts) + "\n}")
    province_map = document.get("provinces")
    province_blocks = province_map.lazy() if isinstance(province_map, LazyBlock) else {}
    kept_provinces = []
    for province in sorted(provinces):
        block = province_blocks.get(f"-{province}") if isinstance(province_blocks, dict) else None
        if isinstance(block, LazyBlock):
            body = keep_only(block.raw, KEEP_PROVINCE)
            kept_provinces.append(f"-{province}={{\n{body}\n}}")
    out.append("provinces={\n" + "\n".join(kept_provinces) + "\n}")
    for war in get_all(document, "active_war"):
        text = war.raw if isinstance(war, LazyBlock) else ""
        if any(f'"{tag}"' in text for tag in keep):
            out.append("active_war={\n" + text + "\n}")
    diplomacy = document.get("diplomacy")
    if isinstance(diplomacy, LazyBlock):
        raw = diplomacy.raw
        links = [raw[s:e] for _k, s, e in blocks(raw) if _both(raw[s:e], keep)]
        out.append("diplomacy={\n" + "\n".join(links) + "\n}")
    return "\n".join(out) + "\n"


def _both(entry: str, keep: set[str]) -> bool:
    first = re.search(r'first="?([A-Z0-9]{3})', entry)
    second = re.search(r'second="?([A-Z0-9]{3})', entry)
    return bool(first and second and first.group(1) in keep and second.group(1) in keep)


def _scalar(value: object) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, str) and (not value or not re.fullmatch(r"[\w.\-]+", value)):
        return f'"{value}"'
    return str(value)


def trim_file(meta: str, gamestate: str, countries: list[str]) -> str:
    """A trimmed plain-text save the loader reads like a real one.

    It holds ``EU4txt``, the meta section and the trimmed gamestate.
    """
    return "EU4txt\n" + meta.strip() + "\n" + trim_save(gamestate, countries)
