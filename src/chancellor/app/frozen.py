"""Running from the packaged executables instead of a Python installation (D-108).

``packaging/build_exe.py`` builds one folder with two programs sharing the same files:

* ``EU4 Chancellor.exe``, windowed: the panel, what the Desktop shortcut starts;
* ``chancellor.exe``, a console program: every command of the CLI, and the MCP server
  Claude Desktop starts (it talks over standard input and output, which a windowed
  program does not have).

Code that starts the Chancellor again (the MCP configuration, the shortcut) asks
:func:`command` how: the executables when frozen, ``python -m chancellor.app.cli``
otherwise.
"""

from __future__ import annotations

import sys
from pathlib import Path

PANEL_EXE = "EU4 Chancellor.exe"
CLI_EXE = "chancellor.exe"


def is_frozen() -> bool:
    """Whether this is the packaged executable (PyInstaller sets ``sys.frozen``)."""
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    """The folder of the executables when frozen; of the Python interpreter otherwise."""
    return Path(sys.executable).parent


def command(*args: str, windowed: bool = False) -> tuple[Path, list[str]]:
    """The program and arguments that run ``chancellor <args>`` in this installation.

    Args:
        args: The CLI's arguments (``mcp``, ``app``...).
        windowed: Without a console window (the panel).
    """
    if is_frozen():
        if windowed and list(args) == ["app"]:
            return install_dir() / PANEL_EXE, []
        return install_dir() / CLI_EXE, list(args)
    python = Path(sys.executable)
    if windowed and python.with_name("pythonw.exe").is_file():
        python = python.with_name("pythonw.exe")
    return python, ["-m", "chancellor.app.cli", *args]


def launch(argv: list[str] | None = None, program: str | None = None) -> int:
    """The executables' entry point: the panel by default for the windowed one.

    Args:
        argv: The arguments (``sys.argv[1:]`` by default).
        program: The program's file name (``sys.argv[0]`` by default).
    """
    from chancellor.app.cli import main  # noqa: PLC0415 - after PyInstaller's set-up

    args = list(sys.argv[1:] if argv is None else argv)
    name = Path(program or sys.argv[0]).name.lower()
    if not args and name == PANEL_EXE.lower():
        args = ["app"]
    return main(args)
