# Handoff — project state

Snapshot for picking the work up in a new session, rewritten on **2026-12-16**, updated on 2026-12-19. Keep it
to what is true now: history goes in [DECISIONS](DECISIONS.md) and
[ROADMAP](ROADMAP.md).

Read [CLAUDE.md](../CLAUDE.md) first for the conventions, then this file. For depth:
[ROADMAP](ROADMAP.md) (task list), [DECISIONS](DECISIONS.md) (why, D-001 to D-131),
[SAVE_FORMAT](SAVE_FORMAT.md) (verified save facts), [ARCHITECTURE](ARCHITECTURE.md)
(every module).

## How it is used

The player talks to **Claude Desktop**, which reads the campaign through the MCP server
(34 tools) at no extra cost; the **panel** (`chancellor app`) stands beside the game with
alerts, charts, the War tab and the roadmap. Claude can also **act in the game** with
computer use, one action at a time (`prepare_action`, `verify_action`) or on its own
towards a goal (the autonomous mode, an experiment no longer developed, D-131). The **probe mod** adds monthly figures, the war
score and casus belli. The user plays Austria, now Austria-Hungary (`AUH`,
1699 in the newest save), in Spanish, on easy, non-ironman.

## Where the work is

A **consolidation** after an outside review of the repository, whose findings were
checked one by one (ROADMAP, *Consolidation after an outside review*). Done: war figures
(D-123), the autonomous mode's *Stop* and limits (D-124), the player's files (D-125), the
smaller errors (D-126), the tools split by area (D-127), CI (D-128), the API
chat removed (D-129), supply limits and siege lengths (D-130). Version **0.2.0** gathers
it for a release. What is left are checks in the game.

## Next

1. **Checks only the user can make, in the game:**
   - Claude Desktop no longer blank: open the panel then Claude, close the panel, close
     Claude and open it again (D-121);
   - an ally said to stay out for "another war" that the game says would come: note the
     ally and the date (not reproduced on the 1648 save);
   - what a province costs on the peace screen at the next war: Austria-Hungary should
     pay 20% less (D-126);
   - the supply limit of a province and the days of a siege phase in the war plan (D-130).
2. A release's packaged folder on a computer without Python (ROADMAP).

## Rules the user has set

- No paid API: the app does not use one (D-129).
- The autonomous mode is closed (D-131): do not extend it or propose runs unless asked.
- The user is no expert in the game: have them check numbers against its tooltips, not
  strategy.
- Reading the game's memory is ruled out, and so is getting round the wiki's block.

## Traps we hit

### The save and the game data

- **Paths.** Documents is redirected to OneDrive (`OneDrive\Documentos\…`), and several
  old EU4 installs exist on the machine; only `C:\Games\Europa Universalis IV` counts.
  `continue_game.json` is a better guide to the current campaign than file modification
  times.
- **Two save layouts.** Manual saves are zip archives; autosaves are plain text with
  meta and gamestate concatenated. Saves are Windows-1252 encoded, not UTF-8.
- **Parser surprises.**
  - Indentation is unreliable, and the key `map_area_data{` appears without `=`.
  - The parser groups repeated keys, which loses their order. That is why `if`/`else`
    chains are reassembled specially.
  - `complex_dynamic_effect` stores script *inside quoted strings*.
- **Save semantics.**
  - Diplomatic links stay in the save after their `end_date`; filter them with
    `Campaign.active_links`.
  - `coalition_against_us` is repeated once per member.
  - Rulers are references into the country history, and elective monarchies use
    `foreign_heir`; 0.6% of rulers still go unresolved.
  - The war score is there once a quarter, from the **attacker's** side: read it through
    `wars.war_score` (D-123). `persistent_attackers` and `persistent_defenders` list
    everyone who ever fought; those still in are in `attackers` and `defenders`.
  - Opinions in the save leave out fixed modifiers such as an alliance (D-120).
  - Casus belli are not in the save: the probe mod lists them, else their conditions are
    checked (D-051, D-101). Truces are, in `active_relations` (`truce=yes`, `last_war`),
    but without an end date (estimated, D-017).
- **Localisation.** Stat names live under `MODIFIER_X`, `x` or `X`, and some of those are
  long descriptions. Texts contain colour codes and `[Root.…]` placeholders.

### Performance

- Never fully parse every country (tens of seconds). Use `quick_stats` (regex) and
  `exists()` (regex) instead.
- A "C-speed" brace scanner was measured and was not faster, so it was dropped. Opening
  the save is now ~2.3 s.

### Tooling on this machine

- **The Bash tool mangles backslashes** in inline Python heredocs (`\n`, `\\`). Write
  multi-line fix scripts to a file in the scratchpad and run that file instead.
- **PowerShell 5.1 breaks `gh pr create --body`** when the body contains quotes. Always
  use `--body-file`.
- **`gh` is not on the Git Bash PATH.** Prefix commands with
  `export PATH="$PATH:/c/Program Files/GitHub CLI"`.
- **Merging and CI.**
  - Merging a stacked PR's base with `--delete-branch` closed the dependent PR (#3).
    Open follow-up PRs against `main` instead; their diff shrinks once the base merges.
  - The repository does not allow auto-merge, and `--admin` merges are blocked.
  - GitHub's Windows runners sometimes queue for 30+ minutes.
- **Tests and the cache.** The tests used to write into the real game-data cache;
  `tests/conftest.py` now redirects it to a temporary folder.
- **Previewing the panel page.** The in-app browser shows `file://` pages as static
  snapshots without their CSS and JS. Serve `src/chancellor/app/web` with
  `python -m http.server` (a local `.claude/launch.json`, not committed) and inject a stub
  `window.pywebview.api` that returns a real `PanelApi.status()` result.
- **Testing the real window.** `webview.start(func)` runs `func` in a thread once the
  window is up; it can read the page with `window.evaluate_js(...)` and close it with
  `window.destroy()`, which makes a quick end-to-end check.
- **Screens.** The main laptop is 2240×1400 at 150% scaling (about 1493×933 logical);
  window placement must be per-monitor DPI aware.
- **Docking across scalings.** A window moved from the 150% screen to a 100% one rescales
  itself on arrival (`WM_DPICHANGED`), undoing a size set in the same call: Claude
  Desktop ended at 2/3 size. `_Win32.place` moves first, then sizes with the invisible
  borders of the new DPI (11 px at 150%, 7 px at 100%).
- **EU4 runs as administrator here.** With an elevated window in front, Windows hides
  the mouse buttons from normal programs: `GetAsyncKeyState` read nothing while EU4 was
  active, though the cursor position and clicks on our own windows still arrived. The
  floating icon's page reports press and release for that reason (D-022). Check with a
  token query (`TokenElevation`) when input behaves differently with the game in front.
  `RegisterHotKey` is not affected: the panel's hotkey works with the elevated game in
  front (verified 2026-11-14).
- **Claude Desktop virtualises `%LOCALAPPDATA%`.** It is an MSIX (Store) app, so every
  process started from it, Claude Code's shells included, reads and writes
  `AppData\Local\Packages\Claude_…\LocalCache\Local\…` instead of the real folder.
  A `chancellor app` started from Claude Code and one started from the user's own
  terminal therefore see different `state.json` files (and caches). Have the user
  start the app from their own terminal for any test that spans two runs.
- **EU4 ignores outside resizing.** `SetWindowPos` on its borderless SDL window changes
  nothing; never plan a layout that needs the game to shrink.
- **Win32 handles from ctypes.** `HWND_TOPMOST` is `-1` and must reach `SetWindowPos`
  as a pointer-sized value, so `_Win32` declares `argtypes` on its own `WinDLL`
  instances (never on the shared `ctypes.windll`, which pywebview uses too). Without
  them the call failed silently and the overlay was neither on top nor resized.
- **pywebview and hidden windows.** A window created with `hidden=True` is centred on
  its first `show()`, which can land after our move; the overlay places it once
  visible, then again 0.3 s later. Destroying windows from inside a pending `js_api`
  call hangs; `PanelApi.quit` does it on another thread, and the panel's `closing`
  handler must not cancel a quit.
- **Web views cannot be round.** WebView2 paints outside a window region
  (`SetWindowRgn`), so a pywebview window always shows square corners; transparency and
  colour keys do not help. Anything that must not be rectangular is a native layered
  window (D-023). Check such claims by sampling screen pixels with and without the
  window (`GetPixel` on the screen DC), as was done here.
- **Areas with a colour.** In `map/area.txt` some areas start with `color = { ... }`;
  the parser then keeps the bare province ids under the empty key `""`. `_geography`
  dropped them until D-031, so 50 areas (Austria's own among them) and every region built
  from them were short of provinces.
- **The wiki blocks automated access.** Its API and anonymous `Special:Export` answer
  with a bot challenge or 403. Never work around that: the user exports pages in their
  own browser while logged in, and `chancellor wiki-import` indexes the XML. Many titles
  are redirects (Aggressive expansion → Relations); after an export, list the redirect
  targets it lacks and have the user export those too. Run the import from the user's
  terminal, not from Claude Code: the index lives in `%LOCALAPPDATA%`, which Claude
  Desktop's container virtualises (see above).
- **Checking game mechanics.** The game's tooltips show the exact figure and its parts
  (technology cost, monthly power, leader pool), and the user can read them without
  knowing strategy. That is how D-029 was calibrated: a level's year is the block after
  the current level in `common/technologies`, years ahead are whole years, the
  neighbour bonus is a flat -5%, ideas only discount their own category, and
  corruption and innovativeness are cut to a thousandth. Ask for a screenshot of the
  tooltip rather than guessing.
- **The difficulty changes the player's numbers.** The user plays on easy
  (`setgameplayoptions` starts with 1), and `difficulty_easy_player` cuts AE by a third
  among other things. When an estimate is off by a constant factor for every country,
  look at the difficulty modifiers first (D-034).
- **Diagnosing the live app.** A run that logs the button state, cursor, foreground
  window and icon actions (only on change) found the elevation problem in one try;
  keep that approach for input issues.
- **"Claude Desktop" is this app.** The `claude.exe` window docking moves is the same
  Claude app the Code tab runs in, so a live docking test moves the conversation window.

### MCP and Claude Desktop

- **mcp 2.x API.** `FastMCP` was renamed `MCPServer` (`mcp.server.mcpserver`), and
  attributes are snake_case (`server_info`, `is_error`).
- **Errors.** Only `ToolError` messages reach Claude; other exceptions are masked.
- **Two programs, the same files.** The panel and the MCP server run at once. A change to
  a file they share goes through `chancellor.files` (`locked`, `load_json`,
  `save_with_backup`); *Stop* has a file of its own (D-124, D-125).
- **The shortcut opens a packaged copy** (`%LOCALAPPDATA%\Programs\EU4 Chancellor`), not
  the repository: build and copy it again for a fix to reach the panel.
- **Restart to see a change.** Claude Desktop keeps its MCP server running with the code
  it started with; so does the panel.
- **stdio.** The server talks over stdio, so nothing may print to stdout.
- **Configuration.**
  - Claude Desktop is installed as a Microsoft Store (MSIX) package, so edit its config
    through *Settings → Developer → Edit Config*.
  - `mcpServers` must be a **top-level** key.
  - Close the app fully before saving, or it may overwrite the file.
  - The server gets its paths from `env` in that config, because `.env` is not found from
    Claude Desktop's working directory.

### Secrets

The app needs none. An old `.env` may still hold an `ANTHROPIC_API_KEY`, which nothing
reads: never print it or commit it.

**Tip:** a Claude Code session on this machine has the `eu4-chancellor` MCP tools too
(`mcp__eu4-chancellor__*`), so play-tests can be run from here at no API cost. They read
the newest save, so ask the user to save first when the campaign has moved on.
