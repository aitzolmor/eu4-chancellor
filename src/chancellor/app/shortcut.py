"""Start the panel like any game: a shortcut on the Desktop and in the Start menu (D-089).

``chancellor shortcut`` writes ``EU4 Chancellor.lnk`` where Windows keeps them. The
shortcut runs ``pythonw.exe -m chancellor.app.cli app`` from this installation, so no
console window opens, with the Chancellor's own icon (the floating icon's crown, drawn by
:func:`chancellor.app.icon_window.render_icon`, saved as ``chancellor-<hash>.ico``: a new
name when it changes). Shortcuts are made with Windows' own ``WScript.Shell`` object,
through PowerShell, so nothing is installed.
"""

from __future__ import annotations

import hashlib
import os
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from chancellor.app.frozen import command

NAME = "EU4 Chancellor"
ICON_SIZES = (16, 24, 32, 48, 64, 96, 128, 256)
PNG_FROM = 256  # sizes stored as PNG rather than BMP: only the largest, as Windows' own


@dataclass(frozen=True)
class Launch:
    """What a shortcut runs.

    Attributes:
        target: The program (``pythonw.exe`` of this installation).
        arguments: Its arguments.
        folder: The folder it starts in.
    """

    target: Path
    arguments: str
    folder: Path


def launch() -> Launch:
    """How to start the panel without a console window, from this installation.

    ``pythonw -m chancellor.app.cli app``, or the packaged ``EU4 Chancellor.exe`` (D-108).
    """
    target, args = command("app", windowed=True)
    return Launch(target, subprocess.list2cmdline(args), Path.home())


def icon_bytes(sizes: tuple[int, ...] = ICON_SIZES) -> bytes:
    """The Chancellor's icon as a Windows ``.ico`` with one 32-bit image per size."""
    from chancellor.app.icon_window import render_icon  # noqa: PLC0415

    # The 256-pixel image as PNG, as Windows' own icons do: Explorer showed a blank icon
    # for it as a BMP (D-089). The others as BMP: with PNG from 64 pixels up, Windows
    # failed to read the icon past the end of its data at the large sizes a scaled
    # Desktop uses (D-106).
    images = [
        _png_image(size, render_icon(size))
        if size >= PNG_FROM
        else _ico_image(size, render_icon(size))
        for size in sizes
    ]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries = b""
    for size, data in zip(sizes, images, strict=True):
        side = 0 if size >= 256 else size  # 0 means 256 in an icon directory
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return header + entries + b"".join(images)


def _straight(premultiplied: bytes) -> bytes:
    """BGRA pixels with the alpha premultiplication undone."""
    out = bytearray(premultiplied)
    for i in range(0, len(out), 4):
        alpha = out[i + 3]
        if alpha:
            for j in range(3):
                out[i + j] = min(255, out[i + j] * 255 // alpha)
    return bytes(out)


def _png_image(size: int, premultiplied_top_down: bytes) -> bytes:
    """One icon image as a PNG (RGBA, top row first)."""
    import zlib  # noqa: PLC0415

    pixels = _straight(premultiplied_top_down)
    rows = bytearray()
    for y in range(size):
        rows += b"\0"  # no filter
        row = pixels[y * size * 4 : (y + 1) * size * 4]
        for i in range(0, len(row), 4):
            blue, green, red, alpha = row[i : i + 4]
            rows += bytes((red, green, blue, alpha))

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + chunk(b"IEND", b"")
    )


def _ico_image(size: int, premultiplied_top_down: bytes) -> bytes:
    """One icon image: a bottom-up 32-bit BMP (straight alpha) and an empty AND mask."""
    rows = [premultiplied_top_down[y * size * 4 : (y + 1) * size * 4] for y in range(size)]
    pixels = bytearray()
    for row in reversed(rows):  # icons are stored bottom row first
        for i in range(0, len(row), 4):
            blue, green, red, alpha = row[i : i + 4]
            if alpha:  # undo the premultiplication the layered window needed
                blue, green, red = (min(255, c * 255 // alpha) for c in (blue, green, red))
            pixels += bytes((blue, green, red, alpha))
    mask = b"\0" * (((size + 31) // 32) * 4 * size)
    info = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    return info + bytes(pixels) + mask


def shortcut_folders(desktop: bool = True, start_menu: bool = True) -> list[Path]:
    """Where the shortcuts go: the Desktop (wherever Windows redirects it) and Start menu."""
    folders = []
    if desktop:
        folders.append(_known_folder("Desktop") or Path.home() / "Desktop")
    if start_menu:
        appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        folders.append(appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return folders


def create_shortcuts(
    icon_folder: Path, folders: list[Path], run: Launch | None = None
) -> list[Path]:
    """Write the icon and one ``EU4 Chancellor.lnk`` in each folder.

    Raises:
        OSError: If PowerShell cannot write a shortcut.
    """
    icon_folder.mkdir(parents=True, exist_ok=True)
    data = icon_bytes()
    # Explorer caches icons by path: a new name for new pixels, the old files removed.
    icon = icon_folder / f"chancellor-{hashlib.sha256(data).hexdigest()[:8]}.ico"
    for old in icon_folder.glob("chancellor*.ico"):
        if old != icon:
            old.unlink(missing_ok=True)
    icon.write_bytes(data)
    run = run or launch()
    made = []
    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{NAME}.lnk"
        _write_shortcut(path, run, icon)
        made.append(path)
    _refresh_icons()
    return made


def _refresh_icons() -> None:
    """Ask Explorer to drop its cached icons, or a new shortcut may show a blank one."""
    if sys.platform == "win32":
        subprocess.run(["ie4uinit.exe", "-show"], capture_output=True, check=False)


def _write_shortcut(path: Path, run: Launch, icon: Path) -> None:
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK_PATH); "
        "$s.TargetPath = $env:LNK_TARGET; $s.Arguments = $env:LNK_ARGS; "
        "$s.WorkingDirectory = $env:LNK_FOLDER; $s.IconLocation = $env:LNK_ICON; "
        "$s.Description = 'Europa Universalis IV assistant'; $s.Save()"
    )
    env = os.environ | {
        "LNK_PATH": str(path),
        "LNK_TARGET": str(run.target),
        "LNK_ARGS": run.arguments,
        "LNK_FOLDER": str(run.folder),
        "LNK_ICON": f"{icon},0",
    }
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not path.is_file():
        raise OSError(f"Could not write {path}: {result.stderr.strip() or 'no shortcut made'}")


def _known_folder(name: str) -> Path | None:
    """A Windows special folder (the Desktop may be redirected to OneDrive)."""
    if sys.platform != "win32":
        return None
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            f"[Environment]::GetFolderPath('{name}')",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    path = result.stdout.strip()
    return Path(path) if result.returncode == 0 and path else None


def alert(message: str, title: str = NAME) -> None:
    """A Windows message box, for errors when there is no console (pythonw)."""
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415

        ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)  # MB_ICONERROR
