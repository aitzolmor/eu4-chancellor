"""Act: prepare an action for computer use, then check it in the next save (D-069)."""

import os
from pathlib import Path

import pytest

from chancellor.context.act import (
    Action,
    ActionError,
    ActionStore,
    actions_path,
    prepare,
    render_prepared,
    verify,
)
from chancellor.context.campaign import Campaign
from chancellor.context.tools import Toolbox, ToolInputError
from chancellor.game.localisation import Localisation
from chancellor.save.parser import parse

WORLD = """
countries={
    HAB={
        owned_provinces={ 134 133 } capital=134 treasury=300.0 stability=1.0
        technology={ adm_tech=9 dip_tech=8 mil_tech=11 } powers={ 400 150 90 }
        completed_missions={ hab_first }
        active_idea_groups={ HAB_ideas=2 diplomatic_ideas=4 }
        loan={ amount=120.0 } loan={ amount=200.0 }
    }
    NAP={ owned_provinces={ 121 } }
}
provinces={
    -134={ owner="HAB" controller="HAB" cores={ "HAB" } name="Wien" }
    -133={ owner="HAB" controller="HAB" name="Linz" }
    -121={ owner="NAP" controller="NAP" cores={ "NAP" } name="Napoli" }
}
"""
NAMES = {"HAB": "Austria", "NAP": "Nápoles", "adm_tech": "Tecnología administrativa"}


def campaign(date: str = "1540.1.1", world: str = WORLD) -> Campaign:
    return Campaign({"player": "HAB", "date": date}, parse(world), Localisation(NAMES))


def later(change: str, date: str = "1540.3.1") -> Campaign:
    """The same world, saved later with one change made."""
    old, new = change.split(" => ")
    assert old in WORLD
    return campaign(date, WORLD.replace(old, new, 1))


def test_only_supported_kinds_with_their_targets():
    with pytest.raises(ActionError, match="cannot be carried out automatically"):
        prepare(campaign(), "fix_deficit", None)
    with pytest.raises(ActionError, match="needs a target"):
        prepare(campaign(), "core_province", None)
    with pytest.raises(ActionError, match="adm, dip or mil"):
        prepare(campaign(), "buy_technology", "army")


def test_a_possible_action_comes_with_steps_and_rules():
    prepared = prepare(campaign(), "buy_technology", "adm", tech_cost=350)
    assert prepared.possible and prepared.action.before == {"level": 9}
    assert prepared.action.title == "Buy «Tecnología administrativa» 10"
    text = render_prepared(campaign(), prepared)
    assert "- [x] 400 points for a cost of about 350" in text
    assert "1. Pause the game (Space)." in text
    assert "3. CONFIRM with the player, then click the button under" in text
    assert "Stay inside the Europa Universalis IV window" in text
    assert "running as administrator" in text


def test_the_save_can_rule_an_action_out():
    prepared = prepare(campaign(), "buy_technology", "dip", tech_cost=478)
    assert not prepared.possible
    text = render_prepared(campaign(), prepared)
    assert text.startswith("# Not possible now:") and "Do not carry it out" in text
    assert "## Steps" not in text  # no steps for an action that cannot be done
    assert not prepare(campaign(), "complete_mission", "hab_first").possible  # done already
    assert not prepare(campaign(), "complete_mission", "hab_next", ready_missions=[]).possible
    assert not prepare(campaign(), "core_province", "134").possible  # a core already
    assert not prepare(campaign(), "declare_war", "XXX").possible  # no such country


def test_verify_waits_for_a_later_save():
    action = prepare(campaign(), "repay_loan", None).action
    done, why = verify(campaign(), action)
    assert done is None and "ask the player to save" in why


@pytest.mark.parametrize(
    ("kind", "target", "change", "expected"),
    [
        ("buy_technology", "adm", "adm_tech=9 => adm_tech=10", True),
        ("buy_technology", "adm", "dip_tech=8 => dip_tech=9", False),
        ("raise_stability", None, "stability=1.0 => stability=2.0", True),
        ("repay_loan", None, "loan={ amount=120.0 } => ", True),
        ("buy_idea", None, "diplomatic_ideas=4 => diplomatic_ideas=5", True),
        ("complete_mission", "hab_next", "{ hab_first } => { hab_first hab_next }", True),
        ("core_province", "133", "powers={ 400 150 90 } => powers={ 310 150 90 }", True),
        ("core_province", "133", "powers={ 400 150 90 } => powers={ 395 150 90 }", False),
        ("core_province", "133", '-133={ owner="HAB" => -133={ cores={ "HAB" } owner="HAB"', True),
        (
            "declare_war",
            "NAP",
            '}\nprovinces={ => }\nactive_war={ attackers={ "HAB" } defenders={ "NAP" } }\n'
            "provinces={",
            True,
        ),
    ],
)
def test_verify_reads_the_next_save(kind, target, change, expected):
    prepared = prepare(campaign(), kind, target, core_cost=100)
    done, _why = verify(later(change), prepared.action)
    assert done is expected


def test_forming_a_nation_is_seen_under_the_new_tag():
    action = Action(1, "form_nation", "form_germany", "Form Germany", "HAB", "1540.1.1")
    action.before = {"forms": "GER"}
    world = WORLD.replace("    HAB={", "    GER={", 1)
    formed = Campaign({"player": "GER", "date": "1540.3.1"}, parse(world), Localisation())
    assert verify(formed, action)[0] is True


def test_the_store_keeps_ids_and_status(tmp_path: Path):
    store = ActionStore(actions_path(tmp_path / "player_context.json"))
    assert store.all() == []
    first = store.add(prepare(campaign(), "repay_loan", None).action)
    second = store.add(prepare(campaign(), "raise_stability", None).action)
    assert (first.id, second.id) == (1, 2)
    second.status = "done"
    store.update(second)
    assert [a.status for a in store.all()] == ["prepared", "done"]


def test_the_tools_prepare_then_verify(tmp_path: Path):
    context = tmp_path / "player_context.json"
    text = Toolbox(campaign(), None, context).run("prepare_action", {"kind": "repay_loan"})
    assert text.startswith("# Action #1: Repay a loan")
    after = later("loan={ amount=120.0 } => ")
    assert "**Done**" in Toolbox(after, None, context).run("verify_action", {})
    assert ActionStore(actions_path(context)).all()[0].status == "done"
    # An action the save rules out is not recorded.
    blocked = Toolbox(campaign(), None, context).run(
        "prepare_action", {"kind": "complete_mission", "target": "hab_first"}
    )
    assert blocked.startswith("# Not possible now")
    assert len(ActionStore(actions_path(context)).all()) == 1
    with pytest.raises(ToolInputError, match="cannot be carried out"):
        Toolbox(campaign(), None, context).run("prepare_action", {"kind": "fix_deficit"})
    with pytest.raises(ToolInputError, match="No prepared action with id 9"):
        Toolbox(campaign(), None, context).run("verify_action", {"id": 9})


# --- actions for playing on its own (D-070) -------------------------------------------

DIPLOMACY = "}\nprovinces={"
WAR = '}\nactive_war={ attackers={ "HAB" } defenders={ "NAP" } }\nprovinces={'


@pytest.mark.parametrize(
    ("kind", "target", "extra", "change", "expected"),
    [
        ("take_loan", None, {}, "loan={ amount=120.0 } => loan={ amount=120.0 } loan={ }", True),
        ("take_loan", None, {}, "stability=1.0 => stability=2.0", False),
        (
            "build_building",
            "133",
            {"building": "marketplace"},
            '-133={ owner="HAB" => -133={ buildings={ marketplace=yes } owner="HAB"',
            True,
        ),
        (
            "build_building",
            "133",
            {"building": "marketplace"},
            '-133={ owner="HAB" => -133={ building_construction={ building=0 } owner="HAB"',
            True,
        ),
        (
            "offer_alliance",
            "NAP",
            {},
            DIPLOMACY + ' => }\ndiplomacy={ alliance={ first="NAP" second="HAB" } }' + DIPLOMACY,
            True,
        ),
        ("offer_alliance", "NAP", {}, "stability=1.0 => stability=2.0", False),
        (
            "royal_marriage",
            "NAP",
            {},
            DIPLOMACY
            + ' => }\ndiplomacy={ royal_marriage={ first="HAB" second="NAP" } }'
            + DIPLOMACY,
            True,
        ),
    ],
)
def test_the_new_actions_are_verified(kind, target, extra, change, expected):
    prepared = prepare(campaign(), kind, target, **extra)
    assert prepared.possible
    assert verify(later(change), prepared.action)[0] is expected


def test_peace_needs_a_war_and_ends_it():
    at_war = campaign(world=WORLD.replace(DIPLOMACY, WAR, 1))
    assert not prepare(campaign(), "make_peace", "NAP").possible
    prepared = prepare(at_war, "make_peace", "NAP", terms="white_peace")
    assert prepared.possible and prepared.action.title == "Make a white peace with Nápoles"
    assert "demand nothing (a white peace)" in prepared.steps[-1]
    assert verify(later("stability=1.0 => stability=1.0"), prepared.action)[0] is True
    still = Campaign({"player": "HAB", "date": "1540.3.1"}, at_war.gamestate, at_war.loc)
    assert verify(still, prepared.action)[0] is False
    with pytest.raises(ActionError, match="terms are one of"):
        prepare(at_war, "make_peace", "NAP", terms="surrender")


def test_a_building_is_checked_against_the_province_and_the_treasury():
    built = WORLD.replace('-133={ owner="HAB"', '-133={ buildings={ temple=yes } owner="HAB"')
    prepared = prepare(campaign(world=built), "build_building", "133", building="temple")
    assert not prepared.possible
    costly = prepare(campaign(), "build_building", "133", building="marketplace", building_cost=500)
    assert not costly.possible
    assert "300 ducats for a base cost of 500" in costly.checks[-1][1]
    with pytest.raises(ActionError, match="the building key"):
        prepare(campaign(), "build_building", "133")


def test_the_tools_check_the_building_key_and_name_countries(tmp_path: Path):
    context = tmp_path / "player_context.json"
    game = tmp_path / "game"
    (game / "common" / "buildings").mkdir(parents=True)
    (game / "common" / "buildings" / "00_buildings.txt").write_text(
        "marketplace = { cost = 100 time = 12 }\ntemple = { cost = 100 }\n", encoding="utf-8"
    )
    toolbox = Toolbox(campaign(), game, context)
    with pytest.raises(ToolInputError, match="No building 'castle'"):
        toolbox.run(
            "prepare_action", {"kind": "build_building", "target": "133", "building": "castle"}
        )
    text = toolbox.run(
        "prepare_action", {"kind": "build_building", "target": "133", "building": "marketplace"}
    )
    assert "300 ducats for a base cost of 100" in text
    offer = Toolbox(campaign(), None, context).run(
        "prepare_action", {"kind": "offer_alliance", "target": "Nápoles"}
    )
    assert offer.startswith("# Action #") and "Offer an alliance to Nápoles" in offer


# --- diplomacy (D-078) -------------------------------------------------------------------

DIPLO = """
countries={
    HAB={ owned_provinces={ 134 } capital=134 subjects={ HUN BOH }
          rival={ country="TUR" date=1444.12.1 } rival={ country="FRA" date=1460.7.18 }
          active_idea_groups={ HAB_ideas=0 diplomatic_ideas=2 } }
    HUN={ owned_provinces={ 153 } overlord=HAB }
    BOH={ owned_provinces={ 266 } overlord=HAB }
    POL={ owned_provinces={ 262 } }
    TUR={ owned_provinces={ 151 } }
    FRA={ owned_provinces={ 183 } }
}
provinces={
    -134={ owner="HAB" controller="HAB" name="Wien" }
    -153={ owner="HUN" controller="HUN" name="Pest" }
    -266={ owner="BOH" controller="BOH" name="Praha" }
    -262={ owner="POL" controller="POL" name="Krakow" }
    -151={ owner="TUR" controller="TUR" name="Istanbul" }
    -183={ owner="FRA" controller="FRA" name="Paris" }
}
diplomacy={
    dependency={ first="HAB" second="HUN" subject_type="vassal" }
    dependency={ first="HAB" second="BOH" subject_type="personal_union" }
}
"""
DIPLO_NAMES = {
    "POL": "Polonia",
    "HUN": "Hungría",
    "BOH": "Bohemia",
    "ANNEXTITLE": "Anexionar",
    "HINT_INTEGRATE_TITLE": "Integrar",
    "quality_ideas": "Ideas de Calidad",
}


def diplo(date: str = "1483.3.2", change: str = "") -> Campaign:
    world = DIPLO
    if change:
        old, new = change.split(" => ")
        assert old in world
        world = world.replace(old, new, 1)
    return Campaign({"player": "HAB", "date": date}, parse(world), Localisation(DIPLO_NAMES))


@pytest.mark.parametrize(
    ("kind", "target", "extra", "change", "expected"),
    [
        (
            "improve_relations",
            "POL",
            {},
            'diplomacy={ => diplomacy={ improve_relation={ first="HAB" second="POL" }',
            True,
        ),
        (
            "improve_relations",
            "POL",
            {},
            'diplomacy={ => diplomacy={ improve_relation={ first="POL" second="HAB" }',
            False,
        ),
        (
            "fabricate_claim",
            "262",
            {},
            '-262={ owner="POL" => -262={ claims={ "HAB" } owner="POL"',
            True,
        ),
        ("fabricate_claim", "262", {}, "", False),
        (
            "set_rival",
            "POL",
            {},
            'rival={ country="FRA" date=1460.7.18 } => '
            'rival={ country="FRA" date=1460.7.18 } rival={ country="POL" }',
            True,
        ),
        (
            "choose_idea_group",
            "quality_ideas",
            {"free_idea_slots": 1},
            "diplomatic_ideas=2 => diplomatic_ideas=2 quality_ideas=0",
            True,
        ),
        (
            "annex_subject",
            "HUN",
            {},
            'diplomacy={ => diplomacy={ annexation={ first="HAB" second="HUN" }',
            True,
        ),
        (
            "annex_subject",
            "HUN",
            {},
            "    HUN={ owned_provinces={ 153 } overlord=HAB } => ",
            True,
        ),  # gone: annexed
        ("annex_subject", "HUN", {}, "", False),
    ],
)
def test_diplomatic_actions_are_verified(kind, target, extra, change, expected):
    prepared = prepare(diplo(), kind, target, **extra)
    assert prepared.possible, prepared.checks
    assert verify(diplo("1483.6.1", change), prepared.action)[0] is expected


def test_diplomatic_actions_are_checked_first():
    assert not prepare(diplo(), "set_rival", "TUR").possible  # already a rival
    three = (
        'rival={ country="FRA" date=1460.7.18 } => rival={ country="FRA" } rival={ country="VEN" }'
    )
    assert not prepare(diplo(change=three), "set_rival", "POL").possible  # slots full
    assert not prepare(diplo(), "choose_idea_group", "diplomatic_ideas").possible
    assert not prepare(diplo(), "choose_idea_group", "quality_ideas", free_idea_slots=0).possible
    assert not prepare(diplo(), "fabricate_claim", "134").possible  # your own
    assert not prepare(diplo(), "annex_subject", "POL").possible  # not a subject
    annexing = 'diplomacy={ => diplomacy={ annexation={ first="HAB" second="HUN" }'
    assert not prepare(diplo(change=annexing), "annex_subject", "HUN").possible


def test_a_union_is_integrated_and_a_vassal_annexed():
    vassal = prepare(diplo(), "annex_subject", "HUN")
    union = prepare(diplo(), "annex_subject", "BOH")
    assert (vassal.action.title, union.action.title) == ("Annex Hungría", "Integrate Bohemia")
    assert vassal.steps[-1] == "click «Anexionar»" and union.steps[-1] == "click «Integrar»"
    idea = prepare(diplo(), "choose_idea_group", "quality_ideas", free_idea_slots=1)
    assert idea.steps[-1] == "click an empty idea group slot and choose «Ideas de Calidad»"


# --- a named save before anything risky (D-087) -----------------------------------------


def _game_folders(tmp_path: Path) -> Path:
    """The game's user folder: ``logs/game.log`` beside ``save games``."""
    (tmp_path / "logs").mkdir()
    (tmp_path / "save games").mkdir()
    log = tmp_path / "logs" / "game.log"
    log.write_text("", encoding="cp1252")
    return log


def test_a_war_begins_with_a_named_save_that_verify_looks_for(tmp_path: Path):
    log = _game_folders(tmp_path)
    context = tmp_path / "player_context.json"
    text = Toolbox(campaign(), None, context, log).run(
        "prepare_action", {"kind": "declare_war", "target": "NAP"}
    )
    name = "chancellor before Declare war on Nápoles 1540-1-1"
    assert "2. press Esc to open the menu and click «Save Game»" in text
    assert f"type «{name}», check that the box shows exactly that" in text
    assert text.index("Save Game") < text.index("Declare War")  # saving comes first
    at_war = later(
        '}\nprovinces={ => }\nactive_war={ attackers={ "HAB" } defenders={ "NAP" } }\nprovinces={'
    )
    skipped = Toolbox(at_war, None, context, log).run("verify_action", {})
    assert "**Done**" in skipped and f"the save «{name}» was not found: it was skipped" in skipped
    (tmp_path / "save games" / f"{name}.eu4").write_bytes(b"")
    made = Toolbox(at_war, None, context, log).run("verify_action", {})
    assert f"the save «{name}» was made first" in made
    os.utime(tmp_path / "save games" / f"{name}.eu4", (1_000_000, 1_000_000))
    old = Toolbox(at_war, None, context, log).run("verify_action", {})
    assert f"the save «{name}» is an older file" in old


HELD = """
countries={
    HAB={ owned_provinces={ 133 134 } subjects={ BOH } allies={ POL VEN } religion=catholic }
    BOH={ owned_provinces={ 1 } } POL={ owned_provinces={ 2 } } VEN={ owned_provinces={ 3 } }
    NAP={ owned_provinces={ 4 } }
}
provinces={
    -133={ name="Linz" owner="HAB" } -134={ name="Wien" owner="HAB" }
}
active_war={ attackers={ "HAB" } defenders={ "NAP" } }
"""


def test_verify_tells_what_else_the_country_lost(tmp_path: Path):
    context = tmp_path / "player_context.json"
    Toolbox(campaign(world=HELD), None, context).run(
        "prepare_action", {"kind": "make_peace", "target": "NAP", "terms": "white_peace"}
    )
    peace = HELD[: HELD.index("active_war")]
    fair = Toolbox(campaign("1540.3.1", peace), None, context).run("verify_action", {})
    assert "**Done**" in fair and "CHECK" not in fair
    ceded = (
        peace.replace('name="Linz" owner="HAB"', 'name="Linz" owner="NAP"')
        .replace("owned_provinces={ 133 134 }", "owned_provinces={ 134 }")
        .replace("subjects={ BOH }", "")
        .replace("allies={ POL VEN }", "allies={ VEN }")
    )
    text = Toolbox(campaign("1540.3.1", ceded), None, context).run("verify_action", {"id": 1})
    assert "**Not done**" in text and "not by a white peace: you lost Linz (now Nápoles's)" in text
    assert "no longer subjects: BOH" in text and "no longer allies: POL" in text
    given = peace.replace('name="Linz" owner="HAB"', 'name="Linz" owner="BOH"')
    text = Toolbox(campaign("1540.3.1", given), None, context).run("verify_action", {"id": 1})
    assert "CHECK" not in text  # handed to the player's own subject


def test_a_plain_action_needs_no_save_but_one_can_be_asked_for(tmp_path: Path):
    log = _game_folders(tmp_path)
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context, log)
    assert "Save Game" not in toolbox.run("prepare_action", {"kind": "raise_stability"})
    text = toolbox.run("prepare_action", {"kind": "save_game", "target": "before: the "})
    assert text.startswith("# Action #2: Save the game as «chancellor before before the 1540-1-1»")
    missing = toolbox.run("verify_action", {"id": 2})
    assert "**Not done**" in missing and "is not in the save folder" in missing
    (tmp_path / "save games" / "chancellor before before the 1540-1-1.eu4").write_bytes(b"")
    assert "**Done**" in toolbox.run("verify_action", {"id": 2})


# --- economy (D-090) ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "target", "extra", "change", "expected"),
    [
        (
            "hire_advisor",
            None,
            {"category": "mil", "hired": {"adm": "Kolin"}},
            "completed_missions={ hab_first } => completed_missions={ hab_first } "
            "advisor={ id=1 type=51 }",
            True,
        ),
        (
            "dismiss_advisor",
            None,
            {"category": "adm", "hired": {"adm": "Kolin"}},
            "",
            False,
        ),
        (
            "set_maintenance",
            "army",
            {"level": "min"},
            "stability=1.0 => stability=1.0 land_maintenance=0.5",
            True,
        ),
        (
            "set_maintenance",
            "army",
            {"level": "min"},
            "stability=1.0 => stability=1.0 land_maintenance=0.8",
            False,
        ),
        (
            "develop_province",
            "134",
            {"category": "adm", "development_cost": 50},
            '-134={ owner="HAB" => -134={ base_tax=1 owner="HAB"',
            True,
        ),
    ],
)
def test_economy_actions_are_verified(kind, target, extra, change, expected):
    prepared = prepare(campaign(), kind, target, **extra)
    assert prepared.possible, prepared.checks
    world = later(change) if change else campaign("1540.3.1")
    assert verify(world, prepared.action)[0] is expected


def test_economy_actions_are_checked_first():
    hired = {"mil": "Trakl"}
    assert not prepare(campaign(), "hire_advisor", None, category="mil", hired=hired).possible
    assert not prepare(campaign(), "dismiss_advisor", None, category="adm", hired=hired).possible
    poor = prepare(campaign(), "develop_province", "134", category="mil", development_cost=100)
    assert not poor.possible and "90 mil points for 100" in poor.checks[-1][1]
    at_war = WORLD.replace(
        "}\nprovinces={",
        '}\nactive_war={ attackers={ "HAB" } defenders={ "NAP" } }\nprovinces={',
        1,
    )
    cut = prepare(campaign(world=at_war), "set_maintenance", "army", level="min")
    assert not cut.possible  # low maintenance at war costs morale
    assert (
        prepare(campaign(world=at_war), "set_maintenance", "army", level="max").checks[0][0]
        is False
    )
    with pytest.raises(ActionError, match="adm, dip or mil"):
        prepare(campaign(), "hire_advisor", None, category="trade")
    with pytest.raises(ActionError, match="army or navy"):
        prepare(campaign(), "set_maintenance", "forts", level="min")


def test_economy_steps_name_the_game_screens():
    steps = prepare(campaign(), "set_maintenance", "navy", level="max").steps
    assert steps[-1] == "drag the «Fleet Maintenance» slider all the way right"
    develop = prepare(campaign(), "develop_province", "134", category="dip", development_cost=50)
    assert develop.steps[-1] == "in the province window, click the + beside «Base Production»"
