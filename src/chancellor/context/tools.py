"""The query functions, exposed to the model as tools (D-009).

Every CLI command has a tool here that calls the same code and returns the same Markdown,
so what the player sees with ``chancellor war-check`` is exactly what the assistant reads.
The tool list is static and ordered, which keeps the request prefix stable for prompt
caching.

The tools live in :mod:`chancellor.context.toolbox`, one module an area (D-127); this one
puts them together and is what the rest of the program imports.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from chancellor.context.campaign import (
    Campaign,
    CountryLookupError,
)
from chancellor.context.toolbox.actions import ActionTools
from chancellor.context.toolbox.autonomy import AutonomyTools
from chancellor.context.toolbox.countries import CountryTools
from chancellor.context.toolbox.definitions import TOOL_DEFINITIONS, ToolInputError, validate
from chancellor.context.toolbox.player import PlayerTools
from chancellor.context.toolbox.wars import WarTools
from chancellor.wiki.store import wiki_path

# A line added to these tools' results while the wiki is imported, so the model thinks of
# it for the strategy around the numbers (D-036). Queries are examples, in English.
WIKI_HINTS = {
    "get_country_briefing": "'idea groups guide', the country's English name plus "
    "'strategy', 'Holy Roman Empire', 'estates'",
    "get_expansion_targets": "'vassal', 'coalition', 'aggressive expansion', "
    "'casus belli', the target's English name",
    "check_war": "'coalition', 'aggressive expansion', 'peace treaty', 'war score'",
}
# Tools used to plan, whose results end with a line on the player's context (D-040).
PLAYER_HINT_TOOLS = frozenset(
    {
        "get_country_briefing",
        "get_expansion_targets",
        "check_war",
        "get_missions",
        "get_decisions",
    }
)
# Game data the toolbox loads lazily; shared when the save changes (see with_campaign).
_GAME_DATA = ("_missions", "_decisions", "_rules", "_modifiers", "_trade_graph")


class Toolbox(CountryTools, WarTools, PlayerTools, ActionTools, AutonomyTools):
    """Runs tools against one loaded save; game data is loaded on first use."""

    @property
    def definitions(self) -> list[dict[str, Any]]:
        """Tool definitions for the Messages API (stable order for prompt caching)."""
        return TOOL_DEFINITIONS

    def with_campaign(self, campaign: Campaign) -> Toolbox:
        """A toolbox for another save that reuses the game data already loaded here."""
        other = Toolbox(campaign, self.game_dir, self.context_file, self.game_log)
        for name in _GAME_DATA:
            if name in self.__dict__:  # cached_property values live in the instance dict
                other.__dict__[name] = self.__dict__[name]
        return other

    def run(self, name: str, arguments: Any) -> str:
        """Run a tool and return its Markdown output.

        Raises:
            ToolInputError: If the arguments do not match the tool's schema.
            CountryLookupError: If a country name matches nothing or several countries.
            KeyError: If the tool does not exist.
        """
        args = validate(name, arguments)
        handler: Callable[[dict[str, Any]], str] = getattr(self, f"_{name}")
        text = handler(args)
        hint = WIKI_HINTS.get(name)
        if hint and wiki_path().is_file():
            text = (
                f"{text.rstrip()}\n\n_For the strategy behind these numbers, search_wiki has "
                f"the game wiki; for example {hint}._\n"
            )
        if name in PLAYER_HINT_TOOLS:
            text = f"{text.rstrip()}\n\n{self._player_hint()}\n"
        return text


__all__ = ["TOOL_DEFINITIONS", "CountryLookupError", "ToolInputError", "Toolbox", "validate"]
