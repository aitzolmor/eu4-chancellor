"""Tools that run the autonomous mode: start, status, diary and stop (D-070)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from chancellor.context.act import (
    ActionStore,
    actions_path,
)
from chancellor.context.autonomy import (
    AutonomyError,
    autonomy_path,
    check_setbacks,
    fresh_conversation_due,
    keep_previous,
    last_progress,
    last_roadmap_step,
    render_resume,
    stop_pending,
)
from chancellor.context.autonomy import check_stop as check_autonomy_stop
from chancellor.context.autonomy import finish as finish_autonomy
from chancellor.context.autonomy import load as load_autonomy
from chancellor.context.autonomy import note as note_autonomy
from chancellor.context.autonomy import pace as autonomy_pace
from chancellor.context.autonomy import render_status as render_autonomy
from chancellor.context.autonomy import save as save_autonomy
from chancellor.context.autonomy import start as start_autonomy
from chancellor.context.campaign import (
    _date_key,
)
from chancellor.context.events import read_option
from chancellor.context.script import clean_text
from chancellor.context.toolbox.base import ToolboxBase
from chancellor.context.toolbox.definitions import ToolInputError
from chancellor.context.wars import war_reports
from chancellor.live.figures import load_figures
from chancellor.live.gamelog import read_probe
from chancellor.player.context import (
    PlayerContextStore,
)
from chancellor.player.goals import render as render_goal


class AutonomyTools(ToolboxBase):
    """The autonomous mode's tools."""

    def _start_autonomy(self, args: dict[str, Any]) -> str:
        goal_id = int(args["goal"])
        path = autonomy_path(self.context_file)
        current = load_autonomy(path)
        if current is not None and current.running and not current.drill:  # D-124
            raise ToolInputError(
                f"The autonomous mode is already running towards goal #{current.goal} "
                f"({current.goal_text}), since {current.started_on}. To carry it on, call "
                "autonomy_resume. To start another, ask the player first, then stop_autonomy."
            )
        view = PlayerContextStore(self.context_file).view(self._save_key())
        entries = view.campaign.entries if view.campaign else []
        goal = next((e for e in entries if e.id == goal_id and e.kind == "goal"), None)
        if goal is None:
            raise ToolInputError(f"No goal #{goal_id}; record it with update_player_context.")
        if not goal.track:
            raise ToolInputError(
                f"Goal #{goal_id} is not measured; tie it to measures with track_goal first, "
                "so autonomy knows when it is reached."
            )
        live = load_figures(self.campaign, self.game_log)
        items = self.goal_progress(live).get(goal_id, [])
        if items and all(p.done for p in items):
            raise ToolInputError(
                f"Goal #{goal_id} is already reached ({render_goal(items)}); set a new one."
            )
        try:
            state = start_autonomy(
                goal_id,
                goal.text,
                str(args.get("mode") or "prudent"),
                self.campaign.date,
                args.get("years"),
                drill=bool(args.get("drill")),
            )
        except AutonomyError as exc:
            raise ToolInputError(str(exc)) from exc
        state.earlier_choices = [f"{d}|{e}|{o}" for d, e, o in self._event_choices()]
        limit = f", until {state.until}" if state.until else ""
        note_autonomy(
            state,
            self._today(live),
            "start",
            f"Goal #{goal_id}: {goal.text} ({state.mode} mode{limit}"
            + ("; a drill" if state.drill else "")
            + ")",
            progress=render_goal(items) if items else "",
        )
        keep_previous(path)
        save_autonomy(path, state)
        return self._autonomy_status({})

    def _autonomy_status(self, args: dict[str, Any]) -> str:
        path = autonomy_path(self.context_file)
        state = load_autonomy(path)
        if state is None:
            return render_autonomy(self.campaign, None, None, None)
        progress = None
        done: bool | None = None
        live = load_figures(self.campaign, self.game_log)
        live_date = live.date if live else None
        if state.running:
            state.checks += 1  # this conversation's checks (D-086)
            save_autonomy(path, state)
        if state.running or state.stop_requested:
            items = self.goal_progress(live).get(state.goal, [])
            if items:
                progress = render_goal(items)
                done = all(p.done for p in items)
            today = self._today(live)
            if progress and progress != last_progress(state):
                note_autonomy(state, today, "progress", progress, progress=progress)
                save_autonomy(path, state)
            figures = live.values if live else None
            # Before any stop, so the final report has them too (D-083).
            unseen = self._record_event_choices(state, path)
            state.stop_requested = stop_pending(path, state)  # pressed meanwhile (D-124)
            stop = check_autonomy_stop(
                self.campaign,
                state,
                done,
                war_reports(self.campaign, self.campaign.player),
                today=live_date,
                live=figures,
            )
            if stop is not None:
                note_autonomy(state, today, "stop", stop[1])
                save_autonomy(path, finish_autonomy(state, *stop))
                return render_autonomy(self.campaign, state, progress, stop[1], live_date)
            warnings = [
                text
                for level, text in check_setbacks(self.campaign, state.mode, figures)
                if level == "warn"
            ]
            warnings += unseen
            kinds = {item.measure.kind for item in items}
            pacing = autonomy_pace(
                at_war=bool(self.campaign.wars_of(self.campaign.player)),
                warnings=warnings,
                goal_waits=bool(kinds) and kinds <= {"metric"},
                events_unseen=bool(unseen),
                upcoming=self._pending(items, today, figures),
                today=today,
            )
            roadmap = self._roadmap_focus(state, path, today)
            return render_autonomy(
                self.campaign,
                state,
                progress,
                None,
                live_date,
                warnings,
                pacing,
                fresh_conversation_due(state, today),
                roadmap,
            )
        return render_autonomy(self.campaign, state, progress, None, live_date)

    def _roadmap_focus(self, state: Any, path: Path, today: str) -> list[str]:
        """The roadmap's current step for the autonomous mode, noted when it changes (D-100)."""
        roadmap, found = self._roadmap_status()
        if roadmap is None:
            return []
        done = sum(1 for s in found if s.state == "done")
        current = next((s for s in found if s.state == "current"), None)
        if current is None:
            return [f"- All {len(found)} steps are done: draw up the next ones with set_roadmap"]
        step = current.step
        number = found.index(current) + 1
        if step.title != last_roadmap_step(state):
            note_autonomy(
                state, today, "roadmap", f"Current roadmap step: {step.title}", step=step.title
            )
            save_autonomy(path, state)
        when = f" (by {step.by}{', late' if current.late else ''})" if step.by else ""
        lines = [f"- Step {number} of {len(found)} ({done} done): **{step.title}**{when}"]
        if step.why:
            lines.append(f"- Why: {step.why}")
        lines += [f"- {'✓ ' if p.done else ''}{p.text}" for p in current.progress]
        if not current.progress:
            lines.append("- Not measured: mark it done with set_roadmap once it is")
        following = found[number] if number < len(found) else None
        if following is not None:
            lines.append(f"- Then: {following.step.title}")
        return lines

    def _autonomy_resume(self, args: dict[str, Any]) -> str:
        """Carry a run on in a fresh conversation: the brief, then the status (D-086)."""
        path = autonomy_path(self.context_file)
        state = load_autonomy(path)
        if state is None or not state.running:
            return self._autonomy_status({})
        today = self._today()
        state.checks, state.conversation_from = 0, today
        note_autonomy(state, today, "resume", "Carried on in a new conversation")
        save_autonomy(path, state)
        status = self._autonomy_status({})
        state = load_autonomy(path) or state
        state.checks = 0  # the status above opened this conversation's count
        save_autonomy(path, state)
        store = {a.id: a for a in ActionStore(actions_path(self.context_file)).all()}
        unverified = [
            f"#{a.id} {a.title} (prepared on {a.prepared_on})"
            for i in state.actions
            if (a := store.get(i)) is not None and a.status == "prepared"
        ]
        return render_resume(state, status, unverified)

    def _autonomy_note(self, args: dict[str, Any]) -> str:
        path = autonomy_path(self.context_file)
        state = load_autonomy(path)
        if state is None or not state.running:
            raise ToolInputError("The autonomous mode is not running: there is no diary to write.")
        text = str(args["text"]).strip()
        if not text:
            raise ToolInputError("The note is empty.")
        note_autonomy(state, self._today(), "note", text[:500])
        save_autonomy(path, state)
        return f"Noted in the run's diary ({len(state.diary)} entries)."

    def _record_event_choices(self, state: Any, path: Path) -> list[str]:
        """Write the run's event choices from the game log into its diary (D-083).

        The game logs every option picked in an event window. Each one since the run
        began that the diary does not have yet is added with its option and costs; one
        whose event never went through get_event also comes back as a warning.
        """
        choices = self._event_choices()
        if not choices:
            return []
        seen = {e.get("choice") for e in state.diary} | set(state.earlier_choices)
        # Events looked up with get_event: marked since D-083, named in the text before.
        checked = {e.get("event") for e in state.diary if e.get("event")}
        checked |= {
            m.group(1)
            for e in state.diary
            if e["kind"] == "event" and not e.get("choice")
            for m in [re.search(r"\(`([^`]+)`\)", e["text"])]
            if m
        }
        started = _date_key(state.started_on)
        warnings = []
        added = False
        for day, event_id, option in choices:
            key = f"{day}|{event_id}|{option}"
            if key in seen or not day or _date_key(day) < started:
                continue
            text = self._describe_choice(event_id, option)
            if event_id not in checked:
                text += "; NOT checked with get_event first"
                warnings.append(f"an event was answered unseen: {text}")
            note_autonomy(state, day, "event", text, choice=key)
            seen.add(key)
            added = True
        if added:
            save_autonomy(path, state)
        return warnings

    def _event_choices(self) -> list[tuple[str, str, int]]:
        """The options picked in event windows this game session (the game log)."""
        if self.game_log is None or not self.game_log.is_file():
            return []
        try:
            return read_probe(self.game_log).event_choices
        except OSError:
            return []

    def _describe_choice(self, event_id: str, option: int) -> str:
        """``«A noble family…» (`5090`): option B «Refuse» chosen (costs: adm power -50)``."""
        letter = chr(ord("A") + option)
        event = self._events.get(event_id) if self.game_dir is not None else None
        if event is None or option >= len(event.options):
            return f"`{event_id}`: option {letter} chosen"
        reading = read_option(self.campaign, event.options[option], None)
        title = clean_text(self.campaign.loc.get(event.title, "") or event_id, self.campaign)
        costs = f" (costs: {', '.join(reading.costs)})" if reading.costs else ""
        return f"«{title}» (`{event_id}`): option {letter} «{reading.text}» chosen{costs}"

    def _stop_autonomy(self, args: dict[str, Any]) -> str:
        path = autonomy_path(self.context_file)
        state = load_autonomy(path)
        if state is None or not state.running:
            return "# Autonomous mode: off\n\nIt was not running.\n"
        reason = str(args.get("reason") or "the player asked in the chat")
        note_autonomy(state, self._today(), "stop", reason)
        save_autonomy(path, finish_autonomy(state, "stopped", reason))
        return render_autonomy(self.campaign, state, None, None)
