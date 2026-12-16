"""Tools that prepare an action in the game and check it afterwards (D-081)."""

from __future__ import annotations

import time
from typing import Any

from chancellor.context.act import (
    RISKY_KINDS,
    ActionError,
    ActionStore,
    actions_path,
    holdings,
    render_prepared,
    render_verified,
    save_name,
    side_effects,
)
from chancellor.context.act import prepare as prepare_action
from chancellor.context.act import verify as verify_action
from chancellor.context.armies import armies_of, enemies_at_war
from chancellor.context.autonomy import (
    DRILL_NOTE,
    MAX_LOANS,
    autonomy_path,
    loans_taken,
    stop_pending,
)
from chancellor.context.autonomy import guard as autonomy_guard
from chancellor.context.autonomy import harms_of as autonomy_harms
from chancellor.context.autonomy import load as load_autonomy
from chancellor.context.autonomy import note as note_autonomy
from chancellor.context.autonomy import save as save_autonomy
from chancellor.context.campaign import (
    ProvinceLookupError,
)
from chancellor.context.coring import coring_costs
from chancellor.context.development import development_costs
from chancellor.context.guide import save_steps
from chancellor.context.ledger import read_ledger
from chancellor.context.military import side_strength
from chancellor.context.toolbox.base import ToolboxBase
from chancellor.context.toolbox.definitions import ToolInputError
from chancellor.context.war_check import check_war
from chancellor.game.buildings import building_costs
from chancellor.live.figures import load_figures

# Actions whose target is a province, given by id or name (D-081).
PROVINCE_ACTIONS = (
    "core_province",
    "build_building",
    "fabricate_claim",
    "recruit_regiment",
    "hire_mercenaries",
    "develop_province",
    "mothball_fort",
    "reactivate_fort",
)
SAVE_CLOCK_SLACK = 2.0  # seconds a file's clock may differ from this one's
# Actions whose target is a country, given by name or tag.
COUNTRY_ACTIONS = (
    "declare_war",
    "offer_alliance",
    "royal_marriage",
    "make_peace",
    "improve_relations",
    "set_rival",
    "annex_subject",
)


class ActionTools(ToolboxBase):
    """``prepare_action`` and ``verify_action``, and the facts their guard weighs."""

    def _prepare_action(self, args: dict[str, Any]) -> str:
        path = autonomy_path(self.context_file)
        running = load_autonomy(path)
        if running is not None and running.stop_requested:  # Stop comes first (D-124)
            return self._autonomy_status({})
        kind, target = str(args["kind"]), args.get("target")
        if kind in COUNTRY_ACTIONS and target:
            target = self._tag(str(target))
        try:  # provinces by name too: ids guessed by the model were wrong (D-081)
            if kind in PROVINCE_ACTIONS and target:
                target = str(self.campaign.resolve_province(str(target)))
            if kind == "move_army" and args.get("to"):
                args = {**args, "to": str(self.campaign.resolve_province(str(args["to"])))}
        except ProvinceLookupError as exc:
            raise ToolInputError(str(exc)) from exc
        extra: dict[str, Any] = {}
        if kind == "build_building":
            building = str(args.get("building") or "").strip().lower()
            costs = building_costs(self.game_dir) if self.game_dir is not None else {}
            if costs and building and building not in costs:
                raise ToolInputError(
                    f"No building '{building}' in the game files; one of: {', '.join(costs)}."
                )
            extra |= {"building": building or None, "building_cost": costs.get(building)}
        if kind in ("grant_privilege", "revoke_privilege") and target:
            privilege = self._estate_rules.privileges.get(str(target)) if self.game_dir else None
            if self.game_dir is not None and privilege is None:
                raise ToolInputError(
                    f"No privilege '{target}' in the game files (get_estates lists them)."
                )
            extra["privilege"] = privilege
            if privilege is not None and kind == "grant_privilege":
                extra["privilege_allowed"] = self._privilege_possible(self.campaign.player)(
                    privilege
                )
        if kind in ("send_merchant", "recall_merchant") and target:
            target = self._trade_node(str(target))
            extra["mode"] = args.get("mode")
        if kind == "make_peace":
            extra["terms"] = args.get("terms")
            if (args.get("terms") or "demand") == "demand" and target:
                mode = running.mode if running is not None and running.running else None
                extra["deal"] = self._peace_deal(str(target), args.get("demands") or [], mode)
        if kind == "recruit_regiment":
            extra["unit"] = args.get("unit")
        if kind == "move_army":
            extra["to"] = args.get("to")
        tag = self.campaign.player
        if self.game_dir is not None and kind in ("complete_mission", "form_nation"):
            ready = self.ready()
            extra["ready_missions"] = ready.missions if ready else None
            extra["ready_formables"] = ready.formables if ready else None
            decision = self._decisions.get(str(target)) if kind == "form_nation" else None
            extra["forms"] = decision.forms if decision else None
        if kind in ("hire_advisor", "dismiss_advisor", "develop_province", "set_maintenance"):
            extra |= {"category": args.get("category"), "level": args.get("level")}
        if self._power_rules and kind in ("hire_advisor", "dismiss_advisor"):
            extra["hired"] = self._hired_advisors()
        if self.game_dir is not None and kind == "develop_province" and target:
            costs = development_costs(
                self.campaign, self._development_rules, self._rules, self.campaign.player
            )
            extra["development_cost"] = next(
                (c.cost for c in costs if str(c.province) == str(target)), None
            )
        if self._power_rules and kind == "choose_idea_group":
            power = self._power_report(tag)
            extra["free_idea_slots"] = max(power.idea_slots - len(power.idea_groups), 0)
        if self._power_rules and kind in ("buy_technology", "buy_idea", "raise_stability"):
            power = self._power_report(tag)
            tech = power.techs.get(str(target)) if kind == "buy_technology" else None
            extra |= {
                "tech_cost": tech.cost if tech else None,
                "idea_cost": power.idea_cost if kind == "buy_idea" else None,
                "stability_cost": power.stability_cost if kind == "raise_stability" else None,
            }
        if self.game_dir is not None and kind == "core_province" and target:
            costs = coring_costs(
                self.campaign, self._coring_rules, self._rules, tag, **self._coring_options(tag)
            )
            extra["core_cost"] = next((c.cost for c in costs if str(c.province) == target), None)
        try:
            prepared = prepare_action(self.campaign, kind, target, **extra)
        except ActionError as exc:
            raise ToolInputError(str(exc)) from exc
        state = load_autonomy(path)
        verdict = None
        if state is not None and state.running:
            facts = self._action_facts(kind, target) | self._spending_facts(
                kind, prepared.action, state
            )
            if kind == "make_peace":
                facts["terms"] = args.get("terms") or "demand"
                deal = extra.get("deal")
                facts["ae"] = deal.ae_harm if deal is not None else None
            if kind == "move_army" and prepared.possible:
                facts |= self._battle_facts(prepared.action.before)
            verdict = autonomy_guard(state.mode, kind, facts)
        # A named save comes first before anything risky (D-087).
        risky = kind in RISKY_KINDS or (verdict is not None and verdict.verdict == "ask")
        if state is not None and state.running and not risky:
            harms, red = autonomy_harms(kind, facts)
            risky = bool(red) or bool(harms & {"even_war", "even_battle", "coalition", "ae_edge"})
        if risky and prepared.possible and kind != "save_game":
            name = save_name(prepared.action.title, self._today())
            prepared.action.before |= {"save_name": name, "save_asked": time.time()}
            prepared.steps = [*save_steps(self.campaign, name), *prepared.steps]
        if state is not None and stop_pending(path, state):  # pressed while this was checked
            return self._autonomy_status({})
        prepared.action.before["holdings"] = holdings(self.campaign, tag)
        if kind == "save_game":
            prepared.action.before["save_asked"] = time.time()
        recorded = None
        if prepared.possible and (verdict is None or verdict.verdict != "refuse"):
            recorded = ActionStore(actions_path(self.context_file)).add(prepared.action)
            if state is not None and state.running:
                state.actions.append(recorded.id)
        if state is not None and state.running:  # the run's diary (D-075)
            if not prepared.possible:
                outcome = "not possible on this save"
            elif verdict is not None and verdict.verdict == "refuse":
                outcome = f"refused by the {state.mode} mode"
            elif verdict is not None and verdict.verdict == "ask":
                outcome = "to ask the player (a red line)"
            else:
                outcome = "allowed"
            why = str(args.get("why") or "").strip()
            title = prepared.action.title + (f" (#{recorded.id})" if recorded else "")
            note_autonomy(
                state,
                self._today(),
                "action",
                f"{title}: {outcome}" + (f". Why: {why}" if why else ""),
                action=str(recorded.id) if recorded else "",
                allowed=kind if outcome == "allowed" else "",
            )
            save_autonomy(path, state)
        mode = state.mode if verdict is not None and state is not None else None
        text = render_prepared(self.campaign, prepared, verdict, mode)
        if state is not None and state.running and state.drill:
            text = f"{DRILL_NOTE}\n\n{text}"
        return text

    def _action_facts(self, kind: str, target: Any) -> dict[str, Any]:
        """What the autonomous mode's guard needs to know about an action (D-070)."""
        if kind != "declare_war" or not target:
            return {}
        report = check_war(
            self.campaign, str(target), self.campaign.player, **self._call_to_arms_inputs()
        )
        ours = report.totals("attackers", worst_case=False).regiments
        theirs = report.totals("defenders", worst_case=True).regiments
        odds = ours / theirs if theirs else float(ours > 0) * 99.0
        odds *= self._quality_ratio(report)  # what each regiment is worth (D-092)
        risk = report.coalition_risk.level if report.coalition_risk else None
        return {"odds": odds, "coalition": risk, "cb": self._has_casus_belli(str(target))}

    def _has_casus_belli(self, target: str) -> str:
        """``yes``, ``none`` (the mod checked) or ``unknown`` (the save may miss some)."""
        data = self._casus_belli([target]).data
        if data is None:
            return "unknown"
        if data.against(target):
            return "yes"
        return "none" if data.covers(target) and data.source != "save" else "unknown"

    def _spending_facts(self, kind: str, action: Any, state: Any) -> dict[str, Any]:
        """What an action costs the treasury, for the autonomous mode's guard (D-124)."""
        if kind == "take_loan":
            return {"loans": loans_taken(state), "max_loans": MAX_LOANS.get(state.mode)}
        tag = self.campaign.player
        ledger = read_ledger(self.campaign, tag)
        if kind == "build_building" and action.before.get("cost") is not None:
            live = load_figures(self.campaign, self.game_log)
            treasury = (live.values if live else {}).get("treasury")
            if treasury is None:
                treasury = (self.campaign.country(tag) or {}).get("treasury") or 0.0
            # Buildings allowed since this save are not in its treasury yet.
            spent = sum(
                float(a.before.get("cost") or 0.0)
                for a in ActionStore(actions_path(self.context_file)).all()
                if a.kind == kind
                and a.id in state.actions
                and a.status == "prepared"
                and a.prepared_on == self.campaign.date
            )
            left = float(treasury) - spent - float(action.before["cost"])
            return {"left": left, "expenses": ledger.recurring_expenses}
        income, expenses = ledger.recurring_income, ledger.recurring_expenses
        if income is None or expenses is None or self.campaign.wars_of(tag):
            return {}
        return {"balance": income - expenses}

    def _quality_ratio(self, report: Any) -> float:
        """Attackers' strength per regiment over the defenders' (1.0 when unknown)."""
        if self.game_dir is None:
            return 1.0
        sides = []
        for side in (report.attackers, report.defenders):
            members = [p for p in side if p.regiments]
            qualities = [self.military_quality(p.tag) for p in members]
            if not members or any(q is None for q in qualities):
                return 1.0
            sides.append(side_strength(qualities, [p.regiments for p in members]))  # type: ignore[arg-type]
        return sides[0] / sides[1] if sides[1] else 1.0

    def _battle_facts(self, before: dict[str, Any]) -> dict[str, Any]:
        """The moving army's regiments and the enemy's at its destination (D-071)."""
        tag = self.campaign.player
        ours = next((a for a in armies_of(self.campaign, tag) if a.id == before.get("army")), None)
        there = sum(
            a.size
            for foe in enemies_at_war(self.campaign, tag)
            for a in armies_of(self.campaign, foe)
            if a.location == before.get("to")
        )
        foes = [
            a.tag
            for foe in enemies_at_war(self.campaign, tag)
            for a in armies_of(self.campaign, foe)
            if a.location == before.get("to")
        ]
        strengths = self.strengths([tag, *foes])
        theirs = sum(strengths[f] for f in foes) / len(foes) if foes else 1.0
        quality = strengths[tag] / theirs if theirs else 1.0
        return {"ours": ours.size if ours else 0, "enemy_there": there, "quality": quality}

    def _hired_advisors(self) -> dict[str, str]:
        """The advisors hired now, category → name (D-090)."""
        from chancellor.context.power import _advisors  # noqa: PLC0415

        country = self.campaign.country(self.campaign.player) or {}
        people, power = _advisors(self.campaign, country, self._power_rules)
        rules = self._power_rules.advisor_categories
        hired = {}
        for person in people:
            category = rules.get(person.kind.replace(" ", "_"))
            if category and category not in hired:
                hired[category] = person.name
        return hired if hired or not power else {c: "?" for c in power}

    def _saves(self) -> dict[str, float] | None:
        """Save name (without ``.eu4``) → when it was written, if the folder is known."""
        if self.game_log is None:
            return None
        folder = self.game_log.parent.parent / "save games"
        if not folder.is_dir():
            return None
        return {p.stem: p.stat().st_mtime for p in folder.glob("*.eu4")}

    def _verify_action(self, args: dict[str, Any]) -> str:
        store = ActionStore(actions_path(self.context_file))
        actions = store.all()
        wanted = args.get("id")
        action = next((a for a in reversed(actions) if wanted is None or a.id == wanted), None)
        if action is None:
            raise ToolInputError(
                "No prepared action"
                + (f" with id {wanted}." if wanted else "; use prepare_action.")
            )
        result = verify_action(self.campaign, action)
        saved = action.before.get("save_name")
        saves = self._saves()
        asked = float(action.before.get("save_asked") or 0.0)
        if action.kind == "save_game" and saves is not None:
            found = saves.get(saved, -1.0) >= asked - SAVE_CLOCK_SLACK
            result = (found, f"«{saved}» is {'in' if found else 'not in'} the save folder")
        elif saved and saves is not None and result[0] is not None:
            made = "was made first"
            if saved not in saves:
                made = "was not found: it was skipped"
            elif saves[saved] < asked - SAVE_CLOCK_SLACK:
                made = "is an older file: it was not made for this action"
            result = (result[0], f"{result[1]}; the save «{saved}» {made}")
        if result[0] is not None:  # what the action was not meant to change (D-124)
            also = side_effects(self.campaign, action)
            if also:
                result = (
                    result[0],
                    f"{result[1]}. CHECK, also changed since it was prepared: {'; '.join(also)}",
                )
        if result[0] is not None:
            action.status = "done" if result[0] else "not_done"
            action.checked_on = self.campaign.date
            store.update(action)
            path = autonomy_path(self.context_file)
            state = load_autonomy(path)
            if state is not None and action.id in state.actions:  # the run's diary (D-075)
                word = "done" if result[0] else "not done"
                note_autonomy(
                    state,
                    self.campaign.date,
                    "verified",
                    f"{action.title} (#{action.id}): {word}, {result[1]}",
                    done="yes" if result[0] else "no",
                    action=str(action.id),
                )
                save_autonomy(path, state)
        return render_verified(self.campaign, action, result)
