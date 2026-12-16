# Desktop app design

Design of the Chancellor's desktop window (Phase 4, `app.ui`). It records what the window
does, how it is laid out and how it fits the existing backend. Decisions behind it:
D-006 (docked layout), D-020 (hybrid chat, API only on the player's request) and D-021
(shell and frontend).

## Goals

1. **Game and assistant feel like one workspace** (VISION, secondary goal 1): EU4 and the
   assistant share the screen without alt-tabbing.
2. **Campaign awareness at a glance**: which save the assistant reads, and what needs
   attention (truces ending, coalitions, overextension, an imperial reform ready).
3. **No spending without consent**: the chat costs nothing by default. The paid API chat
   is a mode the player turns on, never something the app picks.
4. **Room to grow**: charts and save history (Phase 5) and computer use (Phase 6) fit
   into the same window later.

Non-goals for the first version: drawing over the game's DirectX surface, embedding the
game window, a custom chat UI that replaces Claude Desktop.

## Hybrid chat (D-020)

| Chat mode | Where the chat runs | Cost | Default |
| --- | --- | --- | --- |
| **Claude Desktop** | Claude Desktop, docked beside the game, using the Chancellor's tools through MCP | Covered by the Claude subscription | Yes |
| **API** | A chat tab inside the Chancellor's window, driven by `ChancellorAgent` | Billed per question | Off; only the player turns it on |

Rules for the API mode:

- It is switched on only by an explicit action of the player: the chat-mode switch in the
  header. Nothing switches it on automatically, and there is no fallback to the API when
  Claude Desktop is missing or busy.
- Turning it on asks for confirmation once per session, saying it is billed per question
  and showing the model and effort in use.
- While it is on, the header shows a badge with what has been spent of the budget
  (D-028), and each answer shows what it cost.
- Without `ANTHROPIC_API_KEY` the switch is disabled, with a tooltip saying why.
- The choice is remembered only for the session; every launch starts in Claude Desktop
  mode.

## Screen layout

The developer's setup (2026-11-13): a main laptop at 2240×1400 with 150% scaling (about
1493×933 logical pixels), where EU4 runs borderless, and at times a second screen at
1920×1080 (a cabled monitor, or a second laptop through Windows' *Project to this PC*,
Miracast, which Windows treats as an extended display). The game's window is never
moved or resized: EU4 draws at its own resolution and ignores outside resizing (D-022).

**Two screens** (preferred when available): EU4 keeps its whole screen; the Chancellor
panel and Claude Desktop are docked side by side on the other one (panel 60%,
Claude Desktop 40%, D-110; Claude Desktop keeps its minimum width, about 600 pixels, and the panel takes the rest, D-121; it docks by itself whenever Claude Desktop's window appears, D-106 and D-121, until the player undocks by hand). *Dock beside the game* (in the panel's menu) arranges them;
*Undock* puts them back.

The app follows a screen appearing or dropping while it runs (D-027): when the second
screen drops, docked windows go back where they were and the floating icon takes over;
when it returns, the panel shows again and docks again if it was docked.

**One screen**: nothing is split. A floating icon (a yellow crown in a dark grey circle) sits
over the game, always on top, and can be dragged anywhere; the app remembers where it
was left. A click, or the hotkey, opens an overlay column on the side of the screen the
player chose in the panel's menu (left or right, remembered; it does not follow the
icon, which is moved out of the way instead): the panel on top, Claude Desktop below,
both above the game. Another click, the hotkey, *Back to the game* or `Esc` puts them
away (Claude Desktop drops behind the game). A right-click offers *Close Chancellor*. The icon is a
native window with real per-pixel transparency (D-023), so only the circle shows. It
is shown only while the game is the active
window, while the overlay is open, or when the game is not running; it hides when the
player switches to another program.

```
┌──────────────────────────────────────────────┬──────────────────────┐
│                                              │  Chancellor panel    │
│                                              │  (overlay, on top)   │
│                 Europa Universalis IV        ├──────────────────────┤
│                 borderless, full screen      │                      │
│                                         (o)  │  Claude Desktop      │
│                                    icon ─┘   │  (overlay, on top)   │
│                                              │                      │
└──────────────────────────────────────────────┴──────────────────────┘
```

The column is 40% of the screen wide, or wider if Claude Desktop will not shrink that
far (about 600 logical pixels): the app measures what it accepted and lines the panel
up with it.

All placement works in physical pixels with a per-monitor DPI-aware process, so the
150% scaling does not shift windows. Windows are found by process (`eu4.exe`,
`claude.exe`) and moved with Win32 calls (`SetWindowPos`), never reparented (D-006).

## The Chancellor panel

> Future direction (ROADMAP, *Idea: goal-based watches and a campaign journal*): the key
> numbers and alerts below largely repeat the game's own screens. The panel's lasting
> value is likely watches tied to the player's goals, goal progress and a journal of
> changes between saves. The current layout stays until that is designed.

From top to bottom:

1. **Header**: country name and tag, in-game date, save file name, "read 2 min ago",
   a refresh button and a **"…" menu** with what is used now and then (D-027): *Dock*
   / *Undock* on two screens; *Back to the game* and the overlay side on one; the
   hotkey; later the chat-mode switch and, in API mode, the billed badge. Under the
   header, a status line shows results and errors only while there is something to
   say.
2. **Alerts**: short, ranked lines from data the tools already produce, each linking to
   the full view. Fired watches come first, framed in red, each with a × to clear
   it once seen (D-041). Outside the page (D-042), one screen shows a red dot on the
   floating icon while any fired watch waits, and two screens flash the panel's
   taskbar button when a new one fires:
   - a truce with a rival ends soon (estimated, D-017);
   - coalition members and the countries at 50+ aggressive expansion;
   - overextension above 0%, war exhaustion, loans;
   - an imperial reform can be proposed (authority ≥ 50);
   - a mission or formable became available since the previous save.
3. **Your plan**: what the player told the Chancellor in chats (goals, wants and
   limits, decisions, D-039) and the watches still waiting, each with a × to remove it.
   With nothing recorded it says what to tell Claude.
4. **Since your last save**: the campaign journal's latest step (D-043), what changed
   between the previous save the Chancellor read and this one.

The key numbers (*At a glance*) and the quick questions (*Ask the Chancellor*) were
removed on 2026-11-24 (D-082): the numbers repeat the game's own top bar, and the
player asks Claude Desktop directly.

While Claude plays on its own (D-070), a banner above the alerts names the goal and the
mode, with *Stop*, and the panel is framed in the autonomy colour. Its decisions are in
the Claude tab only (D-112; the banner showed the latest entries before, D-075). *Stop*
also answers to Ctrl+Shift+X while Claude plays, and its button names the shortcut when
Windows granted it (D-124). When
the run ends the frame goes, and the same box, in quieter colours, becomes the run's
report (why it stopped, actions prepared and seen done) until the player closes it.

There is no footer: everything the player does not need while playing lives in the
menu, so the overlay panel (about 350 px high on one screen) keeps its room for the
alerts and numbers.

Tabs: **Campaign** (the sections above), **Roadmap** (D-094: the steps Claude drew up
for the campaign, in order, the current one framed in the accent colour, each with why, the year it
should be done by, a progress bar and its measures; late steps marked; before there is
one, a «Draw up a roadmap» button that sends Claude Desktop the request and waits for
the tab to fill in, D-110), **Claude** (while the autonomous mode runs and after a run,
D-110: its whole diary, newest first, each decision with the reason Claude gave apart,
events and their choices, its notes, checks and the roadmap's steps), **War** (always there: the war room while at war, D-091, laid out for the wide panel without scrolling, D-110: the score on
a bar from -100 to +100, a box saying to ask for peace and what the score covers;
in two columns, your side against theirs as split bars (regiments by kind, men, ships,
discipline, morale, and the force, regiments × strength), one table of every country at
war sortable by any column (forces and quality; the first 14, or all), then what to do
and the sieges in order with the closest army; below, at peace or at war, *Simulate a war*, D-122: pick a rival or neighbour, or type any country, to see both sides as they would line up today, with each country's chance of joining as a sortable column, the expected totals as split bars, the enemy's worst case, and warnings for a truce, allies bound to the other side and the coalition risk), **Charts** (D-045: the campaign's numbers
over time, from the journal, and, below, development, regiments and income against the
rivals, or up to three countries picked with *Compare with*, D-048 and D-049; hovering a
chart snaps to the nearest save and its tooltip lists the main events that save first
saw, whose small marks sit on the time axis, D-112) and
**Chat** (only while the API mode is on).

## Architecture

```
pywebview window ──(js_api calls)──► chancellor.app.ui.Api ──► context.* queries
      ▲                                     │                    (same Toolbox as MCP)
      └──────(evaluate_js events)───────────┤
                                            ├──► watcher thread: new save → reload → push
                                            ├──► app.layout: find, move and size windows
                                            └──► llm.client.ChancellorAgent (API mode only)
```

- `app.ui`: creates the window and a small `Api` object whose methods the page calls
  (`status()`, `alerts()`, `dock()`, `set_chat_mode()`, ...). Results are JSON built from
  the existing dataclasses; Markdown renderers stay for the CLI and the tools.
- `watcher`: polls the save folder (as `CampaignProvider` does for MCP), reloads on a new
  save and pushes a `save-changed` event to the page.
- `app.layout`: Win32 window handling through `ctypes`; no extra dependency.
- Frontend: plain HTML, CSS and JavaScript modules under `src/chancellor/app/web/`, no
  build step. Libraries (charts later) are vendored files, so the app works offline.
- Long calls (loading a 60 MB save, a war check) run off the UI thread; the page shows
  a loading state and never freezes.

## Visual direction

The panel sits next to a dark, ornate game, so it is dark by default with a light theme
available: charcoal surfaces, off-white text, a single yellow accent for focus and
alerts, a red for errors, the enemy side and the autonomous mode, compact type
(13–14 px), no animation beyond state changes. It should read as a calm instrument
panel, not compete with the map.

The palette (D-111, the user's choice): background `#323437`, main `#e2b714`, sub
`#646669`, text `#d1d0c5`, sub alt `#2c2e31` (cards, the menu), error `#ca4754` and
extra error `#7e2a33` (tinted backgrounds). Secondary and muted text, borders and a
lighter error for text (`#e8828b`) are steps between them that keep text at 4.5:1. The
charts draw the player in the main yellow, then blue and green.

**Language** (D-111): the menu's *Language* row switches the panel between English,
French and Spanish at once; the choice is remembered, and until it is made the panel
follows the game's language (others get English). Python's sentences (alerts, the
journal's events, the war plan, goal progress, the Claude tab) are translated on their
way to the panel (D-113); names stay as the game wrote them.

## Open questions

- None at the moment. Docking over Miracast works, and the app follows the second
  screen dropping and returning (verified 2026-11-14).

## Build order

1. Panel window with the header and key numbers, reading the current save (no docking).
   **Done** (`chancellor app`).
2. Watcher and live refresh. **Done** (`chancellor.watcher.SaveWatcher`).
3. Alerts. **Done** (`chancellor.context.alerts`); "new missions or formables since the
   previous save" is left for later, since it needs the previous save's state.
4. Docking on two screens and the floating icon with an overlay on one (D-022).
   **Done** (`chancellor.app.layout`). Verified live: on two screens the panel and
   Claude Desktop land pixel-exact on the second one and undock restores them; on one
   screen, with EU4 in front and running as administrator, the icon drags, opens and
   closes the overlay, hides when the game is not in front, and quits. Over Miracast
   (2026-11-14) the second laptop appears as an ordinary extended monitor (1366×768 at
   96 DPI, offset below the top of the main screen) and docking works the same.
   Follow-ups (D-027), verified live on 2026-11-14: the second screen dropping and
   returning while the app runs, the icon's place remembered between sessions, the
   overlay side chosen by the player, and the rarely used actions moved into a menu.
5. Quick questions and a system-wide hotkey (D-026). **Done** (the quick questions
   were removed again in D-082; the hotkey stays)
   (`chancellor.app.quick_questions`, `chancellor.app.hotkey`). Verified live on two
   screens: a question is copied and Claude Desktop comes forward, and the hotkey works
   with EU4 (running as administrator) in front. The overlay toggle through the hotkey
   reuses the floating icon's code path; it was not tried separately on one screen.
6. API chat tab behind the chat-mode switch, on a budget (D-028). **Done**
   (`chancellor.app.api_chat`, `llm.cost`, `app.budget`); the page was checked with a
   stubbed bridge.
7. Charts and history (Phase 5). **Charts done** (D-045, `charts.js`): six small
   line charts from the campaign journal, checked in the browser with 21 real
   saves. PDX Tools was evaluated (D-067): linked from the menu (*Open in PDX
   Tools* opens the site and shows the latest save in Explorer to drop on it), not
   embedded. The model points to a chart with `show_chart` (D-068): the panel comes up
   on its Charts tab with that chart marked, checked in the browser with a stubbed
   bridge and the user's journal, then live through Claude Desktop's MCP server.
