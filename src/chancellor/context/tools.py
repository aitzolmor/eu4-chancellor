"""The query functions, exposed to the chat agent as tools (D-009).

Every CLI command has a tool here that calls the same code and returns the same Markdown,
so what the player sees with ``chancellor war-check`` is exactly what the assistant reads.
The tool list is static and ordered, which keeps the request prefix stable for prompt
caching.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from pathlib import Path
from typing import Any

from chancellor.context.act import (
    MERCHANT_MODES,
    PEACE_TERMS,
    RISKY_KINDS,
    UNIT_CATEGORIES,
    ActionError,
    ActionStore,
    actions_path,
    holdings,
    render_prepared,
    render_verified,
    save_name,
    side_effects,
)
from chancellor.context.act import SUPPORTED as ACT_KINDS
from chancellor.context.act import prepare as prepare_action
from chancellor.context.act import verify as verify_action
from chancellor.context.advice import (
    Goal,
    Recommendation,
    goals_from,
    recommend,
    render_recommendations,
)
from chancellor.context.ae import conquest_ae, render_ae_section
from chancellor.context.alerts import ReadyNow, ready_now
from chancellor.context.armies import armies_of, enemies_at_war, render_armies
from chancellor.context.autonomy import (
    DRILL_NOTE,
    MAX_LOANS,
    AutonomyError,
    autonomy_path,
    check_setbacks,
    fresh_conversation_due,
    keep_previous,
    last_progress,
    last_roadmap_step,
    loans_taken,
    render_resume,
    stop_pending,
)
from chancellor.context.autonomy import MODE_ALLOWS as AUTONOMY_ALLOWS
from chancellor.context.autonomy import MODES as AUTONOMY_MODES
from chancellor.context.autonomy import check_stop as check_autonomy_stop
from chancellor.context.autonomy import finish as finish_autonomy
from chancellor.context.autonomy import guard as autonomy_guard
from chancellor.context.autonomy import harms_of as autonomy_harms
from chancellor.context.autonomy import load as load_autonomy
from chancellor.context.autonomy import note as note_autonomy
from chancellor.context.autonomy import pace as autonomy_pace
from chancellor.context.autonomy import render_status as render_autonomy
from chancellor.context.autonomy import save as save_autonomy
from chancellor.context.autonomy import start as start_autonomy
from chancellor.context.campaign import (
    Campaign,
    CountryLookupError,
    ProvinceLookupError,
    _date_key,
    as_list,
)
from chancellor.context.casus_belli import lookup_or_save
from chancellor.context.conditions import Evaluator
from chancellor.context.coring import coring_costs, permanent_claims
from chancellor.context.country_effects import Source, country_effects, total
from chancellor.context.decisions import check_decisions, render_decisions
from chancellor.context.development import development_costs
from chancellor.context.estates import (
    estates_of,
    forts_of,
    interactions_of,
    render_estates,
    render_forts,
)
from chancellor.context.events import find_events, read_option, render_event
from chancellor.context.guide import save_steps
from chancellor.context.ideas import GroupFit, needs_of, rank_groups, render_ideas
from chancellor.context.ledger import read_ledger, render_budget
from chancellor.context.military import Quality, military_quality, side_strength
from chancellor.context.missions import mission_tree, render_missions
from chancellor.context.peace import best_deal, peace_options, render_peace
from chancellor.context.pending import pending as pending_dates
from chancellor.context.power import PowerReport, power_report
from chancellor.context.script import clean_text
from chancellor.context.summarizer import summarize
from chancellor.context.targets import find_targets, render_targets
from chancellor.context.trade import render_trade, trade_line, trade_report
from chancellor.context.war_check import check_war, render_war_check
from chancellor.context.war_plan import WarPlan, render_war_plan, war_plan
from chancellor.context.war_room import war_room
from chancellor.context.war_simulation import war_candidates, war_simulation
from chancellor.context.wars import render_wars, war_reports
from chancellor.context.world import render_world, world_overview
from chancellor.game.ae_rules import AeRules
from chancellor.game.buildings import building_costs
from chancellor.game.cb_types import CbType, cb_types
from chancellor.game.coring_rules import CoringRules
from chancellor.game.decisions import DecisionLibrary
from chancellor.game.development_rules import DevelopmentRules
from chancellor.game.estates import EstateRules, estate_rules
from chancellor.game.events import EventLibrary
from chancellor.game.ideas import IdeaGroupInfo, idea_groups
from chancellor.game.imperial_reforms import ImperialReformLibrary
from chancellor.game.localisation import Localisation
from chancellor.game.military_rules import MilitaryRules
from chancellor.game.missions import MissionLibrary
from chancellor.game.modifiers import ModifierLibrary
from chancellor.game.positions import province_positions
from chancellor.game.power_rules import PowerRules
from chancellor.game.province_map import ProvinceMap
from chancellor.game.rules import GameRules
from chancellor.game.terrain import TerrainMap
from chancellor.game.trade_nodes import TradeGraph
from chancellor.game.units import unit_kinds
from chancellor.live.casus_belli import CasusBelliLookup, load_casus_belli
from chancellor.live.figures import LiveFigures, load_figures
from chancellor.live.gamelog import read_probe
from chancellor.live.war_score import load_war_score
from chancellor.player.charts import CHARTS, render_chart, request_path, write_request
from chancellor.player.context import (
    KINDS,
    PlayerContextError,
    PlayerContextStore,
    SaveKey,
    context_path,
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
    metric_list,
    show,
    validate_condition,
    validate_match,
)
from chancellor.save.parser import LazyBlock, get_all
from chancellor.wiki.store import render_hits, search, wiki_path

WIKI_RESULTS = 4
JOURNAL_STEPS = 6  # journal steps shown by default
# A line added to these tools' results while the wiki is imported, so the model thinks of
# it for the strategy around the numbers (D-036). Queries are examples, in English.
WIKI_HINTS = {
    "get_country_briefing": "'idea groups guide', the country's English name plus "
    "'strategy', 'Holy Roman Empire', 'estates'",
    "get_expansion_targets": "'vassal', 'coalition', 'aggressive expansion', "
    "'casus belli', the target's English name",
    "check_war": "'coalition', 'aggressive expansion', 'peace treaty', 'war score'",
}
# One entry's label in the panel's "Your plan" (KINDS has the section headings).
PANEL_LABELS = {
    "goal": "Goal",
    "preference": "Want / limit",
    "decision": "Decision",
    "note": "Note",
    "player": "About you",
}
# Tools used to plan, whose results end with a line on the player's context (D-040).
PLAYER_HINT_TOOLS = frozenset(
    {
        "get_country_briefing",
        "get_expansion_targets",
        "check_war",
        "get_missions",
        "get_decisions",
    }
)


class ToolInputError(ValueError):
    """The model called a tool with arguments that do not match its schema."""


_COUNTRY = {
    "type": "string",
    "description": "Country tag (e.g. 'BUR') or name in the game's language (e.g. 'Borgoña').",
}

MEASURE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {
            "type": "string",
            "enum": ["mission", "formable", "provinces", "country", "metric"],
        },
        "key": {"type": "string"},
        "count": {"type": "integer"},
        "subjects": {"type": "boolean"},
        "state": {"type": "string", "enum": ["subject", "gone"]},
        "condition": {
            "type": "object",
            "properties": {
                "metric": {"type": "string"},
                "op": {"type": "string", "enum": [">=", "<=", "is"]},
                "value": {"type": ["number", "boolean"]},
                "country": {"type": "string"},
                "other": {"type": "string"},
            },
            "required": ["metric", "op", "value"],
            "additionalProperties": False,
        },
    },
    "required": ["kind"],
    "additionalProperties": False,
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_country_briefing",
        "description": (
            "Briefing of one country from the current save: ruler, stability, economy, "
            "military, territory and overextension, technology and ideas, monarch power "
            "with what it buys (estimated cost of the next technology in each category with "
            "its parts, ideas, stability, generals; monthly gain; months until each next "
            "technology; leaders and advisors; what developing its provinces costs, "
            "cheapest first), "
            "estates, diplomacy, aggressive expansion held against it (who is near or in a "
            "coalition), its place in the Holy Roman Empire (with the next imperial reform), "
            "wars and the countries around "
            "it. For any country other than the player's it also shows "
            "the relation to the player and a strength comparison. Omit `country` for the "
            "player's own country."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"country": _COUNTRY},
            "additionalProperties": False,
        },
    },
    {
        "name": "check_war",
        "description": (
            "Who would fight if `attacker` (default: the player) declared war on `target` "
            "today: the target's allies, subjects, overlord, guarantors, the Holy Roman "
            "Emperor and coalitions, the attacker's allies and subjects, each marked "
            "certain/likely/possible, with regiments and manpower per side, and any truce "
            "(declaring war would break it; end date estimated), any ally of the attacker "
            "bound to defend the target, and the coalition risk: aggressive expansion the "
            "target and its neighbours already hold against the attacker (50 is the "
            "coalition threshold), and an estimate of the AE that taking the provinces the "
            "attacker has claims or cores on would add to each country nearby (who would "
            "cross 50). For the player, the casus belli against the target (their own and their "
            "subjects', which they can use) when the Chancellor probe mod is running in the "
            "game; otherwise it says they are unknown."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"target": _COUNTRY, "attacker": _COUNTRY},
            "required": ["target"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_world_overview",
        "description": (
            "The wider world: great powers, largest countries by development and army, "
            "the alliance networks of the major powers, ongoing wars by size, personal "
            "unions and the Holy Roman Empire."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_missions",
        "description": (
            "A country's mission tree from the game files with progress from the save: "
            "completed, available now (prerequisites done) or locked, with requirements and "
            "rewards (including the bonuses of granted modifiers). Each available mission's "
            "requirements are checked against the save ([x] met, [ ] not met, [?] could not "
            "be checked), with a summary of which can be completed now and which are one "
            "requirement away. Set `brief` for titles and status only. Omit `country` for "
            "the player."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "country": _COUNTRY,
                "brief": {"type": "boolean", "description": "Titles and status only."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_decisions",
        "description": (
            "Formable nations and decisions a country can see, each with a requirement "
            "checklist: met, not met, or not checkable automatically. Set `formables_only` "
            "to list only nations it can form. Omit `country` for the player."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "country": _COUNTRY,
                "formables_only": {"type": "boolean", "description": "Only formable nations."},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_expansion_targets",
        "description": (
            "Where a country should expand: provinces wanted by its available missions, "
            "visible formable nations, claims and cores, grouped by who holds them, with a "
            "war check and a coalition risk against each owner (favourable, even and hard "
            "targets; owners under a truce or defended by your own allies last, high "
            "coalition risk after the rest; provinces held by subjects or allies listed "
            "apart). For the player, the casus belli against each owner when the Chancellor "
            "probe mod is running. Omit `country` for the player."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"country": _COUNTRY},
            "additionalProperties": False,
        },
    },
    {
        "name": "search_wiki",
        "description": (
            "Search the Europa Universalis 4 Wiki (a local copy the player imported) for how "
            "game mechanics work and for strategy: guides, idea groups, diplomacy, warfare, "
            "estates, the Holy Roman Empire, country pages such as Austria. Call it whenever "
            "advice goes beyond the campaign's numbers: choosing idea groups, judging an "
            "expansion plan or a war route, using subjects (vassals, marches, unions), "
            "handling coalitions and aggressive expansion, the Empire, estates, or explaining "
            "a mechanic. The other tools say what the campaign holds; this one says how "
            "experienced players use it. Write the query "
            "with English game terms (e.g. 'coalition', 'core creation cost', 'Austria "
            "strategy'), even when the player writes in another language. Each result gives "
            "the page, section, link and the game version it was last checked for. Numbers "
            "from the save and the computed mechanics in the other tools take precedence; use "
            "the wiki for how things work and for strategy, cite the page, and say so when it "
            "was checked for a much older version than 1.37."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "English game terms to look for."},
                "max_results": {
                    "type": "integer",
                    "description": "How many sections to return (1-8, default 4).",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_player_context",
        "description": (
            "What the player wants in this campaign, from earlier conversations: their "
            "goals, wants and limits (what they rule out), decisions taken and notes, and "
            "what they said about themselves (such as how well they know the game). Call it "
            "at the start of every conversation, before advising, so advice follows the "
            "player's own plans; it carries over between chats and models. Each entry has an "
            "id for update_player_context."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "update_player_context",
        "description": (
            "Record what the player says about their plans so later conversations know it. "
            "`add` an entry of a `kind`: goal (what they want to achieve), preference (what "
            "they want or rule out), decision (something they chose), note, or player "
            "(about the player, not the campaign). `remove` an entry by its id when a goal "
            "is reached or dropped, or `replace` its text when it changes. Record only what "
            "the player states or explicitly agrees to, never your own inference or "
            "suggestion; keep each entry short, in the player's language; and tell the "
            "player what you recorded."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "remove", "replace"]},
                "kind": {
                    "type": "string",
                    "enum": ["goal", "preference", "decision", "note", "player"],
                    "description": "For add.",
                },
                "text": {
                    "type": "string",
                    "description": "For add and replace: one short statement.",
                },
                "entry": {"type": "integer", "description": "For remove and replace: the id."},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
    {
        "name": "create_watch",
        "description": (
            'Set a watch when the player asks to be told when something happens ("tell me '
            'when France is weak enough to attack", "when I have 200 ducats", "when the '
            'truce with Naples ends"). Turn their words into conditions on the metrics '
            "below; all conditions must hold for the watch to fire, or set `match` to 'any' "
            "when one is enough ('when France or Venice declares war'). It is checked on every "
            "save, fires once, and shows in the panel and in the planning tools' results; "
            "get_player_context lists watches with their current values, and "
            "update_player_context removes one by its id. Make vague words concrete and tell "
            "the player the thresholds you chose (for 'weak enough to attack', for example, "
            "war_odds >= 1.5 with no truce). `country` and `other` are names or tags; both "
            "default to the player. Metrics: " + metric_list() + "."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "description": {
                    "type": "string",
                    "description": "What the player asked for, in their words.",
                },
                "conditions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "metric": {"type": "string"},
                            "op": {"type": "string", "enum": [">=", "<=", "is"]},
                            "value": {"type": ["number", "boolean"]},
                            "country": {"type": "string"},
                            "other": {"type": "string"},
                        },
                        "required": ["metric", "op", "value"],
                        "additionalProperties": False,
                    },
                },
                "match": {
                    "type": "string",
                    "enum": ["all", "any"],
                    "description": "all (default): every condition; any: one is enough.",
                },
            },
            "required": ["description", "conditions"],
            "additionalProperties": False,
        },
    },
    {
        "name": "track_goal",
        "description": (
            "Tie one of the player's recorded goals to measures read from every save, so "
            "its progress shows in get_player_context and the panel. Use it right after "
            "recording a goal with update_player_context (or for a goal listed as 'not "
            "measured yet'). Measures, from what the goal says: `mission` (key: a mission "
            "key from get_missions), `formable` (key: a decision key from get_decisions), "
            "`provinces` (key: an area, region or superregion name such as "
            "low_countries_region; `count`: how many, 0 for all; `subjects`: whether the "
            "subjects' provinces count, default true), `country` (key: a name or tag; "
            "`state`: subject or gone), `metric` (`condition`: a watch condition, metric "
            "op value as in create_watch). Replaces the goal's earlier measures. Tell the "
            "player what you measure. Metrics: " + metric_list() + "."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "goal": {"type": "integer", "description": "The goal's id (#n)."},
                "measures": {
                    "type": "array",
                    "items": MEASURE_SCHEMA,
                },
            },
            "required": ["goal", "measures"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_roadmap",
        "description": (
            "The campaign's roadmap: the steps towards the player's goals in order, each "
            "measured on this save (done, current, late), as the panel's Roadmap tab shows "
            "it. Read it when the player asks what is next in the long run or how the plan "
            "is going; with none, it says how to draw one up."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "set_roadmap",
        "description": (
            "Draw up or update the campaign's roadmap (replaces the whole of it; the panel's "
            "Roadmap tab shows it). Use it when the player asks for a plan of the campaign, "
            "built from their goals (get_player_context), the missions (get_missions), the "
            "formable nations (get_decisions) and where to expand (get_expansion_targets). "
            "3 to 8 steps in order, each a big step (a war, an alliance, a formable, a "
            "region), with `why`, the year it should be done `by`, and how it is measured: "
            "`goal` (a recorded goal's id, whose measures count) and/or `measures` (as in "
            "track_goal). Mark `done` a step no measure shows once it is. When updating, keep "
            "the steps that still hold. Tell the player what changed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "Where the roadmap leads, in a sentence or two.",
                },
                "steps": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "why": {"type": "string"},
                            "by": {"type": "integer", "description": "In-game year."},
                            "goal": {"type": "integer", "description": "A goal's id (#n)."},
                            "measures": {"type": "array", "items": MEASURE_SCHEMA},
                            "done": {"type": "boolean"},
                        },
                        "required": ["title"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["steps"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_campaign_journal",
        "description": (
            "What changed in the player's campaign between the saves the Chancellor has "
            "read: provinces gained, lost or cored; wars begun and ended; allies, subjects, "
            "rivals, truces and coalition members gained or lost; a new ruler or heir; ideas "
            "and technology taken; a new Emperor or imperial reform; and the key numbers "
            "(treasury, income, manpower, regiments, development, AE ...), newest first. "
            "Use it for questions about what happened recently, how the campaign is "
            "trending, or to remember what came before this chat."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "saves": {
                    "type": "integer",
                    "description": "How many steps back to show (1-30, default 6).",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_trends",
        "description": (
            "How the player's key numbers moved over the campaign, from the journal's "
            "record of each save read: treasury, monthly income and expenses, manpower, "
            "regiments, development, provinces, prestige, overextension and countries at "
            "50+ AE, as a table of up to 12 dates from the first record to this save, with "
            "the main events (wars, rulers) between them, and the player's development, "
            "regiments and income against their rivals (or the countries the player picked "
            "in the panel, or the up to three `countries` given). Use it for 'how is my "
            "economy doing', 'am I growing', 'am I ahead of France', or to judge a plan "
            "against the trend."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "countries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 3,
                    "description": "Countries to compare with (names or tags); default rivals.",
                }
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "show_chart",
        "description": (
            "Point the player at one chart of the Chancellor panel's Charts tab: the panel "
            "opens the tab and marks the chart, and this returns the numbers the chart "
            "draws so the answer can cite them. Use it when a trend matters to the answer "
            "(the treasury over the last war, income against a rival, where the money "
            "goes), after or instead of get_trends, and name the chart to the player. "
            "Charts: treasury, income_expenses, regiments, manpower, development, "
            "coalition_ae (countries at 50+ AE), income_by_source, recurring_expenses, "
            "one_off_spending, and compare_development, compare_regiments, compare_income "
            "(the player against rivals; `countries` picks up to three others instead, "
            "and the panel keeps that choice)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "chart": {
                    "type": "string",
                    "enum": list(CHARTS),
                    "description": "Which chart to show.",
                },
                "countries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 3,
                    "description": "For the compare_ charts: countries (names or tags).",
                },
            },
            "required": ["chart"],
            "additionalProperties": False,
        },
    },
    {
        "name": "prepare_action",
        "description": (
            "Before carrying out an action in the game for the player with computer use (only "
            "when they asked you to do it): checks it against the save (is the mission still open "
            "and complete, is there power or money enough), gives the numbered steps with the "
            "game's own button names, marks the click to confirm with the player, and the rules "
            "for acting. Kinds, as get_recommendations names them: complete_mission (target: "
            "mission key), form_nation (decision key), buy_technology (adm, dip or mil), "
            "buy_idea, raise_stability, repay_loan, core_province (province id), declare_war "
            "(country); and for playing on your own: take_loan, build_building (province id, with "
            "`building`: marketplace, temple, workshop...), offer_alliance and royal_marriage "
            "(country), make_peace (the enemy war leader, with `terms`: demand, white_peace or "
            "concede; a demand names the exact provinces); armies: recruit_regiment (province id, "
            "with `unit`: infantry, cavalry or artillery), hire_mercenaries (province id, the "
            "capital if omitted), move_army (the army's name or id from get_armies, with `to`: "
            "the destination province id); diplomacy: improve_relations, set_rival and "
            "annex_subject (country), fabricate_claim (province id), choose_idea_group (the "
            "group's key, such as quality_ideas); save_game (a name, optional); economy: "
            "hire_advisor and dismiss_advisor (`category`), set_maintenance (army or navy, with "
            "`level` min or max; min only at peace), develop_province (a province, with "
            "`category`: adm tax, dip production, mil manpower). Before a war, a peace or a red "
            "line the steps begin with a named save to come back to. Afterwards, once the player "
            "saved, call verify_action."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": list(ACT_KINDS)},
                "target": {
                    "type": "string",
                    "description": (
                        "Mission or decision key, adm/dip/mil, a province (id or name) or "
                        "a country."
                    ),
                },
                "building": {
                    "type": "string",
                    "description": "For build_building: the building's key (marketplace...).",
                },
                "terms": {"type": "string", "enum": list(PEACE_TERMS)},
                "demands": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "For make_peace with demands: the provinces to demand (ids or "
                        "names). Omitted: the occupied provinces the war score covers, war "
                        "goal and claims first, then war reparations."
                    ),
                },
                "unit": {"type": "string", "enum": list(UNIT_CATEGORIES)},
                "to": {
                    "type": "string",
                    "description": "For move_army: the destination province (id or name).",
                },
                "category": {
                    "type": "string",
                    "enum": ["adm", "dip", "mil"],
                    "description": "hire_advisor, dismiss_advisor, develop_province.",
                },
                "level": {
                    "type": "string",
                    "enum": ["min", "max"],
                    "description": "set_maintenance.",
                },
                "mode": {
                    "type": "string",
                    "enum": list(MERCHANT_MODES),
                    "description": "send_merchant: collect there, or steer trade on.",
                },
                "why": {
                    "type": "string",
                    "description": (
                        "While playing on your own: why this action, in one sentence "
                        "(it goes into the run's diary)."
                    ),
                },
            },
            "required": ["kind"],
            "additionalProperties": False,
        },
    },
    {
        "name": "verify_action",
        "description": (
            "After an action prepared with prepare_action was carried out and the player "
            "saved: reads the newest save and says whether it is done (the mission "
            "completed, the technology bought, the war declared...). Without `id`, the "
            "latest prepared action."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"id": {"type": "integer", "description": "The action's id."}},
            "additionalProperties": False,
        },
    },
    {
        "name": "start_autonomy",
        "description": (
            "Start the autonomous mode when the player asks Claude to play on its own "
            "towards one of their recorded goals (record it with update_player_context and "
            "measure it with track_goal first). `mode`: prudent (default: nothing that "
            "leaves the country worse off), urgent (accepts loans, mercenaries, stability "
            "hits, AE up to a coalition's edge, even wars) or desperate (only the goal "
            "counts). Red lines ask the player in every mode. `years`: an in-game time "
            "limit. Autonomy switches itself off when the goal is met. Then follow the loop "
            "autonomy_status gives."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "goal": {"type": "integer", "description": "The goal's id (#n)."},
                "mode": {"type": "string", "enum": list(AUTONOMY_MODES)},
                "years": {"type": "integer", "description": "In-game years at most."},
                "drill": {
                    "type": "boolean",
                    "description": (
                        "A drill: choose and check actions as in a real run, but never "
                        "touch the game; say what you would click instead."
                    ),
                },
            },
            "required": ["goal"],
            "additionalProperties": False,
        },
    },
    {
        "name": "autonomy_status",
        "description": (
            "While playing autonomously, call it before every action: it says whether to "
            "go on or STOP (the player pressed Stop, the goal is met, the time limit "
            "passed, the country is bankrupt or losing a war, stability at -3, rebels "
            "holding the capital or several provinces, war exhaustion or overextension "
            "past the mode's limit, a coalition formed), warnings before those, the "
            "goal's progress, the mode's rules and the loop to follow. A stop ends the "
            "autonomous mode."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "autonomy_resume",
        "description": (
            "When the player asks you to carry on the autonomous mode in a new conversation "
            "(«continúa el modo autónomo»): the brief of the run so far (goal, mode, your "
            "latest plan, actions to verify, the latest diary) followed by the status and "
            "the loop. Call it first in that conversation, then follow the loop."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "autonomy_note",
        "description": (
            "While playing on your own: write one line in the run's diary, which the player "
            "reads in the panel and in the final report: the option you chose in an event "
            "and why, a plan, something you saw on screen. Actions are written by "
            "prepare_action (give it `why`), checks by verify_action."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "stop_autonomy",
        "description": "End the autonomous mode, when the player says so in the chat.",
        "input_schema": {
            "type": "object",
            "properties": {"reason": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_trade",
        "description": (
            "A country's trade, read from the save: its home trade node and its share of "
            "the trade power there, what it collects there each month, where its merchants "
            "are and whether each collects or steers, its light ships protecting trade, its "
            "trade power and share in every node (home first, then the nodes that feed it, "
            "nearest first), the nodes feeding home where it has no power, and who embargoes "
            "it. Use it for any question about trade income, merchants, trade steering or "
            "where to put a trade capital or centre of trade. Omit `country` for the player."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"country": _COUNTRY},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_event",
        "description": (
            "When an event window is on screen: give its title as the window shows it (or "
            "the event id) and, if several events could share it, the options' texts. It "
            "finds the event in the game files and says what each option does: the effects "
            "in words, the hidden effects the tooltip leaves out, the events it fires next, "
            "its costs and red lines, and how often the AI picks it. While the autonomous "
            "mode runs, each option also gets the mode's verdict: choose an allowed one."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "The title on screen, or an id."},
                "options": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "The options' texts on screen, in order.",
                },
            },
            "required": ["title"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_war_plan",
        "description": (
            "A plan for each of the player's wars: what to do now (ask for peace, seek or "
            "avoid battle, retake land), the enemy provinces to besiege in order (the war "
            "goal, forts, the capital, claims and cores, then the richest; harsh winters "
            "flagged), the armies on both sides, and what the war score covers now. "
            "`enemy` picks the war against that country."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"enemy": _COUNTRY},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_armies",
        "description": (
            "A country's land armies from the save: each army's name and id, where it "
            "stands (province id, owner, occupier), its infantry, cavalry and artillery, "
            "men, strength, morale, general, and where it is marching; regiments being "
            "recruited; and, at war, the enemies' armies. Use it before moving or "
            "recruiting troops (prepare_action move_army, recruit_regiment). Omit "
            "`country` for the player."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"country": _COUNTRY},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_wars",
        "description": (
            "A country's wars in detail, from the save: when each began (the declaration), "
            "the war goal and who controls it, both sides, every province one side occupies "
            "of the other (with development, by owner), the losses of each side in battle, "
            "to attrition and in ships, some recorded battles, participation, and the war "
            "score the game recorded at its last quarterly check. Use it for anything about a "
            "war in progress: how it is going, what to demand at the peace, whether to make "
            "a separate peace. The war score is against the enemy war leader: monthly when "
            "the probe mod runs, otherwise the game's last quarterly check. "
            "Omit `country` for the player."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"country": _COUNTRY},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_idea_groups",
        "description": (
            "Which idea group to take next: the slots used, the groups taken, and the open "
            "groups the country may pick ranked by how well their modifiers fit what the "
            "save shows (war, aggressive expansion, overextension, debt, subjects, "
            "religious unity), with what each gives. Use it before advising or choosing an "
            "idea group (prepare_action choose_idea_group), and weigh it with the player's "
            "goals and search_wiki. Omit `country` for the player."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"country": _COUNTRY},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_estates",
        "description": (
            "A country's estates: each one's loyalty and land, its granted privileges and "
            "the ones it can be granted (with their keys and land share), and the crown "
            "land. Use it before granting or revoking a privilege or seizing land "
            "(prepare_action grant_privilege, revoke_privilege, seize_land), or for a "
            "question about estates, crown land or absolutism. Omit `country` for the player."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"country": _COUNTRY},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_budget",
        "description": (
            "Where a country's money comes from and where it goes, from the ledger in the "
            "save: income by source (taxation, production, trade, gold, vassals, war "
            "reparations...) and expenses by category (army, fleet and fort maintenance, "
            "advisors, state maintenance, interest, buildings...), for last month, this year "
            "so far and last year, the recurring balance, and the largest spending since the "
            "campaign began. Use it for any question about a deficit, debt, what to cut or "
            "how to earn more. Omit `country` for the player."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"country": _COUNTRY},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_recommendations",
        "description": (
            "What the player should do now: a ranked list of concrete actions, each with "
            "the facts behind it and the tool with the details. Built from rules over the "
            "save: missions and nations ready to claim, a deficit or loans, monarch power "
            "near the cap or a technology to buy, overextension and the cheapest cores, "
            "the best expansion targets (odds, coalition risk, casus belli when known), "
            "aggressive expansion to let cool down, missions one requirement away. Marks "
            "the ones that touch the player's recorded goals, and gives each one's steps in "
            "the game (screens and buttons, in the game's language). Use it for 'what should I "
            "do?', 'what next?' or at the start of a session; then weigh the options with "
            "the player's goals and say which to take first. Omit `country` for the player."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"country": _COUNTRY},
            "additionalProperties": False,
        },
    },
    {
        "name": "get_peace_options",
        "description": (
            "What a peace can demand in each of the player's wars, and what each demand "
            "costs in war score, as the game's 1.37 peace screen prices it: every province "
            "of the enemy side that is occupied, a claim or core, or the war goal (0.8 x "
            "development each, with whether it is occupied and whose claim it is: none "
            "means more aggressive expansion), releasing an enemy's subject (at most 100), "
            "war reparations, gold, annulling treaties; with the war score to spend and "
            "each enemy's development with and without its subjects. Use it before "
            "advising a peace: a deal can only spend the war score it has."
        ),
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


@dataclass
class _Field:
    kind: type
    required: bool = False


_SCHEMAS: dict[str, dict[str, _Field]] = {
    "get_country_briefing": {"country": _Field(str)},
    "check_war": {"target": _Field(str, required=True), "attacker": _Field(str)},
    "get_world_overview": {},
    "get_missions": {"country": _Field(str), "brief": _Field(bool)},
    "get_decisions": {"country": _Field(str), "formables_only": _Field(bool)},
    "get_expansion_targets": {"country": _Field(str)},
    "get_recommendations": {"country": _Field(str)},
    "search_wiki": {"query": _Field(str, required=True), "max_results": _Field(int)},
    "get_player_context": {},
    "get_campaign_journal": {"saves": _Field(int)},
    "get_trends": {"countries": _Field(list)},
    "show_chart": {"chart": _Field(str, required=True), "countries": _Field(list)},
    "prepare_action": {
        "kind": _Field(str, required=True),
        "target": _Field(str),
        "building": _Field(str),
        "terms": _Field(str),
        "demands": _Field(list),
        "unit": _Field(str),
        "to": _Field(str),
        "why": _Field(str),
        "category": _Field(str),
        "level": _Field(str),
        "mode": _Field(str),
    },
    "get_estates": {"country": _Field(str)},
    "get_idea_groups": {"country": _Field(str)},
    "verify_action": {"id": _Field(int)},
    "start_autonomy": {
        "goal": _Field(int, required=True),
        "mode": _Field(str),
        "years": _Field(int),
        "drill": _Field(bool),
    },
    "autonomy_status": {},
    "stop_autonomy": {"reason": _Field(str)},
    "autonomy_note": {"text": _Field(str, required=True)},
    "autonomy_resume": {},
    "get_trade": {"country": _Field(str)},
    "get_wars": {"country": _Field(str)},
    "get_armies": {"country": _Field(str)},
    "get_war_plan": {"enemy": _Field(str)},
    "get_event": {"title": _Field(str, required=True), "options": _Field(list)},
    "get_peace_options": {},
    "get_budget": {"country": _Field(str)},
    "create_watch": {
        "description": _Field(str, required=True),
        "conditions": _Field(list, required=True),
        "match": _Field(str),
    },
    "track_goal": {
        "goal": _Field(int, required=True),
        "measures": _Field(list, required=True),
    },
    "get_roadmap": {},
    "set_roadmap": {"summary": _Field(str), "steps": _Field(list, required=True)},
    "update_player_context": {
        "action": _Field(str, required=True),
        "kind": _Field(str),
        "text": _Field(str),
        "entry": _Field(int),
    },
}


# Game data the toolbox loads lazily; shared when the save changes (see with_campaign).
# Words a model may write for the player's own country instead of omitting `country`.
PLAYER_WORDS = frozenset(
    {"player", "the player", "me", "my country", "mine", "myself", "self", "root", "you", "yours"}
)
_GAME_DATA = ("_missions", "_decisions", "_rules", "_modifiers", "_trade_graph")


class Toolbox:
    """Runs tools against one loaded save; game data is loaded on first use."""

    def __init__(
        self,
        campaign: Campaign,
        game_dir: Path | None,
        context_file: Path | None = None,
        game_log: Path | None = None,
    ) -> None:
        """Bind the tools to a campaign and, optionally, the game installation.

        Args:
            campaign: The loaded save.
            game_dir: The game installation, for the tools that read game files.
            context_file: Where the player's context is kept (:func:`context_path`);
                the app's state folder by default.
            game_log: The game's ``logs/game.log``, where the probe mod writes the casus
                belli (D-051); ``None`` leaves them out.
        """
        self.campaign = campaign
        self.game_dir = game_dir
        self.context_file = context_file or context_path(None)
        self.game_log = game_log

    @property
    def definitions(self) -> list[dict[str, Any]]:
        """Tool definitions for the Messages API (stable order for prompt caching)."""
        return TOOL_DEFINITIONS

    def with_campaign(self, campaign: Campaign) -> Toolbox:
        """A toolbox for another save that reuses the game data already loaded here."""
        other = Toolbox(campaign, self.game_dir, self.context_file, self.game_log)
        for name in _GAME_DATA:
            if name in self.__dict__:  # cached_property values live in the instance dict
                other.__dict__[name] = self.__dict__[name]
        return other

    def run(self, name: str, arguments: Any) -> str:
        """Run a tool and return its Markdown output.

        Raises:
            ToolInputError: If the arguments do not match the tool's schema.
            CountryLookupError: If a country name matches nothing or several countries.
            KeyError: If the tool does not exist.
        """
        args = validate(name, arguments)
        handler: Callable[[dict[str, Any]], str] = getattr(self, f"_{name}")
        text = handler(args)
        hint = WIKI_HINTS.get(name)
        if hint and wiki_path().is_file():
            text = (
                f"{text.rstrip()}\n\n_For the strategy behind these numbers, search_wiki has "
                f"the game wiki; for example {hint}._\n"
            )
        if name in PLAYER_HINT_TOOLS:
            text = f"{text.rstrip()}\n\n{self._player_hint()}\n"
        return text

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

    # --- handlers -----------------------------------------------------------------------

    def _get_country_briefing(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        development = (self._development_rules, self._rules) if self.game_dir else None
        text = summarize(
            self.campaign,
            tag,
            reforms=self._imperial_reforms,
            power_rules=self._power_rules,
            development=development,
            coring=self._coring_rules if self.game_dir else None,
            power_effects=self._effects(tag),
            coring_options=self._coring_options(tag),
            live_war_score=load_war_score(self.campaign, self.game_log).data
            if tag == self.campaign.player
            else None,
        )
        if self.game_dir is not None:  # a pointer to the trade tool (D-046)
            line = trade_line(trade_report(self.campaign, self._trade_graph, tag))
            if line:
                text = f"{text.rstrip()}\n\n_{line}_\n"
        return text

    def _get_event(self, args: dict[str, Any]) -> str:
        library = self._events
        title = str(args["title"])
        options = [str(o) for o in args.get("options") or []]
        possible = None
        if self.game_dir is not None:
            evaluator = Evaluator(self.campaign, self._rules, self.campaign.player)

            def possible(event: Any) -> bool | None:
                if event.kind != "country_event" or not event.trigger:
                    return None
                return evaluator.country(event.trigger)

        events = find_events(self.campaign, library, title, options, possible)
        path = autonomy_path(self.context_file)
        state = load_autonomy(path)
        mode = state.mode if state is not None and state.running else None
        if state is not None and state.running and events:  # the run's diary (D-075)
            found = events[0]
            text = f"«{self.campaign.loc.get(found.title, '') or title}» (`{found.id}`)"
            if len(events) > 1:
                text += f", or one of {len(events) - 1} more with this title"
            note_autonomy(state, self._today(), "event", text, event=found.id)
            save_autonomy(path, state)
        modifiers = self._modifiers if self.game_dir is not None else None
        return render_event(self.campaign, events, library, modifiers, mode, title, self._english)

    def _get_war_plan(self, args: dict[str, Any]) -> str:
        enemy = self._tag(str(args["enemy"])) if args.get("enemy") else None
        plans = self.war_plans(enemy)
        if enemy and not plans:
            raise ToolInputError(f"You are not at war with {self.campaign.name(enemy)}.")
        return render_war_plan(self.campaign, plans)

    def war_plans(self, enemy: str | None = None) -> list[WarPlan]:
        """A plan for each of the player's wars (or the one against ``enemy``; D-077)."""
        wars = war_reports(self.campaign, self.campaign.player)
        total = len(wars)
        if enemy:
            wars = [w for w in wars if enemy in w.their_side]
        live = load_war_score(self.campaign, self.game_log).data
        return [
            war_plan(
                self.campaign,
                w,
                live=live,
                wars=total,
                kinds=self._unit_kinds,
                province_map=self._province_map,
                strengths=self.strengths([*w.our_side, *w.their_side])
                if self.game_dir is not None
                else None,
                positions=self._positions,
                terrain=self._terrain,
            )
            for w in wars
        ]

    def war_room(self) -> list[dict[str, Any]]:
        """The panel's War tab: each war's forces, score, peace and objectives (D-091)."""
        rooms = []
        for plan in self.war_plans():
            tags = [*plan.war.our_side, *plan.war.their_side]
            qualities = (
                {t: q for t in tags if (q := self.military_quality(t)) is not None}
                if self.game_dir is not None
                else None
            )
            rooms.append(war_room(self.campaign, plan, self._unit_kinds, qualities))
        return rooms

    def war_simulation(self, target: str) -> dict[str, Any]:
        """The panel's war simulation (D-122): both sides of a war on ``target``."""
        report = check_war(
            self.campaign, self._tag(target), self.campaign.player, **self._call_to_arms_inputs()
        )
        tags = [p.tag for p in (*report.attackers, *report.defenders)]
        qualities = (
            {t: q for t in tags if (q := self.military_quality(t)) is not None}
            if self.game_dir is not None
            else None
        )
        return war_simulation(self.campaign, report, self._unit_kinds, qualities)

    def war_candidates(self) -> list[dict[str, Any]]:
        """Rivals and neighbours to offer in the war simulation (D-122)."""
        return war_candidates(self.campaign)

    def _get_armies(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        kinds = unit_kinds(self.game_dir) if self.game_dir is not None else None
        return render_armies(self.campaign, tag, kinds)

    def _get_wars(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        live = load_war_score(self.campaign, self.game_log) if tag == self.campaign.player else None
        return render_wars(
            self.campaign, war_reports(self.campaign, tag), live=live.data if live else None
        )

    def _get_peace_options(self, args: dict[str, Any]) -> str:
        wars = war_reports(self.campaign, self.campaign.player)
        live = load_war_score(self.campaign, self.game_log).data
        options = [peace_options(self.campaign, w, live=live, wars=len(wars)) for w in wars]
        return render_peace(self.campaign, options)

    def _peace_deal(self, enemy: str, demands: list[Any], mode: str | None = None) -> Any:
        """The demands of a peace with ``enemy``: the ones asked for, or the best (D-093).

        With the game files the deal's AE is estimated (D-099); while the autonomous mode
        runs, a deal it chose itself drops unclaimed provinces, largest first, until the
        AE is within the mode's limits.
        """
        wars = war_reports(self.campaign, self.campaign.player)
        war = next((w for w in wars if enemy in w.their_side), None)
        if war is None:
            return None
        live = load_war_score(self.campaign, self.game_log).data
        options = peace_options(self.campaign, war, live=live, wars=len(wars))
        try:
            wanted = [self.campaign.resolve_province(str(d)) for d in demands]
            deal = best_deal(options, wanted or None)
        except (ProvinceLookupError, ValueError) as exc:
            raise ToolInputError(str(exc)) from exc
        if deal is None or self.game_dir is None:
            return deal
        deal.ae = self._deal_ae(deal)
        allowed = AUTONOMY_ALLOWS.get(mode or "", frozenset()) if mode else None
        while allowed is not None and not wanted and deal.ae_harm not in (None, *allowed):
            unclaimed = [p for p in deal.provinces if not p.claimant]
            if not unclaimed:
                break
            deal = deal.without(max(unclaimed, key=lambda p: p.development))
            deal.ae = self._deal_ae(deal)
        return deal

    def _deal_ae(self, deal: Any) -> Any:
        """The AE of a deal's provinces; those a subject claims go to it and add none."""
        player = self.campaign.player
        taken = [p.province for p in deal.provinces if p.claimant in ("", player)]
        extra = self._extra_efficiency(player)
        return conquest_ae(self.campaign, self._ae_rules, self._rules, taken, None, extra)

    def _get_budget(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        forts = forts_of(self.campaign, tag, self._province_map)
        budget = render_budget(self.campaign, read_ledger(self.campaign, tag))
        return budget.rstrip("\n") + "\n" + render_forts(self.campaign, forts)

    def _get_estates(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        if self.game_dir is None:
            return render_estates(self.campaign, tag, estates_of(self.campaign, tag))
        possible = self._privilege_possible(tag)
        evaluator = Evaluator(self.campaign, self._rules, tag, self._missions)
        effects = self._effects(tag) or []
        summed: dict[str, float] = {}
        for _source, values in effects:
            for stat, value in values.items():
                if stat.endswith("_influence_modifier"):
                    summed[stat] = summed.get(stat, 0.0) + value
        rules = self._estate_rules
        estates = estates_of(self.campaign, tag, rules, possible, evaluator.country, summed)
        interactions = interactions_of(self.campaign, tag, rules, evaluator.country)
        return render_estates(self.campaign, tag, estates, interactions=interactions)

    def _privilege_possible(self, tag: str) -> Callable[[Any], bool | None]:
        """Whether a privilege's conditions hold for ``tag`` (``None``: unknown; D-098)."""
        evaluator = Evaluator(self.campaign, self._rules, tag, self._missions)

        def possible(privilege: Any) -> bool | None:
            found = [evaluator.country(block) for block in privilege.conditions]
            return False if False in found else None if None in found else True

        return possible

    def _power_report(self, tag: str) -> PowerReport:
        """Monarch power, with the technology cost changes of ideas, reforms... (D-105)."""
        return power_report(self.campaign, self._power_rules, tag, self._effects(tag))

    def _effects(self, tag: str, active: bool = False) -> list[Source] | None:
        """The country's modifiers by source (D-105); ``None`` without the game files.

        Args:
            tag: The country.
            active: Whether to count its active (event) modifiers too.
        """
        if self.game_dir is None:
            return None
        evaluator = Evaluator(self.campaign, self._rules, tag, self._missions)
        return country_effects(
            self.campaign,
            tag,
            self._military_rules,
            advisor_types=self._advisor_types(tag),
            modifiers=self._modifiers if active else None,
            imperial=self._imperial_reforms,
            holds=evaluator.country,
        )

    def _call_to_arms_inputs(self) -> dict[str, Any]:
        """Diplomatic reputation and map distances for allies' calls to arms (D-109)."""
        if self.game_dir is None:
            return {}
        reputations: dict[str, float] = {}
        distances: dict[tuple[str, str], float | None] = {}

        def reputation(tag: str) -> float | None:
            if tag not in reputations:
                effects = self._effects(tag, active=True) or []
                reputations[tag] = total(effects, "diplomatic_reputation")[0]
            return reputations[tag]

        def distance(one: str, other: str) -> float | None:
            if (one, other) not in distances:
                distances[(one, other)] = self._nearest(one, other)
            return distances[(one, other)]

        return {"reputation": reputation, "distance": distance}

    def _nearest(self, one: str, other: str) -> float | None:
        """Map pixels between two countries' nearest provinces (``None`` if unknown)."""
        positions = self._positions or {}

        def cities(tag: str) -> list[tuple[float, float]]:
            owned = as_list((self.campaign.country(tag) or {}).get("owned_provinces"))
            return [positions[p] for p in owned if isinstance(p, int) and p in positions]

        mine, theirs = cities(one), cities(other)
        if not mine or not theirs:
            return None
        return min(math.dist(a, b) for a in mine for b in theirs)

    def _extra_efficiency(self, tag: str) -> float:
        """Administrative efficiency beyond technology's: absolutism, reforms... (D-105)."""
        effects = self._effects(tag, active=True)
        return total(effects, "administrative_efficiency")[0] if effects else 0.0

    def _coring_options(self, tag: str) -> dict[str, Any]:
        """What coring costs also depend on (D-105): efficiency, permanent claims, ideas."""
        if self.game_dir is None:
            return {}

        def enemy_core_creation(holder: str) -> float:
            effects = self._effects(holder) if self.campaign.exists(holder) else None
            return total(effects, "enemy_core_creation")[0] if effects else 0.0

        return {
            "extra_efficiency": self._extra_efficiency(tag),
            "permanent": permanent_claims(
                self.campaign, tag, self._missions, self._rules.geography
            ),
            "enemy_core_creation": enemy_core_creation,
        }

    def idea_fits(self, tag: str) -> list[GroupFit]:
        """The idea groups the country can take, best fit first (D-103)."""
        evaluator = Evaluator(self.campaign, self._rules, tag, self._missions)

        def allowed(group: Any) -> bool | None:
            return evaluator.country(group.trigger) if group.trigger else True

        return rank_groups(self.campaign, tag, self._idea_groups, allowed)

    def _get_idea_groups(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        self._game_dir()  # the groups are in the game files
        ranked = self.idea_fits(tag)
        power = self._power_report(tag) if self._power_rules else None
        slots = (len(power.idea_groups), power.idea_slots) if power else None
        points = dict(power.points) if power else None
        needs = needs_of(self.campaign, tag)
        return render_ideas(self.campaign, tag, ranked, needs, slots, points)

    def _trade_node(self, query: str) -> str:
        """A trade node's key from its key or its name in the game's language."""
        wanted = query.strip().lower()
        block = self.campaign.gamestate.get("trade", {})
        trade = block.parse() if isinstance(block, LazyBlock) else block
        nodes = [
            str(n.get("definitions"))
            for n in (get_all(trade, "node") if isinstance(trade, dict) else [])
            if isinstance(n, dict)
        ]
        if not nodes:
            return query.strip()
        for node in nodes:
            if node.lower() == wanted or self.campaign.text(node).lower() == wanted:
                return node
        raise ToolInputError(f"No trade node '{query}' (get_trade names the nodes).")

    def _get_trade(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        report = trade_report(self.campaign, self._trade_graph, tag)
        return render_trade(self.campaign, report)

    def _check_war(self, args: dict[str, Any]) -> str:
        target = self._tag(args["target"])
        attacker = self._tag(args.get("attacker"))
        report = check_war(self.campaign, target, attacker, **self._call_to_arms_inputs())
        tags = [p.tag for p in (*report.attackers, *report.defenders)]
        qualities = (
            {t: q for t in tags if (q := self.military_quality(t)) is not None}
            if self.game_dir is not None
            else None
        )
        live = load_war_score(self.campaign, self.game_log).data
        text = render_war_check(self.campaign, report, self._casus_belli([target]), qualities, live)
        if self.game_dir is None:
            return text
        extra = self._extra_efficiency(attacker or self.campaign.player)
        section = render_ae_section(
            self.campaign, self._ae_rules, self._rules, target, attacker, extra
        )
        return f"{text}\n{section}"

    def _get_world_overview(self, args: dict[str, Any]) -> str:
        return render_world(self.campaign, world_overview(self.campaign))

    def _get_missions(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        tree = mission_tree(self.campaign, self._missions, tag, self._rules)
        brief = bool(args.get("brief"))
        return render_missions(self.campaign, tree, brief=brief, modifiers=self._modifiers)

    def _get_decisions(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        checks = check_decisions(
            self.campaign,
            self._rules,
            self._decisions,
            tag,
            missions=self._missions,
            formables_only=bool(args.get("formables_only")),
        )
        return render_decisions(self.campaign, tag, checks, self._modifiers)

    def _get_player_context(self, args: dict[str, Any]) -> str:
        key = self._save_key()
        store = PlayerContextStore(self.context_file)
        results = refresh_watches(store, key, self.campaign)
        view = store.view(key)
        lines = watch_lines(self.campaign, results)
        progress = {gid: render_goal(items) for gid, items in self.goal_progress().items()}
        aside = unreadable_files(self.context_file)
        return render_context(view, key, self.campaign.label(key.tag), lines, progress, aside)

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

    def ready(self) -> ReadyNow | None:
        """What the player can claim on this save (D-055).

        ``None`` without the game files. Computed once per save (about 3 seconds).
        """
        if self.game_dir is None:
            return None
        if "_ready_now" not in self.__dict__:
            self.__dict__["_ready_now"] = ready_now(
                self.campaign, self._rules, self._missions, self._decisions
            )
        return self.__dict__["_ready_now"]

    def remember_other(self, campaign: Campaign) -> bool:
        """Record another save of this campaign in this campaign's journal (backfill)."""
        campaign_key = PlayerContextStore(self.context_file).campaign_key(self._save_key())
        journal = JournalStore(journal_path(self.context_file))
        return journal.record(campaign_key, take_snapshot(campaign, extra=self._picked()))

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

    def _recorded_dates(self) -> list[str]:
        """Dates of the journal's snapshots up to this save, oldest first (cheap)."""
        key = self._save_key()
        view = PlayerContextStore(self.context_file).view(key)
        if view.campaign is None:
            return []
        snapshots = JournalStore(journal_path(self.context_file)).snapshots(view.campaign.key)
        dates = [str(s.get("date", "")) for s in snapshots]
        return [d for d in dates if _date_key(d) <= _date_key(key.date)]

    def journal(self, saves: int = JOURNAL_STEPS) -> list[tuple[str, str, list[str]]]:
        """The journal's steps up to this save, newest first (see :func:`journal_entries`)."""
        key = self._save_key()
        view = PlayerContextStore(self.context_file).view(key)
        if view.campaign is None:
            return []
        snapshots = JournalStore(journal_path(self.context_file)).snapshots(view.campaign.key)
        return journal_entries(snapshots, key.date, self.campaign, saves)

    def _get_trends(self, args: dict[str, Any]) -> str:
        countries = [self._tag(c) for c in args.get("countries") or []][:3]
        data = self.trends(countries or None)
        return render_trends(data, self.campaign.label(self.campaign.player))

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

    def _prepare_action(self, args: dict[str, Any]) -> str:
        path = autonomy_path(self.context_file)
        running = load_autonomy(path)
        if running is not None and running.stop_requested:  # Stop comes first (D-124)
            return self._autonomy_status({})
        kind, target = str(args["kind"]), args.get("target")
        if kind in COUNTRY_ACTIONS and target:
            target = self._tag(str(target))
        try:  # provinces by name too: ids guessed by the model were wrong (D-081)
            if kind in PROVINCE_ACTIONS and target:
                target = str(self.campaign.resolve_province(str(target)))
            if kind == "move_army" and args.get("to"):
                args = {**args, "to": str(self.campaign.resolve_province(str(args["to"])))}
        except ProvinceLookupError as exc:
            raise ToolInputError(str(exc)) from exc
        extra: dict[str, Any] = {}
        if kind == "build_building":
            building = str(args.get("building") or "").strip().lower()
            costs = building_costs(self.game_dir) if self.game_dir is not None else {}
            if costs and building and building not in costs:
                raise ToolInputError(
                    f"No building '{building}' in the game files; one of: {', '.join(costs)}."
                )
            extra |= {"building": building or None, "building_cost": costs.get(building)}
        if kind in ("grant_privilege", "revoke_privilege") and target:
            privilege = self._estate_rules.privileges.get(str(target)) if self.game_dir else None
            if self.game_dir is not None and privilege is None:
                raise ToolInputError(
                    f"No privilege '{target}' in the game files (get_estates lists them)."
                )
            extra["privilege"] = privilege
            if privilege is not None and kind == "grant_privilege":
                extra["privilege_allowed"] = self._privilege_possible(self.campaign.player)(
                    privilege
                )
        if kind in ("send_merchant", "recall_merchant") and target:
            target = self._trade_node(str(target))
            extra["mode"] = args.get("mode")
        if kind == "make_peace":
            extra["terms"] = args.get("terms")
            if (args.get("terms") or "demand") == "demand" and target:
                mode = running.mode if running is not None and running.running else None
                extra["deal"] = self._peace_deal(str(target), args.get("demands") or [], mode)
        if kind == "recruit_regiment":
            extra["unit"] = args.get("unit")
        if kind == "move_army":
            extra["to"] = args.get("to")
        tag = self.campaign.player
        if self.game_dir is not None and kind in ("complete_mission", "form_nation"):
            ready = self.ready()
            extra["ready_missions"] = ready.missions if ready else None
            extra["ready_formables"] = ready.formables if ready else None
            decision = self._decisions.get(str(target)) if kind == "form_nation" else None
            extra["forms"] = decision.forms if decision else None
        if kind in ("hire_advisor", "dismiss_advisor", "develop_province", "set_maintenance"):
            extra |= {"category": args.get("category"), "level": args.get("level")}
        if self._power_rules and kind in ("hire_advisor", "dismiss_advisor"):
            extra["hired"] = self._hired_advisors()
        if self.game_dir is not None and kind == "develop_province" and target:
            costs = development_costs(
                self.campaign, self._development_rules, self._rules, self.campaign.player
            )
            extra["development_cost"] = next(
                (c.cost for c in costs if str(c.province) == str(target)), None
            )
        if self._power_rules and kind == "choose_idea_group":
            power = self._power_report(tag)
            extra["free_idea_slots"] = max(power.idea_slots - len(power.idea_groups), 0)
        if self._power_rules and kind in ("buy_technology", "buy_idea", "raise_stability"):
            power = self._power_report(tag)
            tech = power.techs.get(str(target)) if kind == "buy_technology" else None
            extra |= {
                "tech_cost": tech.cost if tech else None,
                "idea_cost": power.idea_cost if kind == "buy_idea" else None,
                "stability_cost": power.stability_cost if kind == "raise_stability" else None,
            }
        if self.game_dir is not None and kind == "core_province" and target:
            costs = coring_costs(
                self.campaign, self._coring_rules, self._rules, tag, **self._coring_options(tag)
            )
            extra["core_cost"] = next((c.cost for c in costs if str(c.province) == target), None)
        try:
            prepared = prepare_action(self.campaign, kind, target, **extra)
        except ActionError as exc:
            raise ToolInputError(str(exc)) from exc
        state = load_autonomy(path)
        verdict = None
        if state is not None and state.running:
            facts = self._action_facts(kind, target) | self._spending_facts(
                kind, prepared.action, state
            )
            if kind == "make_peace":
                facts["terms"] = args.get("terms") or "demand"
                deal = extra.get("deal")
                facts["ae"] = deal.ae_harm if deal is not None else None
            if kind == "move_army" and prepared.possible:
                facts |= self._battle_facts(prepared.action.before)
            verdict = autonomy_guard(state.mode, kind, facts)
        # A named save comes first before anything risky (D-087).
        risky = kind in RISKY_KINDS or (verdict is not None and verdict.verdict == "ask")
        if state is not None and state.running and not risky:
            harms, red = autonomy_harms(kind, facts)
            risky = bool(red) or bool(harms & {"even_war", "even_battle", "coalition", "ae_edge"})
        if risky and prepared.possible and kind != "save_game":
            name = save_name(prepared.action.title, self._today())
            prepared.action.before |= {"save_name": name, "save_asked": time.time()}
            prepared.steps = [*save_steps(self.campaign, name), *prepared.steps]
        if state is not None and stop_pending(path, state):  # pressed while this was checked
            return self._autonomy_status({})
        prepared.action.before["holdings"] = holdings(self.campaign, tag)
        if kind == "save_game":
            prepared.action.before["save_asked"] = time.time()
        recorded = None
        if prepared.possible and (verdict is None or verdict.verdict != "refuse"):
            recorded = ActionStore(actions_path(self.context_file)).add(prepared.action)
            if state is not None and state.running:
                state.actions.append(recorded.id)
        if state is not None and state.running:  # the run's diary (D-075)
            if not prepared.possible:
                outcome = "not possible on this save"
            elif verdict is not None and verdict.verdict == "refuse":
                outcome = f"refused by the {state.mode} mode"
            elif verdict is not None and verdict.verdict == "ask":
                outcome = "to ask the player (a red line)"
            else:
                outcome = "allowed"
            why = str(args.get("why") or "").strip()
            title = prepared.action.title + (f" (#{recorded.id})" if recorded else "")
            note_autonomy(
                state,
                self._today(),
                "action",
                f"{title}: {outcome}" + (f". Why: {why}" if why else ""),
                action=str(recorded.id) if recorded else "",
                allowed=kind if outcome == "allowed" else "",
            )
            save_autonomy(path, state)
        mode = state.mode if verdict is not None and state is not None else None
        text = render_prepared(self.campaign, prepared, verdict, mode)
        if state is not None and state.running and state.drill:
            text = f"{DRILL_NOTE}\n\n{text}"
        return text

    def _action_facts(self, kind: str, target: Any) -> dict[str, Any]:
        """What the autonomous mode's guard needs to know about an action (D-070)."""
        if kind != "declare_war" or not target:
            return {}
        report = check_war(
            self.campaign, str(target), self.campaign.player, **self._call_to_arms_inputs()
        )
        ours = report.totals("attackers", worst_case=False).regiments
        theirs = report.totals("defenders", worst_case=True).regiments
        odds = ours / theirs if theirs else float(ours > 0) * 99.0
        odds *= self._quality_ratio(report)  # what each regiment is worth (D-092)
        risk = report.coalition_risk.level if report.coalition_risk else None
        return {"odds": odds, "coalition": risk, "cb": self._has_casus_belli(str(target))}

    def _has_casus_belli(self, target: str) -> str:
        """``yes``, ``none`` (the mod checked) or ``unknown`` (the save may miss some)."""
        data = self._casus_belli([target]).data
        if data is None:
            return "unknown"
        if data.against(target):
            return "yes"
        return "none" if data.covers(target) and data.source != "save" else "unknown"

    def _spending_facts(self, kind: str, action: Any, state: Any) -> dict[str, Any]:
        """What an action costs the treasury, for the autonomous mode's guard (D-124)."""
        if kind == "take_loan":
            return {"loans": loans_taken(state), "max_loans": MAX_LOANS.get(state.mode)}
        tag = self.campaign.player
        ledger = read_ledger(self.campaign, tag)
        if kind == "build_building" and action.before.get("cost") is not None:
            live = load_figures(self.campaign, self.game_log)
            treasury = (live.values if live else {}).get("treasury")
            if treasury is None:
                treasury = (self.campaign.country(tag) or {}).get("treasury") or 0.0
            # Buildings allowed since this save are not in its treasury yet.
            spent = sum(
                float(a.before.get("cost") or 0.0)
                for a in ActionStore(actions_path(self.context_file)).all()
                if a.kind == kind
                and a.id in state.actions
                and a.status == "prepared"
                and a.prepared_on == self.campaign.date
            )
            left = float(treasury) - spent - float(action.before["cost"])
            return {"left": left, "expenses": ledger.recurring_expenses}
        income, expenses = ledger.recurring_income, ledger.recurring_expenses
        if income is None or expenses is None or self.campaign.wars_of(tag):
            return {}
        return {"balance": income - expenses}

    def military_quality(self, tag: str) -> Quality | None:
        """A country's military quality (D-092), or ``None`` without the game files."""
        if self.game_dir is None:
            return None
        cache = self.__dict__.setdefault("_qualities", {})
        if tag not in cache:
            cache[tag] = military_quality(
                self.campaign,
                tag,
                self._military_rules,
                advisor_types=self._advisor_types(tag),
                modifiers=self._modifiers,
            )
        return cache[tag]

    def _advisor_types(self, tag: str) -> list[str]:
        if self._power_rules is None:
            return []
        from chancellor.context.power import _advisors  # noqa: PLC0415

        people, _power = _advisors(
            self.campaign, self.campaign.country(tag) or {}, self._power_rules
        )
        return [p.kind.replace(" ", "_") for p in people]

    def strengths(self, tags: list[str]) -> dict[str, float]:
        """Each country's strength per regiment (1.0 for all without the game files)."""
        found = {}
        for tag in tags:
            quality = self.military_quality(tag)
            found[tag] = quality.strength if quality is not None else 1.0
        return found

    def _quality_ratio(self, report: Any) -> float:
        """Attackers' strength per regiment over the defenders' (1.0 when unknown)."""
        if self.game_dir is None:
            return 1.0
        sides = []
        for side in (report.attackers, report.defenders):
            members = [p for p in side if p.regiments]
            qualities = [self.military_quality(p.tag) for p in members]
            if not members or any(q is None for q in qualities):
                return 1.0
            sides.append(side_strength(qualities, [p.regiments for p in members]))  # type: ignore[arg-type]
        return sides[0] / sides[1] if sides[1] else 1.0

    def _battle_facts(self, before: dict[str, Any]) -> dict[str, Any]:
        """The moving army's regiments and the enemy's at its destination (D-071)."""
        tag = self.campaign.player
        ours = next((a for a in armies_of(self.campaign, tag) if a.id == before.get("army")), None)
        there = sum(
            a.size
            for foe in enemies_at_war(self.campaign, tag)
            for a in armies_of(self.campaign, foe)
            if a.location == before.get("to")
        )
        foes = [
            a.tag
            for foe in enemies_at_war(self.campaign, tag)
            for a in armies_of(self.campaign, foe)
            if a.location == before.get("to")
        ]
        strengths = self.strengths([tag, *foes])
        theirs = sum(strengths[f] for f in foes) / len(foes) if foes else 1.0
        quality = strengths[tag] / theirs if theirs else 1.0
        return {"ours": ours.size if ours else 0, "enemy_there": there, "quality": quality}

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

    def _hired_advisors(self) -> dict[str, str]:
        """The advisors hired now, category → name (D-090)."""
        from chancellor.context.power import _advisors  # noqa: PLC0415

        country = self.campaign.country(self.campaign.player) or {}
        people, power = _advisors(self.campaign, country, self._power_rules)
        rules = self._power_rules.advisor_categories
        hired = {}
        for person in people:
            category = rules.get(person.kind.replace(" ", "_"))
            if category and category not in hired:
                hired[category] = person.name
        return hired if hired or not power else {c: "?" for c in power}

    def _saves(self) -> dict[str, float] | None:
        """Save name (without ``.eu4``) → when it was written, if the folder is known."""
        if self.game_log is None:
            return None
        folder = self.game_log.parent.parent / "save games"
        if not folder.is_dir():
            return None
        return {p.stem: p.stat().st_mtime for p in folder.glob("*.eu4")}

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

    def _today(self, live: LiveFigures | None = None) -> str:
        """The game's date: the probe mod's when it is newer than the save (D-070)."""
        live = live or load_figures(self.campaign, self.game_log)
        return live.date if live is not None else self.campaign.date

    def _stop_autonomy(self, args: dict[str, Any]) -> str:
        path = autonomy_path(self.context_file)
        state = load_autonomy(path)
        if state is None or not state.running:
            return "# Autonomous mode: off\n\nIt was not running.\n"
        reason = str(args.get("reason") or "the player asked in the chat")
        note_autonomy(state, self._today(), "stop", reason)
        save_autonomy(path, finish_autonomy(state, "stopped", reason))
        return render_autonomy(self.campaign, state, None, None)

    def _verify_action(self, args: dict[str, Any]) -> str:
        store = ActionStore(actions_path(self.context_file))
        actions = store.all()
        wanted = args.get("id")
        action = next((a for a in reversed(actions) if wanted is None or a.id == wanted), None)
        if action is None:
            raise ToolInputError(
                "No prepared action"
                + (f" with id {wanted}." if wanted else "; use prepare_action.")
            )
        result = verify_action(self.campaign, action)
        saved = action.before.get("save_name")
        saves = self._saves()
        asked = float(action.before.get("save_asked") or 0.0)
        if action.kind == "save_game" and saves is not None:
            found = saves.get(saved, -1.0) >= asked - SAVE_CLOCK_SLACK
            result = (found, f"«{saved}» is {'in' if found else 'not in'} the save folder")
        elif saved and saves is not None and result[0] is not None:
            made = "was made first"
            if saved not in saves:
                made = "was not found: it was skipped"
            elif saves[saved] < asked - SAVE_CLOCK_SLACK:
                made = "is an older file: it was not made for this action"
            result = (result[0], f"{result[1]}; the save «{saved}» {made}")
        if result[0] is not None:  # what the action was not meant to change (D-124)
            also = side_effects(self.campaign, action)
            if also:
                result = (
                    result[0],
                    f"{result[1]}. CHECK, also changed since it was prepared: {'; '.join(also)}",
                )
        if result[0] is not None:
            action.status = "done" if result[0] else "not_done"
            action.checked_on = self.campaign.date
            store.update(action)
            path = autonomy_path(self.context_file)
            state = load_autonomy(path)
            if state is not None and action.id in state.actions:  # the run's diary (D-075)
                word = "done" if result[0] else "not done"
                note_autonomy(
                    state,
                    self.campaign.date,
                    "verified",
                    f"{action.title} (#{action.id}): {word}, {result[1]}",
                    done="yes" if result[0] else "no",
                    action=str(action.id),
                )
                save_autonomy(path, state)
        return render_verified(self.campaign, action, result)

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

    def _save_key(self) -> SaveKey:
        campaign = self.campaign
        return SaveKey(campaign.campaign_id, campaign.player, campaign.date)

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

    def _search_wiki(self, args: dict[str, Any]) -> str:
        query = str(args["query"])
        limit = min(max(int(args.get("max_results") or WIKI_RESULTS), 1), 8)
        try:
            return render_hits(query, search(query, limit))
        except FileNotFoundError as exc:
            return str(exc)

    def _get_expansion_targets(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        report = find_targets(
            self.campaign, self._rules, self._missions, self._decisions, tag, self._province_map
        )
        owners = [t.owner for t in report.targets] if tag == self.campaign.player else []
        return render_targets(self.campaign, report, casus_belli=self._casus_belli(owners))

    def _casus_belli(self, targets: list[str]) -> CasusBelliLookup:
        """The probe mod's casus belli, else those the save shows against ``targets`` (D-101)."""
        probe = load_casus_belli(self.campaign, self.game_log)
        if self.game_dir is None:
            return probe

        def evaluator_for(tag: str) -> Evaluator:
            return Evaluator(self.campaign, self._rules, tag, self._missions)

        return lookup_or_save(probe, self.campaign, self._cb_types, evaluator_for, targets)

    def _get_recommendations(self, args: dict[str, Any]) -> str:
        tag = self._tag(args.get("country"))
        found, goals, missing = self.recommendations(tag)
        return render_recommendations(self.campaign, found, goals, tag, missing)

    def recommendations(self, tag: str) -> tuple[list[Recommendation], list[Goal], list[str]]:
        """What a country could do next, with the player's goals and what is unknown.

        Returns:
            The recommendations, the player's goals they were weighed with, and the data
            that was missing (said in the output).
        """
        player = tag == self.campaign.player
        goals: list[Goal] = []
        if player:
            view = PlayerContextStore(self.context_file).view(self._save_key())
            goals = goals_from(view.campaign.entries if view.campaign else [])
        missing = []
        inputs: dict[str, Any] = {}
        # The probe mod's casus belli and live war score (D-051, D-063), for the player.
        cb = load_casus_belli(self.campaign, self.game_log) if player else None
        if cb is not None and cb.data is not None:
            inputs["casus_belli"] = cb.data
        else:
            missing.append(
                (cb.reason if cb else "Casus belli are only known for the player's country").rstrip(
                    "."
                )
            )
        live = load_war_score(self.campaign, self.game_log) if player else None
        wars = war_reports(self.campaign, tag)
        if self.game_dir is None:
            missing.append("missions, nations, monarch power, coring and targets (no game files)")
        else:
            inputs |= {
                "ready": (
                    self.ready()
                    if player
                    else ready_now(self.campaign, self._rules, self._missions, self._decisions, tag)
                ),
                "tree": mission_tree(self.campaign, self._missions, tag, self._rules),
                "power": (self._power_report(tag) if self._power_rules else None),
                "coring": coring_costs(
                    self.campaign, self._coring_rules, self._rules, tag, **self._coring_options(tag)
                ),
                "ideas": self.idea_fits(tag)[:1],
                "targets": find_targets(
                    self.campaign,
                    self._rules,
                    self._missions,
                    self._decisions,
                    tag,
                    self._province_map,
                ),
            }
        found = recommend(
            self.campaign,
            tag=tag,
            ledger=read_ledger(self.campaign, tag),
            goals=goals,
            wars=wars,
            live=live.data if live else None,
            **inputs,
        )
        return found, goals, missing

    # --- helpers ------------------------------------------------------------------------

    def _tag(self, country: str | None) -> str:
        # Smaller models write "player" or "me" for the player instead of leaving the
        # field out (D-062); those words are no country's name.
        if not country or " ".join(country.lower().split()) in PLAYER_WORDS:
            return self.campaign.player
        return self.campaign.resolve_country(country)

    def _game_dir(self) -> Path:
        if self.game_dir is None:
            raise ToolInputError("This tool needs the game files, and EU4_GAME_DIR is not set.")
        return self.game_dir

    @cached_property
    def _missions(self) -> MissionLibrary:
        return MissionLibrary.load(self._game_dir())

    @cached_property
    def _decisions(self) -> DecisionLibrary:
        return DecisionLibrary.load(self._game_dir())

    @cached_property
    def _military_rules(self) -> MilitaryRules:
        return MilitaryRules.load(self._game_dir())

    @cached_property
    def _positions(self) -> dict[int, tuple[float, float]] | None:
        """Each province's city on the map, for marching days (D-097)."""
        return province_positions(self.game_dir) if self.game_dir is not None else None

    @cached_property
    def _terrain(self) -> TerrainMap | None:
        """Each province's terrain, for marching days and supply limits (D-097)."""
        return TerrainMap.load(self.game_dir) if self.game_dir is not None else None

    @cached_property
    def _idea_groups(self) -> dict[str, IdeaGroupInfo]:
        """The basic idea groups from the game files (D-103)."""
        return idea_groups(self._game_dir())

    @cached_property
    def _cb_types(self) -> dict[str, CbType]:
        """The casus belli types whose conditions decide them (D-101)."""
        return cb_types(self._game_dir())

    @cached_property
    def _estate_rules(self) -> EstateRules:
        """The estates' privileges from the game files (D-096)."""
        return estate_rules(self._game_dir())

    @cached_property
    def _unit_kinds(self) -> dict[str, str] | None:
        """Unit type → category, from the game files (D-071)."""
        return unit_kinds(self.game_dir) if self.game_dir is not None else None

    @cached_property
    def _province_map(self) -> ProvinceMap | None:
        """Optional: without the map files, distances are left out (D-079)."""
        return ProvinceMap.load(self.game_dir) if self.game_dir else None

    @cached_property
    def _english(self) -> Localisation | None:
        """The game's English texts: the wiki is in English (D-084)."""
        if self.game_dir is None:
            return None
        try:
            return Localisation.load(self.game_dir, "english")
        except OSError:
            return None

    @cached_property
    def _events(self) -> EventLibrary:
        return EventLibrary.load(self._game_dir())

    @cached_property
    def _rules(self) -> GameRules:
        return GameRules.load(self._game_dir())

    @cached_property
    def _modifiers(self) -> ModifierLibrary:
        return ModifierLibrary.load(self._game_dir())

    @cached_property
    def _development_rules(self) -> DevelopmentRules:
        return DevelopmentRules.load(self._game_dir())

    @cached_property
    def _ae_rules(self) -> AeRules:
        return AeRules.load(self._game_dir())

    @cached_property
    def _trade_graph(self) -> TradeGraph:
        return TradeGraph.load(self._game_dir())

    @cached_property
    def _coring_rules(self) -> CoringRules:
        return CoringRules.load(self._game_dir())

    @cached_property
    def _power_rules(self) -> PowerRules | None:
        """Optional: without the game files the briefing leaves out what points buy."""
        return PowerRules.load(self.game_dir) if self.game_dir else None

    @cached_property
    def _imperial_reforms(self) -> ImperialReformLibrary | None:
        """Optional: briefings work without the game files, just without the next reform."""
        return ImperialReformLibrary.load(self.game_dir) if self.game_dir else None


# Actions whose target is a province, given by id or name (D-081).
PROVINCE_ACTIONS = (
    "core_province",
    "build_building",
    "fabricate_claim",
    "recruit_regiment",
    "hire_mercenaries",
    "develop_province",
    "mothball_fort",
    "reactivate_fort",
)
SAVE_CLOCK_SLACK = 2.0  # seconds a file's clock may differ from this one's
# Actions whose target is a country, given by name or tag.
COUNTRY_ACTIONS = (
    "declare_war",
    "offer_alliance",
    "royal_marriage",
    "make_peace",
    "improve_relations",
    "set_rival",
    "annex_subject",
)


def validate(name: str, arguments: Any) -> dict[str, Any]:
    """Check tool arguments against the tool's schema.

    Tool inputs arrive as model output (and, with streamed inputs, may be truncated), so
    they are validated before anything runs.

    Raises:
        KeyError: Unknown tool.
        ToolInputError: Wrong shape, unknown or missing fields, or wrong types.
    """
    schema = _SCHEMAS[name]
    if not isinstance(arguments, dict):
        raise ToolInputError(f"{name} expects an object of arguments")
    unknown = set(arguments) - set(schema)
    if unknown:
        raise ToolInputError(f"{name} got unknown arguments: {', '.join(sorted(unknown))}")
    for field, spec in schema.items():
        if field not in arguments:
            if spec.required:
                raise ToolInputError(f"{name} needs `{field}`")
            continue
        value = arguments[field]
        if not isinstance(value, spec.kind) or (spec.kind is str and not value.strip()):
            raise ToolInputError(f"{name}: `{field}` must be a {spec.kind.__name__}")
    return arguments


__all__ = ["TOOL_DEFINITIONS", "CountryLookupError", "ToolInputError", "Toolbox", "validate"]
