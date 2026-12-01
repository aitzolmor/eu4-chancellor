# EU4 save format notes

Living document. Record verified facts here, with the game version they were observed on.

## Observed on 1.37 ("Inca"), non-ironman

### Two on-disk layouts

| Layout | Seen in | Detection | Contents |
| --- | --- | --- | --- |
| Zip archive | Manual / named saves (~5–8 MB) | `zipfile.is_zipfile()` is true | Entries `meta` (~2 KB), `gamestate` (40–60 MB uncompressed), `ai` (~150 KB) |
| Raw text | `autosave.eu4`, `old_autosave.eu4`, `older_autosave.eu4` (~45 MB) | File starts with `EU4txt` and is not a zip | `meta` and `gamestate` concatenated in a single text file |

Every text entry starts with the magic header `EU4txt`. Ironman saves use `EU4bin` instead.

**Plain-text layout details.** The file is `EU4txt`, then the meta keys, then the
gamestate keys starting at `players_countries=`, then an `ai={...}` block, and a single
`checksum="..."` at the very end. There is no explicit separator: the loader splits at the
first top-level `players_countries=` line. In the zip layout, each entry ends with its own
`checksum` line.

**Encoding.** Verified Windows-1252 (`0xE1` → `á` in `"Náinnas Yugra"`). Strict UTF-8
decoding fails. All 23 local saves decode with zero replacement characters.

**Load performance** (`save.loader.load_save`, 1.37, 38–57 MB gamestates): 0.24–0.41 s
per save, both layouts.

### `meta`

Small header, useful for picking a save without parsing the gamestate:

```text
EU4txt
date=1525.6.30
save_game="autosave.eu4"
player="CAS"
displayed_country_name="Castilla"
savegame_version={ first=1 second=37 third=0 forth=0 name="Inca" }
savegame_versions={ "1.37.0.0" }
dlc_enabled={ "Conquest of Paradise" "Wealth of Nations" ... }
```

- `player` — the player's country tag. Entry point for everything else.
- `campaign_id` — a UUID, but **not stable across one campaign**: the user's Austria
  game (1455–1519) carried four ids and a Castile game five, each covering a run of
  saves. Use it with the country and the date (D-039).
- `date` — in-game date, `YYYY.M.D` without zero padding.

### `gamestate`

About 11 million tokens and 59 top-level keys (Castilla, 1525). Almost all the weight is in
two blocks:

| Key | Size | Contents |
| --- | --- | --- |
| `countries` | ~40 MB | One block per tag (~1,380, including dead/dynamic tags such as `---`) |
| `provinces` | ~12.5 MB | One block per province id; ids are negative (`-1`, `-2`, …) |
| `trade` | ~1.4 MB | Trade nodes |
| `income_statistics`, `nation_size_statistics`, `inflation_statistics`, `score_statistics` | <0.4 MB each | Yearly ledgers per country |
| `diplomacy` | ~0.3 MB | `alliance`, `guarantee`, `dependency` (subjects), `royal_marriage`, `casus_belli`, `war_reparations`, … |
| `active_war` (repeated) | small | Every ongoing war in the world, not just the player's |
| `previous_war` (repeated) | ~0.5 MB | Finished wars |
| `map_area_data` | ~0.1 MB | Written as `map_area_data{` with no `=` |

Other notable top-level keys: `players_countries`, `start_date`, `great_powers`, `empire`
(HRE), `celestial_empire`, `religions`, `institutions`, `trade_league`, `rebel_faction`.

`gameplaysettings.setgameplayoptions` is a list of numbered game options; the first is
the difficulty, 0 very easy to 4 very hard (the user's 1492 save has 1, easy, which the
AE of a peace deal confirmed: D-034). Province territories are not flagged: a province
is a territory when its country has no `country_state` in the area's
`map_area_data.<area>.state` (D-033).

#### Player country (`countries.<TAG>`)

~213 keys. The ones most useful for a briefing:

| Area | Keys |
| --- | --- |
| Identity | `government_name`, `government_rank`, `primary_culture`, `accepted_culture` (repeated), `religion`, `technology_group`, `capital`, `is_great_power` |
| Economy | `treasury`, `estimated_monthly_income`, `ledger`, `inflation`, `corruption`, `loan` (repeated), `estimated_loan`, `mercantilism` |
| Stability | `stability`, `legitimacy`, `prestige`, `war_exhaustion`, `overextension_percentage`, `average_unrest`, `religious_unity` |
| Military | `manpower`/`max_manpower` (thousands), `sailors`/`max_sailors`, `army` and `navy` (repeated), `army_tradition`, `navy_tradition`, `army_professionalism`, `leader` (repeated), `mercenary_company` (repeated) |
| Development | `development`, `raw_development`, `num_of_cities`, `owned_provinces`, `core_provinces`, `claim_provinces` |
| Diplomacy | `allies`, `subjects`, `rival` (repeated), `enemy` (repeated), `neighbours`, `friend_tags`, `coalition_against_us` (repeated), `active_relations` |
| Progress | `technology` (`adm_tech`/`dip_tech`/`mil_tech`), `active_idea_groups`, `government` (reforms), `estate` (repeated), `completed_missions`, `innovativeness`, `splendor` |
| Ruler | `monarch` and `heir` hold only `{ id type }` references (see below) |

Values such as `manpower=33.343` are in thousands; `overextension_percentage=0.312` and
`army_professionalism=0.445` are ratios. `sailors` is an absolute number.
`overextension_percentage` is omitted when it is zero. `powers={ 450 79 425 }` holds the
monarch power points (adm, dip, mil).

#### Resolving references

- **Ruler and heir.** `monarch={ id=15670 type=48 }` points into the country's own
  `history`. Dated entries contain `monarch`, `heir` or `monarch_heir` blocks with the full
  person: `name`, `dynasty`, `ADM`/`DIP`/`MIL`, `birth_date`, `personalities`, … Match on
  `id.id` and keep the latest record. A date key can repeat, so read it with `get_all`.
  Elective monarchies (Poland, Lithuania) record rulers chosen abroad under
  `foreign_heir`. Across all 23 local saves, 0.6% of living countries' rulers
  (68 of 11,826) are still not found under any known key.
- **Leaders and advisors.** `leader` / `advisor` are also `{ id type }` references.
  Leader details appear in `history` dated entries (`leader={ name type fire shock
  maneuver siege … }`; a rebel army's general is a `general={ … siege=3 … }` block of its
  own). Advisors are recorded in the history of the **province** they were hired in, not
  the country's: `advisor={ name type skill id={ id type } … }` under a dated entry
  (`context.power` searches the capital first, then the other provinces).

#### Armies and navies

`army` (repeated): `id={ id=… type=54 }`, `name`, `location` (province id), `leader`
reference (resolved in the country's `history`, `leader={ name=… id=… }`), `previous`,
`movement_progress_last_updated`, `mission` (AI-style missions such as
`drill_army_mission`), while marching `path` (the provinces still ahead, in order, the
destination last; seen 2026-11-24: `path={ 1863 134 1770 265 4237 4723 }` for an army
in Cilli bound for Oppeln) and `movement_progress` (0.964: how far towards the first),
and `regiment` (repeated) with `id`, `name`, `type` (a unit key, whose
category is `type = infantry|cavalry|artillery` in `common/units/<key>.txt`), `morale`,
`home`, `drill`. Strength per regiment is not stored when full. The country's
`sub_unit={ infantry=… cavalry=… artillery=… }` names the types it recruits now. A
regiment being recruited is `military_construction={ start_date date progress cost
country type }` in the province. Country-level `mercenary_company` blocks (`tag`,
`leader`) are the companies on offer, not hired troops.
`navy` has the same shape with `ship`. Totals by unit category are cached in
`num_subunits_type_and_cat={ infantry={ normal=28 } cavalry={…} … }`.

**An army carried by a fleet is nested inside that fleet:** `navy={ … ship={…} army={ …
regiment={…} } }`, not at the top of the country block. Reading only the top-level `army`
keys misses it. In the 1475 Austria save the Ottoman main army (16 of 47 regiments) was
at sea. Use `campaign.land_armies` / `count_regiments`.

#### Estates, relations and money

- `estate` (repeated): `type` (`estate_church`, …), `loyalty`, `territory` (land share %),
  `granted_privileges`, `influence_modifier`. Total influence is computed, not stored.
- `active_relations.<TAG>`: this country's view of another: `cached_sum` (opinion),
  `attitude` (`attitude_rivalry`, …), and the `opinion` modifiers. To get "their opinion
  of us", read the *other* country's `active_relations.<player tag>`.
  - **Aggressive expansion** is one of those modifiers:
    `opinion={ modifier="aggressive_expansion" current_opinion=-62.898 }`. The AE value
    is the opinion negated. The game files give the coalition threshold
    (`AE_COALITION_THRESHOLD = -50` in `common/defines.lua`) and the base decay
    (`yearly_decay = 2` in `common/opinion_modifiers`). `Campaign.aggressive_expansion_towards`
    scans every country for AE against one tag in about a second.
  - **Truces** are here too: `truce=yes`, `last_war="1475.6.21"` (when the last war
    ended) and `last_warscore=41`. They are symmetric (both countries carry them). The
    truce end date is not stored; `estimate_truce_end` derives it from the defines
    (D-017), which matched all 295 truces with a war date in the 1475 save.
- `ledger`: `lastmonthincome` / `lastmonthexpense` totals and per-category arrays:
  `lastmonthincometable` / `lastmonthexpensetable` (last month), `income` / `expense`
  (this year so far), `lastyearincome` / `lastyearexpense` (the previous year),
  `totalexpensetable` (since the campaign began), plus `last_months_recurring_income`
  and `..._expenses`. Income has 19 slots: 0 taxation, 1 production, 2 trade, 3 gold,
  4 tariffs, 5 vassals, 6 harbor fees, 7 subsidies, 8 war reparations, 9 interest,
  10 gifts, 11 events, 12 spoils of war, 13 treasure fleet, 14 siphoning, 15 condottieri,
  16 knowledge sharing, 17 blockading, 18 looting. Expenses have 38: 0 advisor
  maintenance, 1 interest, 2 state maintenance, 4 subsidies, 5 war reparations, 6 army,
  7 fleet and 8 fort maintenance, 9 colonists, 10 missionaries, 11 raising armies,
  12 building fleets, 13 building fortresses, 14 buildings, 16 repaid loans, 17 gifts,
  18 hiring advisors, 19 events, 20 peace, 21 vassal fee, 22 tariffs, 23 support
  loyalists, 26 condottieri, 27 root out corruption, 28 embrace institution,
  30 knowledge sharing, 31 trade company investments, 33 ports blockaded, 34 cities
  looted, 35 monuments, 36 centre of trade upgrades, 37 colony changes; 3, 15, 24, 25,
  29 and 32 are unnamed. From the `eu4save` crate (D-052); on the user's 1535 save the
  categories sum to the month's totals.
- `loan` (repeated): `amount`, `interest`, `expiry_date`, `lender`.

#### Wars (`active_war`, repeated)

`name` (often with a leading space), `attackers` / `defenders` (current tags),
`original_attacker` / `original_defender`, `participants` (each with `tag`, participation
`value` and `losses.members`, a 21-slot array), `take_province` (war goal: `type`,
`province`, `casus_belli`), `action` (**not** the start date: it held the save's own
date in a war declared three years earlier; the start is the first `history` entry,
D-050), and `history` (dated join/leave
events). Sieges under way are top-level `combat={ siege_combat={ location attacker
defender morale breach roll total siege_status last_assault impact active } }`
(repeated): `siege_status` and `breach` (0 to 3) are its progress so far (D-118). **War score is not stored** in the save; it must be estimated or left to the
player.

#### Diplomacy block

`dependency` entries have `first` (overlord), `second` (subject) and `subject_type`
(`personal_union`, `march`, `vassal`, …). `royal_marriage`, `alliance` and `guarantee`
use the same `first`/`second` shape; in `guarantee`, `first` guarantees `second`. So do
the actions under way: `improve_relation` and `annexation` (`first` acts on `second`),
`military_access` (`first` grants it to `second`), `warning`, `support_independence`…
A country's rivals are `rival={ country="TUR" date=… }` (repeated) in its block.

Links are **kept after they end**: a `dependency` or `guarantee` may carry an `end_date`
in the past (e.g. Denmark's 1444 unions). Filter by comparing `end_date` with the save
date (`Campaign.active_links`). Country-level `subjects`, `allies` and `overlord` only
list current relations.

Whether a subject fights in its overlord's wars comes from the game files
(`common/subject_types/00_subject_types.txt`): the default is `joins_overlords_wars = yes`,
and in 1.37 only `tributary_state`, `nahuatl_tributary`, `eyalet`, `trade_protectorate`
and `cultural_sphere_of_influence_subject` override it to `no`.

#### Missions

- `countries.<TAG>.country_missions.mission_slot` is repeated once per column of the
  mission tree; each holds the names of the mission *series* assigned to that column
  (e.g. `{ WoC_austria_1_holy_roman_empire WoC_austria_1_1 }`). The game has already
  evaluated each series' `potential` (DLC, tag, flags), so there is no need to re-evaluate.
- `countries.<TAG>.completed_missions` lists completed mission keys.
- Definitions live in `<game_dir>/missions/*.txt` (228 files, 1,422 series and 4,813
  missions in 1.37; full parse in ~0.8 s). Most files are UTF-8, but 11 are Windows-1252.
- A series has `slot`, `generic`, `potential`… and one block per mission with `position`,
  `required_missions`, `trigger`, `effect`, `icon`, `provinces_to_highlight`, `ai_weight`.
- Mission titles: `<mission>_title` in localisation. Localised texts contain colour codes
  (`§Y…§!`) and placeholders (`[BOH.GetName]`, `[Root.GetFlag]`).
- `complex_dynamic_effect` stores script **inside quoted strings**
  (`first_limit = "…"`, `first_effect = "…"`); parse those strings again.

#### Modifiers (game files)

- `common/event_modifiers` (6k+ entries with the triggered folders; ~0.1 s to parse) maps
  a modifier name to stat changes: `hab_union_with_bohemia = { diplomatic_upkeep = 1 }`.
  `common/triggered_modifiers` and `common/province_triggered_modifiers` add `potential`
  and `trigger` blocks around the stats.
- Stat names are localised as `MODIFIER_<KEY>`, `<key>` or `<KEY>`. Some `<KEY>` entries
  are long descriptions, not names, and some stats (e.g. `global_manpower_modifier`)
  have no entry at all.
- The game decides per stat whether it is a percentage. The heuristic used: fractional
  values below 1 are percentages, except yearly/monthly gains and a list of flat stats
  (prestige, legitimacy, war exhaustion, traditions, …).

#### Decisions (game files)

- `decisions/*.txt` (196 files, 516 decisions, 153 formables in 1.37):
  `country_decisions = { <name> = { major potential allow effect ai_will_do } }`.
  Formables are decisions whose `effect` contains `change_tag`, sometimes nested in `if`.
- Titles: `<name>_title` in localisation; some titles are pure placeholders
  (`[Root.GetActsOfUnionDecisionTitle]`).
- Conditions also use `common/scripted_triggers` (2,500 named triggers, some with `$param$`),
  `common/colonial_regions` (`provinces = { … }`) and the map files.

#### Province fields used by conditions

`owner`, `controller`, `cores` (list of tags), `culture`, `religion`, `hre`, `trade_goods`,
`base_tax`/`base_production`/`base_manpower`, `discovered_by` (list of tags) and
`garrison` (men in its fort, or the capital's own), `fort_influencing` (the province or
provinces whose fort's zone of control covers it), `winter` and `previous_winter`
(0 to 3, absent when mild), `modifier` (repeated `{ modifier="name" date=… }`),
`buildings` (forts are `fort_15th` to `fort_18th`; `{ marketplace=yes
temple=yes }`) and, while one is being built, `building_construction` (`start_date`,
`date` it finishes, `progress`, `cost`, and `building` as a number, not a key). A
coastal province a fleet blockades has `blockade=yes` and `blockade_efficiency` (0 to
1; seen at 0.104 on a partly blockaded coast). Spy networks show as
`spy_actions={ spy_network={ attacker recipient location envoy } }` in the province the
envoy works from, and as diplomatic actions with `action_token=spy_network`; the
network's strength itself was not found. The gamestate also has `flags`
(global flags) and `current_age`. Country modifiers use the same repeated
`modifier={ modifier="…" }` shape.

#### Trade (`trade`)

`trade={ node={ ... } node={ ... } }`, one `node` per trade node (80 in 1.37), about
0.5 s to parse whole. A node has `definitions="venice"` (its key; the localisation key
gives the name, "Venecia"), `current` (value kept in the node), `outgoing` (value
flowing on; the node's value is `current + outgoing`), `local_value`, `retention`,
`total` (everyone's trade power) and one block per country present. A country's block:
`val` (its trade power), `max_pow`, `province_power` and `ship_power` (base, before
modifiers), `light_ship` (ships protecting trade), `has_trader=yes` (a merchant;
`type=1` steers, no `type` collects), `has_capital=yes` (its home node), `money` (what
it collects there a month), `trading_policy`, and `steer_power=N`: the outgoing link a
steering merchant pushes along, as an index into the node's `outgoing` links in the game
files, in their order (absent: 0, the first; D-065). Every value on the 1539 save is below
the node's number of links, and the node's own `steer_power={ 0.418 0.412 0.169 }` lists
the share of steering power sent down each link, in the same order (Wien: Venice,
Rheinland, Saxony). The field stays after a merchant leaves. The links between nodes are in the game files
(`common/tradenodes/00_tradenodes.txt`, `outgoing = { name = "..." }`). The country
block has `trade_embargoed_by={ ... }` and `merchants={ envoy={ ... } }`.

#### Great powers

`great_powers={ original={ rank=1 country="CAS" value=1073.5 } … }` lists the eight great
powers with their score (`value`).

#### World-wide rankings without a full parse

Parsing every country block takes tens of seconds, so `Campaign.quick_stats` scans the
raw blocks with regular expressions instead (~2 s for ~1,400 tags). A country exists if
its `owned_provinces={` list is non-empty. `raw_development=` appears once, at the top of a
country block, and each `regiment={` belongs to one of its armies, including armies at
sea. Checked on 345 sampled countries across all local saves: identical to a full parse
(once armies nested in `navy` are counted too).

#### Holy Roman Empire and coalitions

- `empire.emperor` is the Emperor's tag; `empire.electors` lists electors.
- `empire.imperial_influence` is the imperial authority (e.g. `59.683`).
  `empire.passed_reform` is repeated once per reform passed (e.g.
  `emperor_reichsreform`); its readable name is the localisation key `<reform>_title`.
  The reforms, their order (`required_reform`) and their branches (`gui_container`,
  `disabled_by`) are in `common/imperial_reforms/00_hre_emperor.txt`; players without
  the Emperor DLC use the set in `00_hre.txt`. `meta.dlc_enabled` says which applies.
  A reform needs at least 50 imperial authority (`IMPERIAL_REFORM_COST` in the defines)
  and the electors' votes.
- `empire.old_emperor` (repeated) records past reigns with `country` and `date`.
- Each elector's country block has `is_elector=yes` and `preferred_emperor="HAB"`, the
  candidate it currently backs.
- Membership is per province: `provinces.-<id>.hre=yes`. A country counts as a member
  when its capital province has it.
- `coalition_against_us` is repeated once per member on the country being targeted
  (e.g. `coalition_against_us="VEN"`). Attacking any member brings in the whole coalition.
- Truces live in `active_relations` (see *Estates, relations and money*).

#### Dynamic countries

Colonial nations and other generated tags (`C00`, `D01`, …) have no localisation entry;
their display name is stored in the country block as `name`.

### Clausewitz syntax summary

- `key=value`, `key={ ... }`, and bare-value lists `{ a b c }`.
- `key{ ... }` without `=` also occurs (`map_area_data`).
- Keys can repeat (e.g. multiple `active_war` blocks) — the parser must keep all occurrences.
- Strings are quoted; numbers, dates and tags are unquoted. Booleans are `yes`/`no`.
- **Indentation is not reliable**: some nested blocks are written at column 0, so section
  boundaries must be found by counting braces, never by indentation.
- No comments or escaped quotes appear in saves (they do in game data files).
- Encoding is Windows-1252, not UTF-8 (see above).

### Parsing performance (pure Python, 57 MB gamestate)

| Operation | Time |
| --- | --- |
| Tokenise whole gamestate (11.3 M tokens) | 4.8 s |
| Full parse | 19 s |
| `parse_lazy` top level | 1.4 s |
| `countries` one level deep | 0.9 s (now free: recorded during the top-level scan) |
| Full parse of one country | 0.02 s |

Hence D-008: parse lazily and only what is needed.

## Related files outside the save

### Locating the user data folder

The install folder's `launcher-settings.json` declares
`"gameDataPath": "%USER_DOCUMENTS%/Paradox Interactive/Europa Universalis IV"`.
`%USER_DOCUMENTS%` is the Windows *Documents* known folder, which may be redirected
(e.g. to OneDrive). Resolve it via the OS rather than assuming `~/Documents`.

### `continue_game.json`

Lives in the user data folder and points at the save the game would resume:

```json
{ "title": "Austria 1475.06.21", "date": "Tue Nov 10 21:23:34 2026\n",
  "filename": "save games/Austria1475_06_21.eu4" }
```

A better signal of "the current campaign" than file modification time, because
autosaves rotate and may belong to a different playthrough.

### Localisation

`<game_dir>/localisation/*_l_<language>.yml` maps tags and keys to display names
(e.g. `countries_l_spanish.yml`: `ADE:1 "Adén"`). Files are UTF-8 with a BOM.
Province names use `PROV<id>` keys (`PROV219` → "Toledo"). The full Spanish set is
~129k entries and loads in ~2.3 s.

The player's game language is in the user data folder's `settings.txt`:
`language="l_spanish"`.

## Ironman

Binary format (`EU4bin`) with tokens that map to field names. The token list is not
publicly distributed. Out of scope until a later phase.
