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
it takes, or that only a fleet reaches it (D-079). Battles on the way, terrain, supply
limits and fort levels against artillery are not computed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from chancellor.context.armies import Army, armies_of
from chancellor.context.campaign import Campaign, as_list
from chancellor.context.peace import PeaceOptions, ProvinceDemand, peace_options
from chancellor.context.wars import WarReport

BATTLE_ODDS = 1.5  # our regiments to their largest army's for seeking battle
HARSH_WINTER = 2  # a province's ``winter`` from which attrition is worth avoiding
PEACE_AT = 50.0  # from this war score a peace with demands is worth asking for
MAX_SCORE = 100.0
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
    """
    tag = campaign.player
    peace = peace_options(campaign, war, live=live, wars=wars)
    ours = [a for t in war.our_side if campaign.exists(t) for a in armies_of(campaign, t, kinds)]
    mine = [a for a in ours if a.tag == tag]
    theirs = [
        a for t in war.their_side if campaign.exists(t) for a in armies_of(campaign, t, kinds)
    ]
    sieges = _sieges(campaign, war, peace)
    if province_map is not None and province_map.neighbours:
        _distances(province_map, mine, sieges)
    retake = list(war.occupied_by_them)
    covered = _covered(peace)
    plan = WarPlan(war, peace, mine, theirs, sieges, retake, covered)
    plan.advice = _advice(campaign, plan, ours, strengths or {})
    return plan


def _sieges(campaign: Campaign, war: WarReport, peace: PeaceOptions) -> list[SiegeTarget]:
    controllers = campaign.province_controllers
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
                )
            )
    # The war leader's land first: its peace ends the war; then the war goal, forts,
    # claims and cores, development.
    found.sort(
        key=lambda s: (not s.war_goal, not s.leader, not s.fort, not s.claimed, -s.development)
    )
    return found


def _distances(province_map: Any, armies: list[Army], sieges: list[SiegeTarget]) -> None:
    """The player's closest army to each siege by land, or whether only a fleet gets there."""
    reach = {
        a.name: province_map.land_distances(a.location)
        for a in armies
        if a.location is not None and not a.at_sea and a.size
    }
    for siege in sieges:
        found = [
            (moves[siege.province], name)
            for name, moves in reach.items()
            if siege.province in moves
        ]
        if found:
            moves, name = min(found)
            siege.army = (name, moves)
        elif reach:
            siege.by_sea = province_map.coastal(siege.province)


def _covered(peace: PeaceOptions) -> list[ProvinceDemand]:
    """The occupied provinces the war score covers now, war goal and justified first."""
    if peace.score is None or peace.score <= 0:
        return []
    left = min(peace.score, MAX_SCORE)
    taken = []
    for demand in peace.provinces:  # already sorted: war goal, justified, development
        if demand.occupied and demand.cost <= left:
            taken.append(demand)
            left -= demand.cost
    return taken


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
            send = f"; {_moves(first.army)}"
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
                "| # | Province | Owner | Why | Garrison | Dev | Winter | Closest army |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |",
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
                lines.append(
                    f"| {i} | {siege.name} ({siege.province}) | {campaign.name(siege.owner)} "
                    f"| {siege.why} | {garrison} | {siege.development:.0f} | {winter} "
                    f"| {closest} |"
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
            "peace with make_peace. Battles on the way, terrain and supply are not "
            "computed._",
            "",
        ]
    return "\n".join(lines)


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
