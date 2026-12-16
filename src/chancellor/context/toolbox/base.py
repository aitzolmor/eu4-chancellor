"""What every area of the tools shares: the save, the game data and lookups over both."""

from __future__ import annotations

import math
from functools import cached_property
from pathlib import Path
from typing import Any

from chancellor.context.alerts import ReadyNow, ready_now
from chancellor.context.campaign import (
    Campaign,
    as_list,
)
from chancellor.context.casus_belli import lookup_or_save
from chancellor.context.conditions import Evaluator
from chancellor.context.coring import permanent_claims
from chancellor.context.country_effects import Source, country_effects, total
from chancellor.context.military import Quality, military_quality
from chancellor.context.power import PowerReport, power_report
from chancellor.context.toolbox.definitions import ToolInputError
from chancellor.game.ae_rules import AeRules
from chancellor.game.cb_types import CbType, cb_types
from chancellor.game.coring_rules import CoringRules
from chancellor.game.decisions import DecisionLibrary
from chancellor.game.development_rules import DevelopmentRules
from chancellor.game.estates import EstateRules, estate_rules
from chancellor.game.events import EventLibrary
from chancellor.game.ideas import IdeaGroupInfo, idea_groups
from chancellor.game.imperial_reforms import ImperialReformLibrary
from chancellor.game.localisation import Localisation
from chancellor.game.military_rules import MilitaryRules
from chancellor.game.missions import MissionLibrary
from chancellor.game.modifiers import ModifierLibrary
from chancellor.game.positions import province_positions
from chancellor.game.power_rules import PowerRules
from chancellor.game.province_map import ProvinceMap
from chancellor.game.rules import GameRules
from chancellor.game.terrain import TerrainMap
from chancellor.game.trade_nodes import TradeGraph
from chancellor.game.units import unit_kinds
from chancellor.live.casus_belli import CasusBelliLookup, load_casus_belli
from chancellor.live.figures import LiveFigures, load_figures
from chancellor.player.context import (
    SaveKey,
    context_path,
)

# Words a model may write for the player's own country instead of omitting `country`.
PLAYER_WORDS = frozenset(
    {"player", "the player", "me", "my country", "mine", "myself", "self", "root", "you", "yours"}
)


class ToolboxBase:
    """The loaded save, the game's files read on first use, and what several tools compute."""

    def __init__(
        self,
        campaign: Campaign,
        game_dir: Path | None,
        context_file: Path | None = None,
        game_log: Path | None = None,
    ) -> None:
        """Bind the tools to a campaign and, optionally, the game installation.

        Args:
            campaign: The loaded save.
            game_dir: The game installation, for the tools that read game files.
            context_file: Where the player's context is kept (:func:`context_path`);
                the app's state folder by default.
            game_log: The game's ``logs/game.log``, where the probe mod writes the casus
                belli (D-051); ``None`` leaves them out.
        """
        self.campaign = campaign
        self.game_dir = game_dir
        self.context_file = context_file or context_path(None)
        self.game_log = game_log

    def _tag(self, country: str | None) -> str:
        # Smaller models write "player" or "me" for the player instead of leaving the
        # field out (D-062); those words are no country's name.
        if not country or " ".join(country.lower().split()) in PLAYER_WORDS:
            return self.campaign.player
        return self.campaign.resolve_country(country)

    def _game_dir(self) -> Path:
        if self.game_dir is None:
            raise ToolInputError("This tool needs the game files, and EU4_GAME_DIR is not set.")
        return self.game_dir

    @cached_property
    def _missions(self) -> MissionLibrary:
        return MissionLibrary.load(self._game_dir())

    @cached_property
    def _decisions(self) -> DecisionLibrary:
        return DecisionLibrary.load(self._game_dir())

    @cached_property
    def _military_rules(self) -> MilitaryRules:
        return MilitaryRules.load(self._game_dir())

    @cached_property
    def _positions(self) -> dict[int, tuple[float, float]] | None:
        """Each province's city on the map, for marching days (D-097)."""
        return province_positions(self.game_dir) if self.game_dir is not None else None

    @cached_property
    def _terrain(self) -> TerrainMap | None:
        """Each province's terrain, for marching days and supply limits (D-097)."""
        return TerrainMap.load(self.game_dir) if self.game_dir is not None else None

    @cached_property
    def _idea_groups(self) -> dict[str, IdeaGroupInfo]:
        """The basic idea groups from the game files (D-103)."""
        return idea_groups(self._game_dir())

    @cached_property
    def _cb_types(self) -> dict[str, CbType]:
        """The casus belli types whose conditions decide them (D-101)."""
        return cb_types(self._game_dir())

    @cached_property
    def _estate_rules(self) -> EstateRules:
        """The estates' privileges from the game files (D-096)."""
        return estate_rules(self._game_dir())

    @cached_property
    def _unit_kinds(self) -> dict[str, str] | None:
        """Unit type → category, from the game files (D-071)."""
        return unit_kinds(self.game_dir) if self.game_dir is not None else None

    @cached_property
    def _province_map(self) -> ProvinceMap | None:
        """Optional: without the map files, distances are left out (D-079)."""
        return ProvinceMap.load(self.game_dir) if self.game_dir else None

    @cached_property
    def _english(self) -> Localisation | None:
        """The game's English texts: the wiki is in English (D-084)."""
        if self.game_dir is None:
            return None
        try:
            return Localisation.load(self.game_dir, "english")
        except OSError:
            return None

    @cached_property
    def _events(self) -> EventLibrary:
        return EventLibrary.load(self._game_dir())

    @cached_property
    def _rules(self) -> GameRules:
        return GameRules.load(self._game_dir())

    @cached_property
    def _modifiers(self) -> ModifierLibrary:
        return ModifierLibrary.load(self._game_dir())

    @cached_property
    def _development_rules(self) -> DevelopmentRules:
        return DevelopmentRules.load(self._game_dir())

    @cached_property
    def _ae_rules(self) -> AeRules:
        return AeRules.load(self._game_dir())

    @cached_property
    def _trade_graph(self) -> TradeGraph:
        return TradeGraph.load(self._game_dir())

    @cached_property
    def _coring_rules(self) -> CoringRules:
        return CoringRules.load(self._game_dir())

    @cached_property
    def _power_rules(self) -> PowerRules | None:
        """Optional: without the game files the briefing leaves out what points buy."""
        return PowerRules.load(self.game_dir) if self.game_dir else None

    @cached_property
    def _imperial_reforms(self) -> ImperialReformLibrary | None:
        """Optional: briefings work without the game files, just without the next reform."""
        return ImperialReformLibrary.load(self.game_dir) if self.game_dir else None

    def _save_key(self) -> SaveKey:
        campaign = self.campaign
        return SaveKey(campaign.campaign_id, campaign.player, campaign.date)

    def _today(self, live: LiveFigures | None = None) -> str:
        """The game's date: the probe mod's when it is newer than the save (D-070)."""
        live = live or load_figures(self.campaign, self.game_log)
        return live.date if live is not None else self.campaign.date

    def _power_report(self, tag: str) -> PowerReport:
        """Monarch power, with the technology cost changes of ideas, reforms... (D-105)."""
        return power_report(self.campaign, self._power_rules, tag, self._effects(tag))

    def _effects(self, tag: str, active: bool = False) -> list[Source] | None:
        """The country's modifiers by source (D-105); ``None`` without the game files.

        Args:
            tag: The country.
            active: Whether to count its active (event) modifiers too.
        """
        if self.game_dir is None:
            return None
        evaluator = Evaluator(self.campaign, self._rules, tag, self._missions)
        return country_effects(
            self.campaign,
            tag,
            self._military_rules,
            advisor_types=self._advisor_types(tag),
            modifiers=self._modifiers if active else None,
            imperial=self._imperial_reforms,
            holds=evaluator.country,
        )

    def _advisor_types(self, tag: str) -> list[str]:
        if self._power_rules is None:
            return []
        from chancellor.context.power import _advisors  # noqa: PLC0415

        people, _power = _advisors(
            self.campaign, self.campaign.country(tag) or {}, self._power_rules
        )
        return [p.kind.replace(" ", "_") for p in people]

    def _extra_efficiency(self, tag: str) -> float:
        """Administrative efficiency beyond technology's: absolutism, reforms... (D-105)."""
        effects = self._effects(tag, active=True)
        return total(effects, "administrative_efficiency")[0] if effects else 0.0

    def _province_cost_modifier(self) -> float:
        """The player's ``province_warscore_cost``: what taking land costs (D-126)."""
        effects = self._effects(self.campaign.player, active=True)
        return total(effects, "province_warscore_cost")[0] if effects else 0.0

    def _coring_options(self, tag: str) -> dict[str, Any]:
        """What coring costs also depend on (D-105): efficiency, permanent claims, ideas."""
        if self.game_dir is None:
            return {}

        def enemy_core_creation(holder: str) -> float:
            effects = self._effects(holder) if self.campaign.exists(holder) else None
            return total(effects, "enemy_core_creation")[0] if effects else 0.0

        return {
            "extra_efficiency": self._extra_efficiency(tag),
            "permanent": permanent_claims(
                self.campaign, tag, self._missions, self._rules.geography
            ),
            "enemy_core_creation": enemy_core_creation,
        }

    def _call_to_arms_inputs(self) -> dict[str, Any]:
        """Diplomatic reputation and map distances for allies' calls to arms (D-109)."""
        if self.game_dir is None:
            return {}
        reputations: dict[str, float] = {}
        distances: dict[tuple[str, str], float | None] = {}

        def reputation(tag: str) -> float | None:
            if tag not in reputations:
                effects = self._effects(tag, active=True) or []
                reputations[tag] = total(effects, "diplomatic_reputation")[0]
            return reputations[tag]

        def distance(one: str, other: str) -> float | None:
            if (one, other) not in distances:
                distances[(one, other)] = self._nearest(one, other)
            return distances[(one, other)]

        return {"reputation": reputation, "distance": distance}

    def _nearest(self, one: str, other: str) -> float | None:
        """Map pixels between two countries' nearest provinces (``None`` if unknown)."""
        positions = self._positions or {}

        def cities(tag: str) -> list[tuple[float, float]]:
            owned = as_list((self.campaign.country(tag) or {}).get("owned_provinces"))
            return [positions[p] for p in owned if isinstance(p, int) and p in positions]

        mine, theirs = cities(one), cities(other)
        if not mine or not theirs:
            return None
        return min(math.dist(a, b) for a in mine for b in theirs)

    def military_quality(self, tag: str) -> Quality | None:
        """A country's military quality (D-092), or ``None`` without the game files."""
        if self.game_dir is None:
            return None
        cache = self.__dict__.setdefault("_qualities", {})
        if tag not in cache:
            cache[tag] = military_quality(
                self.campaign,
                tag,
                self._military_rules,
                advisor_types=self._advisor_types(tag),
                modifiers=self._modifiers,
            )
        return cache[tag]

    def strengths(self, tags: list[str]) -> dict[str, float]:
        """Each country's strength per regiment (1.0 for all without the game files)."""
        found = {}
        for tag in tags:
            quality = self.military_quality(tag)
            found[tag] = quality.strength if quality is not None else 1.0
        return found

    def _casus_belli(self, targets: list[str]) -> CasusBelliLookup:
        """The probe mod's casus belli, else those the save shows against ``targets`` (D-101)."""
        probe = load_casus_belli(self.campaign, self.game_log)
        if self.game_dir is None:
            return probe

        def evaluator_for(tag: str) -> Evaluator:
            return Evaluator(self.campaign, self._rules, tag, self._missions)

        return lookup_or_save(probe, self.campaign, self._cb_types, evaluator_for, targets)

    def ready(self) -> ReadyNow | None:
        """What the player can claim on this save (D-055).

        ``None`` without the game files. Computed once per save (about 3 seconds).
        """
        if self.game_dir is None:
            return None
        if "_ready_now" not in self.__dict__:
            self.__dict__["_ready_now"] = ready_now(
                self.campaign, self._rules, self._missions, self._decisions
            )
        return self.__dict__["_ready_now"]
