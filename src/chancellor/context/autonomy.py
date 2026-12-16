"""Autonomous mode: Claude plays towards a goal, in a mode the player picks (D-070).

Claude Desktop's computer use acts only while a conversation runs, so "autonomous" is one
long conversation that loops: pause the game, read the state, choose an action for the
goal, check it with ``prepare_action``, carry it out, unpause for a while, again. This
module holds what that loop must not decide on its own:

* **the state** (``autonomy.json`` beside the player's context): the goal (one of the
  player's recorded goals, measured with ``track_goal``), the mode, the time limit, and
  whether it runs, was stopped, reached the goal or ended on a setback;
* **the mode's guardrails** (:func:`guard`): what each mode lets an action cost, and the
  red lines that ask the player in every mode. The model chooses; this refuses;
* **the stops** (:func:`check_stop`): the player's *Stop* (written by the panel), the goal
  met, the time limit passed, or a serious setback (bankruptcy, a war being lost).
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from chancellor.context.campaign import Campaign
from chancellor.context.wars import war_score
from chancellor.files import write_text
from chancellor.save.parser import get_all

AUTONOMY_FILE = "autonomy.json"
MODES = ("prudent", "urgent", "desperate")
Mode = Literal["prudent", "urgent", "desperate"]
Verdict = Literal["allow", "refuse", "ask"]

# What each mode lets an action cost. "harms" name the costs; an action carries a set.
MODE_ALLOWS: dict[str, frozenset[str]] = {
    "prudent": frozenset(),
    "urgent": frozenset(
        {
            "loan",
            "mercenaries",
            "stability_hit",
            "ae_edge",
            "even_war",
            "even_battle",
            "unrest",
            "empty_treasury",
        }
    ),
    "desperate": frozenset(
        {
            "loan",
            "mercenaries",
            "stability_hit",
            "ae_edge",
            "even_war",
            "even_battle",
            "coalition",
            "deficit",
            "unrest",
            "empty_treasury",
            "no_cb",
        }
    ),
}
HARM_TEXT = {
    "loan": "taking a loan",
    "mercenaries": "hiring mercenaries",
    "stability_hit": "losing stability",
    "ae_edge": "aggressive expansion up to the edge of a coalition",
    "even_war": "a war at odds below 1.5 to 1",
    "even_battle": "marching on an enemy army at odds below 1.5 to 1",
    "coalition": "risking a coalition",
    "deficit": "running a deficit",
    "unrest": "angering an estate (loyalty lost, rebels)",
    "empty_treasury": "spending the reserve (under three months of expenses left)",
    "no_cb": "a war without a casus belli",
}
# Loans a run may take before the player is asked again (D-124).
MAX_LOANS = {"urgent": 3, "desperate": 5}
RESERVE_MONTHS = 3  # months of expenses a prudent run keeps in the treasury
# At peace these add to every month's expenses: a deficit when the balance is negative.
RECURRING_COSTS = ("hire_advisor", "hire_mercenaries", "recruit_regiment")
# Red lines: kinds (present or future) that ask the player whatever the mode.
RED_LINE_KINDS = {
    "cede_provinces": "ceding provinces",
    "release_subject": "releasing a subject",
    "change_religion": "changing religion",
    "change_culture": "changing culture",
    "break_alliance": "breaking an alliance",
    "break_union": "breaking a personal union",
}
SAFE_ODDS = 1.5  # attackers' regiments to defenders' for a prudent war
EVEN_ODDS = 1.0  # below this the enemy side is stronger: a red line
LOSING_SCORE = -50.0  # the player's war score at which autonomy ends
# Setbacks that end a run (D-076), per mode: the desperate mode tolerates more of what it
# accepts. A warning comes before each stop, so Claude can turn back in time.
STOP_LIMITS: dict[str, dict[str, float]] = {
    "prudent": {"war_exhaustion": 10.0, "overextension": 100.0},
    "urgent": {"war_exhaustion": 12.0, "overextension": 100.0},
    "desperate": {"war_exhaustion": 15.0, "overextension": 150.0},
}
WARN_SHARE = 0.75  # a warning at three quarters of a limit
MIN_STABILITY = -3.0  # the floor: a stop in every mode
WARN_STABILITY = -2.0
REBEL_PROVINCES = 3  # provinces held by rebels for a stop (the capital alone is enough)
# How fast and how long to let the game run between checks (D-085).
SPEEDS = {1: "slowest", 2: "slow", 3: "normal", 4: "fast", 5: "fastest"}


@dataclass
class Pace:
    """How the next stretch of game time should run.

    Attributes:
        speed: The game speed, 1 (slowest) to 5 (fastest).
        wait: How much game time to let pass before pausing to check again.
        why: The reason, in a few words.
        until: The date to pause on, when something pending sets it (D-088).
        upcoming: The next dated things, as Markdown lines.
    """

    speed: int
    wait: str
    why: str
    until: str | None = None
    upcoming: list[str] = field(default_factory=list)


def pace(
    at_war: bool,
    warnings: list[str],
    goal_waits: bool,
    events_unseen: bool = False,
    upcoming: list[Any] | None = None,
    today: str | None = None,
) -> Pace:
    """Pick the speed: slow while things move fast, fast while only time is needed.

    Args:
        at_war: The country is at war: armies, sieges and battles change by the day.
        warnings: Setbacks close to a stop (D-076), or events answered unseen.
        goal_waits: The goal only needs time (its measures are numbers that grow on
            their own, like the treasury or monarch power).
        events_unseen: An event was answered without get_event since the last check.
        upcoming: What is pending, soonest first (``context.pending.Pending``): a calm
            stretch runs until the first of them, not for a guess (D-088).
        today: The game's date now, to cap a wait at :data:`MAX_WAIT_MONTHS`.
    """
    lines = [
        f"- {p.what}: {p.months / 12:.0f} years away at this rate"
        if p.goal and p.months > GOAL_TOO_FAR_MONTHS
        else f"- {p.date}: {p.what}"
        for p in (upcoming or [])[:4]
    ]
    if at_war:
        return Pace(2, "one or two weeks", "at war: battles and sieges move by the day")
    if warnings or events_unseen:
        return Pace(2, "two or three weeks", "a setback is close: watch it closely")
    if upcoming:
        first = upcoming[0]
        speed = 5 if goal_waits else 4
        goal = next((p for p in upcoming if p.goal), None)
        if goal is not None and goal.months > GOAL_TOO_FAR_MONTHS:
            why = (
                f"at this rate the goal is {goal.months / 12:.0f} years away: waiting alone "
                "will not reach it, act to speed it up"
            )
            return Pace(3, f"{MAX_WAIT_MONTHS} months at most", why, None, lines)
        until = first.date
        if today and _date_key(until) > _date_key(add_months(today, MAX_WAIT_MONTHS)):
            until = add_months(today, MAX_WAIT_MONTHS)
        return Pace(speed, f"until {until}", f"next: {first.what}", until, lines)
    if goal_waits:
        return Pace(5, "two or three months", "only time is needed for the goal")
    return Pace(3, "about a month", "nothing urgent")


MAX_WAIT_MONTHS = 6  # never let more time than this pass unchecked (D-088)
GOAL_TOO_FAR_MONTHS = 24  # a goal further than this needs action, not waiting


def add_months(date: str, months: float) -> str:
    """A game date ``months`` later; see :func:`chancellor.context.pending.add_months`."""
    from chancellor.context.pending import add_months as add  # noqa: PLC0415

    return add(date, months)


# The run's diary (D-075): what each entry records.
DIARY_KINDS = (
    "start",
    "action",
    "verified",
    "progress",
    "event",
    "note",
    "resume",
    "roadmap",
    "stop",
)
# A fresh conversation every so often (D-086): screenshots stay in a conversation and are
# paid again at every later step, so a long run is cheaper in short conversations.
FRESH_AFTER_CHECKS = 12  # autonomy_status calls in one conversation
FRESH_AFTER_MONTHS = 6  # game months in one conversation
DIARY_KEPT = 300  # entries kept; the start is always kept
DIARY_SHOWN = 6  # entries shown while it runs

DRILL_NOTE = (
    "**DRILL: do not touch the game.** Say which action you chose and why, and list the "
    "clicks you would make; nothing is carried out."
)
DRILL_LOOP = (
    "Call autonomy_status first; if it says STOP, stop and say why.",
    "Read the state with the tools (get_recommendations, get_country_briefing, "
    "get_armies, get_wars...) and choose the one action that brings the goal closer "
    "within the mode.",
    "Check it with prepare_action. If it is refused, choose another; if it says ASK THE "
    "PLAYER, say you would ask and why.",
    "Never click, type or take screenshots: answer with the action, the reasons, the "
    "verdict and the steps you would follow, then stop.",
)
LOOP = (
    "Call autonomy_status before every action; if it says STOP, stop at once and tell "
    "the player why.",
    "Keep the game paused while reading and acting; unpause only to let time pass, at the "
    "speed and for the time the status's Pace gives, then pause again. Read the state with "
    "the tools, not with screenshots: take one only to act or to read an event window.",
    "Use keys, not clicks, for what has a key: Space pauses and unpauses, '+' and '-' "
    "change the speed (one step a press, 1 to 5), F1 opens the country screen. A key "
    "needs no screenshot to aim; a click on a button does.",
    "Choose the action that brings the goal closer within the mode, using "
    "get_recommendations and the other tools; one action at a time. When the status "
    "shows the roadmap's current step, prefer actions that also advance it, and never "
    "one that works against a later step. Once a step no measure shows is done, mark it "
    "done with set_roadmap (keeping the other steps).",
    "Check every action with prepare_action, giving `why` in one sentence (the diary "
    "keeps it). Carry it out only if it is allowed; if it says ASK THE PLAYER, stop and "
    "ask in the chat, and act only on their yes.",
    "At war, follow get_war_plan: besiege in its order with move_army, avoid the "
    "battles it says to avoid, and ask for peace when it says the score covers the goal.",
    "When an event window appears, call get_event with its title (and the options' "
    "texts) and pick an option the mode allows; if none is allowed, ask the player. "
    "Write the option you chose and why with autonomy_note.",
    "Stay inside the Europa Universalis IV window; never touch the launcher, Steam, "
    "Windows, other programs, the console or the settings.",
    "To bring the game forward, click inside its window or its button on the taskbar. "
    "Never use open_application (or any launch command) for Europa Universalis IV: it "
    "starts a second copy of the game instead of switching to the running one. If the "
    "game's window cannot be seen, ask the player to bring it forward.",
    "Save the game from the menu now and then (or rely on the monthly autosave, which "
    "the player sets in the game's settings before a run), then verify_action and "
    "autonomy_status read the new state; between saves the probe mod's monthly figures "
    "show the goal's numbers.",
)


class AutonomyError(ValueError):
    """Autonomy cannot start or change (unknown mode, no measured goal...)."""


@dataclass
class Autonomy:
    """The autonomous mode's state.

    Attributes:
        goal: The player's goal id (``#n`` in the player's context).
        goal_text: The goal in the player's words.
        mode: ``prudent``, ``urgent`` or ``desperate``.
        started_on: The save date it started from.
        until: The save date it ends at if the goal is not met (``None``: no limit).
        status: ``running``, ``stopped`` (by the player), ``done`` (goal met) or
            ``ended`` (time limit or a setback).
        reason: Why it is no longer running.
        stop_requested: The player pressed *Stop*; the next status check stops it.
        actions: Ids of the actions prepared while it ran.
        drill: A drill: Claude chooses and checks actions but never touches the game.
        diary: The run's diary, oldest first: ``{"date", "kind", "text"}`` entries
            (:data:`DIARY_KINDS`; D-075).
        earlier_choices: Event choices already in the game log when it started, which
            are the player's, not the run's (D-083).
        checks: ``autonomy_status`` calls since the run (or its latest resume) began in
            this conversation (D-086).
        conversation_from: The game date this conversation took the run over.
        updated: When it last changed (nanoseconds), for the panel.
        run: The run's id; the *Stop* file names it (D-124).
    """

    goal: int
    goal_text: str
    mode: str
    started_on: str
    until: str | None = None
    status: str = "running"
    reason: str = ""
    stop_requested: bool = False
    actions: list[int] = field(default_factory=list)
    drill: bool = False
    diary: list[dict[str, str]] = field(default_factory=list)
    earlier_choices: list[str] = field(default_factory=list)
    checks: int = 0
    conversation_from: str = ""
    updated: int = 0
    run: str = ""

    @property
    def running(self) -> bool:
        """Whether Claude may still act."""
        return self.status == "running"


def autonomy_path(context_file: Path) -> Path:
    """Where the autonomous mode's state is kept: beside the player's context file."""
    return context_file.parent / AUTONOMY_FILE


def load(path: Path) -> Autonomy | None:
    """The state, or ``None`` when there is none or it cannot be read."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        state = Autonomy(**raw) if isinstance(raw, dict) else None
    except (OSError, ValueError, TypeError):
        return None
    if state is not None:
        state.stop_requested = stop_pending(path, state)
    return state


def stop_path(path: Path) -> Path:
    """The *Stop* file, beside the state (D-124)."""
    return path.with_suffix(".stop")


def stop_pending(path: Path, state: Autonomy) -> bool:
    """Whether the player has pressed *Stop* in this run, read from disk now.

    The request has a file of its own, which only :func:`request_stop` writes: a tool
    that loaded the state before the press and saves it after cannot undo it.
    """
    if not state.running:
        return False
    if state.stop_requested:
        return True
    try:
        return stop_path(path).read_text(encoding="utf-8") == state.run
    except OSError:
        return False


def save(path: Path, state: Autonomy) -> Autonomy:
    """Write the state (atomically: the panel never reads half a file)."""
    state.updated = time.time_ns()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, json.dumps(asdict(state), indent=1))
    return state


def start(
    goal: int,
    goal_text: str,
    mode: str,
    started_on: str,
    years: int | None,
    *,
    drill: bool = False,
) -> Autonomy:
    """A new running state (``drill``: choose and check, never act).

    Raises:
        AutonomyError: If the mode is unknown or the time limit is not a positive number.
    """
    if mode not in MODES:
        raise AutonomyError(f"Unknown mode {mode!r}; one of: {', '.join(MODES)}.")
    if years is not None and years <= 0:
        raise AutonomyError("`years` is a positive number of in-game years.")
    until = None
    if years:
        year, rest = started_on.split(".", 1)
        until = f"{int(year) + years}.{rest}"
    run = str(time.time_ns())
    return Autonomy(goal, goal_text, mode, started_on, until, drill=drill, run=run)


def request_stop(path: Path) -> Autonomy | None:
    """The player's *Stop*: marked now, applied at Claude's next tool call (D-124)."""
    state = load(path)
    if state is None or not state.running:
        return state
    write_text(stop_path(path), state.run)
    state.stop_requested = True
    return state


def keep_previous(path: Path) -> None:
    """Set the last run's state aside (``autonomy_previous.json``) before a new one."""
    if path.is_file():
        previous = path.with_name(f"{path.stem}_previous.json")
        write_text(previous, path.read_text(encoding="utf-8"))


def loans_taken(state: Autonomy) -> int:
    """Loans this run was allowed to take, from its diary."""
    return sum(1 for e in state.diary if e.get("allowed") == "take_loan")


def note(state: Autonomy, date: str, kind: str, text: str, **extra: str) -> Autonomy:
    """Add an entry to the run's diary (the caller saves the state).

    Args:
        state: The state.
        date: The game's date of the entry.
        kind: One of :data:`DIARY_KINDS`.
        text: What happened, in one line.
        extra: Fields for the report: ``progress`` (the goal's progress line),
            ``done`` (``yes``/``no`` for a verified action), ``action`` (its id).
    """
    entry = {"date": date, "kind": kind, "text": " ".join(text.split())}
    state.diary.append(entry | {k: v for k, v in extra.items() if v})
    if len(state.diary) > DIARY_KEPT:
        state.diary = [state.diary[0], *state.diary[-(DIARY_KEPT - 1) :]]
    return state


def last_roadmap_step(state: Autonomy) -> str | None:
    """The roadmap step the diary last named as current (D-100)."""
    for entry in reversed(state.diary):
        if entry["kind"] == "roadmap":
            return entry.get("step")
    return None


def last_progress(state: Autonomy) -> str | None:
    """The goal's progress as last written in the diary (at the start or since)."""
    for entry in reversed(state.diary):
        if entry["kind"] in ("progress", "start") and entry.get("progress"):
            return entry["progress"]
    return None


def finish(state: Autonomy, status: str, reason: str) -> Autonomy:
    """Mark the state as no longer running."""
    state.status, state.reason, state.stop_requested = status, reason, False
    return state


# --- stops -----------------------------------------------------------------------------


def fresh_conversation_due(state: Autonomy, today: str) -> str | None:
    """Why the run should move to a fresh conversation now, or ``None`` (D-086)."""
    if state.checks >= FRESH_AFTER_CHECKS:
        return f"{state.checks} checks in this conversation"
    start = _date_key(state.conversation_from or state.started_on)
    now = _date_key(today)
    if len(start) == 3 and len(now) == 3:
        months = (now[0] - start[0]) * 12 + now[1] - start[1]
        if months >= FRESH_AFTER_MONTHS:
            return f"{months} game months in this conversation"
    return None


def check_stop(
    campaign: Campaign,
    state: Autonomy,
    goal_done: bool | None,
    wars: list[Any],
    today: str | None = None,
    live: dict[str, float] | None = None,
) -> tuple[str, str] | None:
    """Whether autonomy must stop now: ``(status, reason)``, or ``None`` to go on.

    Args:
        campaign: The newest save.
        state: The running state.
        goal_done: Whether every measure of the goal is reached (``None``: unknown).
        wars: The player's :class:`chancellor.context.wars.WarReport` list.
        today: The game's date when the probe mod logged it after the save; the time
            limit is checked against it.
        live: The probe mod's newer figures (stability, war exhaustion, overextension),
            which the setbacks read before the save's.
    """
    if state.stop_requested:
        return "stopped", "the player pressed Stop"
    if goal_done:
        return "done", "the goal is reached"
    now = max(_date_key(campaign.date), _date_key(today or ""))
    if state.until and now >= _date_key(state.until):
        return "ended", f"the time limit ({state.until}) has passed"
    country = campaign.country(campaign.player) or {}
    modifiers = {m.get("modifier") for m in get_all(country, "modifier") if isinstance(m, dict)}
    if "bankruptcy" in modifiers:
        return "ended", "the country went bankrupt"
    for war in wars:
        ours, _source = war_score(campaign, war)
        if ours is not None and ours <= LOSING_SCORE:
            return "ended", f"the war «{war.name}» is being lost (war score {ours:g})"
    setbacks = check_setbacks(campaign, state.mode, live)
    stops = [text for level, text in setbacks if level == "stop"]
    return ("ended", stops[0]) if stops else None


def check_setbacks(
    campaign: Campaign, mode: str, live: dict[str, float] | None = None
) -> list[tuple[str, str]]:
    """The country's setbacks: ``("stop", why)`` ends a run, ``("warn", why)`` warns (D-076).

    Stability at -3, rebels holding the capital or several provinces, overextension and
    war exhaustion past the mode's limits (:data:`STOP_LIMITS`), and a coalition formed
    against the country, which only the desperate mode goes on through.

    Args:
        campaign: The newest save.
        mode: The autonomous mode.
        live: The probe mod's newer figures, read before the save's.
    """
    tag = campaign.player
    country = campaign.country(tag) or {}
    live = live or {}
    found: list[tuple[str, str]] = []

    def figure(name: str, key: str, scale: float = 1.0) -> float:
        if name in live:
            return live[name]
        value = country.get(key)
        return float(value) * scale if isinstance(value, int | float) else 0.0

    stability = figure("stability", "stability")
    if stability <= MIN_STABILITY:
        found.append(("stop", f"stability fell to {stability:+.0f}"))
    elif stability <= WARN_STABILITY:
        found.append(("warn", f"stability is {stability:+.0f}; at -3 the run stops"))
    limits = STOP_LIMITS.get(mode, STOP_LIMITS["prudent"])
    for name, key, scale, unit in (
        ("war_exhaustion", "war_exhaustion", 1.0, ""),
        ("overextension", "overextension_percentage", 100.0, "%"),
    ):
        value, limit = figure(name, key, scale), limits[name]
        words = name.replace("_", " ")
        if value >= limit:
            found.append(
                ("stop", f"{words} reached {value:.0f}{unit} (the {mode} limit: {limit:.0f}{unit})")
            )
        elif value >= limit * WARN_SHARE:
            found.append(
                ("warn", f"{words} is {value:.0f}{unit}; at {limit:.0f}{unit} the run stops")
            )
    owned = [p for p in country.get("owned_provinces") or [] if isinstance(p, int)]
    held = [p for p in owned if (campaign.province(p) or {}).get("controller") == "REB"]
    capital = country.get("capital")
    if capital in held:
        found.append(("stop", "rebels hold the capital"))
    elif len(held) >= REBEL_PROVINCES:
        found.append(("stop", f"rebels hold {len(held)} provinces"))
    elif held:
        found.append(("warn", f"rebels hold {len(held)} province{'s' if len(held) > 1 else ''}"))
    members = _coalition_size(country)
    if members:
        who = "country" if members == 1 else "countries"
        text = f"a coalition of {members} {who} has formed against you"
        found.append(("warn", text) if mode == "desperate" else ("stop", text))
    return found


def _coalition_size(country: dict[str, Any]) -> int:
    from chancellor.context.war_check import _coalition  # noqa: PLC0415 - heavy import

    return len(set(_coalition(country)))


# --- guardrails ------------------------------------------------------------------------


@dataclass
class Guard:
    """What the mode says about one action.

    Attributes:
        verdict: ``allow``, ``refuse`` (the mode does not accept its cost) or ``ask``
            (a red line: the player decides).
        reasons: Why, one line each.
    """

    verdict: Verdict
    reasons: list[str] = field(default_factory=list)


def harms_of(kind: str, facts: dict[str, Any]) -> tuple[set[str], list[str]]:
    """The costs an action carries, and the red lines it crosses.

    Args:
        kind: The action's kind.
        facts: What the caller measured: for ``declare_war``, ``odds`` (our regiments to
            theirs, worst case) and ``coalition`` (``low``, ``medium``, ``high``); for
            ``make_peace``, ``terms`` and ``ae`` (the deal's AE harm, D-099); for
            ``move_army``, ``ours`` and ``enemy_there``
            (regiments of the army and of the enemy armies at the destination). Since
            D-124 also ``cb`` (``yes``, ``none``, ``unknown``) for a war, ``loans`` (taken
            in this run) and ``max_loans`` for a loan, ``left`` (ducats after the
            expense) and ``expenses`` (a month) for a building, and ``balance`` (a month)
            at peace for what costs every month.
    """
    harms: set[str] = set()
    red: list[str] = []
    if kind in RED_LINE_KINDS:
        red.append(RED_LINE_KINDS[kind])
    if kind == "event_option":  # an event's option, read by get_event (D-072)
        harms |= set(facts.get("harms") or ())
        red += [RED_LINE_KINDS.get(k, k) for k in facts.get("red") or ()]
    if kind in ("take_loan",):
        harms.add("loan")
        limit = facts.get("max_loans")
        if limit is not None and (facts.get("loans") or 0) >= limit:
            red.append(f"more than {limit} loans in one run")
    if kind in ("seize_land", "revoke_privilege"):
        harms.add("unrest")
    if kind == "annex_subject":
        red.append("annexing a subject, which cannot be undone")
    if kind in RECURRING_COSTS and (facts.get("balance") or 0.0) < 0:
        harms.add("deficit")
    reserve = RESERVE_MONTHS * (facts.get("expenses") or 0.0)
    if kind == "build_building" and facts.get("left", reserve) < reserve:
        harms.add("empty_treasury")
    if kind in ("hire_mercenaries",):
        harms.add("mercenaries")
    if kind == "move_army" and facts.get("enemy_there"):
        ours, theirs = facts.get("ours") or 0, facts["enemy_there"]
        quality = float(facts.get("quality") or 1.0)  # our strength per regiment over theirs
        odds = ours / theirs * quality
        if odds < EVEN_ODDS:
            weighed = f", quality x{quality:.2f}" if quality != 1.0 else ""
            red.append(
                f"marching on a stronger enemy army ({ours} regiments against {theirs}{weighed})"
            )
        elif odds < SAFE_ODDS:
            harms.add("even_battle")
    if kind == "make_peace" and facts.get("terms") == "concede":
        red.append("conceding in a peace (provinces, money or more)")
    if kind == "make_peace" and facts.get("ae") in ("coalition", "ae_edge"):
        harms.add(facts["ae"])  # the AE the provinces demanded add (D-099)
    if kind == "declare_war":
        odds = facts.get("odds")
        if odds is None:
            red.append("a war whose odds could not be measured")
        elif odds < EVEN_ODDS:
            red.append(f"declaring war on a stronger side (odds {odds:.1f} to 1)")
        elif odds < SAFE_ODDS:
            harms.add("even_war")
        cb = facts.get("cb", "unknown")
        if cb == "none":
            harms.add("no_cb")
        elif cb != "yes":
            red.append("a war whose casus belli could not be confirmed")
        coalition = facts.get("coalition")
        if coalition == "high":
            harms.add("coalition")
        elif coalition == "medium":
            harms.add("ae_edge")
    return harms, red


def guard(mode: str, kind: str, facts: dict[str, Any]) -> Guard:
    """Apply the mode to an action: allow it, refuse it, or ask the player."""
    harms, red = harms_of(kind, facts)
    refused = sorted(harms - MODE_ALLOWS.get(mode, frozenset()))
    if refused and kind != "event_option":  # an event must be answered: there, ask
        return Guard(
            "refuse",
            [f"the {mode} mode does not accept {HARM_TEXT[h]}" for h in refused],
        )
    if red:
        return Guard("ask", [f"red line: {text}" for text in red])
    if refused:
        return Guard(
            "refuse",
            [f"the {mode} mode does not accept {HARM_TEXT[h]}" for h in refused],
        )
    accepted = sorted(harms)
    return Guard("allow", [f"accepted by the {mode} mode: {HARM_TEXT[h]}" for h in accepted])


# --- rendering -------------------------------------------------------------------------


def mode_rules(mode: str) -> str:
    """The mode in one line, for the model and the panel."""
    allowed = MODE_ALLOWS.get(mode, frozenset())
    if not allowed:
        accepts = "nothing that leaves the country worse off"
    else:
        accepts = ", ".join(HARM_TEXT[h] for h in sorted(allowed))
    return f"{mode}: accepts {accepts}; red lines always ask the player"


def render_status(
    campaign: Campaign,
    state: Autonomy | None,
    progress_line: str | None,
    stop: str | None,
    live_date: str | None = None,
    warnings: list[str] | None = None,
    pacing: Pace | None = None,
    fresh: str | None = None,
    roadmap: list[str] | None = None,
) -> str:
    """Markdown for ``autonomy_status``.

    Args:
        campaign: The newest save.
        state: The autonomous mode's state, or ``None`` if it never started.
        progress_line: The goal's progress in one line.
        stop: Why it stops now, if it does.
        live_date: The game date of the probe mod's figures, when they are newer than
            the save and the progress uses them.
        warnings: Setbacks close to a stop (D-076), to turn back from.
        pacing: How fast and how long to let the game run next (D-085).
        fresh: Why the run should move to a fresh conversation now (D-086).
        roadmap: The campaign roadmap's current step, as Markdown lines (D-100).
    """
    if state is None:
        return (
            "# Autonomous mode: off\n\nNot started. The player starts it with a recorded, "
            "measured goal (start_autonomy).\n"
        )
    lines = [f"# Autonomous mode: {state.status.upper()}{' (DRILL)' if state.drill else ''}", ""]
    if stop:
        lines += [f"**STOP**: {stop}. Stop acting now and tell the player.", ""]
    elif not state.running:
        lines += [f"Not running: {state.reason or state.status}. Do not act.", ""]
    lines += [
        f"- Goal #{state.goal}: {state.goal_text}",
        f"- Progress: {progress_line or 'not measured on this save'}",
        f"- Mode: {mode_rules(state.mode)}",
        f"- Started on {state.started_on}"
        + (f"; ends on {state.until} if the goal is not met" if state.until else "; no limit"),
        f"- Actions prepared: {len(state.actions)}",
        f"- Save read: {campaign.date}",
    ]
    if live_date:
        lines.append(
            f"- Live figures from the probe mod on {live_date}: the goal's numbers (live) "
            "are from then; missions, provinces and countries from the save"
        )
    elif state.running and not stop:
        lines.append(
            "- No newer figures from the probe mod: everything is as of the save, so save "
            "the game (or let the monthly autosave run) before judging progress"
        )
    if roadmap and state.running and not stop:
        lines += ["", "## The roadmap", "", *roadmap]
    if pacing is not None and state.running and not stop and not state.drill:
        lines += [
            "",
            "## Pace",
            "",
            f"- Speed {pacing.speed} ({SPEEDS[pacing.speed]}): {pacing.why}. Set it with the "
            "keys '+' and '-' (one step a press), not the buttons.",
            (
                f"- Run until {pacing.until} (the date shows at the top right), then pause "
                "(Space) and call autonomy_status. Pause at once if a window appears or a "
                "battle starts."
                if pacing.until
                else f"- Let about {pacing.wait} pass, then pause (Space) and call "
                "autonomy_status. Pause at once if a window appears or a battle starts."
            ),
        ]
        if pacing.upcoming:
            lines += ["- Coming up:", *(f"  {line}" for line in pacing.upcoming)]
    if fresh and state.running and not stop:
        lines += [
            "",
            "## Time for a fresh conversation",
            "",
            f"- {fresh}: every screenshot in it is paid again at each step. Finish this "
            "step, pause the game (Space), write your current plan with autonomy_note, then "
            "tell the player to open a new conversation and write «continúa el modo "
            "autónomo»; there you call autonomy_resume and carry on. Do not act further here.",
        ]
    if warnings and state.running and not stop:
        lines += ["", "## Warnings", ""]
        lines += [f"- {w}: deal with it first, or the run stops" for w in warnings]
    if state.diary:
        lines += ["", *render_diary(state, DIARY_SHOWN if state.running and not stop else None)]
    if state.running and not stop:
        lines += ["", "## The drill" if state.drill else "## The loop", ""]
        rules = DRILL_LOOP if state.drill else LOOP
        lines += [f"{i}. {rule}" for i, rule in enumerate(rules, 1)]
    return "\n".join(lines) + "\n"


RESUME_DIARY = 10  # diary entries in the brief


def render_resume(state: Autonomy, status: str, unverified: list[str]) -> str:
    """The brief that lets a fresh conversation carry a run on (D-086).

    Args:
        state: The running state.
        status: ``autonomy_status``'s output now (progress, pace, warnings, loop).
        unverified: The run's prepared actions not yet checked in a save.
    """
    plan = next((e for e in reversed(state.diary) if e["kind"] == "note"), None)
    lines = [
        "# Resuming the autonomous mode in a new conversation",
        "",
        "The earlier conversation is not here: this brief, the diary and the tools are "
        "what you know. Carry on from them; do not redo what the diary says is done.",
        "",
        f"- Goal #{state.goal}: {state.goal_text} ({state.mode} mode"
        + (f", until {state.until}" if state.until else "")
        + (", a drill" if state.drill else "")
        + ")",
        f"- Running since {state.started_on}; {len(state.actions)} actions prepared so far",
    ]
    if plan:
        lines.append(f"- Your latest plan ({plan['date']}): {plan['text']}")
    if unverified:
        lines.append("- Prepared but not yet seen in a save (verify_action after the next save):")
        lines += [f"  - {item}" for item in unverified]
    lines += ["", "## Diary (latest)", ""]
    lines += [f"- {e['date']} · {e['kind']}: {e['text']}" for e in state.diary[-RESUME_DIARY:]]
    lines += ["", "---", "", status]
    return "\n".join(lines)


def render_diary(state: Autonomy, last: int | None = None) -> list[str]:
    """The diary in Markdown: the last entries while it runs, the whole run as a report.

    Args:
        state: The state.
        last: How many entries to show; ``None`` for the report of the whole run.
    """
    entries = state.diary if last is None else state.diary[-last:]
    if last is None:
        counts = {k: sum(1 for e in state.diary if e["kind"] == k) for k in DIARY_KINDS}
        done = sum(1 for e in state.diary if e["kind"] == "verified" and e.get("done") == "yes")
        start, end = state.diary[0]["date"], state.diary[-1]["date"]
        lines = [
            "## Report of the run",
            "",
            f"- From {start} to {end}; {counts['action']} actions prepared, {done} seen done "
            f"in a save, {counts['event']} events, {counts['note']} notes",
        ]
        first = next((e.get("progress") for e in state.diary if e.get("progress")), None)
        if first:
            lines.append(f"- Goal at the start: {first}")
        latest = last_progress(state)
        if latest and latest != first:
            lines.append(f"- Goal at the end: {latest}")
        lines += ["", "### Diary", ""]
    else:
        lines = ["## Diary (latest)", ""]
        hidden = len(state.diary) - len(entries)
        if hidden > 0:
            lines.append(f"- … {hidden} earlier entries")
    lines += [f"- {e['date']} · {e['kind']}: {e['text']}" for e in entries]
    return lines


def _date_key(date: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in date.split("."))
    except ValueError:
        return (0,)
