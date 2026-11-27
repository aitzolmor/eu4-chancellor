"""What is pending, and when: so the autonomous mode waits exactly as long as needed (D-088).

The pace (D-085) let the game run "two or three months" when the goal only needed time,
a guess. Most of what a run waits for has a date the save gives or a rate that gives one:

* **the goal**: a ``metric`` measure on the treasury or monarch power, reached at this
  month's rate (recurring income less expenses; the power report's monthly gain);
* **constructions**: a building or a regiment in the player's provinces finishes on the
  date the save records (``building_construction``, ``military_construction``);
* **truces** with rivals and neighbours end (estimated, D-017): a war becomes possible;
* **technology**: the next level of each category becomes affordable
  (:func:`chancellor.context.power.months_until_affordable`).

:func:`pending` lists them, soonest first; the pace waits until the first one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from chancellor.context.campaign import Campaign, _date_key, as_list
from chancellor.save.parser import get_all

HORIZON_MONTHS = 24  # nothing further than this is worth waiting for
POWER_METRICS = {"adm_power": "adm", "dip_power": "dip", "mil_power": "mil"}


@dataclass(frozen=True)
class Pending:
    """Something that happens on a date.

    Attributes:
        date: ``YYYY.M.D``.
        what: What happens, in a few words.
        goal: Whether it is the goal being reached.
        months: For the goal, how many months away it is at this rate.
    """

    date: str
    what: str
    goal: bool = False
    months: float = 0.0


def add_months(date: str, months: float) -> str:
    """A game date ``months`` later (fractions as days, 30 a month)."""
    try:
        year, month, day = (int(p) for p in date.split(".")[:3])
    except ValueError:
        return date
    whole = int(months)
    days = round((months - whole) * 30)
    month += whole
    if days:
        day += days
        while day > 28:  # game months are uneven; 28 keeps the date valid
            day -= 28
            month += 1
    year += (month - 1) // 12
    month = (month - 1) % 12 + 1
    return f"{year}.{month}.{day}"


def pending(
    campaign: Campaign,
    tag: str,
    *,
    today: str | None = None,
    goal_conditions: list[dict[str, Any]] | None = None,
    monthly_balance: float | None = None,
    power: Any = None,
    live: dict[str, float] | None = None,
) -> list[Pending]:
    """What happens next for the country, soonest first, within :data:`HORIZON_MONTHS`.

    Args:
        campaign: The loaded save.
        tag: The country.
        today: The game's date now (the probe's when newer than the save).
        goal_conditions: The goal's ``metric`` conditions (``metric``, ``op``, ``value``).
        monthly_balance: Recurring income less expenses, per month.
        power: The country's power report (``chancellor.context.power``).
        live: The probe mod's newer figures (treasury, powers).
    """
    now = today or campaign.date
    found: list[Pending] = []
    found += _goal(campaign, tag, now, goal_conditions or [], monthly_balance, power, live or {})
    found += _constructions(campaign, tag)
    found += _truces(campaign, tag)
    if power is not None:
        found += _technology(now, power)
    limit = _date_key(add_months(now, HORIZON_MONTHS))
    # The goal stays however far it is: "waiting alone will not do" is worth saying.
    found = [
        p
        for p in found
        if _date_key(now) <= _date_key(p.date) and (p.goal or _date_key(p.date) <= limit)
    ]
    return sorted(found, key=lambda p: _date_key(p.date))


def _goal(
    campaign: Campaign,
    tag: str,
    now: str,
    conditions: list[dict[str, Any]],
    balance: float | None,
    power: Any,
    live: dict[str, float],
) -> list[Pending]:
    country = campaign.country(tag) or {}
    found = []
    for condition in conditions:
        metric, op, value = condition.get("metric"), condition.get("op"), condition.get("value")
        if (
            op != ">="
            or not isinstance(value, int | float)
            or condition.get("country")
            not in (
                None,
                "",
                tag,
            )
        ):
            continue
        if metric == "treasury" and balance and balance > 0:
            current = live.get("treasury", float(country.get("treasury") or 0.0))
            rate, unit = balance, "ducats"
        elif metric in POWER_METRICS and power is not None:
            category = POWER_METRICS[metric]
            current = live.get(metric, float(power.points.get(category, 0)))
            rate, unit = power.monthly.get(category, 0.0), f"{category} power"
        else:
            continue
        if current >= value or rate <= 0:
            continue
        months = (value - current) / rate
        found.append(
            Pending(
                add_months(now, min(months, 1200)),
                f"the goal: {value:g} {unit} (now {current:.0f}, +{rate:.1f} a month)",
                goal=True,
                months=months,
            )
        )
    return found


def _constructions(campaign: Campaign, tag: str) -> list[Pending]:
    country = campaign.country(tag) or {}
    found = []
    for province in as_list(country.get("owned_provinces")):
        data = campaign.province(province) or {}
        name = str(data.get("name") or province)
        for key, what in (("building_construction", "a building"), ("military_construction", "")):
            for job in get_all(data, key):
                if not isinstance(job, dict) or not isinstance(job.get("date"), str):
                    continue
                label = what or f"a {job.get('type', 'regiment')} regiment"
                found.append(Pending(job["date"], f"{label} finishes in {name}"))
    return found


def _truces(campaign: Campaign, tag: str) -> list[Pending]:
    country = campaign.country(tag) or {}
    watched = {str(t) for t in as_list(country.get("neighbours"))}
    watched |= {str(r.get("country")) for r in get_all(country, "rival") if isinstance(r, dict)}
    return [
        Pending(
            truce.estimated_end, f"the truce with {campaign.name(truce.other)} ends (estimated)"
        )
        for truce in campaign.truces(tag)
        if truce.estimated_end and truce.other in watched
    ]


def _technology(now: str, power: Any) -> list[Pending]:
    from chancellor.context.power import months_until_affordable  # noqa: PLC0415

    found = []
    for category, tech in power.techs.items():
        months = months_until_affordable(power, category)
        if months:
            found.append(
                Pending(add_months(now, months), f"{category} technology {tech.level} affordable")
            )
    return found


def render_pending(items: list[Pending], shown: int = 4) -> list[str]:
    """Markdown lines: the next few dates."""
    return [f"- {p.date}: {p.what}" for p in items[:shown]]
