"""War feasibility check: who would fight on each side, and how strong each side is.

Answers "should I declare war on X?" with data the save actually contains: the target's
allies, subjects, overlord, guarantors, the Holy Roman Emperor and any coalition against
the attacker, plus the attacker's own allies and subjects. Each participant gets a
likelihood of joining, because EU4's AI can refuse calls to arms.

The result is structured (:class:`WarCheck`) so the chat agent can use it as a tool;
:func:`render_war_check` turns it into Markdown for the CLI.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from chancellor.context.campaign import Campaign, Grievance, Truce, as_list, count_regiments
from chancellor.context.wars import war_reports, war_score
from chancellor.live.casus_belli import CasusBelliLookup, describe_against
from chancellor.save.parser import get_all

Likelihood = Literal["certain", "likely", "possible", "unlikely"]
_LIKELIHOOD_ORDER = {"certain": 0, "likely": 1, "possible": 2, "unlikely": 3}

RiskLevel = Literal["low", "medium", "high"]

# common/defines.lua (1.37): AE_COALITION_THRESHOLD = -50, the AE opinion at which a
# country can join a coalition. AE decays by 2 a year at base (see summarizer).
COALITION_AE = 50.0
AE_YEARLY_DECAY = 2.0
# A conquest usually adds tens of AE to the target and its neighbours, so countries
# this far below the threshold can cross it in a single war.
NEAR_COALITION_AE = 35.0
# Neighbours at the threshold that make the risk high on their own.
_HIGH_RISK_NEIGHBOURS = 3
# An ally's answer to a call to arms (D-095): the AI sums these factors (the wiki's
# "Calling the AI into wars", 1.30) and joins above zero. A blocker is -1000.
CTA_LIKELY = 0.0  # from this score an ally is counted on (the AI joins above zero)
CTA_POSSIBLE = -20.0  # below this it is unlikely to come
CTA_BLOCKED = -1000.0
STABILITY_HIT = -50.0  # the wiki: -50 a point of stability the call would cost (D-116)
LOW_MANPOWER = 0.25  # below this share of its maximum manpower an ally is short of men
WEAK_SIDE = 0.5  # the caller's side under half the enemy's regiments: poor odds
STRONG_SIDE = 2.0  # over twice: good odds
# A distant war, fitted to the game's window (D-109): Brandenburg, 126 map pixels from
# France's nearest province, -21; the Mamluks, 325 pixels, -244; Spain and the
# Palatinate, bordering it, nothing.
DISTANT_FROM = 107.0
DISTANT_PER_PIXEL = 1.12
_CALLER_ATTITUDE = {  # the ally's attitude towards the caller
    True: {"attitude_hostile": -20, "attitude_threatened": -20},  # defensive call
    False: {"attitude_defensive": -30, "attitude_threatened": -120, "attitude_hostile": -150},
}
_ENEMY_ATTITUDE = {  # the ally's attitude towards the enemy
    True: {"attitude_friendly": -20},
    False: {
        "attitude_rivalry": 40,
        "attitude_hostile": 20,
        "attitude_threatened": -40,
        "attitude_friendly": -60,
    },
}

# Subject types with `joins_overlords_wars = no` in common/subject_types (game 1.37).
# Every other type inherits `joins_overlords_wars = yes` from the default.
_NON_JOINING_SUBJECTS = {
    "tributary_state",
    "nahuatl_tributary",
    "eyalet",
    "trade_protectorate",
    "cultural_sphere_of_influence_subject",
}

# Tributaries are not defended like the rest: their overlord is asked, and may refuse.
_TRIBUTARIES = {"tributary_state", "nahuatl_tributary"}


@dataclass
class Participant:
    """A country that would (or might) fight in the war.

    Attributes:
        tag: Country tag.
        name: Display name.
        roles: Why it is involved, e.g. ``["ally"]`` or ``["guarantor", "coalition member"]``.
        likelihood: How likely it is to actually join.
        regiments: Land regiments currently raised.
        manpower: Available manpower, in thousands.
        max_manpower: Maximum manpower, in thousands.
        development: Total development.
        mil_tech: Military technology level.
        current_wars: Names of wars the country is already fighting.
    """

    tag: str
    name: str
    roles: list[str]
    likelihood: Likelihood
    regiments: int
    manpower: float
    max_manpower: float
    development: float
    mil_tech: int | None
    current_wars: list[str] = field(default_factory=list)


@dataclass
class SideTotals:
    """Aggregated strength of one side for a given set of likelihoods."""

    regiments: int
    manpower: float
    countries: int


@dataclass
class CoalitionRisk:
    """How close a war on the target brings the attacker to a coalition.

    Conquering land adds aggressive expansion (AE) mostly to the target and the countries
    around it, so the risk is read from the AE they already hold against the attacker.
    The attacker's own subjects and allies are left out: they cannot join a coalition
    against it. The AE a peace deal would add is not estimated.

    Attributes:
        level: ``"high"`` when the target is already at the coalition threshold or
            several neighbours are; ``"medium"`` when the target is close to it or one
            neighbour is at it; ``"low"`` otherwise.
        target_ae: AE the target holds against the attacker (0 if none).
        neighbours: The target's neighbours holding AE against the attacker, highest
            first.
        at_threshold: Countries in the world at or above the threshold (50).
        in_coalition: Whether a coalition against the attacker already exists.
    """

    level: RiskLevel
    target_ae: float
    neighbours: list[Grievance]
    at_threshold: int
    in_coalition: bool

    @property
    def neighbours_at_threshold(self) -> list[Grievance]:
        """Neighbours of the target that can already join a coalition."""
        return [g for g in self.neighbours if g.value >= COALITION_AE]

    @property
    def neighbours_near_threshold(self) -> list[Grievance]:
        """Neighbours a single war could push over the threshold."""
        return [g for g in self.neighbours if NEAR_COALITION_AE <= g.value < COALITION_AE]

    @property
    def years_below_threshold(self) -> int | None:
        """Years until the target's AE decays below the threshold at the base rate."""
        if self.target_ae < COALITION_AE:
            return None
        return int((self.target_ae - COALITION_AE) // AE_YEARLY_DECAY) + 1


@dataclass
class WarCheck:
    """Expected participants and strength of a hypothetical war.

    Attributes:
        attacker: Tag of the country declaring war.
        target: Tag of the country being attacked.
        date: Save date.
        attackers: Attacker and countries that would join it.
        defenders: Target and countries that would defend it.
        neutral: Countries tied to both sides, unlikely to join either.
        notes: Extra facts worth considering (ongoing wars, HRE, coalitions, truces).
        truce: The truce between attacker and target, if any: declaring war breaks it.
        allied_defenders: The attacker's allies that are bound to defend the target (its
            overlord, subjects or coalition), so the war would turn them into enemies.
        coalition_risk: How close conquering from the target brings a coalition.
    """

    attacker: str
    target: str
    date: str
    attackers: list[Participant]
    defenders: list[Participant]
    neutral: list[Participant]
    notes: list[str]
    truce: Truce | None = None
    allied_defenders: list[str] = field(default_factory=list)
    coalition_risk: CoalitionRisk | None = None

    def totals(self, side: Literal["attackers", "defenders"], worst_case: bool) -> SideTotals:
        """Sum the strength of one side.

        Args:
            side: ``"attackers"`` or ``"defenders"``.
            worst_case: Include ``possible`` participants (otherwise only certain/likely).
        """
        members = [
            p for p in getattr(self, side) if worst_case or p.likelihood in ("certain", "likely")
        ]
        return SideTotals(
            regiments=sum(p.regiments for p in members),
            manpower=sum(p.manpower for p in members),
            countries=len(members),
        )


def check_war(
    campaign: Campaign,
    target: str,
    attacker: str | None = None,
    *,
    reputation: Callable[[str], float | None] | None = None,
    distance: Callable[[str, str], float | None] | None = None,
) -> WarCheck:
    """Work out who would fight if ``attacker`` declared war on ``target``.

    Args:
        campaign: The loaded save.
        target: Tag of the country to attack.
        attacker: Tag of the attacking country. Defaults to the player.
        reputation: A country's diplomatic reputation, for allies' calls to arms (D-109).
        distance: Map pixels between two countries' nearest provinces, for a distant war.

    Returns:
        The expected participants and notes.

    Raises:
        KeyError: If either country is not in the save.
        ValueError: If attacker and target are the same country.
    """
    attacker = attacker or campaign.player
    if attacker == target:
        raise ValueError("A country cannot declare war on itself")
    att = campaign.country(attacker)
    tgt = campaign.country(target)
    if att is None or tgt is None:
        raise KeyError(f"{attacker if att is None else target} is not in the save")

    defenders: dict[str, tuple[list[str], Likelihood]] = {}
    attackers: dict[str, tuple[list[str], Likelihood]] = {}

    def add(side: dict[str, tuple[list[str], Likelihood]], tag: str, role: str, how: Likelihood):
        # The two belligerents can only ever be on their own side.
        if (side is defenders and tag == attacker) or (side is attackers and tag == target):
            return
        if tag in side:
            roles, current = side[tag]
            roles.append(role)
            if _LIKELIHOOD_ORDER[how] < _LIKELIHOOD_ORDER[current]:
                side[tag] = (roles, how)
        else:
            side[tag] = ([role], how)

    # Defending side.
    add(defenders, target, "target", "certain")
    overlord = tgt.get("overlord")
    if isinstance(overlord, str) and overlord != attacker:
        tributary = campaign.subject_type(overlord, target) in _TRIBUTARIES
        joins: Likelihood = "possible" if tributary else "certain"
        add(defenders, overlord, "overlord", joins)
        if joins == "certain":  # the overlord leads the defence and calls its own (D-123)
            lord = campaign.country(overlord) or {}
            for subject in as_list(lord.get("subjects")):
                if subject == target:
                    continue
                kind = campaign.subject_type(overlord, subject) or "subject"
                role = f"{campaign.name(overlord)}'s subject ({campaign.subject_type_name(kind)})"
                add(defenders, subject, role, _subject_likelihood(kind))
            for ally in as_list(lord.get("allies")):
                role, how = _ally(campaign, ally, overlord, attacker, True, reputation, distance)
                add(defenders, ally, f"{campaign.name(overlord)}'s {role}", how)
    for subject in as_list(tgt.get("subjects")):
        kind = campaign.subject_type(target, subject) or "subject"
        add(
            defenders,
            subject,
            f"subject ({campaign.subject_type_name(kind)})",
            _subject_likelihood(kind),
        )
    if target in _coalition(att):
        for member in _coalition(att):
            add(defenders, member, "coalition member", "certain")
    for ally in as_list(tgt.get("allies")):
        add(defenders, ally, *_ally(campaign, ally, target, attacker, True, reputation, distance))
    for guarantor in campaign.guarantors_of(target):
        add(defenders, guarantor, "guarantor", "possible")
    emperor = campaign.emperor
    hre_target = campaign.in_hre(target)
    if (
        emperor
        and emperor not in (target, attacker)
        and hre_target
        and not campaign.in_hre(attacker)
    ):
        add(defenders, emperor, "Holy Roman Emperor", "possible")

    # Attacking side.
    add(attackers, attacker, "attacker", "certain")
    for subject in as_list(att.get("subjects")):
        if subject == target:
            continue
        kind = campaign.subject_type(attacker, subject) or "subject"
        add(
            attackers,
            subject,
            f"subject ({campaign.subject_type_name(kind)})",
            _subject_likelihood(kind),
        )
    for ally in as_list(att.get("allies")):
        add(attackers, ally, *_ally(campaign, ally, attacker, target, False, reputation, distance))

    # Countries on both lists will not fight their own ally; treat them as neutral,
    # unless they are bound to one side (the target itself, subjects, coalition).
    neutral: dict[str, tuple[list[str], Likelihood]] = {}
    for tag in list(attackers):
        if tag in defenders and tag not in (attacker, target):
            att_roles, _ = attackers[tag]
            def_roles, def_how = defenders[tag]
            if def_how == "certain":
                del attackers[tag]
            elif att_roles[0].startswith("subject"):
                del defenders[tag]
            else:
                neutral[tag] = ([*att_roles, *def_roles], "possible")
                del attackers[tag]
                del defenders[tag]

    notes = _notes(campaign, attacker, target, hre_target)

    def build(side: dict[str, tuple[list[str], Likelihood]]) -> list[Participant]:
        people = [
            _participant(campaign, tag, roles, how)
            for tag, (roles, how) in side.items()
            if campaign.exists(tag)
        ]
        return sorted(people, key=lambda p: (_LIKELIHOOD_ORDER[p.likelihood], -p.regiments))

    attacking, defending = build(attackers), build(defenders)
    allied = set(as_list(att.get("allies")))
    turned = [p for p in defending if p.tag in allied and p.tag != target]
    for person in turned:
        notes.append(
            f"{person.name} ({person.tag}) is allied with {campaign.name(attacker)} but would "
            f"defend {campaign.name(target)} ({', '.join(person.roles)}): this war turns an ally "
            "into an enemy and ends the alliance."
        )
    notes += _participant_truces(campaign, attacker, target, attacking, defending)
    return WarCheck(
        attacker=attacker,
        target=target,
        date=campaign.date,
        attackers=attacking,
        defenders=defending,
        neutral=build(neutral),
        notes=notes,
        truce=campaign.truce(attacker, target),
        allied_defenders=[p.tag for p in turned],
        coalition_risk=coalition_risk(campaign, attacker, target),
    )


def coalition_risk(campaign: Campaign, attacker: str, target: str) -> CoalitionRisk:
    """Read the coalition risk of taking land from ``target``; see :class:`CoalitionRisk`.

    Args:
        campaign: The loaded save.
        attacker: The country that would conquer.
        target: The country losing land.
    """
    att = campaign.country(attacker) or {}
    friends = {*as_list(att.get("subjects")), *as_list(att.get("allies")), attacker}
    grievances = {
        g.tag: g for g in campaign.aggressive_expansion_towards(attacker) if g.tag not in friends
    }
    target_ae = grievances[target].value if target in grievances else 0.0
    around = {str(t) for t in as_list((campaign.country(target) or {}).get("neighbours"))}
    neighbours = sorted(
        (g for tag, g in grievances.items() if tag in around and tag != target),
        key=lambda g: -g.value,
    )
    at_threshold = sum(1 for g in grievances.values() if g.value >= COALITION_AE)
    risk = CoalitionRisk(
        level="low",
        target_ae=target_ae,
        neighbours=neighbours,
        at_threshold=at_threshold,
        in_coalition=bool(_coalition(att)),
    )
    hot = len(risk.neighbours_at_threshold)
    if target_ae >= COALITION_AE or hot >= _HIGH_RISK_NEIGHBOURS:
        risk.level = "high"
    elif target_ae >= NEAR_COALITION_AE or hot or len(risk.neighbours_near_threshold) >= 2:
        risk.level = "medium"
    return risk


def describe_coalition_risk(campaign: Campaign, risk: CoalitionRisk, attacker: str) -> str:
    """One paragraph on the coalition risk, e.g. for the war check's Markdown."""
    target_part = (
        f"the target holds {int(risk.target_ae)} AE against {campaign.name(attacker)}"
        if risk.target_ae
        else "the target holds no AE against you"
    )
    if risk.years_below_threshold:
        target_part += (
            f" (at or above the coalition threshold of {COALITION_AE:.0f}; about "
            f"{risk.years_below_threshold} years to fall below it at the base decay)"
        )
    hot = risk.neighbours_at_threshold
    near = risk.neighbours_near_threshold
    parts = [f"**{risk.level.capitalize()}**: {target_part}"]
    if hot:
        parts.append(
            f"{len(hot)} of its neighbours {'is' if len(hot) == 1 else 'are'} already at "
            f"{COALITION_AE:.0f}+ ({_grievance_list(campaign, hot)})"
        )
    if near:
        parts.append(
            f"{len(near)} {'more ' if hot else ''}"
            f"{'neighbour is' if len(near) == 1 else 'neighbours are'} at "
            f"{NEAR_COALITION_AE:.0f}-{COALITION_AE:.0f}, where one war can push "
            f"{'it' if len(near) == 1 else 'them'} over ({_grievance_list(campaign, near)})"
        )
    text = "; ".join(parts) + "."
    text += (
        f" Worldwide, {risk.at_threshold} countries that are not your allies or subjects "
        f"are at {COALITION_AE:.0f}+ AE"
    )
    exists = (
        "; a coalition against you already exists."
        if risk.in_coalition
        else (" and no coalition exists yet.")
    )
    return text + exists


def _grievance_list(campaign: Campaign, grievances: list[Grievance], limit: int = 6) -> str:
    shown = ", ".join(f"{campaign.name(g.tag)} {int(g.value)}" for g in grievances[:limit])
    return shown + (f" and {len(grievances) - limit} more" if len(grievances) > limit else "")


def render_war_check(
    campaign: Campaign,
    check: WarCheck,
    casus_belli: CasusBelliLookup | None = None,
    qualities: dict[str, Any] | None = None,
    live: Any = None,
) -> str:
    """Render a :class:`WarCheck` as Markdown.

    Args:
        campaign: The loaded save.
        check: The war check.
        casus_belli: The probe mod's casus belli check (D-051); shown when the player is
            the attacker. ``None`` leaves casus belli out, as before the mod.
        qualities: Each participant's military quality (D-092), to weigh the balance by
            what a regiment is worth; ``None`` without the game files.
        live: The probe mod's war score, for a war already being fought (D-102).
    """
    lines = [
        f"# War check: {campaign.label(check.attacker)} vs {campaign.label(check.target)}, "
        f"{check.date}",
        "",
        "Who would fight if "
        f"{campaign.name(check.attacker)} declared war on {campaign.name(check.target)} today.",
        "",
    ]
    if check.truce:
        lines += [f"**{_truce_warning(campaign, check)}**", ""]
    fighting = war_reports(campaign, check.attacker)  # already fighting it (D-102)
    mine = live if check.attacker == campaign.player else None  # the mod logs the player's
    for war in fighting:
        if check.target in war.their_side:
            score, source = war_score(campaign, war, mine, len(fighting))
            scored = (
                f"war score {score:+g} ({source})" if score is not None else "war score unknown"
            )
            lines += [
                f"**Already at war** with {campaign.name(check.target)} in {war.name}: "
                f"{scored}; get_war_plan says what to do in it.",
                "",
            ]
    lookup = casus_belli if check.attacker == campaign.player else None
    player_attacks = lookup is not None
    if lookup is not None and lookup.data is not None:
        lines += [
            f"**Casus belli:** {describe_against(campaign, lookup.data, check.target)} "
            f"({lookup.data.origin}; a subject's casus belli can be used by its overlord).",
            "",
        ]
    elif lookup is not None:
        lines += [f"**Casus belli:** unknown. {lookup.reason}", ""]
    lines += [
        "## Balance of forces",
        "",
        "| Side | Countries | Regiments | Manpower | Worst case regiments | Worst case manpower |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for side, label in (("attackers", "Attackers"), ("defenders", "Defenders")):
        expected = check.totals(side, worst_case=False)  # type: ignore[arg-type]
        worst = check.totals(side, worst_case=True)  # type: ignore[arg-type]
        lines.append(
            f"| {label} | {expected.countries} | {expected.regiments} "
            f"| {_k(expected.manpower)} | {worst.regiments} | {_k(worst.manpower)} |"
        )
    lines += [
        "",
        "Expected counts certain and likely participants; worst case adds possible ones.",
    ]
    if qualities:
        lines += ["", *_quality_section(campaign, check, qualities)]
    if check.coalition_risk:
        lines += [
            "",
            "## Coalition risk",
            "",
            "Taking land adds aggressive expansion (AE), mostly to the target and its "
            "neighbours; at 50 they can join a coalition. What a conquest would add is "
            "estimated below, when the game files are available.",
            "",
            describe_coalition_risk(campaign, check.coalition_risk, check.attacker),
        ]
    lines += [
        "",
        "## Defenders",
        "",
        *_table(check.defenders),
        "",
        "## Attackers",
        "",
        *_table(check.attackers),
    ]
    if check.neutral:
        lines += [
            "",
            "## Tied to both sides",
            "",
            "These countries have obligations to both sides and would most likely stay out.",
            "",
            *_table(check.neutral),
        ]
    if check.notes:
        lines += ["", "## Notes", "", *(f"- {note}" for note in check.notes)]
    lines += [
        "",
        "_Likelihoods are estimates. Allies can refuse a call to arms, and guarantors and the "
        "Emperor decide case by case. War score is not checked"
        + ("" if player_attacks else ", nor the casus belli")
        + "; truce end dates are estimates._",
    ]
    return "\n".join(lines) + "\n"


# --- helpers ---------------------------------------------------------------------------


def _quality_section(campaign: Campaign, check: WarCheck, qualities: dict[str, Any]) -> list[str]:
    """Military quality (D-092): what each regiment is worth, and the balance it gives."""
    from chancellor.context.military import describe, side_strength  # noqa: PLC0415

    lines = ["## Military quality", ""]
    shown = [p for p in (*check.attackers, *check.defenders) if p.tag in qualities and p.regiments]
    for p in sorted(shown, key=lambda p: -p.regiments)[:8]:
        quality = qualities[p.tag]
        lines.append(
            f"- **{campaign.name(p.tag)}** (strength {quality.strength:.2f} a regiment): "
            f"{describe(quality)}"
        )
    balance = []
    for side, worst in (("attackers", False), ("defenders", True)):
        members = [
            p
            for p in getattr(check, side)
            if p.tag in qualities
            and p.regiments
            and (worst or p.likelihood in ("certain", "likely"))
        ]
        strength = side_strength(
            [qualities[p.tag] for p in members], [p.regiments for p in members]
        )
        balance.append(sum(p.regiments for p in members) * strength)
    if balance[1]:
        lines += [
            "",
            f"Weighed by quality, the attackers' expected force against the defenders' worst "
            f"case is **{balance[0] / balance[1]:.1f} to 1** (regiments × strength). Strength "
            "multiplies discipline, morale, fire and shock damage, unit power, unit pips, the "
            "damage taken and the best general (reforms, privileges, ages and religion "
            "included); terrain is not counted.",
        ]
    return lines


def _coalition(country: dict) -> list[str]:
    """Coalition members against ``country``; saves repeat the key once per member."""
    members: list[str] = []
    for value in get_all(country, "coalition_against_us"):
        members.extend(as_list(value))
    return members


@dataclass
class CallToArms:
    """How an AI ally would answer a call to arms (D-095).

    Attributes:
        score: The sum of the factors; the AI joins above zero.
        factors: ``(what, points)`` for each factor that counts, largest first.
    """

    score: float
    factors: list[tuple[str, float]]
    notes: list[str] = field(default_factory=list)  # weighed by the AI, not scored (D-116)

    @property
    def likelihood(self) -> Likelihood:
        """``likely`` from :data:`CTA_LIKELY`, ``unlikely`` below :data:`CTA_POSSIBLE`."""
        if self.score >= CTA_LIKELY:
            return "likely"
        return "possible" if self.score >= CTA_POSSIBLE else "unlikely"

    def describe(self, top: int = 3) -> str:
        """``+35: rivalry towards Polonia +40, ...`` with the largest factors."""
        parts = [f"{what} {points:+.0f}" for what, points in self.factors[:top]]
        text = f"{self.score:+.0f}" + (f": {', '.join(parts)}" if parts else "")
        return text + "".join(f"; {note}" for note in self.notes)


def call_to_arms(
    campaign: Campaign,
    ally: str,
    caller: str,
    enemy: str,
    defensive: bool,
    *,
    reputation: float | None = None,
    distance: float | None = None,
    odds: tuple[int, int] | None = None,
) -> CallToArms:
    """Score ``ally``'s answer to ``caller``'s call to arms against ``enemy``.

    The factors as the 1.37 declare-war window lists them (D-095, checked in the game in
    D-109): the caller's diplomatic reputation (+5 a point), trust (on offense),
    attitudes towards the caller and the enemy, a defensive war, a truce or an alliance
    with the enemy or another war (-1000 each), war exhaustion (-5 a point), debt (-2.5
    a month of income) and a distant war; a stability hit, -50 a point (the wiki's
    figure), when accepting breaks the ally's royal marriage with the enemy (D-116).
    The game also weighs the odds and the ally's manpower, with no figure the files or
    the wiki give: they are notes, not points.

    Args:
        campaign: The loaded save.
        ally: The ally called.
        caller: The country calling.
        enemy: The war's enemy.
        defensive: Whether the caller defends.
        reputation: The caller's diplomatic reputation, when known (game files).
        distance: Map pixels between the ally's and the enemy's nearest provinces, when
            known (the map files).
        odds: Regiments of the caller and its subjects against the enemy's, if known.
    """
    factors: list[tuple[str, float]] = []
    notes: list[str] = []
    ally_country = campaign.country(ally) or {}
    if reputation:
        factors.append(
            (f"{campaign.name(caller)}'s diplomatic reputation {reputation:+.1f}", 5.0 * reputation)
        )
    if distance is not None and distance > DISTANT_FROM:
        factors.append(("a distant war", -DISTANT_PER_PIXEL * (distance - DISTANT_FROM)))
    if defensive:
        factors.append(("a defensive war", 30.0))
    else:
        trust = campaign.trust(ally, caller)
        trust = 50.0 if trust is None else trust
        if trust != 50.0:
            factors.append((f"trust {trust:.0f}", trust - 50.0))
    relations = ally_country.get("active_relations") or {}
    for other, table in (
        (caller, _CALLER_ATTITUDE[defensive]),
        (enemy, _ENEMY_ATTITUDE[defensive]),
    ):
        relation = relations.get(other) if isinstance(relations, dict) else None
        attitude = relation.get("attitude") if isinstance(relation, dict) else None
        if attitude in table:
            name = str(attitude).removeprefix("attitude_")
            factors.append((f"{name} towards {campaign.name(other)}", float(table[attitude])))
    if campaign.truce(ally, enemy) is not None:
        factors.append((f"a truce with {campaign.name(enemy)}", CTA_BLOCKED))
    if not defensive and enemy in as_list(ally_country.get("allies")):
        factors.append((f"allied with {campaign.name(enemy)}", CTA_BLOCKED))
    if campaign.wars_of(ally):  # the game showed -1000, not the wiki's -20 (D-109)
        factors.append(("fighting another war", CTA_BLOCKED))
    exhaustion = ally_country.get("war_exhaustion")
    if isinstance(exhaustion, int | float) and exhaustion >= 0.5:
        factors.append((f"war exhaustion {exhaustion:.1f}", -5.0 * exhaustion))
    debt = sum(
        float(loan.get("amount") or 0)
        for loan in get_all(ally_country, "loan")
        if isinstance(loan, dict)
    )
    income = ally_country.get("estimated_monthly_income")
    if debt and isinstance(income, int | float) and income > 0:
        months = debt / income  # -2.5 a month on offense too: Spain, 4 months, -10 (D-109)
        factors.append((f"debt ({months:.0f} months of income)", -2.5 * months))
    if _married(campaign, ally, enemy):
        factors.append(
            (f"a royal marriage with {campaign.name(enemy)} broken (-1 stability)", STABILITY_HIT)
        )
    manpower = ally_country.get("manpower")
    most = ally_country.get("max_manpower")
    known = isinstance(manpower, int | float) and isinstance(most, int | float) and most > 0
    if known and manpower / most < LOW_MANPOWER:
        notes.append(f"its manpower is low ({manpower / most:.0%})")
    if odds is not None and odds[1] > 0:
        ratio = odds[0] / odds[1]
        if ratio < WEAK_SIDE:
            notes.append(f"the odds look poor: {odds[0]} regiments with subjects against {odds[1]}")
        elif ratio > STRONG_SIDE:
            notes.append(f"the odds look good: {odds[0]} regiments against {odds[1]}")
    factors.sort(key=lambda f: -abs(f[1]))
    return CallToArms(round(sum(points for _, points in factors), 1), factors, notes)


def _married(campaign: Campaign, one: str, other: str) -> bool:
    """Whether two countries share a royal marriage."""
    return any(
        {link.get("first"), link.get("second")} == {one, other}
        for link in campaign.active_links("royal_marriage")
    )


def side_regiments(campaign: Campaign, tag: str) -> int:
    """Regiments of a country and of its subjects that always join its wars."""
    country = campaign.country(tag) or {}
    total = count_regiments(country)
    for subject in as_list(country.get("subjects")):
        kind = campaign.subject_type(tag, str(subject)) or "subject"
        if _subject_likelihood(kind) == "certain":
            total += count_regiments(campaign.country(str(subject)) or {})
    return total


def _ally(
    campaign: Campaign,
    ally: str,
    leader: str,
    enemy: str,
    defensive: bool,
    reputation: Callable[[str], float | None] | None = None,
    distance: Callable[[str, str], float | None] | None = None,
) -> tuple[str, Likelihood]:
    """Role and likelihood of an ally answering ``leader``'s call to arms (D-095)."""
    answer = call_to_arms(
        campaign,
        ally,
        leader,
        enemy,
        defensive,
        reputation=reputation(leader) if reputation else None,
        distance=distance(ally, enemy) if distance else None,
        odds=(side_regiments(campaign, leader), side_regiments(campaign, enemy)),
    )
    return f"ally (call to arms {answer.describe()})", answer.likelihood


def _subject_likelihood(kind: str) -> Likelihood:
    return "possible" if kind in _NON_JOINING_SUBJECTS else "certain"


def _participant(
    campaign: Campaign, tag: str, roles: list[str], likelihood: Likelihood
) -> Participant:
    country = campaign.country(tag) or {}
    tech = country.get("technology") or {}
    return Participant(
        tag=tag,
        name=campaign.name(tag),
        roles=list(dict.fromkeys(roles)),
        likelihood=likelihood,
        regiments=count_regiments(country),
        manpower=float(country.get("manpower") or 0.0),
        max_manpower=float(country.get("max_manpower") or 0.0),
        development=float(country.get("raw_development") or 0.0),
        mil_tech=tech.get("mil_tech") if isinstance(tech, dict) else None,
        current_wars=[str(w.get("name", "?")).strip() for w in campaign.wars_of(tag)],
    )


def _notes(campaign: Campaign, attacker: str, target: str, hre_target: bool) -> list[str]:
    notes = []
    for tag in (target, attacker):
        for war in campaign.wars_of(tag):
            notes.append(
                f"{campaign.label(tag)} is already at war: {str(war.get('name', '?')).strip()}."
            )
    att = campaign.country(attacker) or {}
    if target in _coalition(att):
        size = len(_coalition(att))
        notes.append(
            f"{campaign.label(target)} belongs to a coalition of {size} countries against "
            f"{campaign.name(attacker)}; attacking any member brings in the whole coalition."
        )
    if hre_target:
        emperor = campaign.emperor
        if emperor == attacker:
            notes.append(
                f"{campaign.name(target)} is a member of the Holy Roman Empire and "
                f"{campaign.name(attacker)} is the Emperor: attacking a member hurts imperial "
                "authority."
            )
        elif campaign.in_hre(attacker):
            notes.append(
                "Both countries are inside the Holy Roman Empire: the Emperor is not called "
                "to defend members against other members."
            )
    if target in as_list(att.get("subjects")):
        notes.append(
            f"{campaign.label(target)} is a subject of {campaign.name(attacker)}: subjects "
            "cannot be attacked by their overlord."
        )
    if attacker in as_list((campaign.country(target) or {}).get("subjects")):
        notes.append(
            f"{campaign.name(attacker)} is a subject of {campaign.label(target)}: this would be "
            "an independence war."
        )
    if target in as_list(att.get("allies")):
        notes.append(f"{campaign.label(target)} is currently allied with the attacker.")
    return notes


def _truce_text(truce: Truce) -> str:
    """``since 1475.6.21 (war score 41), ends around 1484.7.28 (estimate)``."""
    parts = []
    if truce.last_war:
        score = f" (war score {truce.warscore})" if truce.warscore is not None else ""
        parts.append(f"since {truce.last_war}{score}")
    parts.append(
        f"ends around {truce.estimated_end} (estimate)" if truce.estimated_end else "end unknown"
    )
    return ", ".join(parts)


def _truce_warning(campaign: Campaign, check: WarCheck) -> str:
    assert check.truce is not None
    return (
        f"Truce: {campaign.name(check.attacker)} and {campaign.name(check.target)} are under a "
        f"truce {_truce_text(check.truce)}. Declaring war now means breaking it."
    )


def _participant_truces(
    campaign: Campaign,
    attacker: str,
    target: str,
    attackers: list[Participant],
    defenders: list[Participant],
) -> list[str]:
    """Notes on participants that have a truce with the leader of the other side."""
    notes = []
    for people, enemy in ((defenders, attacker), (attackers, target)):
        for person in people:
            if person.tag in (attacker, target):
                continue
            truce = campaign.truce(person.tag, enemy)
            if truce:
                notes.append(
                    f"{campaign.label(person.tag)} has a truce with {campaign.name(enemy)}: "
                    f"{_truce_text(truce)}."
                )
    return notes


def _table(people: list[Participant]) -> list[str]:
    rows = [
        "| Country | Role | Joins | Regiments | Manpower | Mil tech | Development | At war |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for p in people:
        rows.append(
            f"| {p.name} ({p.tag}) | {', '.join(p.roles)} | {p.likelihood} | {p.regiments} "
            f"| {_k(p.manpower)} / {_k(p.max_manpower)} | {p.mil_tech if p.mil_tech else '?'} "
            f"| {p.development:.0f} | {len(p.current_wars) or ''} |"
        )
    return rows


def _k(thousands: float) -> str:
    """Format manpower stored in thousands, e.g. ``33.3k``."""
    return f"{thousands:.1f}k"
