"""The Python-written texts of the panel in French and Spanish (D-113)."""

from pathlib import Path

import test_alerts
import test_journal
import test_war_room

from chancellor.app.panel_text import covered, translate, translate_fields
from chancellor.context.alerts import campaign_alerts
from chancellor.context.tools import Toolbox
from chancellor.player.journal import changes, take_snapshot


def test_templates_nest_and_unknown_text_stays():
    assert translate("Gained Viena, Linz and 3 more", "es") == "Ganadas: Viena, Linz y 3 más"
    assert translate("Stability -1", "fr") == "Stabilité -1"
    assert translate("Stability -1", "en") == "Stability -1"
    assert translate("Something new", "es") == "Something new"
    assert translate("prudent", "es") == "prudente"
    text = "Besiege Dresde first: a fort (15th): its land falls with it, your claim or core"
    assert translate(text, "es") == (
        "Asedia primero Dresde: un fuerte (15th): su tierra cae con él, tu reclamación o núcleo"
    )
    assert translate_fields({"a": [{"text": "No heir any more", "id": 1}]}, ["text"], "fr") == {
        "a": [{"text": "Plus d'héritier", "id": 1}]
    }


def test_the_alerts_are_covered():
    campaign = test_alerts.campaign.__wrapped__()  # a pytest fixture there
    found = [a.text for a in campaign_alerts(campaign, reforms=test_alerts.REFORMS)]
    assert found and [t for t in found if not covered(t)] == []


def test_the_journals_events_are_covered():
    before = take_snapshot(test_journal._campaign(test_journal.BEFORE, "1507.11.1"))
    after_campaign = test_journal._campaign(test_journal.AFTER, "1514.2.17")
    events = changes(before, take_snapshot(after_campaign), after_campaign)
    assert events and [e for e in events if not covered(e)] == []
    numbers = next(e for e in events if e.startswith("Numbers: "))
    assert "tesoro 55 → 122" in translate(numbers, "es")


def test_the_war_room_is_covered(tmp_path: Path):
    (room,) = Toolbox(test_war_room.campaign(), None, tmp_path / "c.json").war_room()
    texts = [*room["advice"], room["score_source"]]
    texts += [s["why"] for s in room["sieges"]] + [s["closest"] for s in room["sieges"]]
    assert [t for t in texts if t and not covered(t)] == []
    assert translate(room["advice"][0], "es").startswith("Pide la paz ya")


def test_goal_progress_and_the_autonomy_summary_are_covered(tmp_path: Path):
    import test_roadmap

    from chancellor.app.ui import _diary_summary
    from chancellor.context.autonomy import Autonomy

    toolbox = test_roadmap._toolbox(tmp_path)
    toolbox.run(
        "set_roadmap",
        {
            "steps": [
                {
                    "title": "Vassalise Holland",
                    "measures": [{"kind": "country", "key": "HOL", "state": "subject"}],
                },
                {
                    "title": "Take Gelre",
                    "measures": [
                        {"kind": "country", "key": "GEL", "state": "gone"},
                        {
                            "kind": "metric",
                            "condition": {"metric": "treasury", "op": ">=", "value": 300},
                        },
                    ],
                },
            ]
        },
    )
    texts = [p["text"] for s in toolbox.roadmap()["steps"] for p in s["progress"]]
    assert len(texts) == 3 and [t for t in texts if not covered(t)] == []
    assert translate(texts[1], "es") == "Gelre sigue existiendo"
    state = Autonomy(goal=1, goal_text="x", mode="prudent", started_on="1535.8.2")
    assert translate(_diary_summary(state), "es") == "0 acciones preparadas, 0 vistas hechas"


def test_the_panel_sends_them_in_its_language(tmp_path: Path):
    from types import SimpleNamespace

    from chancellor.app.ui import PanelApi

    toolbox = Toolbox(test_war_room.campaign(), None, tmp_path / "c.json")
    api = PanelApi(SimpleNamespace(toolbox=lambda: toolbox))
    english = api.war_room()["wars"][0]
    assert english["advice"][0].startswith("Ask for peace now")
    api.set_panel_language("es")
    spanish = api.war_room()["wars"][0]
    assert spanish["advice"][0].startswith("Pide la paz ya")
    assert spanish["score_source"] == "la última comprobación trimestral del juego"
    assert spanish["name"] == english["name"]  # names stay as the game wrote them
