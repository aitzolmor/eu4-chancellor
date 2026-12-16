"""Tools about countries: briefing, economy, ideas, missions, expansion, the world."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from chancellor.context.advice import (
    Goal,
    Recommendation,
    goals_from,
    recommend,
    render_recommendations,
)
from chancellor.context.alerts import ready_now
from chancellor.context.autonomy import (
    autonomy_path,
)
from chancellor.context.autonomy import load as load_autonomy
from chancellor.context.autonomy import note as note_autonomy
from chancellor.context.autonomy import save as save_autonomy
from chancellor.context.conditions import Evaluator
from chancellor.context.coring import coring_costs
from chancellor.context.decisions import check_decisions, render_decisions
from chancellor.context.estates import (
    estates_of,
    forts_of,
    interactions_of,
    render_estates,
    render_forts,
)
from chancellor.context.events import find_events, render_event
from chancellor.context.ideas import GroupFit, needs_of, rank_groups, render_ideas
from chancellor.context.ledger import read_ledger, render_budget
from chancellor.context.missions import mission_tree, render_missions
from chancellor.context.summarizer import summarize
from chancellor.context.targets import find_targets, render_targets
from chancellor.context.toolbox.base import ToolboxBase
from chancellor.context.toolbox.definitions import ToolInputError
from chancellor.context.trade import render_trade, trade_line, trade_report
from chancellor.context.wars import war_reports
from chancellor.context.world import render_world, world_overview
from chancellor.live.casus_belli import load_casus_belli
from chancellor.live.war_score import load_war_score
from chancellor.player.context import (
    PlayerContextStore,
)
from chancellor.save.parser import LazyBlock, get_all
from chancellor.wiki.store import render_hits, search

WIKI_RESULTS = 4


class CountryTools(ToolboxBase):
    """Tools that describe a country or the world, and what to do next."""

    def _get_country_briefing(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        development = (self._development_rules, self._rules) if self.game_dir else None
        text = summarize(
            self.campaign,
            tag,
            reforms=self._imperial_reforms,
            power_rules=self._power_rules,
            development=development,
            coring=self._coring_rules if self.game_dir else None,
            power_effects=self._effects(tag),
            coring_options=self._coring_options(tag),
            live_war_score=load_war_score(self.campaign, self.game_log).data
            if tag == self.campaign.player
            else None,
        )
        if self.game_dir is not None:  # a pointer to the trade tool (D-046)
            line = trade_line(trade_report(self.campaign, self._trade_graph, tag))
            if line:
                text = f"{text.rstrip()}\n\n_{line}_\n"
        return text

    def _get_world_overview(self, args: dict[str, Any]) -> str:
        return render_world(self.campaign, world_overview(self.campaign))

    def _get_budget(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        forts = forts_of(self.campaign, tag, self._province_map)
        budget = render_budget(self.campaign, read_ledger(self.campaign, tag))
        return budget.rstrip("\n") + "\n" + render_forts(self.campaign, forts)

    def _get_estates(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        if self.game_dir is None:
            return render_estates(self.campaign, tag, estates_of(self.campaign, tag))
        possible = self._privilege_possible(tag)
        evaluator = Evaluator(self.campaign, self._rules, tag, self._missions)
        effects = self._effects(tag) or []
        summed: dict[str, float] = {}
        for _source, values in effects:
            for stat, value in values.items():
                if stat.endswith("_influence_modifier"):
                    summed[stat] = summed.get(stat, 0.0) + value
        rules = self._estate_rules
        estates = estates_of(self.campaign, tag, rules, possible, evaluator.country, summed)
        interactions = interactions_of(self.campaign, tag, rules, evaluator.country)
        return render_estates(self.campaign, tag, estates, interactions=interactions)

    def _privilege_possible(self, tag: str) -> Callable[[Any], bool | None]:
        """Whether a privilege's conditions hold for ``tag`` (``None``: unknown; D-098)."""
        evaluator = Evaluator(self.campaign, self._rules, tag, self._missions)

        def possible(privilege: Any) -> bool | None:
            found = [evaluator.country(block) for block in privilege.conditions]
            return False if False in found else None if None in found else True

        return possible

    def idea_fits(self, tag: str) -> list[GroupFit]:
        """The idea groups the country can take, best fit first (D-103)."""
        evaluator = Evaluator(self.campaign, self._rules, tag, self._missions)

        def allowed(group: Any) -> bool | None:
            return evaluator.country(group.trigger) if group.trigger else True

        return rank_groups(self.campaign, tag, self._idea_groups, allowed)

    def _get_idea_groups(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        self._game_dir()  # the groups are in the game files
        ranked = self.idea_fits(tag)
        power = self._power_report(tag) if self._power_rules else None
        slots = (len(power.idea_groups), power.idea_slots) if power else None
        points = dict(power.points) if power else None
        needs = needs_of(self.campaign, tag)
        return render_ideas(self.campaign, tag, ranked, needs, slots, points)

    def _trade_node(self, query: str) -> str:
        """A trade node's key from its key or its name in the game's language."""
        wanted = query.strip().lower()
        block = self.campaign.gamestate.get("trade", {})
        trade = block.parse() if isinstance(block, LazyBlock) else block
        nodes = [
            str(n.get("definitions"))
            for n in (get_all(trade, "node") if isinstance(trade, dict) else [])
            if isinstance(n, dict)
        ]
        if not nodes:
            return query.strip()
        for node in nodes:
            if node.lower() == wanted or self.campaign.text(node).lower() == wanted:
                return node
        raise ToolInputError(f"No trade node '{query}' (get_trade names the nodes).")

    def _get_trade(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        report = trade_report(self.campaign, self._trade_graph, tag)
        return render_trade(self.campaign, report)

    def _get_missions(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        tree = mission_tree(self.campaign, self._missions, tag, self._rules)
        brief = bool(args.get("brief"))
        return render_missions(self.campaign, tree, brief=brief, modifiers=self._modifiers)

    def _get_decisions(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        checks = check_decisions(
            self.campaign,
            self._rules,
            self._decisions,
            tag,
            missions=self._missions,
            formables_only=bool(args.get("formables_only")),
        )
        return render_decisions(self.campaign, tag, checks, self._modifiers)

    def _get_event(self, args: dict[str, Any]) -> str:
        library = self._events
        title = str(args["title"])
        options = [str(o) for o in args.get("options") or []]
        possible = None
        if self.game_dir is not None:
            evaluator = Evaluator(self.campaign, self._rules, self.campaign.player)

            def possible(event: Any) -> bool | None:
                if event.kind != "country_event" or not event.trigger:
                    return None
                return evaluator.country(event.trigger)

        events = find_events(self.campaign, library, title, options, possible)
        path = autonomy_path(self.context_file)
        state = load_autonomy(path)
        mode = state.mode if state is not None and state.running else None
        if state is not None and state.running and events:  # the run's diary (D-075)
            found = events[0]
            text = f"«{self.campaign.loc.get(found.title, '') or title}» (`{found.id}`)"
            if len(events) > 1:
                text += f", or one of {len(events) - 1} more with this title"
            note_autonomy(state, self._today(), "event", text, event=found.id)
            save_autonomy(path, state)
        modifiers = self._modifiers if self.game_dir is not None else None
        return render_event(self.campaign, events, library, modifiers, mode, title, self._english)

    def _get_expansion_targets(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        report = find_targets(
            self.campaign, self._rules, self._missions, self._decisions, tag, self._province_map
        )
        owners = [t.owner for t in report.targets] if tag == self.campaign.player else []
        return render_targets(self.campaign, report, casus_belli=self._casus_belli(owners))

    def _get_recommendations(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        found, goals, missing = self.recommendations(tag)
        return render_recommendations(self.campaign, found, goals, tag, missing)

    def recommendations(self, tag: str) -> tuple[list[Recommendation], list[Goal], list[str]]:
        """What a country could do next, with the player's goals and what is unknown.

        Returns:
            The recommendations, the player's goals they were weighed with, and the data
            that was missing (said in the output).
        """
        player = tag == self.campaign.player
        goals: list[Goal] = []
        if player:
            view = PlayerContextStore(self.context_file).view(self._save_key())
            goals = goals_from(view.campaign.entries if view.campaign else [])
        missing = []
        inputs: dict[str, Any] = {}
        # The probe mod's casus belli and live war score (D-051, D-063), for the player.
        cb = load_casus_belli(self.campaign, self.game_log) if player else None
        if cb is not None and cb.data is not None:
            inputs["casus_belli"] = cb.data
        else:
            missing.append(
                (cb.reason if cb else "Casus belli are only known for the player's country").rstrip(
                    "."
                )
            )
        live = load_war_score(self.campaign, self.game_log) if player else None
        wars = war_reports(self.campaign, tag)
        if self.game_dir is None:
            missing.append("missions, nations, monarch power, coring and targets (no game files)")
        else:
            inputs |= {
                "ready": (
                    self.ready()
                    if player
                    else ready_now(self.campaign, self._rules, self._missions, self._decisions, tag)
                ),
                "tree": mission_tree(self.campaign, self._missions, tag, self._rules),
                "power": (self._power_report(tag) if self._power_rules else None),
                "coring": coring_costs(
                    self.campaign, self._coring_rules, self._rules, tag, **self._coring_options(tag)
                ),
                "ideas": self.idea_fits(tag)[:1],
                "targets": find_targets(
                    self.campaign,
                    self._rules,
                    self._missions,
                    self._decisions,
                    tag,
                    self._province_map,
                ),
            }
        found = recommend(
            self.campaign,
            tag=tag,
            ledger=read_ledger(self.campaign, tag),
            goals=goals,
            wars=wars,
            live=live.data if live else None,
            **inputs,
        )
        return found, goals, missing

    def _search_wiki(self, args: dict[str, Any]) -> str:
        query = str(args["query"])
        limit = min(max(int(args.get("max_results") or WIKI_RESULTS), 1), 8)
        try:
            return render_hits(query, search(query, limit))
        except FileNotFoundError as exc:
            return str(exc)
