"""Unit tests for the deeper Apollo company/people field extraction."""
from __future__ import annotations

import httpx
import pytest

from app.infrastructure.external.apollo_company import ApolloCompanyEnrichment

_ADAPTER = ApolloCompanyEnrichment(api_key="x")


# --- no domain, no search -------------------------------------------------
@pytest.mark.parametrize("domain", ["", "   ", None])
def test_list_employees_without_a_domain_refuses_instead_of_searching(
    domain, monkeypatch
):
    """With no domain the search body carries no usable org filter, Apollo
    drops it, and an UNSCOPED people search answers with random popular
    profiles — 88 strangers once landed on a domainless company's roster and
    the one-click then paid credits revealing their emails. The adapter must
    refuse up front, with an error (so the caller keeps the existing roster
    and the user learns what is missing) and without touching the network."""

    def _no_network(*a, **k):
        raise AssertionError("sin dominio no debe llamar a Apollo")

    monkeypatch.setattr(httpx, "post", _no_network)

    directory = _ADAPTER.list_employees(domain=domain, name="Marcimex")

    assert directory.employees == []
    assert "dominio" in (directory.error or "")


def test_enrich_organization_without_a_domain_returns_none(monkeypatch):
    monkeypatch.setattr(
        httpx, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no net"))
    )
    assert _ADAPTER.enrich_organization(domain="", name="Marcimex") is None


def test_org_profile_extracts_tech_stack_and_departments():
    org = {
        "name": "Acme",
        "primary_domain": "acme.com",
        "industry": "banking",
        "estimated_num_employees": 500,
        "current_technologies": [
            {"name": "Five9", "category": "Contact Center"},
            {"name": "Salesforce CRM", "category": "CRM"},
        ],
        "departmental_head_count": {"sales": 40, "engineering": 0, "support": 25},
        "secondary_industries": ["financial services"],
        "twitter_url": "https://twitter.com/acme",
        "facebook_url": None,
        "sic_codes": ["6021"],
        "naics_codes": ["522110"],
        "alexa_ranking": 12345,
    }
    p = ApolloCompanyEnrichment._to_profile(org, domain="acme.com", name="Acme")

    assert [t["name"] for t in p.technologies] == ["Five9", "Salesforce CRM"]
    assert p.technologies[0]["category"] == "Contact Center"
    # Zero-count departments are dropped.
    assert p.departments == {"sales": 40, "support": 25}
    assert p.secondary_industries == ["financial services"]
    assert p.social == {"twitter": "https://twitter.com/acme"}  # falsy dropped
    assert p.industry_codes["naics"] == ["522110"]
    assert p.alexa_ranking == 12345


def test_org_profile_falls_back_to_technology_names():
    org = {"name": "X", "technology_names": ["Zendesk", "HubSpot"]}
    p = ApolloCompanyEnrichment._to_profile(org, domain="x.com", name="X")
    assert [t["name"] for t in p.technologies] == ["Zendesk", "HubSpot"]
    assert p.technologies[0]["category"] is None


def test_employee_extracts_history_and_socials():
    person = {
        "name": "Ana López",
        "title": "CX Director",
        "headline": "Liderando CX en Acme",
        "functions": ["operations"],
        "twitter_url": "https://twitter.com/ana",
        "employment_history": [
            {"organization_name": "Acme", "title": "CX Director", "current": True},
            {"organization_name": "Prev Co", "title": "CX Manager", "current": False},
        ],
        "email_status": "verified",
    }
    e = ApolloCompanyEnrichment._to_employee(person)
    assert e.headline == "Liderando CX en Acme"
    assert e.functions == ["operations"]
    assert e.twitter_url == "https://twitter.com/ana"
    assert len(e.employment_history) == 2
    assert e.employment_history[0] == {
        "company": "Acme",
        "title": "CX Director",
        "start": None,
        "end": None,
        "current": True,
    }
    assert e.email_status == "verified"
