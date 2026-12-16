"""War figures for a defender, several wars, separate peaces and vassals (D-123)."""

from chancellor.context.advice import _peace
from chancellor.context.campaign import Campaign
from chancellor.context.peace import peace_options
from chancellor.context.war_check import check_war, render_war_check
from chancellor.context.war_plan import war_plan
from chancellor.context.wars import render_wars, war_reports, war_score
from chancellor.game.localisation import Localisation
from chancellor.live.war_score import LiveWarScore
from chancellor.save.parser import parse

NAMES = {"HAB": "Austria", "POL": "Polonia", "LIT": "Lituania", "VEN": "Venecia"}
# Poland, then Lithuania (which left by a separate peace) attacked Austria; Austria holds
# a Polish province and one Lithuania still owns.
WORLD = """
countries={
    HAB={ owned_provinces={ 1 } } POL={ owned_provinces={ 2 3 } capital=2 }
    LIT={ owned_provinces={ 4 } } VEN={ owned_provinces={ 5 } }
}
provinces={
    -1={ name="Wien" owner="HAB" controller="HAB" base_tax=5 }
    -2={ name="Krakow" owner="POL" controller="POL" base_tax=5 }
    -3={ name="Poznan" owner="POL" controller="HAB" base_tax=5 }
    -4={ name="Vilnius" owner="LIT" controller="HAB" base_tax=5 }
    -5={ name="Venezia" owner="VEN" controller="VEN" base_tax=5 }
}
active_war={
    name="Polish war" attackers={ "POL" } defenders={ "HAB" }
    persistent_attackers={ "POL" "LIT" } persistent_defenders={ "HAB" }
    participants={ value=1 tag="LIT" losses={ members={ 100 50 0 0 0 0 0 0 0 } } }
    last_warscore_quarter=SCORE
}
"""
SECOND_WAR = """
active_war={
    name="Venetian war" attackers={ "HAB" } defenders={ "VEN" } last_warscore_quarter=10
}
"""


def campaign(score: int = 70, more: str = "") -> Campaign:
    world = WORLD.replace("SCORE", str(score)) + more
    return Campaign({"player": "HAB", "date": "1500.1.1"}, parse(world), Localisation(NAMES))


def test_a_losing_defender_is_told_to_seek_peace():
    world = campaign(70)  # the save keeps the attacker's side: Poland is winning
    wars = war_reports(world)
    assert war_score(world, wars[0])[0] == -70
    (advice,) = _peace(world, wars, None)
    assert advice.action.startswith("Seek a peace with Polonia")
    assert any("-70" in reason for reason in advice.reasons)
    assert "quarterly check: -70 for our side" in render_wars(world, wars)


def test_a_winning_defender_is_told_to_ask_for_peace():
    world = campaign(-95)
    (advice,) = _peace(world, war_reports(world), None)
    assert advice.action.startswith("Ask Polonia for peace") and advice.priority == "now"


def test_a_country_out_by_a_separate_peace_is_no_longer_an_enemy():
    world = campaign(-95)
    (war,) = war_reports(world)
    assert (war.their_side, war.their_left) == (["POL"], ["LIT"])
    assert war.occupied_by_us == [(3, "POL")]
    assert "Out of the war by a separate peace: Lituania" in render_wars(world, [war])
    assert "Vilnius" not in [s.name for s in war_plan(world, war).sieges]
    assert "Vilnius" not in str(peace_options(world, war))


def test_the_war_check_does_not_show_another_wars_score():
    world = campaign(70, SECOND_WAR)
    live = LiveWarScore(date="1500.1.1", direct=-70.0, ladder={})
    text = render_war_check(world, check_war(world, "VEN"), live=live)
    assert "war score +10 (the game's last quarterly check)" in text
    assert "exact" not in text


VASSAL = """
countries={
    HAB={ owned_provinces={ 1 } } VAS={ owned_provinces={ 2 } overlord="LOR" }
    LOR={ owned_provinces={ 3 } subjects={ VAS OTH } allies={ ALY } }
    OTH={ owned_provinces={ 4 } overlord="LOR" }
    ALY={ owned_provinces={ 5 } allies={ LOR } }
}
diplomacy={
    dependency={ first="LOR" second="VAS" subject_type="KIND" }
    dependency={ first="LOR" second="OTH" subject_type="vassal" }
}
"""


def _joins(kind: str) -> dict[str, str]:
    world = Campaign(
        {"player": "HAB", "date": "1500.1.1"}, parse(VASSAL.replace("KIND", kind)), Localisation()
    )
    return {p.tag: p.likelihood for p in check_war(world, "VAS").defenders}


def test_attacking_a_vassal_brings_its_overlords_side():
    joins = _joins("vassal")
    assert set(joins) == {"VAS", "LOR", "OTH", "ALY"}
    assert joins["LOR"] == joins["OTH"] == "certain" and joins["ALY"] == "likely"


def test_a_tributarys_overlord_only_might_defend_it():
    assert _joins("tributary_state") == {"VAS": "certain", "LOR": "possible"}
