"""Armies: where each one is, what it holds, and the enemy's at war (D-071).

What the autonomous mode needs before it moves troops: every land army of a country
with its location (the province's name, owner and controller), its regiments by
category, average strength and morale, its general and where it is marching; the
regiments being recruited in its provinces; and, at war, the enemies' armies.

From the save: ``army`` blocks (``location``, ``regiment`` with ``type``, ``morale`` and
``strength`` when not full, ``leader``, ``path`` while marching), armies carried by fleets
included; ``military_construction`` in a province while a regiment is recruited there.
The save holds every army, so enemy armies are listed even where the game's fog of war
would hide them on the player's screen.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from chancellor.context.campaign import Campaign, as_list, land_armies
from chancellor.context.power import _person
from chancellor.save.parser import get_all

CATEGORIES = ("infantry", "cavalry", "artillery")


@dataclass
class Army:
    """One land army.

    Attributes:
        id: The army's id in the save (``army={ id={ id=… } }``).
        name: Its name, as the game shows it.
        tag: The country it belongs to.
        location: The province id it stands in (``None`` if unknown).
        regiments: Category (``infantry``, ``cavalry``, ``artillery``, ``other``) → count.
        strength: Average regiment strength, 0 to 1 (a full regiment is 1000 men).
        morale: Average regiment morale.
        general: The general's name, if it has one.
        general_siege: The general's siege skill (pips), 0 without one.
        general_maneuver: The general's maneuver, which lowers the army's supply weight.
        marching_to: The last province of its path while it marches.
        path: The provinces still ahead while it marches, in order (the save's ``path``;
            the first is the next one, ``movement_progress`` of the way there).
        at_sea: Whether a fleet carries it.
    """

    id: int | None
    name: str
    tag: str
    location: int | None
    regiments: dict[str, int] = field(default_factory=dict)
    strength: float = 1.0
    morale: float = 0.0
    general: str | None = None
    general_siege: int = 0
    general_maneuver: int = 0
    marching_to: int | None = None
    path: list[int] = field(default_factory=list)
    at_sea: bool = False

    @property
    def size(self) -> int:
        """How many regiments it has."""
        return sum(self.regiments.values())

    @property
    def men(self) -> int:
        """Its men, from the regiments and their strength."""
        return round(self.size * self.strength * 1000)


@dataclass
class Recruiting:
    """A regiment being recruited: where, which type, and when it is ready."""

    province: int
    unit: str
    ready_on: str


def armies_of(campaign: Campaign, tag: str, kinds: dict[str, str] | None = None) -> list[Army]:
    """Every land army of a country, largest first.

    Args:
        campaign: The loaded save.
        tag: The country.
        kinds: Unit type → category, from the game files; without them the country's
            current ``sub_unit`` types are recognised and the rest count as ``other``.
    """
    country = campaign.country(tag) or {}
    known = dict(kinds or {})
    sub_units = country.get("sub_unit") or {}
    if isinstance(sub_units, dict):
        for category in CATEGORIES:
            if isinstance(sub_units.get(category), str):
                known.setdefault(sub_units[category], category)
    at_sea = {
        id(a)
        for navy in get_all(country, "navy")
        if isinstance(navy, dict)
        for a in get_all(navy, "army")
        if isinstance(a, dict)
    }
    armies = []
    for block in land_armies(country):
        regiments = [r for r in get_all(block, "regiment") if isinstance(r, dict)]
        counts = {c: 0 for c in CATEGORIES}
        for regiment in regiments:
            category = known.get(str(regiment.get("type")), "other")
            category = category if category in CATEGORIES else "other"
            counts[category] = counts.get(category, 0) + 1
        strengths = [_number(r.get("strength"), 1.0) for r in regiments]
        morales = [_number(r.get("morale"), 0.0) for r in regiments]
        leader = _person(country, block.get("leader"), ("leader",))
        path = [p for p in as_list(block.get("path")) if isinstance(p, int)]
        armies.append(
            Army(
                id=_ref(block.get("id")),
                name=str(block.get("name") or "?"),
                tag=tag,
                location=block.get("location") if isinstance(block.get("location"), int) else None,
                regiments={k: v for k, v in counts.items() if v},
                strength=sum(strengths) / len(strengths) if strengths else 0.0,
                morale=sum(morales) / len(morales) if morales else 0.0,
                general=str(leader.get("name")) if leader else None,
                general_siege=int(_number(leader.get("siege"), 0.0)) if leader else 0,
                general_maneuver=int(_number(leader.get("maneuver"), 0.0)) if leader else 0,
                marching_to=path[-1] if path else None,
                path=path,
                at_sea=id(block) in at_sea,
            )
        )
    return sorted(armies, key=lambda a: -a.size)


def recruiting(campaign: Campaign, tag: str) -> list[Recruiting]:
    """Regiments being recruited in the country's provinces."""
    country = campaign.country(tag) or {}
    found = []
    for province in as_list(country.get("owned_provinces")):
        data = campaign.province(province) or {}
        for job in get_all(data, "military_construction"):
            if isinstance(job, dict) and job.get("country", tag) == tag:
                found.append(
                    Recruiting(int(province), str(job.get("type", "?")), str(job.get("date", "?")))
                )
    return found


def find_army(armies: list[Army], query: str) -> Army | None:
    """An army by its id or its name (exact, then partial, ignoring case)."""
    text = query.strip().lower()
    for army in armies:
        if str(army.id) == text or army.name.lower() == text:
            return army
    matches = [a for a in armies if text and text in a.name.lower()]
    return matches[0] if len(matches) == 1 else None


def enemies_at_war(campaign: Campaign, tag: str) -> list[str]:
    """The countries on the other side of the country's wars."""
    enemies: list[str] = []
    for war in campaign.wars_of(tag):
        attackers, defenders = as_list(war.get("attackers")), as_list(war.get("defenders"))
        theirs = defenders if tag in attackers else attackers
        enemies += [t for t in theirs if isinstance(t, str) and t not in enemies]
    return enemies


def render_armies(
    campaign: Campaign, tag: str, kinds: dict[str, str] | None = None, *, enemies: bool = True
) -> str:
    """Markdown for ``get_armies``: the country's armies, recruits, and its enemies'."""
    armies = armies_of(campaign, tag, kinds)
    lines = [f"# Armies of {campaign.label(tag)} (save of {campaign.date})", ""]
    if not armies:
        lines.append("No land armies.")
    for army in armies:
        lines.append(_army_line(campaign, army))
    jobs = recruiting(campaign, tag)
    if jobs:
        lines += ["", "## Being recruited", ""]
        lines += [
            f"- {j.unit} in {_place(campaign, j.province)}, ready on {j.ready_on}" for j in jobs
        ]
    if enemies:
        foes = enemies_at_war(campaign, tag)
        if foes:
            lines += ["", "## Enemy armies (at war)", ""]
            for foe in foes:
                theirs = armies_of(campaign, foe, kinds)
                total = sum(a.size for a in theirs)
                lines.append(f"### {campaign.label(foe)}: {len(theirs)} armies, {total} regiments")
                lines += [_army_line(campaign, a) for a in theirs[:8]]
                if len(theirs) > 8:
                    lines.append(f"- … and {len(theirs) - 8} smaller armies")
            lines += [
                "",
                "_The save holds every army: some of these may be hidden by the fog of war on "
                "the player's screen._",
            ]
    lines += [
        "",
        "_To move an army: prepare_action move_army with the army (name or id) and the "
        "destination province id; the game finds the path._",
    ]
    return "\n".join(lines) + "\n"


def _army_line(campaign: Campaign, army: Army) -> str:
    parts = ", ".join(f"{n} {k}" for k, n in army.regiments.items()) or "no regiments"
    where = _place(campaign, army.location) if army.location is not None else "?"
    line = (
        f"- **{army.name}** (id {army.id}): {parts}; {army.men:,} men "
        f"({army.strength:.0%} strength), morale {army.morale:.1f}; in {where}"
    )
    if army.at_sea:
        line += ", at sea (carried by a fleet)"
    if army.marching_to is not None:
        line += f"; marching to {_place(campaign, army.marching_to)}"
        if len(army.path) > 1:
            line += f", {len(army.path)} provinces away, next {_short(campaign, army.path[0])}"
    if army.general:
        line += f"; general {army.general}"
    return line


def _place(campaign: Campaign, province: int) -> str:
    data = campaign.province(province) or {}
    name = str(data.get("name") or campaign.loc.province(str(province)))
    owner, controller = data.get("owner"), data.get("controller")
    text = f"{name} ({province}"
    if isinstance(owner, str):
        text += f", {campaign.name(owner)}'s"
        if isinstance(controller, str) and controller != owner:
            text += f", held by {campaign.name(controller)}"
    return text + ")"


def _short(campaign: Campaign, province: int) -> str:
    data = campaign.province(province) or {}
    return str(data.get("name") or campaign.loc.province(str(province)))


def _ref(value: Any) -> int | None:
    inner = value.get("id") if isinstance(value, dict) else value
    return inner if isinstance(inner, int) else None


def _number(value: Any, default: float) -> float:
    return (
        float(value) if isinstance(value, int | float) and not isinstance(value, bool) else default
    )
