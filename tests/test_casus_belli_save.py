# ruff: noqa: E501  (the fixture keeps each country on one line)
"""Casus belli read from the save, for when the probe mod is not running (D-101)."""

from pathlib import Path

from chancellor.context.campaign import Campaign
from chancellor.context.casus_belli import from_save, holds, lookup_or_save
from chancellor.context.conditions import Evaluator
from chancellor.context.war_check import check_war, render_war_check
from chancellor.game.cb_types import CbType, against, parse_cb_types
from chancellor.game.localisation import Localisation
from chancellor.game.rules import GameRules
from chancellor.live.casus_belli import CasusBelli, CasusBelliLookup, describe_against
from chancellor.save.parser import parse

WORLD = """
countries={
    HAB={ owned_provinces={ 1 } subjects={ HUN } rival={ country="FRA" date="1450.1.1" } neighbours={ FRA VEN } religion=catholic }
    HUN={ owned_provinces={ 2 } religion=catholic }
    FRA={ owned_provinces={ 3 } religion=catholic }
    VEN={ owned_provinces={ 4 } religion=catholic }
    TUR={ owned_provinces={ 5 } religion=sunni }
}
diplomacy={ dependency={ first="HAB" second="HUN" subject_type="vassal" } }
provinces={
    -1={ owner="HAB" } -2={ owner="HUN" }
    -3={ owner="FRA" claims={ "HAB" } }
    -4={ owner="VEN" }
    -5={ owner="TUR" cores={ "HUN" } }
}
"""
TYPES = {
    "cb_core": CbType("cb_core", target={"core_claim": "FROM"}),
    "cb_conquest": CbType("cb_conquest", target={"claim": "FROM"}),
    "cb_humiliate_rotw": CbType(
        "cb_humiliate_rotw",
        attacker={"is_revolutionary": False},
        target={"NOT": {"truce_with": "FROM"}, "is_rival": "FROM"},
        for_subjects=False,
    ),
    "cb_mystery": CbType("cb_mystery", target={"some_unknown_trigger": "FROM"}),
}


def campaign() -> Campaign:
    names = {
        "HAB": "Austria",
        "FRA": "Francia",
        "TUR": "Otomanos",
        "VEN": "Venecia",
        "HUN": "Hungría",
    }
    names |= {"cb_conquest": "Conquista", "cb_core": "Reconquista", "cb_humiliate_rotw": "Humillar"}
    return Campaign({"player": "HAB", "date": "1500.1.1"}, parse(WORLD), Localisation(names))


def evaluator_for(c: Campaign):
    return lambda tag: Evaluator(c, GameRules(), tag)


def test_conditions_decide_each_type():
    c = campaign()
    hab = Evaluator(c, GameRules(), "HAB")
    assert holds(hab, TYPES["cb_conquest"], "HAB", "FRA") is True
    assert holds(hab, TYPES["cb_humiliate_rotw"], "HAB", "FRA") is True
    assert holds(hab, TYPES["cb_core"], "HAB", "FRA") is False
    assert holds(hab, TYPES["cb_mystery"], "HAB", "FRA") is None  # unknown: not counted
    assert against({"NOT": {"truce_with": "FROM"}, "from": {"tag": "from"}}, "FRA") == {
        "NOT": {"truce_with": "FRA"},
        "FRA": {"tag": "FRA"},
    }


def test_the_save_gives_the_players_and_its_subjects_casus_belli():
    c = campaign()
    data = from_save(c, TYPES, evaluator_for(c), ["FRA", "VEN", "TUR"])
    assert data.source == "save" and data.own == {"FRA": ["cb_conquest", "cb_humiliate_rotw"]}
    assert data.by_subject == {"HUN": {"TUR": ["cb_core"]}}  # humiliation is not for subjects
    assert describe_against(c, data, "TUR") == "Reconquista (Hungría)"
    assert describe_against(c, data, "VEN") == "none found in the save"
    text = render_war_check(c, check_war(c, "FRA"), CasusBelliLookup(data))
    assert (
        "**Casus belli:** Conquista (yours); Humillar (yours) (read from the save of 1500.1.1"
        in text
    )


def test_the_probe_mods_check_wins_when_it_can_be_used():
    c = campaign()
    probe = CasusBelliLookup(CasusBelli("1500.1.1", {"FRA": "Francia"}, {"FRA": ["cb_core"]}))
    assert lookup_or_save(probe, c, TYPES, evaluator_for(c), ["FRA"]) is probe
    off = CasusBelliLookup(None, "no mod")
    found = lookup_or_save(off, c, TYPES, evaluator_for(c), ["FRA"])
    assert found.data is not None and found.data.source == "save"
    assert lookup_or_save(off, c, None, evaluator_for(c), ["FRA"]) is off


def test_the_types_are_read_from_the_game_files(tmp_path: Path):
    folder = tmp_path / "cb_types"
    folder.mkdir()
    (folder / "00_cb_types.txt").write_text(
        "cb_core = { prerequisites = { core_claim = FROM } war_goal = take_core }\n"
        "cb_fabricated_claims = { valid_for_subject = no is_triggered_only = yes months = 12 }\n"
        "cb_humiliate_rotw = { valid_for_subject = no prerequisites_self = { ai = no } prerequisites = { is_rival = FROM } }\n"
    )
    types = parse_cb_types(folder)
    assert set(types) == {"cb_core", "cb_humiliate_rotw"}  # triggered-only types left out
    assert types["cb_humiliate_rotw"] == CbType(
        "cb_humiliate_rotw", {"ai": False}, {"is_rival": "FROM"}, for_subjects=False
    )
