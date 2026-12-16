"""Application settings: environment variables, a ``.env`` file and the user's config.

Where a setting comes from, first match wins:

1. a real environment variable;
2. ``.env`` in the folder the command runs from (development);
3. the user's config, ``~/.eu4-chancellor/config.env``, which ``chancellor setup`` writes
   (D-047), so the commands work from any folder.

The user's config sits in the home folder, not under ``AppData``: Claude Desktop is a
Store app whose processes see a private copy of ``AppData``, and the MCP server it starts
must read the same file as a terminal.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_EFFORT = "medium"
# The player's API balance is small and fixed (D-028): what the app may spend in all, and
# the most one question may cost, in US dollars.
DEFAULT_API_BUDGET_USD = 5.0
DEFAULT_QUESTION_CAP_USD = 0.50


CONFIG_ENV = "CHANCELLOR_CONFIG"  # overrides where the user's config is (tests)


def user_config_path() -> Path:
    """Where ``chancellor setup`` keeps the user's settings."""
    override = os.environ.get(CONFIG_ENV)
    if override:
        return Path(override)
    return Path.home() / ".eu4-chancellor" / "config.env"


def write_user_config(values: dict[str, str]) -> Path:
    """Write settings into the user's config, keeping the keys not given.

    Returns:
        The config file.
    """
    path = user_config_path()
    merged = {**_read_dotenv(path), **values}
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# eu4-chancellor settings, written by `chancellor setup`; edit freely."]
    lines += [f"{key}={value}" for key, value in merged.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@dataclass(frozen=True)
class Settings:
    """Runtime configuration.

    Attributes:
        save_dir: Folder where EU4 writes its ``.eu4`` save files.
        game_dir: EU4 installation folder (contains ``eu4.exe``, ``common/``,
            ``localisation/``). Used for readable names and game mechanics data.
        api_key: API key for the LLM provider. Only required from Phase 2 onwards.
        model: Model identifier used by the LLM client.
        language: Localisation language (e.g. ``"spanish"``). ``None`` means detect it
            from the game's ``settings.txt``.
        effort: Effort level for the chat agent (``low``, ``medium``, ``high``, ``xhigh``,
            ``max``): how much the model thinks before answering.
        hotkey: The panel's system-wide shortcut, e.g. ``ctrl+shift+space``. ``None``
            uses the default (:data:`chancellor.app.hotkey.DEFAULT_HOTKEY`).
        stop_hotkey: The shortcut that stops the autonomous mode while it runs
            (:data:`chancellor.app.hotkey.DEFAULT_STOP_HOTKEY` by default).
        api_budget_usd: The most the app may spend on the API in all, across sessions.
        question_cap_usd: The most one question may cost.
        auto_dock: Whether the panel docks by itself at start on two screens (D-106);
            ``CHANCELLOR_AUTO_DOCK=0`` turns it off.
        notifications: Whether a fired watch or a stop of the autonomous mode shows a
            Windows notification (D-106); ``CHANCELLOR_NOTIFICATIONS=0`` turns it off.
    """

    save_dir: Path | None
    game_dir: Path | None
    api_key: str | None
    model: str = DEFAULT_MODEL
    language: str | None = None
    effort: str = DEFAULT_EFFORT
    hotkey: str | None = None
    stop_hotkey: str | None = None
    api_budget_usd: float = DEFAULT_API_BUDGET_USD
    question_cap_usd: float = DEFAULT_QUESTION_CAP_USD
    auto_dock: bool = True
    notifications: bool = True


def _read_dotenv(path: Path) -> dict[str, str]:
    """Parse a minimal ``KEY=VALUE`` dotenv file, ignoring comments and blank lines."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():  # Notepad may mark it
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_settings(dotenv_path: Path | None = None) -> Settings:
    """Build :class:`Settings` from the environment, ``.env`` and the user's config.

    Real environment variables win over ``.env``, which wins over the user's config.

    Args:
        dotenv_path: Path to the ``.env`` file. Defaults to ``./.env``.

    Returns:
        The resolved settings.
    """
    file_values = {**_read_dotenv(user_config_path()), **_read_dotenv(dotenv_path or Path(".env"))}

    def get(key: str) -> str | None:
        return os.environ.get(key) or file_values.get(key) or None

    def get_path(key: str) -> Path | None:
        value = get(key)
        return Path(value).expanduser() if value else None

    return Settings(
        save_dir=get_path("EU4_SAVE_DIR"),
        game_dir=get_path("EU4_GAME_DIR"),
        api_key=get("ANTHROPIC_API_KEY"),
        model=get("CHANCELLOR_MODEL") or DEFAULT_MODEL,
        language=get("EU4_LANGUAGE"),
        effort=get("CHANCELLOR_EFFORT") or DEFAULT_EFFORT,
        hotkey=get("CHANCELLOR_HOTKEY"),
        stop_hotkey=get("CHANCELLOR_STOP_HOTKEY"),
        api_budget_usd=_dollars(get("CHANCELLOR_API_BUDGET_USD"), DEFAULT_API_BUDGET_USD),
        question_cap_usd=_dollars(get("CHANCELLOR_QUESTION_CAP_USD"), DEFAULT_QUESTION_CAP_USD),
        auto_dock=_switch(get("CHANCELLOR_AUTO_DOCK")),
        notifications=_switch(get("CHANCELLOR_NOTIFICATIONS")),
    )


def _switch(value: str | None, default: bool = True) -> bool:
    """A yes/no setting: ``0``, ``no``, ``false`` and ``off`` turn it off."""
    if value is None:
        return default
    return value.strip().lower() not in ("0", "no", "false", "off")


def _dollars(value: str | None, default: float) -> float:
    """A non-negative amount of dollars from the environment, or ``default``."""
    try:
        amount = float(value) if value else default
    except ValueError:
        return default
    return amount if amount >= 0 else default
