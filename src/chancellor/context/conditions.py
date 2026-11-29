"""Evaluate game conditions (triggers) against a save, with three-valued logic.

EU4 conditions decide who can see a decision (``potential``), what is needed to take it
(``allow``), when a mission is complete, and so on. Re-implementing the whole trigger
language is out of scope. Instead this module evaluates the conditions that actually
matter for planning and answers ``None`` ("unknown") for everything else:

* ``True`` / ``False`` when the save and game files settle the question;
* ``None`` when the condition is not supported or the data is not in the save.

Unknowns propagate the way logic says they should (``AND`` with a ``False`` is still
``False``), so a missing province or the wrong religion is reported with certainty even
when other parts of the condition cannot be checked.

Approximations (documented so the assistant can hedge):

* ``was_tag = X`` is true only if the country *is* X now (tag history is not tracked).
* ``is_former_colonial_nation`` is false unless the tag looks like a colonial nation.
* ``had_country_flag`` counts years as 365 days.
* Game rules are assumed at their defaults (``normal_or_historical_nations = yes``,
  no random new world, no custom nations).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Any

from chancellor.context.campaign import DYNAMIC_TAG, Campaign, as_list
from chancellor.context.power import _RULER_KEYS, _history_records, _id, _person
from chancellor.game.missions import MissionLibrary
from chancellor.game.rules import GameRules
from chancellor.save.parser import Repeated, get_all

Truth = bool | None

_TAG = re.compile(r"^[A-Z][A-Z0-9]{2}$")
_UNHANDLED = object()  # a trigger a helper does not handle
_ROOT_WORDS = {"ROOT", "root"}
_THIS_WORDS = {"THIS", "this"}
_COUNTRY_NUMBERS = {
    "adm_tech": ("technology", "adm_tech"),
    "dip_tech": ("technology", "dip_tech"),
    "mil_tech": ("technology", "mil_tech"),
    "num_of_cities": ("num_of_cities",),
    "stability": ("stability",),
    "prestige": ("prestige",),
    "legitimacy": ("legitimacy",),
    "army_tradition": ("army_tradition",),
    "navy_tradition": ("navy_tradition",),
    "treasury": ("treasury",),
    "manpower": ("manpower",),
    "total_development": ("raw_development",),
    "government_rank": ("government_rank",),
    "army_professionalism": ("army_professionalism",),
    "mercantilism": ("mercantilism",),
    "religious_unity": ("religious_unity",),
    "num_of_ports": ("num_of_ports",),
    "monthly_income": ("ledger", "lastmonthincome"),
    "innovativeness": ("innovativeness",),
}
# Game rules and setup assumed at their defaults.
_DEFAULT_RULES = {
    "normal_or_historical_nations": True,
    "is_random_new_world": False,
    "is_playing_custom_nation": False,
    "end_game_tags_blocked": False,
}
_IDEAS_PER_GROUP = 7
# Advisor types (common/advisortypes, 1.37): `artist = 2` asks for an artist of skill 2+.
_ADVISOR_TYPES = frozenset(
    {
        "philosopher", "natural_scientist", "artist", "treasurer", "theologian",
        "master_of_mint", "inquisitor", "statesman", "naval_reformer", "trader",
        "spymaster", "colonial_governor", "diplomat", "navigator", "army_reformer",
        "army_organiser", "commandant", "quartermaster", "recruitmaster",
        "fortification_expert", "grand_captain",
    }
)  # fmt: skip
# Country scopes that iterate: the trigger's name -> the country field listing the tags.
_COUNTRY_SCOPES = {
    f"{mode}_{name}": field
    for mode in ("any", "all")
    for name, field in (
        ("subject_country", "subjects"),
        ("ally", "allies"),
        ("neighbor_country", "neighbours"),
        ("rival_country", "rival"),
        ("country", "country"),
    )
}
_NON_SOVEREIGN = {
    "tributary_state",
    "nahuatl_tributary",
    "trade_protectorate",
    "cultural_sphere_of_influence_subject",
}


def all_of(values: Iterable[Truth]) -> Truth:
    """Three-valued AND: false wins, then unknown, else true."""
    unknown = False
    for value in values:
        if value is False:
            return False
        if value is None:
            unknown = True
    return None if unknown else True


def any_of(values: Iterable[Truth]) -> Truth:
    """Three-valued OR: true wins, then unknown, else false."""
    unknown = False
    for value in values:
        if value is True:
            return True
        if value is None:
            unknown = True
    return None if unknown else False


def negate(value: Truth) -> Truth:
    """Three-valued NOT."""
    return None if value is None else not value


class Evaluator:
    """Evaluates conditions for one ``ROOT`` country."""

    def __init__(
        self,
        campaign: Campaign,
        rules: GameRules,
        root: str,
        missions: MissionLibrary | None = None,
    ) -> None:
        """Bind the evaluator to a save, the game rules and the ``ROOT`` country.

        Args:
            campaign: The loaded save.
            rules: Game data (cultures, religions, geography, scripted triggers).
            root: The country conditions are evaluated for.
            missions: Mission definitions, needed for ``has_mission``.
        """
        self.campaign = campaign
        self.rules = rules
        self.root = root
        self.missions = missions
        self._depth = 0
        self._advisor_cache: dict[str, tuple[list[tuple[str, Any]], bool]] = {}
        self._area_of: dict[int, str] | None = None
        self._hre_size: int | None = None

    # --- public API ---------------------------------------------------------------------

    def country(self, script: Any, tag: str | None = None) -> Truth:
        """Evaluate a country-scope block (all entries must hold)."""
        return self._block(script, lambda k, v: self._country_entry(k, v, tag or self.root))

    def province(self, script: Any, province_id: int) -> Truth:
        """Evaluate a province-scope block for one province."""
        return self._block(script, lambda k, v: self._province_entry(k, v, province_id))

    def number(self, key: str, tag: str) -> float | None:
        """A country's value for a numeric trigger, for showing it beside a threshold.

        Supports the triggers in ``_COUNTRY_NUMBERS`` and
        ``total_own_and_non_tributary_subject_development`` (the country's development
        plus its subjects', tributaries left out; D-057).
        """
        country = self.campaign.country(tag)
        if country is None:
            return None
        if key in _COUNTRY_NUMBERS:
            value = _dig(country, _COUNTRY_NUMBERS[key])
            return float(value) if isinstance(value, int | float) else None
        if key == "total_own_and_non_tributary_subject_development":
            total = float(country.get("raw_development") or 0.0)
            for subject in as_list(country.get("subjects")):
                if self.campaign.subject_type(tag, str(subject)) in _NON_SOVEREIGN:
                    continue
                total += float(
                    (self.campaign.country(str(subject)) or {}).get("raw_development") or 0.0
                )
            return total
        return None

    def explain(self, script: Any, tag: str | None = None) -> list[tuple[Truth, str, Any]]:
        """Evaluate each top-level entry of a country-scope block separately.

        Returns:
            ``(result, key, value)`` triples, in order, for showing a checklist.
        """
        if not isinstance(script, dict):
            return []
        entry = self._country_fn(tag or self.root)
        results: list[tuple[Truth, str, Any]] = []
        ifs = _items(script["if"]) if "if" in script else []
        # The parser groups repeated keys, so `else_if`/`else` belong to the last `if`.
        tail = {k: script[k] for k in ("else_if", "else") if k in script}
        for key, value in script.items():
            if key in ("else_if", "else"):
                continue
            if key == "if":
                for index, item in enumerate(ifs):
                    chain = {"if": item, **tail} if index == len(ifs) - 1 else {"if": item}
                    results.append((self._block(chain, entry), "if", chain))
                continue
            for item in _items(value):
                results.append((self._logic(key, item, entry), key, item))
        return results

    # --- blocks and logic ---------------------------------------------------------------

    def _country_fn(self, this: str) -> Callable[[str, Any], Truth]:
        return lambda k, v: self._country_entry(k, v, this)

    def _block(self, script: Any, entry: Callable[[str, Any], Truth]) -> Truth:
        if not isinstance(script, dict):
            return None if script is not None else True
        results: list[Truth] = []
        previous_if: Truth = True  # True means "an earlier branch already applied"
        for key, value in script.items():
            for item in _items(value):
                if key == "if":
                    previous_if, result = self._branch(item, entry)
                    results.append(result)
                elif key == "else_if":
                    if previous_if is False:
                        previous_if, result = self._branch(item, entry)
                        results.append(result)
                    elif previous_if is None:
                        results.append(None)
                elif key == "else":
                    if previous_if is False:
                        results.append(self._block(item, entry))
                    elif previous_if is None:
                        results.append(None)
                else:
                    results.append(self._logic(key, item, entry))
        return all_of(results)

    def _branch(self, block: Any, entry: Callable[[str, Any], Truth]) -> tuple[Truth, Truth]:
        """Evaluate an ``if``: returns (did the limit hold, result of the branch)."""
        if not isinstance(block, dict):
            return None, None
        condition = self._block(block.get("limit"), entry)
        body = {k: v for k, v in block.items() if k != "limit"}
        if condition is True:
            return True, self._block(body, entry)
        if condition is False:
            return False, True
        return None, None

    def _logic(self, key: str, value: Any, entry: Callable[[str, Any], Truth]) -> Truth:
        if key in ("and", "or", "not"):  # the game reads them in any case
            key = key.upper()
        if key == "AND":
            return self._block(value, entry)
        if key == "OR":
            return any_of(self._entries(value, entry))
        if key == "NOT":
            return negate(any_of(self._entries(value, entry)))
        if key == "custom_trigger_tooltip" and isinstance(value, dict):
            return self._block({k: v for k, v in value.items() if k != "tooltip"}, entry)
        if key == "calc_true_if" and isinstance(value, dict):
            amount = value.get("amount", 1)
            parts = [
                r
                for k, v in value.items()
                if k not in ("amount", "desc")
                for r in (self._logic(k, i, entry) for i in _items(v))
            ]
            hits = sum(1 for r in parts if r is True)
            unknown = sum(1 for r in parts if r is None)
            if hits >= amount:
                return True
            return None if hits + unknown >= amount else False
        if key in ("tooltip", "desc", "type"):
            return True
        return entry(key, value)

    def _entries(self, block: Any, entry: Callable[[str, Any], Truth]) -> list[Truth]:
        if not isinstance(block, dict):
            return [None]
        results: list[Truth] = []
        # An `if` with its `else_if`/`else` is ONE alternative: evaluated apart, an
        # `else_if` whose `if` already applied looked true and made any OR true (D-054).
        # The parser groups repeated keys, so the tail belongs to the last `if`.
        ifs = _items(block["if"]) if "if" in block else []
        tail = {k: block[k] for k in ("else_if", "else") if k in block}
        for key, value in block.items():
            if key in ("else_if", "else"):
                if not ifs:  # no `if` to attach to: cannot tell
                    results.append(None)
                continue
            if key == "if":
                for index, item in enumerate(ifs):
                    chain = {"if": item, **tail} if index == len(ifs) - 1 else {"if": item}
                    results.append(self._block(chain, entry))
                continue
            for item in _items(value):
                results.append(self._logic(key, item, entry))
        return results

    # --- country scope ------------------------------------------------------------------

    def _country_entry(self, key: str, value: Any, this: str) -> Truth:  # noqa: C901
        c = self.campaign.country(this)
        if c is None:
            return False
        if key in _DEFAULT_RULES:
            return _is(_DEFAULT_RULES[key], value)
        if key == "current_age":
            return self.campaign.gamestate.get("current_age") == value
        if key == "has_estate":
            return value in {e.get("type") for e in get_all(c, "estate") if isinstance(e, dict)}
        if key == "has_estate_privilege":
            granted = {
                str(p[0]) if isinstance(p, list) and p else str(p)
                for e in get_all(c, "estate")
                if isinstance(e, dict)
                for p in as_list(e.get("granted_privileges"))
            }
            return value in granted
        if key == "tag":
            return this == self._tag(value, this)
        if key == "was_tag":
            return this == self._tag(value, this)
        if key == "exists":
            if isinstance(value, bool):
                return _is(self.campaign.exists(this), value)
            target = self._tag(value, this)
            return self.campaign.exists(target) if target else None
        if key == "ai":
            return _is(this != self.campaign.player, value)
        if key == "has_dlc":
            return str(value) in as_list(self.campaign.meta.get("dlc_enabled"))
        if key == "map_setup":
            return False if value == "map_setup_random" else None
        if key == "is_at_war":
            return _is(bool(self.campaign.wars_of(this)), value)
        if key == "primary_culture":
            return c.get("primary_culture") == self._same(value, "primary_culture")
        if key == "accepted_culture":
            culture = self._same(value, "primary_culture")
            return culture == c.get("primary_culture") or culture in get_all(c, "accepted_culture")
        if key == "culture_group":
            group = self.rules.culture_groups.get(str(c.get("primary_culture")))
            if value in _ROOT_WORDS or _TAG.match(str(value)):
                other = self.campaign.country(self._tag(value, this) or "")
                value = self.rules.culture_groups.get(str((other or {}).get("primary_culture")))
            return None if group is None else group == value
        if key == "religion":
            return c.get("religion") == self._same(value, "religion")
        if key == "religion_group":
            group = self.rules.religion_groups.get(str(c.get("religion")))
            if value in _ROOT_WORDS or _TAG.match(str(value)):
                other = self.campaign.country(self._tag(value, this) or "")
                value = self.rules.religion_groups.get(str((other or {}).get("religion")))
            return None if group is None else group == value
        if key == "technology_group":
            return c.get("technology_group") == value
        if key == "government":
            return (c.get("government") or {}).get("government") == value
        if key == "has_reform":
            reforms = ((c.get("government") or {}).get("reform_stack") or {}).get("reforms", [])
            return value in as_list(reforms)
        if key == "has_government_attribute" and self.rules.government_attributes:
            reforms = ((c.get("government") or {}).get("reform_stack") or {}).get("reforms", [])
            granted = [
                self.rules.government_attributes.get(str(r), {}).get(str(value))
                for r in as_list(reforms)
            ]
            if True in granted:
                return True
            # A reform that grants it only under a condition (often a DLC) is unknown.
            return None if False in granted else False
        if key in _COUNTRY_NUMBERS:
            return _at_least(_dig(c, _COUNTRY_NUMBERS[key]), value)
        if key == "total_own_and_non_tributary_subject_development":
            return _at_least(self.number(key, this), value)
        if key == "is_subject":
            return _is(isinstance(c.get("overlord"), str), value)
        if key == "is_subject_of":
            return c.get("overlord") == self._tag(value, this)
        if key == "is_subject_of_type":
            overlord = c.get("overlord")
            if not isinstance(overlord, str):
                return False
            return self.campaign.subject_type(overlord, this) == value
        if key == "overlord_of":
            target = self.campaign.country(self._tag(value, this) or "")
            return bool(target) and target.get("overlord") == this
        if key == "alliance_with":
            return self._tag(value, this) in as_list(c.get("allies"))
        if key == "is_emperor":
            return _is(self.campaign.emperor == this, value)
        if key == "is_part_of_hre":
            return _is(self.campaign.in_hre(this), value)
        if key == "is_colonial_nation":
            return _is("colonial_parent" in c, value)
        if key == "is_former_colonial_nation":
            former = bool(DYNAMIC_TAG.match(this)) and "colonial_parent" not in c
            return _is(former, value)
        if key == "is_nomad":
            reforms = ((c.get("government") or {}).get("reform_stack") or {}).get("reforms", [])
            return _is(any("steppe" in str(r) for r in as_list(reforms)), value)
        if key == "is_lesser_in_union":
            overlord = c.get("overlord")
            kind = self.campaign.subject_type(overlord, this) if isinstance(overlord, str) else None
            return _is(kind is not None and "personal_union" in kind, value)
        if key == "has_country_flag":
            return value in (c.get("flags") or {})
        if key == "has_unlocked_estate_privilege" and isinstance(value, dict):
            # The save keeps an unlocked privilege as a flag (D-098).
            return f"unlocked_privilege_{value.get('estate_privilege')}" in (c.get("flags") or {})
        found = self._casus_belli_entry(key, value, this, c)
        if found is not _UNHANDLED:
            return found
        if key == "is_or_was_tag":
            return value == this or value in as_list(c.get("previous_country_tags"))
        if key == "has_disaster":
            return c.get("active_disaster") == value
        if key == "has_disaster_progress" and isinstance(value, dict):
            progress = c.get("disaster_progress")
            if progress is None:  # never started: every disaster at 0
                return float(value.get("value", 0) or 0) <= 0
            return None  # indexed by the disasters' order in the game files
        if key == "had_country_flag" and isinstance(value, dict):
            since = (c.get("flags") or {}).get(value.get("flag"))
            if since is None:
                return False
            return _days_between(str(since), self.campaign.date) >= int(value.get("days", 0))
        if key == "has_global_flag":
            return value in self.campaign.global_flags
        if key == "has_country_modifier":
            names = {m.get("modifier") for m in get_all(c, "modifier") if isinstance(m, dict)}
            return value in names
        if key == "capital":
            return c.get("capital") == value
        if key == "has_mission":
            return self._has_mission(c, str(value))
        if key == "mission_completed":
            return value in as_list(c.get("completed_missions"))
        if key == "junior_union_with":
            senior = self._tag(value, this)
            kind = self.campaign.subject_type(senior, this) if senior else None
            return kind is not None and "personal_union" in kind
        if key == "senior_union_with":
            junior = self._tag(value, this)
            kind = self.campaign.subject_type(this, junior) if junior else None
            return kind is not None and "personal_union" in kind
        if key in ("owns", "owns_core_province", "controls", "owns_or_non_sovereign_subject_of"):
            return self._owns(key, value, this)
        if key in (
            "num_of_owned_provinces_with",
            "num_of_provinces_owned_or_owned_by_non_sovereign_subjects_with",
        ):
            include_subjects = key != "num_of_owned_provinces_with"
            return self._count_provinces(value, this, include_subjects)
        if key in ("any_owned_province", "all_owned_province"):
            provinces = [p for p in as_list(c.get("owned_provinces")) if isinstance(p, int)]
            results = [self.province(value, p) for p in provinces]
            return any_of(results) if key.startswith("any") else all_of(results)
        if key == "capital_scope":
            capital = c.get("capital")
            return self.province(value, capital) if isinstance(capital, int) else None
        if key in _ROOT_WORDS:
            return self.country(value, self.root)
        if key == "overlord":
            overlord = c.get("overlord")
            return self.country(value, overlord) if isinstance(overlord, str) else False
        if key == "emperor":
            emperor = self.campaign.emperor
            return self.country(value, emperor) if emperor else False
        if _TAG.match(key) and isinstance(value, dict):
            if self.campaign.country(key) is None:
                return False
            return self.country(value, key)
        if key.lstrip("-").isdigit() and isinstance(value, dict):
            return self.province(value, int(key.lstrip("-")))
        if key in self.rules.geography and isinstance(value, dict):
            return self._geography_scope(key, value)
        if key in self.rules.scripted_triggers and isinstance(value, bool):
            return self._scripted(key, value, self._country_fn(this))
        if key in _COUNTRY_SCOPES and isinstance(value, dict):
            return self._country_scope(key, value, c)
        return self._country_detail(key, value, c, this)

    def _country_detail(self, key: str, value: Any, c: dict[str, Any], this: str) -> Truth:  # noqa: C901
        """Estates, ruler, advisors, ideas, the Empire, opinions and other save values."""
        if key == "always":
            return value if isinstance(value, bool) else None
        if key in ("adm_power", "dip_power", "mil_power"):
            powers = as_list(c.get("powers"))
            index = ("adm_power", "dip_power", "mil_power").index(key)
            return _at_least(powers[index] if len(powers) == 3 else None, value)
        if key == "estate_loyalty" and isinstance(value, dict):
            estates = [e for e in get_all(c, "estate") if isinstance(e, dict)]
            if not estates:
                return None
            estate = next((e for e in estates if e.get("type") == value.get("estate")), None)
            if estate is None:
                return False
            return _at_least(estate.get("loyalty"), value.get("loyalty"))
        if key == "crown_land_share":
            estates = [e for e in get_all(c, "estate") if isinstance(e, dict)]
            if not estates:
                return None
            crown = 100.0 - sum(float(e.get("territory") or 0.0) for e in estates)
            return _at_least(crown, value)
        if key in ("adm", "dip", "mil"):
            ruler = _person(c, c.get("monarch"), _RULER_KEYS) if c.get("monarch") else None
            return None if ruler is None else _at_least(ruler.get(key.upper()), value)
        if key == "has_female_heir":
            if not c.get("heir"):
                return _is(False, value)
            heir = _person(c, c.get("heir"), _RULER_KEYS)
            return None if heir is None else _is(heir.get("female") is True, value)
        if key == "advisor" or key in _ADVISOR_TYPES:
            advisors, complete = self._advisors(this, c)
            if key == "advisor":
                hit = any(kind == value for kind, _ in advisors)
            else:
                hit = any(kind == key and _at_least(skill, value) for kind, skill in advisors)
            # An advisor not found (hired in a province since lost) leaves a miss open.
            return True if hit else (False if complete else None)
        if key in ("full_idea_group", "has_idea_group"):
            groups = c.get("active_idea_groups") or {}
            if key == "has_idea_group":
                return value in groups
            taken = groups.get(value)
            return isinstance(taken, int) and taken >= _IDEAS_PER_GROUP
        if key == "great_power_rank":
            rank = self.campaign.great_power_rank(this)
            if rank is None:
                return False if "great_powers" in self.campaign.gamestate else None
            return isinstance(value, int | float) and rank <= value
        if key == "is_great_power":
            return _is(c.get("is_great_power") is True, value)
        if key == "is_in_deficit":
            ledger = c.get("ledger") or {}
            income = ledger.get("last_months_recurring_income")
            expenses = ledger.get("last_months_recurring_expenses")
            if not isinstance(income, int | float) or not isinstance(expenses, int | float):
                return None
            return _is(expenses > income, value)
        if key == "had_global_flag" and isinstance(value, dict):
            since = self.campaign.global_flags.get(value.get("flag"))
            if since is None:
                return False
            return _days_between(str(since), self.campaign.date) >= int(value.get("days", 0))
        if key == "hre_size":
            if not self.campaign.emperor:
                return _at_least(0, value)
            if self._hre_size is None:  # counted once: every country is checked
                self._hre_size = sum(
                    1
                    for t in self.campaign.country_blocks
                    if self.campaign.exists(t) and self.campaign.in_hre(t)
                )
            return _at_least(self._hre_size, value)
        if key == "hre_reform_passed":
            return value in as_list(self.campaign.empire.get("passed_reform"))
        if key == "is_elector":
            return _is(this in self.campaign.electors, value)
        if key == "imperial_influence":
            return _at_least(self.campaign.empire.get("imperial_influence"), value)
        if key == "has_opinion" and isinstance(value, dict):
            who = self._tag(value.get("who"), this)
            opinion = self.campaign.opinion(this, who) if who else None
            return _at_least(opinion, value.get("value"))
        if key == "years_of_income":
            income = c.get("estimated_monthly_income")
            if not isinstance(income, int | float) or not isinstance(value, int | float):
                return None
            return _at_least(c.get("treasury"), value * 12 * income)
        if key == "num_of_cavalry":
            counts = as_list(c.get("total_count"))
            return _at_least(counts[1] if len(counts) > 1 else None, value)
        if key == "num_of_rebel_controlled_provinces":
            provinces = [p for p in as_list(c.get("owned_provinces")) if isinstance(p, int)]
            held = sum(
                1 for p in provinces if (self.campaign.province(p) or {}).get("controller") == "REB"
            )
            return _at_least(held, value)
        return None

    def _country_scope(self, key: str, block: dict[str, Any], c: dict[str, Any]) -> Truth:
        """``any_<kind>`` / ``all_<kind>`` over the country's subjects, allies, rivals..."""
        kind = _COUNTRY_SCOPES[key]
        if kind == "country":
            tags = [t for t in self.campaign.country_blocks if self.campaign.exists(t)]
        elif kind == "rival":
            tags = [r.get("country") for r in get_all(c, "rival") if isinstance(r, dict)]
        else:
            tags = as_list(c.get(kind))
        conditions = {k: v for k, v in block.items() if k != "limit"}
        results = []
        for tag in (str(t) for t in tags if t):
            applies = self.country(block["limit"], tag) if "limit" in block else True
            if applies is False:
                continue
            result = self.country(conditions, tag)
            results.append(result if applies else (None if result is not False else False))
        return any_of(results) if key.startswith("any_") else all_of(results)

    def _advisors(self, tag: str, c: dict[str, Any]) -> tuple[list[tuple[str, Any]], bool]:
        """The country's advisors as ``(type, skill)``, and whether all of them were found.

        Advisors are recorded in the history of the province they were hired in, so the
        country's provinces are searched, capital first (as ``context.power`` does).
        """
        if tag not in self._advisor_cache:
            wanted = {_id(ref) for ref in as_list(c.get("advisor"))} - {None}
            found: dict[Any, dict[str, Any]] = {}
            for province_id in [c.get("capital"), *as_list(c.get("owned_provinces"))]:
                if not wanted - set(found):
                    break
                if isinstance(province_id, int):
                    province = self.campaign.province(province_id) or {}
                    for record in _history_records(province, "advisor", wanted):
                        found[_id(record.get("id"))] = record
            advisors = [(str(r.get("type")), r.get("skill")) for r in found.values()]
            self._advisor_cache[tag] = (advisors, len(found) == len(wanted))
        return self._advisor_cache[tag]

    def _casus_belli_entry(  # noqa: C901, PLR0911 - one branch per trigger
        self, key: str, value: Any, this: str, c: dict[str, Any]
    ) -> Any:
        """Triggers the casus belli types ask about (D-101); ``_UNHANDLED`` for others."""
        reforms = ((c.get("government") or {}).get("reform_stack") or {}).get("reforms", [])
        if key == "is_revolutionary":
            return _is(any("revolutionary" in str(r) for r in as_list(reforms)), value)
        if key == "is_native_tribe":
            return _is(any("native" in str(r) for r in as_list(reforms)), value)
        if key == "is_migratory_tribe":
            return _is(any("migratory" in str(r) for r in as_list(reforms)), value)
        if key == "is_emperor_of_china":
            return _is(self.campaign.celestial_emperor == this, value)
        if key == "is_excommunicated":
            return _is(bool(c.get("excommunicated")), value)
        if key == "is_imperial_ban_allowed":
            # The Empire's first reform allows the ban (``imperial_ban_allowed = yes``).
            passed = {str(r) for r in as_list(self.campaign.empire.get("passed_reform"))}
            return _is(bool(passed & {"reichsreform", "emperor_reichsreform"}), value)
        if key == "is_in_coalition_war" and not self.campaign.wars_of(this):
            return _is(False, value)
        other = self._tag(value, this) if isinstance(value, str) else None
        if other is None:
            return _UNHANDLED
        if key == "is_neighbor_of":
            neighbours = c.get("neighbours")
            return other in as_list(neighbours) if neighbours is not None else None
        if key == "has_matching_religion":
            return c.get("religion") == (self.campaign.country(other) or {}).get("religion")
        if key == "truce_with":
            return self.campaign.truce(this, other) is not None
        if key == "is_rival":
            rivals = [
                r.get("country") if isinstance(r, dict) else r for r in as_list(c.get("rival"))
            ]
            return other in rivals
        if key == "trade_embargo_by":
            return other in as_list(c.get("trade_embargoed_by"))
        if key in ("claim", "core_claim"):
            field_name = "claims" if key == "claim" else "cores"
            for province in as_list((self.campaign.country(other) or {}).get("owned_provinces")):
                data = self.campaign.province(province) or {}
                if this in as_list(data.get(field_name)):
                    return True
            return False
        return _UNHANDLED

    def _tag(self, value: Any, this: str) -> str | None:
        text = str(value)
        if text in _ROOT_WORDS:
            return self.root
        if text in _THIS_WORDS:
            return this
        return text if _TAG.match(text) else None

    def _same(self, value: Any, field_name: str) -> Any:
        """``primary_culture = ROOT`` compares with ROOT's value."""
        if value in _ROOT_WORDS:
            return (self.campaign.country(self.root) or {}).get(field_name)
        return value

    def _owns(self, key: str, value: Any, this: str) -> Truth:
        if not isinstance(value, int):
            return None
        province = self.campaign.province(value)
        if province is None:
            return False
        owner = province.get("owner")
        if key == "owns":
            return owner == this
        if key == "controls":
            return province.get("controller") == this
        if key == "owns_core_province":
            return owner == this and this in as_list(province.get("cores"))
        return owner == this or self._non_sovereign_subject_of(owner, this)

    def _count_provinces(self, block: Any, this: str, include_subjects: bool) -> Truth:
        if not isinstance(block, dict):
            return None
        wanted = block.get("value", 1)
        filters = {k: v for k, v in block.items() if k != "value"}
        owners = [this]
        if include_subjects:
            subjects = as_list((self.campaign.country(this) or {}).get("subjects"))
            owners += [s for s in subjects if self._non_sovereign_subject_of(s, this)]
        provinces = []
        for owner in owners:
            data = self.campaign.country(owner) or {}
            provinces += [p for p in as_list(data.get("owned_provinces")) if isinstance(p, int)]
        results = [self.province(filters, p) for p in provinces]
        hits = sum(1 for r in results if r is True)
        unknown = sum(1 for r in results if r is None)
        if hits >= wanted:
            return True
        return None if hits + unknown >= wanted else False

    def _geography_scope(self, name: str, block: dict[str, Any]) -> Truth:
        provinces = self.rules.geography.get(name, frozenset())
        conditions = {k: v for k, v in block.items() if k != "type"}
        results = [self.province(conditions, p) for p in sorted(provinces)]
        # Without `type`, the game checks whether ANY province matches: its own files write
        # `type = all` 2,727 times and `type = any` almost never (D-054).
        return all_of(results) if block.get("type") == "all" else any_of(results)

    def _scripted(self, name: str, expected: bool, entry: Callable[[str, Any], Truth]) -> Truth:
        definition = self.rules.scripted_triggers[name]
        if "$" in repr(definition) or self._depth > 10:  # parameterised or too deep
            return None
        self._depth += 1
        try:
            result = self._block(definition, entry)
        finally:
            self._depth -= 1
        return result if expected else negate(result)

    def _has_mission(self, country: dict[str, Any], mission: str) -> Truth:
        """Whether the mission is part of the country's current mission tree."""
        if self.missions is None:
            return None
        slots = (country.get("country_missions") or {}).get("mission_slot", [])
        for slot in as_list(slots):
            for name in as_list(slot):
                series = self.missions.series(str(name))
                if series and any(m.name == mission for m in series.missions):
                    return True
        return False

    def _non_sovereign_subject_of(self, subject: Any, overlord: str) -> bool:
        if not isinstance(subject, str):
            return False
        data = self.campaign.country(subject) or {}
        if data.get("overlord") != overlord:
            return False
        return self.campaign.subject_type(overlord, subject) not in _NON_SOVEREIGN

    # --- province scope -----------------------------------------------------------------

    def _province_entry(self, key: str, value: Any, province_id: int) -> Truth:
        if key == "province_id":
            return province_id == value
        if key in ("area", "region", "superregion", "continent", "colonial_region"):
            members = self.rules.geography.get(str(value))
            return None if members is None else province_id in members
        p = self.campaign.province(province_id)
        if p is None:
            return None
        owner = p.get("owner")
        if key == "owned_by":
            return owner == self._tag(value, self.root)
        if key == "is_core":
            return self._tag(value, self.root) in as_list(p.get("cores"))
        if key == "controlled_by":
            return p.get("controller") == self._tag(value, self.root)
        if key == "country_or_non_sovereign_subject_holds":
            target = self._tag(value, self.root)
            return owner == target or self._non_sovereign_subject_of(owner, target or "")
        if key == "culture":
            return p.get("culture") == value
        if key == "religion":
            return p.get("religion") == value
        if key == "religion_group":
            group = self.rules.religion_groups.get(str(p.get("religion")))
            return None if group is None else group == value
        if key == "trade_goods":
            return p.get("trade_goods") == value
        if key == "has_discovered":
            return self._tag(value, self.root) in as_list(p.get("discovered_by"))
        if key == "has_province_modifier":
            names = {m.get("modifier") for m in get_all(p, "modifier") if isinstance(m, dict)}
            return value in names
        if key == "is_capital_of":
            target = self.campaign.country(self._tag(value, self.root) or "")
            return bool(target) and target.get("capital") == province_id
        if key == "is_capital":
            owner_data = self.campaign.country(owner) if isinstance(owner, str) else None
            return _is(bool(owner_data) and owner_data.get("capital") == province_id, value)
        if key in ("is_part_of_hre", "hre"):
            return _is(bool(p.get("hre")), value)
        if key == "is_city":
            return _is(isinstance(owner, str), value)
        if key in ("base_tax", "base_production", "base_manpower"):
            return _at_least(p.get(key), value)
        if key == "development":
            total = sum(
                float(p.get(k) or 0) for k in ("base_tax", "base_production", "base_manpower")
            )
            return _at_least(total, value)
        if key == "owner" and isinstance(value, dict):
            return self.country(value, owner) if isinstance(owner, str) else False
        if key in _ROOT_WORDS and isinstance(value, dict):
            return self.country(value, self.root)
        if key in self.rules.scripted_triggers and isinstance(value, bool):
            entry = lambda k, v: self._province_entry(k, v, province_id)  # noqa: E731
            return self._scripted(key, value, entry)
        if key == "culture_group":
            group = self.rules.culture_groups.get(str(p.get("culture")))
            return None if group is None else group == value
        if key == "num_of_buildings_in_province":
            return _at_least(len(p.get("buildings") or {}), value)
        if key == "has_owner_religion":
            owner_data = self.campaign.country(owner) if isinstance(owner, str) else None
            if owner_data is None:
                return _is(False, value)
            return _is(p.get("religion") == owner_data.get("religion"), value)
        if key == "is_state":
            area = self._area(province_id)
            if area is None or not isinstance(owner, str):
                return None if area is None else _is(False, value)
            return _is(owner in self.campaign.states.get(area, set()), value)
        return None

    def _area(self, province_id: int) -> str | None:
        """The area a province belongs to, from the game's geography."""
        if self._area_of is None:
            self._area_of = {
                member: name
                for name, members in self.rules.geography.items()
                if name.endswith("_area")
                for member in members
            }
        return self._area_of.get(province_id)


# --- helpers ---------------------------------------------------------------------------


def _items(value: Any) -> list[Any]:
    return list(value) if isinstance(value, Repeated) else [value]


def _is(actual: Truth, expected: Any) -> Truth:
    if actual is None or not isinstance(expected, bool):
        return None
    return actual == expected


def _at_least(actual: Any, wanted: Any) -> Truth:
    if not isinstance(actual, int | float) or not isinstance(wanted, int | float):
        return None
    return actual >= wanted


def _dig(data: dict[str, Any], path: tuple[str, ...]) -> Any:
    value: Any = data
    for part in path:
        value = value.get(part) if isinstance(value, dict) else None
    return value


def _days_between(start: str, end: str) -> int:
    def days(date: str) -> int:
        try:
            year, month, day = (int(x) for x in date.split("."))
        except ValueError:
            return 0
        return year * 365 + (month - 1) * 30 + day

    return days(end) - days(start)
