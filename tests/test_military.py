# ruff: noqa: E501  (the fixture keeps each country on one line)
"""Military quality: what a regiment is worth, and the war decisions that weigh it (D-092)."""

from pathlib import Path

import pytest

from chancellor.context.autonomy import guard
from chancellor.context.campaign import Campaign
from chancellor.context.military import best_general, describe, military_quality, side_strength
from chancellor.context.war_check import check_war, render_war_check
from chancellor.game.localisation import Localisation
from chancellor.game.military_rules import IdeaGroup, MilitaryRules, parse_military_files
from chancellor.game.modifiers import ModifierLibrary
from chancellor.save.parser import parse

RULES = MilitaryRules(
    tech_morale=[2.0, 0.0, 0.5, 0.0],
    tech_tactics=[0.5, 0.0, 0.25, 0.0],
    ideas={
        "quality_ideas": IdeaGroup(
            bonus={"discipline": 0.05},
            ideas=[{"infantry_power": 0.1}, {"army_tradition": 0.5}, {"cavalry_power": 0.1}],
        ),
        "POR_ideas": IdeaGroup(start={"land_morale": 0.1}, ideas=[{"siege_ability": 0.1}]),
    },
    policies={"the_drill_act": {"discipline": 0.05}},
    advisors={"commandant": {"discipline": 0.05}},
    tradition={"land_morale": 0.25, "siege_ability": 0.05},
    professionalism={"fire_damage": 0.1, "shock_damage": 0.1, "siege_ability": 0.2},
)
WORLD = """
countries={
    POR={ owned_provinces={ 227 } technology={ mil_tech=2 } army_tradition=40.0 army_professionalism=0.5
          active_idea_groups={ POR_ideas=1 quality_ideas=3 } active_policy={ policy="the_drill_act" }
          modifier={ modifier="drill_season" }
          leader={ id=7 type=49 } leader={ id=8 type=49 }
          history={ 1440.1.1={ leader={ name="Duarte" type=general fire=2 shock=3 maneuver=1 siege=0 id={ id=7 type=49 } } }
                    1441.1.1={ leader={ name="Old Admiral" type=admiral fire=6 shock=6 maneuver=6 siege=0 id={ id=8 type=49 } } } }
          army={ regiment={ type="inf" } regiment={ type="inf" } regiment={ type="inf" } regiment={ type="inf" } } }
    CAS={ owned_provinces={ 217 } technology={ mil_tech=0 } army={ regiment={ type="inf" } regiment={ type="inf" } regiment={ type="inf" } } }
}
provinces={ -227={ owner="POR" controller="POR" } -217={ owner="CAS" controller="CAS" } }
"""


def campaign() -> Campaign:
    return Campaign(
        {"player": "POR", "date": "1450.1.1"},
        parse(WORLD),
        Localisation({"POR": "Portugal", "CAS": "Castilla"}),
    )


def test_quality_adds_up_ideas_policies_advisors_modifiers_tradition_and_technology():
    modifiers = ModifierLibrary({"drill_season": {"land_morale": 0.05}})
    q = military_quality(
        campaign(), "POR", RULES, advisor_types=["commandant"], modifiers=modifiers
    )
    # 100% + quality complete (5%) + the drill act (5%) + commandant (5%).
    assert q.discipline == pytest.approx(1.15)
    # Technology to level 2: 2.5 morale; ideas 10%, modifier 5%, tradition 40 → 10%.
    assert q.morale == pytest.approx(2.5 * 1.25)
    assert q.tactics == pytest.approx((0.5 + 0.75) * 1.15)  # base 0.5 (D-109)
    # Portugal's idea 1 (10%), tradition 2%, professionalism 10%.
    assert q.siege_ability == pytest.approx(0.22)
    assert q.stats["infantry_power"] == pytest.approx(0.1) and q.stats[
        "fire_damage"
    ] == pytest.approx(0.05)
    assert q.general.name == "Duarte" and q.general.pips == 6  # an admiral is not a general
    assert ("advisor (commandant)", 0.05) in q.sources["discipline"]
    assert "discipline 115%" in describe(q) and "best general Duarte (2/3/1/0)" in describe(q)


def test_strength_compares_two_sides():
    strong = military_quality(campaign(), "POR", RULES, advisor_types=["commandant"])
    weak = military_quality(campaign(), "CAS", RULES)
    assert (weak.discipline, weak.morale, weak.general) == (1.0, 2.0, None)
    assert strong.strength > weak.strength * 1.5
    assert side_strength([strong, weak], [4, 0]) == pytest.approx(strong.strength)
    assert side_strength([], []) == 1.0
    assert best_general({}) is None


def test_the_war_check_weighs_the_balance_by_quality():
    c = campaign()
    report = check_war(c, "CAS")
    qualities = {t: military_quality(c, t, RULES) for t in ("POR", "CAS")}
    text = render_war_check(c, report, None, qualities)
    assert "## Military quality" in text
    assert "- **Portugal** (strength" in text and "discipline 110%" in text
    ratio = 4 * qualities["POR"].strength / (3 * qualities["CAS"].strength)
    assert f"**{ratio:.1f} to 1** (regiments × strength)" in text
    assert "## Military quality" not in render_war_check(c, report, None, None)


def test_a_better_army_changes_the_modes_verdict_on_a_battle():
    # 4 regiments against 5: a red line by numbers, not when each is worth 50% more.
    assert guard("desperate", "move_army", {"ours": 4, "enemy_there": 5}).verdict == "ask"
    assert (
        guard("desperate", "move_army", {"ours": 4, "enemy_there": 5, "quality": 1.5}).verdict
        == "allow"
    )
    worse = guard("urgent", "move_army", {"ours": 6, "enemy_there": 5, "quality": 0.7})
    assert worse.verdict == "ask" and "quality x0.70" in worse.reasons[0]


def test_the_rules_are_read_from_the_game_files(tmp_path: Path):
    common = tmp_path / "common"
    for folder, text in {
        "technologies/mil.txt": "technology = { land_morale = 2.0 military_tactics = 0.5 }\ntechnology = { infantry_fire = 0.1 }\n",
        "ideas/00_basic_ideas.txt": "quality_ideas = { category = MIL bonus = { discipline = 0.05 } a = { infantry_power = 0.1 } b = { cavalry_power = 0.1 } }\n",
        "policies/00_mil.txt": "the_drill_act = { monarch_power = MIL potential = { always = yes } discipline = 0.05 }\n",
        "advisortypes/00_advisortypes.txt": "commandant = { monarch_power = MIL skill_scaled_modifier = { modifier = { siege_ability = 0.03 } } discipline = 0.05 }\n",
        "static_modifiers/00_static_modifiers.txt": "army_tradition = { land_morale = 0.25 }\nhigh_army_professionalism = { siege_ability = 0.2 }\n",
    }.items():
        path = common / folder
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    rules = parse_military_files(tmp_path)
    assert (rules.tech_morale, rules.tech_tactics) == ([2.0, 0.0], [0.5, 0.0])
    group = rules.ideas["quality_ideas"]
    assert (group.bonus, group.ideas) == (
        {"discipline": 0.05},
        [{"infantry_power": 0.1}, {"cavalry_power": 0.1}],
    )
    assert rules.policies["the_drill_act"] == {"discipline": 0.05}
    assert rules.advisors["commandant"] == {"discipline": 0.05}  # conditional parts left out
    assert (rules.tradition, rules.professionalism) == (
        {"land_morale": 0.25},
        {"siege_ability": 0.2},
    )


def test_reforms_privileges_ages_religion_traits_and_unit_pips_count():
    world = WORLD.replace(
        "army_tradition=40.0",
        'army_tradition=40.0 religion=catholic active_age_ability="ab_drill" '
        'government={ reform_stack={ reforms={ "drill_reform" } } } '
        'estate={ type="estate_nobles" granted_privileges={ { estate_nobles_officers 1440.1.1 } } } '
        'sub_unit={ infantry="musket" cavalry="knight" artillery="cannon" }',
    ).replace(
        "fire=2 shock=3 maneuver=1 siege=0 id={ id=7",
        "fire=2 shock=3 maneuver=1 siege=0 personality=frontline id={ id=7",
    )
    c = Campaign({"player": "POR", "date": "1450.1.1"}, parse(world), Localisation())
    rules = MilitaryRules(
        tech_morale=[2.0],
        reforms={"drill_reform": {"discipline": 0.05}},
        privileges={"estate_nobles_officers": {"land_morale": 0.1}},
        age_abilities={"ab_drill": {"siege_ability": 0.1}},
        religions={"catholic": {"infantry_power": 0.05}},
        personalities={"frontline": {"morale_damage_received": -0.1}},
        unit_pips={"musket": 10, "knight": 8, "cannon": 4},
    )
    q = military_quality(c, "POR", rules)
    assert q.discipline == pytest.approx(1.05) and q.morale == pytest.approx(2.0 * 1.1)
    assert q.siege_ability == pytest.approx(0.1) and q.stats["infantry_power"] == pytest.approx(
        0.05
    )
    assert ("Duarte's trait", -0.1) in q.sources["morale_damage_received"]
    assert q.unit_pips == {"infantry": 10, "cavalry": 8, "artillery": 4}
    assert "unit pips 10/8/4 (inf/cav/art)" in describe(q)
    plain = military_quality(c, "POR", MilitaryRules(tech_morale=[2.0]))
    # Pips (+17%), discipline, morale, infantry power and less morale damage taken.
    assert q.strength > plain.strength * 1.3
