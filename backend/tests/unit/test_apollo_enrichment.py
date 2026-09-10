"""Unit tests for the Apollo People-Match enrichment adapter.

No real key/network: ``httpx.post`` is monkeypatched so we verify the request
we build and how we map Apollo's response onto our EnrichmentResult.
"""
from __future__ import annotations

import httpx

from app.infrastructure.external.apollo_enrichment import ApolloEnrichmentProvider

_URL = "https://api.apollo.io/api/v1/people/match"


def _resp(payload: dict) -> httpx.Response:
    # A request must be attached for Response.raise_for_status() to work.
    return httpx.Response(200, json=payload, request=httpx.Request("POST", _URL))


_PERSON = {
    "id": "p1",
    "email": "jane@acme.com",
    "seniority": "director",
    "country": "Spain",
    "phone_numbers": [{"sanitized_number": "+34123"}],
    "organization": {
        "name": "Acme",
        "primary_domain": "acme.com",
        "estimated_num_employees": 500,
        "industry": "software",
    },
}


def test_maps_person_and_builds_request(monkeypatch):
    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.update(url=url, headers=headers, json=json)
        return _resp({"person": _PERSON})

    monkeypatch.setattr(httpx, "post", fake_post)

    res = ApolloEnrichmentProvider("sk-test", "https://api.apollo.io/api/v1").enrich(
        full_name="Jane Doe",
        linkedin_url="https://www.linkedin.com/in/jane",
        company="Acme",
    )

    # mapping
    assert res.email == "jane@acme.com"
    assert res.phone == "+34123"
    assert res.company == "Acme"
    assert res.company_domain == "acme.com"
    assert res.company_size == "500"
    assert res.industry == "software"
    assert res.seniority == "director"
    assert res.country == "Spain"
    assert res.source == "apollo"
    assert res.confidence == 0.8  # higher because an email was revealed

    # request shape
    assert captured["url"].endswith("/people/match")
    assert captured["headers"]["X-Api-Key"] == "sk-test"
    assert captured["json"]["name"] == "Jane Doe"
    assert captured["json"]["organization_name"] == "Acme"
    assert captured["json"]["linkedin_url"] == "https://www.linkedin.com/in/jane"
    assert captured["json"]["reveal_personal_emails"] is True


def test_no_email_lowers_confidence(monkeypatch):
    person = {**_PERSON, "email": None}
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _resp({"person": person}))
    res = ApolloEnrichmentProvider("sk-test").enrich(full_name="Jane Doe", company="Acme")
    assert res.email is None
    assert res.confidence == 0.4


def test_network_error_returns_empty_result(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(httpx, "post", boom)
    res = ApolloEnrichmentProvider("sk-test").enrich(full_name="Jane Doe", company="Acme")
    assert res.source == "apollo"
    assert res.confidence == 0.0
    assert res.email is None
    assert res.company == "Acme"  # falls back to the input company


def test_empty_person_payload(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _resp({"person": None}))
    res = ApolloEnrichmentProvider("sk-test").enrich(full_name="Ghost")
    assert res.email is None
    assert res.confidence == 0.0
