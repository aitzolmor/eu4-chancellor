"""Armies: where they are, what they hold, and acting with them (D-071)."""

from pathlib import Path

import pytest

from chancellor.context.act import ActionError, prepare, verify
from chancellor.context.armies import armies_of, find_army, recruiting, render_armies
from chancellor.context.autonomy import autonomy_path, guard, save, start
from chancellor.context.campaign import Campaign
from chancellor.context.tools import Toolbox, ToolInputError
from chancellor.game.localisation import Localisation
from chancellor.game.units import parse_units
from chancellor.save.parser import parse

WORLD = """
countries={
    POR={
        owned_provinces={ 227 228 } capital=227 treasury=200.0 manpower=12.5
        sub_unit={ infantry="halberd_infantry" cavalry="chevauchee" artillery="bombard" }
        history={ 1440.1.1={ leader={ name="Duarte" type=general id={ id=7 type=49 } } } }
        leader={ id=7 type=49 }
        army={
            id={ id=100 type=54 } name="Exército do Rei" location=227 leader={ id=7 type=49 }
            regiment={ type="halberd_infantry" morale=2.0 }
            regiment={ type="halberd_infantry" morale=2.0 strength=0.5 }
            regiment={ type="chevauchee" morale=2.0 }
            regiment={ type="old_gun" morale=2.0 }
            path={ 228 229 }
        }
        navy={
            id={ id=300 type=54 } name="Armada" location=1293
            army={ id={ id=101 type=54 } name="Expedição" location=1293
                   regiment={ type="halberd_infantry" morale=1.0 } }
        }
    }
    CAS={
        owned_provinces={ 217 }
        sub_unit={ infantry="halberd_infantry" }
        army={ id={ id=200 type=54 } name="Hueste" location=229
               regiment={ type="halberd_infantry" } regiment={ type="halberd_infantry" }
               regiment={ type="halberd_infantry" } regiment={ type="halberd_infantry" }
               regiment={ type="halberd_infantry" } }
    }
}
provinces={
    -227={ owner="POR" controller="POR" name="Lisboa"
           military_construction={ date=1445.3.1 country="POR" type="chevauchee" } }
    -228={ owner="POR" controller="CAS" name="Porto" }
    -229={ owner="CAS" controller="CAS" name="Badajoz" }
    -217={ owner="CAS" controller="CAS" name="Castilla" }
}
active_war={ attackers={ "POR" } defenders={ "CAS" } }
"""
NAMES = {
    "POR": "Portugal",
    "CAS": "Castilla",
    "INFANTRY": "Infantería",
    "MACRO_MERCS": "Mercenarios",
}


def campaign(date: str = "1445.1.1", world: str = WORLD) -> Campaign:
    return Campaign({"player": "POR", "date": date}, parse(world), Localisation(NAMES))


def test_each_army_with_its_regiments_place_general_and_march():
    armies = armies_of(campaign(), "POR", {"old_gun": "artillery"})
    main, carried = armies
    assert (main.name, main.id, main.location) == ("Exército do Rei", 100, 227)
    assert main.regiments == {"infantry": 2, "cavalry": 1, "artillery": 1}
    assert (main.strength, main.men, main.general) == (0.875, 3500, "Duarte")
    assert main.marching_to == 229 and not main.at_sea
    assert carried.at_sea and carried.name == "Expedição"
    # Without the game files, an unknown type counts as other.
    assert armies_of(campaign(), "POR")[0].regiments["other"] == 1
    assert find_army(armies, "rei") is main and find_army(armies, "100") is main
    assert find_army(armies, "x") is None


def test_the_report_has_recruits_and_the_enemy():
    assert [(r.province, r.unit) for r in recruiting(campaign(), "POR")] == [(227, "chevauchee")]
    text = render_armies(campaign(), "POR")
    assert "in Lisboa (227, Portugal's); marching to Badajoz (229, Castilla's)" in text
    assert "general Duarte" in text and "at sea (carried by a fleet)" in text
    assert "- chevauchee in Lisboa (227, Portugal's), ready on 1445.3.1" in text
    assert "### Castilla (CAS): 1 armies, 5 regiments" in text


def test_unit_files_give_each_type_its_category(tmp_path: Path):
    (tmp_path / "culverin.txt").write_text("# Culverin\ntype = artillery\nunit_type = western\n")
    (tmp_path / "galley.txt").write_text("type = galley\n")
    assert parse_units(tmp_path) == {"culverin": "artillery", "galley": "galley"}


def test_recruiting_and_mercenaries_are_checked_and_verified():
    recruit = prepare(campaign(), "recruit_regiment", "227", unit="infantry")
    assert recruit.possible and "click «Infantería»" in recruit.steps[-1]
    occupied = prepare(campaign(), "recruit_regiment", "228", unit="infantry")
    assert not occupied.possible
    with pytest.raises(ActionError, match="unit is one of"):
        prepare(campaign(), "recruit_regiment", "227", unit="elephants")
    more = WORLD.replace(
        'regiment={ type="chevauchee" morale=2.0 }', 'regiment={ type="chevauchee" } ' * 2
    )
    assert verify(campaign("1445.2.1", more), recruit.action)[0] is True
    merc = prepare(campaign(), "hire_mercenaries", None)
    assert merc.possible and merc.action.target == "227" and "«Mercenarios»" in merc.steps[-1]
    assert verify(campaign("1445.2.1"), merc.action)[0] is False


def test_moving_an_army_is_verified_by_its_place_or_its_march():
    move = prepare(campaign(), "move_army", "Rei", to="228")
    assert move.possible and move.action.target == "Exército do Rei"
    assert "right-click Porto on the map" in move.steps[-1]
    arrived = WORLD.replace("location=227 leader", "location=228 leader")
    assert verify(campaign("1445.2.1", arrived), move.action)[0] is True
    assert verify(campaign("1445.2.1"), move.action)[0] is False  # marching to 229
    toward = prepare(campaign(), "move_army", "100", to="229")
    assert verify(campaign("1445.2.1"), toward.action)[0] is True  # on its way
    assert not prepare(campaign(), "move_army", "Expedição", to="228").possible  # at sea
    with pytest.raises(ActionError, match="No army of yours"):
        prepare(campaign(), "move_army", "Armada", to="228")


@pytest.mark.parametrize(
    ("mode", "facts", "verdict"),
    [
        ("prudent", {"ours": 4, "enemy_there": 0}, "allow"),
        ("prudent", {"ours": 4, "enemy_there": 2}, "allow"),
        ("prudent", {"ours": 4, "enemy_there": 3}, "refuse"),
        ("urgent", {"ours": 4, "enemy_there": 3}, "allow"),
        ("desperate", {"ours": 4, "enemy_there": 5}, "ask"),
    ],
)
def test_marching_on_an_enemy_army_is_weighed_by_the_mode(mode, facts, verdict):
    assert guard(mode, "move_army", facts).verdict == verdict


def test_the_tools_list_armies_and_guard_a_march(tmp_path: Path):
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context)
    assert "# Armies of Portugal (POR)" in toolbox.run("get_armies", {})
    assert "Hueste" in toolbox.run("get_armies", {"country": "Castilla"})
    save(autonomy_path(context), start(1, "Take Badajoz", "desperate", "1445.1.1", None))
    text = toolbox.run("prepare_action", {"kind": "move_army", "target": "Rei", "to": "229"})
    assert "marching on a stronger enemy army (4 regiments against 5)" in text
    assert "ASK THE PLAYER" in text


def test_provinces_are_named_or_numbered(tmp_path: Path):
    """D-081: the model guessed province ids wrong; names are resolved instead."""
    from chancellor.context.campaign import ProvinceLookupError  # noqa: PLC0415

    c = campaign()
    assert c.resolve_province("porto") == 228 and c.resolve_province("228") == 228
    with pytest.raises(ProvinceLookupError, match="No province called"):
        c.resolve_province("Atlantis")
    twice = WORLD.replace('name="Castilla"', 'name="Porto"')
    with pytest.raises(ProvinceLookupError, match="Several provinces are called 'Porto'"):
        campaign(world=twice).resolve_province("Porto")
    toolbox = Toolbox(c, None, tmp_path / "player_context.json")
    text = toolbox.run("prepare_action", {"kind": "move_army", "target": "Rei", "to": "Porto"})
    assert text.startswith("# Action #1: Move Exército do Rei to Porto")
    recruit = toolbox.run(
        "prepare_action", {"kind": "recruit_regiment", "target": "Lisboa", "unit": "infantry"}
    )
    assert "Recruit infantry in Lisboa" in recruit
    with pytest.raises(ToolInputError, match="No province called 'Atlantis'"):
        toolbox.run("prepare_action", {"kind": "move_army", "target": "Rei", "to": "Atlantis"})
