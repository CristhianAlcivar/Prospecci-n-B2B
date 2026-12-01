"""ApifyLinkedInPeople: búsqueda por cargo en la página de LinkedIn de una empresa."""
from __future__ import annotations

import httpx
import pytest

from app.application.dto.external import EmployeeDirectory, EmployeeRecord
from app.infrastructure.external.apify_linkedin import ApifyLinkedInPeople, company_page
from app.infrastructure.external.composite_company_enrichment import (
    CompositeCompanyEnrichment,
)

_PAGE = "https://www.linkedin.com/company/acme-ec"


class _Resp:
    def __init__(self, status=201, payload=None):
        self.status_code = status
        self._payload = payload if payload is not None else []
        self.request = httpx.Request("POST", "https://api.apify.com")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("err", request=self.request, response=self)

    def json(self):
        return self._payload


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://www.linkedin.com/company/acme-ec/about/", "https://www.linkedin.com/company/acme-ec/"),
        ("linkedin.com/company/acme-ec", "https://www.linkedin.com/company/acme-ec/"),
        ("https://ec.linkedin.com/company/acme-ec", "https://www.linkedin.com/company/acme-ec/"),
        ("https://www.linkedin.com/in/juan-perez", None),
        ("https://notlinkedin.com/company/acme", None),
        ("", None),
        (None, None),
    ],
)
def test_company_page_accepts_only_company_pages(url, expected):
    assert company_page(url) == expected


@pytest.mark.parametrize("url", [None, "", "https://www.linkedin.com/in/juan-perez"])
def test_without_a_company_page_it_refuses_without_calling(url, monkeypatch):
    """Sin la página de empresa el actor no tiene filtro y devolvería
    desconocidos (que además se cobran)."""

    def _no_network(*a, **k):
        raise AssertionError("sin página de LinkedIn no debe llamar a Apify")

    monkeypatch.setattr(httpx, "post", _no_network)
    out = ApifyLinkedInPeople("tok").find_people(linkedin_url=url, name="Acme", titles=["CIO"])
    assert out.employees == []
    assert "LinkedIn" in out.error


def test_no_titles_no_call(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("no debe llamar"))
    out = ApifyLinkedInPeople("tok").find_people(linkedin_url=_PAGE, name="Acme", titles=["  "])
    assert out.error == "no hay cargos que buscar"


def test_search_sends_scoped_input_and_parses_people(monkeypatch):
    seen = {}

    def _post(url, *, headers, params, json, timeout):
        seen.update(url=url, headers=headers, params=params, json=json)
        return _Resp(
            201,
            [
                {
                    "id": "ACoAA1",
                    "firstName": "María",
                    "lastName": "López",
                    "headline": "Tecnología | Transformación digital",
                    "linkedinUrl": "https://www.linkedin.com/in/maria-lopez",
                    "location": {"linkedinText": "Guayaquil, Ecuador"},
                    "currentPosition": [
                        {"companyName": "Otra SA", "position": "Asesora"},
                        {"companyName": "ACME Ecuador", "position": "Gerente de Tecnología"},
                    ],
                    "photo": "https://media.licdn.com/p.jpg",
                },
                {"fullName": "Pedro Ruiz", "headline": "Director Comercial en Acme"},
                {"headline": "sin nombre: se descarta"},
            ],
        )

    monkeypatch.setattr(httpx, "post", _post)
    adapter = ApifyLinkedInPeople("tok", actor="harvestapi/linkedin-company-employees", max_profiles=5)
    out = adapter.find_people(
        linkedin_url=_PAGE + "/people/", name="Acme", titles=["Gerente de Tecnología", "CIO"], limit=10
    )

    assert seen["url"].endswith("/acts/harvestapi~linkedin-company-employees/run-sync-get-dataset-items")
    assert seen["headers"] == {"Authorization": "Bearer tok"}
    assert "tok" not in str(seen["params"])  # el token nunca va en la URL
    assert seen["json"] == {
        "companies": ["https://www.linkedin.com/company/acme-ec/"],
        "jobTitles": ["Gerente de Tecnología", "CIO"],
        "maxItems": 5,  # acotado por max_profiles, no por limit
    }
    assert out.error is None and out.provider == "linkedin"
    assert [e.name for e in out.employees] == ["María López", "Pedro Ruiz"]
    maria, pedro = out.employees
    assert maria.title == "Gerente de Tecnología"  # el puesto en ESTA empresa
    assert maria.location == "Guayaquil, Ecuador"
    assert maria.linkedin_url == "https://www.linkedin.com/in/maria-lopez"
    assert maria.source == "linkedin" and maria.email is None
    assert pedro.title == "Director Comercial en Acme"  # cae al titular


@pytest.mark.parametrize("status,needle", [(401, "token"), (402, "saldo"), (404, "actor")])
def test_http_errors_are_reported_not_raised(status, needle, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: _Resp(status, {"error": {}}))
    out = ApifyLinkedInPeople("tok").find_people(linkedin_url=_PAGE, name="Acme", titles=["CIO"])
    assert out.employees == [] and needle in out.error


def test_network_failure_is_reported(monkeypatch):
    def _boom(*a, **k):
        raise httpx.ConnectTimeout("t")

    monkeypatch.setattr(httpx, "post", _boom)
    out = ApifyLinkedInPeople("tok").find_people(linkedin_url=_PAGE, name="Acme", titles=["CIO"])
    assert out.error == "Apify: ConnectTimeout"


# --- en el compuesto ---------------------------------------------------------
class _Apollo:
    def __init__(self, directory):
        self.directory = directory

    def find_people(self, **kw):
        return self.directory


class _LinkedIn:
    def __init__(self, directory):
        self.directory = directory
        self.kw = None

    def find_people(self, **kw):
        self.kw = kw
        return self.directory


def _composite(apollo, linkedin):
    return CompositeCompanyEnrichment(primary=apollo, fallback=None, linkedin=linkedin)


def test_composite_merges_apollo_and_linkedin_and_passes_the_page():
    apollo = _Apollo(EmployeeDirectory([EmployeeRecord("Ana", source="apollo")], 1, "apollo"))
    li = _LinkedIn(EmployeeDirectory([EmployeeRecord("Luis", source="linkedin")], 1, "linkedin"))
    out = _composite(apollo, li).find_people(
        domain="acme.ec", name="Acme", titles=["CIO"], linkedin_url=_PAGE
    )
    assert [e.name for e in out.employees] == ["Ana", "Luis"]
    assert out.provider == "apollo+linkedin" and out.error is None
    assert li.kw["linkedin_url"] == _PAGE and li.kw["titles"] == ["CIO"]


def test_composite_linkedin_only_works_without_apollo_and_keeps_partial_errors():
    li = _LinkedIn(EmployeeDirectory([EmployeeRecord("Luis", source="linkedin")], 1, "linkedin"))
    out = _composite(None, li).find_people(domain="", name="Acme", titles=["CIO"], linkedin_url=_PAGE)
    assert [e.name for e in out.employees] == ["Luis"] and out.provider == "linkedin"

    apollo = _Apollo(EmployeeDirectory(provider="apollo", error="sin dominio"))
    out = _composite(apollo, li).find_people(domain="", name="Acme", titles=["CIO"], linkedin_url=_PAGE)
    assert [e.name for e in out.employees] == ["Luis"]
    assert out.error == "apollo: sin dominio"


def test_composite_reports_both_errors_when_nobody_found():
    apollo = _Apollo(EmployeeDirectory(provider="apollo", error="sin dominio"))
    li = _LinkedIn(EmployeeDirectory(provider="linkedin", error="sin página"))
    out = _composite(apollo, li).find_people(domain="", name="Acme", titles=["CIO"])
    assert out.employees == []
    assert out.error == "apollo: sin dominio | linkedin: sin página"


def test_composite_without_any_provider_explains_what_is_missing():
    out = _composite(None, None).find_people(domain="acme.ec", name="Acme", titles=["CIO"])
    assert "APIFY_API_TOKEN" in out.error and "APOLLO_API_KEY" in out.error
