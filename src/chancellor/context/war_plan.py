"""A war plan: what to besiege, whether to seek battle, and when to ask for peace (D-077).

The autonomous mode can move armies (D-071) and read the war (``get_wars``) and its
peace terms (``get_peace_options``), but nothing told it where to send the armies or
when to stop fighting. :func:`war_plan` puts them together for one war:

* **Sieges**, in order: the war goal; then the enemy war leader's land before its
  allies' (its peace ends the war), each by: forts (``fort_*`` buildings, and the capital,
  which has a garrison of its own), because a fort's zone of control stops armies from
  marching past it and its land falls with it; then the provinces the country has a
  claim or core on; then the richest. Provinces already held by our side are left out,
  and a harsh winter (``winter`` 2 or more) is flagged, since attrition grows with it.
* **Battle**: the enemy's largest army against our total. At 1.5 to 1 or better, seek it
  out; otherwise keep away from it, besiege elsewhere and merge armies.
* **Retake**: our side's provinces the enemy holds.
* **Peace**: the war score (the probe mod's, else the quarterly check) against the
  demands it covers now (:mod:`chancellor.context.peace`, occupied provinces only, war
  goal and justified ones first).

With the map files, each siege names the player's closest army by land and the moves
it takes, or that only a fleet reaches it (D-079). With the terrain and the provinces'
positions too (D-097), each siege also gets:

* **Marching days** for that army: the distance between the provinces' cities, times
  each province's terrain movement cost, at :data:`PIXELS_PER_DAY` (an estimate to check
  against the game's marching time).
* **The fort against the artillery**: the fort's level (``fort_15th`` 2 … ``fort_18th``
  8, +1 in a capital), the closest army's artillery bonus (one regiment per fort level
  for each +1, up to +5) and the siege's length, simulated from the game's dice: a d14
  each 30 days plus the siege status, the breaches, the artillery, the general's siege
  skill, the obsolete-fort bonus (+1 per two building levels the attacker's technology
  is above it), minus the fort level and 2 on a coast the save does not show blockaded
  (``blockade=yes``). A natural roll of 14, less one per two points of artillery and
  obsolete-fort bonus, breaches the walls: +1 to later rolls (up to 3) and +2 status. A
  siege under way starts from its status and breaches in the save (D-118). A phase
  lasts 30 days, less the besieger's siege ability, more the owner's fort defence and
  the terrain's, and 6.25% for each 0.25 of tactics between them (D-130).
* **The supply limit**: 6 plus the terrain's, raised by 2% a development, +50% on a
  coast and +50% at each of military technology 5, 12, 17, 19, 27 and 31, lowered 10%
  per winter level, by the climate and by up to 50% for devastation (D-130). An army
  weighs a unit a regiment, less its general's maneuver, plus one while it besieges:
  above the limit it takes attrition.

Battles on the way, assaults and a short garrison are not computed.
"""

from __future__ import annotations

import heapq
import math
import random
from dataclasses import dataclass, field
from typing import Any

from chancellor.context.armies import Army, armies_of
from chancellor.context.campaign import Campaign, as_list
from chancellor.context.military import Quality
from chancellor.context.peace import PeaceOptions, ProvinceDemand, best_deal, peace_options
from chancellor.context.wars import WarReport

BATTLE_ODDS = 1.5  # our regiments to their largest army's for seeking battle
HARSH_WINTER = 2  # a province's ``winter`` from which attrition is worth avoiding
PIXELS_PER_DAY = 2.0  # map pixels an army marches a day on flat land (an estimate)
FORT_LEVELS = {"fort_15th": 2, "fort_16th": 4, "fort_17th": 6, "fort_18th": 8}
SUPPLY_TECHS = (5, 12, 17, 19, 27, 31)  # each adds 50% to the supply limit
BASE_SUPPLY = 6.0  # common/defines.lua SUPPLYLIMIT_BASE_MULTIPLIER; the terrain adds its own
DEFAULT_TERRAIN_SUPPLY = 6.0  # the most common terrains' (woods, steppe, coastline...)
CLIMATE_SUPPLY = {"tropical": -0.3, "arid": -0.2, "arctic": -0.4}  # static_modifiers
TACTICS_PER_PHASE = 0.25  # a phase's length for each point of base tactics between them
SIEGE_WEIGHT = 1  # the supply weight a siege adds to an army
MIN_PHASE = 0.2  # a floor for a phase's length, so stacked modifiers never end at zero
DAYS_PER_SIEGE_PHASE = 30  # common/defines.lua
MAX_ARTILLERY_BONUS = 5  # artillery levels available vs fort
COAST_PENALTY = 2  # a coastal fort the besieger does not blockade
BREACH_ROLL = 14  # the natural roll that breaches the walls, less the breach bonus
MAX_BREACHES = 3
SIEGE_RUNS = 400
PEACE_AT = 50.0  # from this war score a peace with demands is worth asking for
SIEGES_SHOWN = 10


@dataclass
class SiegeTarget:
    """An enemy province to take.

    Attributes:
        province: Its id.
        name: Its name as the map shows it.
        owner: Who owns it.
        fort: ``fort_15th``-style building, ``capital``, or empty.
        garrison: Its garrison, if it has a fort.
        war_goal: Whether it is the war goal.
        claimed: The country (or a subject) holding a claim or core on it.
        development: Its development.
        winter: The save's ``winter`` level (0 none … 3 severe).
        leader: Whether the enemy war leader owns it (its allies' land comes after).
        army: The player's army closest to it by land, with the moves it takes (D-079).
        by_sea: No army of the player's reaches it by land; a coast lets a fleet land one.
        phase_days: How long each phase of its siege lasts (30 without modifiers, D-130).
        maneuver: The closest army's general's maneuver, which lowers its supply weight.
    """

    province: int
    name: str
    owner: str
    fort: str = ""
    garrison: float = 0.0
    war_goal: bool = False
    claimed: str = ""
    development: float = 0.0
    winter: int = 0
    leader: bool = True
    army: tuple[str, int] | None = None
    by_sea: bool = False
    fort_level: int = 0
    coastal: bool = False
    days: float | None = None
    artillery: int = 0
    army_size: int = 0
    siege_days: int | None = None
    supply: float | None = None
    general_siege: int = 0
    maneuver: int = 0
    phase_days: float = DAYS_PER_SIEGE_PHASE
    blockaded: bool = False
    status: int = 0
    breaches: int = 0
    blockade_days: int | None = None  # the siege's length with a blockade, if it lacks one

    @property
    def artillery_bonus(self) -> int:
        """The closest army's artillery bonus against this fort (0 to 5)."""
        return artillery_bonus(self.artillery, self.fort_level)

    @property
    def over_supply(self) -> bool:
        """Whether the closest army would take attrition from the province's supply limit."""
        weight = self.army_size - self.maneuver + SIEGE_WEIGHT
        return self.supply is not None and self.army_size > 0 and weight > int(self.supply)

    @property
    def why(self) -> str:
        """The reason it is on the list, in a few words."""
        parts = [] if self.leader else ["an ally of the war leader"]
        if self.war_goal:
            parts.append("the war goal")
        if self.fort == "capital":
            parts.append("their capital (garrison)")
        elif self.fort:
            parts.append(f"a fort ({self.fort.replace('fort_', '')}): its land falls with it")
        if self.claimed:
            parts.append("your claim or core")
        return ", ".join(parts) or "development"


@dataclass
class WarPlan:
    """The plan for one war."""

    war: WarReport
    peace: PeaceOptions
    ours: list[Army]
    theirs: list[Army]
    sieges: list[SiegeTarget]
    retake: list[tuple[int, str]]
    covered: list[ProvinceDemand] = field(default_factory=list)
    advice: list[str] = field(default_factory=list)


def war_plan(
    campaign: Campaign,
    war: WarReport,
    *,
    live: Any = None,
    wars: int = 1,
    kinds: dict[str, str] | None = None,
    province_map: Any = None,
    strengths: dict[str, float] | None = None,
    positions: dict[int, tuple[float, float]] | None = None,
    terrain: Any = None,
    cost_modifier: float = 0.0,
    qualities: dict[str, Quality] | None = None,
    climate: dict[int, str] | None = None,
) -> WarPlan:
    """Plan one of the player's wars.

    Args:
        campaign: The loaded save.
        war: The war (``chancellor.context.wars.war_reports``).
        live: The probe mod's war score, if any.
        wars: How many wars the player is in.
        kinds: Unit type → category, from the game files.
        province_map: Which provinces touch (``game.province_map``), for the closest
            army to each siege (D-079).
        strengths: Each country's strength per regiment (D-092): battles are weighed by
            regiments times strength.
        positions: Each province's city on the map, for marching days (D-097).
        terrain: Each province's terrain (``game.terrain.TerrainMap``), for marching
            days and supply limits.
        cost_modifier: The player's ``province_warscore_cost`` (D-126).
        qualities: Each country's military quality, for how long a siege phase lasts.
        climate: Province id → climate, for supply limits (D-130).
    """
    tag = campaign.player
    peace = peace_options(campaign, war, live=live, wars=wars, cost_modifier=cost_modifier)
    ours = [a for t in war.our_side if campaign.exists(t) for a in armies_of(campaign, t, kinds)]
    mine = [a for a in ours if a.tag == tag]
    theirs = [
        a for t in war.their_side if campaign.exists(t) for a in armies_of(campaign, t, kinds)
    ]
    sieges = _sieges(campaign, war, peace)
    if province_map is not None and province_map.neighbours:
        _distances(province_map, mine, sieges, positions, terrain)
    _sieging(
        campaign,
        tag,
        sieges,
        terrain if province_map is not None else None,
        qualities or {},
        climate or {},
    )
    retake = list(war.occupied_by_them)
    covered = _covered(peace)
    plan = WarPlan(war, peace, mine, theirs, sieges, retake, covered)
    plan.advice = _advice(campaign, plan, ours, strengths or {})
    return plan


def _sieges(campaign: Campaign, war: WarReport, peace: PeaceOptions) -> list[SiegeTarget]:
    controllers = campaign.province_controllers
    under_way = campaign.sieges
    ours = set(war.our_side)
    claimed = {d.province: d.claimant for d in peace.provinces if d.claimant}
    goal = war.goal[1] if war.goal else None
    leader = war.their_side[0] if war.their_side else None
    found = []
    for enemy in war.their_side:
        country = campaign.country(enemy) or {}
        capital = country.get("capital")
        for province in as_list(country.get("owned_provinces")):
            if not isinstance(province, int) or controllers.get(province) in ours:
                continue
            data = campaign.province(province) or {}
            buildings = data.get("buildings") or {}
            fort = next((b for b in buildings if str(b).startswith("fort_")), "")
            if not fort and province == capital:
                fort = "capital"
            dev = sum(
                float(data.get(k) or 0) for k in ("base_tax", "base_production", "base_manpower")
            )
            winter = data.get("winter")
            level = FORT_LEVELS.get(fort, 0) + (1 if province == capital else 0)
            found.append(
                SiegeTarget(
                    province,
                    str(data.get("name") or campaign.loc.province(province)),
                    enemy,
                    fort,
                    float(data.get("garrison") or 0.0) if fort else 0.0,
                    province == goal,
                    claimed.get(province, ""),
                    dev,
                    int(winter) if isinstance(winter, int | float) else 0,
                    enemy == leader,
                    fort_level=level,
                    blockaded=data.get("blockade") is True or data.get("blockade") == "yes",
                    status=under_way.get(province, (0, 0))[0],
                    breaches=under_way.get(province, (0, 0))[1],
                )
            )
    # The war leader's land first: its peace ends the war; then the war goal, forts,
    # claims and cores, development.
    found.sort(
        key=lambda s: (not s.war_goal, not s.leader, not s.fort, not s.claimed, -s.development)
    )
    return found


def _distances(
    province_map: Any,
    armies: list[Army],
    sieges: list[SiegeTarget],
    positions: dict[int, tuple[float, float]] | None = None,
    terrain: Any = None,
) -> None:
    """The player's closest army to each siege by land, or whether only a fleet gets there.

    With the provinces' positions, closest means the fewest marching days (D-097).
    """
    usable = [a for a in armies if a.location is not None and not a.at_sea and a.size]
    reach = {a.name: province_map.land_distances(a.location) for a in usable}
    days = (
        {a.name: march_days(province_map, positions, terrain, a.location) for a in usable}
        if positions
        else {}
    )
    by_name = {a.name: a for a in usable}
    for siege in sieges:
        siege.coastal = province_map.coastal(siege.province)
        found = [
            (
                days.get(name, {}).get(siege.province, moves[siege.province] * 9.0),
                moves[siege.province],
                name,
            )
            for name, moves in reach.items()
            if siege.province in moves
        ]
        if found:
            time, moves, name = min(found)
            siege.army = (name, moves)
            siege.days = round(time) if days else None
            army = by_name[name]
            siege.artillery = army.regiments.get("artillery", 0)
            siege.army_size = army.size
            siege.general_siege = army.general_siege
            siege.maneuver = army.general_maneuver
        elif reach:
            siege.by_sea = siege.coastal


def phase_days(besieger: Quality | None, owner: Quality | None, terrain: float = 0.0) -> float:
    """How long a siege phase lasts between two countries (D-130).

    Args:
        besieger: The besieging country's military quality, for its siege ability.
        owner: The fort's owner's, for its fort defence.
        terrain: The province's ``local_defensiveness``.
    """
    length = 1.0 + terrain
    if besieger is not None:
        length -= besieger.siege_ability
    if owner is not None:
        length += owner.stats.get("defensiveness", 0.0)
    if besieger is not None and owner is not None:
        ours, theirs = (q.tactics / (q.discipline or 1.0) for q in (besieger, owner))
        length -= TACTICS_PER_PHASE * (ours - theirs)
    return DAYS_PER_SIEGE_PHASE * max(length, MIN_PHASE)


def _sieging(
    campaign: Campaign,
    tag: str,
    sieges: list[SiegeTarget],
    terrain: Any,
    qualities: dict[str, Quality],
    climate: dict[int, str],
) -> None:
    """Each siege's length with the closest army's artillery, and its supply limit."""
    country = campaign.country(tag) or {}
    tech = country.get("technology") or {}
    mil_tech = int(tech.get("mil_tech") or 0) if isinstance(tech, dict) else 0
    ours = country.get("highest_possible_fort")
    ours = int(ours) if isinstance(ours, int | float) else 0
    for siege in sieges:
        if terrain is not None:
            siege.supply = supply_limit(
                campaign,
                siege.province,
                terrain,
                mil_tech,
                siege.coastal,
                climate.get(siege.province),
            )
        if not siege.fort_level:
            continue
        building = FORT_LEVELS.get(siege.fort, 0)
        obsolete = max((ours - building) // 2, 0)
        bonus = siege.artillery_bonus + obsolete + siege.general_siege - siege.fort_level
        breach = siege.artillery_bonus // 2 + obsolete // 2
        siege.phase_days = phase_days(
            qualities.get(tag),
            qualities.get(siege.owner),
            _terrain_value(terrain, siege.province, "local_defensiveness", 0.0),
        )
        start = {
            "status": siege.status,
            "breaches": siege.breaches,
            "seed": siege.province,
            "length": siege.phase_days,
            "best_fort": ours,
        }
        open_sea = siege.coastal and not siege.blockaded
        siege.siege_days = siege_days(
            siege.fort_level,
            bonus - (COAST_PENALTY if open_sea else 0),
            breach_bonus=breach,
            **start,
        )
        if open_sea:
            siege.blockade_days = siege_days(siege.fort_level, bonus, breach_bonus=breach, **start)


def _status_gain(total: int) -> int:
    """Siege status a phase adds: 5-11 +1, 12-13 +2, 14-15 +3, 16-19 +2 (wiki, 1.24)."""
    if total >= 16:
        return 2
    if total >= 14:
        return 3
    if total >= 12:
        return 2
    return 1 if total >= 5 else 0


def march_days(
    province_map: Any,
    positions: dict[int, tuple[float, float]],
    terrain: Any,
    start: int,
    limit: float = 365.0,
) -> dict[int, float]:
    """Days an army takes to march from ``start`` to each province by land (an estimate).

    Each step costs the distance between the two cities times the terrain movement cost
    of the province entered, at :data:`PIXELS_PER_DAY`.
    """
    best = {start: 0.0}
    queue = [(0.0, start)]
    while queue:
        spent, here = heapq.heappop(queue)
        if spent > best.get(here, float("inf")) or spent > limit:
            continue
        for there in province_map.neighbours.get(here, ()):
            if not province_map.is_land(there) or here not in positions or there not in positions:
                continue
            cost = _movement_cost(terrain, there)
            step = math.dist(positions[here], positions[there]) * cost / PIXELS_PER_DAY
            total = spent + step
            if total < best.get(there, float("inf")):
                best[there] = total
                heapq.heappush(queue, (total, there))
    return best


def _movement_cost(terrain: Any, province: int) -> float:
    return _terrain_value(terrain, province, "movement_cost", 1.0) or 1.0


def _terrain_value(terrain: Any, province: int, key: str, default: float) -> float:
    """A modifier of the province's terrain, or ``default`` when it is not known."""
    if terrain is None:
        return default
    category = terrain.provinces.get(province)
    return float(terrain.categories.get(category, {}).get(key, default))


def supply_limit(
    campaign: Campaign,
    province: int,
    terrain: Any,
    mil_tech: int,
    coastal: bool,
    climate: str | None = None,
) -> float:
    """A province's supply limit for an enemy army, in regiments (an estimate).

    The base and the terrain's add up (D-130). Supply depots and the country's own
    supply modifiers are not counted.
    """
    data = campaign.province(province) or {}
    base = BASE_SUPPLY + _terrain_value(terrain, province, "supply_limit", DEFAULT_TERRAIN_SUPPLY)
    dev = sum(float(data.get(k) or 0) for k in ("base_tax", "base_production", "base_manpower"))
    efficiency = 0.02 * dev + (0.5 if coastal else 0.0)
    efficiency += 0.5 * sum(1 for t in SUPPLY_TECHS if mil_tech >= t)
    winter = data.get("winter")
    if isinstance(winter, int | float):
        efficiency -= 0.1 * winter
    efficiency += CLIMATE_SUPPLY.get(climate or "", 0.0)
    devastation = data.get("devastation")
    if isinstance(devastation, int | float):
        efficiency -= 0.5 * devastation / 100
    return round(base * max(1.0 + efficiency, 0.1), 1)


def artillery_bonus(artillery: int, fort_level: int) -> int:
    """The besieger's artillery bonus: one regiment per fort level for each +1, up to +5.

    One artillery regiment always gives at least +1.
    """
    if artillery <= 0:
        return 0
    if fort_level <= 0:
        return min(artillery, MAX_ARTILLERY_BONUS)
    return max(1, min(artillery // fort_level, MAX_ARTILLERY_BONUS))


def siege_days(
    fort_level: int,
    bonus: int,
    seed: int = 0,
    *,
    breach_bonus: int = 0,
    status: int = 0,
    breaches: int = 0,
    length: float = DAYS_PER_SIEGE_PHASE,
    best_fort: int = 0,
) -> int:
    """The median days a siege takes, simulated from the game's dice (D-097, D-118).

    Each phase rolls a d14 (a 1 is disease: no progress, short of a surrender), adds the siege
    status, the breaches and ``bonus`` (artillery, obsolete fort, the general's siege
    skill, minus the fort level and an open coast), and reads the result: 20 or more
    surrenders, 16-19 +2 status, 14-15 +3, 12-13 +2, 5-11 +1. A natural roll of 14 less
    ``breach_bonus`` breaches the walls instead: +1 breach (3 at most) and +2 status. The
    status is capped at 12, plus one for each building level of ``best_fort``, the best
    fort the besieger can build, above a castle. ``status`` and ``breaches`` are a
    siege's progress so far, and ``length`` the days a phase lasts (:func:`phase_days`).
    """
    if fort_level <= 0:
        return DAYS_PER_SIEGE_PHASE
    cap = 12 + max(best_fort // 2 - 1, 0)
    rolls = random.Random(seed)
    phases = []
    for _ in range(SIEGE_RUNS):
        now, broken, phase = status, breaches, 0
        while phase < 120:
            phase += 1
            roll = rolls.randint(1, 14)
            total = roll + now + broken + bonus
            if total >= 20:
                break
            if roll == 1:
                continue
            if roll + breach_bonus >= BREACH_ROLL:
                broken = min(broken + 1, MAX_BREACHES)
                now = min(now + 2, cap)
                continue
            now = min(now + _status_gain(total), cap)
        phases.append(phase)
    phases.sort()
    return round(phases[len(phases) // 2] * length)


def _covered(peace: PeaceOptions) -> list[ProvinceDemand]:
    """The occupied provinces the war score covers now, war goal and justified first."""
    deal = best_deal(peace)
    return deal.provinces if deal is not None else []


def _advice(
    campaign: Campaign, plan: WarPlan, our_side: list[Army], strengths: dict[str, float]
) -> list[str]:
    lines = []
    score = plan.peace.score
    if score is not None and score >= PEACE_AT and plan.covered:
        names = ", ".join(d.name for d in plan.covered[:6])
        more = f" and {len(plan.covered) - 6} more" if len(plan.covered) > 6 else ""
        lines.append(
            f"Ask for peace now: a war score of {score:+.0f} covers {names}{more} "
            "(get_peace_options for every term; prepare_action make_peace)"
        )
    elif score is not None and score <= -25:
        lines.append(
            f"The war goes badly ({score:+.0f}): look at get_peace_options for a white peace "
            "before it costs land"
        )
    if plan.theirs:
        largest = max(plan.theirs, key=lambda a: a.size)
        ours_total = sum(a.size for a in our_side)
        where = _name(campaign, largest.location)
        # Regiments times what each is worth (D-092), when the qualities are known.
        ours_force = sum(a.size * strengths.get(a.tag, 1.0) for a in our_side)
        their_force = largest.size * strengths.get(largest.tag, 1.0)
        if largest.size and ours_force >= BATTLE_ODDS * their_force:
            lines.append(
                f"Seek battle: their largest army ({largest.name}, {largest.size} regiments) is "
                f"in {where}; your side has {ours_total} regiments"
            )
        elif largest.size:
            lines.append(
                f"Avoid their largest army ({largest.name}, {largest.size} regiments, in "
                f"{where}): besiege away from it and merge your armies first "
                f"(your side: {ours_total})"
            )
    else:
        lines.append("They have no army in the field: besiege freely")
    if plan.retake:
        lines.append(
            f"Retake your side's {len(plan.retake)} occupied provinces: they cost war score"
        )
    if plan.sieges:
        first = plan.sieges[0]
        peace_first = bool(lines) and lines[0].startswith("Ask for peace")
        lead = "If you fight on instead, besiege" if peace_first else "Besiege"
        if not any(s.leader for s in plan.sieges):
            lead = "All of the war leader's land is held. " + lead
        send = ""
        if first.army:
            send = f"; {_moves(first.army)}" + (
                f", about {first.days:.0f} days" if first.days is not None and first.days else ""
            )
            send += _siege_note(first)
        elif first.by_sea:
            send = "; no army of yours reaches it by land: ship one there (it has a coast)"
        lines.append(f"{lead} {first.name} first: {first.why}{send}")
    return lines


def render_war_plan(campaign: Campaign, plans: list[WarPlan]) -> str:
    """Markdown for ``get_war_plan``."""
    if not plans:
        return "# War plan\n\nYou are not at war.\n"
    lines: list[str] = []
    for plan in plans:
        war = plan.war
        score = plan.peace.score
        scored = f"{score:+.0f} ({plan.peace.source})" if score is not None else "unknown"
        lines += [
            f"# War plan: {war.name}",
            "",
            f"- You are the {war.side}; against "
            + ", ".join(campaign.label(t) for t in war.their_side),
            f"- War score: {scored}",
            f"- Held by your side: {len(war.occupied_by_us)} provinces; by theirs: "
            f"{len(war.occupied_by_them)}",
            "",
            "## What to do",
            "",
            *(f"{i}. {line}" for i, line in enumerate(plan.advice, 1)),
        ]
        if plan.sieges:
            lines += [
                "",
                "## Sieges, in order",
                "",
                "| # | Province | Owner | Why | Garrison | Dev | Winter | Closest army "
                "| Fort / siege | Supply |",
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
            for i, siege in enumerate(plan.sieges[:SIEGES_SHOWN], 1):
                winter = "harsh" if siege.winter >= HARSH_WINTER else "mild" if siege.winter else ""
                garrison = f"{siege.garrison:,.0f}" if siege.garrison else ""
                closest = (
                    _moves(siege.army, short=True)
                    if siege.army
                    else "by sea only"
                    if siege.by_sea
                    else ""
                )
                if siege.army and siege.days:
                    closest += f", ~{siege.days:.0f} days"
                fort = ""
                if siege.fort_level:
                    fort = f"level {siege.fort_level}"
                    if siege.siege_days is not None:
                        fort += (
                            f", ~{siege.siege_days / 30:.0f} months (art. +{siege.artillery_bonus})"
                        )
                    if siege.blockade_days is not None and siege.blockade_days < (
                        siege.siege_days or 0
                    ):
                        fort += f", ~{siege.blockade_days / 30:.0f} blockaded"
                supply = ""
                if siege.supply is not None:
                    supply = f"{int(siege.supply)}" + (" (over)" if siege.over_supply else "")
                lines.append(
                    f"| {i} | {siege.name} ({siege.province}) | {campaign.name(siege.owner)} "
                    f"| {siege.why} | {garrison} | {siege.development:.0f} | {winter} "
                    f"| {closest} | {fort} | {supply} |"
                )
            if len(plan.sieges) > SIEGES_SHOWN:
                lines.append(f"\n{len(plan.sieges) - SIEGES_SHOWN} more enemy provinces not held.")
        if plan.retake:
            names = ", ".join(_name(campaign, p) for p, _ in plan.retake[:8])
            lines += ["", f"**Retake:** {names}."]
        lines += ["", "## Armies", ""]
        lines += [f"- yours: {_army(campaign, a)}" for a in plan.ours[:6]]
        lines += [
            f"- theirs: {_army(campaign, a)}"
            for a in sorted(plan.theirs, key=lambda a: -a.size)[:6]
        ]
        if plan.covered:
            total = sum(d.cost for d in plan.covered)
            lines += [
                "",
                f"## What the war score covers now ({total:.0f} of {score:.0f})",
                "",
            ]
            lines += [
                f"- {d.name} ({d.province}): {d.cost:.0f}"
                + (" — the war goal" if d.war_goal else "")
                + (" — justified" if d.claimant else "")
                for d in plan.covered
            ]
        lines += [
            "",
            "_Move armies with prepare_action move_army (the game finds the path), make "
            "peace with make_peace. Marching days, siege months and supply limits are "
            "estimates from the map and the game's dice (with the general's siege skill, "
            "siege ability, fort defence, breaches and the save's blockades; no assaults); "
            "battles on the way are not computed._",
            "",
        ]
    return "\n".join(lines)


def _siege_note(siege: SiegeTarget) -> str:
    """``; a level 2 fort: about 6 months with 2 artillery (+1), 10 for +5; supply …``."""
    parts = []
    if siege.siege_days is not None and siege.fort_level:
        months = siege.siege_days / 30
        full = siege.fort_level * MAX_ARTILLERY_BONUS
        parts.append(
            f"a level {siege.fort_level} fort: about {months:.0f} months with "
            f"{siege.artillery} artillery (+{siege.artillery_bonus}); {full} artillery "
            "regiments give the full +5"
        )
        if siege.general_siege:
            parts.append(f"your general's siege skill adds +{siege.general_siege}")
        if siege.status or siege.breaches:
            parts.append(
                f"the siege is under way: status +{siege.status}, {siege.breaches} breaches"
            )
        if siege.blockade_days is not None and siege.blockade_days < siege.siege_days:
            parts.append(
                f"blockade its coast with a fleet: about {siege.blockade_days / 30:.0f} months"
            )
    if siege.over_supply:
        parts.append(
            f"supply limit about {int(siege.supply or 0)} regiments, your army {siege.army_size}: "
            "split it or it loses men to attrition"
        )
    return "".join(f"; {p}" for p in parts)


def _moves(army: tuple[str, int], short: bool = False) -> str:
    """``send Main (3 moves away)``, or ``Main is already there``."""
    name, moves = army
    if moves == 0:
        return f"{name}, already there" if short else f"{name} is already there"
    unit = "move" if moves == 1 else "moves"
    return f"{name}, {moves} {unit}" if short else f"send {name} ({moves} {unit} away)"


def _army(campaign: Campaign, army: Army) -> str:
    where = _name(campaign, army.location)
    return f"{army.name} ({campaign.name(army.tag)}), {army.size} regiments in {where}"


def _name(campaign: Campaign, province: int | None) -> str:
    if province is None:
        return "?"
    data = campaign.province(province) or {}
    return f"{data.get('name') or campaign.loc.province(str(province))} ({province})"
