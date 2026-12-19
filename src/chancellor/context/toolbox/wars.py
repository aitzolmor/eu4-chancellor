"""Tools about wars, possible and current: the war check, the plan, armies and peace."""

from __future__ import annotations

from typing import Any

from chancellor.context.ae import conquest_ae, render_ae_section
from chancellor.context.armies import render_armies
from chancellor.context.autonomy import MODE_ALLOWS as AUTONOMY_ALLOWS
from chancellor.context.campaign import (
    ProvinceLookupError,
)
from chancellor.context.peace import best_deal, peace_options, render_peace
from chancellor.context.toolbox.base import ToolboxBase
from chancellor.context.toolbox.definitions import ToolInputError
from chancellor.context.war_check import check_war, render_war_check
from chancellor.context.war_plan import WarPlan, render_war_plan, war_plan
from chancellor.context.war_room import war_room
from chancellor.context.war_simulation import war_candidates, war_simulation
from chancellor.context.wars import render_wars, war_reports
from chancellor.game.units import unit_kinds
from chancellor.live.war_score import load_war_score


class WarTools(ToolboxBase):
    """Tools for a war before, during and at its peace."""

    def _check_war(self, args: dict[str, Any]) -> str:
        target = self._tag(args["target"])
        attacker = self._tag(args.get("attacker"))
        report = check_war(self.campaign, target, attacker, **self._call_to_arms_inputs())
        tags = [p.tag for p in (*report.attackers, *report.defenders)]
        qualities = (
            {t: q for t in tags if (q := self.military_quality(t)) is not None}
            if self.game_dir is not None
            else None
        )
        live = load_war_score(self.campaign, self.game_log).data
        text = render_war_check(self.campaign, report, self._casus_belli([target]), qualities, live)
        if self.game_dir is None:
            return text
        extra = self._extra_efficiency(attacker or self.campaign.player)
        section = render_ae_section(
            self.campaign, self._ae_rules, self._rules, target, attacker, extra
        )
        return f"{text}\n{section}"

    def war_simulation(self, target: str) -> dict[str, Any]:
        """The panel's war simulation (D-122): both sides of a war on ``target``."""
        report = check_war(
            self.campaign, self._tag(target), self.campaign.player, **self._call_to_arms_inputs()
        )
        tags = [p.tag for p in (*report.attackers, *report.defenders)]
        qualities = (
            {t: q for t in tags if (q := self.military_quality(t)) is not None}
            if self.game_dir is not None
            else None
        )
        return war_simulation(self.campaign, report, self._unit_kinds, qualities)

    def war_candidates(self) -> list[dict[str, Any]]:
        """Rivals and neighbours to offer in the war simulation (D-122)."""
        return war_candidates(self.campaign)

    def _get_wars(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        live = load_war_score(self.campaign, self.game_log) if tag == self.campaign.player else None
        return render_wars(
            self.campaign, war_reports(self.campaign, tag), live=live.data if live else None
        )

    def _get_armies(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        kinds = unit_kinds(self.game_dir) if self.game_dir is not None else None
        return render_armies(self.campaign, tag, kinds)

    def _get_war_plan(self, args: dict[str, Any]) -> str:
        enemy = self._tag(str(args["enemy"])) if args.get("enemy") else None
        plans = self.war_plans(enemy)
        if enemy and not plans:
            raise ToolInputError(f"You are not at war with {self.campaign.name(enemy)}.")
        return render_war_plan(self.campaign, plans)

    def war_plans(self, enemy: str | None = None) -> list[WarPlan]:
        """A plan for each of the player's wars (or the one against ``enemy``; D-077)."""
        wars = war_reports(self.campaign, self.campaign.player)
        total = len(wars)
        if enemy:
            wars = [w for w in wars if enemy in w.their_side]
        live = load_war_score(self.campaign, self.game_log).data
        cost = self._province_cost_modifier()
        return [
            war_plan(
                self.campaign,
                w,
                live=live,
                wars=total,
                kinds=self._unit_kinds,
                province_map=self._province_map,
                strengths=self.strengths([*w.our_side, *w.their_side])
                if self.game_dir is not None
                else None,
                positions=self._positions,
                terrain=self._terrain,
                cost_modifier=cost,
                qualities={
                    t: q
                    for t in (self.campaign.player, *w.their_side)
                    if (q := self.military_quality(t)) is not None
                },
                climate=self._development_rules.climate if self.game_dir is not None else None,
            )
            for w in wars
        ]

    def war_room(self) -> list[dict[str, Any]]:
        """The panel's War tab: each war's forces, score, peace and objectives (D-091)."""
        rooms = []
        for plan in self.war_plans():
            tags = [*plan.war.our_side, *plan.war.their_side]
            qualities = (
                {t: q for t in tags if (q := self.military_quality(t)) is not None}
                if self.game_dir is not None
                else None
            )
            rooms.append(war_room(self.campaign, plan, self._unit_kinds, qualities))
        return rooms

    def _get_peace_options(self, args: dict[str, Any]) -> str:
        wars = war_reports(self.campaign, self.campaign.player)
        live = load_war_score(self.campaign, self.game_log).data
        cost = self._province_cost_modifier()
        options = [
            peace_options(self.campaign, w, live=live, wars=len(wars), cost_modifier=cost)
            for w in wars
        ]
        return render_peace(self.campaign, options)

    def _peace_deal(self, enemy: str, demands: list[Any], mode: str | None = None) -> Any:
        """The demands of a peace with ``enemy``: the ones asked for, or the best (D-093).

        With the game files the deal's AE is estimated (D-099); while the autonomous mode
        runs, a deal it chose itself drops unclaimed provinces, largest first, until the
        AE is within the mode's limits.
        """
        wars = war_reports(self.campaign, self.campaign.player)
        war = next((w for w in wars if enemy in w.their_side), None)
        if war is None:
            return None
        live = load_war_score(self.campaign, self.game_log).data
        options = peace_options(
            self.campaign,
            war,
            live=live,
            wars=len(wars),
            cost_modifier=self._province_cost_modifier(),
        )
        try:
            wanted = [self.campaign.resolve_province(str(d)) for d in demands]
            deal = best_deal(options, wanted or None)
        except (ProvinceLookupError, ValueError) as exc:
            raise ToolInputError(str(exc)) from exc
        if deal is None or self.game_dir is None:
            return deal
        deal.ae = self._deal_ae(deal)
        allowed = AUTONOMY_ALLOWS.get(mode or "", frozenset()) if mode else None
        while allowed is not None and not wanted and deal.ae_harm not in (None, *allowed):
            unclaimed = [p for p in deal.provinces if not p.claimant]
            if not unclaimed:
                break
            deal = deal.without(max(unclaimed, key=lambda p: p.development))
            deal.ae = self._deal_ae(deal)
        return deal

    def _deal_ae(self, deal: Any) -> Any:
        """The AE of a deal's provinces; those a subject claims go to it and add none."""
        player = self.campaign.player
        taken = [p.province for p in deal.provinces if p.claimant in ("", player)]
        extra = self._extra_efficiency(player)
        return conquest_ae(self.campaign, self._ae_rules, self._rules, taken, None, extra)
