"""Act: prepare one action for Claude Desktop's computer use, then check it in the save.

The third rung of the vision's ladder (Advise, Guide, Act; D-069). The clicking is done by
Claude Desktop's own computer use, at no API cost; the Chancellor does what a screenshot
cannot:

* **before**, :func:`prepare` checks the action against the save (is the mission still
  open and complete, is there power or money enough), gives the steps in the game's own
  words (:mod:`chancellor.context.guide`), marks the click that cannot be undone, and
  records what the save should show afterwards;
* **after**, :func:`verify` reads the newest save and says whether that happened.

Only actions that are one click sequence and that the save can confirm are supported.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from chancellor.context.armies import armies_of, find_army
from chancellor.context.campaign import Campaign, as_list, count_regiments, land_armies
from chancellor.context.guide import steps as guide_steps
from chancellor.context.guide import ui
from chancellor.files import write_text
from chancellor.save.parser import LazyBlock, get_all

ACTIONS_FILE = "actions.json"
KEPT = 20  # actions remembered
LOST_NAMED = 6  # lost provinces named in a check

# Kinds of recommendation (D-056) that can be carried out and checked in the save.
SUPPORTED = (
    "complete_mission",
    "form_nation",
    "buy_technology",
    "buy_idea",
    "raise_stability",
    "repay_loan",
    "core_province",
    "declare_war",
    # For playing on its own (D-070): money, buildings, diplomacy and peace.
    "take_loan",
    "build_building",
    "offer_alliance",
    "royal_marriage",
    "make_peace",
    # Armies (D-071).
    "recruit_regiment",
    "hire_mercenaries",
    "move_army",
    # Diplomacy (D-078).
    "improve_relations",
    "fabricate_claim",
    "set_rival",
    "choose_idea_group",
    "annex_subject",
    # A save to come back to (D-087).
    "save_game",
    # Economy (D-090).
    "hire_advisor",
    "dismiss_advisor",
    "set_maintenance",
    "develop_province",
    # Estates, merchants and forts (D-096).
    "grant_privilege",
    "revoke_privilege",
    "seize_land",
    "send_merchant",
    "recall_merchant",
    "mothball_fort",
    "reactivate_fort",
)
MERCHANT_MODES = ("collect", "steer")
_SCRIPTED_NAME = re.compile(r"\[Root\.Get\w*Name\]")
_SCRIPTED = re.compile(r"\[[^\]]*\]")
POWER_CATEGORIES = ("adm", "dip", "mil")
BASE_FIELDS = {"adm": "base_tax", "dip": "base_production", "mil": "base_manpower"}
MAINTENANCE = {"army": "land_maintenance", "navy": "naval_maintenance"}
LEVELS = ("min", "max")
# Actions a named save comes before, whoever acts (D-087).
RISKY_KINDS = ("declare_war", "make_peace")
_UNSAFE_IN_NAMES = str.maketrans({c: " " for c in '<>:"/\\|?*«»'})
MAX_RIVALS = 3
UNIT_CATEGORIES = ("infantry", "cavalry", "artillery")
PEACE_TERMS = ("demand", "white_peace", "concede")

RULES = (
    "Act only because the player asked for this action in this chat, and do one action.",
    "Pause the game first with the Space key (not the button) and keep it paused. Use a "
    "key wherever one exists (Space, '+' and '-' for the speed, F1): it needs no "
    "screenshot to aim. Screenshots are the expensive part: "
    "take one to find the game, chain the steps you can see in one batch of actions "
    "without screenshots between them, and take the next one only before the click to "
    "confirm (or when a step's result is uncertain). Do not take one to check the result: "
    "verify_action reads it from the next save.",
    "Stay inside the Europa Universalis IV window: never click the launcher, Steam, "
    "Windows dialogs or other programs, never open the console, never change settings.",
    "When you ask for access to applications, include the Chancellor panel (the window "
    "titled Chancellor) with Europa Universalis IV, so it stays on screen: the player "
    "follows what you do there.",
    "To bring the game forward, click inside its window or its button on the taskbar. "
    "Never use open_application (or any launch command) for Europa Universalis IV: it "
    "starts a second copy of the game instead of switching to the running one. If the "
    "game's window cannot be seen, ask the player to bring it forward.",
    "Before the step marked CONFIRM, stop and ask the player in the chat; click it only "
    "after they say yes.",
    "If the screen differs from the step (another window, a different button, a "
    "warning), stop and describe what you see instead of improvising.",
    "When done, ask the player to save the game (or wait for the autosave), then call "
    "verify_action.",
    "If clicks have no effect in the game, EU4 is probably running as administrator: "
    "Windows ignores clicks from programs that are not. Tell the player to start Claude "
    "Desktop as administrator too, or EU4 without it. In full-screen mode the game may "
    "also not take the focus: ask the player to switch to windowed or borderless mode.",
)


class ActionError(ValueError):
    """The action cannot be prepared (unsupported, or the save rules it out)."""


@dataclass
class Action:
    """A prepared action and what the save should show once it is done.

    Attributes:
        id: Number, unique in the file.
        kind: The recommendation kind (``buy_technology``, ...).
        target: Its target (a mission key, ``adm``, a province id, a tag...).
        title: The action in one line.
        tag: The country acting.
        prepared_on: The save date it was prepared against.
        before: The values the check compares with.
        status: ``prepared``, ``done`` or ``not_done``.
        checked_on: The save date of the last check, if any.
    """

    id: int
    kind: str
    target: str | None
    title: str
    tag: str
    prepared_on: str
    before: dict[str, Any] = field(default_factory=dict)
    status: str = "prepared"
    checked_on: str | None = None


@dataclass
class Prepared:
    """What :func:`prepare` found: the action, the checks and the steps."""

    action: Action
    checks: list[tuple[bool, str]]
    steps: list[str]

    @property
    def possible(self) -> bool:
        """Whether every check passed (only then is the action recorded)."""
        return all(ok for ok, _ in self.checks)


def actions_path(context_file: Path) -> Path:
    """Where prepared actions are kept: beside the player's context file."""
    return context_file.parent / ACTIONS_FILE


class ActionStore:
    """The prepared actions, newest last, in a small JSON file."""

    def __init__(self, path: Path) -> None:
        """Bind the store to its file (created on the first write)."""
        self.path = path

    def all(self) -> list[Action]:
        """Every remembered action (an unreadable file counts as empty)."""
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [Action(**item) for item in raw if isinstance(item, dict)]

    def add(self, action: Action) -> Action:
        """Remember a new action, giving it the next id."""
        actions = self.all()
        action.id = max((a.id for a in actions), default=0) + 1
        self._write([*actions, action][-KEPT:])
        return action

    def update(self, action: Action) -> None:
        """Store a changed action."""
        self._write([action if a.id == action.id else a for a in self.all()])

    def _write(self, actions: list[Action]) -> None:
        write_text(self.path, json.dumps([asdict(a) for a in actions], indent=1))


def prepare(
    campaign: Campaign,
    kind: str,
    target: str | None,
    *,
    ready_missions: list[str] | None = None,
    ready_formables: list[str] | None = None,
    forms: str | None = None,
    tech_cost: int | None = None,
    idea_cost: int | None = None,
    stability_cost: int | None = None,
    core_cost: int | None = None,
    building: str | None = None,
    building_cost: float | None = None,
    terms: str | None = None,
    unit: str | None = None,
    to: str | None = None,
    free_idea_slots: int | None = None,
    category: str | None = None,
    level: str | None = None,
    hired: dict[str, str] | None = None,
    development_cost: int | None = None,
    deal: Any = None,
    privilege: Any = None,
    mode: str | None = None,
    privilege_allowed: bool | None = None,
) -> Prepared:
    """Check an action against the save and work out how to confirm it later.

    Args:
        campaign: The loaded save; the player acts.
        kind: One of :data:`SUPPORTED`.
        target: The recommendation's target.
        ready_missions: Missions whose requirements are all met (for ``complete_mission``).
        ready_formables: Formable decisions whose requirements are met (``form_nation``).
        forms: The tag the formable decision creates.
        tech_cost: Cost of the next technology of ``target``'s category.
        idea_cost: Cost of the next idea.
        stability_cost: Cost of one point of stability.
        core_cost: Cost of coring the target province.
        building: For ``build_building``: the building's key (``marketplace``...).
        building_cost: Its base cost in ducats, from the game files.
        terms: For ``make_peace``: ``demand``, ``white_peace`` or ``concede``.
        unit: For ``recruit_regiment``: ``infantry``, ``cavalry`` or ``artillery``.
        to: For ``move_army``: the destination province id.
        free_idea_slots: For ``choose_idea_group``: idea group slots still empty.
        category: ``adm``, ``dip`` or ``mil``: the advisor to hire or dismiss, or the
            development to add (D-090).
        level: For ``set_maintenance``: ``min`` or ``max``.
        hired: The advisors hired now, category → name (the power report's).
        development_cost: For ``develop_province``: the cost of one point there.
        deal: For ``make_peace`` with demands: the :class:`~chancellor.context.peace.Deal`
            to make (D-093); without it the player chooses on the peace screen.
        privilege: For ``grant_privilege`` and ``revoke_privilege``: the privilege from
            the game files (:class:`~chancellor.game.estates.Privilege`), for its estate.
        mode: For ``send_merchant``: ``collect`` or ``steer``.
        privilege_allowed: For ``grant_privilege``: whether its conditions hold (D-098),
            ``None`` when they could not be checked.

    Raises:
        ActionError: If the kind is not supported or a required target is missing.
    """
    if kind not in SUPPORTED:
        raise ActionError(
            f"{kind!r} cannot be carried out automatically; supported: {', '.join(SUPPORTED)}. "
            "Give the player the steps from get_recommendations instead."
        )
    tag = campaign.player
    country = campaign.country(tag) or {}
    powers = [int(p) for p in as_list(country.get("powers")) if isinstance(p, int | float)]
    adm = powers[0] if len(powers) == 3 else None
    checks: list[tuple[bool, str]] = []
    before: dict[str, Any] = {}

    def need(value: Any, name: str) -> str:
        if value is None:
            raise ActionError(f"{kind} needs a target: {name}.")
        return str(value)

    if kind == "complete_mission":
        mission = need(target, "the mission key")
        done = mission in as_list(country.get("completed_missions"))
        checks.append((not done, "the mission is not completed yet"))
        if ready_missions is not None:
            checks.append((mission in ready_missions, "every requirement of the mission is met"))
        before["missions"] = len(as_list(country.get("completed_missions")))
        title = f"Complete the mission {mission}"
    elif kind == "form_nation":
        decision = need(target, "the decision key")
        if ready_formables is not None:
            checks.append((decision in ready_formables, "every requirement is met"))
        before["forms"] = forms
        title = f"Form {campaign.name(forms) if forms else decision}"
    elif kind == "buy_technology":
        category = need(target, "adm, dip or mil")
        if category not in ("adm", "dip", "mil"):
            raise ActionError("buy_technology takes adm, dip or mil.")
        level = int((country.get("technology") or {}).get(f"{category}_tech", 0) or 0)
        points = powers[("adm", "dip", "mil").index(category)] if len(powers) == 3 else None
        if tech_cost is not None and points is not None:
            checks.append((points >= tech_cost, f"{points} points for a cost of about {tech_cost}"))
        before["level"] = level
        title = f"Buy {ui(campaign, category)} {level + 1}"
    elif kind == "buy_idea":
        taken = _ideas(country)
        if idea_cost is not None and len(powers) == 3:
            checks.append(
                (
                    max(powers) >= idea_cost,
                    f"an idea costs {idea_cost} points of its group's category; the most "
                    f"held in one category is {max(powers)}",
                )
            )
        before["ideas"] = taken
        title = "Buy the next idea"
    elif kind == "raise_stability":
        stability = float(country.get("stability") or 0.0)
        checks.append((stability < 3, f"stability is {stability:+.0f} (the most is +3)"))
        if stability_cost is not None and adm is not None:
            checks.append((adm >= stability_cost, f"{adm} adm points for {stability_cost}"))
        before["stability"] = stability
        title = "Raise stability by one"
    elif kind == "repay_loan":
        loans = [loan for loan in get_all(country, "loan") if isinstance(loan, dict)]
        treasury = float(country.get("treasury") or 0.0)
        smallest = min((float(loan.get("amount", 0) or 0) for loan in loans), default=None)
        checks.append((bool(loans), f"{len(loans)} loans"))
        if smallest is not None:
            checks.append(
                (treasury >= smallest, f"{treasury:.0f} ducats for a {smallest:.0f} loan")
            )
        before["loans"] = len(loans)
        title = "Repay a loan"
    elif kind == "core_province":
        province = need(target, "the province id")
        data = campaign.province(province) or {}
        checks.append((data.get("owner") == tag, "the province is yours"))
        checks.append((tag not in as_list(data.get("cores")), "it is not a core yet"))
        if core_cost is not None and adm is not None:
            checks.append((adm >= core_cost, f"{adm} adm points for {core_cost}"))
        before |= {"province": int(province), "adm": adm, "cost": core_cost}
        title = f"Core {data.get('name') or campaign.loc.province(province)}"
    elif kind == "take_loan":
        loans = sum(1 for loan in get_all(country, "loan") if isinstance(loan, dict))
        modifiers = {m.get("modifier") for m in get_all(country, "modifier") if isinstance(m, dict)}
        checks.append(("bankruptcy" not in modifiers, "the country is not bankrupt"))
        before["loans"] = loans
        title = "Take a loan"
    elif kind == "build_building":
        province = need(target, "the province id")
        key = need(building, "the building key (marketplace, temple, workshop...)")
        data = campaign.province(province) or {}
        built = set((data.get("buildings") or {}).keys())
        checks.append((data.get("owner") == tag, "the province is yours"))
        checks.append((key not in built, f"it has no {key} yet"))
        building_now = isinstance(data.get("building_construction"), dict)
        checks.append((not building_now, "nothing is being built there"))
        if building_cost is not None:
            treasury = float(country.get("treasury") or 0.0)
            checks.append(
                (
                    treasury >= building_cost,
                    f"{treasury:.0f} ducats for a base cost of {building_cost:.0f} (modifiers "
                    "change it)",
                )
            )
        before |= {"province": int(province), "building": key, "cost": building_cost}
        place = data.get("name") or campaign.loc.province(province)
        title = f"Build {campaign.loc.get('building_' + key, '') or key} in {place}"
    elif kind in ("offer_alliance", "royal_marriage"):
        other = need(target, "the country tag")
        link = "alliance" if kind == "offer_alliance" else "royal_marriage"
        checks.append((campaign.exists(other), f"{campaign.name(other)} exists"))
        checks.append((not _at_war(campaign, tag, other), "you are not at war with it"))
        checks.append((not _linked(campaign, link, tag, other), f"no {link.replace('_', ' ')} yet"))
        title = (
            f"Offer an alliance to {campaign.name(other)}"
            if kind == "offer_alliance"
            else f"Propose a royal marriage to {campaign.name(other)}"
        )
    elif kind == "make_peace":
        enemy = need(target, "the enemy war leader's tag")
        chosen = terms or "demand"
        if chosen not in PEACE_TERMS:
            raise ActionError(f"make_peace terms are one of: {', '.join(PEACE_TERMS)}.")
        at_war = _at_war(campaign, tag, enemy)
        checks.append((at_war, f"you are at war with {campaign.name(enemy)}"))
        before["terms"] = chosen
        title = {
            "demand": f"Make peace with {campaign.name(enemy)}, with demands",
            "white_peace": f"Make a white peace with {campaign.name(enemy)}",
            "concede": f"Make peace with {campaign.name(enemy)}, conceding",
        }[chosen]
        if chosen == "demand" and deal is not None:
            demanded = ", ".join(p.name for p in deal.provinces)
            extra = " and war reparations" if deal.reparations else ""
            checks.append(
                (
                    bool(deal.provinces or deal.reparations),
                    "the war score covers a demand"
                    if deal.provinces or deal.reparations
                    else "the war score covers no occupied province yet: fight on, or a "
                    "white peace",
                )
            )
            if deal.provinces or deal.reparations:
                checks.append((deal.fits, f"the demands fit: {deal.describe(campaign)}"))
                what = demanded + extra if demanded else "war reparations"
                title = f"Make peace with {campaign.name(enemy)}, demanding {what}"
            before["demands"] = [p.province for p in deal.provinces]
            if deal.ae is not None:
                checks.append(
                    (True, f"aggressive expansion against you: {deal.describe_ae(campaign)}")
                )
            if deal.left_out:
                names = ", ".join(p.name for p in deal.left_out)
                checks.append((True, f"left out to keep within the mode's limits: {names}"))
            if deal.aggressive:
                before["aggressive"] = [p.province for p in deal.aggressive]
    elif kind == "recruit_regiment":
        province = need(target, "the province id")
        category = need(unit, "the unit: infantry, cavalry or artillery")
        if category not in UNIT_CATEGORIES:
            raise ActionError(f"recruit_regiment's unit is one of: {', '.join(UNIT_CATEGORIES)}.")
        data = campaign.province(province) or {}
        checks.append((data.get("owner") == tag, "the province is yours"))
        checks.append((data.get("controller", tag) == tag, "it is not occupied"))
        manpower = float(country.get("manpower") or 0.0)
        checks.append((manpower >= 1.0, f"{manpower:.1f} thousand manpower for a regiment"))
        before |= {"regiments": count_regiments(country), "province": int(province)}
        place = data.get("name") or campaign.loc.province(province)
        title = f"Recruit {category} in {place}"
    elif kind == "hire_mercenaries":
        province = str(target or country.get("capital") or "")
        data = (campaign.province(province) if province else None) or {}
        checks.append((data.get("owner") == tag, "the province to hire in is yours"))
        before |= {"regiments": count_regiments(country), "armies": len(land_armies(country))}
        place = data.get("name") or (campaign.loc.province(province) if province else "?")
        target = province or None
        title = f"Hire a mercenary company in {place}"
    elif kind == "move_army":
        army = find_army(armies_of(campaign, tag), need(target, "the army's name or id"))
        destination = need(to, "the destination province id (`to`)")
        if not destination.isdigit():
            raise ActionError("move_army's `to` is a province id (a number).")
        place = campaign.province(destination) or {}
        if army is None:
            raise ActionError(f"No army of yours called {target!r}; see get_armies.")
        target = army.name
        checks.append((bool(place), f"province {destination} exists"))
        checks.append((army.location != int(destination), "the army is not there already"))
        checks.append((not army.at_sea, "the army is on land (not carried by a fleet)"))
        before |= {
            "army": army.id,
            "name": army.name,
            "from": army.location,
            "to": int(destination),
        }
        title = f"Move {army.name} to {place.get('name') or campaign.loc.province(destination)}"
    elif kind == "improve_relations":
        other = need(target, "the country tag")
        checks.append((campaign.exists(other), f"{campaign.name(other)} exists"))
        checks.append((not _at_war(campaign, tag, other), "you are not at war with it"))
        checks.append(
            (not _directed(campaign, "improve_relation", tag, other), "no diplomat on it already")
        )
        title = f"Improve relations with {campaign.name(other)}"
    elif kind == "fabricate_claim":
        province = need(target, "the province id")
        data = campaign.province(province) or {}
        owner = data.get("owner")
        checks.append((isinstance(owner, str) and owner != tag, "the province is someone else's"))
        checks.append((tag not in as_list(data.get("claims")), "you hold no claim on it yet"))
        before["province"] = int(province)
        place = data.get("name") or campaign.loc.province(province)
        title = f"Fabricate a claim on {place}" + (
            f" ({campaign.name(owner)})" if isinstance(owner, str) else ""
        )
    elif kind == "set_rival":
        other = need(target, "the country tag")
        rivals = _rivals(country)
        checks.append((campaign.exists(other), f"{campaign.name(other)} exists"))
        checks.append((other not in rivals, "it is not your rival already"))
        checks.append((len(rivals) < MAX_RIVALS, f"{len(rivals)} of {MAX_RIVALS} rival slots used"))
        title = f"Make {campaign.name(other)} a rival"
    elif kind == "choose_idea_group":
        group = need(target, "the idea group's key (diplomatic_ideas, quality_ideas...)")
        taken = set((country.get("active_idea_groups") or {}).keys())
        checks.append((group not in taken, "the group is not taken yet"))
        if free_idea_slots is not None:
            checks.append((free_idea_slots > 0, f"{free_idea_slots} empty idea group slots"))
        title = f"Choose the idea group {campaign.loc.get(group, '') or group}"
    elif kind == "annex_subject":
        subject = need(target, "the subject's tag")
        kind_of = campaign.subject_type(tag, subject)
        checks.append((kind_of is not None, f"{campaign.name(subject)} is your subject"))
        checks.append(
            (not _directed(campaign, "annexation", tag, subject), "it is not being annexed already")
        )
        before["subject_type"] = kind_of
        verb = "Integrate" if kind_of == "personal_union" else "Annex"
        title = f"{verb} {campaign.name(subject)}"
    elif kind in ("hire_advisor", "dismiss_advisor"):
        chosen = need(category, "the category: adm, dip or mil")
        if chosen not in POWER_CATEGORIES:
            raise ActionError("The advisor's category is adm, dip or mil.")
        now = (hired or {}).get(chosen)
        if hired is not None:
            if kind == "hire_advisor":
                checks.append(
                    (now is None, f"no {chosen} advisor yet" + (f" ({now})" if now else ""))
                )
            else:
                checks.append((now is not None, f"you have a {chosen} advisor to dismiss"))
        before |= {"category": chosen, "advisors": len(as_list(country.get("advisor")))}
        title = (
            f"Hire a {chosen} advisor"
            if kind == "hire_advisor"
            else f"Dismiss the {chosen} advisor" + (f" ({now})" if now else "")
        )
        target = chosen
    elif kind == "set_maintenance":
        which = need(target, "army or navy")
        chosen = need(level, "min or max")
        if which not in MAINTENANCE or chosen not in LEVELS:
            raise ActionError("set_maintenance takes army or navy, and min or max.")
        value = float(country.get(MAINTENANCE[which]) or 1.0)
        at_war = bool(campaign.wars_of(tag))
        if chosen == "min":
            checks.append((not at_war, "at peace (low maintenance at war costs morale)"))
            checks.append((value > 0.5, f"maintenance is {value:.0%}, not at its minimum"))
        else:
            checks.append((value < 1.0, f"maintenance is {value:.0%}, not at its maximum"))
        before |= {"field": MAINTENANCE[which], "value": value, "level": chosen}
        title = f"Set {which} maintenance to its {'minimum' if chosen == 'min' else 'maximum'}"
    elif kind == "develop_province":
        province = need(target, "the province id")
        chosen = need(category, "the category: adm (tax), dip (production) or mil (manpower)")
        if chosen not in POWER_CATEGORIES:
            raise ActionError("develop_province's category is adm, dip or mil.")
        data = campaign.province(province) or {}
        checks.append((data.get("owner") == tag, "the province is yours"))
        index = POWER_CATEGORIES.index(chosen)
        points = powers[index] if len(powers) == 3 else None
        if development_cost is not None and points is not None:
            checks.append(
                (points >= development_cost, f"{points} {chosen} points for {development_cost}")
            )
        field_name = BASE_FIELDS[chosen]
        before |= {"province": int(province), "field": field_name, "value": data.get(field_name, 0)}
        place = data.get("name") or campaign.loc.province(province)
        title = f"Develop {place} ({field_name.replace('_', ' ')})"
    elif kind == "save_game":
        name = save_name(str(target) if target else "", campaign.date)
        target = name
        before["save_name"] = name
        title = f"Save the game as «{name}»"
    elif kind in ("grant_privilege", "revoke_privilege"):
        key = need(target, "the privilege's key (get_estates lists them)")
        estate_key = privilege.estate if privilege is not None else ""
        estate = _estate(country, estate_key)
        granted = _granted(estate) if estate else []
        estate_name = campaign.loc.get(estate_key, "") or estate_key
        checks.append((estate is not None, f"you have the estate {estate_name or '?'}"))
        name = privilege_name(campaign, key, estate_key)
        if kind == "grant_privilege":
            checks.append((key not in granted, f"«{name}» is not granted yet"))
            if privilege_allowed is not None:
                checks.append((privilege_allowed, "its conditions hold (the game files)"))
            title = f"Grant «{name}» to the {estate_name}"
        else:
            checks.append((key in granted, f"«{name}» is granted"))
            title = f"Revoke «{name}» from the {estate_name}"
        before |= {"estate": estate_key, "privilege": key}
        target = key
    elif kind == "seize_land":
        estates = _estates(country)
        land = sum(float(e.get("territory") or 0) for e in estates)
        checks.append((bool(estates), "you have estates"))
        checks.append((land > 0, f"the estates hold {land:.0f}% of the land"))
        before["territory"] = round(land, 3)
        title = "Seize land from the estates"
    elif kind in ("send_merchant", "recall_merchant"):
        node = need(target, "the trade node (its key or name)")
        entry = trade_entry(campaign, node, tag)
        has = bool(entry and entry.get("has_trader") is True)
        place = campaign.text(node)
        if kind == "send_merchant":
            chosen = mode or "collect"
            if chosen not in MERCHANT_MODES:
                raise ActionError(f"send_merchant's mode is one of: {', '.join(MERCHANT_MODES)}.")
            checks.append((not has, f"no merchant of yours in {place} yet"))
            before["mode"] = chosen
            verb = "collect" if chosen == "collect" else "steer trade"
            title = f"Send a merchant to {place} to {verb}"
        else:
            checks.append((has, f"a merchant of yours is in {place}"))
            title = f"Recall the merchant from {place}"
        before["node"] = node
    elif kind in ("mothball_fort", "reactivate_fort"):
        province = need(target, "the province (id or name)")
        data = campaign.province(province) or {}
        fort = next((b for b in data.get("buildings") or {} if str(b).startswith("fort_")), "")
        mothballed = "mothball_status" in data
        place = data.get("name") or campaign.loc.province(province)
        checks.append((data.get("owner") == tag, "the province is yours"))
        checks.append((bool(fort), f"{place} has a fort"))
        if kind == "mothball_fort":
            checks.append((not mothballed, "the fort is not mothballed yet"))
            checks.append(
                (not campaign.wars_of(tag), "you are at peace (a mothballed fort has no garrison)")
            )
            title = f"Mothball the fort in {place}"
        else:
            checks.append((mothballed, "the fort is mothballed"))
            title = f"Reactivate the fort in {place}"
        before["province"] = int(province)
    else:  # declare_war
        enemy = need(target, "the country tag")
        checks.append((campaign.exists(enemy), f"{campaign.name(enemy)} exists"))
        checks.append((not _at_war(campaign, tag, enemy), "you are not already at war with it"))
        truce = campaign.truce(tag, enemy)
        checks.append((truce is None, "no truce with it" if truce is None else "a truce holds"))
        title = f"Declare war on {campaign.name(enemy)}"

    action = Action(0, kind, target, title, tag, campaign.date, before)
    steps = guide_steps(
        campaign,
        kind,
        target,
        building=building,
        terms=terms,
        unit=unit,
        to=to,
        category=category,
        level=level,
        demands=[p.name for p in deal.provinces] if kind == "make_peace" and deal else None,
        reparations=bool(deal and deal.reparations) if kind == "make_peace" else False,
        mode=before.get("mode"),
        estate=before.get("estate"),
    )
    return Prepared(action, checks, steps)


def privilege_name(campaign: Campaign, key: str, estate: str = "") -> str:
    """A privilege's name in the game's language, its estate's name filled in."""
    name = campaign.loc.get(key, "") or key
    estate_name = campaign.loc.get(estate, "") if estate else ""
    name = name.replace("$ESTATE_NAME$", estate_name or "the estate")
    # Scripted names such as [Root.GetNobilityOrFallbackName]: the estate's, else dropped.
    name = _SCRIPTED_NAME.sub(estate_name or "", name)
    return " ".join(_SCRIPTED.sub("", name).split())


def trade_entry(campaign: Campaign, node: str, tag: str) -> dict[str, Any] | None:
    """``tag``'s block in a trade node of the save (``has_trader``, ``type``...)."""
    block = campaign.gamestate.get("trade", {})
    trade = block.parse() if isinstance(block, LazyBlock) else block
    for found in get_all(trade, "node") if isinstance(trade, dict) else []:
        if isinstance(found, dict) and str(found.get("definitions")) == node:
            entry = found.get(tag)
            return entry if isinstance(entry, dict) else None
    return None


def _estates(country: dict[str, Any]) -> list[dict[str, Any]]:
    return [e for e in get_all(country, "estate") if isinstance(e, dict)]


def _estate(country: dict[str, Any], key: str) -> dict[str, Any] | None:
    return next((e for e in _estates(country) if e.get("type") == key), None)


def _granted(estate: dict[str, Any]) -> list[str]:
    """The keys of an estate's granted privileges (``{ { key date } … }`` in the save)."""
    found = []
    for item in as_list(estate.get("granted_privileges")):
        if isinstance(item, list) and item:
            found.append(str(item[0]))
        elif isinstance(item, str):
            found.append(item)
    return found


def save_name(what: str, date: str) -> str:
    """A save's file name: ``chancellor before Declare war on Polonia 1541-03-02``."""
    text = " ".join(what.translate(_UNSAFE_IN_NAMES).split())
    stamp = date.replace(".", "-")
    return f"chancellor before {text} {stamp}" if text else f"chancellor {stamp}"


def holdings(campaign: Campaign, tag: str) -> dict[str, Any]:
    """What an action should not change unasked: land, subjects, allies, religion (D-124)."""
    country = campaign.country(tag) or {}
    return {
        "provinces": [p for p in as_list(country.get("owned_provinces")) if isinstance(p, int)],
        "subjects": [str(t) for t in as_list(country.get("subjects"))],
        "allies": [str(t) for t in as_list(country.get("allies"))],
        "religion": country.get("religion"),
    }


def lost_provinces(campaign: Campaign, held: dict[str, Any]) -> str:
    """The provinces held before that a country not under the player owns now, named."""
    country = campaign.country(campaign.player) or {}
    ours = {campaign.player, *(str(t) for t in as_list(country.get("subjects")))}
    lost = []
    for province in held.get("provinces") or []:
        data = campaign.province(province) or {}
        owner = data.get("owner")
        if owner not in ours:
            to = f" (now {campaign.name(str(owner))}'s)" if owner else " (no owner now)"
            lost.append(f"{data.get('name') or campaign.loc.province(province)}{to}")
    more = f" and {len(lost) - LOST_NAMED} more" if len(lost) > LOST_NAMED else ""
    return ", ".join(lost[:LOST_NAMED]) + more


def side_effects(campaign: Campaign, action: Action) -> list[str]:
    """What the country lost since the action was prepared, asked for or not (D-124).

    The save cannot tell the action's doing from anything else that happened meanwhile,
    so these are facts to look at, not a verdict.
    """
    held = action.before.get("holdings")
    if not isinstance(held, dict):
        return []
    now = holdings(campaign, campaign.player)
    found = []
    lost = lost_provinces(campaign, held)
    if lost:
        found.append(f"provinces lost: {lost}")
    annexed = action.target if action.kind == "annex_subject" else None
    subjects = [t for t in held["subjects"] if t not in now["subjects"] and t != annexed]
    if subjects:
        found.append(f"no longer subjects: {', '.join(campaign.name(t) for t in subjects)}")
    allies = [t for t in held["allies"] if t not in now["allies"]]
    if allies:
        found.append(f"no longer allies: {', '.join(campaign.name(t) for t in allies)}")
    if held.get("religion") and held["religion"] != now["religion"]:
        found.append(f"religion changed to {campaign.text(str(now['religion']))}")
    return found


def verify(campaign: Campaign, action: Action) -> tuple[bool | None, str]:
    """Whether the newest save shows the action done.

    Returns:
        ``(True, why)`` done, ``(False, why)`` not done in this save, ``(None, why)`` when
        the save is not newer than the one the action was prepared against.
    """
    if action.kind == "save_game":  # the save folder settles it, not the save (D-087)
        return None, "a save is checked in the save folder"
    if _date_key(campaign.date) <= _date_key(action.prepared_on):
        return None, (
            f"The newest save ({campaign.date}) is not later than the one the action was "
            f"prepared against ({action.prepared_on}): ask the player to save the game"
        )
    tag = campaign.player
    country = campaign.country(tag) or {}
    before = action.before
    if action.kind == "complete_mission":
        done = action.target in as_list(country.get("completed_missions"))
        return done, "the mission is completed" if done else "the mission is not completed"
    if action.kind == "form_nation":
        done = bool(before.get("forms")) and tag == before.get("forms")
        return done, f"the player's country is now {campaign.label(tag)}"
    if action.kind == "buy_technology":
        level = int((country.get("technology") or {}).get(f"{action.target}_tech", 0) or 0)
        done = level > int(before.get("level", 0))
        return done, f"{action.target} technology {before.get('level')} → {level}"
    if action.kind == "buy_idea":
        taken = _ideas(country)
        return taken > int(before.get("ideas", 0)), f"ideas taken {before.get('ideas')} → {taken}"
    if action.kind == "raise_stability":
        stability = float(country.get("stability") or 0.0)
        done = stability > float(before.get("stability", 0.0))
        return done, f"stability {before.get('stability'):+.0f} → {stability:+.0f}"
    if action.kind == "repay_loan":
        loans = sum(1 for loan in get_all(country, "loan") if isinstance(loan, dict))
        return loans < int(before.get("loans", 0)), f"loans {before.get('loans')} → {loans}"
    if action.kind == "core_province":
        data = campaign.province(int(before.get("province", 0))) or {}
        if tag in as_list(data.get("cores")):
            return True, "the province is a core"
        # Coring takes months; spent power is the sign it started.
        powers = [int(p) for p in as_list(country.get("powers")) if isinstance(p, int | float)]
        adm, cost = (powers[0] if len(powers) == 3 else None), before.get("cost")
        started = before.get("adm")
        if adm is not None and started is not None and cost and started - adm >= cost * 0.9:
            return True, f"adm power fell {started} → {adm}: coring has started"
        return False, "no core, and no adm power spent on it"
    if action.kind == "take_loan":
        loans = sum(1 for loan in get_all(country, "loan") if isinstance(loan, dict))
        return loans > int(before.get("loans", 0)), f"loans {before.get('loans')} → {loans}"
    if action.kind == "build_building":
        data = campaign.province(int(before.get("province", 0))) or {}
        if before.get("building") in (data.get("buildings") or {}):
            return True, f"the {before.get('building')} is built"
        if isinstance(data.get("building_construction"), dict):
            return True, "a building is under construction there"
        return False, "nothing built or being built there"
    if action.kind in ("offer_alliance", "royal_marriage"):
        link = "alliance" if action.kind == "offer_alliance" else "royal_marriage"
        done = _linked(campaign, link, tag, str(action.target))
        why = f"{link.replace('_', ' ')} in place" if done else "none: declined, or not sent"
        return done, why
    if action.kind in ("recruit_regiment", "hire_mercenaries"):
        regiments = count_regiments(country)
        if regiments > int(before.get("regiments", 0)):
            return True, f"regiments {before.get('regiments')} → {regiments}"
        province = campaign.province(int(before.get("province", 0) or 0)) or {}
        if action.kind == "recruit_regiment" and get_all(province, "military_construction"):
            return True, "a regiment is being recruited there"
        return False, f"regiments {before.get('regiments')} → {regiments}, none being recruited"
    if action.kind == "move_army":
        army = next((a for a in armies_of(campaign, tag) if a.id == before.get("army")), None)
        if army is None:
            return False, f"{before.get('name')} is gone (destroyed, merged or disbanded)"
        if army.location == before.get("to"):
            return True, "the army has arrived"
        if army.marching_to == before.get("to"):
            return True, "the army is marching there"
        return False, f"the army is in province {army.location}, not heading there"
    if action.kind == "improve_relations":
        done = _directed(campaign, "improve_relation", tag, str(action.target))
        return done, "a diplomat improves relations" if done else "no diplomat on it"
    if action.kind == "fabricate_claim":
        data = campaign.province(int(before.get("province", 0))) or {}
        if tag in as_list(data.get("claims")):
            return True, "the claim is fabricated"
        return False, "no claim yet (fabricating takes months; check a later save)"
    if action.kind == "set_rival":
        done = str(action.target) in _rivals(country)
        return done, "now a rival" if done else "not a rival"
    if action.kind == "choose_idea_group":
        done = str(action.target) in (country.get("active_idea_groups") or {})
        return done, "the group is taken" if done else "the group is not taken"
    if action.kind == "annex_subject":
        subject = str(action.target)
        if not campaign.exists(subject):
            return True, "the subject is annexed"
        done = _directed(campaign, "annexation", tag, subject)
        return done, "annexation under way" if done else "no annexation under way"
    if action.kind in ("hire_advisor", "dismiss_advisor"):
        count = len(as_list(country.get("advisor")))
        was = int(before.get("advisors", 0))
        done = count > was if action.kind == "hire_advisor" else count < was
        return done, f"advisors {was} → {count}"
    if action.kind == "set_maintenance":
        value = float(country.get(str(before.get("field"))) or 1.0)
        done = value <= 0.55 if before.get("level") == "min" else value >= 0.95
        return done, f"maintenance {float(before.get('value', 1.0)):.0%} → {value:.0%}"
    if action.kind == "develop_province":
        data = campaign.province(int(before.get("province", 0))) or {}
        value = float(data.get(str(before.get("field"))) or 0)
        was = float(before.get("value") or 0)
        return value > was, f"{str(before.get('field')).replace('_', ' ')} {was:g} → {value:g}"
    if action.kind in ("grant_privilege", "revoke_privilege"):
        granted = _granted(_estate(country, str(before.get("estate"))) or {})
        has = before.get("privilege") in granted
        done = has if action.kind == "grant_privilege" else not has
        return done, "the privilege is granted" if has else "the privilege is not granted"
    if action.kind == "seize_land":
        land = sum(float(e.get("territory") or 0) for e in _estates(country))
        was = float(before.get("territory") or 0)
        return land < was, f"the estates' land {was:.1f}% → {land:.1f}%"
    if action.kind in ("send_merchant", "recall_merchant"):
        entry = trade_entry(campaign, str(before.get("node")), tag) or {}
        has = entry.get("has_trader") is True
        if action.kind == "recall_merchant":
            return not has, "the merchant is gone" if not has else "the merchant is still there"
        steering = entry.get("type") == 1
        wanted = before.get("mode") == "steer"
        done = has and steering == wanted
        how = "steering" if steering else "collecting"
        return done, f"a merchant is there, {how}" if has else "no merchant there"
    if action.kind in ("mothball_fort", "reactivate_fort"):
        data = campaign.province(int(before.get("province", 0))) or {}
        mothballed = "mothball_status" in data
        done = mothballed if action.kind == "mothball_fort" else not mothballed
        return done, "the fort is mothballed" if mothballed else "the fort is active"
    if action.kind == "make_peace":
        done = not _at_war(campaign, tag, str(action.target))
        demands = [int(p) for p in before.get("demands") or []]
        if not done:
            return False, "still at war with it"
        if before.get("terms") == "white_peace":
            lost = lost_provinces(campaign, before.get("holdings") or {})
            if lost:
                return False, f"the war is over, but not by a white peace: you lost {lost}"
        if not demands:
            return True, "the war is over"
        gained = [p for p in demands if (campaign.province(p) or {}).get("owner") == tag]
        names = ", ".join(
            str((campaign.province(p) or {}).get("name") or p) for p in demands if p not in gained
        )
        missing = f" (not {names}: the deal changed on the peace screen)" if names else ""
        return (
            True,
            f"the war is over; {len(gained)} of {len(demands)} demanded provinces are "
            f"yours{missing}",
        )
    done = _at_war(campaign, tag, str(action.target))
    return done, "at war with it" if done else "not at war with it"


def render_prepared(
    campaign: Campaign, prepared: Prepared, guard: Any = None, mode: str | None = None
) -> str:
    """Markdown for ``prepare_action``: checks, numbered steps and the rules.

    Args:
        campaign: The save the action was checked against.
        prepared: What :func:`prepare` found.
        guard: While the autonomous mode runs, its :class:`~chancellor.context.autonomy.Guard`
            for this action (D-070): a refusal is shown like a failed check, a red line
            asks the player before the last step, and an allowed action needs no
            confirmation.
        mode: The autonomous mode's name, with ``guard``.
    """
    action = prepared.action
    refused = guard is not None and guard.verdict == "refuse"
    heading = (
        f"Refused by the {mode} mode"
        if refused and prepared.possible
        else f"Action #{action.id}"
        if prepared.possible
        else "Not possible now"
    )
    lines = [f"# {heading}: {action.title}", ""]
    for ok, text in prepared.checks:
        lines.append(f"- [{'x' if ok else ' '}] {text}")
    if guard is not None:
        lines += [f"- {reason}" for reason in guard.reasons]
    if refused and prepared.possible:
        lines += [
            "",
            f"**Do not carry it out**: the {mode} mode does not accept its cost. Choose "
            "another action, or ask the player whether to change the mode. Nothing was "
            "recorded to verify.",
        ]
        return "\n".join(lines) + "\n"
    if not prepared.possible:
        lines += [
            "",
            "**Do not carry it out**: the save rules it out (unchecked above). Tell the player "
            f"why; the save is from {campaign.date}, so it may have changed since. Nothing "
            "was recorded to verify.",
        ]
        return "\n".join(lines) + "\n"
    if guard is None:
        last = "CONFIRM with the player, then"
    elif guard.verdict == "ask":
        last = "ASK THE PLAYER in the chat (a red line, above) and only on their yes,"
    else:
        last = "then"  # the autonomous mode: the player gave Claude this freedom
    lines += ["", "## Steps in the game", ""]
    lines += [f"{i}. {step}" for i, step in enumerate(_with_pause(prepared.steps, last), 1)]
    lines += ["", "## Rules for acting", ""]
    rules = RULES if guard is None else [r for r in RULES if not r.startswith("Act only")]
    if guard is not None:
        rules = [r for r in rules if not r.startswith("Before the step marked CONFIRM")]
    lines += [f"- {rule}" for rule in rules]
    lines += [
        "",
        f"_Prepared against the save of {campaign.date}. After the player saves, "
        f"verify_action (id {action.id}) reads the new save and says whether it is done._",
    ]
    return "\n".join(lines) + "\n"


def render_verified(campaign: Campaign, action: Action, result: tuple[bool | None, str]) -> str:
    """Markdown for ``verify_action``."""
    done, why = result
    verdict = {True: "Done", False: "Not done", None: "Cannot tell yet"}[done]
    return (
        f"# Action #{action.id}: {action.title}\n\n"
        f"**{verdict}** (save of {campaign.date}): {why}.\n"
    )


def _with_pause(steps: list[str], last: str = "CONFIRM with the player, then") -> list[str]:
    """Pause first; the last step is the one that spends, declares or claims."""
    if not steps:
        return ["Pause the game (Space)."]
    return ["Pause the game (Space).", *steps[:-1], f"{last} {steps[-1]}"]


def _ideas(country: dict[str, Any]) -> int:
    """Ideas taken in every group, national ideas included: buying one raises the sum."""
    groups = country.get("active_idea_groups") or {}
    return sum(int(v) for v in groups.values() if isinstance(v, int))


def _at_war(campaign: Campaign, tag: str, enemy: str) -> bool:
    for war in campaign.wars_of(tag):
        sides = [as_list(war.get("attackers")), as_list(war.get("defenders"))]
        for mine, theirs in (sides, sides[::-1]):
            if tag in mine and enemy in theirs:
                return True
    return False


def _directed(campaign: Campaign, kind: str, actor: str, other: str) -> bool:
    """Whether ``actor`` (``first``) runs a diplomatic action of ``kind`` on ``other``."""
    return any(
        link.get("first") == actor and link.get("second") == other
        for link in campaign.active_links(kind)
    )


def _rivals(country: dict[str, Any]) -> list[str]:
    """The country's rivals (``rival={ country=… }``, repeated)."""
    return [
        str(r.get("country"))
        for r in get_all(country, "rival")
        if isinstance(r, dict) and r.get("country")
    ]


def _linked(campaign: Campaign, kind: str, tag: str, other: str) -> bool:
    """Whether two countries share an active diplomatic link (alliance, royal_marriage)."""
    return any(
        {link.get("first"), link.get("second")} == {tag, other}
        for link in campaign.active_links(kind)
    )


def _date_key(date: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in date.split("."))
    except ValueError:
        return (0,)
