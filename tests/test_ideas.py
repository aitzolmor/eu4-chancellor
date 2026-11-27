# ruff: noqa: E501  (the fixture keeps each country on one line)
"""Which idea group to take next (D-103)."""

from pathlib import Path

from chancellor.context.advice import recommend
from chancellor.context.campaign import Campaign
from chancellor.context.ideas import needs_of, rank_groups, render_ideas, theme
from chancellor.context.power import PowerReport
from chancellor.game.ideas import Idea, IdeaGroupInfo, parse_idea_groups
from chancellor.game.localisation import Localisation
from chancellor.save.parser import parse

WORLD = """
countries={
    HAB={ owned_provinces={ 1 } subjects={ BOH HUN } overextension_percentage=0.2 religious_unity=1.0
          active_idea_groups={ HAB_ideas=2 quality_ideas=3 } loan={ amount=100 } }
    BOH={ owned_provinces={ 2 } } HUN={ owned_provinces={ 3 } }
}
active_war={ name="Guerra" attackers={ "HAB" } defenders={ "BOH" } }
provinces={ -1={ owner="HAB" } -2={ owner="BOH" } -3={ owner="HUN" } }
"""
GROUPS = {
    "quality_ideas": IdeaGroupInfo("quality_ideas", "MIL", [Idea("a", {"discipline": 0.05})]),
    "administrative_ideas": IdeaGroupInfo(
        "administrative_ideas",
        "ADM",
        [Idea("a", {"core_creation": -0.25}), Idea("b", {"governing_capacity_modifier": 0.2})],
        bonus={"stability_cost_modifier": -0.25},
    ),
    "influence_ideas": IdeaGroupInfo(
        "influence_ideas",
        "DIP",
        [
            Idea("a", {"diplomatic_annexation_cost": -0.25}),
            Idea("b", {"reduced_liberty_desire": 15}),
        ],
    ),
    "naval_ideas": IdeaGroupInfo("naval_ideas", "DIP", [Idea("a", {"naval_morale": 0.1})]),
    "religious_ideas": IdeaGroupInfo(
        "religious_ideas", "ADM", [Idea("a", {"missionaries": 1})], trigger={"religion": "sunni"}
    ),
}
NAMES = {
    "HAB": "Austria",
    "administrative_ideas": "Ideas administrativas",
    "MODIFIER_CORE_CREATION": "Coste de creación de un núcleo",
}


def campaign() -> Campaign:
    return Campaign({"player": "HAB", "date": "1500.1.1"}, parse(WORLD), Localisation(NAMES))


def test_modifiers_belong_to_themes():
    assert theme("discipline") == "army" and theme("core_creation") == "expansion"
    assert theme("heavy_ship_power") == "navy" and theme("nobles_loyalty_modifier") is None


def test_the_save_weighs_the_themes():
    needs = needs_of(campaign(), "HAB")
    assert needs.reasons == {
        "army": ["at war (1)"],
        "administration": ["overextension 20%"],
        "expansion": ["overextension 20%"],
        "economy": ["1 loans"],
        "diplomacy": ["2 subjects"],
    }
    assert needs.weights["administration"] == 2.0 and needs.weights["navy"] == 0.3


def test_groups_are_ranked_by_fit_and_ruled_out_ones_left_out():
    c = campaign()
    ranked = rank_groups(c, "HAB", GROUPS, lambda g: not g.trigger)
    # Quality is taken; religious ideas need another religion.
    assert [f.key for f in ranked] == ["administrative_ideas", "influence_ideas", "naval_ideas"]
    admin = ranked[0]
    assert admin.themes == {"expansion": 1, "administration": 2} and admin.score == 5.5
    text = render_ideas(c, "HAB", ranked, needs_of(c, "HAB"), (2, 3), {"adm": 100})
    assert (
        "- Slots: 2 of 3 chosen" in text and "- Taken: quality_ideas 3/7" in text
    )  # not HAB_ideas
    assert "1. **Ideas administrativas** (`administrative_ideas`, ADM): fit 5.5" in text
    assert "Coste de creación de un núcleo -25%" in text


def test_an_empty_slot_is_recommended_with_the_best_fit():
    c = campaign()
    ranked = rank_groups(c, "HAB", GROUPS)
    power = PowerReport(
        points={"adm": 100, "dip": 100, "mil": 100}, monthly={}, monthly_parts={}, techs={},
        idea_cost=400, ideas_taken=3, idea_groups=[("quality_ideas", 3)], idea_slots=2,
        next_slot=None, stability_cost=100, general_cost=50, leaders=[], free_leaders=0,
        leader_upkeep=0.0, advisors=[], stability=1.0,
    )  # fmt: skip
    found = [
        r for r in recommend(c, power=power, ideas=ranked[:1]) if r.kind == "choose_idea_group"
    ]
    assert found and found[0].target == "administrative_ideas"
    assert found[0].reasons[0] == "1 of 2 slots chosen"


def test_the_groups_are_read_from_the_game_files(tmp_path: Path):
    folder = tmp_path / "ideas"
    folder.mkdir()
    (folder / "00_basic_ideas.txt").write_text(
        "quality_ideas = { category = MIL bonus = { discipline = 0.05 } trigger = { always = yes }\n"
        "  private_to_marshal = { infantry_power = 0.1 } finest_of_horses = { cavalry_power = 0.1 may_explore = yes } }\n"
        "HAB_ideas = { start = { diplomats = 1 } bonus = { discipline = 0.05 } a = { prestige = 1 } }\n"
    )
    groups = parse_idea_groups(folder)
    assert list(groups) == ["quality_ideas"]  # national ideas have no category
    quality = groups["quality_ideas"]
    assert quality.category == "MIL" and [i.key for i in quality.ideas] == [
        "private_to_marshal",
        "finest_of_horses",
    ]
    assert quality.effects() == {
        "infantry_power": 0.1,
        "cavalry_power": 0.1,
        "may_explore": 1.0,
        "discipline": 0.05,
    }
