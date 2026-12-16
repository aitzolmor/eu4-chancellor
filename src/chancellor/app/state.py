"""Small pieces of the desktop app's state kept between sessions.

Where the floating icon was left, the side of the screen the overlay opens on, the
panel's language and the running total spent on the API (:mod:`chancellor.app.budget`).

Stored as JSON next to the game-data cache, not inside it, so ``chancellor
clear-cache`` does not forget them. A missing file means "nothing saved", and an
unreadable one goes back to its last good version (:mod:`chancellor.files`): the app
never fails to start because of it.
"""

from __future__ import annotations

import contextlib
import json
from typing import Any

from chancellor.app.layout import IconPlace
from chancellor.files import load_json, locked, save_with_backup, state_dir

_FILE = "state.json"


def load_icon_place() -> IconPlace | None:
    """Where the floating icon was left, if that was saved and is readable."""
    data = _read().get("icon")
    if not isinstance(data, dict):
        return None
    try:
        return IconPlace(
            monitor=str(data["monitor"]),
            primary=bool(data.get("primary", False)),
            x=float(data["x"]),
            y=float(data["y"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def save_icon_place(place: IconPlace) -> None:
    """Remember where the floating icon is. Failing to write is not an error."""
    _write("icon", {"monitor": place.monitor, "primary": place.primary, "x": place.x, "y": place.y})


def load_overlay_side() -> str | None:
    """The side the player chose for the overlay (``left`` or ``right``), if saved."""
    side = _read().get("overlay_side")
    return side if side in ("left", "right") else None


def save_overlay_side(side: str) -> None:
    """Remember the overlay side. Failing to write is not an error."""
    _write("overlay_side", side)


PANEL_LANGUAGES = ("en", "fr", "es")


def load_panel_language() -> str | None:
    """The language the player chose for the panel (``en``, ``fr`` or ``es``), if saved."""
    code = _read().get("panel_language")
    return code if code in PANEL_LANGUAGES else None


def save_panel_language(code: str) -> None:
    """Remember the panel's language. Failing to write is not an error."""
    _write("panel_language", code)


def load_api_spent() -> float:
    """US dollars the app has spent on the API so far, across sessions."""
    value = _read().get("api_spent_usd")
    return float(value) if isinstance(value, int | float) and value >= 0 else 0.0


def save_api_spent(amount: float) -> None:
    """Record the running total spent on the API."""
    _write("api_spent_usd", round(amount, 6))


def add_api_spent(amount: float) -> None:
    """Add to the total spent on the API, whichever program is spending (D-125)."""
    with contextlib.suppress(OSError), locked(state_dir() / _FILE):
        save_api_spent(load_api_spent() + amount)


def _write(key: str, value: Any) -> None:
    path = state_dir() / _FILE
    with contextlib.suppress(OSError), locked(path):
        data = load_json(path, _as_dict, dict)
        data[key] = value
        save_with_backup(path, json.dumps(data, indent=2))


def _read() -> dict[str, Any]:
    try:
        return load_json(state_dir() / _FILE, _as_dict, dict)
    except OSError:
        return {}


def _as_dict(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("not a JSON object")
    return raw
