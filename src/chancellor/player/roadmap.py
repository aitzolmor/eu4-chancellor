"""A roadmap for the campaign: steps Claude draws up, measured on every save (D-094).

The player's goals say where they want to go; a roadmap is the way there, in order:
"secure Bohemia's alliance", "take Silesia from Poland by 1560", "form Germany". Claude
writes it (``set_roadmap``) from the player's goals, the missions, the formable nations
and the expansion targets; the panel's Roadmap tab shows how far each step is.

A step is measured the way a goal is (:mod:`chancellor.player.goals`): by its own
measures, by a recorded goal's (``goal``), or both. A step no measure can show (an
alliance the measures do not cover) is marked done by Claude. The first step not done
is the current one; a step past its year (``by``) and not done is late.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from chancellor.player.goals import GoalError, Measure, Progress
from chancellor.player.goals import validate as validate_measure

MAX_STEPS = 12


class RoadmapError(ValueError):
    """A roadmap the tool cannot store (no steps, a step without a title, ...)."""


@dataclass
class Step:
    """One step of the roadmap.

    Attributes:
        title: What to do, in a short line.
        why: Why it comes here, in one sentence.
        by: The in-game year it should be done by, if any.
        goal: A recorded goal's id: its measures count for the step.
        measures: The step's own measures, as plain dicts (as a goal's).
        done: Marked done by Claude (for what no measure shows).
    """

    title: str
    why: str = ""
    by: int | None = None
    goal: int | None = None
    measures: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False


@dataclass
class Roadmap:
    """The campaign's roadmap.

    Attributes:
        summary: Where it leads, in a sentence or two.
        steps: The steps, in order.
        game_date: The in-game date it was drawn up.
        written: The real date it was drawn up.
    """

    summary: str
    steps: list[Step]
    game_date: str = ""
    written: str = ""


@dataclass
class StepStatus:
    """A step on the current save.

    Attributes:
        step: The step.
        state: ``done``, ``current`` (the first not done) or ``next``.
        late: Whether its year has passed and it is not done.
        progress: Its measures and its goal's, on this save.
    """

    step: Step
    state: str
    late: bool
    progress: list[Progress]

    @property
    def share(self) -> float | None:
        """How far along, from 0 to 1, when it can be counted."""
        if self.state == "done":
            return 1.0
        if not self.progress:
            return None
        parts = [
            p.share if p.share is not None else (1.0 if p.done else 0.0) for p in self.progress
        ]
        return sum(parts) / len(parts)


def validate(summary: Any, steps: Any) -> tuple[str, list[Step], list[list[Measure]]]:
    """A roadmap from a tool call, with each step's measures parsed (countries as given).

    Raises:
        RoadmapError: If there are no steps or too many, or a step is malformed.
    """
    if not isinstance(steps, list) or not steps:
        raise RoadmapError("A roadmap needs at least one step.")
    if len(steps) > MAX_STEPS:
        raise RoadmapError(f"A roadmap has at most {MAX_STEPS} steps: keep the big ones.")
    parsed, measures = [], []
    for number, raw in enumerate(steps, 1):
        if not isinstance(raw, dict) or not str(raw.get("title") or "").strip():
            raise RoadmapError(f"Step {number} needs a title.")
        by, goal = raw.get("by"), raw.get("goal")
        for name, value in (("by", by), ("goal", goal)):
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                raise RoadmapError(f"Step {number}'s `{name}` is a whole number.")
        try:
            items = [validate_measure(m) for m in raw.get("measures") or []]
        except GoalError as exc:
            raise RoadmapError(f"Step {number}: {exc}") from exc
        parsed.append(
            Step(
                str(raw["title"]).strip(),
                str(raw.get("why") or "").strip(),
                by,
                goal,
                [],
                bool(raw.get("done", False)),
            )
        )
        measures.append(items)
    return str(summary or "").strip(), parsed, measures


def to_dict(roadmap: Roadmap) -> dict[str, Any]:
    """Plain values for JSON."""
    return asdict(roadmap)


def from_dict(raw: Any) -> Roadmap | None:
    """A stored roadmap, or ``None`` if there is none."""
    if not isinstance(raw, dict) or not raw.get("steps"):
        return None
    steps = [
        Step(
            str(s.get("title", "")),
            str(s.get("why", "")),
            s.get("by") if isinstance(s.get("by"), int) else None,
            s.get("goal") if isinstance(s.get("goal"), int) else None,
            [m for m in s.get("measures", []) if isinstance(m, dict)],
            bool(s.get("done", False)),
        )
        for s in raw["steps"]
        if isinstance(s, dict)
    ]
    return Roadmap(
        str(raw.get("summary", "")),
        steps,
        str(raw.get("game_date", "")),
        str(raw.get("written", "")),
    )


def statuses(roadmap: Roadmap, progress: list[list[Progress]], year: int) -> list[StepStatus]:
    """Each step's state on this save.

    Args:
        roadmap: The roadmap.
        progress: For each step, its measures' progress (its own and its goal's).
        year: The save's year.
    """
    found: list[StepStatus] = []
    current = False
    for step, items in zip(roadmap.steps, progress, strict=True):
        done = step.done or (bool(items) and all(p.done for p in items))
        if done:
            state = "done"
        elif not current:
            state, current = "current", True
        else:
            state = "next"
        late = not done and step.by is not None and year > step.by
        found.append(StepStatus(step, state, late, items))
    return found


def render(label: str, roadmap: Roadmap | None, found: list[StepStatus]) -> str:
    """Markdown for ``get_roadmap``."""
    lines = [f"# Roadmap: {label}", ""]
    if roadmap is None:
        lines.append(
            "No roadmap yet. When the player asks for one (or what to aim for), draw it up "
            "with set_roadmap from their goals (get_player_context), the missions "
            "(get_missions), the formable nations (get_decisions) and the expansion targets "
            "(get_expansion_targets), and tell them it is in the panel's Roadmap tab."
        )
        return "\n".join(lines) + "\n"
    if roadmap.summary:
        lines += [roadmap.summary, ""]
    done = sum(1 for s in found if s.state == "done")
    lines += [f"Drawn up on {roadmap.game_date}. {done} of {len(found)} steps done.", ""]
    for number, status in enumerate(found, 1):
        step = status.step
        mark = {"done": "x", "current": " ", "next": " "}[status.state]
        when = f" (by {step.by})" if step.by else ""
        tags = []
        if status.state == "current":
            tags.append("**current**")
        if status.late:
            tags.append("**late**")
        if step.done:
            tags.append("marked done")
        extra = f" — {', '.join(tags)}" if tags else ""
        lines.append(f"{number}. [{mark}] {step.title}{when}{extra}")
        if step.why:
            lines.append(f"   - Why: {step.why}")
        if step.goal is not None:
            lines.append(f"   - Goal #{step.goal}")
        for item in status.progress:
            lines.append(f"   - {'✓ ' if item.done else ''}{item.text}")
        if not status.progress and not step.done:
            lines.append("   - Not measured: mark it done with set_roadmap when it is")
    lines += [
        "",
        "_Steps are measured on every save; set_roadmap replaces the whole roadmap (keep the "
        "steps, change what changed, mark done what no measure shows)._",
    ]
    return "\n".join(lines) + "\n"


def view(roadmap: Roadmap | None, found: list[StepStatus]) -> dict[str, Any] | None:
    """Plain values for the panel's Roadmap tab."""
    if roadmap is None:
        return None
    return {
        "summary": roadmap.summary,
        "game_date": roadmap.game_date,
        "done": sum(1 for s in found if s.state == "done"),
        "steps": [
            {
                "title": s.step.title,
                "why": s.step.why,
                "by": s.step.by,
                "goal": s.step.goal,
                "state": s.state,
                "late": s.late,
                "share": None if s.share is None else round(s.share, 2),
                "marked": s.step.done,
                "progress": [{"text": p.text, "done": bool(p.done)} for p in s.progress],
            }
            for s in found
        ],
    }
