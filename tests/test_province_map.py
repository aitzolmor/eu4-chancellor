# ruff: noqa: E501  (the fixture keeps each army on one line)
"""Which provinces touch, from the map files, and the distances they give (D-079)."""

import struct
from pathlib import Path

from chancellor.context.campaign import Campaign
from chancellor.context.war_plan import render_war_plan, war_plan
from chancellor.context.wars import war_reports
from chancellor.game.localisation import Localisation
from chancellor.game.province_map import ProvinceMap, crossings, touching
from chancellor.save.parser import parse

# A 6x3 map, top row first. 1-4 land, 5 sea along the bottom, 6 a mountain (impassable),
# 7 a lake. Province 4 only reaches 1-3 through the strait to 3.
#   1 1 2 6 4 4
#   1 2 2 6 4 7
#   5 5 5 5 5 5
GRID = [[1, 1, 2, 6, 4, 4], [1, 2, 2, 6, 4, 7], [5, 5, 5, 5, 5, 5]]
COLOURS = {
    1: (10, 0, 0),
    2: (20, 0, 0),
    4: (40, 0, 0),
    5: (0, 0, 200),
    6: (60, 0, 0),
    7: (0, 70, 0),
}


def bmp(grid: list[list[int]]) -> bytes:
    """A bottom-up 24-bit BMP of the grid, each province in its colour (BGR on disk)."""
    height, width = len(grid), len(grid[0])
    stride = (width * 3 + 3) // 4 * 4
    rows = b""
    for row in reversed(grid):
        line = b"".join(bytes(reversed(COLOURS[p])) for p in row)
        rows += line + b"\0" * (stride - len(line))
    header = struct.pack("<2sIHHI", b"BM", 54 + len(rows), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, len(rows), 0, 0, 0, 0)
    return header + info + rows


def game(tmp_path: Path) -> Path:
    folder = tmp_path / "map"
    folder.mkdir()
    (folder / "provinces.bmp").write_bytes(bmp(GRID))
    definitions = "province;red;green;blue;x;x\n" + "".join(
        f"{p};{r};{g};{b};P{p};x\n" for p, (r, g, b) in COLOURS.items()
    )
    (folder / "definition.csv").write_text(definitions, encoding="utf-8")
    (folder / "adjacencies.csv").write_text(
        "From;To;Type;Through;start_x;start_y;stop_x;stop_y;Comment\n"
        "4;2;sea;5;-1;-1;-1;-1;Strait\n"
        "1;4;impassable;0;-1;-1;-1;-1;Never\n",
        encoding="utf-8",
    )
    (folder / "default.map").write_text("sea_starts = { 5 }\nlakes = { 7 }\n", encoding="utf-8")
    (folder / "climate.txt").write_text("impassable = { 6 }\n", encoding="utf-8")
    return tmp_path


def test_colours_meeting_in_the_image_are_neighbours():
    colours = {rgb: p for p, rgb in COLOURS.items()}
    pairs = touching(bmp(GRID), colours)
    assert {(1, 2), (2, 6), (4, 6), (4, 7), (1, 5), (2, 5), (5, 6), (4, 5), (5, 7)} <= pairs
    assert (1, 4) not in pairs and (2, 4) not in pairs


def test_the_map_knows_sea_lakes_wasteland_and_straits(tmp_path: Path):
    province_map = ProvinceMap.parse_game(game(tmp_path))
    assert province_map.neighbours[2] >= {1, 4, 5, 6}  # the strait to 4
    assert 1 not in province_map.neighbours[4]  # an impassable crossing is left out
    assert (province_map.sea, province_map.lakes, province_map.impassable) == ({5}, {7}, {6})
    assert province_map.coastal(1) and province_map.coastal(6) is not False
    # By land: 1 → 2 → 4 over the strait; the mountain and the sea are not crossed.
    assert province_map.land_distances(1) == {1: 0, 2: 1, 4: 2}
    assert province_map.distance(1, 4) == 2 and province_map.distance(1, 6) is None
    assert province_map.nearest(1, [4, 2]) == (2, 1)
    assert ProvinceMap.parse_game(tmp_path / "nothing").neighbours == {}


def test_crossings_skip_the_header_and_impassable_ones():
    text = "From;To;Type\n6;12;sea;1258\n-1;-1;;\n3;4;impassable\n7;2;canal\n"
    assert crossings(text) == {(6, 12), (2, 7)}


WAR = """
countries={
    HAB={ capital=1 owned_provinces={ 1 } sub_unit={ infantry="inf" }
          army={ id={ id=1 type=54 } name="Main" location=1 regiment={ type="inf" } regiment={ type="inf" } } }
    POL={ capital=4 owned_provinces={ 4 9 } }
}
provinces={
    -1={ name="Wien" owner="HAB" controller="HAB" }
    -4={ name="Krakow" owner="POL" controller="POL" buildings={ fort_15th=yes } garrison=1000.0 }
    -9={ name="Gotland" owner="POL" controller="POL" base_tax=5 }
}
active_war={
    name="War" history={ 1535.1.1={ add_attacker="HAB" add_defender="POL" } }
    attackers={ "HAB" } defenders={ "POL" }
    persistent_attackers={ "HAB" } persistent_defenders={ "POL" }
    last_warscore_quarter=10
}
"""


def test_the_war_plan_names_the_closest_army_or_a_landing():
    province_map = ProvinceMap(
        neighbours={1: {2}, 2: {1, 3}, 3: {2, 4}, 4: {3}, 9: {5}, 5: {9}}, sea={5}
    )
    campaign = Campaign({"player": "HAB", "date": "1537.1.1"}, parse(WAR), Localisation())
    (war,) = war_reports(campaign)
    plan = war_plan(campaign, war, province_map=province_map)
    krakow, gotland = plan.sieges
    assert krakow.army == ("Main", 3) and not krakow.by_sea
    assert gotland.army is None and gotland.by_sea
    assert "; send Main (3 moves away); a level 3 fort: about " in plan.advice[-1]
    text = render_war_plan(campaign, [plan])
    assert "| Main, 3 moves |" in text and "| by sea only |" in text
