"""Tools about the player: goals, watches, roadmap, and the campaign's journal."""

from __future__ import annotations

from datetime import date
from typing import Any

from chancellor.context.campaign import (
    Campaign,
    _date_key,
)
from chancellor.context.decisions import check_decisions
from chancellor.context.ledger import read_ledger
from chancellor.context.missions import mission_tree
from chancellor.context.pending import pending as pending_dates
from chancellor.context.toolbox.base import ToolboxBase
from chancellor.context.toolbox.definitions import ToolInputError
from chancellor.live.figures import LiveFigures
from chancellor.player.charts import CHARTS, render_chart, request_path, write_request
from chancellor.player.context import (
    KINDS,
    PlayerContextError,
    PlayerContextStore,
    refresh_watches,
    render_context,
    unreadable_files,
    watch_lines,
)
from chancellor.player.goals import GoalError, Measure
from chancellor.player.goals import Progress as GoalProgress
from chancellor.player.goals import from_dict as measure_from
from chancellor.player.goals import progress as goal_progress
from chancellor.player.goals import render as render_goal
from chancellor.player.goals import to_dict as measure_dict
from chancellor.player.goals import validate as validate_measure
from chancellor.player.journal import (
    JournalStore,
    journal_entries,
    journal_path,
    render_journal,
    render_trends,
    take_snapshot,
    trend_data,
)
from chancellor.player.roadmap import Roadmap, RoadmapError
from chancellor.player.roadmap import from_dict as roadmap_from
from chancellor.player.roadmap import render as render_roadmap
from chancellor.player.roadmap import statuses as roadmap_statuses
from chancellor.player.roadmap import to_dict as roadmap_dict
from chancellor.player.roadmap import validate as validate_roadmap
from chancellor.player.roadmap import view as roadmap_view
from chancellor.player.watches import (
    Watch,
    WatchError,
    check,
    describe,
    fires,
    show,
    validate_condition,
    validate_match,
)

JOURNAL_STEPS = 6  # journal steps shown by default
# One entry's label in the panel's "Your plan" (KINDS has the section headings).
PANEL_LABELS = {
    "goal": "Goal",
    "preference": "Want / limit",
    "decision": "Decision",
    "note": "Note",
    "player": "About you",
}


class PlayerTools(ToolboxBase):
    """Tools that keep what the player said and what happened in the campaign."""

    def _get_player_context(self, args: dict[str, Any]) -> str:
        key = self._save_key()
        store = PlayerContextStore(self.context_file)
        results = refresh_watches(store, key, self.campaign)
        view = store.view(key)
        lines = watch_lines(self.campaign, results)
        progress = {gid: render_goal(items) for gid, items in self.goal_progress().items()}
        aside = unreadable_files(self.context_file)
        return render_context(view, key, self.campaign.label(key.tag), lines, progress, aside)

    def _update_player_context(self, args: dict[str, Any]) -> str:
        store = PlayerContextStore(self.context_file)
        key = self._save_key()
        action, text, entry_id = args["action"], args.get("text"), args.get("entry")
        try:
            if action == "add":
                if "kind" not in args or text is None:
                    raise ToolInputError("add needs `kind` and `text`")
                entry = store.add(key, args["kind"], text)
                if entry.kind == "goal":  # D-061: a goal is worth measuring
                    return (
                        f"Recorded #{entry.id} (goal): {entry.text}. Measure it with "
                        f"track_goal (goal {entry.id})."
                    )
                return f"Recorded #{entry.id} ({entry.kind}): {entry.text}"
            if action in ("remove", "replace"):
                if entry_id is None:
                    raise ToolInputError(f"{action} needs `entry` (the id)")
                if action == "remove":
                    removed = store.remove(key, entry_id)
                    if isinstance(removed, Watch):
                        return f"Removed watch #{removed.id}: {removed.description}"
                    return f"Removed #{removed.id} ({removed.kind}): {removed.text}"
                if text is None:
                    raise ToolInputError("replace needs `text`")
                entry = store.replace(key, entry_id, text)
                return f"Replaced #{entry_id} with #{entry.id} ({entry.kind}): {entry.text}"
        except PlayerContextError as exc:
            raise ToolInputError(str(exc)) from exc
        raise ToolInputError("`action` must be add, remove or replace")

    def _player_hint(self) -> str:
        """One line on the player's recorded context, for the planning tools (D-040)."""
        store = PlayerContextStore(self.context_file)
        key = self._save_key()
        watches = refresh_watches(store, key, self.campaign)
        view = store.view(key)
        entries = view.campaign.entries if view.campaign else []
        fired = [w for w, _ in watches if w.fired]
        alert = "".join(
            f" WATCH FIRED #{w.id} at {w.fired}: {w.description} (tell the player)." for w in fired
        )
        latest = self.journal(1)
        since = ""
        if latest and latest[0][2]:
            since = (
                f" Since the previous save ({latest[0][0]}): {len(latest[0][2])} changes "
                "(get_campaign_journal)."
            )
        recorded = self._recorded_dates()
        if len(recorded) >= 2:  # point to the trends for "how has it evolved?" (D-045)
            since += (
                f" The journal holds {len(recorded)} saves from {recorded[0]} to "
                f"{recorded[-1]}: for how the economy, army or growth evolved, use get_trends."
            )
        if not entries and not watches:
            return (
                "_Player context: nothing recorded for this campaign yet. If the player "
                "states goals, wants, limits or decisions in this conversation, record each "
                "with update_player_context and tell them; if they ask to be told when "
                f"something happens, set a watch with create_watch.{since}_"
            )
        counts: dict[str, int] = {}
        for entry in entries:
            label = KINDS[entry.kind].lower() if entry.kind in KINDS else entry.kind
            counts[label] = counts.get(label, 0) + 1
        waiting = len(watches) - len(fired)
        if waiting:
            counts["watches waiting"] = waiting
        listed = ", ".join(f"{n} {label}" for label, n in counts.items()) or "only fired watches"
        return (
            f"_Player context: {listed} recorded for this campaign (get_player_context; "
            f"follow them). Record new ones the player states with update_player_context.{alert}"
            f"{since}_"
        )

    def player_plan(self) -> dict[str, Any]:
        """The player's context and watches as plain values, for the panel (D-041).

        Checks the watches on this save first, so ones that now hold are fired.
        """
        store = PlayerContextStore(self.context_file)
        key = self._save_key()
        results = refresh_watches(store, key, self.campaign)
        view = store.view(key)
        entries = [*(view.campaign.entries if view.campaign else []), *view.player]
        progress = {gid: render_goal(items) for gid, items in self.goal_progress().items()}
        return {
            "entries": [
                {
                    "id": e.id,
                    "kind": e.kind,
                    "label": PANEL_LABELS.get(e.kind, e.kind),
                    "text": e.text,
                    "progress": progress.get(e.id, ""),  # D-061
                }
                for e in entries
            ],
            "waiting": [
                {
                    "id": w.id,
                    "description": w.description,
                    "now": "; ".join(
                        f"{describe(r.condition, self.campaign)} (now {show(r.value)})"
                        for r in readings
                    ),
                }
                for w, readings in results
                if not w.fired
            ],
            "fired": [
                {"id": w.id, "description": w.description, "fired": w.fired}
                for w, _ in results
                if w.fired
            ],
            "since": [
                {"from": start, "to": end, "events": events}
                for start, end, events in self.journal(1)
            ],
        }

    def _track_goal(self, args: dict[str, Any]) -> str:
        if not args["measures"]:
            raise ToolInputError("track_goal needs at least one measure")
        try:
            measures = [validate_measure(item) for item in args["measures"]]
        except GoalError as exc:
            raise ToolInputError(str(exc)) from exc
        for measure in measures:  # names to tags, and keys the game files know
            self._check_measure(measure)
        store = PlayerContextStore(self.context_file)
        try:
            goal = store.track_goal(
                self._save_key(), int(args["goal"]), [measure_dict(m) for m in measures]
            )
        except PlayerContextError as exc:
            raise ToolInputError(str(exc)) from exc
        items = self.goal_progress().get(goal.id, [])
        return f"Goal #{goal.id} measured: {render_goal(items)}"

    def _check_measure(self, measure: Measure) -> None:
        """Resolve countries to tags and check keys against the game files."""
        if measure.kind == "country":
            measure.key = self._tag(measure.key)
        if measure.kind == "metric":
            for field_name in ("country", "other"):
                if measure.condition.get(field_name):
                    measure.condition[field_name] = self._tag(measure.condition[field_name])
        if self.game_dir is None:
            return
        if measure.kind == "mission" and self._missions.mission(measure.key) is None:
            raise ToolInputError(f"No mission '{measure.key}' in the game files.")
        if measure.kind == "formable" and self._decisions.get(measure.key) is None:
            raise ToolInputError(f"No decision '{measure.key}' in the game files.")
        if measure.kind == "provinces" and measure.key not in self._rules.geography:
            raise ToolInputError(
                f"'{measure.key}' is not an area, region or superregion (use the game's key, "
                "such as low_countries_region)."
            )

    def goal_progress(self, live: LiveFigures | None = None) -> dict[int, list[GoalProgress]]:
        """Each measured goal's progress on this save (D-061).

        Args:
            live: The probe mod's newer figures (D-070): measures about the player's own
                numbers read them instead of the save.
        """
        store = PlayerContextStore(self.context_file)
        view = store.view(self._save_key())
        goals = [e for e in (view.campaign.entries if view.campaign else []) if e.track]
        measures = {g.id: [m for m in map(measure_from, g.track) if m] for g in goals}
        return self.measure_progress(measures, live)

    def measure_progress(
        self, measures: dict[Any, list[Measure]], live: LiveFigures | None = None
    ) -> dict[Any, list[GoalProgress]]:
        """Measures on this save, by whatever key groups them (a goal, a roadmap step)."""
        if not measures:
            return {}
        kinds = {m.kind for ms in measures.values() for m in ms}
        missions: dict[str, Any] = {}
        decisions: dict[str, Any] = {}
        geography: dict[str, frozenset[int]] = {}
        cache = self.__dict__.setdefault("_goal_data", {})  # once per save: ~3 seconds
        if self.game_dir is not None:
            if "mission" in kinds:
                if "missions" not in cache:
                    tree = mission_tree(
                        self.campaign, self._missions, self.campaign.player, self._rules
                    )
                    cache["missions"] = {
                        m.mission.name: m for c in tree.columns for m in c.missions
                    }
                missions = cache["missions"]
            if "formable" in kinds:
                if "decisions" not in cache:
                    checks = check_decisions(
                        self.campaign,
                        self._rules,
                        self._decisions,
                        self.campaign.player,
                        self._missions,
                    )
                    cache["decisions"] = {c.decision.name: c for c in checks}
                decisions = cache["decisions"]
            if "provinces" in kinds:
                geography = self._rules.geography
        return {
            goal_id: [
                goal_progress(
                    self.campaign,
                    m,
                    missions=missions,
                    decisions=decisions,
                    geography=geography,
                    live=live.values if live else None,
                )
                for m in items
            ]
            for goal_id, items in measures.items()
        }

    def _pending(self, items: list[Any], today: str, live: dict[str, float] | None) -> list[Any]:
        """What is pending for the player and when (D-088)."""
        tag = self.campaign.player
        ledger = read_ledger(self.campaign, tag)
        balance = None
        if ledger is not None and ledger.recurring_income is not None:
            balance = ledger.recurring_income - (ledger.recurring_expenses or 0.0)
        power = self._power_report(tag) if self._power_rules else None
        conditions = [i.measure.condition for i in items if i.measure.kind == "metric"]
        return pending_dates(
            self.campaign,
            tag,
            today=today,
            goal_conditions=conditions,
            monthly_balance=balance,
            power=power,
            live=live,
        )

    def _create_watch(self, args: dict[str, Any]) -> str:
        raw = args["conditions"]
        if not raw:
            raise ToolInputError("create_watch needs at least one condition")
        try:
            conditions = [validate_condition(item) for item in raw]
            match = validate_match(args.get("match"))
        except WatchError as exc:
            raise ToolInputError(str(exc)) from exc
        for condition in conditions:  # countries by name or tag, stored as tags
            if condition.country:
                condition.country = self._tag(condition.country)
            if condition.other:
                condition.other = self._tag(condition.other)
        key = self._save_key()
        store = PlayerContextStore(self.context_file)
        try:
            watch = store.add_watch(key, args["description"], conditions, match)
        except PlayerContextError as exc:
            raise ToolInputError(str(exc)) from exc
        readings = check(self.campaign, watch)
        now = "; ".join(
            f"{describe(r.condition, self.campaign)}: now {show(r.value)}" for r in readings
        )
        which = "one of the conditions holds" if watch.match == "any" else "all conditions hold"
        state = (
            f"Already {which}: it fires with this save."
            if fires(watch, readings)
            else f"It fires on the first save where {which}."
        )
        return f"Watch #{watch.id} set: {watch.description}. {now}. {state}"

    def _roadmap_status(self) -> tuple[Any, list[Any]]:
        """The campaign's roadmap and each step's status on this save (D-094)."""
        view = PlayerContextStore(self.context_file).view(self._save_key())
        roadmap = roadmap_from(view.campaign.roadmap if view.campaign else None)
        if roadmap is None:
            return None, []
        entries = view.campaign.entries if view.campaign else []
        goals = {e.id: e for e in entries if e.kind == "goal"}
        measures: dict[Any, list[Measure]] = {}
        for number, step in enumerate(roadmap.steps):
            own = [m for m in map(measure_from, step.measures) if m]
            goal = goals.get(step.goal) if step.goal is not None else None
            linked = [m for m in map(measure_from, goal.track) if m] if goal else []
            measures[number] = own + linked
        progress = self.measure_progress(measures)
        year = int(self.campaign.date.split(".")[0])
        found = roadmap_statuses(
            roadmap, [progress.get(n, []) for n in range(len(roadmap.steps))], year
        )
        return roadmap, found

    def roadmap(self) -> dict[str, Any] | None:
        """The panel's Roadmap tab (D-094): the steps and how far each is, or ``None``."""
        roadmap, found = self._roadmap_status()
        return roadmap_view(roadmap, found)

    def _get_roadmap(self, args: dict[str, Any]) -> str:
        roadmap, found = self._roadmap_status()
        return render_roadmap(self.campaign.label(self.campaign.player), roadmap, found)

    def _set_roadmap(self, args: dict[str, Any]) -> str:
        try:
            summary, steps, measures = validate_roadmap(args.get("summary"), args["steps"])
        except RoadmapError as exc:
            raise ToolInputError(str(exc)) from exc
        key = self._save_key()
        store = PlayerContextStore(self.context_file)
        view = store.view(key)
        entries = view.campaign.entries if view.campaign else []
        goals = {e.id for e in entries if e.kind == "goal"}
        for number, (step, items) in enumerate(zip(steps, measures, strict=True), 1):
            if step.goal is not None and step.goal not in goals:
                raise ToolInputError(
                    f"Step {number}: no goal #{step.goal} in this campaign (get_player_context)."
                )
            for measure in items:
                self._check_measure(measure)
            step.measures = [measure_dict(m) for m in items]
        roadmap = Roadmap(summary, steps, self.campaign.date, date.today().isoformat())
        store.set_roadmap(key, roadmap_dict(roadmap))
        roadmap_now, found = self._roadmap_status()
        return (
            render_roadmap(self.campaign.label(self.campaign.player), roadmap_now, found)
            + "\nSaved: it shows in the panel's Roadmap tab.\n"
        )

    def remember_save(self) -> bool:
        """Record this save in the campaign's journal (D-043); once per in-game date.

        Returns:
            Whether a new snapshot was written.
        """
        key = self._save_key()
        campaign_key = PlayerContextStore(self.context_file).campaign_key(key)
        journal = JournalStore(journal_path(self.context_file))
        # The countries picked to compare with are tracked in full (D-049).
        snapshot = take_snapshot(self.campaign, extra=self._picked(), ready=self.ready())
        return journal.record(campaign_key, snapshot)

    def remember_other(self, campaign: Campaign) -> bool:
        """Record another save of this campaign in this campaign's journal (backfill)."""
        campaign_key = PlayerContextStore(self.context_file).campaign_key(self._save_key())
        journal = JournalStore(journal_path(self.context_file))
        return journal.record(campaign_key, take_snapshot(campaign, extra=self._picked()))

    def journal(self, saves: int = JOURNAL_STEPS) -> list[tuple[str, str, list[str]]]:
        """The journal's steps up to this save, newest first (see :func:`journal_entries`)."""
        key = self._save_key()
        view = PlayerContextStore(self.context_file).view(key)
        if view.campaign is None:
            return []
        snapshots = JournalStore(journal_path(self.context_file)).snapshots(view.campaign.key)
        return journal_entries(snapshots, key.date, self.campaign, saves)

    def _get_campaign_journal(self, args: dict[str, Any]) -> str:
        saves = min(max(int(args.get("saves") or JOURNAL_STEPS), 1), 30)
        key = self._save_key()
        view = PlayerContextStore(self.context_file).view(key)
        recorded = 0
        if view.campaign is not None:
            recorded = len(
                JournalStore(journal_path(self.context_file)).snapshots(view.campaign.key)
            )
        return render_journal(self.journal(saves), self.campaign.label(key.tag), recorded)

    def _recorded_dates(self) -> list[str]:
        """Dates of the journal's snapshots up to this save, oldest first (cheap)."""
        key = self._save_key()
        view = PlayerContextStore(self.context_file).view(key)
        if view.campaign is None:
            return []
        snapshots = JournalStore(journal_path(self.context_file)).snapshots(view.campaign.key)
        dates = [str(s.get("date", "")) for s in snapshots]
        return [d for d in dates if _date_key(d) <= _date_key(key.date)]

    def trends(self, countries: list[str] | None = None) -> dict[str, Any]:
        """The journal's numbers up to this save, and its main events, for charts (D-045).

        Args:
            countries: Tags to compare with; by default the ones the player picked
                (D-049), else their rivals.
        """
        key = self._save_key()
        view = PlayerContextStore(self.context_file).view(key)
        if view.campaign is None:
            return {"dates": [], "series": {}, "events": [], "compare": []}
        snapshots = JournalStore(journal_path(self.context_file)).snapshots(view.campaign.key)
        chosen = countries or view.campaign.compare or None
        return trend_data(snapshots, key.date, self.campaign, chosen)

    def _get_trends(self, args: dict[str, Any]) -> str:
        countries = [self._tag(c) for c in args.get("countries") or []][:3]
        data = self.trends(countries or None)
        return render_trends(data, self.campaign.label(self.campaign.player))

    def compare_options(self) -> dict[str, Any]:
        """What the charts can compare with: the countries with a recorded history."""
        key = self._save_key()
        view = PlayerContextStore(self.context_file).view(key)
        tracked: set[str] = set()
        if view.campaign is not None:
            journal = JournalStore(journal_path(self.context_file))
            for snapshot in journal.snapshots(view.campaign.key):
                tracked.update(snapshot.get("others", {}))
        options = sorted(
            (t for t in tracked if t != key.tag and self.campaign.exists(t)),
            key=lambda t: self.campaign.name(t),
        )
        return {
            "picked": self._picked(),
            "options": [{"tag": t, "name": self.campaign.name(t)} for t in options],
        }

    def set_compare(self, countries: list[str]) -> list[str]:
        """Pick the countries the charts compare with (names or tags; none: rivals)."""
        tags = [self._tag(c) for c in countries]
        return PlayerContextStore(self.context_file).set_compare(self._save_key(), tags)

    def _picked(self) -> list[str]:
        view = PlayerContextStore(self.context_file).view(self._save_key())
        return list(view.campaign.compare) if view.campaign else []

    def _show_chart(self, args: dict[str, Any]) -> str:
        chart = CHARTS.get(str(args["chart"]))
        if chart is None:
            raise ToolInputError(f"Unknown chart {args['chart']!r}; one of: {', '.join(CHARTS)}.")
        countries = [str(c) for c in args.get("countries") or []][:3]
        if countries and chart.kind == "compare":
            self.set_compare(countries)  # the panel draws what the player was told
        try:
            write_request(request_path(self.context_file), chart.id)
            shown = True
        except OSError:
            shown = False
        return render_chart(self.trends(), chart, shown)
