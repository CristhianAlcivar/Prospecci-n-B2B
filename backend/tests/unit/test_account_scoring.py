"""Unit tests for the A+/A/B/C account-scoring policy (Seteinfo's model)."""
from __future__ import annotations

from app.domain.services.account_scoring import AccountScoringPolicy


def _score(**kw):
    return AccountScoringPolicy().compute(**kw)


def test_top_account_is_a_plus():
    # Target industry + large + competitor CCaaS + high fit → A+.
    r = _score(
        industry="Seguros",
        employees=1200,
        tech_category="competitor",
        fit_score=90,
    )
    assert r.band == "A+"
    assert r.score >= 85
    assert r.breakdown["perfil_icp"] == 40
    assert r.breakdown["tamano"] == 20
    assert r.breakdown["tecnologia"] == 10


def test_offtarget_small_greenfield_is_low():
    r = _score(
        industry="Minería de carbón",
        employees=12,
        tech_category="none",
        fit_score=20,
    )
    assert r.band in ("C", "B")
    assert r.breakdown["perfil_icp"] == 12  # known but off-target
    assert r.breakdown["tamano"] == 6  # < 50 employees
    assert r.score < 50 or r.band == "C"


def test_contact_center_industry_counts_as_target():
    r = _score(
        industry=None,
        activity="ACTIVIDADES DE CENTROS DE LLAMADAS.",
        employees=300,
        tech_category="competitor",
    )
    assert r.breakdown["perfil_icp"] == 40  # CX-core via activity text


def test_competitor_scores_higher_than_genesys_user():
    comp = _score(industry="Banca", employees=500, tech_category="competitor")
    owns = _score(industry="Banca", employees=500, tech_category="target")
    # A competitor user (displacement) must outrank an existing Genesys user.
    assert comp.score > owns.score
    assert comp.breakdown["tecnologia"] == 10
    assert owns.breakdown["tecnologia"] == 3


def test_unknown_data_is_neutral_not_zero():
    r = _score(industry=None, employees=None, tech_category="unknown")
    assert r.breakdown["perfil_icp"] == 16  # unknown industry
    assert r.breakdown["tamano"] == 8  # unknown size
    assert 0 < r.score < 70


def test_explicit_signal_points_override_proxy():
    r = _score(
        industry="Retail",
        employees=200,
        tech_category="none",
        signal_points=30,  # future Fase 4: real buy signals
    )
    assert r.breakdown["senales"] == 30
