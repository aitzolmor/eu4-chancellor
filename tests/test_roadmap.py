"""The campaign's roadmap: steps measured on every save (D-094)."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from chancellor.app.ui import PanelApi
from chancellor.context.autonomy import autonomy_path
from chancellor.context.autonomy import load as load_autonomy
from chancellor.context.campaign import Campaign
from chancellor.context.tools import Toolbox, ToolInputError
from chancellor.game.localisation import Localisation
from chancellor.player.goals import Progress
from chancellor.player.roadmap import (
    Roadmap,
    RoadmapError,
    Step,
    StepStatus,
    from_dict,
    statuses,
    to_dict,
    validate,
)
from chancellor.save.parser import parse

WORLD = """
countries={
    HAB={ owned_provinces={ 1 } subjects={ HOL } raw_development=900.0 }
    HOL={ owned_provinces={ 3 } overlord=HAB }
    GEL={ owned_provinces={ 4 } }
}
diplomacy={ dependency={ first="HAB" second="HOL" subject_type="vassal" } }
provinces={ -1={ owner="HAB" } -3={ owner="HOL" } -4={ owner="GEL" } }
"""
NAMES = {"HAB": "Austria", "HOL": "Holanda", "GEL": "Gelre"}


def _toolbox(tmp_path: Path, date: str = "1535.8.2") -> Toolbox:
    campaign = Campaign({"player": "HAB", "date": date}, parse(WORLD), Localisation(NAMES))
    return Toolbox(campaign, None, tmp_path / "context.json")


def test_steps_are_validated_and_round_trip():
    summary, steps, measures = validate(
        " The Low Countries. ",
        [
            {
                "title": "Vassalise Holland",
                "by": 1540,
                "measures": [{"kind": "country", "key": "HOL", "state": "subject"}],
            },
            {"title": "Ally Bohemia", "done": True},
        ],
    )
    assert summary == "The Low Countries." and steps[0].by == 1540 and steps[1].done
    assert measures[0][0].kind == "country" and measures[1] == []
    for bad, message in (
        ([], "at least one step"),
        ([{"why": "x"}], "Step 1 needs a title"),
        ([{"title": "x", "by": "1540"}], "whole number"),
        ([{"title": "x", "measures": [{"kind": "nope"}]}], "Step 1: Unknown kind"),
        ([{"title": str(n)} for n in range(13)], "at most 12"),
    ):
        with pytest.raises(RoadmapError, match=message):
            validate("", bad)
    roadmap = Roadmap(
        "s", [Step("a", by=1540, measures=[{"kind": "mission", "key": "x"}])], "1535.8.2"
    )
    assert from_dict(to_dict(roadmap)) == roadmap
    assert from_dict({}) is None


def test_the_first_step_not_done_is_current_and_a_past_year_is_late():
    roadmap = Roadmap("", [Step("a"), Step("b", by=1530), Step("c", done=True), Step("d")])
    reached = Progress(None, "x", True, 1.0)  # type: ignore[arg-type]
    half = Progress(None, "y", False, 0.5)  # type: ignore[arg-type]
    found = statuses(roadmap, [[reached], [half], [], []], 1535)
    assert [s.state for s in found] == ["done", "current", "done", "next"]
    assert [s.late for s in found] == [False, True, False, False]
    assert found[1].share == 0.5 and found[3].share is None
    unknown = Progress(None, "z", False, None)  # type: ignore[arg-type]
    assert StepStatus(Step("e"), "next", False, [half, unknown]).share == 0.25


def test_the_tools_and_the_panel(tmp_path: Path):
    toolbox = _toolbox(tmp_path)
    assert "No roadmap yet" in toolbox.run("get_roadmap", {})
    assert toolbox.roadmap() is None
    toolbox.run("update_player_context", {"action": "add", "kind": "goal", "text": "Take Gelre"})
    goal_id = int(toolbox.run("get_player_context", {}).split("- #")[1].split(" ")[0])
    toolbox.run(
        "track_goal",
        {"goal": goal_id, "measures": [{"kind": "country", "key": "Gelre", "state": "gone"}]},
    )
    text = toolbox.run(
        "set_roadmap",
        {
            "summary": "Austria over the Low Countries.",
            "steps": [
                {
                    "title": "Vassalise Holland",
                    "why": "a foothold",
                    "measures": [{"kind": "country", "key": "Holanda", "state": "subject"}],
                },
                {"title": "Take Gelre", "by": 1530, "goal": goal_id},
                {"title": "Ally Bohemia"},
            ],
        },
    )
    assert "# Roadmap: Austria (HAB)" in text and "1 of 3 steps done" in text
    assert "1. [x] Vassalise Holland" in text and "✓ Holanda is your subject" in text
    assert "2. [ ] Take Gelre (by 1530) — **current**, **late**" in text
    assert f"   - Goal #{goal_id}" in text and "Gelre still exists" in text
    assert "3. [ ] Ally Bohemia" in text and "Not measured: mark it done" in text
    assert "panel's Roadmap tab" in text
    view = toolbox.roadmap()
    assert view["done"] == 1 and view["summary"] == "Austria over the Low Countries."
    assert [s["state"] for s in view["steps"]] == ["done", "current", "next"]
    assert view["steps"][1]["late"] and view["steps"][1]["share"] == 0.0
    assert view["steps"][0]["progress"] == [{"text": "Holanda is your subject", "done": True}]
    # Stored with the campaign: a later save of it reads the same roadmap.
    assert "1 of 3 steps done" in _toolbox(tmp_path, "1536.1.1").run("get_roadmap", {})
    with pytest.raises(ToolInputError, match="no goal #999"):
        toolbox.run("set_roadmap", {"steps": [{"title": "x", "goal": 999}]})
    with pytest.raises(ToolInputError, match="needs a title"):
        toolbox.run("set_roadmap", {"steps": [{"why": "x"}]})


def test_the_panel_serves_it(tmp_path: Path):
    toolbox = _toolbox(tmp_path)
    api = PanelApi(SimpleNamespace(toolbox=lambda: toolbox))
    assert api.roadmap() == {"ok": True, "roadmap": None}
    toolbox.run("set_roadmap", {"steps": [{"title": "Ally Bohemia"}]})
    result = api.roadmap()
    assert result["ok"] and result["roadmap"]["steps"][0]["state"] == "current"


def test_the_autonomous_mode_follows_the_roadmaps_current_step(tmp_path: Path):
    toolbox = _toolbox(tmp_path)
    toolbox.run("update_player_context", {"action": "add", "kind": "goal", "text": "Take Gelre"})
    goal_id = int(toolbox.run("get_player_context", {}).split("- #")[1].split(" ")[0])
    toolbox.run(
        "track_goal",
        {"goal": goal_id, "measures": [{"kind": "country", "key": "Gelre", "state": "gone"}]},
    )
    toolbox.run("start_autonomy", {"goal": goal_id, "mode": "prudent"})
    assert "## The roadmap" not in toolbox.run("autonomy_status", {})  # none drawn up yet
    toolbox.run(
        "set_roadmap",
        {
            "steps": [
                {
                    "title": "Vassalise Holland",
                    "measures": [{"kind": "country", "key": "HOL", "state": "subject"}],
                },
                {"title": "Ally Bohemia", "why": "Against Poland", "by": 1540},
                {"title": "Take Gelre", "goal": goal_id},
            ]
        },
    )
    status = toolbox.run("autonomy_status", {})
    assert "## The roadmap\n\n- Step 2 of 3 (1 done): **Ally Bohemia** (by 1540)" in status
    assert "- Why: Against Poland" in status and "- Then: Take Gelre" in status
    assert "- Not measured: mark it done with set_roadmap once it is" in status
    assert "prefer actions that also advance it" in status  # the loop's rule
    state = load_autonomy(autonomy_path(tmp_path / "context.json"))
    assert [e["text"] for e in state.diary if e["kind"] == "roadmap"] == [
        "Current roadmap step: Ally Bohemia"
    ]
    toolbox.run("autonomy_status", {})  # the same step: no new entry
    toolbox.run(
        "set_roadmap",
        {
            "steps": [
                {
                    "title": "Vassalise Holland",
                    "measures": [{"kind": "country", "key": "HOL", "state": "subject"}],
                },
                {"title": "Ally Bohemia", "done": True},
                {"title": "Take Gelre", "goal": goal_id},
            ]
        },
    )
    status = toolbox.run("autonomy_status", {})
    assert "**Take Gelre**" in status and "- Gelre still exists" in status
    state = load_autonomy(autonomy_path(tmp_path / "context.json"))
    assert [e["step"] for e in state.diary if e["kind"] == "roadmap"] == [
        "Ally Bohemia",
        "Take Gelre",
    ]
