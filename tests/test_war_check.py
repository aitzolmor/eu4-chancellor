import pytest

from chancellor.context.campaign import Campaign
from chancellor.context.war_check import call_to_arms, check_war, render_war_check
from chancellor.game.localisation import Localisation
from chancellor.save.parser import parse

# A small world:
#   HAB (player, Emperor, in HRE) with vassal LAN, tributary TRI and ally CAS.
#   BUR (target, in HRE) with ally FRA, a vassal GEL, guarantor ENG and ally SAV,
#   which is also allied to HAB.
#   VEN belongs to a coalition against HAB together with GEN.
#   POL is outside the HRE.
WORLD = """
date=1475.6.21
countries={
    HAB={ owned_provinces={ 134 } capital=134 subjects={ LAN TRI } allies={ CAS SAV }
          coalition_against_us="VEN" coalition_against_us="GEN"
          army={ regiment={ } regiment={ } regiment={ } }
          manpower=50.000 max_manpower=60.000 raw_development=190.000
          technology={ mil_tech=6 } }
    LAN={ owned_provinces={ 1 } overlord=HAB army={ regiment={ } } manpower=5.000 }
    TRI={ owned_provinces={ 2 } overlord=HAB manpower=1.000 }
    CAS={ owned_provinces={ 3 } allies={ HAB } army={ regiment={ } regiment={ } }
          manpower=20.000 }
    SAV={ owned_provinces={ 4 } allies={ HAB BUR } manpower=3.000 }
    BUR={ owned_provinces={ 192 } capital=192 subjects={ GEL } allies={ FRA SAV }
          army={ regiment={ } regiment={ } } manpower=10.000 max_manpower=20.000
          raw_development=250.000 technology={ mil_tech=6 } }
    GEL={ owned_provinces={ 5 } overlord=BUR manpower=2.000 }
    FRA={ owned_provinces={ 183 } allies={ BUR } army={ regiment={ } regiment={ } }
          navy={ ship={ } army={ regiment={ } regiment={ } } } manpower=40.000 }
    ENG={ owned_provinces={ 236 } manpower=15.000 }
    VEN={ owned_provinces={ 112 } capital=112 army={ regiment={ } } manpower=8.000 }
    GEN={ owned_provinces={ 101 } army={ regiment={ } } manpower=6.000 }
    POL={ owned_provinces={ 262 } capital=262 manpower=20.000 }
    DED={ }
}
diplomacy={
    dependency={ first="HAB" second="LAN" subject_type="vassal" }
    dependency={ first="HAB" second="TRI" subject_type="tributary_state" }
    dependency={ first="BUR" second="GEL" subject_type="vassal" }
    dependency={ first="HAB" second="OLD" subject_type="vassal" end_date=1460.1.1 }
    guarantee={ first="ENG" second="BUR" }
    guarantee={ first="POL" second="BUR" end_date=1470.1.1 }
}
empire={ emperor=HAB }
provinces={
    -134={ hre=yes }
    -192={ hre=yes }
    -112={ }
    -262={ }
}
active_war={ name="Polish war" attackers={ POL } defenders={ GEN } }
"""


@pytest.fixture
def campaign() -> Campaign:
    meta = {"player": "HAB", "date": "1475.6.21"}
    names = {"HAB": "Austria", "BUR": "Burgundy", "FRA": "France", "VEN": "Venice"}
    return Campaign(meta, parse(WORLD), Localisation(names))


def roles(people):
    return {p.tag: (p.roles, p.likelihood) for p in people}


def test_defenders_of_burgundy(campaign: Campaign):
    check = check_war(campaign, "BUR")
    defenders = roles(check.defenders)
    assert defenders["BUR"] == (["target"], "certain")
    assert defenders["GEL"] == (["subject (vassal)"], "certain")
    assert defenders["FRA"] == (["ally (call to arms +30: a defensive war +30)"], "likely")
    assert defenders["ENG"] == (["guarantor"], "possible")
    assert "POL" not in defenders  # expired guarantee


def test_attackers_include_subjects_and_allies(campaign: Campaign):
    attackers = roles(check_war(campaign, "BUR").attackers)
    assert attackers["HAB"] == (["attacker"], "certain")
    assert attackers["LAN"] == (["subject (vassal)"], "certain")
    assert attackers["TRI"] == (["subject (tributary state)"], "possible")
    assert attackers["CAS"] == (["ally (call to arms +0)"], "likely")


def test_ally_of_both_sides_is_neutral(campaign: Campaign):
    check = check_war(campaign, "BUR")
    assert "SAV" in roles(check.neutral)
    assert "SAV" not in roles(check.attackers)
    assert "SAV" not in roles(check.defenders)


def test_emperor_attacking_member_gets_note_not_defender(campaign: Campaign):
    check = check_war(campaign, "BUR")
    assert "HAB" not in roles(check.defenders)
    assert any("is the Emperor" in note for note in check.notes)


def test_emperor_defends_member_against_outsider(campaign: Campaign):
    check = check_war(campaign, "BUR", attacker="POL")
    assert roles(check.defenders)["HAB"] == (["Holy Roman Emperor"], "possible")
    assert any("POL" in note and "already at war" in note for note in check.notes)


def test_coalition_joins_when_a_member_is_attacked(campaign: Campaign):
    check = check_war(campaign, "VEN")
    defenders = roles(check.defenders)
    assert defenders["VEN"][1] == "certain"
    assert defenders["GEN"] == (["coalition member"], "certain")
    assert any("coalition of 2 countries" in note for note in check.notes)


def test_attacking_own_subject_is_flagged(campaign: Campaign):
    check = check_war(campaign, "LAN")
    assert "LAN" not in roles(check.attackers)
    assert any("cannot be attacked by their overlord" in note for note in check.notes)


def test_dead_countries_are_left_out(campaign: Campaign):
    check = check_war(campaign, "BUR")
    everyone = roles(check.attackers) | roles(check.defenders) | roles(check.neutral)
    assert "DED" not in everyone


def test_participant_strength(campaign: Campaign):
    burgundy = next(p for p in check_war(campaign, "BUR").defenders if p.tag == "BUR")
    assert burgundy.regiments == 2
    assert burgundy.manpower == 10.0
    assert burgundy.max_manpower == 20.0
    assert burgundy.development == 250.0
    assert burgundy.mil_tech == 6


def test_totals(campaign: Campaign):
    check = check_war(campaign, "BUR")
    expected = check.totals("defenders", worst_case=False)
    worst = check.totals("defenders", worst_case=True)
    assert (expected.regiments, expected.countries) == (6, 3)  # BUR 2, FRA 4 (2 at sea), GEL 0
    assert worst.countries == 4  # + ENG
    assert worst.manpower == pytest.approx(10 + 2 + 40 + 15)


def test_self_war_rejected(campaign: Campaign):
    with pytest.raises(ValueError):
        check_war(campaign, "HAB")


def test_unknown_country_rejected(campaign: Campaign):
    with pytest.raises(KeyError):
        check_war(campaign, "XXX")


def test_render(campaign: Campaign):
    text = render_war_check(campaign, check_war(campaign, "BUR"))
    assert text.startswith("# War check: Austria (HAB) vs Burgundy (BUR), 1475.6.21")
    assert "| Defenders | 3 | 6 | 52.0k | 6 | 67.0k |" in text
    assert "| France (FRA) | ally (call to arms +30: a defensive war +30) | likely | 4 |" in text
    assert "## Tied to both sides" in text
    assert "Likelihoods are estimates" in text


def test_coalition_written_as_list_is_accepted(campaign: Campaign):
    campaign.country("HAB")["coalition_against_us"] = ["VEN", "GEN"]
    assert "GEN" in roles(check_war(campaign, "VEN").defenders)


def test_attacking_an_ally_keeps_sides_apart(campaign: Campaign):
    check = check_war(campaign, "CAS")  # CAS and HAB are allied
    assert "HAB" not in roles(check.defenders)
    assert "CAS" not in roles(check.attackers)
    assert any("currently allied with the attacker" in note for note in check.notes)


def test_truce_with_the_target_is_reported(campaign: Campaign):
    campaign.country("HAB")["active_relations"] = {
        "BUR": {"truce": True, "last_war": "1475.6.21", "last_warscore": 41}
    }
    check = check_war(campaign, "BUR")
    assert check.truce is not None
    assert (check.truce.last_war, check.truce.warscore) == ("1475.6.21", 41)
    text = render_war_check(campaign, check)
    assert (
        "**Truce: Austria and Burgundy are under a truce since 1475.6.21 (war score 41), "
        "ends around 1484.7.28 (estimate). Declaring war now means breaking it.**"
    ) in text
    assert check_war(campaign, "VEN").truce is None


def test_participants_with_a_truce_with_the_other_side_are_noted(campaign: Campaign):
    # France defends Burgundy but is under a truce with Austria; its end is unknown.
    campaign.country("FRA")["active_relations"] = {"HAB": {"truce": True}}
    notes = check_war(campaign, "BUR").notes
    assert "France (FRA) has a truce with Austria: end unknown." in notes


def test_ally_bound_to_defend_the_target_is_flagged(campaign: Campaign):
    # SAV is allied with HAB; make it Burgundy's overlord so it must defend Burgundy.
    campaign.country("BUR")["overlord"] = "SAV"
    check = check_war(campaign, "BUR")
    assert check.allied_defenders == ["SAV"]
    assert "SAV" not in roles(check.attackers)
    assert any(
        "SAV" in note and "turns an ally into an enemy and ends the alliance" in note
        for note in check.notes
    )
    assert check_war(campaign, "VEN").allied_defenders == []


def _ae(campaign: Campaign, holder: str, value: float) -> None:
    """Give ``holder`` an aggressive expansion opinion of ``-value`` towards HAB."""
    relations = campaign.country(holder).setdefault("active_relations", {})
    relations["HAB"] = {"opinion": {"modifier": "aggressive_expansion", "current_opinion": -value}}


def test_coalition_risk_is_low_without_aggressive_expansion(campaign: Campaign):
    risk = check_war(campaign, "POL").coalition_risk
    assert risk is not None
    assert (risk.level, risk.target_ae, risk.neighbours) == ("low", 0.0, [])
    assert risk.in_coalition  # VEN and GEN are in one in this world


def test_coalition_risk_reads_the_target_and_its_neighbours(campaign: Campaign):
    campaign.country("POL")["neighbours"] = ["ENG", "BUR", "CAS"]
    _ae(campaign, "POL", 41)  # near the threshold
    _ae(campaign, "ENG", 55)  # one neighbour at it
    _ae(campaign, "CAS", 90)  # an ally of HAB: cannot join a coalition, left out
    risk = check_war(campaign, "POL").coalition_risk
    assert risk.level == "medium"
    assert risk.target_ae == 41
    assert [(g.tag, g.value) for g in risk.neighbours] == [("ENG", 55.0)]
    assert risk.at_threshold == 1
    assert risk.years_below_threshold is None


def test_coalition_risk_is_high_when_the_target_is_at_the_threshold(campaign: Campaign):
    _ae(campaign, "POL", 74)
    risk = check_war(campaign, "POL").coalition_risk
    assert risk.level == "high"
    assert risk.years_below_threshold == 13  # 24 above 50 at 2 a year


def test_coalition_risk_is_high_with_several_neighbours_at_the_threshold(campaign: Campaign):
    campaign.country("POL")["neighbours"] = ["ENG", "BUR", "VEN"]
    for tag in ("ENG", "BUR", "VEN"):
        _ae(campaign, tag, 50)
    assert check_war(campaign, "POL").coalition_risk.level == "high"


def test_coalition_risk_is_rendered(campaign: Campaign):
    campaign.country("POL")["neighbours"] = ["ENG", "BUR"]
    _ae(campaign, "POL", 74)
    _ae(campaign, "ENG", 55)
    _ae(campaign, "BUR", 40)
    text = render_war_check(campaign, check_war(campaign, "POL"))
    assert "## Coalition risk" in text
    assert (
        "**High**: the target holds 74 AE against Austria (at or above the coalition "
        "threshold of 50; about 13 years to fall below it at the base decay); 1 of its "
        "neighbours is already at 50+ (ENG 55); 1 more neighbour is at 35-50, where one war "
        "can push it over (Burgundy 40). Worldwide, 2 countries that are not your allies or "
        "subjects are at 50+ AE; a coalition against you already exists."
    ) in text


def test_an_allys_answer_to_a_call_to_arms_is_scored(campaign: Campaign):
    # Castile, called on offense: low trust, friendly towards Burgundy, in another war,
    # exhausted and in debt: it will not come.
    castile = campaign.country("CAS")
    castile["active_relations"] = {
        "HAB": {"trust_value": 30},
        "BUR": {"attitude": "attitude_friendly"},
    }
    castile["war_exhaustion"] = 2.0
    castile["estimated_monthly_income"] = 10.0
    castile["loan"] = {"amount": 50.0}
    answer = call_to_arms(campaign, "CAS", "HAB", "BUR", defensive=False)
    # As the 1.37 declare-war window weighs them (D-109): -2.5 a month of debt and -5 a
    # point of war exhaustion, on offense too.
    assert answer.factors == [
        ("friendly towards Burgundy", -60.0),
        ("trust 30", -20.0),
        ("debt (5 months of income)", -12.5),
        ("war exhaustion 2.0", -10.0),
    ]
    assert answer.score == -102.5 and answer.likelihood == "unlikely"
    member = next(p for p in check_war(campaign, "BUR").attackers if p.tag == "CAS")
    assert member.likelihood == "unlikely"
    assert member.roles == [
        "ally (call to arms -102: friendly towards Burgundy -60, trust 30 -20, debt (5 months "
        "of income) -12)"
    ]
    # On defense: +30, friendly towards the enemy -20, the debt, exhaustion.
    assert call_to_arms(campaign, "CAS", "HAB", "BUR", defensive=True).score == pytest.approx(-12.5)


def test_another_war_reputation_and_distance_weigh_the_call(campaign: Campaign, monkeypatch):
    campaign.country("CAS")["active_relations"] = {"HAB": {"trust_value": 100}}
    answer = call_to_arms(
        campaign, "CAS", "HAB", "BUR", defensive=False, reputation=9.4, distance=325.0
    )
    # The 1567 window for the Mamluks: reputation +47, a distant war -244.
    assert ("Austria's diplomatic reputation +9.4", 47.0) in answer.factors
    assert ("a distant war", pytest.approx(-244.16)) in answer.factors
    assert call_to_arms(campaign, "CAS", "HAB", "BUR", defensive=False, distance=36.0).factors == [
        ("trust 100", 50.0)
    ]  # a neighbour of the enemy: no distance
    monkeypatch.setattr(
        campaign, "wars_of", lambda tag: [{"name": "Other"}] if tag == "CAS" else []
    )
    blocked = call_to_arms(campaign, "CAS", "HAB", "BUR", defensive=False)
    assert ("fighting another war", -1000.0) in blocked.factors


def test_a_rival_of_the_enemy_and_a_good_ruler_bring_an_ally(campaign: Campaign):
    campaign.country("CAS")["active_relations"] = {
        "HAB": {"trust_value": 100},
        "BUR": {"attitude": "attitude_rivalry"},
    }
    answer = call_to_arms(campaign, "CAS", "HAB", "BUR", defensive=False)
    assert answer.score == 90.0 and answer.likelihood == "likely"
    assert answer.describe() == "+90: trust 100 +50, rivalry towards Burgundy +40"


def test_a_truce_with_the_enemy_blocks_the_call(campaign: Campaign):
    campaign.country("CAS")["active_relations"] = {
        "BUR": {"truce": True, "last_war": "1474.1.1", "last_warscore": 20}
    }
    answer = call_to_arms(campaign, "CAS", "HAB", "BUR", defensive=False)
    assert answer.factors[0] == ("a truce with Burgundy", -1000.0)
    assert answer.likelihood == "unlikely"


def test_subject_types_use_the_game_names(campaign: Campaign):
    campaign.loc = Localisation({"vassal_title": "Vasallo", "tributary_state": "Estado tributario"})
    attackers = {p.tag: p.roles for p in check_war(campaign, "BUR").attackers}
    assert attackers["LAN"] == ["subject (Vasallo)"]
    assert attackers["TRI"] == ["subject (Estado tributario)"]


def test_a_royal_marriage_low_manpower_and_the_odds(campaign: Campaign, monkeypatch):
    castile = campaign.country("CAS")
    castile["active_relations"] = {"HAB": {"trust_value": 50}}
    castile["manpower"], castile["max_manpower"] = 2.0, 20.0
    monkeypatch.setattr(
        campaign,
        "active_links",
        lambda kind: [{"first": "BUR", "second": "CAS"}] if kind == "royal_marriage" else [],
    )
    answer = call_to_arms(campaign, "CAS", "HAB", "BUR", defensive=False, odds=(10, 40))
    # The wiki's -50 a point of stability: joining breaks the marriage (D-116).
    assert answer.factors == [("a royal marriage with Burgundy broken (-1 stability)", -50.0)]
    assert answer.notes == [
        "its manpower is low (10%)",
        "the odds look poor: 10 regiments with subjects against 40",
    ]
    assert answer.describe().endswith("; its manpower is low (10%); the odds look poor: 10 "
                                      "regiments with subjects against 40")  # fmt: skip
    good = call_to_arms(campaign, "CAS", "HAB", "BUR", defensive=False, odds=(90, 40))
    assert good.notes[-1] == "the odds look good: 90 regiments against 40"
