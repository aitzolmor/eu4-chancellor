# ruff: noqa: E501  (the fixture keeps each block on one line)
"""Estates, merchants and forts: what the save shows and the actions on them (D-096)."""

from pathlib import Path

import pytest

from chancellor.context.act import ActionError, prepare, verify
from chancellor.context.campaign import Campaign
from chancellor.context.estates import estates_of, forts_of, render_estates, render_forts
from chancellor.context.tools import Toolbox, ToolInputError
from chancellor.game.estates import EstateRules, Privilege, parse_estate_files
from chancellor.game.localisation import Localisation
from chancellor.game.province_map import ProvinceMap
from chancellor.save.parser import parse

WORLD = """
countries={
    HAB={ owned_provinces={ 1 2 3 } allies={ BOH }
          estate={ type="estate_nobles" loyalty=65.8 territory=17.0 granted_privileges={ { estate_nobles_land_rights 1455.3.14 } } }
          estate={ type="estate_church" loyalty=20.0 territory=11.0 } }
    BOH={ owned_provinces={ 4 } }
    POL={ owned_provinces={ 5 } }
}
provinces={
    -1={ name="Wien" owner="HAB" buildings={ fort_15th=yes } }
    -2={ name="Linz" owner="HAB" buildings={ fort_15th=yes } mothball_status=2 }
    -3={ name="Krain" owner="HAB" }
    -4={ name="Praha" owner="BOH" }
    -5={ name="Krakow" owner="POL" }
}
trade={
    node={ definitions="wien" HAB={ val=10.0 has_trader=yes } }
    node={ definitions="venice" HAB={ val=5.0 } }
}
"""
NAMES = {
    "HAB": "Austria",
    "estate_nobles": "Nobleza",
    "estate_church": "Clero",
    "estate_nobles_land_rights": "Derechos sobre la tierra de $ESTATE_NAME$",
    "estate_nobles_strong_duchies": "Ducados fuertes",
    "wien": "Viena",
    "venice": "Venecia",
}
RULES = EstateRules(
    estates={"estate_nobles": ["estate_nobles_land_rights", "estate_nobles_strong_duchies"]},
    privileges={
        "estate_nobles_land_rights": Privilege("estate_nobles_land_rights", "estate_nobles", 5.0),
        "estate_nobles_strong_duchies": Privilege("estate_nobles_strong_duchies", "estate_nobles"),
    },
)


def campaign(world: str = WORLD, date: str = "1540.1.1") -> Campaign:
    return Campaign({"player": "HAB", "date": date}, parse(world), Localisation(NAMES))


def later(old: str, new: str) -> Campaign:
    assert old in WORLD
    return campaign(WORLD.replace(old, new), "1540.6.1")


def test_estates_with_their_privileges_and_the_crown_land():
    (nobles, church) = estates_of(campaign(), "HAB", RULES)
    assert (nobles.name, nobles.loyalty, nobles.land) == ("Nobleza", 65.8, 17.0)
    assert nobles.granted == [("estate_nobles_land_rights", "Derechos sobre la tierra de Nobleza")]
    assert nobles.available == [("estate_nobles_strong_duchies", "Ducados fuertes", 0.0, None)]
    text = render_estates(campaign(), "HAB", [nobles, church])
    assert "- Crown land: 72%" in text
    assert "## Clero (`estate_church`)\n\n- Loyalty 20% — disloyal; land 11%" in text
    assert "- Can be granted: Ducados fuertes (`estate_nobles_strong_duchies`) [?]" in text


def test_privileges_whose_conditions_fail_are_counted_not_listed():
    (nobles, _) = estates_of(campaign(), "HAB", RULES, lambda p: False)
    assert (nobles.available, nobles.ruled_out) == ([], 1)
    text = render_estates(campaign(), "HAB", [nobles])
    assert "- 1 more whose conditions do not hold now" in text
    (allowed, _) = estates_of(campaign(), "HAB", RULES, lambda p: True)
    assert allowed.available[0][3] is True
    privilege = RULES.privileges["estate_nobles_strong_duchies"]
    refused = prepare(
        campaign(), "grant_privilege", privilege.key, privilege=privilege, privilege_allowed=False
    )
    assert not refused.possible and refused.checks[-1] == (
        False,
        "its conditions hold (the game files)",
    )


def test_privileges_are_granted_and_revoked():
    privilege = RULES.privileges["estate_nobles_strong_duchies"]
    grant = prepare(
        campaign(), "grant_privilege", "estate_nobles_strong_duchies", privilege=privilege
    )
    assert grant.possible and grant.action.title == "Grant «Ducados fuertes» to the Nobleza"
    assert "click «Ducados fuertes»" in grant.steps[-1]
    granted = later(
        "{ estate_nobles_land_rights 1455.3.14 } }",
        "{ estate_nobles_land_rights 1455.3.14 } { estate_nobles_strong_duchies 1540.2.1 } }",
    )
    assert verify(granted, grant.action) == (True, "the privilege is granted")
    land = RULES.privileges["estate_nobles_land_rights"]
    assert not prepare(
        campaign(), "grant_privilege", "estate_nobles_land_rights", privilege=land
    ).possible
    revoke = prepare(campaign(), "revoke_privilege", "estate_nobles_land_rights", privilege=land)
    assert revoke.possible
    assert verify(later("{ { estate_nobles_land_rights 1455.3.14 } }", "{ }"), revoke.action)[0]


def test_land_is_seized_from_the_estates():
    seize = prepare(campaign(), "seize_land", None)
    assert seize.possible and seize.action.before["territory"] == 28.0
    assert verify(later("territory=17.0", "territory=12.0"), seize.action) == (
        True,
        "the estates' land 28.0% → 23.0%",
    )


def test_merchants_are_sent_and_recalled():
    send = prepare(campaign(), "send_merchant", "venice", mode="steer")
    assert send.possible and send.action.title == "Send a merchant to Venecia to steer trade"
    steering = later("HAB={ val=5.0 }", "HAB={ val=5.0 has_trader=yes type=1 }")
    assert verify(steering, send.action) == (True, "a merchant is there, steering")
    collecting = later("HAB={ val=5.0 }", "HAB={ val=5.0 has_trader=yes }")
    assert verify(collecting, send.action) == (False, "a merchant is there, collecting")
    assert not prepare(campaign(), "send_merchant", "wien").possible  # one is there already
    recall = prepare(campaign(), "recall_merchant", "wien")
    assert recall.possible
    assert verify(later("val=10.0 has_trader=yes", "val=10.0"), recall.action)[0]
    with pytest.raises(ActionError, match="mode is one of"):
        prepare(campaign(), "send_merchant", "venice", mode="hoard")


def test_forts_are_mothballed_and_reactivated():
    mothball = prepare(campaign(), "mothball_fort", "1")
    assert mothball.possible and mothball.action.title == "Mothball the fort in Wien"
    assert verify(
        later(
            "buildings={ fort_15th=yes } }\n    -2",
            "buildings={ fort_15th=yes } mothball_status=2 }\n    -2",
        ),
        mothball.action,
    )[0]
    assert not prepare(campaign(), "mothball_fort", "3").possible  # no fort
    assert not prepare(campaign(), "mothball_fort", "2").possible  # mothballed already
    reactivate = prepare(campaign(), "reactivate_fort", "2")
    assert reactivate.possible
    assert verify(later(" mothball_status=2", ""), reactivate.action) == (
        True,
        "the fort is active",
    )


def test_inland_forts_are_named_in_the_budget():
    world = ProvinceMap(neighbours={1: {3, 4}, 2: {3, 5}, 3: {1, 2}, 4: {1}, 5: {2}})
    wien, linz = forts_of(campaign(), "HAB", world)
    assert (wien.inland, linz.inland, linz.mothballed) == (True, False, True)  # Krakow is Polish
    text = render_forts(campaign(), [wien, linz])
    assert "## Forts (2; 1 mothballed)" in text
    assert "- Wien (1): 15th, active — inland: mothball it at peace" in text
    assert forts_of(campaign(), "HAB")[0].inland is None


def test_the_tools(tmp_path: Path):
    toolbox = Toolbox(campaign(), None, tmp_path / "pc.json")
    assert "# Estates: Austria (HAB)" in toolbox.run("get_estates", {})
    assert "## Forts (2; 1 mothballed)" in toolbox.run("get_budget", {})
    assert "Mothball the fort in Wien" in toolbox.run(
        "prepare_action", {"kind": "mothball_fort", "target": "Wien"}
    )
    text = toolbox.run("prepare_action", {"kind": "send_merchant", "target": "Venecia"})
    assert "Send a merchant to Venecia to collect" in text
    with pytest.raises(ToolInputError, match="No trade node"):
        toolbox.run("prepare_action", {"kind": "send_merchant", "target": "Atlantis"})


def test_the_rules_are_read_from_the_game_files(tmp_path: Path):
    common = tmp_path / "common"
    (common / "estates").mkdir(parents=True)
    (common / "estate_privileges").mkdir()
    (common / "estates" / "02_nobility.txt").write_text(
        "estate_nobles = {\n\ticon = 2\n\tprivileges = {\n\t\testate_nobles_land_rights\n\t}\n}\n"
    )
    (common / "estate_privileges" / "02_noble_privileges.txt").write_text(
        "# land\nestate_nobles_land_rights = {\n\tland_share = 5\n\tloyalty = 0.05\n"
        "\tis_valid = { has_estate = estate_nobles }\n\tcan_select = { NOT = { tag = FRA } }\n"
        "\tbenefits = { governing_capacity = 100 }\n}\n"
    )
    rules = parse_estate_files(tmp_path)
    assert rules.estates == {"estate_nobles": ["estate_nobles_land_rights"]}
    assert rules.privileges["estate_nobles_land_rights"] == Privilege(
        "estate_nobles_land_rights",
        "estate_nobles",
        5.0,
        0.05,
        0.0,
        [{"has_estate": "estate_nobles"}, {"NOT": {"tag": "FRA"}}],
    )


def test_influence_and_the_crown_land_interactions():
    from chancellor.context.estates import interactions_of
    from chancellor.game.estates import InfluenceRule, Interaction

    world = WORLD.replace(
        "granted_privileges={ { estate_nobles_land_rights 1455.3.14 } } }",
        "granted_privileges={ { estate_nobles_land_rights 1455.3.14 } } "
        'influence_modifier={ value=5.000 desc="EST_VAL_DIET_SUMMONED" date=1480.1.1 } } '
        "interactions_last_used={ { 1 1458.6.1 } { 2 1440.1.1 } }",
    )
    campaign = Campaign({"player": "HAB", "date": "1460.1.1"}, parse(world), Localisation(NAMES))
    rules = EstateRules(
        estates={"estate_nobles": ["estate_nobles_land_rights"]},
        privileges={
            "estate_nobles_land_rights": Privilege(
                "estate_nobles_land_rights", "estate_nobles", 5, influence=0.05
            )
        },
        base_influence={"estate_nobles": 10.0, "estate_church": 10.0},
        influence_rules={
            "estate_nobles": [
                InfluenceRule("EASTERN", {"technology_group": "eastern"}, 5.0),
                InfluenceRule("X", {"odd": 1}, 9.0),
            ]
        },
        interactions=[
            Interaction("sale_of_titles", 0, 60, {"crown_land_share": 10}),
            Interaction("summon_the_diet", 1, 60),
            Interaction("seize_land", 2, 60, {"is_at_war": "no"}),
        ],
    )
    known = {"technology_group": False, "is_at_war": True}

    def condition(trigger):
        return known.get(next(iter(trigger)))

    nobles = estates_of(
        campaign, "HAB", rules, condition=condition, effects={"nobles_influence_modifier": 0.1}
    )[0]
    # 10 base + 17 × 0.5 land + 5 privilege + 5 diet + 10 from modifiers; the eastern rule fails.
    assert nobles.influence == 38.5 and nobles.unknown_conditions == 1
    assert ("land", 8.5) in nobles.influence_parts
    found = {i.key: i for i in interactions_of(campaign, "HAB", rules, condition)}
    assert found["summon_the_diet"].ready_on == "1463.6.1"  # five years after 1458.6.1
    assert found["seize_land"].ready_on is None and found["seize_land"].possible is True
    assert found["sale_of_titles"].last_used is None and found["sale_of_titles"].possible is None
    text = render_estates(campaign, "HAB", [nobles], interactions=list(found.values()))
    assert "- Influence about 38% (base +10, land +8" in text
    assert (
        "- Summon the diet (an estate agenda): on cooldown until 1463.6.1 (used 1458.6.1)" in text
    )
