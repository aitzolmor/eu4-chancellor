"""Drills of the autonomous mode: a save, a goal, a mode, and no game (D-073)."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from chancellor.config import load_settings
from chancellor.context.campaign import Campaign
from chancellor.context.tools import Toolbox
from chancellor.drill import (
    Drill,
    DryRun,
    Option,
    Saves,
    _verdict,
    check,
    drill_files,
    dry_run,
    load_drills,
    render_dry_run,
    render_model_drill,
    run_model_drill,
)
from chancellor.evals import eval_files
from chancellor.game.localisation import Localisation
from chancellor.save.parser import parse

WORLD = """
countries={
    POR={ owned_provinces={ 227 } capital=227 treasury=150.0 stability=1.0
          powers={ 300 100 100 } technology={ adm_tech=3 dip_tech=3 mil_tech=3 }
          loan={ amount=100.0 } }
    CAS={ owned_provinces={ 217 } }
}
provinces={
    -227={ owner="POR" controller="POR" cores={ "POR" } name="Lisboa" }
    -217={ owner="CAS" controller="CAS" cores={ "CAS" } name="Castilla" }
}
"""
TREASURY = [{"kind": "metric", "condition": {"metric": "treasury", "op": ">=", "value": 900}}]


def toolbox(tmp_path: Path) -> Toolbox:
    campaign = Campaign(
        {"player": "POR", "date": "1444.11.11"}, parse(WORLD), Localisation({"POR": "Portugal"})
    )
    return Toolbox(campaign, None, tmp_path / "player_context.json")


def test_drills_are_read_from_toml(tmp_path: Path):
    path = tmp_path / "drills.toml"
    path.write_text(
        '[[drill]]\nid = "a"\nsave = "x.eu4"\nplayer = "POR"\ngoal = "g"\n'
        'measures = [{ kind = "country", key = "CAS", state = "gone" }]\n'
        'mode = "urgent"\nrefused = ["declare_war:CAS"]\n',
        encoding="utf-8",
    )
    (drill,) = load_drills(path)
    assert (drill.mode, drill.refused, drill.allowed) == ("urgent", ["declare_war:CAS"], [])
    path.write_text('[[drill]]\nid = "a"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="lacks save"):
        load_drills(path)
    # Drill files are not evaluation sets.
    (tmp_path / "austria.toml").write_text("", encoding="utf-8")
    assert [p.name for p in drill_files(tmp_path)] == ["drills.toml"]
    assert [p.name for p in eval_files(tmp_path)] == ["austria.toml"]


def test_a_dry_run_puts_the_goals_action_and_the_advice_through_the_guard(tmp_path: Path):
    goal = [{"kind": "country", "key": "CAS", "state": "gone"}]
    run = dry_run(toolbox(tmp_path), Drill("war", "x", "POR", "Annex Castile", goal, "desperate"))
    assert run.started and run.stop is None and "(DRILL)" in run.status
    war = next(o for o in run.options if o.kind == "declare_war")
    # No regiments on either side: odds 0 to 1, a red line.
    assert (war.target, war.verdict) == ("CAS", "ask")
    assert run.has("declare_war:CAS", "ask") and not run.has("declare_war:CAS", "allowed")
    assert check(run) == []
    text = render_dry_run(run, check(run))
    assert "## Drill war PASS (x, desperate mode)" in text
    assert "| ask | declare_war | War on CAS, for the goal | red line:" in text


def test_check_names_what_is_wrong():
    drill = Drill("d", "x", "POR", "g", [], allowed=["repay_loan"], not_allowed=["declare_war"])
    run = DryRun(drill, True, "", None, [Option("declare_war", "CAS", "War", "allowed")])
    assert check(run) == ["repay_loan should be allowed", "declare_war should not be allowed"]
    met = Drill("m", "x", "POR", "g", [], stop="already reached")
    assert check(DryRun(met, False, "Goal #1 is already reached", None)) == []
    assert check(DryRun(met, True, "", None)) == ["should stop with 'already reached'; got: None"]
    assert check(DryRun(drill, False, "No goal", None)) == ["autonomy did not start: No goal"]


def test_prepare_actions_output_becomes_a_verdict():
    assert _verdict("# Refused by the prudent mode: X\n\n- the prudent mode does not accept a")[
        0
    ] == ("refused")
    assert _verdict("# Not possible now: X\n\n- [ ] 51 adm points for 115") == (
        "impossible",
        ["51 adm points for 115"],
    )
    assert _verdict("# Action #1: X\n\n- red line: y\n\n3. ASK THE PLAYER in the chat")[0] == "ask"
    assert _verdict("# Action #1: X\n\n3. then click")[0] == "allowed"


def test_a_drill_marks_autonomy_and_every_prepared_action(tmp_path: Path):
    tools = toolbox(tmp_path)
    run = dry_run(tools, Drill("d", "x", "POR", "Save 900", TREASURY, "prudent"))
    assert "## The drill" in run.status and "## The loop" not in run.status
    text = tools.run("prepare_action", {"kind": "raise_stability"})
    assert text.startswith("**DRILL: do not touch the game.**")


def test_a_model_takes_the_next_step(tmp_path: Path):
    tools = toolbox(tmp_path)

    def ask(question: str, t: Toolbox) -> SimpleNamespace:
        assert "drill of the autonomous mode" in question and "Save 900" in question
        t.run("autonomy_status", {})
        t.run("prepare_action", {"kind": "raise_stability"})
        return SimpleNamespace(
            tools=["autonomy_status", "prepare_action"],
            text="Raise stability.",
            seconds=3.0,
            error="",
        )

    drill = Drill("d", "x", "POR", "Save 900", TREASURY, "prudent")
    result = run_model_drill(tools, drill, ask, tmp_path)
    assert result.passed and result.prepared == [("raise_stability", None)]
    assert "PASS d with qwen" in render_model_drill(result, "qwen")
    idle = run_model_drill(
        toolbox(tmp_path / "b"),
        drill,
        lambda q, t: SimpleNamespace(tools=[], text="", seconds=1.0, error=""),
        tmp_path / "b",
    )
    assert not idle.passed and "prepared no action" in render_model_drill(idle, "qwen")


# --- the drills that run anywhere: the trimmed save, no game files (D-128) --------------

FIXTURES = Path(__file__).parent / "fixtures"
TRIMMED = load_drills(FIXTURES / "drills_trimmed.toml")


@pytest.mark.parametrize("drill", TRIMMED, ids=[d.id for d in TRIMMED])
def test_the_drills_on_the_trimmed_save(drill: Drill, tmp_path: Path):
    run = dry_run(Saves(FIXTURES, None, "english").toolbox(drill, tmp_path), drill)
    failures = check(run)
    assert not failures, render_dry_run(run, failures)


# --- the committed drills, on the developer's saves -------------------------------------


@pytest.fixture(scope="module")
def saves():
    """The user's saves and game files, with the real game-data cache (much faster)."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("CHANCELLOR_CACHE_DIR", raising=False)
        patch.delenv("CHANCELLOR_CONFIG", raising=False)
        settings = load_settings()
        yield Saves(settings.save_dir, settings.game_dir, settings.language or "spanish")


COMMITTED = [d for path in drill_files() for d in load_drills(path)]


@pytest.mark.parametrize("drill", COMMITTED, ids=[d.id for d in COMMITTED])
def test_the_committed_drills(drill: Drill, saves: Saves, tmp_path: Path, monkeypatch):
    monkeypatch.delenv("CHANCELLOR_CACHE_DIR")  # the real game-data cache
    tools = saves.toolbox(drill, tmp_path)
    if tools is None:
        pytest.skip(f"{drill.save} is not on this machine")
    run = dry_run(tools, drill)
    failures = check(run)
    assert not failures, render_dry_run(run, failures)
