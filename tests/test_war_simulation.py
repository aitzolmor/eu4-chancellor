"""A war simulated before declaring it, for the panel's War tab (D-122)."""

from pathlib import Path
from types import SimpleNamespace

from chancellor.app.ui import PanelApi
from chancellor.context.campaign import Campaign
from chancellor.context.tools import Toolbox
from chancellor.game.localisation import Localisation
from chancellor.save.parser import parse

NAMES = {"HAB": "Austria", "BOH": "Bohemia", "POL": "Polonia", "HUN": "Hungría", "VEN": "Venecia"}
# Austria at peace, allied with Bohemia; Poland, its rival and neighbour, is allied with
# Hungary; Venice only borders Austria.
PEACE = """
countries={
    HAB={ capital=1 owned_provinces={ 1 } sub_unit={ infantry="inf" } allies={ BOH }
          neighbours={ POL VEN BOH } rival={ country="POL" }
          army={ id={ id=1 type=54 } name="Main" location=1
                 regiment={ type="inf" } regiment={ type="inf" } } }
    BOH={ owned_provinces={ 2 } sub_unit={ infantry="inf" } allies={ HAB }
          active_relations={ HAB={ trust_value=80 attitude="attitude_allied" } }
          army={ id={ id=2 type=54 } name="Armada" location=2 regiment={ type="inf" } } }
    POL={ owned_provinces={ 3 } sub_unit={ infantry="inf" } allies={ HUN }
          army={ id={ id=3 type=54 } name="Armia" location=3 regiment={ type="inf" } } }
    HUN={ owned_provinces={ 4 } sub_unit={ infantry="inf" } allies={ POL }
          army={ id={ id=4 type=54 } name="Sereg" location=4
                 regiment={ type="inf" } regiment={ type="inf" } } }
    VEN={ owned_provinces={ 5 } }
}
diplomacy={
    alliance={ first="HAB" second="BOH" start_date="1500.1.1" }
    alliance={ first="POL" second="HUN" start_date="1500.1.1" }
}
"""


def _toolbox(tmp_path: Path) -> Toolbox:
    campaign = Campaign({"player": "HAB", "date": "1537.1.1"}, parse(PEACE), Localisation(NAMES))
    return Toolbox(campaign, None, tmp_path / "player_context.json")


def test_both_sides_line_up_with_how_likely_each_comes(tmp_path: Path):
    war = _toolbox(tmp_path).war_simulation("Polonia")
    assert war["name"] == "Polonia"
    ours = {f["tag"]: f["likelihood"] for f in war["ours"]}
    theirs = {f["tag"]: f["likelihood"] for f in war["theirs"]}
    assert ours == {"HAB": "certain", "BOH": "likely"}
    assert theirs["POL"] == "certain" and "HUN" in theirs
    assert war["totals"]["ours"]["regiments"] == 3  # Austria and Bohemia
    assert war["worst"]["theirs"]["regiments"] == 3  # Poland and Hungary
    assert war["truce"] is None and war["allies_against"] == []
    assert any("call to arms" in role for f in war["ours"] for role in f["roles"])


def test_the_candidates_are_rivals_and_neighbours_not_allies(tmp_path: Path):
    candidates = _toolbox(tmp_path).war_candidates()
    assert candidates == [
        {"tag": "POL", "name": "Polonia", "why": ["rival", "neighbour"]},
        {"tag": "VEN", "name": "Venecia", "why": ["neighbour"]},
    ]


def test_the_panel_serves_the_simulation_and_says_when_it_cannot(tmp_path: Path):
    toolbox = _toolbox(tmp_path)
    api = PanelApi(SimpleNamespace(toolbox=lambda: toolbox))
    assert api.war_simulation("POL")["ok"]
    assert api.war_candidates()["countries"][0]["tag"] == "POL"
    failed = api.war_simulation("Atlantis")
    assert not failed["ok"] and failed["error"]
    assert not api.war_simulation("HAB")["ok"]  # no war on yourself
