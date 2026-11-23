"""The autonomous mode: goal, mode, guardrails and stops (D-070)."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from chancellor.app.ui import PanelApi
from chancellor.context.autonomy import (
    AutonomyError,
    autonomy_path,
    check_stop,
    guard,
    load,
    request_stop,
    save,
    start,
)
from chancellor.context.campaign import Campaign
from chancellor.context.tools import Toolbox, ToolInputError
from chancellor.game.localisation import Localisation
from chancellor.save.parser import parse

WORLD = """
countries={
    POR={ owned_provinces={ 227 } capital=227 treasury=150.0 stability=1.0
          powers={ 300 100 100 } technology={ adm_tech=3 dip_tech=3 mil_tech=3 } }
    CAS={ owned_provinces={ 217 } }
}
provinces={
    -227={ owner="POR" controller="POR" cores={ "POR" } name="Lisboa" }
    -217={ owner="CAS" controller="CAS" cores={ "CAS" } name="Castilla" }
}
"""


def campaign(date: str = "1444.11.11", world: str = WORLD) -> Campaign:
    return Campaign(
        {"player": "POR", "date": date}, parse(world), Localisation({"POR": "Portugal"})
    )


def test_start_checks_the_mode_and_the_limit():
    state = start(1, "Save 300 ducats", "urgent", "1444.11.11", 5)
    assert (state.mode, state.until, state.running) == ("urgent", "1449.11.11", True)
    assert start(1, "x", "prudent", "1444.11.11", None).until is None
    with pytest.raises(AutonomyError, match="Unknown mode"):
        start(1, "x", "reckless", "1444.11.11", None)
    with pytest.raises(AutonomyError, match="positive"):
        start(1, "x", "prudent", "1444.11.11", 0)


@pytest.mark.parametrize(
    ("mode", "kind", "facts", "verdict"),
    [
        ("prudent", "raise_stability", {}, "allow"),
        ("prudent", "declare_war", {"odds": 2.0, "coalition": "low"}, "allow"),
        ("prudent", "declare_war", {"odds": 1.2, "coalition": "low"}, "refuse"),
        ("urgent", "declare_war", {"odds": 1.2, "coalition": "low"}, "allow"),
        ("urgent", "declare_war", {"odds": 2.0, "coalition": "high"}, "refuse"),
        ("desperate", "declare_war", {"odds": 2.0, "coalition": "high"}, "allow"),
        ("desperate", "declare_war", {"odds": 0.8, "coalition": "low"}, "ask"),  # red line
        ("desperate", "declare_war", {}, "ask"),  # odds unknown
        ("prudent", "take_loan", {}, "refuse"),
        ("urgent", "take_loan", {}, "allow"),
        ("desperate", "cede_provinces", {}, "ask"),
    ],
)
def test_each_mode_accepts_its_own_costs(mode, kind, facts, verdict):
    assert guard(mode, kind, facts).verdict == verdict


def _war(side: str, score: float) -> SimpleNamespace:
    return SimpleNamespace(name="Conquest of Ceuta", side=side, quarterly_score=score)


def test_the_stops():
    state = start(1, "x", "prudent", "1444.11.11", 2)
    assert check_stop(campaign(), state, False, []) is None
    assert check_stop(campaign(), state, True, [])[0] == "done"
    assert check_stop(campaign("1446.11.11"), state, False, [])[0] == "ended"
    assert check_stop(campaign(), state, None, [_war("attacker", -60)])[0] == "ended"
    assert check_stop(campaign(), state, None, [_war("defender", 60)])[0] == "ended"
    assert check_stop(campaign(), state, None, [_war("attacker", 60)]) is None
    bankrupt = WORLD.replace("stability=1.0", 'stability=1.0 modifier={ modifier="bankruptcy" }')
    assert "bankrupt" in check_stop(campaign(world=bankrupt), state, None, [])[1]
    state.stop_requested = True
    assert check_stop(campaign(), state, False, []) == ("stopped", "the player pressed Stop")


def test_the_state_round_trips_and_stop_is_requested(tmp_path: Path):
    path = autonomy_path(tmp_path / "player_context.json")
    assert load(path) is None and request_stop(path) is None
    save(path, start(3, "Save 300 ducats", "prudent", "1444.11.11", None))
    assert request_stop(path).stop_requested is True
    assert load(path).stop_requested is True


def _goal(toolbox: Toolbox, text: str, value: float) -> int:
    toolbox.run("update_player_context", {"action": "add", "kind": "goal", "text": text})
    context = toolbox.run("get_player_context", {})
    goal_id = max(int(n) for n in re.findall(r"- #(\d+) ", context))  # the newest
    condition = {"metric": "treasury", "op": ">=", "value": value}
    toolbox.run(
        "track_goal", {"goal": goal_id, "measures": [{"kind": "metric", "condition": condition}]}
    )
    return goal_id


def test_a_run_from_start_to_stop(tmp_path: Path):
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context)
    toolbox.run("update_player_context", {"action": "add", "kind": "goal", "text": "Unmeasured"})
    with pytest.raises(ToolInputError, match="not measured"):
        toolbox.run("start_autonomy", {"goal": 1})
    with pytest.raises(ToolInputError, match="No goal #9"):
        toolbox.run("start_autonomy", {"goal": 9})
    goal = _goal(toolbox, "Save 300 ducats", 300)
    text = toolbox.run("start_autonomy", {"goal": goal, "mode": "prudent", "years": 10})
    assert text.startswith("# Autonomous mode: RUNNING")
    assert "Goal #2: Save 300 ducats" in text and "## The loop" in text
    # While it runs, an allowed action needs no confirmation and is logged.
    prepared = toolbox.run("prepare_action", {"kind": "raise_stability"})
    assert "CONFIRM" not in prepared and "3. then click" in prepared
    assert load(autonomy_path(context)).actions == [1]
    # The player presses Stop in the panel; the next status check stops it.
    request_stop(autonomy_path(context))
    stopped = toolbox.run("autonomy_status", {})
    assert "**STOP**: the player pressed Stop" in stopped
    assert load(autonomy_path(context)).status == "stopped"
    assert "Not running" in toolbox.run("autonomy_status", {})
    # Outside autonomy, actions are confirmed with the player again.
    assert "CONFIRM with the player" in toolbox.run("prepare_action", {"kind": "raise_stability"})


def test_the_goal_met_ends_it(tmp_path: Path):
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context)
    with pytest.raises(ToolInputError, match="already reached"):
        toolbox.run("start_autonomy", {"goal": _goal(toolbox, "Save 100 ducats", 100)})
    toolbox.run("start_autonomy", {"goal": _goal(toolbox, "Save 200 ducats", 200)})
    richer = campaign("1445.3.1", WORLD.replace("treasury=150.0", "treasury=250.0"))
    status = Toolbox(richer, None, context).run("autonomy_status", {})
    assert "**STOP**: the goal is reached" in status
    assert load(autonomy_path(context)).status == "done"


def test_a_mode_refuses_an_action(tmp_path: Path):
    world = WORLD.replace(
        "    CAS={ owned_provinces={ 217 } }", "    CAS={ owned_provinces={ 217 } }"
    )
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(world=world), None, context)
    toolbox.run("start_autonomy", {"goal": _goal(toolbox, "Save 900 ducats", 900)})
    # No regiments on either side: the odds cannot favour Portugal, so a red line asks.
    text = toolbox.run("prepare_action", {"kind": "declare_war", "target": "CAS"})
    assert "red line" in text and "ASK THE PLAYER" in text


def test_the_panel_shows_and_stops_it(tmp_path: Path):
    path = autonomy_path(tmp_path / "player_context.json")
    api = PanelApi(SimpleNamespace())
    assert api.stop_autonomy()["ok"] is False  # no save folder
    api._autonomy_file = path
    assert api.autonomy() == {"ok": True, "autonomy": None}
    assert api.stop_autonomy()["ok"] is False  # not running
    save(path, start(1, "Save 300 ducats", "urgent", "1444.11.11", None))
    shown = api.autonomy()["autonomy"]
    assert shown["running"] and shown["mode"] == "urgent"
    assert api.stop_autonomy()["autonomy"]["stop_requested"] is True
    events: list[tuple[str, object]] = []
    api._emit = lambda name, detail: events.append((name, detail))
    waits = iter([False, False, True])
    api._stop_icon = SimpleNamespace(wait=lambda _interval: next(waits))
    api._watch_autonomy(path, interval=0)
    assert len(events) == 1 and events[0][0] == "autonomy-changed"  # once per change


def test_conceding_a_peace_is_a_red_line_and_a_loan_needs_urgency():
    assert guard("desperate", "make_peace", {"terms": "concede"}).verdict == "ask"
    assert guard("prudent", "make_peace", {"terms": "white_peace"}).verdict == "allow"
    assert guard("prudent", "take_loan", {}).verdict == "refuse"
    assert guard("urgent", "take_loan", {}).verdict == "allow"
