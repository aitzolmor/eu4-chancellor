"""Command-line entry point, installed as the ``chancellor`` command."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from chancellor import __version__
from chancellor.app.clipboard import ClipboardError, copy_to_clipboard
from chancellor.config import Settings, load_settings, write_user_config
from chancellor.context.ae import render_ae_section
from chancellor.context.campaign import Campaign, CountryLookupError
from chancellor.context.decisions import check_decisions, render_decisions
from chancellor.context.missions import mission_tree, render_missions
from chancellor.context.summarizer import briefing
from chancellor.context.targets import find_targets, render_targets
from chancellor.context.tools import Toolbox, ToolInputError
from chancellor.context.war_check import check_war, render_war_check
from chancellor.context.world import render_world, world_overview
from chancellor.discovery import find_game_installs, find_user_dir, game_version, is_game_dir
from chancellor.files import state_dir
from chancellor.game.ae_rules import AeRules
from chancellor.game.cache import cache_dir, clear_cache
from chancellor.game.coring_rules import CoringRules
from chancellor.game.decisions import DecisionLibrary
from chancellor.game.development_rules import DevelopmentRules
from chancellor.game.imperial_reforms import ImperialReformLibrary
from chancellor.game.localisation import Localisation, detect_language
from chancellor.game.missions import MissionLibrary
from chancellor.game.modifiers import ModifierLibrary
from chancellor.game.power_rules import PowerRules
from chancellor.game.province_map import ProvinceMap
from chancellor.game.rules import GameRules
from chancellor.live.casus_belli import load_casus_belli
from chancellor.live.gamelog import game_log_for, game_log_path, read_probe, render_probe
from chancellor.live.probe import MOD_NAME, cb_types_from, install
from chancellor.plain import to_plain
from chancellor.player.backfill import backfill, pick, render_groups, save_groups
from chancellor.player.context import context_path
from chancellor.save.loader import ENCODING as SAVE_ENCODING
from chancellor.save.loader import SaveFormatError, find_current_save, load_save
from chancellor.wiki.store import import_exports, render_hits, search, wiki_path


class CliError(Exception):
    """An error to report to the user as ``error: <message>`` with exit code 1."""


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="chancellor",
        description="AI assistant for Europa Universalis IV.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # Options shared by every command that reads a save and prints Markdown.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--save", type=Path, help="Save file to use (default: the current campaign)."
    )
    common.add_argument(
        "--copy", action="store_true", help="Also copy the output to the clipboard."
    )
    common.add_argument("--output", type=Path, help="Also write the output to this file.")
    common.add_argument(
        "--json",
        action="store_true",
        help="Print the structured result as JSON instead of Markdown (summary, country, "
        "war-check, world; D-107).",
    )
    common.add_argument(
        "--language", help="Name language, e.g. english or spanish (default: game setting)."
    )

    sub.add_parser(
        "summary",
        parents=[common],
        help="Print a briefing of your own country.",
        description="Print a Markdown briefing of the current campaign, ready for an LLM.",
    )
    country = sub.add_parser(
        "country",
        parents=[common],
        help="Print a briefing of any country.",
        description=(
            "Print a Markdown briefing of any country, including its relation to the player. "
            "Accepts a tag (BUR) or a name in the game's language (Borgoña, borgona, Borg)."
        ),
    )
    country.add_argument("name", nargs="+", help="Country tag or name.")

    war = sub.add_parser(
        "war-check",
        parents=[common],
        help="Who would fight if you declared war on a country.",
        description=(
            "List who would defend the target (allies, subjects, overlord, guarantors, the "
            "Emperor, coalitions) and who would join you, with the strength of each side."
        ),
    )
    war.add_argument("target", nargs="+", help="Target country tag or name.")
    war.add_argument(
        "--attacker", help="Attacking country tag or name (default: you). Quote names with spaces."
    )

    world = sub.add_parser(
        "world",
        parents=[common],
        help="Overview of the world: great powers, rankings, alliances and wars.",
        description=(
            "Print the big picture: great powers, the largest countries, the alliance "
            "networks of the major powers, ongoing wars, personal unions and the HRE."
        ),
    )
    world.add_argument("--top", type=int, default=10, help="Countries per ranking (default 10).")

    missions = sub.add_parser(
        "missions",
        parents=[common],
        help="Mission tree of a country with progress, requirements and rewards.",
        description=(
            "Show a country's mission tree (default: yours) from the game files, marking "
            "what is completed, available now and locked, with requirements and rewards."
        ),
    )
    missions.add_argument("name", nargs="*", help="Country tag or name (default: you).")
    missions.add_argument(
        "--brief", action="store_true", help="Only titles and status, no requirements/rewards."
    )

    decisions = sub.add_parser(
        "decisions",
        parents=[common],
        help="Formable nations and decisions a country can take, with a checklist.",
        description=(
            "List the formable nations and decisions a country (default: you) can see, "
            "each with its requirements marked met, not met or unchecked."
        ),
    )
    decisions.add_argument("name", nargs="*", help="Country tag or name (default: you).")
    decisions.add_argument("--formables", action="store_true", help="Only formable nations.")

    targets = sub.add_parser(
        "targets",
        parents=[common],
        help="Where to expand: wanted provinces by owner, with war odds.",
        description=(
            "Cross the provinces wanted by available missions, visible formable nations, "
            "claims and cores with who holds them now and a war check against each owner."
        ),
    )
    targets.add_argument("name", nargs="*", help="Country tag or name (default: you).")
    targets.add_argument("--top", type=int, default=15, help="War targets to list (default 15).")

    player = sub.add_parser(
        "player-context",
        parents=[common],
        help="What you told the Chancellor you want in this campaign.",
        description=(
            "Your goals, wants and limits, decisions and notes recorded in chats for the "
            "current campaign, and what you said about yourself. Remove a wrong entry with "
            "--remove."
        ),
    )
    player.add_argument("--remove", type=int, metavar="ID", help="Remove the entry with this id.")

    probe = sub.add_parser(
        "probe",
        help="Prototype: a mod that reports war score to the game's log (D-044).",
        description=(
            "install: write the probe mod into the game's mod folder (enable it in the "
            "launcher's playset). read: show what the mod wrote to logs/game.log."
        ),
    )
    probe.add_argument("action", choices=["install", "read"])
    setup = sub.add_parser(
        "setup",
        help="Find the game and your saves, and remember them (run this first).",
        description=(
            "Finds the game's installation and your EU4 data folder (saves, settings), "
            "checks them, and writes them to your config (~/.eu4-chancellor/config.env) so "
            "every command works from any folder. Pass a folder to override what it finds."
        ),
    )
    setup.add_argument("--game-dir", type=Path, help="The game's installation folder.")
    setup.add_argument("--user-dir", type=Path, help="Your EU4 data folder (holds 'save games').")
    setup.add_argument(
        "--check", action="store_true", help="Only show what it finds; write nothing."
    )

    evaluate = sub.add_parser(
        "eval",
        help="Run the evaluation set: real questions and what each tool must answer (D-058).",
        description=(
            "Runs each set in evals/ (or the files given) against the save it names in your "
            "save folder, and reports which checks fail. Saves are not in the repository: "
            "a set whose save is missing is skipped."
        ),
    )
    evaluate.add_argument("files", nargs="*", type=Path, help="Sets to run (default: evals/).")
    evaluate.add_argument(
        "--model",
        help="Ask the questions to this model on an OpenAI-compatible server instead "
        "(e.g. LM Studio's qwen3-4b) and report its tool choice and answers (D-062).",
    )
    evaluate.add_argument(
        "--base-url", default="http://localhost:1234/v1", help="The server (default: LM Studio)."
    )
    evaluate.add_argument("--cases", help="Comma-separated case ids to ask (default: all).")

    drill = sub.add_parser(
        "drill",
        help="Drill the autonomous mode on your saves: goal, mode, verdicts (D-073).",
        description=(
            "Runs each drill in evals/drills*.toml (or the files given) on the save it names: "
            "records the goal, starts autonomy in drill mode, and puts the goal's action and "
            "every recommendation through prepare_action, reporting the mode's verdicts and "
            "the checks that fail. With --model, a local model takes the next step instead. "
            "Drills whose save is missing are skipped."
        ),
    )
    drill.add_argument("files", nargs="*", type=Path, help="Drill files (default: evals/).")
    drill.add_argument("--cases", help="Comma-separated drill ids (default: all).")
    drill.add_argument(
        "--model", help="A model on an OpenAI-compatible server (e.g. LM Studio's qwen3-4b)."
    )
    drill.add_argument(
        "--base-url", default="http://localhost:1234/v1", help="The server (default: LM Studio)."
    )

    journal = sub.add_parser(
        "journal",
        parents=[common],
        help="What changed between the saves the Chancellor has read.",
        description=(
            "Provinces, wars, allies, rulers, ideas and key numbers that changed between "
            "the saves of the current campaign the Chancellor has read, newest first. "
            "Reading a save here records it too."
        ),
    )
    journal.add_argument("--saves", type=int, default=6, help="Steps back to show (default 6).")
    journal.add_argument(
        "--backfill",
        action="store_true",
        help="Add older saves of this campaign: lists them by campaign id; with --ids, reads "
        "the groups picked (about 3 s a save).",
    )
    journal.add_argument(
        "--ids",
        help="Campaign id prefixes to backfill, comma-separated (from --backfill's list).",
    )

    sub.add_parser(
        "mcp",
        help="Run the MCP server so Claude Desktop can use the Chancellor's tools.",
        description=(
            "Serve the queries over the Model Context Protocol (stdio). Claude Desktop "
            "starts this command itself; see `chancellor mcp-config`."
        ),
    )
    mcp_config = sub.add_parser(
        "mcp-config",
        help="Print (or write) an MCP client's configuration for the Chancellor's server.",
        description=(
            "Print the JSON to merge into Claude Desktop's claude_desktop_config.json, "
            "with this installation's Python and your save and game folders. With "
            "--client lmstudio --write, add it to LM Studio's mcp.json instead (D-062)."
        ),
    )
    mcp_config.add_argument(
        "--client",
        choices=["claude", "lmstudio"],
        default="claude",
        help="The MCP client (default: Claude Desktop).",
    )
    mcp_config.add_argument(
        "--write",
        action="store_true",
        help="Write it into the client's file (LM Studio only), keeping other servers.",
    )

    sub.add_parser(
        "app",
        help="Open the Chancellor panel, a desktop window to keep beside the game.",
        description=(
            "Open the desktop panel with your campaign at a glance. Needs the optional "
            'UI dependency: pip install -e ".[ui]".'
        ),
    )

    sub.add_parser(
        "clear-cache",
        help="Delete cached game data (it is rebuilt automatically when needed).",
    )

    trim = sub.add_parser(
        "trim-save",
        help="Trim a real save to a small text fixture for the tests (D-107).",
        description=(
            "Keeps the chosen countries (without the ledger and other bulky blocks), "
            "their provinces (the fields the tools read), their wars and the diplomacy "
            "between them. The result loads like a save."
        ),
    )
    trim.add_argument("save", type=Path, help="The .eu4 save to trim (not ironman).")
    trim.add_argument("--countries", required=True, help="Tags, comma separated: HAB,POL.")
    trim.add_argument("--out", type=Path, required=True, help="Where to write the fixture.")

    shortcut = sub.add_parser(
        "shortcut",
        help="Put an «EU4 Chancellor» shortcut on the Desktop and in the Start menu (D-089).",
        description=(
            "The shortcut opens the panel without a console window, with the Chancellor's "
            "icon, from this installation. Run it again after moving the installation."
        ),
    )
    shortcut.add_argument("--no-desktop", action="store_true", help="Not on the Desktop.")
    shortcut.add_argument("--no-start-menu", action="store_true", help="Not in the Start menu.")

    wiki_import = sub.add_parser(
        "wiki-import",
        help="Index pages exported from the game wiki (Special:Export XML files).",
        description=(
            "The wiki blocks automated downloads: log in, open Special:Export in your "
            "browser, export the pages you want (current revision only) and pass the XML "
            "files here. The index replaces any earlier one and stays on this computer."
        ),
    )
    wiki_import.add_argument("files", nargs="+", type=Path, help="Exported XML files.")

    wiki_search = sub.add_parser("wiki-search", help="Search the imported wiki.")
    wiki_search.add_argument("query", nargs="+", help="English game terms.")
    wiki_search.add_argument("--max", type=int, default=4, help="Results to show (default 4).")

    chat = sub.add_parser(
        "chat",
        help="Chat with the Chancellor about your campaign (needs an Anthropic API key).",
        description=(
            "Ask questions in plain language; Claude looks up your save and the game files "
            "with the same queries as the other commands. Reloads automatically when you save."
        ),
    )
    chat.add_argument("--save", type=Path, help="Save file to use (default: the current one).")
    chat.add_argument("--language", help="Name language (default: game setting).")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI.

    Args:
        argv: Arguments without the program name. Defaults to ``sys.argv[1:]``.

    Returns:
        Process exit code.
    """
    args = build_parser().parse_args(argv)
    _use_utf8()
    if args.command == "eval":
        if args.model:
            return _run_model_evals(args)
        return _run_evals(args.files)
    if args.command == "drill":
        return _run_drills(args)
    if args.command == "shortcut":
        from chancellor.app.shortcut import create_shortcuts, shortcut_folders  # noqa: PLC0415

        if sys.platform != "win32":
            return _fail("Shortcuts are made on Windows only.")
        folders = shortcut_folders(not args.no_desktop, not args.no_start_menu)
        try:
            made = create_shortcuts(state_dir(), folders)
        except OSError as exc:
            return _fail(str(exc))
        for path in made:
            print(f"Created {path}", file=sys.stderr)
        return 0
    if args.command == "trim-save":
        from chancellor.save.trim import trim_file  # noqa: PLC0415

        try:
            raw = load_save(args.save)
        except (OSError, SaveFormatError) as exc:
            return _fail(str(exc))
        tags = [t.strip().upper() for t in args.countries.split(",") if t.strip()]
        text = trim_file(raw.meta, raw.gamestate, tags)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(text.encode(SAVE_ENCODING, errors="replace"))  # as saves are
        print(f"Wrote {args.out} ({len(text) // 1024} KB)", file=sys.stderr)
        return 0
    if args.command == "clear-cache":
        removed = clear_cache()
        print(f"Removed {removed} cached file(s) from {cache_dir()}.", file=sys.stderr)
        return 0
    if args.command == "wiki-import":
        missing = [str(f) for f in args.files if not f.is_file()]
        if missing:
            print(f"error: no such file: {', '.join(missing)}", file=sys.stderr)
            return 2
        report = import_exports(args.files)
        print(
            f"Indexed {report.pages} pages ({report.redirects} redirects, {report.chunks} "
            f"sections) into {wiki_path()}.",
            file=sys.stderr,
        )
        return 0
    if args.command == "wiki-search":
        query = " ".join(args.query)
        try:
            print(render_hits(query, search(query, max(1, args.max))))
        except FileNotFoundError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        return 0
    try:
        if args.command == "setup":
            return _setup(args)
        if args.command == "summary":
            settings = load_settings()
            campaign, save_path = _load_campaign(args, settings)
            found = briefing(
                campaign,
                reforms=_imperial_reforms(settings),
                power_rules=_power_rules(settings),
                development=_development(settings),
                coring=CoringRules.load(settings.game_dir) if settings.game_dir else None,
            )
            return _emit(args, _out(args, found, found.render()), f"Briefing for {save_path.name}")
        if args.command == "country":
            settings = load_settings()
            campaign, save_path = _load_campaign(args, settings)
            tag = campaign.resolve_country(" ".join(args.name))
            found = briefing(
                campaign,
                tag,
                reforms=_imperial_reforms(settings),
                power_rules=_power_rules(settings),
                development=_development(settings),
                coring=CoringRules.load(settings.game_dir) if settings.game_dir else None,
            )
            return _emit(
                args, _out(args, found, found.render()), f"Briefing of {campaign.label(tag)}"
            )
        if args.command == "war-check":
            settings = load_settings()
            campaign, _ = _load_campaign(args, settings)
            target = campaign.resolve_country(" ".join(args.target))
            attacker = campaign.resolve_country(args.attacker) if args.attacker else None
            report = check_war(campaign, target, attacker)
            if args.json:
                return _emit(args, _out(args, report, ""), "War check")
            text = render_war_check(
                campaign, report, load_casus_belli(campaign, game_log_for(settings.save_dir))
            )
            if settings.game_dir is not None:
                ae_rules = AeRules.load(settings.game_dir)
                rules = GameRules.load(settings.game_dir)
                text += "\n" + render_ae_section(campaign, ae_rules, rules, target, attacker)
            return _emit(args, text, f"War check against {campaign.label(target)}")
        if args.command == "world":
            campaign, save_path = _load_campaign(args, load_settings())
            overview = world_overview(campaign, top=max(1, args.top))
            return _emit(
                args, _out(args, overview, render_world(campaign, overview)), "World overview"
            )
        if args.command == "missions":
            settings = load_settings()
            if settings.game_dir is None:
                raise CliError("Missions are read from the game files; set EU4_GAME_DIR.")
            campaign, _ = _load_campaign(args, settings)
            tag = campaign.resolve_country(" ".join(args.name)) if args.name else campaign.player
            tree = mission_tree(
                campaign,
                MissionLibrary.load(settings.game_dir),
                tag,
                GameRules.load(settings.game_dir),
            )
            modifiers = ModifierLibrary.load(settings.game_dir)
            text = render_missions(campaign, tree, brief=args.brief, modifiers=modifiers)
            return _emit(args, text, f"Missions of {campaign.label(tag)}")
        if args.command == "decisions":
            settings = load_settings()
            if settings.game_dir is None:
                raise CliError("Decisions are read from the game files; set EU4_GAME_DIR.")
            campaign, _ = _load_campaign(args, settings)
            tag = campaign.resolve_country(" ".join(args.name)) if args.name else campaign.player
            checks = check_decisions(
                campaign,
                GameRules.load(settings.game_dir),
                DecisionLibrary.load(settings.game_dir),
                tag,
                missions=MissionLibrary.load(settings.game_dir),
                formables_only=args.formables,
            )
            modifiers = ModifierLibrary.load(settings.game_dir)
            text = render_decisions(campaign, tag, checks, modifiers)
            return _emit(args, text, f"Decisions of {campaign.label(tag)}")
        if args.command == "mcp":
            from chancellor.app.mcp_server import CampaignProvider, build_server

            settings = load_settings()

            def load_path(path: Path) -> Campaign:
                options = argparse.Namespace(save=path, language=None)
                return _load_campaign(options, settings)[0]

            build_server(CampaignProvider(settings, load_path)).run("stdio")
            return 0
        if args.command == "app":
            settings = load_settings()

            def load_panel_save(path: Path) -> Campaign:
                options = argparse.Namespace(save=path, language=None)
                return _load_campaign(options, settings)[0]

            try:
                from chancellor.app.ui import run_panel

                run_panel(settings, load_panel_save)
            except ImportError as exc:
                raise CliError(
                    f'The panel needs pywebview ({exc}). Install it with: pip install -e ".[ui]"'
                ) from exc
            except Exception as exc:
                if sys.stderr is None:  # the shortcut has no console to show it (D-089)
                    return _fail(f"The panel stopped: {exc}")
                raise
            return 0
        if args.command == "mcp-config":
            from chancellor.app.mcp_server import (
                CLIENT_CONFIGS,
                desktop_config_json,
                write_client_config,
            )

            settings = load_settings()
            if not args.write:
                _write_stdout(desktop_config_json(settings) + "\n")
                return 0
            if args.client not in CLIENT_CONFIGS:
                raise CliError(
                    "--write is for --client lmstudio; Claude Desktop's file is edited by hand."
                )
            path = CLIENT_CONFIGS[args.client]
            try:
                backup = write_client_config(path, settings)
            except ValueError as exc:
                raise CliError(str(exc)) from exc
            kept = f" (previous file kept as {backup.name})" if backup else ""
            print(f"Added the Chancellor to {path}{kept}.", file=sys.stderr)
            return 0
        if args.command == "chat":
            settings = load_settings()

            def load(current: Settings) -> tuple[Campaign, Path]:
                campaign, path = _load_campaign(args, current)
                args.save = None  # after the first load, always follow the newest save
                return campaign, path

            from chancellor.app.chat import run_chat  # deferred: the SDK is slow to import

            return run_chat(settings, load)
        if args.command == "probe":
            settings = load_settings()
            if settings.save_dir is None:
                raise CliError("Set EU4_SAVE_DIR: the mod and the log sit next to it.")
            if args.action == "install":
                cb_types = cb_types_from(settings.game_dir)
                written = install(settings.save_dir.parent / "mod", cb_types)
                for path in written:
                    print(path, file=sys.stderr)
                print(
                    f"Installed '{MOD_NAME}' (checks {len(cb_types)} casus belli types). Enable "
                    "it in the launcher's playset, or in dlc_load.json when the game starts "
                    "without the launcher; play a few months, then run: chancellor probe read",
                    file=sys.stderr,
                )
                return 0
            log = game_log_path(settings.save_dir)
            try:
                _write_stdout(render_probe(read_probe(log), log))
            except FileNotFoundError as exc:
                raise CliError(f"No game log at {log}: start the game first.") from exc
            return 0
        if args.command == "journal":
            settings = load_settings()
            campaign, _ = _load_campaign(args, settings)
            toolbox = Toolbox(campaign, settings.game_dir, context_path(settings.save_dir))
            toolbox.remember_save()
            if args.backfill:
                return _backfill(args, settings, campaign, toolbox)
            text = toolbox.run("get_campaign_journal", {"saves": args.saves})
            return _emit(args, text, "Campaign journal")
        if args.command == "player-context":
            settings = load_settings()
            campaign, _ = _load_campaign(args, settings)
            toolbox = Toolbox(campaign, settings.game_dir, context_path(settings.save_dir))
            if args.remove is not None:
                done = toolbox.run(
                    "update_player_context", {"action": "remove", "entry": args.remove}
                )
                print(done, file=sys.stderr)
            text = toolbox.run("get_player_context", {})
            return _emit(args, text, "Player context")
        if args.command == "targets":
            settings = load_settings()
            if settings.game_dir is None:
                raise CliError("Targets need the game files; set EU4_GAME_DIR.")
            campaign, _ = _load_campaign(args, settings)
            tag = campaign.resolve_country(" ".join(args.name)) if args.name else campaign.player
            report = find_targets(
                campaign,
                GameRules.load(settings.game_dir),
                MissionLibrary.load(settings.game_dir),
                DecisionLibrary.load(settings.game_dir),
                tag,
                ProvinceMap.load(settings.game_dir),
            )
            text = render_targets(
                campaign,
                report,
                top=max(1, args.top),
                casus_belli=load_casus_belli(campaign, game_log_for(settings.save_dir)),
            )
            return _emit(args, text, f"Expansion targets of {campaign.label(tag)}")
    except ValueError as exc:  # e.g. a country attacking itself
        return _fail(str(exc))
    except (CliError, CountryLookupError, ToolInputError) as exc:
        return _fail(str(exc))
    print(f"'{args.command}' is not implemented yet. See docs/ROADMAP.md.", file=sys.stderr)
    return 1


def _imperial_reforms(settings: Settings) -> ImperialReformLibrary | None:
    """Imperial reforms for briefings, or ``None`` without the game files."""
    return ImperialReformLibrary.load(settings.game_dir) if settings.game_dir else None


def _development(settings: Settings) -> tuple[DevelopmentRules, GameRules] | None:
    """Development cost rules for briefings, or ``None`` without the game files."""
    if settings.game_dir is None:
        return None
    return DevelopmentRules.load(settings.game_dir), GameRules.load(settings.game_dir)


def _power_rules(settings: Settings) -> PowerRules | None:
    """Monarch power cost rules for briefings, or ``None`` without the game files."""
    return PowerRules.load(settings.game_dir) if settings.game_dir else None


TESTED_VERSION = "1.37"  # the game version the tools were checked against


def _setup(args: argparse.Namespace) -> int:
    """Find the game and the player's data folder, check them and save them (D-047)."""
    lines = []
    installs = find_game_installs()
    if args.game_dir:
        game = args.game_dir.expanduser()
        if not is_game_dir(game):
            raise CliError(f"{game} does not look like the game: no eu4.exe and common folder.")
        version = game_version(game)
        lines.append(f"Game: {game} (version {version or 'unknown'}, given)")
    elif installs:
        best = installs[0]
        game, version = best.path, best.version
        lines.append(f"Game: {game} (version {version or 'unknown'}, found in {best.found_by})")
        for other in installs[1:]:
            lines.append(f"  also found: {other.path} ({other.version or 'unknown'}), not used")
    else:
        raise CliError("The game was not found. Run: chancellor setup --game-dir <folder>")
    if version and TESTED_VERSION not in version:
        lines.append(f"  note: the tools were checked on {TESTED_VERSION}; some numbers may differ")

    user = args.user_dir.expanduser() if args.user_dir else find_user_dir()
    if user is None or not (user / "save games").is_dir():
        raise CliError(
            "Your EU4 data folder (with 'save games') was not found. Start the game once, "
            "or run: chancellor setup --user-dir <folder>"
        )
    saves = user / "save games"
    count = len(list(saves.glob("*.eu4")))
    try:
        current = find_current_save(saves).name
    except FileNotFoundError:
        current = "none yet"
    lines.append(f"Saves: {saves} ({count} saves; current: {current})")
    language = detect_language(user)
    lines.append(f"Language: {language} (from the game's settings.txt)")
    lines.append(
        "Wiki: "
        + (
            "imported"
            if wiki_path().is_file()
            else "not imported (optional: chancellor wiki-import)"
        )
    )
    values = {"EU4_GAME_DIR": str(game), "EU4_SAVE_DIR": str(saves), "EU4_LANGUAGE": language}
    if args.check:
        lines.append("\nNothing written (--check).")
    else:
        path = write_user_config(values)
        lines += [
            f"\nSaved to {path}. Every command now works from any folder.",
            "Next: chancellor summary (a briefing of your campaign), "
            "chancellor mcp-config (to use it from Claude Desktop), chancellor app (the panel).",
        ]
    _write_stdout("\n".join(lines) + "\n")
    return 0


def _backfill(
    args: argparse.Namespace, settings: Settings, campaign: Campaign, toolbox: Toolbox
) -> int:
    """List the country's older saves by campaign id, or read the groups picked (D-045)."""
    if settings.save_dir is None:
        raise CliError("Set EU4_SAVE_DIR to backfill from its saves.")
    groups = save_groups(settings.save_dir, campaign.player)
    if not args.ids:
        _write_stdout(
            f"Saves of {campaign.label(campaign.player)} by campaign id. The game changes the "
            "id within one campaign, so pick the groups that belong to this one, e.g.\n"
            "  chancellor journal --backfill --ids 1c4db895,11e70c34\n\n"
            + render_groups(groups, campaign.campaign_id)
        )
        return 0
    picked = pick(groups, args.ids.split(","))
    if not picked:
        raise CliError(f"No campaign id starts with: {args.ids}")
    loc = campaign.loc

    def record(path: Path) -> bool:
        return toolbox.remember_other(Campaign.from_raw(load_save(path), loc))

    count = backfill(picked, record, lambda text: print(text, file=sys.stderr))
    _write_stdout(f"Recorded {count} saves in the journal.\n")
    return 0


def _load_campaign(args: argparse.Namespace, settings: Settings) -> tuple[Campaign, Path]:
    """Load the requested (or current) save together with localisation."""
    save_path: Path | None = args.save
    if save_path is None:
        if settings.save_dir is None:
            raise CliError("No save given and EU4_SAVE_DIR is not set (see .env.example).")
        try:
            save_path = find_current_save(settings.save_dir)
        except FileNotFoundError as exc:
            raise CliError(str(exc)) from exc

    try:
        raw = load_save(save_path)
    except (OSError, SaveFormatError) as exc:
        raise CliError(str(exc)) from exc

    loc = Localisation()
    if settings.game_dir is not None:
        language = args.language or settings.language
        if language is None:
            user_dir = settings.save_dir.parent if settings.save_dir else save_path.parent.parent
            language = detect_language(user_dir)
        loc = Localisation.load(settings.game_dir, language)

    return Campaign.from_raw(raw, loc), save_path


def _run_evals(files: list[Path]) -> int:
    """Run the evaluation sets; exit code 1 if any check fails (D-058)."""
    import tempfile

    from chancellor.evals import eval_files, load_eval, open_save, render_results, run_eval

    settings = load_settings()
    language = settings.language or (
        detect_language(settings.save_dir.parent) if settings.save_dir else "english"
    )
    failed = 0
    for path in files or eval_files():
        evalset = load_eval(path)
        with tempfile.TemporaryDirectory() as work:
            runner = open_save(evalset, settings.save_dir, settings.game_dir, language, Path(work))
            if runner is None:
                print(
                    f"Skipped {evalset.name}: {evalset.save} is not in the save folder.",
                    file=sys.stderr,
                )
                continue
            results = run_eval(evalset, runner)
        _write_stdout(render_results(evalset, results))
        failed += sum(1 for r in results if not r.passed)
    return 1 if failed else 0


def _run_drills(args: argparse.Namespace) -> int:
    """Run the drills of the autonomous mode; exit code 1 if any fails (D-073)."""
    import tempfile

    from chancellor.drill import (
        Saves,
        check,
        drill_files,
        dry_run,
        load_drills,
        render_dry_run,
        render_model_drill,
        run_model_drill,
    )

    settings = load_settings()
    language = settings.language or (
        detect_language(settings.save_dir.parent) if settings.save_dir else "english"
    )
    ids = {i.strip() for i in args.cases.split(",")} if args.cases else None
    saves = Saves(settings.save_dir, settings.game_dir, language)
    failed = 0
    for path in args.files or drill_files():
        for drill in load_drills(path):
            if ids and drill.id not in ids:
                continue
            with tempfile.TemporaryDirectory() as work:
                toolbox = saves.toolbox(drill, Path(work))
                if toolbox is None:
                    print(f"Skipped {drill.id}: {drill.save} is not here.", file=sys.stderr)
                    continue
                if args.model:
                    from chancellor.app.mcp_server import INSTRUCTIONS
                    from chancellor.llm.local import ask

                    result = run_model_drill(
                        toolbox,
                        drill,
                        lambda q, t: ask(
                            q, t, args.model, system=INSTRUCTIONS, base_url=args.base_url
                        ),
                        Path(work),
                    )
                    _write_stdout(render_model_drill(result, args.model))
                    failed += not result.passed
                    continue
                run = dry_run(toolbox, drill)
                failures = check(run)
                _write_stdout(render_dry_run(run, failures) + "\n")
                failed += bool(failures)
    return 1 if failed else 0


def _run_model_evals(args: argparse.Namespace) -> int:
    """Ask a model the evaluation questions with the Chancellor's tools (D-062).

    Returns:
        1 if any answer fails, as the checks without a model do (D-058).
    """
    import tempfile

    from chancellor.app.mcp_server import INSTRUCTIONS
    from chancellor.evals import (
        eval_files,
        load_eval,
        open_save,
        render_model_results,
        run_model_eval,
    )
    from chancellor.llm.local import ask

    settings = load_settings()
    ids = [i.strip() for i in args.cases.split(",")] if args.cases else None
    failed = 0
    for path in args.files or eval_files():
        evalset = load_eval(path)
        with tempfile.TemporaryDirectory() as work:
            tools = open_save(evalset, settings.save_dir, settings.game_dir, "spanish", Path(work))
            if tools is None:
                print(f"Skipped {evalset.name}: {evalset.save} is not here.", file=sys.stderr)
                continue
            results = run_model_eval(
                evalset,
                lambda q, t=tools: ask(
                    q, t, args.model, system=INSTRUCTIONS, base_url=args.base_url
                ),
                ids,
                # Each result as it comes: a slow local run can be stopped without losing it.
                lambda r, s=evalset: print(
                    render_model_results(s, args.model, [r]).split("\n", 2)[2],
                    file=sys.stderr,
                    flush=True,
                ),
            )
        _write_stdout(render_model_results(evalset, args.model, results))
        failed += sum(1 for r in results if not r.passed)
    return 1 if failed else 0


def _out(args: argparse.Namespace, result: Any, markdown: str) -> str:
    """The Markdown, or with ``--json`` the structured result as JSON (D-107)."""
    if getattr(args, "json", False):
        return json.dumps(to_plain(result), ensure_ascii=False, indent=2) + "\n"
    return markdown


def _emit(args: argparse.Namespace, text: str, what: str) -> int:
    """Print the output and honour ``--output`` and ``--copy``."""
    _write_stdout(text)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    if args.copy:
        try:
            copy_to_clipboard(text)
        except ClipboardError as exc:
            return _fail(str(exc))
        print(f"{what} copied to the clipboard.", file=sys.stderr)
    return 0


def _write_stdout(text: str) -> None:
    """Write text to stdout (UTF-8, see :func:`_use_utf8`)."""
    sys.stdout.write(text)


def _use_utf8() -> None:
    """Make stdout and stderr UTF-8, even on consoles with a legacy code page."""
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def _fail(message: str) -> int:
    if sys.stderr is None:  # started without a console (the shortcut, pythonw): show it
        from chancellor.app.shortcut import alert  # noqa: PLC0415

        alert(message)
        return 1
    print(f"error: {message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
