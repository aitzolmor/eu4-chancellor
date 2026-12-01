"""Which provinces touch, from the map files: distances for armies and fleets (D-079).

The save lists each country's neighbours but not which provinces touch, so the war plan
could not tell the nearest siege from the farthest. The game draws every province in its
own colour in ``map/provinces.bmp`` (``definition.csv`` maps colours to ids): two
provinces touch where their colours meet. ``adjacencies.csv`` adds crossings the image
does not show (straits such as Sjaelland-Skåne, canals), and ``default.map`` and
``climate.txt`` say which provinces are sea, lakes or impassable wasteland.

The image is 5632x2048; a pure-Python pass over every pixel takes too long, so each row
is compared with itself shifted by one pixel, and with the next row, as large integers:
XOR leaves non-zero bytes only where colours change, and a regular expression finds them
in C. The result is cached until the map files change.
"""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from chancellor.game.cache import cached
from chancellor.game.modifiers import _decode
from chancellor.game.terrain import _bmp_header, parse_definitions
from chancellor.save.parser import parse

_CHANGED = re.compile(rb"[^\x00]+")
SOURCES = ("provinces.bmp", "definition.csv", "adjacencies.csv", "default.map", "climate.txt")


@dataclass
class ProvinceMap:
    """The provinces' adjacency and kind.

    Attributes:
        neighbours: Province id → the provinces it touches (land, sea and straits).
        sea: Sea zones.
        lakes: Lakes.
        impassable: Wasteland no army crosses.
    """

    neighbours: dict[int, set[int]] = field(default_factory=dict)
    sea: set[int] = field(default_factory=set)
    lakes: set[int] = field(default_factory=set)
    impassable: set[int] = field(default_factory=set)

    @classmethod
    def load(cls, game_dir: Path) -> ProvinceMap:
        """Load from the game installation, reusing the on-disk cache when possible."""
        map_dir = game_dir / "map"
        return cached(
            "province_map", [map_dir / n for n in SOURCES], lambda: cls.parse_game(game_dir)
        )

    @classmethod
    def parse_game(cls, game_dir: Path) -> ProvinceMap:
        """Read the map files (an empty map without them)."""
        map_dir = game_dir / "map"
        if not all((map_dir / n).is_file() for n in ("provinces.bmp", "definition.csv")):
            return cls()
        colours = parse_definitions(_decode((map_dir / "definition.csv").read_bytes()))
        pairs = touching((map_dir / "provinces.bmp").read_bytes(), colours)
        adjacencies = map_dir / "adjacencies.csv"
        if adjacencies.is_file():
            pairs |= crossings(_decode(adjacencies.read_bytes()))
        result = cls()
        for a, b in pairs:
            result.neighbours.setdefault(a, set()).add(b)
            result.neighbours.setdefault(b, set()).add(a)
        default = map_dir / "default.map"
        if default.is_file():
            document = parse(_decode(default.read_bytes()))
            result.sea = _ids(document.get("sea_starts"))
            result.lakes = _ids(document.get("lakes"))
        climate = map_dir / "climate.txt"
        if climate.is_file():
            result.impassable = _ids(parse(_decode(climate.read_bytes())).get("impassable"))
        return result

    def is_land(self, province: int) -> bool:
        """Whether armies can stand in it."""
        return (
            province not in self.sea
            and province not in self.lakes
            and (province not in self.impassable)
        )

    def coastal(self, province: int) -> bool:
        """Whether it touches a sea zone (a fleet can land troops there)."""
        return any(n in self.sea for n in self.neighbours.get(province, ()))

    def land_distances(self, start: int, limit: int = 60) -> dict[int, int]:
        """Provinces an army reaches by land, with the number of moves (``start`` is 0).

        Who owns the land on the way (and whether the army may cross it) is not checked.
        """
        if start not in self.neighbours:
            return {}
        seen = {start: 0}
        queue = deque([start])
        while queue:
            here = queue.popleft()
            if seen[here] >= limit:
                continue
            for there in self.neighbours.get(here, ()):
                if there not in seen and self.is_land(there):
                    seen[there] = seen[here] + 1
                    queue.append(there)
        return seen

    def distance(self, start: int, goal: int, limit: int = 60) -> int | None:
        """Moves by land from one province to another, or ``None`` beyond ``limit``."""
        return self.land_distances(start, limit).get(goal)

    def nearest(self, start: int, goals: Iterable[int], limit: int = 60) -> tuple[int, int] | None:
        """The closest of ``goals`` by land: ``(province, moves)``."""
        reach = self.land_distances(start, limit)
        found = [(reach[g], g) for g in goals if g in reach]
        return (min(found)[1], min(found)[0]) if found else None


def touching(bmp: bytes, colours: dict[tuple[int, int, int], int]) -> set[tuple[int, int]]:
    """Pairs of provinces whose colours meet in the image, smaller id first."""
    width, height, offset, bits = _bmp_header(bmp)
    if bits != 24:
        raise ValueError("provinces.bmp is not a 24-bit image")
    stride = (width * 3 + 3) // 4 * 4
    size = width * 3
    pairs: set[tuple[int, int]] = set()

    def pixel(row: bytes, x: int) -> int | None:
        i = x * 3
        return colours.get((row[i + 2], row[i + 1], row[i]))  # stored as BGR

    def add(a: int | None, b: int | None) -> None:
        if a is not None and b is not None and a != b:
            pairs.add((a, b) if a < b else (b, a))

    previous: bytes | None = None
    for y in range(height):
        start = offset + y * stride
        row = bmp[start : start + size]
        # Left and right neighbours: the row against itself one pixel on.
        diff = int.from_bytes(row[:-3], "big") ^ int.from_bytes(row[3:], "big")
        if diff:
            changes = diff.to_bytes(size - 3, "big")
            for x in _pixels(changes):
                add(pixel(row, x), pixel(row, x + 1))
        # Up and down: the row against the previous one.
        if previous is not None:
            diff = int.from_bytes(previous, "big") ^ int.from_bytes(row, "big")
            if diff:
                changes = diff.to_bytes(size, "big")
                for x in _pixels(changes):
                    add(pixel(previous, x), pixel(row, x))
        previous = row
    return pairs


def _pixels(changes: bytes) -> set[int]:
    """Every pixel with a changed byte: each run of non-zero bytes, start to end."""
    found: set[int] = set()
    for match in _CHANGED.finditer(changes):
        found.update(range(match.start() // 3, (match.end() - 1) // 3 + 1))
    return found


def crossings(text: str) -> set[tuple[int, int]]:
    """Straits, canals and other crossings from ``adjacencies.csv``, impassable ones left out."""
    pairs: set[tuple[int, int]] = set()
    for line in text.splitlines()[1:]:
        parts = line.split(";")
        if len(parts) < 3 or not parts[0].strip().lstrip("-").isdigit():
            continue
        a, b, kind = int(parts[0]), int(parts[1]), parts[2].strip()
        if a > 0 and b > 0 and kind != "impassable":
            pairs.add((a, b) if a < b else (b, a))
    return pairs


def _ids(value: object) -> set[int]:
    items = value if isinstance(value, list) else [value]
    return {v for v in items if isinstance(v, int)}
