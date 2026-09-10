"""Integration tests for the weekly prioritized account digest."""
from __future__ import annotations

from datetime import timedelta

from app.domain.clock import utcnow
from app.domain.entities.target_company import KeyContact, TargetCompany


def test_digest_ranks_by_band_and_flags_new(_live_app, client):
    app, _c = _live_app
    repo = app.state.container.target_companies_repo
    ws = app.state.container.default_workspace_id

    # A+ account: target industry + big + competitor tech, discovered today.
    repo.add(
        TargetCompany(
            workspace_id=ws,
            domain="digest-aplus.com",
            name="Digest A+",
            industry="Banca",
            employee_count=1500,
            tech_category="competitor",
            fit_score=90,
            key_contacts=[KeyContact(name="Jefa CX", title="CX Director")],
        )
    )
    # Low account: off-target, tiny, discovered 30 days ago.
    repo.add(
        TargetCompany(
            workspace_id=ws,
            domain="digest-low.com",
            name="Digest Low",
            industry="Minería de carbón",
            employee_count=8,
            tech_category="none",
            fit_score=15,
            discovered_at=utcnow() - timedelta(days=30),
        )
    )

    # Explicit page size: the whole suite shares one DB, and the digest ranks
    # the oldest accounts last — with the default 25 the low account would fall
    # off the page as soon as another test seeds a few companies.
    r = client.get("/api/companies/digest", params={"limit": 100})
    assert r.status_code == 200, r.text
    body = r.json()

    names = [it["company"]["name"] for it in body["items"]]
    # A+ account must rank above the low one.
    assert names.index("Digest A+") < names.index("Digest Low")

    aplus = next(it for it in body["items"] if it["company"]["name"] == "Digest A+")
    assert aplus["company"]["account_band"] == "A+"
    assert aplus["new_this_week"] is True
    assert aplus["decision_makers"] == 1

    low = next(it for it in body["items"] if it["company"]["name"] == "Digest Low")
    assert low["new_this_week"] is False

    assert body["totals"]["total"] >= 2
    assert body["totals"]["A+"] >= 1
    assert "generated_at" in body


def test_digest_requires_auth(_live_app, anon_client):
    assert anon_client.get("/api/companies/digest").status_code == 401
