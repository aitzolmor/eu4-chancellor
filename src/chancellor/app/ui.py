"""The Chancellor's desktop panel: a pywebview window beside the game (D-021, UI_DESIGN).

The page under ``app/web/`` is plain HTML, CSS and JavaScript. It calls the methods of
:class:`PanelApi` through pywebview's ``js_api`` bridge; each call returns plain JSON
values, so the class is testable without a window. pywebview is an optional dependency
(``pip install -e ".[ui]"``) and is imported only when the window opens.

Build order steps 1-6: the header (country, date, save), alerts and the key numbers,
refreshed when the game writes a new save (:class:`chancellor.watcher.SaveWatcher` fires
a ``save-changed`` event in the page), and arranging the panel and Claude Desktop around
the game (:mod:`chancellor.app.layout`, D-022): docked on the second screen when there
are two, or behind a floating icon that opens them as an overlay when there is one.
Quick questions copy a ready-made prompt and bring Claude Desktop to the front, and a
system-wide shortcut (:mod:`chancellor.app.hotkey`) opens the overlay or Claude Desktop
from inside the game. The app follows a second screen appearing or dropping while it
runs (a Miracast link, for instance) and remembers where the icon was left
(:mod:`chancellor.app.state`). By default the chat runs in Claude Desktop; the paid API
chat (:mod:`chancellor.app.api_chat`) is a mode the player switches on for the session,
within a budget (D-020, D-028).
"""

from __future__ import annotations

import contextlib
import json
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any

from chancellor.app.api_chat import ApiChat
from chancellor.app.hotkey import (
    DEFAULT_HOTKEY,
    DEFAULT_STOP_HOTKEY,
    GlobalHotkey,
    HotkeyError,
    describe_hotkey,
)
from chancellor.app.icon_window import FloatingIcon
from chancellor.app.layout import Docker, DockError, enable_dpi_awareness
from chancellor.app.mcp_server import CampaignProvider
from chancellor.app.notify import notify
from chancellor.app.panel_text import translate_fields
from chancellor.app.state import (
    PANEL_LANGUAGES,
    load_icon_place,
    load_overlay_side,
    load_panel_language,
    save_icon_place,
    save_overlay_side,
    save_panel_language,
)
from chancellor.config import Settings
from chancellor.context.alerts import campaign_alerts
from chancellor.context.autonomy import Autonomy, autonomy_path, request_stop
from chancellor.context.autonomy import load as load_autonomy
from chancellor.context.campaign import Campaign, CountryLookupError
from chancellor.context.status import campaign_status
from chancellor.game.imperial_reforms import ImperialReformLibrary
from chancellor.game.localisation import detect_language
from chancellor.player.charts import read_request, request_path
from chancellor.player.context import context_path
from chancellor.save.loader import find_current_save
from chancellor.watcher import SaveWatcher

WEB_DIR = Path(__file__).parent / "web"
WINDOW_TITLE = "Chancellor"
ICON_TITLE = "Chancellor icon"
# Logical pixels; the main screen at 150% scaling is about 1493×933 (UI_DESIGN).
WINDOW_SIZE = (440, 860)
MIN_SIZE = (320, 300)  # small enough for the overlay's top 40% on a 1400 px screen
ICON_SIZE = 64
SIDES = ("left", "right")  # where the overlay can open on one screen
# The game's localisation languages the panel speaks too (D-111); others get English.
GAME_LANGUAGES = {"spanish": "es", "french": "fr", "english": "en"}
SCREEN_CHECK_SECONDS = 2.0  # how often the app looks for screens appearing or dropping
PDX_TOOLS_URL = "https://pdx.tools/"
CHART_CHECK_SECONDS = 1.0  # how often the app looks for a show_chart request (D-068)
BACKGROUND = "#323437"  # matches the page, so the window does not flash white


class PanelApi:
    """What the page can ask for. Public methods are exposed to JavaScript.

    Attributes are private on purpose: pywebview exposes public attributes to the page
    too, and the provider is not meant to be reachable from JavaScript.
    """

    def __init__(
        self,
        provider: CampaignProvider,
        clock: Callable[[], float] = time.time,
        game_dir: Path | None = None,
    ) -> None:
        """Create the API.

        Args:
            provider: Loads the newest save and reloads it when it changes.
            clock: Seconds since the epoch; replaceable in tests.
            game_dir: The game installation, for alerts that need game data (the next
                imperial reform). Without it those alerts are skipped.
        """
        self._provider = provider
        self._clock = clock
        self._hotkey: GlobalHotkey | None = None
        self._stop_keys: str | None = None  # set when the app opens (D-124)
        self._stop_hotkey: GlobalHotkey | None = None  # only while Claude plays
        self._game_dir = game_dir
        self._reforms: ImperialReformLibrary | None = None
        self._docker: Docker | None = None
        self._windows: dict[str, Any] = {}
        self._overlay_open = False
        self._mode = "two_screens"  # or "overlay" (one screen, behind the floating icon)
        self._side = "right"  # the overlay side the player chose (set_overlay_side)
        self._redock = False  # docked when the second screen dropped: dock again on return
        self._quitting = False
        self._undocked_by_hand = False
        self._stop_icon = threading.Event()
        self._chat: ApiChat | None = None  # the paid API chat, when settings allow it
        self._announced: set[int] = set()  # fired watches already flashed (D-042)
        self._autonomy_file: Path | None = None  # set by run_panel (D-070)
        self._notify: Callable[[str, str], Any] | None = None  # Windows notifications (D-106)
        self._seen_watches: set[int] | None = None  # fired before the app started: no toast
        self._language: str | None = None  # the game's language, for the panel's requests

    def status(self) -> dict[str, Any]:
        """The current campaign's key facts, or an error message for the page.

        Returns:
            ``{"ok": True, "status": {...}, "read_at": <epoch seconds>}`` or
            ``{"ok": False, "error": "<message>"}``.
        """
        try:
            campaign = self._provider.toolbox().campaign
            status = campaign_status(campaign, self._provider.save_path)
        except (RuntimeError, OSError, KeyError, ValueError) as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}
        return {"ok": True, "status": status.to_dict(), "read_at": self._clock()}

    def alerts(self) -> dict[str, Any]:
        """What needs attention, most severe first. Slower than :meth:`status` (~1 s).

        Returns:
            ``{"ok": True, "alerts": [{"kind", "severity", "text"}, ...]}`` or
            ``{"ok": False, "error": "<message>"}``.
        """
        try:
            toolbox = self._provider.toolbox()
            alerts = campaign_alerts(
                toolbox.campaign, reforms=self._imperial_reforms(), ready=toolbox.ready()
            )
            fired = toolbox.player_plan()["fired"]
        except (RuntimeError, OSError, KeyError, ValueError) as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}
        self._announce([w["id"] for w in fired])
        watches = [
            {
                "kind": "watch",
                "severity": "high",
                "text": f"{w['description']} (since {w['fired']})",
                "watch": w["id"],
            }
            for w in fired
        ]
        found = watches + [alert.to_dict() for alert in alerts]
        return {"ok": True, "alerts": self._in_language(found, "text")}

    def _announce(self, fired: list[int]) -> None:
        """Make fired watches noticeable outside the page (D-042).

        One screen: the floating icon shows a red dot while any fired watch is waiting
        to be cleared. Two screens: the panel's taskbar button flashes when a new one
        fires, until the player looks at the panel.
        """
        icon = self._windows.get("icon")
        if icon is not None:
            icon.set_badge(bool(fired))
        new = set(fired) - self._announced
        self._announced = set(fired)
        self._toast_watches(fired)
        if new and self._mode == "two_screens":
            # No panel window to flash when not on Windows.
            with contextlib.suppress(DockError, OSError):
                self._get_docker().flash_panel()

    def _toast_watches(self, fired: list[int], descriptions: dict[int, str] | None = None) -> None:
        """A Windows notification for each watch fired since the app started (D-106)."""
        if self._seen_watches is None:  # the first check: those are old news
            self._seen_watches = set(fired)
            return
        new = [w for w in fired if w not in self._seen_watches]
        self._seen_watches |= set(fired)
        if self._notify is None:
            return
        for watch in new:
            text = (descriptions or self._watch_texts).get(watch, f"Watch #{watch}")
            self._notify("EU4 Chancellor: a watch fired", text)

    @property
    def _watch_texts(self) -> dict[int, str]:
        try:
            fired = self._provider.toolbox().player_plan()["fired"]
        except (RuntimeError, OSError, KeyError, ValueError):
            return {}
        return {w["id"]: str(w["description"]) for w in fired}

    def _auto_dock(self, interval: float = 2.0, rounds: int | None = None) -> bool:
        """Dock whenever Claude Desktop's window appears, while the app runs (D-106, D-121).

        Claude Desktop may start long after the panel, and closing it with its X only
        hides it; each time its window shows up again it is docked, which also makes it
        paint (it stayed blank until docked). After the player undocks by hand it stops.

        Args:
            interval: Seconds between looks.
            rounds: Looks before giving up (for tests); ``None`` runs until the app quits.

        Returns:
            Whether it docked at least once.
        """
        docked_to: int | None = None
        done = False
        count = 0
        while not self._quitting and not self._undocked_by_hand:
            if self._mode == "two_screens":
                try:
                    chat = self._get_docker().chat_window()
                except (DockError, OSError):
                    chat = None
                if chat is None:
                    docked_to = None
                elif chat != docked_to and self.dock().get("ok"):
                    docked_to, done = chat, True
                    self._emit("layout-changed", {"docked": True})
            count += 1
            if (rounds is not None and count >= rounds) or self._stop_icon.wait(interval):
                break
        return done

    def war_candidates(self) -> dict[str, Any]:
        """Countries to offer in the War tab's simulation (D-122).

        Returns:
            ``{"ok": True, "countries": [{"tag", "name", "why"}]}`` or an error.
        """
        try:
            countries = self._provider.toolbox().war_candidates()
        except Exception as exc:  # noqa: BLE001 - the page shows any failure
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "countries": countries}

    def war_simulation(self, target: str) -> dict[str, Any]:
        """Both sides of a war on ``target`` as they would line up (D-122).

        Args:
            target: A tag or a country's name, in any of the game's spellings.

        Returns:
            ``{"ok": True, "war": {...}}`` or ``{"ok": False, "error": "<message>"}``.
        """
        try:
            war = self._provider.toolbox().war_simulation(target)
        except Exception as exc:  # noqa: BLE001 - unknown country, no save...
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "war": war}

    def trends(self) -> dict[str, Any]:
        """The journal's numbers over the campaign, for the Charts tab (D-045).

        Returns:
            ``{"ok": True, "trends": {"dates", "years", "series", "labels", "events"}}``
            or ``{"ok": False, "error": "<message>"}``.
        """
        try:
            toolbox = self._provider.toolbox()
            return {
                "ok": True,
                "trends": self._in_language(toolbox.trends(), "text"),
                "compare": toolbox.compare_options(),
            }
        except (RuntimeError, OSError, KeyError, ValueError) as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}

    def war_room(self) -> dict[str, Any]:
        """The player's wars for the War tab (D-091): empty at peace.

        Returns:
            ``{"ok": True, "wars": [...]}`` or ``{"ok": False, "error": "<message>"}``.
        """
        try:
            wars = self._provider.toolbox().war_room()
            return {
                "ok": True,
                "wars": self._in_language(wars, "advice", "why", "closest", "score_source"),
            }
        except (RuntimeError, OSError, KeyError, ValueError) as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}

    def roadmap(self) -> dict[str, Any]:
        """The campaign's roadmap for the Roadmap tab (D-094): ``None`` until Claude drew one.

        Returns:
            ``{"ok": True, "roadmap": {...} | None}`` or ``{"ok": False, "error": "..."}``.
        """
        try:
            return {
                "ok": True,
                "roadmap": self._in_language(self._provider.toolbox().roadmap(), "text"),
            }
        except (RuntimeError, OSError, KeyError, ValueError) as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}

    def set_compare(self, countries: list[str]) -> dict[str, Any]:
        """Pick the countries the Charts tab compares with; an empty list means rivals.

        Returns:
            ``{"ok": True, "picked": [...]}`` or ``{"ok": False, "error": "<message>"}``.
        """
        try:
            picked = self._provider.toolbox().set_compare(list(countries or []))
        except (RuntimeError, OSError, KeyError, ValueError, CountryLookupError) as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}
        return {"ok": True, "picked": picked}

    def plan(self) -> dict[str, Any]:
        """The player's goals, wants and limits, decisions and waiting watches (D-041).

        Returns:
            ``{"ok": True, "plan": {"entries", "waiting", "fired"}}`` or
            ``{"ok": False, "error": "<message>"}``.
        """
        try:
            plan = self._provider.toolbox().player_plan()
            fields = ("label", "progress", "now", "events", "description")
            return {"ok": True, "plan": self._in_language(plan, *fields)}
        except (RuntimeError, OSError, KeyError, ValueError) as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}

    def dismiss(self, entry_id: int) -> dict[str, Any]:
        """Remove a fired watch, or an entry of the plan, by its id."""
        try:
            done = self._provider.toolbox().run(
                "update_player_context", {"action": "remove", "entry": int(entry_id)}
            )
        except (RuntimeError, OSError, KeyError, ValueError) as exc:
            return {"ok": False, "error": str(exc) or exc.__class__.__name__}
        return {"ok": True, "message": done}

    def _imperial_reforms(self) -> ImperialReformLibrary | None:
        if self._reforms is None and self._game_dir is not None:
            self._reforms = ImperialReformLibrary.load(self._game_dir)
        return self._reforms

    def layout_mode(self) -> dict[str, Any]:
        """``two_screens`` (dock buttons) or ``overlay`` (floating icon), for the page.

        ``docked`` says whether the windows are docked on the second screen now (after
        the screen returns, the app docks again by itself).
        """
        docked = self._mode == "two_screens" and self._docker is not None and self._docker.docked
        return {"mode": self._mode, "docked": docked, "side": self._side}

    def dock(self) -> dict[str, Any]:
        """Dock the panel and Claude Desktop on the second screen.

        Returns:
            ``{"ok": True, "mode": "two_screens" | "overlay", "game_found": bool}`` or
            ``{"ok": False, "error": "<message>"}``.
        """
        try:
            return {"ok": True, **self._get_docker().dock()}
        except (DockError, OSError) as exc:
            return {"ok": False, "error": str(exc)}

    def undock(self) -> dict[str, Any]:
        """Put the docked windows back where they were."""
        if self._docker is not None:
            self._docker.undock()
        self._undocked_by_hand = True  # the automatic docking stops (D-121)
        return {"ok": True}

    def toggle_overlay(self) -> dict[str, Any]:
        """Open or close the overlay (one screen). Called by the floating icon.

        Returns:
            ``{"ok": True, "open": bool}`` or ``{"ok": False, "error": "<message>"}``.
        """
        panel = self._windows.get("panel")
        if panel is None:
            return {"ok": False, "error": "The panel window is not ready yet."}
        try:
            docker = self._get_docker()
            if self._overlay_open:
                panel.hide()
                docker.put_away()
                self._overlay_open = False
            else:
                panel.show()
                # A window created hidden is centred by pywebview when first shown, which
                # can land after our move; place it once visible, then once more.
                docker.wait_visible(WINDOW_TITLE)
                docker.dock(side=self._side)
                time.sleep(0.3)
                docker.dock(side=self._side)
                docker.raise_icon(ICON_TITLE)
                self._overlay_open = True
        except (DockError, OSError) as exc:
            panel.hide()
            self._overlay_open = False
            return {"ok": False, "error": str(exc)}
        icon = self._windows.get("icon")
        if icon is not None:  # keep the icon in step when the panel closed the overlay
            icon.set_open(self._overlay_open)
        return {"ok": True, "open": self._overlay_open}

    def set_overlay_side(self, side: str) -> dict[str, Any]:
        """Choose the side of the screen the overlay opens on, and remember it.

        The player picks it to keep the part of the game's interface they need in view;
        it does not follow the floating icon, which is moved out of the way instead. An
        open overlay moves at once.

        Returns:
            ``{"ok": True, "side": side}`` or ``{"ok": False, "error": "<message>"}``.
        """
        if side not in SIDES:
            return {"ok": False, "error": f"Unknown side '{side}'."}
        self._side = side
        save_overlay_side(side)
        if self._overlay_open:
            try:
                docker = self._get_docker()
                docker.dock(side=side)
                docker.raise_icon(ICON_TITLE)
            except (DockError, OSError) as exc:
                return {"ok": False, "error": str(exc)}
        return {"ok": True, "side": side}

    def panel_language(self) -> dict[str, Any]:
        """The language of the panel's own words (D-111).

        The player's choice when saved, otherwise the game's language when the panel has
        it (French or Spanish), otherwise English.

        Returns:
            ``{"ok": True, "language": "en" | "fr" | "es"}``.
        """
        chosen = load_panel_language() or GAME_LANGUAGES.get(self._language or "", "en")
        return {"ok": True, "language": chosen}

    def _in_language(self, data: Any, *fields: str) -> Any:
        """``data`` with the named text fields in the panel's language (D-113)."""
        return translate_fields(data, fields, self.panel_language()["language"])

    def _autonomy_detail(self, state: Autonomy | None) -> dict[str, Any] | None:
        """The autonomous mode's state for the page, in the panel's language."""
        fields = ("summary", "reason", "status", "mode", "text")
        detail = _autonomy_detail(state)
        if detail is not None:
            key = self._stop_hotkey
            detail["stop_keys"] = describe_hotkey(key.text) if key and key.registered else ""
        return self._in_language(detail, *fields)

    def set_panel_language(self, code: str) -> dict[str, Any]:
        """Choose the language of the panel's own words, and remember it.

        Returns:
            ``{"ok": True, "language": code}`` or ``{"ok": False, "error": "<message>"}``.
        """
        if code not in PANEL_LANGUAGES:
            return {"ok": False, "error": f"Unknown language '{code}'."}
        save_panel_language(code)
        return {"ok": True, "language": code}

    def quit(self) -> dict[str, Any]:
        """Close the app (the floating icon's "Close Chancellor" menu).

        The windows are destroyed on another thread: destroying the icon from inside its
        own pending call would wait on itself.
        """
        self._quitting = True
        self._stop_icon.set()
        threading.Thread(target=self._shut_down, name="quit", daemon=True).start()
        return {"ok": True}

    def _shut_down(self) -> None:
        time.sleep(0.05)  # let the page receive this call's answer first
        if self._docker is not None and self._docker.docked:
            self._docker.undock()
        for window in list(self._windows.values()):
            window.destroy()

    def _keep_icon_in_view(self) -> None:
        """Hide the floating icon while the game is not in front, or on two screens."""
        try:
            self._get_docker().keep_icon_in_view(
                ICON_TITLE,
                stop=self._stop_icon,
                keep_visible=lambda: self._overlay_open,
                allowed=lambda: self._mode == "overlay",
            )
        except (DockError, OSError):
            return

    def _set_screens(self, count: int) -> None:
        """Switch between docking (two screens or more) and the overlay (one screen).

        Called whenever the number of screens changes. When the second screen drops,
        docked windows go back where they were, the panel hides and the floating icon
        takes over; when it returns, the overlay closes, the panel shows again and, if
        it was docked before, docks again.
        """
        mode = "overlay" if count == 1 else "two_screens"
        if mode == self._mode:
            return
        panel = self._windows.get("panel")
        docker = self._docker
        if mode == "overlay":
            self._redock = docker is not None and docker.docked
            if docker is not None and docker.docked:
                docker.undock()
            if panel is not None:
                panel.hide()
            self._overlay_open = False
            icon = self._windows.get("icon")
            if icon is not None:
                icon.set_open(False)
            self._mode = mode
        else:
            if self._overlay_open:
                self.toggle_overlay()
            self._mode = mode
            if panel is not None:
                panel.show()
            if self._redock:
                self._redock = False
                self.dock()
        if panel is not None:
            panel.evaluate_js(LAYOUT_CHANGED_SCRIPT)

    def _watch_screens(self, interval: float = SCREEN_CHECK_SECONDS) -> None:
        """Follow screens appearing or dropping until the app quits."""
        docker = self._docker
        if docker is None:
            return
        while not self._stop_icon.wait(interval):
            try:
                count = docker.screens()
            except OSError:
                continue
            if count:
                self._set_screens(count)

    def _icon_moved(self) -> None:
        """Remember where the player left the icon, for the next session."""
        try:
            place = self._get_docker().icon_place(ICON_TITLE)
        except (DockError, OSError):
            return
        if place is not None:
            save_icon_place(place)

    def _attach(self, **windows: Any) -> None:
        """Give the API the pywebview windows it shows, hides and closes."""
        self._windows.update(windows)

    def _get_docker(self) -> Docker:
        if self._docker is None:
            self._docker = Docker(WINDOW_TITLE)
        return self._docker

    def hotkey(self) -> dict[str, Any]:
        """The system-wide shortcut, if it could be registered, for the page."""
        if self._hotkey is None or not self._hotkey.registered:
            return {"registered": False}
        return {"registered": True, "keys": describe_hotkey(self._hotkey.text)}

    def _on_hotkey(self) -> None:
        """The shortcut: toggle the overlay (one screen) or bring Claude Desktop forward."""
        if self._mode == "overlay":
            self.toggle_overlay()
            return
        try:
            self._get_docker().focus_chat()
        except (DockError, OSError):
            return

    def ask_claude(self, kind: str) -> dict[str, Any]:
        """Send Claude Desktop one of the panel's requests (D-110): ``roadmap`` for now.

        The message appears in Claude Desktop as if the player typed it: Claude Desktop
        takes no message from other programs, and only the paid API could answer unseen.

        Returns:
            ``{"ok": True}`` or ``{"ok": False, "error": "<message>"}``.
        """
        prompt = PANEL_PROMPTS.get(kind)
        if prompt is None:
            return {"ok": False, "error": f"Unknown request {kind!r}."}
        language = self._language or "the game's language"
        try:
            self._get_docker().send_to_chat(prompt.format(language=language))
        except (DockError, OSError) as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True}

    def chat_mode(self) -> dict[str, Any]:
        """The chat mode in use and the API budget, for the menu and the header badge.

        Claude Desktop unless the player switched the API chat on this session (D-020).
        """
        if self._chat is None:
            return {"mode": "claude_desktop", "api_available": False, "reason": "Not set up."}
        return self._chat.state()

    def set_chat_mode(self, mode: str) -> dict[str, Any]:
        """Switch the chat between ``claude_desktop`` and ``api`` (the page confirms first)."""
        if self._chat is None:
            return {"ok": False, "error": "The API chat is not set up."}
        return self._chat.set_mode(mode)

    def ask_api(self, question: str) -> dict[str, Any]:
        """Ask the paid API chat; the answer streams to the page as ``chat-*`` events."""
        if self._chat is None:
            return {"ok": False, "error": "The API chat is not set up."}
        return self._chat.ask(question, self._emit)

    def open_pdx_tools(self) -> dict[str, Any]:
        """Open PDX Tools in the browser and show the latest save in Explorer (D-067).

        PDX Tools reads a save only from a file picker or a drop, so the player drags the
        selected file onto the page; the save stays in their browser unless they share it.

        Returns:
            ``{"ok": True, "save": "<file name>"}`` or ``{"ok": False, "error": "<message>"}``.
        """
        save_dir = self._provider.settings.save_dir
        if save_dir is None:
            return {"ok": False, "error": "The save folder is not set (chancellor setup)."}
        try:
            save = find_current_save(save_dir)
        except FileNotFoundError as exc:
            return {"ok": False, "error": str(exc)}
        webbrowser.open(PDX_TOOLS_URL)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", f"/select,{save}"])  # noqa: S603, S607
        return {"ok": True, "save": save.name}

    def autonomy(self) -> dict[str, Any]:
        """The autonomous mode's state, for the banner (D-070).

        Returns:
            ``{"ok": True, "autonomy": {...} | None}``.
        """
        state = load_autonomy(self._autonomy_file) if self._autonomy_file else None
        return {"ok": True, "autonomy": self._autonomy_detail(state)}

    def autonomy_log(self) -> dict[str, Any]:
        """The whole diary of the autonomous run, for the Claude tab (D-110).

        Returns:
            ``{"ok": True, "state": {...} | None, "diary": [{date, kind, text, ...}]}``.
        """
        state = load_autonomy(self._autonomy_file) if self._autonomy_file else None
        diary = [
            {k: str(v) for k, v in entry.items() if k in DIARY_FIELDS}
            for entry in (state.diary if state else [])
        ]
        diary = self._in_language(diary, "text")
        return {"ok": True, "state": self._autonomy_detail(state), "diary": diary}

    def stop_autonomy(self) -> dict[str, Any]:
        """The player's *Stop*: Claude reads it before its next action and stops.

        Returns:
            ``{"ok": True, "autonomy": {...}}`` or ``{"ok": False, "error": "<message>"}``.
        """
        if self._autonomy_file is None:
            return {"ok": False, "error": "The save folder is not set (chancellor setup)."}
        state = request_stop(self._autonomy_file)
        if state is None:
            return {"ok": False, "error": "Claude is not playing on its own."}
        return {"ok": True, "autonomy": self._autonomy_detail(state)}

    def _watch_autonomy(self, path: Path, interval: float = CHART_CHECK_SECONDS) -> None:
        """Tell the page whenever the autonomous mode's state changes, until the app quits."""
        last = None
        running: bool | None = None
        while not self._stop_icon.wait(interval):
            state = load_autonomy(path)
            self._listen_for_stop(bool(state and state.running))
            stamp = (state.updated, state.stop_requested) if state else None
            if stamp != last:
                last = stamp
                self._emit("autonomy-changed", self._autonomy_detail(state))
            now = bool(state and state.running)
            if running and not now and state is not None and self._notify is not None:
                why = state.reason or state.status
                self._notify("EU4 Chancellor: the autonomous mode stopped", why)  # D-106
            running = now
        self._listen_for_stop(False)

    def _listen_for_stop(self, running: bool) -> None:
        """Hold the *Stop* shortcut only while Claude plays, so other programs keep it."""
        if running and self._stop_hotkey is None and self._stop_keys is not None:
            try:
                self._stop_hotkey = GlobalHotkey(self._stop_keys, self._on_stop_hotkey)
            except HotkeyError:
                self._stop_keys = None  # a shortcut that cannot be read: the button stays
                return
            self._stop_hotkey.start()
        elif not running and self._stop_hotkey is not None:
            self._stop_hotkey.stop()
            self._stop_hotkey = None

    def _on_stop_hotkey(self) -> None:
        """The *Stop* shortcut: the same as the panel's button, whichever window is in front."""
        result = self.stop_autonomy()
        if not result["ok"]:
            return
        self._emit("autonomy-changed", result["autonomy"])
        if self._notify is not None:
            self._notify("EU4 Chancellor: Stop received", "Claude stops before its next action")

    def show_requested_chart(self, request: dict[str, Any]) -> None:
        """Bring the panel up on the chart the Chancellor pointed to (D-068).

        On one screen the overlay opens if it was closed; otherwise the panel window is
        shown. The page then opens its Charts tab and marks the chart.
        """
        panel = self._windows.get("panel")
        if panel is None:
            return
        if self._mode == "overlay":
            if not self._overlay_open:
                self.toggle_overlay()
        else:
            panel.show()
            panel.restore()
        self._emit("show-chart", {"chart": request["chart"]})

    def _watch_chart_requests(self, path: Path, interval: float = CHART_CHECK_SECONDS) -> None:
        """Follow ``show_chart`` requests until the app quits; older ones are ignored."""
        # The whole request, not only its time: Windows' clock moves in ~15 ms steps, so
        # two requests close together can carry the same "at".
        last = read_request(path)
        while not self._stop_icon.wait(interval):
            request = read_request(path)
            if request is not None and request != last:
                last = request
                try:
                    self.show_requested_chart(request)
                except Exception:  # noqa: BLE001 - a window error must not stop the watch
                    continue

    def _emit(self, name: str, detail: dict[str, Any]) -> None:
        """Send an event to the page (from any thread)."""
        panel = self._windows.get("panel")
        if panel is not None:
            panel.evaluate_js(event_script(name, detail))


def run_panel(settings: Settings, load: Callable[[Path], Campaign]) -> None:
    """Open the panel and block until the app is closed.

    With two screens the panel opens as a normal window with dock buttons. With one, only
    a floating icon appears over the game; clicking it opens the panel and Claude Desktop
    as an overlay on that side of the screen (D-022). The icon exists in both cases and
    is only shown with one screen, so the app can switch while it runs.

    Args:
        settings: Save and game folders.
        load: Loads a campaign (with localisation) from a save path.

    Raises:
        ImportError: If pywebview is not installed.
    """
    import webview  # optional dependency: pip install -e ".[ui]"

    enable_dpi_awareness()  # before any window exists, so docking uses real pixels

    try:
        docker: Docker | None = Docker(WINDOW_TITLE)
        one_screen = docker.screens() == 1
    except DockError:
        docker, one_screen = None, False

    api = PanelApi(CampaignProvider(settings, load), game_dir=settings.game_dir)
    api._autonomy_file = autonomy_path(context_path(settings.save_dir))
    api._docker = docker
    api._mode = "overlay" if one_screen else "two_screens"
    api._side = load_overlay_side() or "right"
    api._chat = ApiChat(settings, api._provider.toolbox)
    api._notify = notify if settings.notifications else None
    api._language = settings.language or (
        detect_language(settings.save_dir.parent) if settings.save_dir else None
    )
    panel = webview.create_window(
        WINDOW_TITLE,
        url=str(WEB_DIR / "index.html"),
        js_api=api,
        width=WINDOW_SIZE[0],
        height=WINDOW_SIZE[1],
        min_size=MIN_SIZE,
        background_color=BACKGROUND,
        hidden=one_screen,
    )
    api._attach(panel=panel)
    if docker is not None:
        icon = FloatingIcon(
            ICON_TITLE,
            docker.icon_home(ICON_SIZE, load_icon_place()),
            on_click=api.toggle_overlay,
            on_quit=api.quit,
            on_moved=api._icon_moved,
        )
        api._attach(icon=icon)
    panel.events.closing += lambda: _on_closing(api)

    watcher = (
        SaveWatcher(settings.save_dir, lambda path: panel.evaluate_js(save_changed_script(path)))
        if settings.save_dir is not None
        else None
    )
    if watcher is not None:
        panel.events.closed += watcher.stop

    try:
        api._hotkey = GlobalHotkey(settings.hotkey or DEFAULT_HOTKEY, api._on_hotkey)
    except HotkeyError:
        api._hotkey = None
    if api._hotkey is not None:
        panel.events.closed += api._hotkey.stop
    api._stop_keys = settings.stop_hotkey or DEFAULT_STOP_HOTKEY

    def started() -> None:
        if api._hotkey is not None:
            api._hotkey.start()
        if watcher is not None:
            watcher.start()
        if "icon" in api._windows:
            api._windows["icon"].start(show=one_screen)
            threading.Thread(target=api._keep_icon_in_view, name="icon-view", daemon=True).start()
            threading.Thread(target=api._watch_screens, name="screens", daemon=True).start()
        threading.Thread(
            target=api._watch_autonomy, args=(api._autonomy_file,), name="autonomy", daemon=True
        ).start()
        if settings.auto_dock and docker is not None and not one_screen:
            threading.Thread(target=api._auto_dock, name="auto-dock", daemon=True).start()
        requests = request_path(context_path(settings.save_dir))
        threading.Thread(
            target=api._watch_chart_requests, args=(requests,), name="charts", daemon=True
        ).start()

    webview.start(started)


def _on_closing(api: PanelApi) -> bool:
    """``closing`` handler for the panel's close button.

    In overlay mode it only closes the overlay (the icon's menu quits the app). On two
    screens it quits: the hidden icon and the threads stop, docked windows go back.

    Returns ``False`` to cancel the close.
    """
    if api._quitting:
        return True
    if api._mode == "overlay":
        if api._overlay_open:
            api.toggle_overlay()
        return False
    api._quitting = True
    api._stop_icon.set()
    icon = api._windows.get("icon")
    if icon is not None:
        icon.destroy()
    if api._docker is not None and api._docker.docked:
        api._docker.undock()
    return True


LAYOUT_CHANGED_SCRIPT = "window.dispatchEvent(new CustomEvent('layout-changed'))"


DIARY_FIELDS = ("date", "kind", "text", "action", "done", "progress", "step", "choice")


# What the panel's buttons ask Claude Desktop (D-110).
PANEL_PROMPTS = {
    "roadmap": (
        "Draw up a roadmap for this campaign with set_roadmap: read my goals "
        "(get_player_context), the missions (get_missions), the formable nations "
        "(get_decisions) and where to expand (get_expansion_targets), then save 3 to 8 "
        "steps in order, each with why, the year to reach it by and how it is measured. "
        "It shows in the panel's Roadmap tab. Reply briefly, in {language}."
    ),
}


def _autonomy_detail(state: Autonomy | None) -> dict[str, Any] | None:
    """The autonomous mode's state as plain values for the page."""
    if state is None:
        return None
    return {
        "running": state.running,
        "goal": state.goal,
        "goal_text": state.goal_text,
        "mode": state.mode,
        "status": state.status,
        "reason": state.reason,
        "stop_requested": state.stop_requested,
        "drill": state.drill,
        # The run's diary (D-075): the latest entries, how many in all, and a summary.
        "diary": [{k: e.get(k, "") for k in ("date", "kind", "text")} for e in state.diary[-8:]],
        "entries": len(state.diary),
        "summary": _diary_summary(state),
        "updated": state.updated,
    }


def _diary_summary(state: Autonomy) -> str:
    """``3 actions prepared, 2 seen done``: the run in a few words."""
    actions = sum(1 for e in state.diary if e["kind"] == "action")
    done = sum(1 for e in state.diary if e["kind"] == "verified" and e.get("done") == "yes")
    return f"{actions} action{'s' if actions != 1 else ''} prepared, {done} seen done"


def event_script(name: str, detail: dict[str, Any]) -> str:
    """JavaScript that fires a ``CustomEvent`` with a JSON ``detail`` in the page."""
    return (
        f"window.dispatchEvent(new CustomEvent({json.dumps(name)}, "
        f"{{detail: {json.dumps(detail)}}}))"
    )


def save_changed_script(path: Path) -> str:
    """JavaScript that tells the page a new save is ready (the page then reloads)."""
    detail = json.dumps({"save": path.name})
    return f"window.dispatchEvent(new CustomEvent('save-changed', {{detail: {detail}}}))"
