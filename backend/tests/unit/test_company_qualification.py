"""Unit tests for the company qualification policy.

User rule: competitor tech = top (displacement); none = mid; Genesys
(target) = low (expansion). Decision-maker contacts add points.
"""
from __future__ import annotations

from app.domain.services.company_qualification import (
    CompanyQualificationPolicy,
    is_decision_maker,
)

policy = CompanyQualificationPolicy()


def test_competitor_with_decision_makers_is_qualified():
    r = policy.compute(tech_category="competitor", contact_count=2, decision_maker_count=2)
    # 55 + min(2*4,16)=8 + min(2*6,18)=12 = 75
    assert r.score == 75
    assert r.status == "qualified"
    assert r.breakdown["tecnologia"] == 55


def test_genesys_is_low_priority():
    r = policy.compute(tech_category="target", contact_count=1, decision_maker_count=1)
    # 15 + 4 + 6 = 25 -> below review threshold
    assert r.score == 25
    assert r.status == "disqualified"


def test_greenfield_is_review():
    r = policy.compute(tech_category="none", contact_count=2, decision_maker_count=1)
    # 30 + 8 + 6 = 44 -> review
    assert r.score == 44
    assert r.status == "review"


def test_competitor_beats_greenfield_beats_genesys():
    comp = policy.compute(tech_category="competitor", contact_count=0, decision_maker_count=0).score
    none = policy.compute(tech_category="none", contact_count=0, decision_maker_count=0).score
    target = policy.compute(tech_category="target", contact_count=0, decision_maker_count=0).score
    assert comp > none > target


def test_points_are_capped_at_100():
    r = policy.compute(tech_category="competitor", contact_count=50, decision_maker_count=50)
    assert r.score <= 100


def test_is_decision_maker():
    assert is_decision_maker("VP Customer Experience")
    assert is_decision_maker("Contact Center Manager")
    assert is_decision_maker(None, "director")
    assert not is_decision_maker("Software Engineer")
