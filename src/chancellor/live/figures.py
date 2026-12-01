"""The goal's figures between saves, from what the probe mod logs monthly (D-070).

While Claude plays on its own, the game runs on and the last save falls behind; the
player should not have to save for Claude to see where the goal stands. The probe mod
logs each month the numbers a goal is measured by (:data:`PROBE_METRICS`) and the
treasury, so a goal's ``metric`` measures about the player can be read fresher than the
save. Manpower is the logged percentage of the save's maximum. Missions, provinces and
countries still come from the save.

As with the casus belli and the war score (D-051, D-063), the log is used only when it is
the save's country's; and only when it is newer than the save (otherwise the save is
the fresher of the two) and by no more than a year.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from chancellor.context.campaign import Campaign
from chancellor.live.casus_belli import MAX_AGE_DAYS, _days
from chancellor.live.gamelog import read_probe
from chancellor.live.probe import PROBE_METRICS


@dataclass
class LiveFigures:
    """The probe's latest figures for the player.

    Attributes:
        date: The game date they were logged on.
        values: Metric name (as in ``chancellor.player.watches.METRICS``) → its value,
            in the metric's unit; ``treasury`` and ``year`` included.
    """

    date: str
    values: dict[str, float] = field(default_factory=dict)


def load_figures(campaign: Campaign, log: Path | None) -> LiveFigures | None:
    """The probe's figures, when they are the player's and newer than the save."""
    if log is None or not log.is_file():
        return None
    try:
        report = read_probe(log)
    except OSError:
        return None
    if not report.last_date or not report.heartbeats:
        return None
    country = report.heartbeats[-1][2]
    player = campaign.player
    if player and country not in (campaign.name(player), player):
        return None
    if campaign.date[:1].isdigit():
        ahead = _days(report.last_date) - _days(campaign.date)
        if ahead <= 0 or ahead > MAX_AGE_DAYS:
            return None
    values: dict[str, float] = {}
    raw = dict(report.metrics)
    if report.treasury is not None:
        raw["treasury"] = report.treasury
    raw.pop("manpower", None)  # logged by older probes, and wrong (D-080)
    for name, text in raw.items():
        factor = PROBE_METRICS[name][1] if name in PROBE_METRICS else 1.0
        try:
            values[name] = float(text) * factor
        except ValueError:
            continue
    # Manpower in thousands: the probe's percentage of the save's maximum, which moves
    # slowly (the trigger for manpower itself exports nonsense; D-080).
    maximum = (campaign.country(player) or {}).get("max_manpower") if player else None
    if "manpower_percent" in values and isinstance(maximum, int | float):
        values["manpower"] = round(values["manpower_percent"] / 100 * float(maximum), 3)
    if year := _year(report.last_date):
        values["year"] = year
    return LiveFigures(report.last_date, values)


def _year(date: str) -> float | None:
    """The year with a fraction for the month, as the ``year`` metric gives it."""
    try:
        year, month, day = (int(p) for p in date.split(".")[:3])
    except ValueError:
        return None
    return year + (month - 1) / 12 + (day - 1) / 365
