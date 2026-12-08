"""Tests für analysis.bundesrat."""

from __future__ import annotations

import pytest

from analysis.bundesrat import (
    choices_for_coalition,
    choices_from_party_stance,
    coalition_key,
    group_votes_by_coalition,
    informal_coalition_label,
    load_bundesrat_config,
    normalize_parties_for_color,
    simulate_bundesrat,
)


@pytest.fixture
def bundesrat_cfg():
    """Aktuelle 16-Länder-Konfiguration aus bundesrat.yaml."""
    return load_bundesrat_config()


def test_load_bundesrat_config_16_states_69_votes(bundesrat_cfg):
    cfg = bundesrat_cfg
    assert len(cfg.states) == 16
    assert sum(s.votes for s in cfg.states) == 69
    assert cfg.majority_simple == 35
    assert cfg.majority_two_thirds == 46
    assert {s.votes for s in cfg.states} <= {3, 4, 5, 6}
    assert cfg.bundesregierung is not None
    assert set(cfg.bundesregierung.parties) == {"de:cdu_csu", "de:spd"}


def test_default_all_yes_has_simple_majority(bundesrat_cfg):
    tally = simulate_bundesrat(bundesrat_cfg)
    assert tally.yes == 69
    assert tally.no == 0
    assert tally.abstain == 0
    assert tally.has_simple_majority
    assert tally.has_two_thirds_majority


def test_abstain_and_reject_split_votes(bundesrat_cfg):
    cfg = bundesrat_cfg
    tally = simulate_bundesrat(
        cfg,
        choices={
            "de_nw_landtag": "abstain",
            "de_by_landtag": "nein",
            "de_sl_landtag": "default",
        },
    )
    assert tally.abstain == 6
    assert tally.no == 6
    assert tally.yes == 69 - 12
    assert tally.has_simple_majority
    assert tally.has_two_thirds_majority


def test_coalition_override_key(bundesrat_cfg):
    cfg = bundesrat_cfg
    key = coalition_key(["de:spd", "de:gruene"])
    assert key == "de:gruene+de:spd"
    tally = simulate_bundesrat(
        cfg,
        choices={"de_hh_buergerschaft": key},
        coalition_labels={key: "SPD + Grüne (Umfrage)"},
    )
    hh = next(s for s in tally.states if s.parliament_id == "de_hh_buergerschaft")
    assert hh.source == "override"
    assert set(hh.parties) == {"de:spd", "de:gruene"}
    assert hh.stance == "yes"
    assert "Umfrage" in hh.government_label


def test_choices_for_coalition_all_16_states(bundesrat_cfg):
    """Jede der 16 Länder-IDs bekommt default|abstain|reject; Summe prüfbar."""
    cfg = bundesrat_cfg
    ids = {s.parliament_id for s in cfg.states}
    assert len(ids) == 16

    # Explizite CDU+CSU+SPD wie in bundesregierung.yaml-Feld
    choices = choices_for_coalition(cfg, ["de:cdu", "de:csu", "de:spd"])
    assert set(choices) == ids
    assert all(v in {"default", "abstain", "reject"} for v in choices.values())

    # Schwarz-rote Landesregierungen → Ja
    assert choices["de_he_landtag"] == "default"
    assert choices["de_be_abgeordnetenhaus"] == "default"
    # Rot-Grün (nur SPD überlappt) → Enthaltung
    assert choices["de_hh_buergerschaft"] == "abstain"
    assert choices["de_ni_landtag"] == "abstain"
    # CSU+FW → Teilüberschneidung
    assert choices["de_by_landtag"] == "abstain"
    # SPD allein → Ja (SPD ⊆ Bundeskoalition)
    assert choices["de_sl_landtag"] == "default"

    tally = simulate_bundesrat(cfg, choices=choices)
    assert tally.yes + tally.no + tally.abstain == 69
    assert tally.yes == sum(
        s.votes for s in cfg.states if choices[s.parliament_id] == "default"
    )


def test_choices_for_coalition_union_alias(bundesrat_cfg):
    cfg = bundesrat_cfg
    via_union = choices_for_coalition(cfg, ["de:cdu_csu", "de:spd"])
    via_split = choices_for_coalition(cfg, ["de:cdu", "de:csu", "de:spd"])
    assert via_union == via_split


def test_choices_from_party_stance_empty_all_abstain(bundesrat_cfg):
    choices = choices_from_party_stance(bundesrat_cfg, {})
    assert len(choices) == 16
    assert all(v == "abstain" for v in choices.values())


def test_choices_from_party_stance_all_gov_yes_default(bundesrat_cfg):
    """Saarland: nur SPD — bei SPD=yes → default."""
    choices = choices_from_party_stance(bundesrat_cfg, {"de:spd": "yes"})
    assert choices["de_sl_landtag"] == "default"
    # Hamburg SPD+Grüne: nur SPD gesetzt → Enthaltung
    assert choices["de_hh_buergerschaft"] == "abstain"


def test_choices_from_party_stance_mixed_abstain(bundesrat_cfg):
    """Hessen CDU+SPD mit gemischtem Stance → abstain."""
    choices = choices_from_party_stance(
        bundesrat_cfg,
        {"de:cdu": "yes", "de:spd": "no"},
    )
    assert choices["de_he_landtag"] == "abstain"


def test_choices_from_party_stance_all_gov_no_reject(bundesrat_cfg):
    choices = choices_from_party_stance(bundesrat_cfg, {"de:spd": "no"})
    assert choices["de_sl_landtag"] == "reject"


def test_group_votes_by_coalition_current_16_states(bundesrat_cfg):
    """Kräfteverhältnis: Summe 69, informelle Namen, Union-Normalisierung."""
    cfg = bundesrat_cfg
    groups = group_votes_by_coalition(cfg)
    assert sum(g.votes for g in groups) == 69
    by_label = {g.label: g for g in groups}

    assert by_label["Schwarz-Rot"].votes == 21  # BE+BB+HE+RP+SN
    assert by_label["Schwarz-Grün"].votes == 16  # BW+NW+SH
    assert by_label["Rot-Grün"].votes == 9  # HH+NI
    assert by_label["Rot-Rot-Grün"].votes == 6  # HB+MV
    assert "Rot-Rot" not in by_label
    assert by_label["Alleinregierung (SPD)"].votes == 3  # SL
    assert by_label["Alleinregierung (AfD)"].votes == 4  # ST — Minderheitsregierung Siegmund
    assert "Deutschland-Koalition" not in by_label
    assert by_label["CSU + Freie Wähler"].votes == 6  # BY
    assert by_label["CDU + Thüringen.Gerecht + SPD"].votes == 4  # TH — kein etablierter Name

    # Bundesregierung Schwarz-Rot → Slice markiert
    assert by_label["Schwarz-Rot"].matches_federal is True
    assert sum(1 for g in groups if g.matches_federal) == 1

    # Grün-Schwarz und Schwarz-Grün landen im selben Key
    assert normalize_parties_for_color(["de:gruene", "de:cdu"]) == normalize_parties_for_color(
        ["de:cdu", "de:gruene"]
    )
    assert informal_coalition_label(["de:csu", "de:spd"]) == "Schwarz-Rot"


def test_check_government_config_age_current_vs_old(bundesrat_cfg):
    from datetime import date, timedelta

    from analysis.bundesrat import check_government_config_age

    as_of = date(2026, 9, 14)
    # Config-Stand liegt nicht vor as_of bzw. ist jünger als 60 Tage
    assert check_government_config_age(bundesrat_cfg, max_age_days=60, as_of=as_of) == []

    old = bundesrat_cfg.model_copy(
        update={
            "stand": "2026-01-01",
            "bundesregierung": bundesrat_cfg.bundesregierung.model_copy(
                update={"stand": "2025-12-01"}
            )
            if bundesrat_cfg.bundesregierung
            else None,
        }
    )
    warnings = check_government_config_age(old, max_age_days=60, as_of=as_of)
    assert len(warnings) == 2
    assert any("Bundesrat-Länderstand" in w for w in warnings)
    assert any("Bundesregierung" in w for w in warnings)
    # Frische Schwelle: selbst aktueller Stand wäre alt bei max_age_days=0
    assert check_government_config_age(
        bundesrat_cfg,
        max_age_days=0,
        as_of=as_of + timedelta(days=1),
    )
