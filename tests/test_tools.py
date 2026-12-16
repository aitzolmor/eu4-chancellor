"""The toolbox: its definitions, the check of the arguments and its tools."""

import shutil
from pathlib import Path

import pytest

from chancellor.context.campaign import Campaign
from chancellor.context.tools import TOOL_DEFINITIONS, Toolbox, ToolInputError, validate
from chancellor.game.localisation import Localisation
from chancellor.save.loader import load_save
from chancellor.wiki.store import import_exports

FIXTURE = Path(__file__).parent / "fixtures" / "mini_save.txt"


@pytest.fixture
def campaign(tmp_path: Path) -> Campaign:
    path = tmp_path / "mini.eu4"
    shutil.copy(FIXTURE, path)
    names = {"HAB": "Austria", "TUR": "Otomanos", "BOH": "Bohemia"}
    return Campaign.from_raw(load_save(path), Localisation(names))


@pytest.mark.parametrize(
    ("name", "arguments", "error"),
    [
        ("check_war", {}, "needs `target`"),
        ("check_war", {"target": "  "}, "must be a str"),
        ("get_missions", {"brief": "yes"}, "must be a bool"),
        ("get_world_overview", {"extra": 1}, "unknown arguments"),
        ("get_decisions", [], "expects an object"),
    ],
)
def test_validate_rejects_bad_input(name, arguments, error):
    with pytest.raises(ToolInputError, match=error):
        validate(name, arguments)


def test_validate_unknown_tool():
    with pytest.raises(KeyError):
        validate("format_disk", {})


def test_definitions_match_validation_schemas():
    from chancellor.context.toolbox.definitions import _SCHEMAS

    for tool in TOOL_DEFINITIONS:
        schema = tool["input_schema"]
        assert set(schema["properties"]) == set(_SCHEMAS[tool["name"]])
        required = {f for f, spec in _SCHEMAS[tool["name"]].items() if spec.required}
        assert set(schema.get("required", [])) == required
        assert schema["additionalProperties"] is False


def test_toolbox_runs_save_tools(campaign):
    toolbox = Toolbox(campaign, None)
    assert toolbox.run("get_country_briefing", {}).startswith("# Campaign briefing: Austria")
    assert toolbox.run("get_world_overview", {}).startswith("# World overview")
    with pytest.raises(ToolInputError, match="EU4_GAME_DIR"):
        toolbox.run("get_missions", {})


def test_strategy_tools_point_to_the_wiki_once_it_is_imported(campaign, tmp_path: Path):
    toolbox = Toolbox(campaign, None)
    assert "search_wiki" not in toolbox.run("get_country_briefing", {})  # no wiki yet
    export = tmp_path / "export.xml"
    export.write_text(
        "<mediawiki><page><title>Core</title><revision><text>A core.</text></revision>"
        "</page></mediawiki>",
        encoding="utf-8",
    )
    import_exports([export])  # into the test's own state folder (conftest)
    briefing = toolbox.run("get_country_briefing", {})
    assert (
        "_For the strategy behind these numbers, search_wiki has the game wiki; for example "
        "'idea groups guide', the country's English name plus 'strategy', 'Holy Roman "
        "Empire', 'estates'._" in briefing
    )
    assert "search_wiki" not in toolbox.run("get_world_overview", {})


def test_planning_tools_end_with_the_players_context(campaign, tmp_path: Path):
    toolbox = Toolbox(campaign, None, tmp_path / "context.json")
    briefing = toolbox.run("get_country_briefing", {})
    assert briefing.rstrip().endswith(
        "_Player context: nothing recorded for this campaign yet. If the player states "
        "goals, wants, limits or decisions in this conversation, record each with "
        "update_player_context and tell them; if they ask to be told when something "
        "happens, set a watch with create_watch._"
    )
    for kind, text in (("goal", "Gelre"), ("goal", "Naples"), ("preference", "No colonies")):
        toolbox.run("update_player_context", {"action": "add", "kind": kind, "text": text})
    briefing = toolbox.run("get_country_briefing", {})
    assert briefing.rstrip().endswith(
        "_Player context: 2 goals, 1 wants and limits recorded for this campaign "
        "(get_player_context; follow them). Record new ones the player states with "
        "update_player_context._"
    )
    assert "Player context" not in toolbox.run("get_world_overview", {})


def test_toolbox_runs_game_file_tools(campaign, tmp_path: Path):
    game = tmp_path / "game"
    (game / "decisions").mkdir(parents=True)
    (game / "decisions" / "d.txt").write_text(
        "country_decisions = { form_x = { potential = { tag = HAB } allow = { adm_tech = 1 } "
        "effect = { change_tag = XXX } } }",
        encoding="utf-8",
    )
    toolbox = Toolbox(campaign, game)
    assert "forms XXX (XXX)" in toolbox.run("get_decisions", {"formables_only": True})
    assert "records no mission tree" in toolbox.run("get_missions", {"brief": True})
    assert toolbox.run("get_expansion_targets", {}).startswith("# Expansion targets")
