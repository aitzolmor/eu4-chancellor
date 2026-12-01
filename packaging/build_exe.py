"""Build the EU4 Chancellor folder: two executables that need no Python (D-108).

Run it from the project with the build extras installed::

    pip install -e ".[ui,build]"
    python packaging/build_exe.py

It writes the crown icon (``build/chancellor.ico``) and runs PyInstaller with
``packaging/eu4_chancellor.spec``; the result is ``dist/EU4 Chancellor/``, which can be
copied anywhere (or zipped for a release). Inside, ``chancellor.exe shortcut`` puts the
Desktop and Start menu shortcuts, and ``chancellor.exe mcp-config`` prints the entry
Claude Desktop needs, both pointing to the executables.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    """Write the icon and run PyInstaller; the exit code is PyInstaller's."""
    sys.path.insert(0, str(ROOT / "src"))
    from chancellor.app.shortcut import icon_bytes  # noqa: PLC0415

    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    (build / "chancellor.ico").write_bytes(icon_bytes())
    import PyInstaller.__main__  # noqa: PLC0415

    PyInstaller.__main__.run(
        [
            str(ROOT / "packaging" / "eu4_chancellor.spec"),
            "--noconfirm",
            "--distpath",
            str(ROOT / "dist"),
            "--workpath",
            str(build / "pyinstaller"),
        ]
    )
    print(f"Built {ROOT / 'dist' / 'EU4 Chancellor'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
