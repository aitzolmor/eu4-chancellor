"""An event on screen: find it in the game files and say what each option does (D-072).

Claude sees an event's window (its title, maybe the option texts) but not its script.
:func:`find_events` matches the title in the player's language against every event's
localised title (placeholders such as ``[Root.GetName]`` match anything), using the
options' texts to tell apart events that share a title. :func:`render_event` then lists,
for each option, the effects in words (from :func:`chancellor.context.script.describe`),
the **hidden effects** the game's tooltip leaves out, the events it fires next, its
costs, and the red lines it crosses; while the autonomous mode runs, each option also
gets the mode's verdict, so Claude picks among the allowed ones.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from chancellor.context.autonomy import guard
from chancellor.context.campaign import Campaign
from chancellor.context.script import clean_text, describe
from chancellor.game.events import Event, EventLibrary, EventOption
from chancellor.game.modifiers import ModifierLibrary
from chancellor.save.parser import Repeated

MAX_MATCHES = 3
MIN_LITERAL = 4  # letters a title with placeholders needs before it can match
# Effects that cross a red line (D-070), by the red-line kind of the autonomous mode.
RED_EFFECTS = {
    "change_religion": "change_religion",
    "change_primary_culture": "change_culture",
    "cede_province": "cede_provinces",
    "release": "release_subject",
    "release_all_subjects": "release_subject",
    "grant_independence": "release_subject",
    "break_union": "break_union",
    "break_alliance": "break_alliance",
}
# ``add_<x>`` effects where a rise is the cost; for the rest a fall is.
_RISE_IS_COST = {"inflation", "corruption", "war_exhaustion", "unrest", "local_unrest"}
_PLACEHOLDER = re.compile(r"\[[^\]]*\]|\$[^$]*\$")
_FORMAT = re.compile(r"§.|£[^£]*£")
_NOT_WORD = re.compile(r"[^a-z0-9*]+")
_ROOT_NAME = re.compile(r"\[(?:Root|ROOT)\.GetName\]")


@dataclass
class OptionReading:
    """What one option does, read from the script.

    Attributes:
        option: The option.
        text: Its name in the player's language.
        shown: Its effects as the tooltip would show them, in words.
        hidden: Effects inside ``hidden_effect``, which the tooltip leaves out.
        fires: Ids of the events it fires.
        costs: Its costs in short words (``stability -1``, ``prestige -10``).
        harms: The autonomous mode's cost names it carries (``stability_hit``, ``loan``).
        red_lines: The red-line kinds it crosses.
    """

    option: EventOption
    text: str
    shown: list[str] = field(default_factory=list)
    hidden: list[str] = field(default_factory=list)
    fires: list[str] = field(default_factory=list)
    costs: list[str] = field(default_factory=list)
    harms: set[str] = field(default_factory=set)
    red_lines: list[str] = field(default_factory=list)


def find_events(
    campaign: Campaign,
    library: EventLibrary,
    title: str,
    options: list[str] | None = None,
    possible: Callable[[Event], bool | None] | None = None,
) -> list[Event]:
    """The events whose localised title matches the one on screen, best first.

    Args:
        campaign: The loaded save (for the localisation).
        library: Every event.
        title: The title as the window shows it, or an event id (``republics.1``).
        options: The options' texts on screen, if known, to tell events apart.
        possible: Whether the player's country can get an event (its trigger checked);
            events it cannot get are dropped while others remain.
    """
    if (event := library.get(title.strip())) is not None:
        return [event]
    wanted = _normal(title)
    exact: list[Event] = []
    patterned: list[Event] = []
    titles: dict[str, list[Event]] = {}
    for event in library.events:
        text = _normal(campaign.loc.get(event.title, ""))
        if not text:
            continue
        titles.setdefault(text, []).append(event)
        if text == wanted:
            exact.append(event)
        elif _matches(text, wanted):
            patterned.append(event)
    found = exact or patterned  # a title written out beats one with placeholders
    if not found:
        close = difflib.get_close_matches(wanted, list(titles), n=MAX_MATCHES, cutoff=0.75)
        found = [e for text in close for e in titles[text]]
    if possible is not None and len(found) > 1:
        able = [e for e in found if possible(e) is not False]
        found = able or found
    if options and len(found) > 1:
        shown = [_normal(o) for o in options]
        found.sort(key=lambda e: -_option_score(campaign, e, shown))
    return found[:MAX_MATCHES]


def read_option(
    campaign: Campaign, option: EventOption, modifiers: ModifierLibrary | None
) -> OptionReading:
    """An option's effects in words, its hidden part, and what it costs."""
    reading = OptionReading(option, _text(campaign, option.name))
    reading.shown = describe(option.effect, campaign, max_lines=12, modifiers=modifiers)
    for block in _hidden_blocks(option.effect):
        reading.hidden += describe(block, campaign, max_lines=8, modifiers=modifiers)
    for key, value in _walk(option.effect):
        fired = value.get("id") if isinstance(value, dict) else None
        if key in ("country_event", "province_event") and fired is not None:
            reading.fires.append(str(fired))
        if key in RED_EFFECTS and value is not False:
            kind = RED_EFFECTS[key]
            if kind not in reading.red_lines:
                reading.red_lines.append(kind)
        if key == "add_loan":
            reading.harms.add("loan")
        cost = _cost(key, value)
        if cost:
            reading.costs.append(cost)
            if key == "add_stability":
                reading.harms.add("stability_hit")
    return reading


def render_event(
    campaign: Campaign,
    events: list[Event],
    library: EventLibrary,
    modifiers: ModifierLibrary | None = None,
    mode: str | None = None,
    query: str = "",
    english: Any = None,
) -> str:
    """Markdown for ``get_event``: each match with its options read out.

    Args:
        campaign: The loaded save.
        events: The matches, best first.
        library: Every event (to name the events an option fires).
        modifiers: Modifier definitions, so granted modifiers list their bonuses.
        mode: The autonomous mode while it runs: each option then gets its verdict.
        query: What was searched, for the "not found" answer.
        english: The game's English texts (a ``Localisation``), for each event's English
            title: the wiki is in English, so that is what to search it for (D-084).
    """
    if not events:
        return (
            f"# No event titled «{query}»\n\nCheck the title's spelling as the window shows "
            "it, or give the options' texts. Events of mods are not indexed.\n"
        )
    lines: list[str] = []
    if len(events) > 1:
        lines += [
            f"_{len(events)} events share this title; the first fits the options best. Match "
            "the option texts on screen._",
            "",
        ]
    for event in events:
        lines += _event_lines(campaign, event, library, modifiers, mode, english)
    return "\n".join(lines).rstrip() + "\n"


def _event_lines(
    campaign: Campaign,
    event: Event,
    library: EventLibrary,
    modifiers: ModifierLibrary | None,
    mode: str | None,
    english: Any = None,
) -> list[str]:
    scope = "a province" if event.kind == "province_event" else "the country"
    lines = [
        f"# {_text(campaign, event.title)} (`{event.id}`, {event.source})",
        "",
        f"_An event for {scope}._",
    ]
    title = english.get(event.title, "") if english is not None else ""
    if title:
        name = clean_text(_FORMAT.sub("", title), campaign)
        lines.append(
            f"_In English: «{name}». The options below are only what this window does; for "
            f"the mechanic or the choice it opens, search_wiki for «{name}»._"
        )
    if event.immediate:
        lines += ["", "**Whatever you choose** (applied when it fired):"]
        lines += describe(event.immediate, campaign, max_lines=8, modifiers=modifiers)
        hidden = [ln for b in _hidden_blocks(event.immediate) for ln in describe(b, campaign, 8)]
        if hidden:
            lines += ["- hidden:", *(f"  {ln}" for ln in hidden)]
    weights = [o.ai_weight for o in event.options if o.ai_weight is not None]
    total = sum(weights) if weights else 0.0
    for index, option in enumerate(event.options):
        reading = read_option(campaign, option, modifiers)
        letter = chr(ord("A") + index)
        lines += ["", f"## Option {letter}: «{reading.text}»", ""]
        if option.trigger:
            only = describe(option.trigger, campaign, max_lines=4)
            lines.append("- offered only if: " + "; ".join(ln.lstrip("- ") for ln in only))
        lines += reading.shown or ["- no visible effect"]
        if reading.hidden:
            lines += ["- **hidden effects (not in the tooltip):**"]
            lines += [f"  {ln}" for ln in reading.hidden]
        for event_id in reading.fires:
            follow = library.get(event_id)
            name = _text(campaign, follow.title) if follow else "a hidden event"
            lines.append(f"- then fires `{event_id}` ({name})")
        if reading.costs:
            lines.append("- costs: " + ", ".join(reading.costs))
        if option.ai_weight is not None and total > 0:
            lines.append(f"- the AI picks it with base weight {option.ai_weight:g} of {total:g}")
        if mode is not None:
            facts = {"harms": sorted(reading.harms), "red": reading.red_lines}
            verdict = guard(mode, "event_option", facts)
            label = {"allow": "allowed", "refuse": "refused", "ask": "ASK THE PLAYER"}
            why = f" ({'; '.join(verdict.reasons)})" if verdict.reasons else ""
            lines.append(f"- **{mode} mode: {label[verdict.verdict]}**{why}")
    if event.after:
        lines += ["", "**After the option:**"]
        lines += describe(event.after, campaign, max_lines=6, modifiers=modifiers)
    if mode is not None:
        lines += [
            "",
            "_Choose an allowed option that serves the goal; if every option is refused or "
            "asks, ask the player in the chat before clicking._",
        ]
    lines.append("")
    return lines


def _text(campaign: Campaign, key: str) -> str:
    text = campaign.loc.get(key, "") or key
    if campaign.player:  # a country event's ROOT is the player's country
        text = _ROOT_NAME.sub(campaign.name(campaign.player), text)
    return clean_text(_FORMAT.sub("", text), campaign)


def _normal(text: str) -> str:
    """Lower case, no accents, placeholders as ``*``, words separated by one space."""
    text = _PLACEHOLDER.sub("*", _FORMAT.sub("", text))
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return _NOT_WORD.sub(" ", text).strip()


def _matches(pattern: str, wanted: str) -> bool:
    """Whether a localised title (``*`` for a placeholder) matches the screen's title."""
    if "*" not in pattern:
        return pattern == wanted
    if len(pattern.replace("*", "").replace(" ", "")) < MIN_LITERAL:
        return False  # a title of placeholders only would match anything
    parts = [re.escape(p.strip()) for p in pattern.split("*")]
    return re.fullmatch(r"\s*.*?\s*".join(parts), wanted) is not None


def _option_score(campaign: Campaign, event: Event, shown: list[str]) -> float:
    names = [_normal(campaign.loc.get(o.name, "")) for o in event.options]
    score = 0.0
    for text in shown:
        best = max((difflib.SequenceMatcher(None, text, n).ratio() for n in names), default=0)
        score += best
    return score - abs(len(names) - len(shown)) * 0.5


def _walk(script: Any) -> list[tuple[str, Any]]:
    """Every ``(key, value)`` in a script, nested blocks and hidden effects included."""
    found: list[tuple[str, Any]] = []
    if isinstance(script, dict):
        for key, value in script.items():
            for item in value if isinstance(value, Repeated) else [value]:
                found.append((key, item))
                if key not in ("limit", "trigger", "ai_chance") and isinstance(item, dict | list):
                    found += _walk(item)
    elif isinstance(script, list):
        for item in script:
            found += _walk(item)
    return found


def _hidden_blocks(script: Any) -> list[dict[str, Any]]:
    return [v for k, v in _walk(script) if k == "hidden_effect" and isinstance(v, dict)]


def _cost(key: str, value: Any) -> str | None:
    """``stability -1`` for an ``add_*`` effect that costs, otherwise ``None``."""
    if not key.startswith("add_") or isinstance(value, bool) or not isinstance(value, int | float):
        return None
    what = key[4:]
    worse = value > 0 if what in _RISE_IS_COST else value < 0
    return f"{what.replace('_', ' ')} {value:+g}" if worse else None
