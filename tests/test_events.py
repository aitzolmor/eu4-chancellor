"""Events: find the one on screen and read out what each option does (D-072)."""

from pathlib import Path

from chancellor.context.autonomy import autonomy_path, guard, save, start
from chancellor.context.campaign import Campaign
from chancellor.context.events import find_events, read_option, render_event
from chancellor.context.tools import Toolbox
from chancellor.game.events import EventLibrary, parse_event_file
from chancellor.game.localisation import Localisation
from chancellor.save.parser import parse

EVENTS = """
namespace = test

country_event = {
    id = test.1
    title = test.1.t
    desc = test.1.d
    trigger = { tag = POR }
    immediate = { hidden_effect = { set_country_flag = test_seen } }
    option = {
        name = test.1.a
        add_stability = -1
        add_prestige = 10
        hidden_effect = { country_event = { id = test.2 days = 30 } }
        ai_chance = { factor = 25 }
    }
    option = {
        name = test.1.b
        change_religion = protestant
        ai_chance = { factor = 75 }
    }
    option = {
        name = test.1.c
        trigger = { stability = 2 }
        add_treasury = 50
    }
}

country_event = {
    id = test.2
    title = test.2.t
    desc = test.2.d
    is_triggered_only = yes
    option = { name = test.2.a add_inflation = 2 }
}

country_event = {
    id = test.3
    title = test.3.t
    hidden = yes
    option = { name = test.3.a }
}

country_event = {
    id = test.4
    title = test.4.t
    trigger = { tag = CAS }
    option = { name = test.4.a add_prestige = 5 }
}
"""
NAMES = {
    "POR": "Portugal",
    "test.1.t": "La Reforma llega a [Root.GetName]",
    "test.1.a": "Resistir",
    "test.1.b": "Abrazar la nueva fe",
    "test.1.c": "Cobrar a los clérigos",
    "test.2.t": "Precios al alza",
    "test.2.a": "Así es la vida",
    "test.4.t": "La Reforma llega a Castilla",
    "test.4.a": "Bien",
}
WORLD = "countries={ POR={ stability=1.0 } }"


def campaign() -> Campaign:
    return Campaign({"player": "POR", "date": "1520.1.1"}, parse(WORLD), Localisation(NAMES))


def library() -> EventLibrary:
    return EventLibrary(parse_event_file(EVENTS, "test.txt"))


def test_events_with_a_window_are_indexed_with_their_options():
    lib = library()
    assert [e.id for e in lib.events] == ["test.1", "test.2", "test.4"]  # hidden left out
    event = lib.get("test.1")
    assert (event.title, event.trigger, event.source) == ("test.1.t", {"tag": "POR"}, "test.txt")
    assert [(o.name, o.ai_weight) for o in event.options] == [
        ("test.1.a", 25.0),
        ("test.1.b", 75.0),
        ("test.1.c", None),
    ]
    assert "ai_chance" not in event.options[0].effect
    assert event.options[2].trigger == {"stability": 2}


def test_the_title_on_screen_finds_its_event():
    lib, c = library(), campaign()
    assert [e.id for e in find_events(c, lib, "test.2")] == ["test.2"]  # by id
    assert [e.id for e in find_events(c, lib, "precios al ALZA")] == ["test.2"]
    assert [e.id for e in find_events(c, lib, "Precio al alza")] == ["test.2"]  # close enough
    # A written-out title beats a placeholder that would also match it.
    assert [e.id for e in find_events(c, lib, "La Reforma llega a Castilla")] == ["test.4"]
    assert [e.id for e in find_events(c, lib, "La Reforma llega a Portugal")] == ["test.1"]
    assert find_events(c, lib, "Nada que ver") == []


def test_the_trigger_and_the_options_tell_events_apart():
    lib, c = library(), campaign()
    lib.events[2].title = "test.1.t"  # test.4 now shares test.1's title
    both = find_events(c, lib, "La Reforma llega a Portugal")
    assert {e.id for e in both} == {"test.1", "test.4"}
    possible = lambda e: e.trigger.get("tag") == "POR"  # noqa: E731
    assert [e.id for e in find_events(c, lib, "La Reforma llega a Portugal", None, possible)] == [
        "test.1"
    ]
    ranked = find_events(c, lib, "La Reforma llega a Portugal", ["Bien"])
    assert ranked[0].id == "test.4"


def test_an_option_is_read_with_its_hidden_part_costs_and_red_lines():
    c = campaign()
    first, second, _third = library().get("test.1").options
    resist = read_option(c, first, None)
    assert resist.text == "Resistir"
    assert "- add_stability: -1" in resist.shown and not any("test.2" in s for s in resist.shown)
    assert any("test.2" in line for line in resist.hidden)
    assert resist.fires == ["test.2"]
    assert resist.costs == ["stability -1"] and resist.harms == {"stability_hit"}
    assert read_option(c, second, None).red_lines == ["change_religion"]
    inflation = read_option(c, library().get("test.2").options[0], None)
    assert inflation.costs == ["inflation +2"]


def test_each_option_gets_the_modes_verdict():
    lib, c = library(), campaign()
    text = render_event(c, [lib.get("test.1")], lib, mode="prudent")
    assert "# La Reforma llega a Portugal (`test.1`, test.txt)" in text
    assert "**hidden effects (not in the tooltip):**" in text
    assert "- then fires `test.2` (Precios al alza)" in text
    assert "- the AI picks it with base weight 75 of 100" in text
    assert "- offered only if: Stability 2 or more" in text
    assert "**prudent mode: refused** (the prudent mode does not accept losing stability)" in text
    assert "**prudent mode: ASK THE PLAYER** (red line: changing religion)" in text
    assert "**prudent mode: allowed**" in text
    assert guard("urgent", "event_option", {"harms": ["stability_hit"]}).verdict == "allow"
    assert "No event titled «x»" in render_event(c, [], lib, query="x")


def test_the_tool_reads_the_running_mode(tmp_path: Path):
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context)
    toolbox.__dict__["_events"] = library()  # the game files, already parsed
    plain = toolbox.run("get_event", {"title": "Precios al alza"})
    assert "Option A: «Así es la vida»" in plain and "mode:" not in plain
    save(autonomy_path(context), start(1, "x", "urgent", "1520.1.1", None))
    text = toolbox.run("get_event", {"title": "test.1", "options": ["Resistir"]})
    assert "**urgent mode: allowed** (accepted by the urgent mode: losing stability)" in text


def test_the_english_title_points_at_the_wiki():
    """D-084: the Council of Trent's event only opens a choice the wiki explains."""
    lib, c = library(), campaign()
    english = Localisation({"test.2.t": "Rising prices"})
    text = render_event(c, [lib.get("test.2")], lib, english=english)
    assert "_In English: «Rising prices»." in text and "search_wiki for «Rising prices»" in text
    assert "In English" not in render_event(c, [lib.get("test.2")], lib)
