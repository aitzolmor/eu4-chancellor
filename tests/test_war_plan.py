# ruff: noqa: E501  (the fixture keeps each province on one line)
"""A war plan: sieges in order, battle or not, retake, and when to ask for peace (D-077)."""

from pathlib import Path

import pytest

from chancellor.context.act import prepare, verify
from chancellor.context.campaign import Campaign
from chancellor.context.peace import best_deal
from chancellor.context.tools import Toolbox, ToolInputError
from chancellor.context.war_plan import render_war_plan, war_plan
from chancellor.context.wars import war_reports
from chancellor.game.localisation import Localisation
from chancellor.save.parser import parse

# Austria against Poland (the war leader) and its ally Lithuania. Barlad, the war goal,
# is not taken yet; Poznan has a fort; Krakow is Poland's capital; Viazma is Lithuanian,
# with a fort and a harsh winter; Vilnius is already Austria's to hold; Austria's Linz is
# held by Poland.
WORLD = """
countries={
    HAB={ capital=133 owned_provinces={ 133 } sub_unit={ infantry="inf" }
          army={ id={ id=1 type=54 } name="Main" location=133 regiment={ type="inf" } regiment={ type="inf" } regiment={ type="inf" } } }
    POL={ capital=3 owned_provinces={ 1 2 3 } sub_unit={ infantry="inf" }
          army={ id={ id=2 type=54 } name="Armia" location=3 regiment={ type="inf" } regiment={ type="inf" } } }
    LIT={ owned_provinces={ 4 5 } }
}
provinces={
    -1={ name="Barlad" owner="POL" controller="POL" claims={ "HAB" } base_tax=3 base_production=1 base_manpower=1 }
    -2={ name="Poznan" owner="POL" controller="POL" buildings={ fort_15th=yes } garrison=2000.0 base_tax=9 base_production=11 base_manpower=5 }
    -3={ name="Krakow" owner="POL" controller="POL" garrison=1000.0 base_tax=10 }
    -4={ name="Vilnius" owner="LIT" controller="HAB" base_tax=11 base_production=10 base_manpower=3 }
    -5={ name="Viazma" owner="LIT" controller="LIT" buildings={ fort_15th=yes } garrison=1500.0 winter=2 base_tax=4 }
    -133={ name="Linz" owner="HAB" controller="POL" base_tax=5 }
}
active_war={
    name="Conquista de Barlad"
    history={ 1535.10.12={ add_attacker="HAB" add_defender="POL" } }
    attackers={ "HAB" } defenders={ "POL" "LIT" }
    persistent_attackers={ "HAB" } persistent_defenders={ "POL" "LIT" }
    take_province={ type=take_claim province=1 casus_belli=cb_conquest }
    last_warscore_quarter=SCORE
}
"""
NAMES = {"HAB": "Austria", "POL": "Polonia", "LIT": "Lituania"}


def _plan(score: int = 10, change: str = ""):
    world = WORLD.replace("SCORE", str(score))
    if change:
        old, new = change.split(" => ")
        assert old in world
        world = world.replace(old, new)
    campaign = Campaign({"player": "HAB", "date": "1537.1.1"}, parse(world), Localisation(NAMES))
    (war,) = war_reports(campaign)
    return campaign, war_plan(campaign, war)


def test_sieges_go_war_goal_first_then_the_leaders_forts_and_capital():
    _, plan = _plan()
    assert [s.name for s in plan.sieges] == ["Barlad", "Poznan", "Krakow", "Viazma"]
    barlad, poznan, krakow, viazma = plan.sieges
    assert barlad.why == "the war goal, your claim or core"
    assert (poznan.fort, poznan.garrison) == ("fort_15th", 2000.0)
    assert krakow.why == "their capital (garrison)"
    assert not viazma.leader and viazma.winter == 2
    assert "an ally of the war leader" in viazma.why  # Vilnius, already held, is left out
    assert plan.retake == [(133, "HAB")]


def test_battle_is_sought_only_with_the_odds():
    _, plan = _plan()
    assert any(
        line.startswith("Seek battle: their largest army (Armia, 2 regiments)")
        for line in plan.advice
    )
    _, weak = _plan(
        change='location=133 regiment={ type="inf" } regiment={ type="inf" } regiment={ type="inf" }'
        ' => location=133 regiment={ type="inf" }'
    )
    assert any(line.startswith("Avoid their largest army (Armia") for line in weak.advice)


def test_peace_is_advised_once_the_score_covers_occupied_land():
    _, low = _plan(10)
    assert not any("Ask for peace" in line for line in low.advice)
    assert low.advice[-1].startswith("Besiege Barlad first")
    _, high = _plan(60)
    assert [d.name for d in high.covered] == ["Vilnius"]  # Barlad is not held yet
    assert high.advice[0].startswith("Ask for peace now: a war score of +60 covers Vilnius")
    assert high.advice[-1].startswith("If you fight on instead, besiege Barlad first")
    _, losing = _plan(-40)
    assert losing.advice[0].startswith("The war goes badly (-40)")


def test_the_report_and_the_tool(tmp_path: Path):
    campaign, plan = _plan(60)
    text = render_war_plan(campaign, [plan])
    assert "# War plan: Conquista de Barlad" in text and "- War score: +60" in text
    assert (
        "| 4 | Viazma (5) | Lituania | an ally of the war leader, a fort (15th): its land falls with it | 1,500 | 4 | harsh |"
        in text
    )
    assert "**Retake:** Linz (133)." in text
    assert "## What the war score covers now (19 of 60)" in text
    toolbox = Toolbox(campaign, None, tmp_path / "player_context.json")
    assert "Conquista de Barlad" in toolbox.run("get_war_plan", {"enemy": "Polonia"})
    with pytest.raises(ToolInputError, match="not at war with"):
        toolbox.run("get_war_plan", {"enemy": "HAB"})
    peaceful = Campaign(
        {"player": "HAB", "date": "1537.1.1"}, parse("countries={ HAB={ } }"), Localisation()
    )
    assert "You are not at war." in Toolbox(peaceful, None, tmp_path / "pc.json").run(
        "get_war_plan", {}
    )


def test_a_peace_demands_the_provinces_the_score_covers(tmp_path: Path):
    campaign, plan = _plan(60)
    deal = best_deal(plan.peace)
    assert [p.name for p in deal.provinces] == ["Vilnius"] and deal.reparations
    assert deal.spent == pytest.approx(29.2) and deal.fits
    assert [p.name for p in deal.aggressive] == ["Vilnius"]  # no claim on it
    assert deal.describe(campaign) == "Vilnius (19.2), war reparations (10): 29.2 of 60 war score"
    # Barlad, the war goal, can be asked for although it is not held; Krakow cannot.
    chosen = best_deal(plan.peace, [1, 4])
    assert [p.name for p in chosen.provinces] == ["Barlad", "Vilnius"] and chosen.fits
    with pytest.raises(ValueError, match="Not demandable"):
        best_deal(plan.peace, [3])
    assert best_deal(_plan(60, "last_warscore_quarter=60 => ")[1].peace) is None

    prepared = prepare(campaign, "make_peace", "POL", terms="demand", deal=deal)
    assert prepared.possible
    assert prepared.action.title == "Make peace with Polonia, demanding Vilnius and war reparations"
    assert prepared.action.before["demands"] == [4]
    assert (
        "add exactly these provinces (click each one on the map or in the list): Vilnius"
        in (prepared.steps[2])
    )
    assert prepared.steps[3] == "add war reparations"
    too_much = best_deal(_plan(20)[1].peace, [1, 4])
    assert not prepare(campaign, "make_peace", "POL", deal=too_much).possible

    # After the peace: Vilnius is Austria's.
    after = Campaign(
        {"player": "HAB", "date": "1538.1.1"},
        parse(
            WORLD.replace("SCORE", "60")
            .replace('-4={ name="Vilnius" owner="LIT"', '-4={ name="Vilnius" owner="HAB"')
            .split("active_war=")[0]
        ),
        Localisation(NAMES),
    )
    assert verify(after, prepared.action) == (
        True,
        "the war is over; 1 of 1 demanded provinces are yours",
    )

    toolbox = Toolbox(campaign, None, tmp_path / "player_context.json")
    text = toolbox.run("prepare_action", {"kind": "make_peace", "target": "Polonia"})
    assert "demanding Vilnius and war reparations" in text
    asked = toolbox.run(
        "prepare_action", {"kind": "make_peace", "target": "POL", "demands": ["Barlad"]}
    )
    assert "demanding Barlad and war reparations" in asked
    with pytest.raises(ToolInputError, match="Not demandable"):
        toolbox.run(
            "prepare_action", {"kind": "make_peace", "target": "POL", "demands": ["Krakow"]}
        )
    assert "**Suggested deal**: Vilnius (19.2)" in toolbox.run("get_peace_options", {})
