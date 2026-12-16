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
        ("prudent", "declare_war", {"odds": 2.0, "coalition": "low", "cb": "yes"}, "allow"),
        ("prudent", "declare_war", {"odds": 1.2, "coalition": "low", "cb": "yes"}, "refuse"),
        ("urgent", "declare_war", {"odds": 1.2, "coalition": "low", "cb": "yes"}, "allow"),
        ("urgent", "declare_war", {"odds": 2.0, "coalition": "high", "cb": "yes"}, "refuse"),
        ("desperate", "declare_war", {"odds": 2.0, "coalition": "high", "cb": "yes"}, "allow"),
        ("desperate", "declare_war", {"odds": 0.8, "coalition": "low"}, "ask"),  # red line
        ("desperate", "declare_war", {}, "ask"),  # odds unknown
        ("urgent", "declare_war", {"odds": 2.0, "coalition": "low", "cb": "none"}, "refuse"),
        ("desperate", "declare_war", {"odds": 2.0, "coalition": "low", "cb": "none"}, "allow"),
        ("desperate", "declare_war", {"odds": 2.0, "coalition": "low"}, "ask"),  # cb unknown
        ("prudent", "seize_land", {}, "refuse"),
        ("prudent", "revoke_privilege", {}, "refuse"),
        ("urgent", "seize_land", {}, "allow"),
        ("desperate", "annex_subject", {}, "ask"),  # cannot be undone
        ("prudent", "build_building", {"left": 20.0, "expenses": 10.0}, "refuse"),
        ("prudent", "build_building", {"left": 40.0, "expenses": 10.0}, "allow"),
        ("prudent", "hire_advisor", {"balance": -1.0}, "refuse"),
        ("prudent", "hire_advisor", {"balance": 3.0}, "allow"),
        ("urgent", "take_loan", {"loans": 2, "max_loans": 3}, "allow"),
        ("urgent", "take_loan", {"loans": 3, "max_loans": 3}, "ask"),
        ("prudent", "take_loan", {}, "refuse"),
        ("urgent", "take_loan", {}, "allow"),
        ("desperate", "cede_provinces", {}, "ask"),
    ],
)
def test_each_mode_accepts_its_own_costs(mode, kind, facts, verdict):
    assert guard(mode, kind, facts).verdict == verdict


def _war(side: str, score: float) -> SimpleNamespace:
    return SimpleNamespace(
        name="Conquest of Ceuta", side=side, quarterly_score=score, their_side=["MOR"]
    )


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


def test_a_stop_survives_a_tool_that_loaded_the_state_before_it(tmp_path: Path):
    path = autonomy_path(tmp_path / "player_context.json")
    save(path, start(1, "x", "prudent", "1444.11.11", None))
    busy = load(path)  # a tool works on it...
    request_stop(path)  # ...the player presses Stop...
    save(path, busy)  # ...and the tool writes what it had
    assert load(path).stop_requested is True
    save(path, start(1, "x", "prudent", "1444.11.11", None))
    assert load(path).stop_requested is False  # another run: an old Stop does not count


def test_no_action_is_prepared_once_stop_is_pressed(tmp_path: Path, monkeypatch):
    context = tmp_path / "player_context.json"
    path = autonomy_path(context)
    toolbox = Toolbox(campaign(), None, context)
    goal = _goal(toolbox, "Save 300 ducats", 300)
    toolbox.run("start_autonomy", {"goal": goal})
    request_stop(path)
    text = toolbox.run("prepare_action", {"kind": "raise_stability"})
    assert "**STOP**: the player pressed Stop" in text
    state = load(path)
    assert state.status == "stopped" and state.actions == []
    # Pressed while the action is being checked: stopped as well.
    toolbox.run("start_autonomy", {"goal": goal})
    facts = toolbox._action_facts
    monkeypatch.setattr(toolbox, "_action_facts", lambda *a: request_stop(path) and facts(*a))
    assert "**STOP**" in toolbox.run("prepare_action", {"kind": "raise_stability"})
    assert load(path).status == "stopped" and load(path).actions == []


def test_a_running_run_is_not_started_over(tmp_path: Path):
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context)
    goal = _goal(toolbox, "Save 300 ducats", 300)
    toolbox.run("start_autonomy", {"goal": goal, "drill": True})
    toolbox.run("start_autonomy", {"goal": goal})  # a drill has nothing to lose
    toolbox.run("autonomy_note", {"text": "my plan"})
    for drill in (True, False):
        with pytest.raises(ToolInputError, match="already running.*autonomy_resume"):
            toolbox.run("start_autonomy", {"goal": goal, "drill": drill})
    assert any(e["text"] == "my plan" for e in load(autonomy_path(context)).diary)
    toolbox.run("stop_autonomy", {})
    toolbox.run("start_autonomy", {"goal": goal})
    previous = load(autonomy_path(context).with_name("autonomy_previous.json"))
    assert any(e["text"] == "my plan" for e in previous.diary)  # the last run is kept


def test_the_stop_shortcut_is_held_only_while_claude_plays(tmp_path: Path, monkeypatch):
    calls: list[str] = []

    class Key:
        def __init__(self, text, action):
            self.text, self.action, self.registered = text, action, True

        def start(self):
            calls.append("start")

        def stop(self):
            calls.append("stop")

    monkeypatch.setattr("chancellor.app.ui.GlobalHotkey", Key)
    path = autonomy_path(tmp_path / "player_context.json")
    api = PanelApi(SimpleNamespace())
    api._autonomy_file, api._stop_keys = path, "ctrl+shift+x"
    events, told = [], []
    api._emit = lambda name, detail: events.append(detail)
    api._notify = lambda title, text: told.append(title)
    save(path, start(1, "x", "prudent", "1444.11.11", None))
    api._listen_for_stop(True)
    api._listen_for_stop(True)
    assert calls == ["start"]
    assert api.autonomy()["autonomy"]["stop_keys"] == "Ctrl+Shift+X"
    api._stop_hotkey.action()
    assert load(path).stop_requested and events[-1]["stop_requested"]
    assert told == ["EU4 Chancellor: Stop received"]
    api._listen_for_stop(False)
    assert calls == ["start", "stop"] and api._stop_hotkey is None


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


def test_the_diary_tells_the_run(tmp_path: Path):
    """D-075: start, actions with their reason, events, notes, checks, progress, stop."""
    from chancellor.game.events import EventLibrary, parse_event_file  # noqa: PLC0415

    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context)
    goal = _goal(toolbox, "Save 300 ducats", 300)
    toolbox.run("start_autonomy", {"goal": goal, "mode": "prudent"})
    toolbox.run("prepare_action", {"kind": "raise_stability", "why": "Stability +1 saves money."})
    toolbox.run("prepare_action", {"kind": "take_loan"})  # refused by the prudent mode
    events = "country_event = { id = t.1 title = t.1.t option = { name = t.1.a } }"
    toolbox.__dict__["_events"] = EventLibrary(parse_event_file(events))
    toolbox.run("get_event", {"title": "t.1"})
    assert "Noted" in toolbox.run("autonomy_note", {"text": "Chose A: it costs nothing."})
    later = campaign(
        "1445.3.1",
        WORLD.replace("stability=1.0", "stability=2.0").replace("treasury=150.0", "treasury=200.0"),
    )
    after = Toolbox(later, None, context)
    after.run("verify_action", {"id": 1})
    after.run("autonomy_status", {})  # the goal moved: 150 → 200
    after.run("stop_autonomy", {"reason": "the player wants to play"})
    state = load(autonomy_path(context))
    assert [e["kind"] for e in state.diary] == [
        "start",
        "action",
        "action",
        "event",
        "note",
        "verified",
        "progress",
        "stop",
    ]
    start_entry, why, refused = state.diary[:3]
    assert "Goal #1: Save 300 ducats (prudent mode)" in start_entry["text"]
    assert "(now 150" in start_entry["progress"]
    assert why["text"] == "Raise stability by one (#1): allowed. Why: Stability +1 saves money."
    assert refused["text"] == "Take a loan: refused by the prudent mode"
    assert state.diary[3]["text"].endswith("(`t.1`)")
    assert state.diary[5]["done"] == "yes" and state.diary[5]["date"] == "1445.3.1"
    report = after.run("autonomy_status", {})
    assert "## Report of the run" in report and "## The loop" not in report
    assert "From 1444.11.11 to 1445.3.1; 2 actions prepared, 1 seen done in a save, 1 events" in (
        report
    )
    assert "- Goal at the end: 0 of 1 reached: treasury of you >= 300 (now 200)" in report
    assert "- 1445.3.1 · stop: the player wants to play" in report
    # The panel gets the latest entries and a summary.
    api = PanelApi(SimpleNamespace())
    api._autonomy_file = autonomy_path(context)
    shown = api.autonomy()["autonomy"]
    assert shown["entries"] == 8 and len(shown["diary"]) == 8
    assert shown["summary"] == "2 actions prepared, 1 seen done"
    with pytest.raises(ToolInputError, match="not running"):
        after.run("autonomy_note", {"text": "x"})


def test_the_diary_keeps_its_start_and_shows_the_latest_while_running():
    from chancellor.context.autonomy import DIARY_KEPT, note, render_diary  # noqa: PLC0415

    state = start(1, "x", "prudent", "1444.11.11", None)
    note(state, "1444.11.11", "start", "Goal #1: x")
    for i in range(DIARY_KEPT + 5):
        note(state, "1445.1.1", "note", f"n{i}")
    assert len(state.diary) == DIARY_KEPT and state.diary[0]["kind"] == "start"
    latest = render_diary(state, 3)
    assert latest[0] == "## Diary (latest)" and f"- … {DIARY_KEPT - 3} earlier entries" in latest


SETBACK_WORLD = """
countries={
    POR={ owned_provinces={ 227 228 229 230 } capital=227 treasury=150.0 stability=1.0
          war_exhaustion=0.0 overextension_percentage=0.0 }
}
provinces={
    -227={ owner="POR" controller="POR" } -228={ owner="POR" controller="POR" }
    -229={ owner="POR" controller="POR" } -230={ owner="POR" controller="POR" }
}
"""


def _setbacks(mode: str = "prudent", change: str = "", live=None):
    from chancellor.context.autonomy import check_setbacks  # noqa: PLC0415

    world = SETBACK_WORLD
    for part in filter(None, change.split(" ; ")):
        old, new = part.split(" => ")
        assert old in world
        world = world.replace(old, new)
    return check_setbacks(campaign(world=world), mode, live)


@pytest.mark.parametrize(
    ("mode", "change", "expected"),
    [
        ("prudent", "", []),
        ("prudent", "stability=1.0 => stability=-3.0", [("stop", "stability fell to -3")]),
        (
            "prudent",
            "stability=1.0 => stability=-2.0",
            [("warn", "stability is -2; at -3 the run stops")],
        ),
        (
            "prudent",
            "war_exhaustion=0.0 => war_exhaustion=10.5",
            [("stop", "war exhaustion reached 10 (the prudent limit: 10)")],
        ),
        ("desperate", "war_exhaustion=0.0 => war_exhaustion=10.5", []),
        (
            "desperate",
            "war_exhaustion=0.0 => war_exhaustion=12.0",
            [("warn", "war exhaustion is 12; at 15 the run stops")],
        ),
        (
            "urgent",
            "overextension_percentage=0.0 => overextension_percentage=1.1",
            [("stop", "overextension reached 110% (the urgent limit: 100%)")],
        ),
        (
            "desperate",
            "overextension_percentage=0.0 => overextension_percentage=1.2",
            [("warn", "overextension is 120%; at 150% the run stops")],
        ),
        (
            "prudent",
            '-227={ owner="POR" controller="POR" } => -227={ owner="POR" controller="REB" }',
            [("stop", "rebels hold the capital")],
        ),
        (
            "prudent",
            '-228={ owner="POR" controller="POR" } => -228={ owner="POR" controller="REB" }',
            [("warn", "rebels hold 1 province")],
        ),
        (
            "prudent",
            '-228={ owner="POR" controller="POR" } => -228={ owner="POR" controller="REB" } ; '
            '-229={ owner="POR" controller="POR" } => -229={ owner="POR" controller="REB" } ; '
            '-230={ owner="POR" controller="POR" } => -230={ owner="POR" controller="REB" }',
            [("stop", "rebels hold 3 provinces")],
        ),
        (
            "urgent",
            'stability=1.0 => stability=1.0 coalition_against_us="CAS" coalition_against_us="ARA"',
            [("stop", "a coalition of 2 countries has formed against you")],
        ),
        (
            "desperate",
            'stability=1.0 => stability=1.0 coalition_against_us="CAS"',
            [("warn", "a coalition of 1 country has formed against you")],
        ),
    ],
)
def test_setbacks_stop_or_warn_by_mode(mode, change, expected):
    assert _setbacks(mode, change) == expected


def test_setbacks_read_the_probes_newer_figures():
    assert _setbacks(live={"stability": -3.0}) == [("stop", "stability fell to -3")]
    assert _setbacks("prudent", "stability=1.0 => stability=-3.0", {"stability": 0.0}) == []


def test_the_status_warns_then_stops(tmp_path: Path):
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(
        campaign(world=SETBACK_WORLD.replace("stability=1.0", "stability=-2.0")), None, context
    )
    toolbox.run("start_autonomy", {"goal": _goal(toolbox, "Save 900 ducats", 900)})
    status = toolbox.run("autonomy_status", {})
    assert (
        "## Warnings" in status and "- stability is -2; at -3 the run stops: deal with it" in status
    )
    worse = SETBACK_WORLD.replace("stability=1.0", "stability=-3.0")
    stopped = Toolbox(campaign("1445.1.1", worse), None, context).run("autonomy_status", {})
    assert "**STOP**: stability fell to -3" in stopped
    state = load(autonomy_path(context))
    assert (state.status, state.diary[-1]["kind"]) == ("ended", "stop")


def test_event_choices_from_the_game_log_reach_the_diary(tmp_path: Path):
    """D-083: event 5090 cost 50 adm in the first run, picked without get_event."""
    from chancellor.game.events import EventLibrary, parse_event_file  # noqa: PLC0415

    pulse = "[effectimplementation.cpp:25382]: EVENT [{}]:CHANCELLOR|heartbeat|1|1|Portugal\n"
    choice = "[eventwindow.cpp:486]: Selected event option {} for event {}\n"
    log = tmp_path / "game.log"
    # The player answered t.1 before the run began: not the run's.
    log.write_text(pulse.format("1444.11.20") + choice.format(0, "t.1"), encoding="cp1252")
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context, log)
    events = (
        "country_event = { id = t.1 title = t.1.t option = { name = t.1.a } }\n"
        "country_event = { id = t.2 title = t.2.t option = { name = t.2.a } "
        "option = { name = t.2.b add_adm_power = -50 } }\n"
        "country_event = { id = t.3 title = t.3.t option = { name = t.3.a } }\n"
    )
    toolbox.__dict__["_events"] = EventLibrary(parse_event_file(events))
    toolbox.game_dir = tmp_path  # the event library is there (set above)
    toolbox.run("start_autonomy", {"goal": _goal(toolbox, "Save 900 ducats", 900)})
    toolbox.run("get_event", {"title": "t.3"})  # looked up first: not a warning
    # Then, while it runs, t.2 is answered unseen and t.3 after the lookup.
    with log.open("a", encoding="cp1252") as file:
        file.write(pulse.format("1445.1.22") + choice.format(1, "t.2") + choice.format(0, "t.3"))
    status = toolbox.run("autonomy_status", {})
    assert "an event was answered unseen: «t.2» (`t.2`): option B «t.2.b» chosen" in status
    assert "(costs: adm power -50); NOT checked with get_event first" in status
    diary = load(autonomy_path(context)).diary
    choices = [e for e in diary if e.get("choice")]
    assert [e["choice"] for e in choices] == ["1445.1.22|t.2|1", "1445.1.22|t.3|0"]
    assert "NOT checked" not in choices[1]["text"]
    toolbox.run("autonomy_status", {})  # nothing new: written once
    assert len([e for e in load(autonomy_path(context)).diary if e.get("choice")]) == 2


@pytest.mark.parametrize(
    ("at_war", "warnings", "goal_waits", "unseen", "speed"),
    [
        (True, [], True, False, 2),  # war first, whatever the goal
        (False, ["stability is -2"], True, False, 2),
        (False, [], True, True, 2),  # an event slipped through: slow down
        (False, [], True, False, 5),  # only time is needed
        (False, [], False, False, 3),
    ],
)
def test_the_pace_slows_down_when_things_move(at_war, warnings, goal_waits, unseen, speed):
    from chancellor.context.autonomy import pace  # noqa: PLC0415

    assert pace(at_war, warnings, goal_waits, unseen).speed == speed


def test_the_status_gives_the_pace_and_keys(tmp_path: Path):
    """D-085: the user plays at full speed; Claude needs time to see what happens."""
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context)
    text = toolbox.run("start_autonomy", {"goal": _goal(toolbox, "Save 900 ducats", 900)})
    assert "## Pace" in text
    assert "- Speed 5 (fastest): only time is needed for the goal." in text
    assert "Let about two or three months pass, then pause (Space)" in text
    assert "Use keys, not clicks" in text
    drill = Toolbox(campaign(), None, tmp_path / "d" / "player_context.json")
    goal = _goal(drill, "Save 900 ducats", 900)
    assert "## Pace" not in drill.run("start_autonomy", {"goal": goal, "drill": True})


def test_a_long_conversation_hands_the_run_to_a_fresh_one(tmp_path: Path):
    """D-086: screenshots stay in a conversation and are paid again at every step."""
    from chancellor.context.autonomy import FRESH_AFTER_CHECKS  # noqa: PLC0415

    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context)
    toolbox.run("start_autonomy", {"goal": _goal(toolbox, "Save 900 ducats", 900)})
    toolbox.run("autonomy_note", {"text": "Plan: let time pass, raise stability at +1."})
    toolbox.run("prepare_action", {"kind": "raise_stability", "why": "cheaper later"})
    for _ in range(FRESH_AFTER_CHECKS - 2):
        assert "fresh conversation" not in toolbox.run("autonomy_status", {})
    text = toolbox.run("autonomy_status", {})
    assert "## Time for a fresh conversation" in text
    assert f"{FRESH_AFTER_CHECKS} checks in this conversation" in text
    assert "«continúa el modo autónomo»" in text and "autonomy_resume" in text
    # The new conversation: the brief, then the status, and the count starts again.
    brief = toolbox.run("autonomy_resume", {})
    assert brief.startswith("# Resuming the autonomous mode in a new conversation")
    assert "- Goal #1: Save 900 ducats (prudent mode)" in brief
    assert "- Your latest plan (1444.11.11): Plan: let time pass, raise stability at +1." in brief
    assert "  - #1 Raise stability by one (prepared on 1444.11.11)" in brief
    assert "# Autonomous mode: RUNNING" in brief and "## The loop" in brief
    assert "fresh conversation" not in brief.split("---")[1]
    state = load(autonomy_path(context))
    assert (state.checks, state.diary[-1]["kind"]) == (0, "resume")


def test_six_game_months_also_call_for_a_fresh_conversation(tmp_path: Path):
    from chancellor.context.autonomy import fresh_conversation_due  # noqa: PLC0415

    state = start(1, "x", "prudent", "1444.11.11", None)
    assert fresh_conversation_due(state, "1445.4.1") is None
    assert fresh_conversation_due(state, "1445.5.11") == "6 game months in this conversation"
    state.conversation_from = "1445.5.1"
    assert fresh_conversation_due(state, "1445.6.1") is None
    # Without a run, resuming only says it is off.
    off = Toolbox(campaign(), None, tmp_path / "player_context.json").run("autonomy_resume", {})
    assert off.startswith("# Autonomous mode: off")
