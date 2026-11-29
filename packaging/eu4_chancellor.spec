# PyInstaller spec for the EU4 Chancellor folder (D-108). Build with
#   python packaging/build_exe.py
# which writes the icon first. One analysis, two programs sharing the same files:
# "EU4 Chancellor.exe" (windowed: the panel) and "chancellor.exe" (console: the CLI and
# the MCP server Claude Desktop starts).
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821 - defined by PyInstaller
ICON = str(ROOT / "build" / "chancellor.ico")

analysis = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=[(str(ROOT / "src" / "chancellor" / "app" / "web"), "chancellor/app/web")],
    hiddenimports=[
        *collect_submodules("chancellor"),
        *collect_submodules("webview"),
        *collect_submodules("mcp", filter=lambda name: not name.startswith("mcp.cli")),
    ],
    excludes=["pytest", "ruff", "tkinter"],
    noarchive=False,
)
pyz = PYZ(analysis.pure)  # noqa: F821

panel = EXE(  # noqa: F821
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="EU4 Chancellor",
    console=False,
    icon=ICON,
)
cli = EXE(  # noqa: F821
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="chancellor",
    console=True,
    icon=ICON,
)
COLLECT(  # noqa: F821
    panel,
    cli,
    analysis.binaries,
    analysis.datas,
    name="EU4 Chancellor",
)
