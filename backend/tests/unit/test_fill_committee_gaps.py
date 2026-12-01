"""Rellenar huecos del comité: busca solo los cargos faltantes y no duplica."""
from __future__ import annotations

import pathlib

from app.application.dto.external import EmployeeDirectory, EmployeeRecord
from app.application.use_cases.buying_committee import FillCommitteeGaps, GetBuyingCommittee
from app.domain.entities.company_person import CompanyPerson
from app.domain.entities.target_company import TargetCompany
from app.infrastructure.context.product_catalog import YamlProductCatalog

_PRODUCTS = pathlib.Path(__file__).resolve().parents[2] / "app" / "config" / "products.yaml"


class _Companies:
    def __init__(self, company):
        self.c = company

    def get(self, _id):
        return self.c


class _People:
    def __init__(self, rows):
        self.rows = rows
        self.updated = []

    def list_by_company(self, _cid):
        return list(self.rows)

    def update(self, p):
        self.updated.append(p)
        return p

    def add_people(self, _cid, people):
        self.rows.extend(people)
        return len(people)


class _Provider:
    def __init__(self, directory):
        self.directory = directory
        self.calls = []

    def find_people(self, *, domain, name, titles, limit=10, linkedin_url=None):
        self.calls.append(titles)
        return self.directory


def _setup(rows, directory):
    company = TargetCompany(workspace_id="ws", domain="acme.ec", name="Acme")
    for r in rows:
        r.company_id = company.id
    companies, people = _Companies(company), _People(rows)
    get = GetBuyingCommittee(companies, people, YamlProductCatalog(str(_PRODUCTS)).get)
    provider = _Provider(directory)
    return company, people, provider, FillCommitteeGaps(get, companies, people, provider)


def _p(name, title):
    return CompanyPerson(workspace_id="ws", company_id="", name=name, title=title, source="apollo")


def test_searches_only_missing_roles_and_adds_new_people():
    directory = EmployeeDirectory(
        employees=[
            EmployeeRecord(name="Luis Torres", title="Gerente de Tecnología", source="apollo"),
            EmployeeRecord(name="Ana Pérez", title="Gerente General", source="apollo"),  # duplicada
        ],
        provider="apollo",
    )
    company, people, provider, uc = _setup(
        [_p("Ana Pérez", "Gerente General"), _p("Carla Ruiz", "Gerente de Contact Center")], directory
    )
    out = uc.execute("ws", company.id)

    assert provider.calls == [["Gerente de tecnología", "Jefe de sistemas"]]
    assert out.added == 1 and out.merged == 1
    assert len(people.rows) == 3
    assert out.committee.gaps == []
    assert "cubierto" in out.message


def test_complete_committee_does_not_call_provider():
    company, _people, provider, uc = _setup(
        [
            _p("Ana", "Gerente General"),
            _p("Carla", "Gerente de Contact Center"),
            _p("Luis", "Gerente de Tecnología"),
        ],
        EmployeeDirectory(),
    )
    out = uc.execute("ws", company.id)
    assert provider.calls == [] and out.added == 0


def test_provider_error_is_reported_and_roster_untouched():
    company, people, _provider, uc = _setup(
        [_p("Ana", "Gerente General")],
        EmployeeDirectory(provider="none", error="La búsqueda dirigida por cargo necesita Apollo"),
    )
    out = uc.execute("ws", company.id)
    assert "Apollo" in out.message
    assert len(people.rows) == 1
