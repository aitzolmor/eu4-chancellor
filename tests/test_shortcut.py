"""Start the panel like any game: the shortcut and its icon (D-089)."""

import struct
import sys
from pathlib import Path

import pytest

from chancellor.app import cli, shortcut
from chancellor.app.shortcut import Launch, create_shortcuts, icon_bytes, launch, shortcut_folders

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def test_the_icon_holds_one_image_per_size():
    data = icon_bytes((16, 32, 256))
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind, count) == (0, 1, 3)
    entries = [struct.unpack_from("<BBBBHHII", data, 6 + 16 * i) for i in range(count)]
    assert [e[0] for e in entries] == [16, 32, 0]  # 0 stands for 256
    for width, _h, _c, _r, _planes, bits, length, offset in entries:
        side = width or 256
        assert bits == 32
        if side >= shortcut.PNG_FROM:  # large sizes are PNG, as Windows' own icons
            assert data[offset : offset + 8] == PNG_SIGNATURE
            continue
        header = struct.unpack_from("<IiiHH", data, offset)
        assert header == (40, side, side * 2, 1, 32)
        assert length == 40 + side * side * 4 + ((side + 31) // 32) * 4 * side
    first = entries[0]
    corner = data[first[7] + 40 : first[7] + 44]
    assert corner[3] == 0  # outside the disc: transparent


def test_the_shortcut_runs_the_panel_without_a_console():
    run = launch()
    assert run.arguments == "-m chancellor.app.cli app"
    if (Path(sys.executable).with_name("pythonw.exe")).is_file():
        assert run.target.name == "pythonw.exe"


def test_shortcuts_go_to_the_start_menu_and_get_the_icon(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    (folder,) = shortcut_folders(desktop=False)
    assert folder == tmp_path / "roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    written = []
    monkeypatch.setattr(shortcut, "_write_shortcut", lambda p, r, i: written.append((p, r, i)))
    monkeypatch.setattr(shortcut, "_refresh_icons", lambda: None)
    run = Launch(Path("pythonw.exe"), "-m chancellor.app.cli app", tmp_path)
    made = create_shortcuts(tmp_path / "state", [folder], run)
    assert made == [folder / "EU4 Chancellor.lnk"]
    (icon,) = (tmp_path / "state").glob("chancellor*.ico")  # named by its content (D-106)
    assert icon.name.startswith("chancellor-") and written[0][2] == icon
    assert icon.read_bytes()[:4] == b"\0\0\1\0"
    (tmp_path / "state" / "chancellor.ico").write_bytes(b"old")
    create_shortcuts(tmp_path / "state", [folder], run)
    assert list((tmp_path / "state").glob("chancellor*.ico")) == [icon]  # the old one gone


def test_without_a_console_errors_show_in_a_message_box(monkeypatch):
    shown = []
    monkeypatch.setattr(shortcut, "alert", lambda message, title="": shown.append(message))
    monkeypatch.setattr(sys, "stderr", None)
    assert cli._fail("The save folder is not set") == 1
    assert shown == ["The save folder is not set"]


@pytest.mark.skipif(sys.platform == "win32", reason="the command makes shortcuts on Windows")
def test_the_command_is_windows_only():
    assert cli.main(["shortcut"]) == 1
