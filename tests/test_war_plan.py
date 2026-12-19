# ruff: noqa: E501  (the fixture keeps each province on one line)
"""A war plan: sieges in order, battle or not, retake, and when to ask for peace (D-077)."""

from pathlib import Path

import pytest

from chancellor.context.act import prepare, verify
from chancellor.context.ae import ConquestAe, Receiver
from chancellor.context.autonomy import harms_of
from chancellor.context.campaign import Campaign
from chancellor.context.military import Quality
from chancellor.context.peace import best_deal
from chancellor.context.tools import Toolbox, ToolInputError
from chancellor.context.war_plan import (
    SiegeTarget,
    _siege_note,
    artillery_bonus,
    march_days,
    phase_days,
    render_war_plan,
    siege_days,
    supply_limit,
    war_plan,
)
from chancellor.context.wars import war_reports
from chancellor.game.localisation import Localisation
from chancellor.game.province_map import ProvinceMap
from chancellor.game.terrain import TerrainMap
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


def test_artillery_against_a_fort_and_the_siege_length():
    assert artillery_bonus(0, 2) == 0
    assert artillery_bonus(1, 4) == 1  # one artillery always gives +1
    assert artillery_bonus(5, 2) == 2 and artillery_bonus(40, 2) == 5  # +5 at most
    slow, fast = siege_days(2, -2), siege_days(2, 5)
    assert slow > fast and fast % 30 == 0
    assert siege_days(2, 0, seed=7) == siege_days(2, 0, seed=7)  # the same dice each time
    assert siege_days(0, 0) == 30  # no fort: a month


def test_a_siege_matches_the_wikis_mean_phases():
    """The wiki's table: 18 phases at -5, 8 at 0, 4.5 at +5 (its means; ours is a median)."""
    for bonus, phases in ((-5, 17.4), (0, 8.2), (5, 4.5)):
        assert siege_days(2, bonus) / 30 == pytest.approx(phases, abs=1.0)


def test_a_phase_is_shorter_with_siege_ability_and_longer_against_fort_defence():
    ours = Quality("HAB", discipline=1.2, tactics=1.2, siege_ability=0.4)
    theirs = Quality("POL", tactics=1.0, stats={"defensiveness": 0.3})
    assert phase_days(None, None) == 30
    assert phase_days(ours, None) == pytest.approx(18)
    assert phase_days(ours, theirs, terrain=0.25) == pytest.approx(30 * 1.15)  # mountains
    sharper = Quality("HAB", tactics=1.25)  # 0.25 more tactics: 6.25% faster
    assert phase_days(sharper, Quality("POL", tactics=1.0)) == pytest.approx(30 * 0.9375)
    assert phase_days(Quality("HAB", siege_ability=2.0), None) == 30 * 0.2  # never nothing
    assert siege_days(2, 0, seed=7, length=15) * 2 == siege_days(2, 0, seed=7)
    # A besieger who can build better forts keeps more progress (D-130).
    assert siege_days(8, -9, seed=1, best_fort=8) < siege_days(8, -9, seed=1, best_fort=2)


def test_a_besieging_army_weighs_one_more_and_its_general_lightens_it():
    target = SiegeTarget(1, "Krakow", "POL", supply=20.9, army_size=20)
    assert target.over_supply  # 20 regiments and 1 for the siege against 20
    target.maneuver = 1
    assert not target.over_supply


def test_marching_days_follow_distance_and_terrain():
    world = ProvinceMap(neighbours={1: {2}, 2: {1, 3}, 3: {2}})
    positions = {1: (0.0, 0.0), 2: (20.0, 0.0), 3: (40.0, 0.0)}
    flat = march_days(world, positions, None, 1)
    assert flat == {1: 0.0, 2: 10.0, 3: 20.0}
    hills = TerrainMap({"hills": {"movement_cost": 1.4, "supply_limit": 5.0}}, {3: "hills"})
    assert march_days(world, positions, hills, 1)[3] == pytest.approx(24.0)


def test_supply_limits_and_the_plans_new_columns():
    campaign, _ = _plan()
    terrain = TerrainMap(
        {"farmlands": {"movement_cost": 1.1, "supply_limit": 10.0}}, {2: "farmlands"}
    )
    # Poznan: 6 + farmlands 10, development 25 (+50%), no coast, technology 0 (D-130).
    assert supply_limit(campaign, 2, terrain, 0, False) == 24.0
    assert supply_limit(campaign, 2, terrain, 12, True) == 48.0  # +50% coast, +100% techs
    assert supply_limit(campaign, 2, terrain, 0, False, "tropical") == 19.2  # -30%
    assert supply_limit(campaign, 5, None, 0, False) == pytest.approx(10.6)  # Viazma: winter 2
    (war,) = war_reports(campaign)
    world = ProvinceMap(neighbours={133: {1, 2}, 1: {133, 2, 3}, 2: {133, 1, 3}, 3: {1, 2}})
    positions = {133: (0.0, 0.0), 1: (18.0, 0.0), 2: (0.0, 18.0), 3: (18.0, 18.0)}
    plan = war_plan(campaign, war, province_map=world, positions=positions, terrain=terrain)
    poznan = next(s for s in plan.sieges if s.name == "Poznan")
    assert poznan.army == ("Main", 1) and poznan.days == pytest.approx(10)  # 18 px × 1.1 / 2
    assert poznan.fort_level == 2 and poznan.siege_days is not None
    krakow = next(s for s in plan.sieges if s.name == "Krakow")
    assert krakow.fort_level == 1  # a capital without a fort
    text = render_war_plan(campaign, [plan])
    assert "| Fort / siege | Supply |" in text
    assert "| Main, 1 move, ~10 days | level 2, ~" in text


def test_a_deal_weighs_its_aggressive_expansion_and_the_modes_limits(tmp_path: Path, monkeypatch):
    campaign, plan = _plan(60)
    deal = best_deal(plan.peace, [1, 4])  # Barlad (claimed) and Vilnius (no claim)
    assert deal.ae_harm is None  # not estimated
    deal.ae = ConquestAe("HAB", [], [], [Receiver("POL", 20.0, 40.0)])
    assert deal.ae_harm == "coalition" and deal.describe_ae(campaign) == "Polonia 40 → 60"
    deal.ae = ConquestAe("HAB", [], [], [Receiver("POL", 10.0, 30.0)])
    assert deal.ae_harm == "ae_edge"
    smaller = deal.without(deal.provinces[1])
    assert [p.name for p in smaller.provinces] == ["Barlad"] and smaller.reparations
    assert [p.name for p in smaller.left_out] == ["Vilnius"] and smaller.ae is None
    assert harms_of("make_peace", {"terms": "demand", "ae": "coalition"})[0] == {"coalition"}

    # While a prudent run chooses the deal, unclaimed provinces go until the AE is fine:
    # here Vilnius alone brings Poland to the edge.
    toolbox = Toolbox(campaign, None, tmp_path / "pc.json")
    toolbox.game_dir = tmp_path

    def fake_ae(chosen):
        added = 20.0 if any(p.name == "Vilnius" for p in chosen.provinces) else 0.0
        return ConquestAe("HAB", [], [], [Receiver("POL", added, 20.0)] if added else [])

    monkeypatch.setattr(toolbox, "_deal_ae", fake_ae)
    prudent = toolbox._peace_deal("POL", [], "prudent")
    assert [p.name for p in prudent.provinces] == [] and [p.name for p in prudent.left_out] == [
        "Vilnius"
    ]
    assert prudent.reparations and prudent.ae_harm is None
    urgent = toolbox._peace_deal("POL", [], "urgent")  # accepts the edge of a coalition
    assert [p.name for p in urgent.provinces] == ["Vilnius"] and urgent.ae_harm == "ae_edge"
    assert [p.name for p in toolbox._peace_deal("POL", [], None).provinces] == ["Vilnius"]
    assert [p.name for p in toolbox._peace_deal("POL", ["Vilnius"], "prudent").provinces] == [
        "Vilnius"
    ]  # what the caller asked for stays; the guard then weighs it


def test_breaches_the_generals_skill_a_siege_under_way_and_a_blockade():
    # D-118: a breach comes from a natural roll of 14 (less the breach bonus); progress
    # so far and a general's siege skill shorten the siege.
    assert siege_days(4, -2, seed=3, breach_bonus=3) < siege_days(4, -2, seed=3)
    assert siege_days(2, 0, seed=3, status=8, breaches=2) < siege_days(2, 0, seed=3)
    leader = "leader={ id=9 type=49 } "
    general = (
        'history={ 1530.1.1={ leader={ name="Karl" type=general siege=3 id={ id=9 type=49 } } } } '
    )
    campaign, _ = _plan(
        change='army={ id={ id=1 type=54 } name="Main" '
        + "=> "
        + general
        + "army={ id={ id=1 type=54 } "
        + leader
        + 'name="Main" '
    )
    world = ProvinceMap(
        neighbours={133: {1, 2}, 1: {133, 2, 3}, 2: {133, 1, 3, 900}, 3: {1, 2}, 900: {2}},
        sea={900},
    )
    (war,) = war_reports(campaign)
    poznan = next(
        s for s in war_plan(campaign, war, province_map=world).sieges if s.name == "Poznan"
    )
    assert poznan.general_siege == 3 and poznan.coastal and not poznan.blockaded
    assert poznan.blockade_days is not None and poznan.blockade_days <= poznan.siege_days
    assert "your general's siege skill adds +3" in _siege_note(poznan)
    blockaded, _ = _plan(change="garrison=2000.0 => garrison=2000.0 blockade=yes ")
    (war,) = war_reports(blockaded)
    poznan = next(
        s for s in war_plan(blockaded, war, province_map=world).sieges if s.name == "Poznan"
    )
    assert poznan.blockaded and poznan.blockade_days is None
    under_way, _ = _plan(
        change="active_war={ => combat={ siege_combat={ location=2 siege_status=6 breach=1 } }\n"
        "active_war={"
    )
    (war,) = war_reports(under_way)
    poznan = next(s for s in war_plan(under_way, war).sieges if s.name == "Poznan")
    assert (poznan.status, poznan.breaches) == (6, 1)
