"""Clientes actuales: never returned as prospects, always told to the agents."""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine

from app.application.client_exclusion import ClientExclusion, ExcludingProspectSearch
from app.application.dto.context import CommercialContext, ExistingClient
from app.application.dto.external import ProspectFilters, ProspectHit, ProspectSearchResult
from app.application.ports.prospect_search import ProspectSearchPort
from app.domain.entities.ec_company import EcCompany
from app.domain.repositories.ec_company_repository import EcCompanyFilter
from app.infrastructure.context.yaml_context import YamlCommercialContext
from app.infrastructure.database import models  # noqa: F401  (registers tables)
from app.infrastructure.database.base import Base
from app.infrastructure.database.session import create_session_factory
from app.infrastructure.repositories.ec_company_repo import SqlEcCompanyRepository

CLIENTS = [
    ExistingClient(name="Banco Pichincha"),
    ExistingClient(name="", ruc="1790016919001"),
    ExistingClient(name="Corporación Favorita", domain="https://www.corporacionfavorita.com/"),
]


def test_name_match_ignores_case_accents_and_legal_suffixes():
    ex = ClientExclusion.from_clients(CLIENTS)
    assert ex.matches("BANCO PICHINCHA C.A.")
    assert ex.matches("CORPORACION FAVORITA C.A.")
    assert ex.matches("Banco de Pichincha S.A.")  # same order, word in between
    assert not ex.matches("BANCO DEL PACIFICO S.A.")
    assert not ex.matches("PICHINCHA BANCO")  # order matters
    assert ex.matches("Otra", ruc="1790016919001")
    assert ex.matches(None, domain="corporacionfavorita.com")
    assert ex.matches(None, domain="www.corporacionfavorita.com")


def test_generic_or_short_names_are_not_used():
    ex = ClientExclusion.from_clients([ExistingClient(name="S.A."), ExistingClient(name="ABC")])
    assert ex.is_empty


def test_yaml_loader_and_prompt_block(tmp_path):
    path = tmp_path / "ctx.yaml"
    path.write_text(
        "icp: x\nclientes_actuales:\n  - Banco Pichincha\n"
        "  - nombre: Corporación Favorita\n    ruc: '1790016919001'\n"
        "    dominio: corporacionfavorita.com\n",
        encoding="utf-8",
    )
    ctx = YamlCommercialContext(str(path)).get()
    assert ctx.existing_clients == [
        ExistingClient(name="Banco Pichincha"),
        ExistingClient(
            name="Corporación Favorita", ruc="1790016919001", domain="corporacionfavorita.com"
        ),
    ]
    block = ctx.as_prompt_block()
    assert "Clientes actuales" in block and "Banco Pichincha" in block
    assert "NO los propongas" in block


def test_empty_context_has_no_client_line():
    assert "Clientes actuales" not in CommercialContext(icp="x").as_prompt_block()


@pytest.fixture()
def repo() -> SqlEcCompanyRepository:
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    r = SqlEcCompanyRepository(create_session_factory(engine))
    r.add_many(
        [
            EcCompany(ruc="1790010937001", name="BANCO PICHINCHA C.A.", revenue=10.0),
            EcCompany(ruc="1790016919001", name="CORPORACION FAVORITA C.A.", revenue=9.0),
            EcCompany(ruc="0990005737001", name="BANCO DEL PACIFICO S.A.", revenue=8.0),
            EcCompany(ruc="1791111111001", name="CORPORACIÓN EL ROSADO", revenue=7.0),
        ]
    )
    return r


def test_registry_filter_drops_clients_in_sql(repo):
    ex = ClientExclusion.from_clients(CLIENTS)
    flt = ex.apply(EcCompanyFilter())
    names = [c.name for c in repo.list(flt)]
    assert names == ["BANCO DEL PACIFICO S.A.", "CORPORACIÓN EL ROSADO"]
    assert repo.count(flt) == 2
    assert repo.insight(flt).total == 2


def test_accented_registry_name_is_excluded(repo):
    ex = ClientExclusion.from_clients([ExistingClient(name="Corporacion El Rosado")])
    names = [c.name for c in repo.list(ex.apply(EcCompanyFilter()))]
    assert "CORPORACIÓN EL ROSADO" not in names
    assert len(names) == 3


class _Source(ProspectSearchPort):
    def search(self, filters: ProspectFilters) -> ProspectSearchResult:
        return ProspectSearchResult(
            hits=[
                ProspectHit(name="Ana", company="Banco Pichincha"),
                ProspectHit(name="Luis", company="Supermaxi", company_domain="corporacionfavorita.com"),
                ProspectHit(name="Eva", company="Banco Guayaquil"),
            ],
            total=3,
            provider="apollo",
        )


def test_external_hits_of_clients_are_dropped():
    search = ExcludingProspectSearch(_Source(), lambda: ClientExclusion.from_clients(CLIENTS))
    res = search.search(ProspectFilters(keywords="banca"))
    assert [h.company for h in res.hits] == ["Banco Guayaquil"]
    assert res.total == 1
