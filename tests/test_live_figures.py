"""The goal's figures from the probe mod, between saves (D-070)."""

from pathlib import Path

import pytest

from chancellor.context.autonomy import autonomy_path, load
from chancellor.context.campaign import Campaign
from chancellor.context.tools import Toolbox
from chancellor.game.localisation import Localisation
from chancellor.live.figures import load_figures
from chancellor.live.gamelog import read_probe, render_probe
from chancellor.live.probe import PROBE_METRICS, probe_files
from chancellor.player.goals import Measure, progress
from chancellor.save.parser import parse

WORLD = """
countries={
    POR={ owned_provinces={ 227 } capital=227 treasury=150.0 stability=0.0
          technology={ adm_tech=3 dip_tech=3 mil_tech=3 } powers={ 50 50 50 } }
}
provinces={ -227={ owner="POR" controller="POR" cores={ "POR" } name="Lisboa" } }
"""
LOG = """EVENT [1445.1.1]:CHANCELLOR|heartbeat|1445|1|Portugal
EVENT [1445.1.1]:CHANCELLOR|treasury|210.000
EVENT [1445.1.1]:CHANCELLOR|metric|adm_tech|3.000
EVENT [1445.2.1]:CHANCELLOR|heartbeat|1445|2|Portugal
EVENT [1445.2.1]:CHANCELLOR|treasury|320.500
EVENT [1445.2.1]:CHANCELLOR|metric|stability|1.000
EVENT [1445.2.1]:CHANCELLOR|metric|adm_tech|4.000
EVENT [1445.2.1]:CHANCELLOR|metric|overextension|0.250
"""


def campaign(date: str = "1444.11.11") -> Campaign:
    return Campaign(
        {"player": "POR", "date": date}, parse(WORLD), Localisation({"POR": "Portugal"})
    )


def _log(tmp_path: Path, text: str = LOG) -> Path:
    path = tmp_path / "game.log"
    path.write_bytes(text.encode("cp1252"))
    return path


def test_the_mod_exports_each_figure_and_the_reader_keeps_the_last_month(tmp_path: Path):
    events = probe_files()["events/chancellor_probe.txt"]
    parse(events)  # still valid Clausewitz
    for name, (trigger, _) in PROBE_METRICS.items():
        assert f"value = trigger_value:{trigger} }}" in events
        assert f'log = "CHANCELLOR|metric|{name}|[Root.chancellor_m_{name}.GetValue]"' in events
    report = read_probe(_log(tmp_path))
    assert report.metrics == {"stability": "1.000", "adm_tech": "4.000", "overextension": "0.250"}
    assert "6. The goal's figures, last month: stability 1.000" in render_probe(report, tmp_path)


def test_figures_are_used_only_when_newer_and_the_players(tmp_path: Path):
    live = load_figures(campaign(), _log(tmp_path))
    assert live is not None and live.date == "1445.2.1"
    assert live.values["treasury"] == 320.5 and live.values["adm_tech"] == 4.0
    assert live.values["overextension"] == 25.0  # a fraction in the trigger
    assert round(live.values["year"], 3) == 1445.083
    assert load_figures(campaign("1445.3.1"), _log(tmp_path)) is None  # the save is newer
    assert load_figures(campaign("1443.1.1"), _log(tmp_path)) is None  # over a year apart
    other = LOG.replace("|Portugal", "|Castilla")
    assert load_figures(campaign(), _log(tmp_path, other)) is None
    assert load_figures(campaign(), None) is None


def test_a_goal_metric_reads_the_live_figure():
    condition = {"metric": "treasury", "op": ">=", "value": 300.0, "country": "", "other": ""}
    measure = Measure("metric", condition=condition)
    assert progress(campaign(), measure).done is False
    live = progress(campaign(), measure, live={"treasury": 320.5})
    assert live.done is True and "(now 320.5, live)" in live.text
    about_other = Measure("metric", condition=condition | {"country": "CAS"})
    assert "live" not in progress(campaign(), about_other, live={"treasury": 320.5}).text


def test_autonomy_ends_on_the_live_figures(tmp_path: Path):
    context = tmp_path / "player_context.json"
    toolbox = Toolbox(campaign(), None, context, _log(tmp_path))
    toolbox.run("update_player_context", {"action": "add", "kind": "goal", "text": "Save 300"})
    condition = {"metric": "treasury", "op": ">=", "value": 400}
    toolbox.run("track_goal", {"goal": 1, "measures": [{"kind": "metric", "condition": condition}]})
    text = toolbox.run("start_autonomy", {"goal": 1})
    assert "Live figures from the probe mod on 1445.2.1" in text and "(now 320.5, live)" in text
    # The goal raised to what the game reached since the save: the probe ends it.
    store_text = context.read_text(encoding="utf-8").replace('"value": 400', '"value": 300')
    context.write_text(store_text, encoding="utf-8")
    assert "**STOP**: the goal is reached" in toolbox.run("autonomy_status", {})
    assert load(autonomy_path(context)).status == "done"


def test_manpower_comes_from_the_percentage_of_the_saves_maximum(tmp_path: Path):
    """D-080: trigger_value:manpower logged -438051 with 33 thousand men in the game."""
    world = WORLD.replace("treasury=150.0", "treasury=150.0 max_manpower=80.0")
    save = Campaign(
        {"player": "POR", "date": "1444.11.11"}, parse(world), Localisation({"POR": "Portugal"})
    )
    log = LOG.replace(
        "EVENT [1445.2.1]:CHANCELLOR|metric|stability|1.000",
        "EVENT [1445.2.1]:CHANCELLOR|metric|stability|1.000\n"
        "EVENT [1445.2.1]:CHANCELLOR|metric|manpower|-438051.122\n"
        "EVENT [1445.2.1]:CHANCELLOR|metric|manpower_percent|0.461",
    )
    live = load_figures(save, _log(tmp_path, log))
    assert live.values["manpower_percent"] == pytest.approx(46.1)
    assert live.values["manpower"] == pytest.approx(36.88)
    assert "manpower" not in PROBE_METRICS
