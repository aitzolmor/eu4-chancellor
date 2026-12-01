"""A country's modifiers source by source (D-105)."""

import pytest

from chancellor.context.ae import conquest_ae
from chancellor.context.campaign import Campaign
from chancellor.context.country_effects import country_effects, total
from chancellor.game.ae_rules import AeRules
from chancellor.game.imperial_reforms import ImperialReform, ImperialReformLibrary
from chancellor.game.localisation import Localisation
from chancellor.game.military_rules import IdeaGroup, MilitaryRules
from chancellor.game.rules import GameRules
from chancellor.save.parser import parse

WORLD = """
countries={
    HAB={ owned_provinces={ 1 } absolutism=50.0 religion=catholic technology={ adm_tech=0 }
          active_idea_groups={ innovativeness_ideas=1 } active_policy={ policy="x" }
          government={ reform_stack={ reforms={ "bureaucracy" } } } }
    POL={ owned_provinces={ 2 } }
}
provinces={ -1={ owner="HAB" } -2={ owner="POL" base_tax=10 } }
"""
RULES = MilitaryRules(
    ideas={"innovativeness_ideas": IdeaGroup(ideas=[{"technology_cost": -0.1}])},
    policies={"x": {"administrative_efficiency": 0.05}},
    reforms={"bureaucracy": {"administrative_efficiency": 0.1}},
    absolutism={"administrative_efficiency": 0.3, "discipline": 0.05},
    religions={"catholic": {"tolerance_own": 1.0}},
)


def campaign() -> Campaign:
    return Campaign({"player": "HAB", "date": "1700.1.1"}, parse(WORLD), Localisation())


def test_every_source_with_its_modifiers():
    sources = dict(country_effects(campaign(), "HAB", RULES))
    assert sources["innovativeness_ideas (1)"] == {"technology_cost": -0.1}
    assert sources["absolutism 50"] == {"administrative_efficiency": 0.15, "discipline": 0.025}
    assert sources["reform bureaucracy"] == {"administrative_efficiency": 0.1}
    efficiency, parts = total(list(sources.items()), "administrative_efficiency")
    assert efficiency == pytest.approx(0.3)
    assert [name for name, _ in parts] == ["policy x", "absolutism 50", "reform bureaucracy"]


def test_more_efficiency_means_less_aggressive_expansion():
    c = campaign()
    plain = conquest_ae(c, AeRules(), GameRules(), [2])
    efficient = conquest_ae(c, AeRules(), GameRules(), [2], extra_efficiency=0.3)
    assert ("administrative efficiency", -0.3) in efficient.reduction
    assert efficient.base == pytest.approx(plain.base * 0.7)


def test_static_modifiers_scale_with_the_countrys_values_and_the_crusade_counts():
    world = WORLD.replace(
        "absolutism=50.0",
        "absolutism=50.0 prestige=99.8 current_power_projection=100.0 legitimacy=100.0 "
        "overextension_percentage=0.27",
    ) + (
        'religion_instance_data={ catholic={ papacy={ crusade_target="TUR" } } }\n'
        'active_war={ name="Cruzada" attackers={ "HAB" } defenders={ "TUR" } }\n'
    )
    world = world.replace("    POL={", "    TUR={ owned_provinces={ 3 } }\n    POL={")
    c = Campaign({"player": "HAB", "date": "1567.1.1"}, parse(world), Localisation())
    rules = MilitaryRules(
        religions={"catholic": {}},
        statics={
            "prestige": {"land_morale": 0.1},
            "power_projection": {"land_morale": 0.1},
            "legitimacy": {"diplomatic_reputation": 2.0},
            "over_extension": {"diplomatic_reputation": -2.0},
        },
    )
    sources = dict(country_effects(c, "HAB", rules))
    # The game's 1567 tooltip: prestige +9.9%, power projection +10%, crusade +10%.
    assert sources["prestige 100"]["land_morale"] == pytest.approx(0.0998)
    assert sources["power projection 100"] == {"land_morale": 0.1}
    assert sources["crusade"] == {"land_morale": 0.1}
    reputation, _ = total(list(sources.items()), "diplomatic_reputation")
    assert reputation == pytest.approx(1.0 - 0.54)  # legitimacy 100: half of its 2 (D-109)


def test_the_emperor_gets_the_imperial_reforms_and_conditional_privileges_count():
    world = (
        WORLD.replace(
            "absolutism=50.0",
            "absolutism=50.0 "
            'estate={ type="estate_church" granted_privileges={ { diplomats 1500.1.1 } } }',
        )
        + 'empire={ emperor="HAB" passed_reform="emperor_reichsregiment" }\n'
    )
    c = Campaign({"player": "HAB", "date": "1567.1.1"}, parse(world), Localisation())
    reform = ImperialReform(
        "emperor_reichsregiment",
        "hre",
        modifiers={"emperor": [("diplomatic_reputation", 1)], "member": [("prestige", 1)]},
    )
    rules = MilitaryRules(
        statics={"member_in_hre": {"diplomatic_reputation": 1.0}},
        privilege_conditions={
            "diplomats": [
                ({"NOT": {"has_country_flag": "x"}}, {"diplomatic_reputation": 1.0}),
                ({"has_country_flag": "x"}, {"diplomatic_reputation": 2.0}),
            ]
        },
    )
    holds = lambda trigger: "NOT" in trigger  # noqa: E731 - the flag is not set
    sources = country_effects(
        c, "HAB", rules, imperial=ImperialReformLibrary([reform]), holds=holds
    )
    reputation, parts = total(sources, "diplomatic_reputation")
    # The 1567 tooltip: each passed reform +1 for the Emperor, the privilege +1, and no
    # «member of the Empire» for the Emperor himself.
    assert reputation == 2.0
    assert [name for name, _ in parts] == [
        "imperial reform emperor_reichsregiment",
        "privilege diplomats",
    ]
