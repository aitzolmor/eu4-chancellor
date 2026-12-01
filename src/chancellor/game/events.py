"""Events from the game's ``events/`` folder, to answer them knowingly (D-072).

When an event pops up, the game pauses and waits for an option. The window shows the
title, the text and each option's tooltip; the tooltip leaves out ``hidden_effect``
blocks, and what an option does later (events it fires) is not shown at all. The files
say it all, so each event is indexed with:

* its id, its kind (``country_event`` or ``province_event``), title and text keys;
* ``immediate`` and ``after``: effects applied whatever the option;
* each option: its name key, its effect (the rest of the block), the ``trigger`` that
  makes it available, and the AI's base weight (``ai_chance``'s ``factor``).

Hidden events (``hidden = yes``) never show a window and are left out.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from chancellor.game.cache import cached
from chancellor.game.modifiers import _decode
from chancellor.save.parser import get_all, parse

EVENT_KINDS = ("country_event", "province_event")
_OPTION_META = {"name", "ai_chance", "trigger", "highlight", "goto", "exclusive"}


@dataclass
class EventOption:
    """One option of an event.

    Attributes:
        name: Its localisation key.
        effect: What choosing it does (the option block without its metadata).
        trigger: When it is offered (empty: always).
        ai_weight: The AI's base weight (``ai_chance = { factor = … }``), if set.
    """

    name: str
    effect: dict[str, Any] = field(default_factory=dict)
    trigger: dict[str, Any] = field(default_factory=dict)
    ai_weight: float | None = None


@dataclass
class Event:
    """One event that shows a window.

    Attributes:
        id: ``namespace.number`` (``republics.1``).
        kind: ``country_event`` or ``province_event``.
        title: The title's localisation key.
        desc: The text's localisation key (the first, if there are several).
        trigger: Who can get it (for a country event, the country's conditions).
        immediate: Effects applied when it fires, whatever the option.
        after: Effects applied after the option.
        options: Its options, in order.
        source: The file it comes from.
    """

    id: str
    kind: str
    title: str
    desc: str
    trigger: dict[str, Any] = field(default_factory=dict)
    immediate: dict[str, Any] = field(default_factory=dict)
    after: dict[str, Any] = field(default_factory=dict)
    options: list[EventOption] = field(default_factory=list)
    source: str = ""


class EventLibrary:
    """Every event of the game installation that shows a window."""

    def __init__(self, events: list[Event] | None = None) -> None:
        """Create a library from parsed events."""
        self.events = events or []
        self._by_id = {e.id: e for e in self.events}

    @classmethod
    def load(cls, game_dir: Path) -> EventLibrary:
        """Load from the game installation, reusing the on-disk cache when possible."""
        return cached("events", [game_dir / "events"], lambda: cls.parse_game(game_dir))

    @classmethod
    def parse_game(cls, game_dir: Path) -> EventLibrary:
        """Parse every file in ``<game_dir>/events`` (a broken file is skipped)."""
        events: list[Event] = []
        folder = game_dir / "events"
        for path in sorted(folder.glob("*.txt")) if folder.is_dir() else []:
            try:
                events += parse_event_file(_decode(path.read_bytes()), path.name)
            except (ValueError, IndexError, KeyError):
                continue
        return cls(events)

    def __len__(self) -> int:
        return len(self.events)

    def get(self, event_id: str) -> Event | None:
        """An event by id (``republics.1``)."""
        return self._by_id.get(event_id)


def parse_event_file(text: str, source: str = "") -> list[Event]:
    """The events of one file that show a window."""
    document = parse(text)
    events = []
    for kind in EVENT_KINDS:
        for block in get_all(document, kind):
            if isinstance(block, dict) and block.get("hidden") is not True:
                event = _event(kind, block, source)
                if event is not None:
                    events.append(event)
    return events


def _event(kind: str, block: dict[str, Any], source: str) -> Event | None:
    event_id = block.get("id")
    title = _first_text(block.get("title"))
    if event_id is None or not title:
        return None
    options = [_option(o) for o in get_all(block, "option") if isinstance(o, dict)]
    return Event(
        id=str(event_id),
        kind=kind,
        title=title,
        desc=_first_text(block.get("desc")),
        trigger=_block(block.get("trigger")),
        immediate=_block(block.get("immediate")),
        after=_block(block.get("after")),
        options=options,
        source=source,
    )


def _option(block: dict[str, Any]) -> EventOption:
    weight = None
    chance = block.get("ai_chance")
    if isinstance(chance, dict) and isinstance(chance.get("factor"), int | float):
        weight = float(chance["factor"])
    effect = {k: v for k, v in block.items() if k not in _OPTION_META}
    return EventOption(
        name=_first_text(block.get("name")),
        effect=effect,
        trigger=_block(block.get("trigger")),
        ai_weight=weight,
    )


def _first_text(value: Any) -> str:
    """A localisation key: the value itself, or the first ``text`` of ``desc = { … }``."""
    for item in value if isinstance(value, list) else [value]:
        if isinstance(item, str):
            return item
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            return item["text"]
    return ""


def _block(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
