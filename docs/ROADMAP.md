# Roadmap

Each phase ends with something usable. Tick boxes as work lands.
Phases were reordered on 2026-11-12 (D-009): query tools and game knowledge come before
the chat, so the chat agent has something worth calling from day one.

## Phase 0 — Understand the save format

Goal: know exactly where every piece of data we need lives in a `.eu4` file.

- [x] Confirm local saves are non-ironman text (`EU4txt` header) — game 1.37
- [x] Identify the two on-disk layouts: zip archive (manual saves) and raw text (autosaves)
- [x] Locate game install, user data folder, `continue_game.json` and localisation files
- [x] Extract a real save and map the top-level keys of `meta` and `gamestate`
- [x] Locate the player country block and list the fields needed for a summary
- [x] Locate wars and diplomacy blocks
- [x] Map war internals, armies, estates, relations and ruler references
- [x] Map advisors and province internals (ledger category indices: D-052; advisors in
  the provinces' history, blockades, spy actions and sieges under way: SAVE_FORMAT)
- [x] Document findings in [SAVE_FORMAT.md](SAVE_FORMAT.md)
- [x] Decide parsing strategy (own parser vs. existing library) — D-003, D-008
- [x] Trim small fixtures from a real save into `tests/fixtures/` (D-107):
  `chancellor trim-save`; `austria_1535_trimmed.txt` (Austria and Poland, 132 KB)

## Phase 1 — Summary to clipboard (MVP) ✅

Goal: `chancellor summary` prints a compact briefing of the player's situation and copies
it to the clipboard, ready to paste into any chat.

- [x] `save.loader`: find the current save (prefer `continue_game.json`, fall back to newest
  file), open zip or raw text, return `meta` + `gamestate` text
- [x] `save.parser`: parse Clausewitz text into Python structures, with lazy parsing
- [x] `context.summarizer`: economy, military, stability/legitimacy, overextension
- [x] `context.summarizer`: active wars with sides and war goal (war score is not in the save)
- [x] `context.summarizer`: allies, rivals, subjects, neighbours with relative strength
- [x] Map tags (`CAS`) and province ids to readable names (`game.localisation`)
- [x] `app.cli`: `summary` command with `--save`, `--copy`, `--output`, `--language`
- [x] Unit tests against fixtures; checked on all 23 local saves (≤2.6 s, ≤1.2k tokens)
- [x] Income/expense breakdown by category (D-052)
- [x] Advisors and generals in the briefing (with the monarch power section, D-029)

## Phase 2 — Query tools

Goal: context about *any* country or question, not just the player. Every query is a
function returning structured data, rendered as Markdown by the CLI and later exposed to
the chat agent as a tool (D-009).

- [x] `context.campaign`: shared, cached access to a loaded save (countries, wars, names)
- [x] Resolve countries by tag or display name, accent- and case-insensitive
- [x] `chancellor country <name>`: the briefing from any country's perspective, including
  its relation to the player
- [x] `chancellor war-check <name>`: who would defend the target (allies, guarantors,
  overlord, subjects, Emperor, coalitions), combined strength of each side, shared allies
- [x] War check: truces, with an estimated end date (D-017)
- [x] War check: casus belli without the probe mod (D-101), from each type's conditions
  in `common/cb_types` checked against the save
- [x] War check: AI willingness to answer calls to arms (D-095), scored from the wiki's
  factors the save holds (trust, attitudes, defensive war, truces, other wars, war
  exhaustion, debt, the caller's ruler's diplomacy)
- [x] Calls to arms checked against the declare-war window (D-109): another war -1000,
  diplomatic reputation +5 a point, war exhaustion -5, debt -2.5 a month, a distant war
- [x] Diplomatic reputation matches the game's tooltip (9.46, D-109)
- [x] Calls to arms (D-116): a stability hit (-50 a point, the wiki's figure) when joining
  breaks a royal marriage with the enemy; the odds and the ally's low manpower as notes,
  not points (the game weighs them, with no figure in the files or the wiki)
- [x] `chancellor world`: great powers, rankings, alliance networks, major wars, unions, HRE
- [x] Structured return types (dataclasses) shared by CLI rendering and agent tools
  (D-107): briefings are a `Briefing` of keyed sections; `--json` prints the structured
  result of `summary`, `country`, `war-check` and `world`
- [x] Run from any folder: `chancellor setup` finds the game and the player's folder
  and writes `~/.eu4-chancellor/config.env` (D-047)

## Phase 3 — Game knowledge

Goal: the assistant knows the game's content and can cross it with the campaign state.

- [x] Parse mission trees from `missions/` (requirements, rewards, claims granted)
- [x] Parse decisions and formable nations from `decisions/`
- [x] Condition evaluator with three-valued logic (`context.conditions`): ~60 country and
  province conditions, scripted triggers, geography, culture/religion groups
- [x] `chancellor decisions [<country>] [--formables]`: visible decisions with a met / not
  met / unchecked requirement checklist
- [x] Cache parsed game files on disk, and scan two levels of the save in one pass
  (`decisions` 10.3 s → 6.2 s; other commands 4–5 s, now dominated by the save scan)
- [x] Evaluate mission triggers to tell "available" from "completable now" (D-054)
- [x] Index events from `events/` (D-072: `get_event`, options with hidden effects)
- [x] Index idea groups from `common/ideas` for idea-group advice (D-103):
  `get_idea_groups`, and a recommendation for an empty slot
- [x] `chancellor missions [<country>]`: mission tree with completion status from the save
- [x] Readable trigger/effect descriptions (`context.script`), localised names and tooltips
- [x] Resolve modifier effects (`common/event_modifiers`, triggered modifiers) so rewards show
  their real bonuses (99.9% of mission modifier grants)
- [x] `chancellor targets`: provinces wanted by available missions, visible formables, claims
  and cores, grouped by owner, with a war check against each (favourable / even / hard)
- [ ] Wiki lookup as a complementary source for strategy and mechanics

## Phase 4 — Chat workspace with agent

Goal: a desktop app docked beside the game where Claude answers questions and gathers its
own context with the Phase 2–3 tools. See [VISION.md](VISION.md) for the comfort goal.

- [x] `config`: load API key, save dir and model from `.env`
- [x] `llm.client`: Claude API agent with streaming, prompt caching, adaptive thinking,
  refusal fallbacks and a validated tool-use loop
- [x] Expose Phase 2–3 queries as tools (`context.tools`, six tools)
- [x] `chancellor chat`: terminal chat; reloads the save when the game writes a new one and
  tells the model earlier results may be stale
- [x] `chancellor mcp`: MCP server so Claude Desktop uses the same tools with a Claude
  subscription (no API key, no per-question billing); `chancellor mcp-config` prints the
  Claude Desktop entry
- [ ] First live run with a real API key; tune the system prompt and effort
- [x] Desktop app design: hybrid chat (D-020), pywebview shell (D-021), layout and views
  in [UI_DESIGN.md](UI_DESIGN.md)
- [x] `app.ui`: pywebview panel with the header (country, date, save) and key numbers
  (`chancellor app`, optional `ui` extra)
- [x] `watcher`: background save watching with live refresh of the panel; a save is
  reported once it has stopped changing (the terminal chat still checks before each
  question)
- [x] Alerts: wars, coalition and countries at 50+ AE, truces with rivals or neighbours
  ending within two years, losses, loans, overextension, war exhaustion, negative
  stability, monarch power near the cap, an imperial reform ready
- [x] Alerts: missions or formables that became available since the previous save
  (D-055): a panel alert while any is ready, and a journal line when one becomes ready
- [x] `app.layout`: docked layout on two screens and undock; on one screen a floating,
  draggable icon that opens the panel and Claude Desktop as an overlay (D-022), shown
  only while the game is in front; verified live with EU4 running as administrator; the
  icon is a native, truly round window (D-023)
- [x] Docking: follow a screen appearing or dropping while the app runs, remember the
  icon's place, let the player choose the overlay side, and move the rarely used
  actions into a menu (D-027; docking over Miracast verified 2026-11-14)
- [x] Docking: dock automatically at start (D-106), once Claude Desktop is open;
  `CHANCELLOR_AUTO_DOCK=0` turns it off
- [x] Quick questions (copy the prompt and bring Claude Desktop forward) and a
  system-wide hotkey, `Ctrl+Shift+Space` by default (D-026); verified live on two
  screens with EU4 running as administrator. Sending them to the API tab comes with
  that tab
- [x] API chat tab behind the player's chat-mode switch (D-020), on a budget (D-028):
  priced responses, a cap per question, a running total across sessions, Sonnet 5.5
- [x] Evaluation set of real questions with expected answers (D-058): `evals/*.toml`,
  run by `chancellor eval` and by `pytest` where the set's save exists
- [ ] Answer quality of the chat. First live question (2026-11-14, Sonnet 5.5 at
  `medium`, $0.031): "how is my campaign going?" used only the briefing and the world
  overview; the facts were right and the diagnosis pointed the right way (AE near a
  coalition), but the advice was generic or wrong for the game: spend ~390 military
  points on military technology (not enough) or on generals (Austria has enough), "only
  declare war with a casus belli" (always true). Needs game knowledge in the prompt or
  the tools (technology costs, what points are worth), more tools per question, or a
  higher effort; measure it with the evaluation set above
  - [x] Game mechanics computed in the tools (D-029): the briefing says what monarch
    power buys (technology costs with their parts, matching the game's tooltip exactly
    for Austria in 1483; ideas, stability, generals), the monthly gain, the months to
    each technology, leaders and advisors
  - [x] The AE a conquest adds (D-030), in the war check; checked against a peace deal
    on 2026-11-15 (D-034): continuous distance falloff, the player's difficulty
  - [ ] AE leftovers from that check: the loser of a province (Cilli: 12.7 estimated,
    about 10 in game) and a distant country (Poland: 5.2, about 4) come out high; Milan
    and Mantua were missing from the game's coalition list for an unknown reason.
    Rechecked on 2026-12-01 on the 1489 save: the files' `AE_DEFENDER_DEVELOPMENT` (a
    large receiver takes less) would fix Poland but push Venice further off, and the
    owner losing its culture bonus would fix Cilli, a single case. Needs another peace
    screen with the owner's and a distant country's AE before changing the formula
  - [x] Development cost per province (D-031), with each province's terrain read from the
    map images; matches the game's tooltips (Vienna 59, Ostmark 53, Tirol 56)
  - [x] Coring cost per uncored province (D-033), in the briefing; matches the game's
    tooltips (Friaul 61 in 37 months, Treviso 102); administrative efficiency now
    multiplies after the sum (D-035)
  - [x] Coring (D-105): permanent claims (-25%) from the completed missions'
    `add_permanent_claim`, and the higher cost of provinces whose core belongs to a
    country with `enemy_core_creation`
  - [x] Technology cost changes from ideas, policies, reforms and estate privileges
    (D-105)
  - [x] The player's context kept per campaign (D-039): goals, wants and limits,
    decisions and notes, and what the player says about themselves, read at the start of
    a chat (`get_player_context`) and recorded as the player states them
    (`update_player_context`); `chancellor player-context` shows it
  - [ ] Player context: first try across two Claude Desktop chats (2026-11-16): the
    first chat, where the player set out their plans, recorded nothing; the second read
    the empty context, found the plans in Claude Desktop's earlier chats and recorded
    two faithful goals. The planning tools now end with a line on the context (D-040);
    try again
  - [x] Panel: a "Your plan" section with the player's entries and waiting watches,
    each removable (D-041)
  - [x] Watches (D-041): "tell me when ..." as conditions on 24 metrics read from the
    save (treasury, manpower, monarch power, technology, AE, coalition, war odds, war,
    truce, alliance, year, ...), set with `create_watch`, checked on every save, firing
    once; fired watches lead the panel's alerts and the planning tools' last line
  - [x] Watches tried in Claude Desktop (2026-11-16): "France weak or me strong enough"
    became war odds >= 1.5 with no truce and showed in the panel; the first call
    guessed the condition format, so the MCP schema now types it (D-041)
  - [x] Campaign journal (D-043): a snapshot of the player's country for each save
    read, compared save to save (provinces, cores, wars, allies, subjects, rivals,
    truces, coalition, ruler and heir, ideas, technology, Emperor, imperial reforms,
    key numbers); `get_campaign_journal`, `chancellor journal`, and *Since your last
    save* in the panel; verified in Claude Desktop (2026-11-17)
  - [x] A fired watch is noticed outside the page (D-042): a red dot on the floating
    icon (one screen) and a flashing taskbar button for the docked panel (two screens)
  - [x] Watches: a Windows notification when one fires, and when the autonomous mode
    stops (D-106); `CHANCELLOR_NOTIFICATIONS=0` turns them off
  - [x] Watches: more metrics (D-117): allies at war in a war you are not in, has_heir,
    ruler_age, ruler_id (a new ruler), loans, rebel_provinces
  - [x] Watches: "or" between conditions (D-119): `match` any
  - [x] Strategy knowledge: the wiki as a searchable source (`search_wiki`, D-032), from
    the player's own `Special:Export` files. Retrieval checked on 2026-11-16 with 12
    queries from the play-tests (D-035): the right section came first for nearly all;
    a long section no longer fills several results
  - [ ] Judge the wiki in real answers: ask play-test questions in Claude Desktop and
    check that it searches, cites and lets the computed numbers win. First try
    (2026-11-16): better answers, but two strategy questions (an expansion plan, idea
    groups) never called `search_wiki`; the tool, the prompts and the strategy tools'
    results now point to it (D-036). Second try, same idea-group question: three
    searches ("Austria strategy idea groups", idea slots, the candidate groups)
  - [x] Briefing: idea slots chosen and free, and the administrative technology that
    unlocks the next with the year its penalty ends (D-037); the model had to recall the
    thresholds or search the wiki for them
  - [x] Administrative efficiency from absolutism (30% at 100), reforms, ideas and
    policies, for AE and coring (D-105)

### Play-test findings (2026-11-13, Austria 1475 save, through the MCP tools)

- [x] Count armies carried by fleets: they sit inside `navy` blocks, so briefings, war
  checks and target odds missed them (Ottomans showed 31 regiments instead of 47)
- [x] Briefing: the country's role in the HRE (Emperor, elector or member), imperial
  authority, reforms passed and which candidate each elector backs
- [x] HRE: the next imperial reform, what it grants and the authority it needs
  (`game.imperial_reforms`)
- [x] Briefing: aggressive expansion held against the country (top holders, coalition
  threshold, status) and overextension shown even at 0%
- [x] Briefing: monarch power (adm/dip/mil points)
- [x] War check and targets: truces (D-017); the Ottomans were the top target although a
  peace was signed with them on the save date
- [x] Targets and war check: flag owners defended by the player's own allies (Aragón is
  defended by the ally Castilla; that war would break the alliance) (D-018)
- [x] Targets: when a mission needs N provinces of a region, say "N of M" instead of
  presenting the whole region (Relaciones ibéricas needs 4 Iberian provinces), and
  whether it is one of several ways to complete it
- [x] Checklists: describe the common trigger keys in words (`junior_union_with: ROOT`,
  `NOT: num_of_cities: 40`) (D-019)
- [x] Decision titles built by scripted localisation (`[Root.GetActsOfUnionDecisionTitle]`)
  resolve from `customizable_localization` (D-066), mission titles too

### Play-test findings (2026-11-14, Austria 1483 save, through the MCP tools)

The first round of fixes held up: the briefing now covers the HRE, aggressive expansion,
overextension and monarch power, and truces and allied defenders are filtered. New
findings, most harmful first:

- [x] War check and targets: coalition risk. With the coalition dissolved, Venice
  (AE 74), Switzerland (83) and Milan (82) ranked as easy targets although 34 countries
  hold 50+ AE; both now show the owner's AE and its neighbours at or near the
  coalition threshold, and high-risk targets rank last among unblocked ones (D-024)
- [x] Estimate the AE a conquest would add (province development, distance, culture,
  religion, HRE), so the risk can say how many provinces are safe to take (D-030)
- [x] Checklists: never truncate an unmet branch. Austria-Hungary's only failing
  requirement (an `if`/`else` on administrative technology, 20 here) printed as an
  empty "Otherwise:" and "…"
- [x] Checklists: name the owner when `mission_completed` refers to another country's
  mission. `hun_a_multicultural_empire` read as "Imperio multicultural", the same title
  as Austria's own `hab_multicultural_empire`
- [x] War check: ally reliability. Castile counted as "likely" with an opinion of +4;
  allies with an opinion below 25 or trust below 30 are now "possible" (D-025)
- [x] Targets: name the countries behind "up to N" (Ragusa's possible defender is the
  Ottomans)
- [x] Decisions: formables marked "may apply" that are out of reach. Great Britain
  showed because `has_government_attribute` was not checkable; the evaluator now reads
  the attributes from `common/government_reforms`. The Byzantine Empire is genuinely
  visible to Austria and stays
- [x] Small: subject roles mix English and localised names; national ideas shown as
  "0/7" like an idea group; average unrest not rounded

## Phase 5 — Charts and insight

Goal: visual analysis of the campaign inside the workspace.

- [x] Evaluate PDX Tools (D-067): linked, not embedded or reused (AGPL-3.0, opens saves
  only by file picker or drop); *Open in PDX Tools* in the panel's menu opens the site
  and shows the latest save in Explorer
- [x] Charts tab (D-045): treasury, income and expenses, regiments, manpower,
  development and countries at 50+ AE over the campaign, from the journal's records,
  with its main events marked on the time axis; plain SVG, offline, hover tooltips and
  a table view
- [x] Save history: `chancellor journal --backfill` lists older saves by campaign id
  and reads the groups the player picks into the journal; `get_trends` gives the model
  the same numbers as a table
- [x] You against your rivals (D-048): each snapshot keeps the rivals', great powers',
  neighbours' and the 30 largest countries' numbers (once a year in old snapshots), and
  colours follow the country when a rival changes; the Charts tab
  compares development, regiments and income with the rivals (or the top great powers),
  and `get_trends` adds the same comparison as a table
- [x] Compare with any country the player picks (D-049): a picker in the Charts tab,
  saved per campaign; `get_trends` takes countries too; a country that formed another
  (Castile, then Spain) keeps its history
- [x] Income/expense breakdown by category (D-052): `get_budget` and a briefing line,
  from the ledger's indices as the `eu4save` crate maps them
- [x] Trade (D-046): `get_trade` gives the home node and the share there, merchants
  (collecting or steering), light ships, power and share in every node with whether it
  feeds home, the feeders where the country has no power, and embargoes; the briefing
  points to it. A trade question in Claude Desktop (2026-11-17) had to ask the player;
  asked again with `get_trade`, it answered from the save
- [x] Trade: which way a steering merchant pushes is the save's `steer_power` index into
  the node's outgoing links (D-065); `get_trade` flags merchants steering away from home.
  Checked in the game: the merchant in Wien steers to Venice
- [x] Wars in progress (D-050): `get_wars` gives the real start (the first history
  entry, not `action`), occupations both ways, losses from the participants, some
  recorded battles and the quarterly war score; the briefing has a line per war
- [x] Live war score (D-044, 2026-11-21): the probe mod's direct value is the war score
  against the enemy war leader, as the game shows it; per ally it cannot be read
- [x] The budget over time (D-053): each snapshot keeps last month's categories; the
  Charts tab draws income by source, recurring expenses and one-off spending, and
  `get_trends` adds how each category moved
- [x] Peace terms (D-064): `get_peace_options` prices each demand as the 1.37 peace
  screen does (a province 0.8 × development; releasing a subject at most 100)
- [x] Let the model reference charts in its answers (D-068): `show_chart` opens the
  panel's Charts tab on one of twelve charts, marks it, and returns its numbers to cite

## Phase 6 — Claude plays (experimental)

Goal: explore how far the assistant can act, not just advise.

- [x] Advise: structured action recommendations (D-056): `get_recommendations`, a
  ranked list of actions from rules over the save, each with its facts and goals
- [x] Missions whose reward improves later (D-057): the reward's conditions, with the
  current value against the threshold, and a timing recommendation
- [x] Advise: the probe mod's casus belli feed the war targets (D-063)
- [x] Guide: exact UI steps for each recommendation (D-059): a *How* line per
  recommendation, naming the game's screens and buttons in the player's language
- [x] Act, prototype (D-069): Claude Desktop's computer use does the clicking; the
  Chancellor's `prepare_action` checks the action against the save, gives the steps in
  the game's words, marks the click to confirm and the rules, and `verify_action` reads
  the next save to say whether it happened. Eight kinds (missions, formables,
  technology, ideas, stability, loans, cores, war)
- [ ] Act, first live run: EU4 and Claude Desktop at the same privilege level (both as
  administrator, or neither), the game paused, one cheap action (a loan, stability),
  then verify_action on the next save

### Autonomous mode (designed, D-070)

Claude plays alone towards a goal the player sets, in a mode the player picks.

- [x] Goal and mode: `start_autonomy` with a measured goal and a mode (prudent, urgent,
  desperate); `autonomy_status` ends it when the goal is met, a time limit passes, the
  country goes bankrupt or a war is being lost
- [x] Guardrails per mode in `prepare_action` (costs per mode, war odds and coalition
  risk), and red lines that ask the player in every mode
- [x] Stop in the panel: its colour, a banner and a *Stop* button writing a stop request
  Claude reads before each action (warn, do not lock input)
- [x] Fresh state without saving: the probe mod logs the goal's figures monthly
  (stability, prestige, manpower, monarch power, technology, development, war
  exhaustion, overextension, treasury); `autonomy_status` uses them when newer than the
  save. The monthly autosave is the player's game setting before a run
- [x] Check the probe's goal figures against the game's screens (`chancellor probe read`
  after a month with the reinstalled mod)
  (2026-11-24, D-080: all match the save but manpower, now derived from its percentage)
- [x] Actions for playing on its own: take_loan, build_building, offer_alliance,
  royal_marriage, make_peace (demand, white peace, or concede: a red line)
- [x] The loop's instructions for Claude Desktop (in `autonomy_status`): pause, read,
  choose, prepare, act, unpause, repeat; one action at a time; verify on the next save
- [ ] First run: a new Portugal campaign with a peaceful goal
- [x] Armies (D-071): `get_armies` (where each army is, its regiments, general and
  march; recruits; the enemy's at war), and the actions recruit_regiment,
  hire_mercenaries and move_army, with a guardrail for marching on enemy armies
- [x] Check in game: an army's `path` while it marches (2026-11-24: as assumed)
- [x] Check in game: the mercenary steps (2026-11-30): it worked, but Claude first
  offered only the three companies in view; the list scrolls to about ten. The steps now
  say to scroll it
- [x] Events (D-072): `get_event` finds the window's event by its title and reads out
  each option (hidden effects, events fired next, costs, red lines, the AI's weight),
  with the mode's verdict while autonomy runs
- [ ] Check `get_event` against real event windows (titles with names in them)
- [x] Drills (D-073): `chancellor drill` runs the decision chain on the user's saves
  (goal, drill mode, the goal's action and the advice through `prepare_action`), with
  six committed drills (Austria 1483/1535, Castile 1446); `--model` lets a local model
  take the next step; `start_autonomy(drill=true)` does the same in Claude Desktop
- [x] Drill finding fixed (D-074): the advice proposed wars far from home (Austria on
  Portugal in 1483, Castile on Jolof and Benin in 1446); now a war needs a border
- [ ] A Portugal 1444 save as the first run's starting drill
- [x] The run's diary (D-075): start, each action with its verdict and Claude's reason
  (`why`), checks, goal progress, events, Claude's notes (`autonomy_note`) and the stop,
  in `autonomy.json`; the latest entries in `autonomy_status` and the panel, and a
  report of the whole run when it ends
- [x] More stops (D-076): stability at -3, rebels holding the capital or three
  provinces, war exhaustion and overextension past each mode's limit, a coalition
  formed (the desperate mode goes on); warnings at three quarters of each limit
- [x] War plan (D-077): `get_war_plan` per war: sieges in order (war goal, the leader's
  forts and capital, claims, development; allies' land after; harsh winters flagged),
  seek or avoid battle, retake, and peace when the score covers occupied land
- [x] Diplomatic actions (D-078): improve_relations, fabricate_claim, set_rival,
  choose_idea_group and annex_subject (annex a vassal, integrate a union), each checked
  and verified in the save
- [x] Distances on the map (D-079): which provinces touch, from `provinces.bmp` and
  `adjacencies.csv`; the war plan names each siege's closest army (moves by land) or
  that only a fleet gets there; targets without a border say whether an army can land
  by sea
- [x] Military quality (D-092): discipline, morale, tactics, siege ability, damage, unit
  power and the best general, from the game files; the war check's balance, the
  autonomous mode's war and battle odds, the war plan's battle advice and the war room
  weigh regiments by it
- [x] Military quality (D-104): government reforms, estate privileges, age abilities,
  religion, the best general's trait, unit pips and damage taken
- [x] Military quality checked against the game's screens (D-109, 1567 save):
  discipline 120%, morale 4.73 (game 4.72), tactics 2.10, siege +44%
- [x] Coring checked against the game (D-109): Konstantinopel 117 (a permanent claim
  from `give_claims`), Molise 103 (Control over monetary policy +5%)
- [x] War plan (D-097): marching days (map positions and terrain), fort levels against
  the closest army's artillery with the siege's length simulated from the game's dice,
  and supply limits against the army's size
- [x] War plan (D-118): the general's siege skill, breaches, the save's blockades (and
  the months a blockade would save) and sieges under way from their status
- [ ] War plan: check marching days (2 pixels a day on flat land) and siege months against
  the game
- [x] Pace (D-085): autonomy_status gives a speed (1-5) and how long to let the game run
  (slow at war, near a setback or after an unseen event; fast when the goal only needs
  time), set with the keys '+' and '-'; keys over clicks wherever a key exists
- [x] Pace from what is pending (D-088): the goal at this month's rate (treasury,
  monarch power), constructions finishing, truces with neighbours and rivals ending, the
  next technology affordable; a calm stretch runs until the first of them (six months at
  most), and a goal years away says waiting alone will not reach it
- [x] A named save before anything risky (D-087): prepare_action's steps begin with a
  save named "chancellor before <the action> <date>" before a war, a peace, a red line
  or (while autonomy runs) an even war, battle or coalition risk; verify_action says
  whether that save exists; save_game saves on demand
- [x] Economy actions (D-090): hire_advisor and dismiss_advisor (by category),
  set_maintenance (army or navy to min or max; min only at peace), develop_province
  (by category, checked against the development cost)
- [x] More economy actions (D-096): grant_privilege, revoke_privilege, seize_land,
  send_merchant (collect or steer), recall_merchant, mothball_fort, reactivate_fort;
  get_estates lists the estates and privileges, get_budget the forts (inland ones to
  mothball at peace)
- [x] Estates (D-098): privileges filtered by their conditions (`is_valid`,
  `can_select`) with the condition evaluator; grant_privilege checks them
- [x] Estates (D-115): influence summed from the game's rules (base, land, privileges,
  the save's temporary modifiers, conditional influence, ideas and policies), a warning
  at 80 and 100; the crown land interactions (sale of titles, summon the diet, seize
  land) with their cooldowns and conditions
- [ ] Estates: check the influence against the estates' screen in the game
- [x] Resume in a fresh conversation (D-086): after 12 status checks or 6 game months
  in one conversation, autonomy_status asks Claude to pause, note its plan and have the
  player open a new conversation; there autonomy_resume gives the brief (goal, mode,
  the latest plan, actions to verify, the diary) and the status
- [x] Exact peace terms (D-093): make_peace names the provinces to demand (the occupied
  ones the war score covers, war goal and claims first, then war reparations, or the
  ones passed in `demands`), checks the deal fits the score and verifies which provinces
  changed hands
- [x] Peace demands (D-099): the deal's AE is estimated; the autonomous mode's guard
  weighs it, and a deal the mode chose drops unclaimed provinces until the AE is within
  its limits
- [x] Peace demands (D-114): return cores, release a nation (its culture's land, no
  natives), vassalise, and treaties by the two countries (humiliate and end a rivalry,
  revoke an elector, give up claims) or any war (military access, fleet basing, trade
  power, steer trade)
- [ ] Peace demands: check the new terms and the deal's AE against the peace screen
- [x] First live autonomous run (2026-11-24, Austria 1540.7 to 1541.9, prudent, "save
  600 ducats"): goal reached, autonomy ended itself; it moved armies to beat a revolt
  in Poznan, answered events and kept a diary. Findings: move_army ids guessed wrong
  (names now accepted, D-081); 50 administrative points lost between 1541.1 and 1541.3
  with no action recorded, and a stray click changed the map mode
- [x] Found where the 50 administrative points went in the first run: event 5090 «A
  noble family asks for help», option B «Refuse» (-50 adm, nobles' loyalty down),
  chosen between 1541.3.22 and 1541.4.26 (the probe's monthly adm_power and the game
  log's "Selected event option 1 for event 5090"); it never went through get_event and
  is not in the diary
- [x] Event choices from the game log (D-083): autonomy_status reads "Selected event option"
  lines since the run began and writes any choice not checked with get_event into the
  diary with its costs, so no option is taken unseen
- [ ] The panel while Claude Desktop uses the computer: it hides apps it was not
  granted; check whether granting the Chancellor panel keeps it on screen
- [ ] Then a Castile run (Granada, Spain)
- Deferred (2026-11-23, the user's call): *Stop* on the floating icon, and a coloured
  frame round the game's window. The *Stop* shortcut was built in D-124

## Real-time data (prototype, D-044)

- [x] Probe mod: monthly heartbeat, treasury as a control, war score against each enemy
  (direct `trigger_value:war_score` and a `war_score_against` ladder) to `game.log`;
  `chancellor probe install|read`
- [x] First session (2026-11-20, at peace): the monthly pulse and a variable in a log
  line both work; enabled through `dlc_load.json`, since the user skips the launcher
- [x] Casus belli: each type from `common/cb_types` checked with `has_casus_belli`
  against neighbours, rivals and holders of the player's claims or cores
- [x] Casus belli against the diplomacy screen (2026-11-20): the player's own match
  exactly; the subjects' were missing, now checked too
- [x] The subjects' casus belli in game (2026-11-20): Hungary's conquest of Poland found
- [x] A session at war (war score), 2026-11-21: Poland +87 in game, the mod 88 a
  month earlier, the save's quarterly score 87
- [x] The live war score in get_wars and the recommendations (D-063): monthly from the
  probe mod, the quarterly score otherwise; a peace to ask for or to seek
- [x] Casus belli in the war check and the targets (D-051), from the probe mod's log
- [x] War score in the war check and the briefing (D-102): the probe mod's monthly
  reading or the quarterly check, turned round for a defender

- [x] Start the panel like any game (D-089): `chancellor shortcut` puts «EU4 Chancellor»
  on the Desktop and in Start, opening the panel without a console
- [ ] The shortcut's icon shows blank on the user's Desktop (D-106: PNG only at 256 now,
  and a new file name when the icon changes, so Explorer's cache cannot keep the blank
  one); check on the Desktop

## Ideas / later

### Idea: the panel in several languages (2026-11-30, the user's)

- [x] Let the player choose the panel's language: English, French or Spanish (D-111).
  The panel's own texts (tabs, headings, buttons, notes) come from one table per
  language; names from the game already follow the game's language. What Python writes
  (alerts, the journal's events, the war plan, goal progress, the autonomous mode's
  diary) is translated on its way to the panel (D-113).
- [x] A new colour palette for the panel and the floating icon, from the user (D-111).

### Ideas from the first autonomous session with the new tools (2026-11-30, the user's)

Every action of block 2 worked in the game (privilege, merchant, the fort refused at
war, mercenaries after scrolling their list). Ideas from watching it play:

- [x] **No scrolling in the panel**: the War tab is worth reading but needs the scroll
  bar. Docked, give the panel 60% of the second screen and Claude Desktop 40% (it was
  the other way round), and use the room.
- [x] **War tab**: tables sortable by any column (the countries with most or least
  discipline...), and a side-by-side comparison of the player's side against the
  enemy's (regiments by kind, ships, manpower, quality, regiments times strength).
- [x] **A tab for the autonomous mode** while it runs: Claude's decisions and the
  reasons it gave (actions, event choices, notes), as they happen.
- [x] **Roadmap button**: an empty Roadmap tab offers «Draw up a roadmap»; pressing it
  asks Claude Desktop for one and the tab fills in by itself. Unseen if possible;
  otherwise like the early quick questions (the prompt pasted into Claude Desktop).
  Built (D-110): it cannot be unseen (Claude Desktop takes no message from other
  programs; only the paid API could answer unseen), so the button pastes and sends it.

### Consolidation after an outside review (2026-12-16)

No new features until these are done. Each claim was checked before being listed.

- [x] War figures: the sign for a defender, separate peaces, several wars, a vassal's
  overlord (D-123)
- [x] The autonomous mode: a Stop that cannot be lost, its shortcut, no run started over,
  stricter modes, unexpected losses reported (D-124)
- [ ] Check in the game: Stop and its shortcut during a real run
- [x] The player's data: an unreadable file is set aside and its last good version used,
  and the panel and the MCP server take turns to write (D-125)
- [x] Smaller ones: what a province costs the taker (`province_warscore_cost`), the 999
  point cap, byte order marks, the exit code of `eval --model`, the cache and the code
  that fills it (D-126). `stability < 1` read without its operator: no game file has one
- [x] `context/tools.py` split by area (D-127); drills on the trimmed save and the
  executables' build in CI (D-128); `handoff.md` and `ARCHITECTURE.md` brought up to date
- [ ] Remove the API chat (the user's call, 2026-12-16), so its errors (an answer cut off
  with a tool call pending, a tool's unforeseen exception) are left alone. It takes
  `chancellor chat`, the panel's chat mode, `llm.client`, `llm.cost`, `app.api_chat`,
  `app.chat`, `app.budget`, their settings and the `anthropic` dependency with it.
  `llm.local` stays: `eval --model` and `drill --model` use it
- [ ] Not checked yet from the review: the siege tables, the supply limit, how many
  tokens the tool definitions take, the shortcut's working folder

### Findings from the user's own play (2026-12-12)

- [x] Allies' opinions read too low: the save leaves out alliance, religion and other
  fixed modifiers (D-120)
- [ ] Allies said to stay out because "already in another war" while the game said they
  would come: not reproduced on the 1648 save; check the next case against the game's
  call-to-arms window
- [x] Docked on two screens, Claude Desktop ran off the right edge (its minimum width,
  D-121)
- [x] Claude Desktop blank after opening it with the panel running, and after the panel
  closed (D-121: restored in two steps with a repaint, docked whenever it appears)
- [ ] Check the blank window fix on the user's screens
- [x] The War tab before a war: a simulated war against any country, both sides with
  their allies (D-122)

### Idea: a war room and a roadmap tab for the panel (2026-11-27, the user's)

The panel as it is goes unopened while playing: most of it repeats the game. Two views
would earn their place:

- **War room**, while at war (built: D-091, the panel's War tab): each side's armies
  (infantry, cavalry, artillery), navies and totals; the war score; when to ask for
  peace and what to demand; the war's objectives in order, from get_war_plan.
- **Roadmap** (built: D-094, the panel's Roadmap tab): Claude draws up a roadmap for the
  campaign (`set_roadmap`, from the player's goals, the missions, the formables and the
  targets) and the tab shows how each step is being met, with the goals' progress.
  The autonomous mode follows the roadmap's current step (D-100).

Other ideas on the table: Windows notifications instead of a panel to look at (a watch
fires, the autonomous mode stops, a truce ends, a coalition forms).

- Ironman support via a token file
- [x] Package as executables (D-108): `python packaging/build_exe.py` builds
  `dist/EU4 Chancellor/` with `EU4 Chancellor.exe` (the panel) and `chancellor.exe`
  (the CLI and the MCP server); no Python needed
- [ ] Releases: the packaged folder zipped on GitHub, and a check on a computer without
  Python

### Idea: other models, and no need for a paid Claude plan (2026-11-16)

Started (D-062): LM Studio is configured by `chancellor mcp-config --client lmstudio --write`, and `chancellor eval --model` asks a local model the evaluation questions. **Pending:** a full run with Qwen3 4B (about an hour on the user's laptop, with LM Studio otherwise idle) to measure it.

Was not scheduled. The tools should not require a Claude subscription or the Anthropic API.

- **Cheap step:** MCP is an open protocol, so the server already works with other MCP
  clients, some of them free or running local models (Ollama, LM Studio). Test one,
  document it, and let `mcp-config` write that client's configuration. Which clients
  support local MCP servers well changes quickly: check when doing it.
- **Costlier step, only if worth it:** let the panel's API chat talk to other providers
  through an OpenAI-compatible API. Today `llm.client` is Anthropic-specific (streaming,
  caching, thinking, and the per-model prices of the budget, D-028).
- **Risk:** small and local models handle tools and long results (the briefing) worse,
  so answers would be free but weaker. The computed mechanics in the tools help a
  weaker model most.

### Idea: goal-based watches and a campaign journal (2026-11-13)

(Built so far: the player's context, D-039, the watches, D-041 and D-042, and the
campaign journal, D-043, and goal progress, D-061. Left: watches on events from the
journal (set aside: the game already notifies them), and
watches on events from the journal, such as an ally declaring war or a ruler dying.)

Not scheduled. Raised after using the panel: its key numbers and alerts repeat what the
game already shows, and the game's own alerts are literal (a problem, or something you
can do now) and know nothing of the player's plans. The panel could instead watch for
what *the player* cares about.

- **Watches**, written in plain language in the chat and turned by Claude into a
  structured rule (new MCP tools: `create_watch`, `list_watches`, `delete_watch`),
  checked on every new save, firing once:
  - *thresholds on your country*: "tell me when I have 200 ducats" (a building you are
    waiting for), manpower back above 80%, enough monarch power for a core or an idea;
  - *opportunities against a target*: "tell me when France is weak enough to attack":
    a combination the war check already measures (odds of 1.5x or better, no truce,
    France at war elsewhere or with high war exhaustion, an alliance of hers broken);
  - *changes in the world*: a coalition against you dissolving (members dropping below
    50 AE), a truce with a rival ending, an ally declaring a war, a ruler or heir dying.
- **Goals**: the plan agreed in the chat ("conquer France", "form Austria-Hungary")
  tracked with the checklists the tools already produce (missions, formables, war
  odds), so the panel shows progress towards what the player chose.
- **Campaign journal** (the "logger" idea): a record of notable changes between saves
  (wars, alliances, provinces, rulers) plus fired watches. It gives the panel a
  timeline ("since your last save..."), gives the chat memory of what happened, and is
  the base for Phase 5's history across saves.
- Where alerts show: the panel, a badge on the floating icon (one screen), and
  optionally a Windows notification while the overlay is closed.
- Constraints to design around: watches are only as fresh as the last save (a monthly
  autosave keeps them close to real time); "weak" must become concrete numbers the
  player can see and adjust; watches and the journal persist in a small file in the
  user's data folder; creating them through Claude Desktop costs nothing (D-016), and
  the paid API is never involved unless the player switches it on (D-020).
