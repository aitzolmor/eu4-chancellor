"""Which idea group to take next, from the groups' modifiers and the country's needs (D-103).

Each modifier of a basic idea group (``game.ideas``) belongs to a theme: the army,
expansion, administration, economy, trade, diplomacy, the navy, colonisation or religion.
What the save shows of the country weighs the themes: at war, the army; near a
coalition or overextended, expansion and administration; in deficit or debt, the economy;
with subjects to annex, diplomacy; low religious unity, religion. A group's fit is the
sum over its modifiers of their theme's weight, so a group that does several needed
things ranks above one that does one. Groups whose trigger fails are left out; the
player's goals and the wiki's advice (search_wiki) are for the model to weigh on top.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from chancellor.context.campaign import Campaign, as_list
from chancellor.context.script import clean_text
from chancellor.save.parser import get_all

THEMES: dict[str, set[str]] = {
    "army": {
        "discipline", "land_morale", "infantry_power", "cavalry_power", "artillery_power",
        "global_manpower_modifier", "manpower_recovery_speed", "land_forcelimit_modifier",
        "siege_ability", "leader_siege", "leader_land_fire", "leader_land_shock",
        "leader_land_manuever", "army_tradition", "army_tradition_decay",
        "army_tradition_from_battle", "global_regiment_cost", "land_maintenance_modifier",
        "reinforce_speed", "morale_damage_received", "fire_damage_received", "mercenary_cost",
        "global_regiment_recruit_speed", "recover_army_morale_speed", "land_attrition",
        "hostile_attrition", "max_hostile_attrition", "general_cost", "leader_cost",
        "regiment_manpower_usage", "cav_to_inf_ratio", "cavalry_cost",
        "global_supply_limit_modifier", "reinforce_cost_modifier", "defensiveness",
        "garrison_size", "fort_maintenance_modifier", "war_exhaustion",
        "war_exhaustion_cost", "special_unit_cost_modifier", "prestige_from_land",
    },
    "expansion": {
        "ae_impact", "core_creation", "province_warscore_cost", "unjustified_demands",
        "fabricate_claims_cost", "culture_conversion_cost", "num_accepted_cultures",
        "can_claim_states", "years_of_nationalism", "promote_culture_cost", "global_unrest",
        "cb_on_religious_enemies", "cb_on_primitives", "power_projection_from_insults",
    },
    "administration": {
        "governing_capacity_modifier", "adm_tech_cost_modifier", "stability_cost_modifier",
        "global_autonomy", "min_autonomy_in_territories", "technology_cost", "idea_cost",
        "development_cost", "yearly_absolutism", "monthly_reform_progress",
        "monthly_reform_progress_modifier", "advisor_cost", "adm_advisor_cost",
        "advisor_pool", "free_policy", "yearly_corruption", "reduced_stab_impacts",
        "global_institution_spread", "innovativeness_gain", "embracement_cost",
        "all_estate_loyalty_equilibrium", "legitimacy", "prestige", "prestige_decay",
    },
    "economy": {
        "global_tax_modifier", "production_efficiency", "interest", "inflation_reduction",
        "global_trade_goods_size_modifier", "global_tariffs", "vassal_income",
        "gold_depletion_chance_modifier", "build_cost",
    },
    "trade": {
        "trade_efficiency", "global_trade_power", "merchants", "trade_steering",
        "placed_merchant_power", "global_prov_trade_power_modifier", "trade_range_modifier",
        "caravan_power", "mercantilism_cost", "ship_power_propagation",
        "privateer_efficiency",
    },
    "diplomacy": {
        "diplomats", "diplomatic_reputation", "improve_relation_modifier",
        "diplomatic_upkeep", "envoy_travel_time", "dip_tech_cost_modifier", "dip_advisor_cost",
        "reduced_liberty_desire", "vassal_forcelimit_bonus", "accept_vassalization_reasons",
        "can_transfer_vassal_wargoal", "liberty_desire_from_subject_development",
        "diplomatic_annexation_cost", "monthly_favor_modifier",
    },
    "espionage": {
        "spy_offence", "global_spy_defence", "rebel_support_efficiency",
        "spy_action_cost_modifier", "capture_ship_chance",
    },
    "colonisation": {
        "colonists", "global_colonial_growth", "colonist_placement_chance", "range",
        "may_explore", "treasure_fleet_income", "trade_company_governing_cost",
        "trade_company_investment_cost", "reduced_liberty_desire_on_other_continent",
    },
    "religion": {
        "missionaries", "global_missionary_strength", "religious_unity", "tolerance_own",
        "tolerance_heretic", "tolerance_heathen", "papal_influence", "devotion",
        "church_power_modifier", "missionary_maintenance_cost", "enforce_religion_cost",
        "global_heretic_missionary_strength", "monthly_fervor_increase",
    },
}  # fmt: skip
_NAVAL = ("naval", "ship", "sailor", "navy", "admiral", "blockade", "sea_", "marine", "galley")
BASE_WEIGHT = {"army": 1.0, "expansion": 1.0, "administration": 1.0, "economy": 1.0,
               "diplomacy": 1.0, "trade": 0.5, "navy": 0.3, "colonisation": 0.3,
               "religion": 0.3, "espionage": 0.2}  # fmt: skip
NEAR_COALITION = 35.0
_NATIONAL = re.compile(r"^[A-Z][A-Z0-9]{2}_ideas$")  # a country's own ideas, not a group
SHOWN = 6


def theme(modifier: str) -> str | None:
    """The theme a modifier serves, or ``None`` (estates' loyalty, government mechanics)."""
    for name, keys in THEMES.items():
        if modifier in keys:
            return name
    return "navy" if any(word in modifier for word in _NAVAL) else None


@dataclass
class Needs:
    """The themes' weights for one country, with the facts behind each raise."""

    weights: dict[str, float] = field(default_factory=lambda: dict(BASE_WEIGHT))
    reasons: dict[str, list[str]] = field(default_factory=dict)

    def add(self, name: str, weight: float, why: str) -> None:
        """Raise a theme's weight for a reason."""
        self.weights[name] = self.weights.get(name, 0.0) + weight
        self.reasons.setdefault(name, []).append(why)


def needs_of(campaign: Campaign, tag: str) -> Needs:
    """What the save shows the country needs, as theme weights."""
    country = campaign.country(tag) or {}
    found = Needs()
    wars = campaign.wars_of(tag)
    if wars:
        found.add("army", 1.0, f"at war ({len(wars)})")
    grievances = campaign.aggressive_expansion_towards(tag)
    near = [g for g in grievances if g.value >= NEAR_COALITION]
    if near:
        found.add("expansion", 1.0, f"{len(near)} countries at {NEAR_COALITION:.0f}+ AE")
    overextension = float(country.get("overextension_percentage") or 0)
    if overextension > 0:
        found.add("administration", 1.0, f"overextension {overextension:.0%}")
        found.add("expansion", 0.5, f"overextension {overextension:.0%}")
    loans = [loan for loan in get_all(country, "loan") if isinstance(loan, dict)]
    if loans:
        found.add("economy", 1.0, f"{len(loans)} loans")
    subjects = as_list(country.get("subjects"))
    if len(subjects) >= 2:
        found.add("diplomacy", 1.0, f"{len(subjects)} subjects")
    unity = country.get("religious_unity")
    if isinstance(unity, int | float) and unity < 0.9:
        found.add("religion", 1.0, f"religious unity {unity:.0%}")
    return found


@dataclass
class GroupFit:
    """An idea group and how well it fits now."""

    key: str
    name: str
    category: str
    score: float
    themes: dict[str, int]  # theme → modifiers of it
    top: list[tuple[str, float]]  # the group's modifiers, most needed first
    allowed: bool | None  # its trigger: None when it could not be checked


def rank_groups(
    campaign: Campaign,
    tag: str,
    groups: dict[str, Any],
    allowed: Callable[[Any], bool | None] | None = None,
    needs: Needs | None = None,
) -> list[GroupFit]:
    """The groups the country has not taken, best fit first (those ruled out left out)."""
    needs = needs or needs_of(campaign, tag)
    taken = set((campaign.country(tag) or {}).get("active_idea_groups") or {})
    found = []
    for key, group in groups.items():
        if key in taken:
            continue
        holds = allowed(group) if allowed is not None else None
        if holds is False:
            continue
        effects = group.effects()
        counts: dict[str, int] = {}
        for modifier in effects:
            name = theme(modifier)
            if name:
                counts[name] = counts.get(name, 0) + 1
        score = sum(needs.weights.get(name, 0.0) * n for name, n in counts.items())
        top = sorted(
            effects.items(),
            key=lambda kv: -needs.weights.get(theme(kv[0]) or "", 0.0),
        )
        found.append(
            GroupFit(
                key,
                campaign.loc.get(key, "") or key,
                group.category,
                round(score, 1),
                counts,
                top,
                holds,
            )  # fmt: skip
        )
    return sorted(found, key=lambda g: -g.score)


def render_ideas(
    campaign: Campaign,
    tag: str,
    ranked: list[GroupFit],
    needs: Needs,
    slots: tuple[int, int] | None = None,
    points: dict[str, int] | None = None,
) -> str:
    """Markdown for ``get_idea_groups``."""
    country = campaign.country(tag) or {}
    lines = [f"# Idea groups: {campaign.label(tag)}, {campaign.date}", ""]
    chosen = [
        f"{campaign.loc.get(k, '') or k} {v}/7"
        for k, v in (country.get("active_idea_groups") or {}).items()
        if not _NATIONAL.match(str(k))
    ]
    if slots is not None:
        used, total = slots
        lines.append(f"- Slots: {used} of {total} chosen")
    if chosen:
        lines.append("- Taken: " + ", ".join(chosen))
    if points:
        lines.append("- Power now: " + ", ".join(f"{k.upper()} {v}" for k, v in points.items()))
    weighed = [f"{n} ({', '.join(r)})" for n, r in needs.reasons.items()]
    lines.append("- Weighed up by: " + ("; ".join(weighed) if weighed else "nothing pressing"))
    lines += ["", "## Best fits now", ""]
    for number, fit in enumerate(ranked[:SHOWN], 1):
        themes = ", ".join(f"{n} {c}" for n, c in sorted(fit.themes.items(), key=lambda x: -x[1]))
        mark = " [?]" if fit.allowed is None else ""
        lines.append(
            f"{number}. **{fit.name}** (`{fit.key}`, {fit.category}){mark}: "
            f"fit {fit.score:g}; {themes}"
        )
        shown = "; ".join(_modifier(campaign, k, v) for k, v in fit.top[:5])
        lines.append(f"   - {shown}")
    others = [f.name for f in ranked[SHOWN:]]
    if others:
        lines += ["", "Also open: " + ", ".join(others) + "."]
    lines += [
        "",
        "_The fit counts the group's modifiers by theme, weighed by what the save shows "
        "(war, AE, overextension, debt, subjects, religious unity); it does not know the "
        "player's plans. Weigh it with their goals and search_wiki (e.g. 'idea groups "
        "strategy'). To take one: prepare_action choose_idea_group with its key._",
    ]
    return "\n".join(lines) + "\n"


def _modifier(campaign: Campaign, key: str, value: float) -> str:
    name = clean_text(
        campaign.loc.get(f"MODIFIER_{key.upper()}", "")
        or campaign.loc.get(key, "")
        or key.replace("_", " "),
        campaign,
    ).rstrip(".")
    if value == 1.0 and key in ("may_explore", "cb_on_religious_enemies", "cb_on_primitives",
                                "can_claim_states", "can_transfer_vassal_wargoal"):  # fmt: skip
        return name
    shown = f"{value:+.0%}" if abs(value) < 1 and value != int(value) else f"{value:+g}"
    return f"{name} {shown}"
