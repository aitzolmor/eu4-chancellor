"""The trimmed real save: tools on real numbers, and the trimming itself (D-107).

``fixtures/austria_1535_trimmed.txt`` is the user's 1535 Austrian save cut down with
``chancellor trim-save --countries HAB,POL``: the two countries, their provinces, armies
and the diplomacy between them, as the game wrote them.
"""

import json
from pathlib import Path

from chancellor.app.cli import main
from chancellor.context.armies import armies_of
from chancellor.context.campaign import Campaign
from chancellor.context.summarizer import briefing
from chancellor.context.war_check import check_war
from chancellor.plain import to_plain
from chancellor.save.loader import load_save
from chancellor.save.parser import parse
from chancellor.save.trim import blocks, keep_only, prune, trim_save

FIXTURE = Path(__file__).parent / "fixtures" / "austria_1535_trimmed.txt"


def campaign() -> Campaign:
    return Campaign.from_raw(load_save(FIXTURE))


def test_the_fixture_loads_like_a_save():
    c = campaign()
    assert (c.player, c.date) == ("HAB", "1535.8.2")
    assert c.exists("POL") and not c.exists("FRA")  # only the two countries kept
    assert len(c.country("HAB")["owned_provinces"]) == 56
    assert c.province(134)["name"] == "Viena"
    assert [a.name for a in armies_of(c, "HAB")][:2] == ["K.u.K Armee", "1º  Ejército"]
    assert FIXTURE.stat().st_size < 200_000


def test_a_briefing_is_built_section_by_section():
    found = briefing(campaign())
    keys = [s.key for s in found.sections]
    assert keys[:4] == ["header", "government", "economy", "military"]
    assert "- Development: 651" in found.section("territory")
    assert found.render().startswith("# Campaign briefing: HAB (HAB), 1535.8.2")
    assert found.section("celestial_empire") is None  # nothing to say: left out
    plain = to_plain(found)
    assert plain["tag"] == "HAB" and plain["sections"][0]["key"] == "header"


def test_the_war_check_on_real_numbers():
    report = check_war(campaign(), "POL")
    assert [(p.tag, p.regiments) for p in report.attackers] == [("HAB", 90)]
    assert [(p.tag, p.regiments) for p in report.defenders] == [("POL", 32)]
    assert json.loads(json.dumps(to_plain(report)))["defenders"][0]["development"] == 303.0


def test_the_cli_prints_json(capsys):
    # The tag, not the name: CI has no game files to read names from.
    assert main(["war-check", "POL", "--save", str(FIXTURE), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["target"] == "POL" and data["attackers"][0]["tag"] == "HAB"


def test_trimming_keeps_the_chosen_blocks_and_drops_the_bulky_ones():
    text = 'a=1\nb={ c={ d=2 } }\nname="Wien x"\nledger={ income={ 1 2 } }'
    assert [k for k, _s, _e in blocks(text)] == ["a", "b", "name", "ledger"]
    assert prune(text, {"ledger"}) == 'a=1\nb={ c={ d=2 } }\nname="Wien x"'
    assert keep_only(text, {"name"}) == 'name="Wien x"'
    gamestate = (
        'players_countries={\n"Some Steam Name" "HAB"\n}\ndate=1500.1.1\n'
        "countries={ HAB={ owned_provinces={ 1 } ledger={ x=1 } active_relations={ POL={ a=1 } "
        "FRA={ a=2 } } } FRA={ owned_provinces={ 2 } } }\n"
        'provinces={ -1={ name="Wien" owner="HAB" history={ x=1 } } -2={ owner="FRA" } }\n'
        'diplomacy={ alliance={ first="HAB" second="FRA" }\n'
        'alliance={ first="HAB" second="POL" } }\n'
    )
    trimmed = trim_save(gamestate, ["HAB", "POL"])
    assert '"Some Steam Name"' not in trimmed and '"Player"' in trimmed
    doc = parse(trimmed)
    assert set(doc["countries"]) == {"HAB"} and "ledger" not in doc["countries"]["HAB"]
    assert set(doc["countries"]["HAB"]["active_relations"]) == {"POL"}
    assert set(doc["provinces"]) == {"-1"} and "history" not in doc["provinces"]["-1"]
    assert doc["diplomacy"] == {"alliance": {"first": "HAB", "second": "POL"}}


def test_the_cli_trims_a_save(tmp_path: Path):
    out = tmp_path / "small.txt"
    assert main(["trim-save", str(FIXTURE), "--countries", "POL", "--out", str(out)]) == 0
    small = Campaign.from_raw(load_save(out))
    assert small.exists("POL") and not small.exists("HAB")
