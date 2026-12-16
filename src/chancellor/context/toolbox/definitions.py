"""What the model is told about each tool, and the check of what it sends back."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from chancellor.context.act import (
    MERCHANT_MODES,
    PEACE_TERMS,
    UNIT_CATEGORIES,
)
from chancellor.context.act import SUPPORTED as ACT_KINDS
from chancellor.context.autonomy import MODES as AUTONOMY_MODES
from chancellor.player.charts import CHARTS
from chancellor.player.watches import (
    metric_list,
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
