"""The war room: one war at a glance for the panel's War tab (D-091)."""

from pathlib import Path
from types import SimpleNamespace

from test_war_plan import WORLD

from chancellor.app.ui import PanelApi
from chancellor.context.campaign import Campaign
from chancellor.context.tools import Toolbox
from chancellor.context.war_room import forces
from chancellor.game.localisation import Localisation
from chancellor.save.parser import parse

NAMES = {"HAB": "Austria", "POL": "Polonia", "LIT": "Lituania"}
NAVY = (
    'navy={ id={ id=9 type=54 } name="Flota" location=1 '
    'ship={ type="carrack" } ship={ type="carrack" } ship={ type="cog" } }'
)


def campaign(score: int = 60) -> Campaign:
    world = WORLD.replace("SCORE", str(score))
    world = world.replace(
        'sub_unit={ infantry="inf" }',
        f'sub_unit={{ infantry="inf" heavy_ship="carrack" transport="cog" }} {NAVY}',
        1,
    )
    return Campaign({"player": "HAB", "date": "1537.1.1"}, parse(world), Localisation(NAMES))


def test_forces_count_regiments_men_and_ships():
    austria = forces(campaign(), "HAB")
    assert (austria["infantry"], austria["regiments"], austria["men"]) == (3, 3, 3000)
    assert austria["ships"] == {"heavy_ship": 2, "light_ship": 0, "galley": 0, "transport": 1}
    assert austria["fleet"] == 3


def test_the_war_room_has_the_score_peace_advice_forces_and_sieges(tmp_path: Path):
    (room,) = Toolbox(campaign(), None, tmp_path / "player_context.json").war_room()
    assert (room["name"], room["side"], room["score"]) == ("Conquista de Barlad", "attacker", 60)
    assert room["ask_peace"] and room["covered"] == [
        {"name": "Vilnius", "cost": 19, "war_goal": False}
    ]
    assert room["advice"][0].startswith("Ask for peace now: a war score of +60 covers Vilnius")
    assert "get_peace_options" not in room["advice"][0]  # Claude's hints stay out of the panel
    assert [f["name"] for f in room["ours"]] == ["Austria"]
    assert [f["name"] for f in room["theirs"]] == ["Polonia", "Lituania"]
    assert room["totals"]["theirs"]["regiments"] == 2
    # Without the game files no quality: the force counts each regiment as 1 (D-110).
    assert room["totals"]["ours"]["force"] == 3.0 and room["totals"]["ours"]["discipline"] is None
    assert [s["name"] for s in room["sieges"]] == ["Barlad", "Poznan", "Krakow", "Viazma"]
    assert room["sieges"][3]["harsh_winter"] and room["sieges"][1]["garrison"] == 2000
    assert (room["held_by_us"], room["held_by_them"]) == (1, 1)


def test_the_panel_serves_it_and_peace_has_none(tmp_path: Path):
    toolbox = Toolbox(campaign(10), None, tmp_path / "player_context.json")
    api = PanelApi(SimpleNamespace(toolbox=lambda: toolbox))
    result = api.war_room()
    assert result["ok"] and not result["wars"][0]["ask_peace"]
    peaceful = Campaign(
        {"player": "HAB", "date": "1537.1.1"}, parse("countries={ HAB={ } }"), Localisation()
    )
    calm = PanelApi(SimpleNamespace(toolbox=lambda: Toolbox(peaceful, None, tmp_path / "pc.json")))
    assert calm.war_room() == {"ok": True, "wars": []}
