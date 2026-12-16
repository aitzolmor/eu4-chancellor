# Architecture

## Data flow

```mermaid
flowchart LR
    subgraph Disk
        S[".eu4 save"]
        G["game files"]
        F["player's files: context, journal, autonomy"]
        X["game.log (probe mod)"]
    end
    subgraph chancellor
        S --> L[save.loader] --> P[save.parser] --> K[context.campaign]
        G --> GD[game.*, cached] --> T
        K --> T[context.tools: Toolbox]
        X --> LV[live.*] --> T
        F <-->|files: locked| PL[player.*] <--> T
        K --> PN[app.ui: the panel]
        T --> PN
        T <--> M[app.mcp_server]
    end
    M <-->|tool calls| C[Claude Desktop]
    C -->|computer use| EU4[the game]
    EU4 --> S
    U((Player)) <--> C
    U <--> PN
```

The player talks to Claude Desktop, which calls the tools through the MCP server; the
panel shows the same `Toolbox`'s results beside the game. Both run at once and share the
player's files. The CLI and the paid API chat (`llm.client`, to be removed, ROADMAP) are
two more front ends over the same tools.

## Modules

| Module | Responsibility | Phase |
| --- | --- | --- |
| `config` | Load settings from the environment, `./.env` and the user's config (`~/.eu4-chancellor/config.env`, D-047) | 1 |
| `discovery` | Find the game's installation (Steam libraries, installed programs, usual folders) and the player's data folder (D-047) | 4 |
| `save.loader` | Locate the newest save; open zip or raw text; detect ironman | 1 |
| `save.parser` | Turn Clausewitz text into nested Python data; `parse_lazy` defers nested blocks so only what is needed gets parsed | 1 |
| `game.localisation` | Readable names from the game's localisation files; detects the player's language | 1 |
| `context.campaign` | Shared, cached view of one loaded save: countries, wars, names, country lookup by name | 2 |
| `context.summarizer` | Build a compact, LLM-friendly Markdown briefing from any country's perspective | 1–2 |
| `context.status` | The campaign at a glance as plain values (`CampaignStatus`) for the desktop panel | 4 |
| `context.advice` | Structured recommendations: rules over the other modules' numbers turned into ranked actions with their facts (D-056) | 6 |
| `llm.local` | Asks a question to a model behind an OpenAI-compatible API (LM Studio, Ollama) with the Chancellor's tools, for measuring other models (D-062) | 4 |
| `evals` | The evaluation set: questions, the tool for each, checks on its output; runs where the set's save exists (D-058) | 4 |
| `context.guide` | Guide: each recommendation kind as steps in the game's interface, named from its localisation (D-059) | 6 |
| `context.alerts` | Ranked alerts (wars, coalitions, truces, economy, stability, imperial reform, missions and nations ready to claim) for the panel | 4 |
| `app.cli` | Command-line entry point (`chancellor`) | 1 |
| `app.clipboard` | Dependency-free clipboard copy (Win32 API, `pbcopy`, `wl-copy`/`xclip`) | 1 |
| `context.war_check` | Who would fight in a hypothetical war, how strong each side is and the coalition risk (`WarCheck`, `CoalitionRisk` + Markdown renderer) | 2 |
| `context.world` | World overview: great powers, rankings, alliance networks, wars, unions, HRE (`WorldOverview` dataclass + renderer) | 2 |
| `game.missions` | Mission series from the game's `missions/` folder (`MissionLibrary`) | 3 |
| `game.modifiers` | Named modifiers and the stats they change (`ModifierLibrary`, `format_effect`) | 3 |
| `game.imperial_reforms` | HRE imperial reforms: order, branches, DLC set, modifiers; the next reform (`ImperialReformLibrary`) | 4 |
| `context.script` | Readable, localised descriptions of trigger and effect script | 3 |
| `context.missions` | A country's mission tree with completed / available / locked status, and each available mission's requirements checked against the save (D-054) | 3 |
| `game.cache` | On-disk cache of parsed game data, invalidated by the files' size and time and by the code that parses them (D-126) | 3 |
| `game.rules` | Culture/religion groups, geography (areas, regions, colonial regions…), scripted triggers | 3 |
| `game.decisions` | Decisions and formable nations from `decisions/` (`DecisionLibrary`) | 3 |
| `context.conditions` | Three-valued evaluator for game conditions (true / false / unknown) | 3 |
| `context.decisions` | Decisions a country can see, with a requirement checklist | 3 |
| `game.events` | Events that show a window, from `events/`: title, trigger, immediate and after effects, options with their trigger, effect and AI weight (D-072) | 6 |
| `context.events` | The event on screen found by its title (placeholders, accents, close matches, the trigger and the option texts to tell events apart), each option read out with hidden effects, costs, red lines and the autonomous mode's verdict (D-072) | 6 |
| `context.targets` | Expansion targets: wanted provinces by owner, with war odds and whether the armies can reach them (`TargetReport`, D-074) | 3 |
| `context.tools` | `Toolbox`: every query as a tool bound to a save, joined from the areas below; what the MCP server, the panel, the CLI and the tests import | 4 |
| `context.toolbox.definitions` | What the model is told about each tool, and the check of the arguments it sends (D-127) | 6 |
| `context.toolbox.base` | What the areas share: the save, the game data read on first use, a country's modifiers, quality and casus belli (D-127) | 6 |
| `context.toolbox.countries` / `wars` / `player` / `actions` / `autonomy` | The tools by area: countries and the world; wars and peace; goals, watches, roadmap and journal; `prepare_action` and `verify_action`; the autonomous mode (D-127) | 6 |
| `llm.client` | `ChancellorAgent`: streaming tool-use loop on the Messages API (caching, thinking, fallbacks) | 4 |
| `app.chat` | Terminal chat: follows the newest save, prints streamed answers and tool calls | 4 |
| `app.mcp_server` | MCP server for Claude Desktop: the same tools over stdio, reloading the newest save | 4 |
| `watcher` | `SaveWatcher`: polls the current save and reports it once it has finished writing; the panel reloads on it | 4 |
| `app.ui` | pywebview panel beside the game: campaign status, alerts, chat-mode switch (D-020, D-021, [UI_DESIGN](UI_DESIGN.md)) | 4 |
| `app.layout` | Window arrangement: `plan_layout` (pure rules: dock on two screens, overlay column on one) and `Docker` (Win32 find, place, restore; per-monitor DPI aware) | 4 |
| `app.state` | Small state kept between sessions (the icon's place, the overlay side, the API spending) as JSON next to the cache | 4 |
| `app.budget` | The API budget: running total across sessions, the cap for the next question (D-028) | 4 |
| `app.api_chat` | The panel's API chat: switched on by the player, answers on a worker thread, streamed to the page as events | 4 |
| `context.power` | Monarch power: costs of the next technologies with their parts, ideas, stability, generals; monthly gain; months to each technology; leaders and advisors (D-029) | 4 |
| `wiki.wikitext` | Wiki pages to plain sections: headings, the game version each was checked for, no markup (D-032) | 4 |
| `player.context` | The player's context per campaign: goals, wants and limits, decisions, notes; matched by campaign id or by country and date; a JSON file in the game's user folder (D-039) | 4 |
| `player.goals` | Goal progress: a recorded goal's measures (missions, decisions, provinces, countries, watch metrics) read from each save (D-061) | 4 |
| `player.roadmap` | The campaign's roadmap: steps Claude drew up (`set_roadmap`), each measured like a goal on every save (done, current, late); stored with the campaign's context (D-094) | 4 |
| `player.watches` | Watches: the player's "tell me when ..." as conditions on metrics read from the save, checked on every save, firing once (D-041) | 4 |
| `live.war_score` | The probe mod's latest war score against each enemy war leader, trusted only for the save's country and date (D-063) | 4 |
| `live.casus_belli` | The probe mod's latest casus belli check, trusted only for the save's country and date; words for the war check and targets (D-051) | 4 |
| `live.probe` / `live.gamelog` | Prototype: a mod that logs values the save lacks (war score, casus belli) and the goal's figures to `logs/game.log`, and its reader (D-044, D-070) | 4 |
| `live.figures` | The probe mod's monthly figures for the player (treasury, stability, technology...), used by goals while autonomy runs when newer than the save (D-070) | 6 |
| `player.journal` | Campaign journal: a snapshot of the player's country per save read, and the changes between consecutive ones (D-043); last month's budget by category (D-053) | 4 |
| `player.backfill` | Older saves grouped by campaign id; the groups the player picks are read into the journal (D-045) | 4 |
| `app/panel_text` | The Python-written texts the panel shows (alerts, journal events, war plan, goal progress, the autonomous diary) in French or Spanish: English templates with placeholders, matched sentence by sentence; unknown text stays English (D-113) | 5 |
| `app/web/charts.js` | The panel's Charts tab: small-multiple SVG line charts of the journal's numbers, with events, hover and a table (D-045); the budget by category (D-053); each chart has an id the model can point to (D-068) | 5 |
| `drill` | Drills of the autonomous mode on the user's saves: the goal's action and the advice through `prepare_action` with the mode's verdicts, checked against `evals/drills*.toml`; or a local model taking the next step (D-073) | 6 |
| `context.autonomy` | The autonomous mode (D-070): its state in `autonomy.json`, the guardrails of each mode, red lines, the stops (goal met, time limit, bankruptcy, a war lost, the player's Stop, setbacks by mode with warnings before them, D-076), and the run's diary and report (D-075) | 6 |
| `context.act` | Act (D-069): an action checked against the save, its steps and rules for computer use, recorded in `actions.json`, and verified on a later save | 6 |
| `player.charts` | The charts the model can name (`show_chart`), the request file the panel watches, and the chart's numbers for the answer (D-068) | 5 |
| `context.wars` | A country's wars: real start, goal, occupations both ways, losses, recorded battles, quarterly war score (D-050) | 4 |
| `context.peace` | What a peace can demand in each war and its war score cost, as the 1.37 peace screen prices it (D-064) | 4 |
| `context.ledger` | Income and expenses by category from the ledger: last month, this year, last year, since the start (D-052) | 4 |
| `context.trade` | A country's trade: home node and share, merchants, power by node, what feeds home, embargoes (D-046) | 4 |
| `game.trade_nodes` | The trade node map from `common/tradenodes`: links, end nodes, what is upstream (D-046) | 4 |
| `wiki.store` | Import `Special:Export` XML into a local SQLite FTS5 index (redirects as aliases); search with BM25 | 4 |
| `context.development` | What developing each province costs, cheapest first, with its parts (D-031) | 4 |
| `game.development_rules` | Its rules: static modifiers, centres of trade, institutions, golden bulls, imperial reforms, event modifiers, climate | 4 |
| `context.pending` | What is pending for the player and when: the goal at this month's rate, constructions, truces ending, the next technology (D-088) | 6 |
| `context.military` | Military quality per country: discipline, morale, tactics, siege ability, damage, unit power and the best general, summed from ideas, policies, advisors, modifiers, army tradition, professionalism and technology; one strength factor per regiment (D-092) | 6 |
| `game.military_rules` | What raises an army's quality, from `technologies/mil.txt`, `ideas`, `policies`, `advisortypes` and `static_modifiers` (cached; D-092) | 6 |
| `context.war_room` | The panel's War tab: each side's forces (regiments by category, men, ships by kind), the score, the peace the score covers, the plan's advice and the sieges with the closest army (D-091) | 6 |
| `context.war_simulation` | The War tab's simulated war: the war check's participants on both sides with their forces, quality and chance of joining, expected and worst-case totals, truce and coalition warnings; and the rivals and neighbours to offer (D-122) | 6 |
| `files` | The state files the panel, the MCP server and the CLI share: written in one step, changed in turns, set aside when unreadable (D-124, D-125) | 6 |
| `context.casus_belli` | Casus belli read from the save when the probe mod is not running: each type's conditions checked with `FROM` the target (D-101) | 6 |
| `game.cb_types` | Casus belli types and their conditions from `common/cb_types` (cached; D-101) | 6 |
| `context.ideas` | Which idea group to take: the groups' modifiers by theme, weighed by what the save shows (war, AE, overextension, debt, subjects, religious unity) (D-103) | 6 |
| `game.ideas` | The basic idea groups from `common/ideas`: category, trigger, ideas and bonus (cached; D-103) | 6 |
| `context.estates` | A country's estates (loyalty, land, privileges granted and grantable) and its forts (mothballed, inland), for `get_estates` and `get_budget` (D-096) | 6 |
| `game.estates` | Each estate's privileges and what they give, from `common/estates` and `common/estate_privileges` (cached; D-096) | 6 |
| `game.positions` | Each province's city on the map, from `map/positions.txt`, for marching days (cached; D-097) | 6 |
| `context.war_plan` | A plan per war: sieges in order, battle or not, land to retake, and what the war score covers for a peace now (D-077) | 6 |
| `context.armies` | Every land army of a country (place, regiments by category, strength, morale, general, march), recruits, and the enemies' armies at war (D-071) | 6 |
| `game.units` | Each unit type's category (infantry, cavalry, artillery, ships) from `common/units` (D-071) | 6 |
| `game.buildings` | Building keys and base costs from `common/buildings`, for `build_building` (D-070) | 6 |
| `game.province_map` | Which provinces touch, from `provinces.bmp`, `adjacencies.csv`, `default.map` and `climate.txt` (sea, lakes, wasteland); land distances and coasts (cached; D-079) | 6 |
| `game.terrain` | Each province's terrain from `map/provinces.bmp`, `terrain.bmp` and `terrain.txt` (sampled, cached) | 4 |
| `context.ae` | The AE of taking given provinces, per receiving country, and who would cross 50 (D-030) | 4 |
| `game.ae_rules` | Its rules: AE per development, casus belli factors, prestige, difficulty, administrative efficiency, culture/religion/Empire factors, province positions | 4 |
| `context.country_effects` | A country's modifiers source by source (ideas, policies, advisors, reforms, privileges, age abilities, religion, active modifiers, tradition, professionalism, absolutism), summed by stat; used for military quality, technology costs and administrative efficiency (D-105) | 6 |
| `context.coring` | What coring each uncored province costs (admin power and months), with its parts (D-033) | 4 |
| `game.coring_rules` | Its rules: coring defines, war exhaustion, corruption, innovativeness, ideas, policies, reforms, privileges, golden bulls, imperial reforms, modifiers | 4 |
| `game.power_rules` | The cost rules behind it, read from `defines.lua`, technologies, institutions, advisor types, idea groups, event and static modifiers | 4 |
| `llm.cost` | Prices per model and the cost of a response from its usage, cache writes and reads included | 4 |
| `app.hotkey` | System-wide shortcut: `parse_hotkey` (pure) and `GlobalHotkey` (`RegisterHotKey` on its own message-loop thread) | 4 |
| `app.frozen` | Running from the packaged executables: which program starts the panel, the CLI or the MCP server, and the windowed entry point (D-108) | 6 |
| `app.notify` | Windows notifications through PowerShell's toast API, for a fired watch or the autonomous mode stopping (D-106) | 6 |
| `save.trim` | Trim a real save to a small text fixture: chosen countries, their provinces, wars and diplomacy (`chancellor trim-save`; D-107) | 6 |
| `plain` | Plain values (dicts, lists) from the structured results, for `--json` (D-107) | 6 |
| `app.shortcut` | The «EU4 Chancellor» shortcut on the Desktop and in the Start menu: `pythonw -m chancellor.app.cli app`, the crown as a `.ico`, written through `WScript.Shell` (D-089) | 4 |
| `app.icon_window` | The floating icon: `render_icon` (pure-Python, anti-aliased drawing) and `FloatingIcon` (native layered window, its own message loop, drag, click, right-click menu) | 4 |

Every query follows the same pattern (D-009): a function takes a `Campaign` and returns
structured data, the CLI renders it as Markdown, and the agent receives it as a tool
result.

The same tools serve a model, the panel and the command line, so a number is computed in
one place. What is still to come is in [ROADMAP.md](ROADMAP.md).

## Design principles

- **Layers only depend downward.** `save` knows nothing about LLMs; `save`, `game`,
  `context`, `player`, `live` and `wiki` never import `app` (a test checks it). This keeps
  the parser testable and reusable.
- **Context is a budget.** A gamestate is tens of MB (millions of tokens). Every layer above
  the parser exists to select and compress — never forward raw gamestate to the model.
- **Pure functions where possible.** Parsing and summarising take data in and return data
  out, which makes fixture-based tests straightforward.
