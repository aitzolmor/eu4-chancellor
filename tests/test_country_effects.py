"""A country's modifiers source by source (D-105)."""

import pytest

from chancellor.context.ae import conquest_ae
from chancellor.context.campaign import Campaign
from chancellor.context.country_effects import country_effects, total
from chancellor.game.ae_rules import AeRules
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
