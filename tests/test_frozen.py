"""Running from the packaged executables (D-108)."""

import sys
from pathlib import Path

from chancellor.app import frozen, shortcut
from chancellor.app.mcp_server import desktop_config
from chancellor.config import Settings


def test_from_python_the_cli_module_runs():
    program, args = frozen.command("mcp")
    assert program == Path(sys.executable) and args == ["-m", "chancellor.app.cli", "mcp"]


def test_frozen_the_executables_run(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "EU4 Chancellor.exe"))
    assert frozen.command("mcp") == (tmp_path / "chancellor.exe", ["mcp"])
    assert frozen.command("app", windowed=True) == (tmp_path / "EU4 Chancellor.exe", [])
    run = shortcut.launch()
    assert (run.target, run.arguments) == (tmp_path / "EU4 Chancellor.exe", "")
    entry = desktop_config(Settings(save_dir=None, game_dir=None, api_key=None))
    server = entry["mcpServers"]["eu4-chancellor"]
    assert server["command"] == str(tmp_path / "chancellor.exe") and server["args"] == ["mcp"]


def test_the_windowed_program_opens_the_panel_by_default(monkeypatch):
    calls = []
    monkeypatch.setattr("chancellor.app.cli.main", lambda args: calls.append(args) or 0)
    assert frozen.launch([], "C:/x/EU4 Chancellor.exe") == 0
    frozen.launch([], "C:/x/chancellor.exe")
    frozen.launch(["summary"], "C:/x/EU4 Chancellor.exe")
    assert calls == [["app"], [], ["summary"]]
