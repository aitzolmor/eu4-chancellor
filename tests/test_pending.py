# ruff: noqa: E501  (the fixture keeps each province on one line)
"""What is pending and when: the pace waits exactly as long as needed (D-088)."""

from types import SimpleNamespace

from chancellor.context.autonomy import pace
from chancellor.context.campaign import Campaign
from chancellor.context.pending import Pending, add_months, pending
from chancellor.game.localisation import Localisation
from chancellor.save.parser import parse

WORLD = """
countries={
    POR={ owned_provinces={ 227 228 } treasury=100.0 neighbours={ CAS }
          rival={ country="MOR" }
          active_relations={ CAS={ truce=yes last_war=1438.1.1 last_warscore=20 }
                             FRA={ truce=yes last_war=1438.1.1 last_warscore=20 } } }
    CAS={ owned_provinces={ 217 } active_relations={ POR={ truce=yes last_war=1438.1.1 last_warscore=20 } } }
    FRA={ owned_provinces={ 183 } active_relations={ POR={ truce=yes last_war=1438.1.1 last_warscore=20 } } }
}
provinces={
    -227={ owner="POR" name="Lisboa" building_construction={ date=1445.3.1 building=5 } }
    -228={ owner="POR" name="Porto" military_construction={ date=1444.12.20 type="halberd_infantry" } }
}
"""
TREASURY = [{"metric": "treasury", "op": ">=", "value": 160, "country": "", "other": ""}]


def campaign() -> Campaign:
    return Campaign(
        {"player": "POR", "date": "1444.11.11"}, parse(WORLD), Localisation({"CAS": "Castilla"})
    )


def test_months_are_added_to_game_dates():
    assert add_months("1444.11.11", 2) == "1445.1.11"
    assert add_months("1444.11.11", 1.5) == "1444.12.26"
    assert add_months("1444.12.27", 0.1) == "1445.1.2"


def test_the_goal_constructions_and_truces_have_dates():
    found = pending(campaign(), "POR", goal_conditions=TREASURY, monthly_balance=20.0)
    # Castile is a neighbour, so its truce counts; France is neither neighbour nor rival.
    assert [(p.date, p.what) for p in found] == [
        ("1444.12.20", "a halberd_infantry regiment finishes in Porto"),
        ("1445.1.1", "the truce with Castilla ends (estimated)"),
        ("1445.2.11", "the goal: 160 ducats (now 100, +20.0 a month)"),
        ("1445.3.1", "a building finishes in Lisboa"),
    ]
    assert found[2].goal and found[2].months == 3.0


def test_live_figures_and_monarch_power_count_too():
    power = SimpleNamespace(points={"adm": 50}, monthly={"adm": 5.0}, techs={})
    conditions = [{"metric": "adm_power", "op": ">=", "value": 100}]
    (goal,) = [
        p for p in pending(campaign(), "POR", goal_conditions=conditions, power=power) if p.goal
    ]
    assert goal.date == "1445.9.11" and goal.what.startswith("the goal: 100 adm power")
    live = pending(
        campaign(), "POR", goal_conditions=TREASURY, monthly_balance=20.0, live={"treasury": 170}
    )
    assert not any(p.goal for p in live)  # already reached by the probe's figures


def test_the_pace_waits_until_the_first_date_but_no_longer_than_six_months():
    soon = [Pending("1445.1.1", "a building finishes in Lisboa")]
    calm = pace(False, [], True, upcoming=soon, today="1444.11.11")
    assert (calm.speed, calm.until, calm.why) == (
        5,
        "1445.1.1",
        "next: a building finishes in Lisboa",
    )
    far = [Pending("1447.1.1", "the truce with Castilla ends (estimated)")]
    assert pace(False, [], False, upcoming=far, today="1444.11.11").until == "1445.5.11"
    slow_goal = [Pending("1600.1.1", "the goal: 9000 ducats", goal=True, months=400.0)]
    stuck = pace(False, [], True, upcoming=slow_goal, today="1444.11.11")
    assert stuck.until is None and "waiting alone will not reach it" in stuck.why
    assert stuck.upcoming == ["- the goal: 9000 ducats: 33 years away at this rate"]
    assert pace(True, [], True, upcoming=soon).speed == 2  # war comes first
