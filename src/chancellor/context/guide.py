"""Guide: the game's screens and buttons for each recommendation (Phase 6; D-059).

The second rung of the vision's ladder (Advise, Guide, Act). A recommendation has a
stable ``kind`` and ``target`` (D-056); this module turns them into steps in the game's
interface, naming every screen and button with the game's own text in the player's
language, read from its localisation files, so the steps match what the player sees.

Only what the game's files settle is used: F1 opens the country screen (``topbar.gui``);
the tabs and buttons are named by their localisation keys. The other tabs' function keys
live in the game's code, not its files, so the steps go through F1 and the tab.
"""

from __future__ import annotations

from chancellor.context.alerts import title
from chancellor.context.campaign import Campaign

# Interface text: localisation key, and the English fallback when the key is missing.
UI: dict[str, tuple[str, str]] = {
    "court": ("HEADER_COURT", "Court"),
    "diplomacy": ("HEADER_DIPLOMACY", "Diplomacy"),
    "economy": ("HEADER_ECONOMY", "Economy"),
    "technology": ("HEADER_TECHNOLOGY", "Technology"),
    "ideas": ("HEADER_IDEAS", "Ideas"),
    "missions": ("HEADER_MISSIONS", "Missions"),
    "decisions": ("HEADER_MISSION_REMOVE", "Decisions"),
    "stability": ("HEADER_STABILITY_EXPANSION", "Stability and Expansion"),
    "declare_war": ("WARTITLE", "Declare War"),
    "sue_for_peace": ("PEACETITLE", "Sue for Peace"),
    "improve_relations": ("HINT_IMPROVERELATIONS_TITLE", "Improve Relations"),
    "fabricate_claim": ("FABRICATE_CLAIM", "Fabricate Claim"),
    "make_core": ("CV_BUILD_CORE", "Make core"),
    "repay_loan": ("CV_REPAY_LOAN", "Repay Loan"),
    "take_loan": ("TAKE_LOAN", "Take Loan"),
    "buildings": ("HINT_BUILDING_TITLE", "Buildings"),
    "offer_alliance": ("ALLIANCETITLE", "Offer Alliance"),
    "royal_marriage": ("HINT_ENTERROYALMARRIAGE_TITLE", "Royal Marriage"),
    "recruit": ("TIP_CONSTR_UNIT", "Recruit regiment"),
    "infantry": ("INFANTRY", "Infantry"),
    "cavalry": ("CAVALRY", "Cavalry"),
    "artillery": ("ARTILLERY", "Artillery"),
    "mercenaries": ("MACRO_MERCS", "Mercenaries"),
    "rivals": ("HINT_RIVAL_TITLE", "Rivals"),
    "save_game": ("MENU_BAR_SAVE_GAME", "Save Game"),
    "save": ("SAVE", "Save"),
    "annex": ("ANNEXTITLE", "Annex"),
    "integrate": ("HINT_INTEGRATE_TITLE", "Integrate"),
    "boost_stability": ("CV_BOOST_STABILITY", "Boost stability"),
    "dismiss": ("DISMISS", "Dismiss"),
    "army_maintenance": ("ARMYMAINTENANCE", "Army Maintenance"),
    "navy_maintenance": ("FLEETMAINTENANCE", "Fleet Maintenance"),
    "advisors": ("HINT_ADVISOR_TITLE", "Advisors"),
    "base_tax": ("BASE_TAX", "Base Tax"),
    "base_production": ("BASE_PRODUCTION", "Base Production"),
    "base_manpower": ("BASE_MANPOWER", "Base Manpower"),
    "fort_maintenance": ("EXPENSEFORTM", "Fort Maintenance"),
    "estates": ("ESTATES_TITLE", "Estates"),
    "add_privileges": ("MANAGE_ESTATE_PRIVILEGES", "Add Privileges"),
    "grant_privilege": ("CONFIRM_GRANT_PRIVILEGE_TITLE", "Grant Privilege"),
    "revoke_privilege": ("CONFIRM_REVOKE_PRIVILEGE_TITLE", "Revoke Privilege"),
    "seize_land": ("seize_land", "Seize Land"),
    "crown_land": ("CROWNLAND", "Crown Land"),
    "adm": ("adm_tech", "Administrative Technology"),
    "dip": ("dip_tech", "Diplomatic Technology"),
    "mil": ("mil_tech", "Military Technology"),
}
COUNTRY_SCREEN = "F1 (your country)"
BASE = {"adm": "base_tax", "dip": "base_production", "mil": "base_manpower"}
PEACE_CHOICE = {
    "white_peace": "demand nothing (a white peace)",
    "concede": "choose what to give up",
}


def ui(campaign: Campaign, name: str) -> str:
    """An interface text in the game's language, in «guillemets»."""
    key, fallback = UI[name]
    return f"«{campaign.loc.get(key, '') or fallback}»"


def save_steps(campaign: Campaign, name: str) -> list[str]:
    """Saving under a name, by keys where they exist (D-087)."""
    return [
        f"press Esc to open the menu and click {ui(campaign, 'save_game')}",
        f"select the name box's text (Ctrl+A), type «{name}», check that the box shows "
        "exactly that (the name already there is the player's own save, and Enter would "
        f"overwrite it), and press Enter (or click {ui(campaign, 'save')})",
        "press Esc to close the menu (the game stays paused)",
    ]


def _province_name(campaign: Campaign, province: str) -> str:
    """The name the map shows: the save's, which follows renames (Widin, not Vidin)."""
    data = campaign.province(int(province)) if province.isdigit() else None
    return str((data or {}).get("name") or campaign.loc.province(province))


def steps(
    campaign: Campaign,
    kind: str,
    target: str | None,
    *,
    building: str | None = None,
    terms: str | None = None,
    unit: str | None = None,
    to: str | None = None,
    category: str | None = None,
    level: str | None = None,
    demands: list[str] | None = None,
    reparations: bool = False,
    mode: str | None = None,
    estate: str | None = None,
) -> list[str]:
    """The steps in the game for a recommendation, or none when it is not one action.

    Args:
        campaign: The loaded save (for names in the game's language).
        kind: The recommendation's kind (``complete_mission``, ``declare_war``, ...).
        target: Its target: a mission or decision key, a country tag, a province id or
            a technology category.
        building: For ``build_building``: the building's key.
        terms: For ``make_peace``: ``demand``, ``white_peace`` or ``concede``.
        unit: For ``recruit_regiment``: ``infantry``, ``cavalry`` or ``artillery``.
        to: For ``move_army``: the destination province id.
        category: ``adm``, ``dip`` or ``mil``, for advisors and development (D-090).
        level: ``min`` or ``max``, for maintenance.
        demands: For ``make_peace``: the provinces to demand, by name (D-093).
        reparations: For ``make_peace``: add war reparations too.
        mode: For ``send_merchant``: ``collect`` or ``steer``.
        estate: For privileges: the estate's key.
    """
    tab = lambda name: f"{COUNTRY_SCREEN} → {ui(campaign, name)} tab"  # noqa: E731
    named = f"«{title(campaign, target)}»" if target else "it"
    if kind in ("complete_mission", "time_mission"):
        found = [tab("missions"), f"click {named}: it is highlighted when it can be completed"]
        if kind == "time_mission":
            found.append("or leave it until the better reward's condition holds")
        return found
    if kind == "form_nation":
        return [tab("decisions"), f"click {named} and confirm"]
    if kind == "buy_technology" and target in ("adm", "dip", "mil"):
        return [tab("technology"), f"click the button under {ui(campaign, target)}"]
    if kind == "buy_idea":
        return [tab("ideas"), "click the next idea of the group"]
    if kind == "raise_stability":
        return [tab("stability"), f"click {ui(campaign, 'boost_stability')}"]
    if kind == "core_province" and target:
        # The name the map shows: the save's, which follows renames (Widin, not Vidin).
        data = campaign.province(int(target)) if target.isdigit() else None
        province = str((data or {}).get("name") or campaign.loc.province(target))
        return [
            f"click {province} on the map (or find it with the map's search)",
            f"click {ui(campaign, 'make_core')} in the province window",
        ]
    if kind == "repay_loan":
        return [tab("economy"), f"click {ui(campaign, 'repay_loan')} beside a loan"]
    if kind == "take_loan":
        return [tab("economy"), f"click {ui(campaign, 'take_loan')} and accept"]
    if kind == "build_building" and target and building:
        data = campaign.province(int(target)) if target.isdigit() else None
        province = str((data or {}).get("name") or campaign.loc.province(target))
        name = campaign.loc.get(f"building_{building}", "") or building
        return [
            f"click {province} on the map (or find it with the map's search)",
            f"open the province's {ui(campaign, 'buildings')} and click «{name}»",
        ]
    if kind in ("offer_alliance", "royal_marriage") and target:
        return [
            f"click any province of {campaign.name(target)} on the map, then its flag in the "
            f"province window to open its {ui(campaign, 'diplomacy')}",
            f"click {ui(campaign, kind)} and send it",
        ]
    if kind in ("recruit_regiment", "hire_mercenaries") and target:
        place = _province_name(campaign, target)
        if kind == "recruit_regiment" and unit in ("infantry", "cavalry", "artillery"):
            last = f"click {ui(campaign, unit)}"
        else:
            last = (
                f"open its {ui(campaign, 'mercenaries')} list, scroll it to the end (it holds "
                "more companies than it shows at first) and hire one you can afford"
            )
        return [
            f"click {place} on the map (or find it with the map's search)",
            f"in the province window, click {ui(campaign, 'recruit')}",
            last,
        ]
    if kind == "move_army" and target and to:
        return [
            f"select the army «{target}» (in the army list on the right of the screen, or "
            "click it on the map)",
            f"right-click {_province_name(campaign, to)} on the map: the game finds the path; "
            "check the marching line it draws",
        ]
    if kind == "improve_relations" and target:
        return [
            f"click any province of {campaign.name(target)} on the map, then its flag in the "
            f"province window to open its {ui(campaign, 'diplomacy')}",
            f"click {ui(campaign, 'improve_relations')} (it sends a diplomat)",
        ]
    if kind == "fabricate_claim" and target:
        return [
            f"click {_province_name(campaign, target)} on the map (or find it with the "
            "map's search)",
            f"click {ui(campaign, 'fabricate_claim')} in the province window (it sends a "
            "diplomat; the claim takes months)",
        ]
    if kind == "set_rival" and target:
        return [
            tab("diplomacy"),
            f"under {ui(campaign, 'rivals')}, click an empty slot and choose "
            f"{campaign.name(target)}",
        ]
    if kind == "choose_idea_group" and target:
        name = campaign.loc.get(target, "") or target
        return [tab("ideas"), f"click an empty idea group slot and choose «{name}»"]
    if kind == "annex_subject" and target:
        union = campaign.subject_type(campaign.player, target) == "personal_union"
        return [
            f"click any province of {campaign.name(target)} on the map, then its flag to "
            f"open its {ui(campaign, 'diplomacy')}",
            f"click {ui(campaign, 'integrate' if union else 'annex')}",
        ]
    words = {"adm": "administrative", "dip": "diplomatic", "mil": "military"}
    if kind == "hire_advisor" and category in words:
        return [
            tab("court"),
            f"under {ui(campaign, 'advisors')}, click the empty {words[category]} slot and "
            "hire a candidate you can afford (the cheapest skill that serves is enough)",
        ]
    if kind == "dismiss_advisor" and category in words:
        return [
            tab("court"),
            f"click the {words[category]} advisor's portrait and {ui(campaign, 'dismiss')}",
        ]
    if kind == "set_maintenance" and target in ("army", "navy") and level in ("min", "max"):
        slider = ui(campaign, f"{target}_maintenance")
        side = "all the way left" if level == "min" else "all the way right"
        return [tab("economy"), f"drag the {slider} slider {side}"]
    if kind == "develop_province" and target and category in BASE:
        return [
            f"click {_province_name(campaign, target)} on the map (or find it with the map's "
            "search)",
            f"in the province window, click the + beside {ui(campaign, BASE[category])}",
        ]
    if kind in ("grant_privilege", "revoke_privilege") and target:
        from chancellor.context.act import privilege_name  # act imports this module

        estate_name = campaign.loc.get(estate or "", "") or "the estate"
        name = privilege_name(campaign, target, estate or "")
        if kind == "grant_privilege":
            return [
                tab("estates"),
                f"under «{estate_name}», click {ui(campaign, 'add_privileges')}",
                f"click «{name}» and {ui(campaign, 'grant_privilege')}",
            ]
        return [
            tab("estates"),
            f"under «{estate_name}», click the granted privilege «{name}» and "
            f"{ui(campaign, 'revoke_privilege')}",
        ]
    if kind == "seize_land":
        return [
            tab("estates"),
            f"beside {ui(campaign, 'crown_land')}, click {ui(campaign, 'seize_land')} and "
            "confirm (every estate loses land and loyalty)",
        ]
    if kind in ("send_merchant", "recall_merchant") and target:
        node = campaign.text(target)
        found = [
            "open the trade map mode (the map mode buttons at the bottom right)",
            f"click the trade node «{node}» on the map",
        ]
        if kind == "recall_merchant":
            return [*found, "in the node's window, click the recall button beside your merchant"]
        how = (
            "choose to collect from it"
            if mode != "steer"
            else "choose to steer trade, along the arrow towards your home node"
        )
        return [*found, f"in the node's window, click the send merchant button and {how}"]
    if kind in ("mothball_fort", "reactivate_fort") and target:
        word = "mothball" if kind == "mothball_fort" else "reactivate"
        return [
            f"click {_province_name(campaign, target)} on the map (or find it with the map's "
            "search)",
            f"in the province window, click the button beside the fort to {word} it",
        ]
    if kind == "save_game" and target:
        return save_steps(campaign, target)
    if kind == "fix_deficit":
        return [
            tab("economy"),
            f"lower {ui(campaign, 'army_maintenance')} or {ui(campaign, 'fort_maintenance')} "
            "while at peace",
            f"or {ui(campaign, 'court')} tab: {ui(campaign, 'dismiss')} an advisor you can spare",
        ]
    if kind == "declare_war" and target:
        return [
            f"click any province of {campaign.name(target)} on the map, then its flag in the "
            f"province window to open its {ui(campaign, 'diplomacy')}",
            f"click {ui(campaign, 'declare_war')} and choose the casus belli",
        ]
    if kind == "get_casus_belli" and target:
        return [
            f"click a province of {campaign.name(target)} next to yours",
            f"click {ui(campaign, 'fabricate_claim')} (it sends a diplomat)",
        ]
    if kind == "make_peace" and target and (demands or reparations):
        found = [
            f"click any province of {campaign.name(target)} on the map, then its flag to open "
            f"its {ui(campaign, 'diplomacy')}",
            f"click {ui(campaign, 'sue_for_peace')}",
        ]
        if demands:
            found.append(
                "on the peace screen, add exactly these provinces (click each one on the map "
                f"or in the list): {', '.join(demands)}"
            )
        if reparations:
            found.append("add war reparations")
        found.append(
            "check that the total war score is the one given and that the AI's answer is "
            "positive, then send it"
        )
        return found
    if kind == "make_peace" and target:
        return [
            f"click any province of {campaign.name(target)} on the map, then its flag to open "
            f"its {ui(campaign, 'diplomacy')}",
            f"click {ui(campaign, 'sue_for_peace')}, "
            f"{PEACE_CHOICE.get(terms or '', 'choose what to demand')}, and send it",
        ]
    if kind == "hold_expansion":
        return [
            "for each country named, click one of its provinces, then its flag to open its "
            f"{ui(campaign, 'diplomacy')}",
            f"click {ui(campaign, 'improve_relations')} (it sends a diplomat)",
        ]
    if kind in ("spend_power", "save_power") and target in ("adm", "dip", "mil"):
        return [tab("technology"), f"see what {ui(campaign, target)} and ideas cost"]
    if kind == "work_towards_mission":
        return [tab("missions"), f"hover {named} for what it still needs"]
    return []
