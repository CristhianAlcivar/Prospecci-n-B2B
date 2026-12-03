"""LinkedIn por buscadores (técnica CrossLinked) y su orden frente a Apify."""
from __future__ import annotations

import pytest

from app.application.dto.external import EmployeeDirectory, EmployeeRecord
from app.application.ports.web_intel import SearchHit
from app.infrastructure.external.composite_company_enrichment import CompositeCompanyEnrichment
from app.infrastructure.external.search_linkedin import (
    SearchLinkedInPeople,
    matches_title,
    mentions_company,
    parse_profile_title,
)


@pytest.mark.parametrize(
    "title,expected",
    [
        ("Ana Paz - Gerente de TI - Banco Pichincha | LinkedIn", ("Ana Paz", "Gerente de TI", "Banco Pichincha")),
        ("José Ñuñez – Director de CX – Acme S.A. – LinkedIn", ("José Ñuñez", "Director de CX", "Acme S.A.")),
        ("Ana Paz - Banco Pichincha | LinkedIn", ("Ana Paz", "Banco Pichincha", None)),
        ("Ana Paz | LinkedIn", ("Ana Paz", None, None)),
        ("Ofertas de empleo en Acme | LinkedIn", (None, None, None)),
        ("", (None, None, None)),
    ],
)
def test_parse_profile_title(title, expected):
    assert parse_profile_title(title) == expected


def test_title_matching_by_area_and_synonyms():
    assert matches_title("Gerente de TI", "Gerente de tecnología")
    assert matches_title("Head of Customer Experience", "Gerente de experiencia del cliente")
    assert matches_title("Jefe de Operaciones", "Gerente de operaciones")
    assert not matches_title("Gerente de ventas", "Gerente de tecnología")
    assert not matches_title(None, "Gerente de tecnología")


def test_company_mention_ignores_legal_suffix_and_accents():
    assert mentions_company("Experiencia: BANCO PICHINCHA", "Banco Pichincha C.A.")
    assert not mentions_company("Banco Guayaquil", "Banco Pichincha C.A.")


class _Web:
    def __init__(self, hits):
        self.hits = hits
        self.queries = None

    def profile_hits(self, queries, *, limit=10):
        self.queries = queries
        return self.hits


def _hit(url, title, snippet=None):
    return SearchHit(url=url, title=title, snippet=snippet, query="q")


def test_find_people_keeps_only_current_staff_in_wanted_roles():
    web = _Web([
        _hit("https://ec.linkedin.com/in/ana", "Ana Paz - Gerente de TI - Banco Pichincha | LinkedIn"),
        _hit("https://ec.linkedin.com/in/ana", "Ana Paz - Gerente de TI - Banco Pichincha | LinkedIn"),  # dup
        _hit("https://pe.linkedin.com/in/luis", "Luis Rey - Gerente de TI - Banco Pichincha | LinkedIn"),  # Perú
        _hit("https://ec.linkedin.com/in/eva", "Eva Sol - Gerente de TI - Banco Guayaquil | LinkedIn"),  # otra
        _hit("https://ec.linkedin.com/in/max", "Max Paz - Gerente de Ventas - Banco Pichincha | LinkedIn"),
        _hit("https://ec.linkedin.com/in/sin", "Sin Cargo - Banco Pichincha | LinkedIn"),
        _hit("https://www.linkedin.com/in/teo", "Teo Mar - Jefe de Operaciones en Banco Pichincha | LinkedIn"),
    ])
    out = SearchLinkedInPeople(web).find_people(
        name="Banco Pichincha",
        titles=["Gerente de tecnología", "Gerente de operaciones"],
        domain="pichincha.com",
    )
    assert out.error is None and out.provider == "linkedin_web"
    assert [(e.name, e.title) for e in out.employees] == [
        ("Ana Paz", "Gerente de TI"),
        ("Teo Mar", "Jefe de Operaciones"),
    ]
    assert all(e.source == "linkedin_web" for e in out.employees)
    # Sin site:/OR: DuckDuckGo pide captcha con operadores y Bing los ignora.
    assert web.queries == [
        "Banco Pichincha Gerente de tecnología linkedin",
        "Banco Pichincha Gerente de operaciones linkedin",
    ]


def test_find_people_reports_instead_of_raising():
    class _Boom:
        def profile_hits(self, *a, **k):
            raise RuntimeError("x")

    assert SearchLinkedInPeople(_Boom()).find_people(name="Acme", titles=["CIO"]).error
    assert SearchLinkedInPeople(_Web([])).find_people(name="Acme", titles=["CIO"]).error
    assert SearchLinkedInPeople(_Web([])).find_people(name="Acme", titles=[]).error


class _Source:
    def __init__(self, directory):
        self.directory = directory
        self.kw = None

    def find_people(self, **kw):
        self.kw = kw
        return self.directory


def test_apify_is_asked_only_for_titles_the_free_search_missed():
    web = _Source(EmployeeDirectory(
        [EmployeeRecord("Ana Paz", title="Gerente de TI", source="linkedin_web")], 1, "linkedin_web"
    ))
    apify = _Source(EmployeeDirectory(
        [EmployeeRecord("Teo Mar", title="Gerente de operaciones", source="linkedin")], 1, "linkedin"
    ))
    comp = CompositeCompanyEnrichment(primary=None, fallback=None, linkedin=apify, linkedin_web=web)
    out = comp.find_people(
        domain="acme.ec", name="Acme", titles=["Gerente de tecnología", "Gerente de operaciones"]
    )
    assert [e.name for e in out.employees] == ["Ana Paz", "Teo Mar"]
    assert out.provider == "linkedin_web+linkedin"
    assert web.kw["domain"] == "acme.ec"
    assert apify.kw["titles"] == ["Gerente de operaciones"]


def test_apify_is_not_called_when_everything_is_covered():
    web = _Source(EmployeeDirectory(
        [EmployeeRecord("Ana Paz", title="CIO", source="linkedin_web")], 1, "linkedin_web"
    ))
    apify = _Source(EmployeeDirectory(provider="linkedin"))
    comp = CompositeCompanyEnrichment(primary=None, fallback=None, linkedin=apify, linkedin_web=web)
    out = comp.find_people(domain="", name="Acme", titles=["Gerente de tecnología"])
    assert [e.name for e in out.employees] == ["Ana Paz"] and apify.kw is None


def test_snippet_must_show_the_company_as_the_current_job():
    from app.infrastructure.external.search_linkedin import is_leader, works_there

    current = "Experiencia: Banco Pichincha · Educación: PUCE · Ubicación: Quito"
    past = "Gerente | Business Design ... Banco Pichincha Casa de Valores. ene 1999 - ene 2007"
    assert works_there("Ana Paz - CTO - LinkedIn", None, current, "Banco Pichincha")
    assert not works_there("Diego Tola - Gerente de Operaciones - LinkedIn", None, past, "Banco Pichincha")
    assert works_there("Ana - CTO - Acme | LinkedIn", "Acme S.A.", None, "Acme")
    assert not works_there("Ana - CTO - Otra | LinkedIn", "Otra", "Experiencia: Acme", "Acme")
    assert is_leader("CTO") and is_leader("Gerente de Operaciones / BPO")
    assert not is_leader("Emprendedor, Apasionado por la Tecnología")
    # El título recortado no decide; la elipsis del extracto separa empleos.
    assert works_there(
        "Guillermo Deprati - CTO - Gerente Tecnología, Sistemas e ...",
        "Gerente Tecnología, Sistemas e",
        "... Banco Pichincha · Educación: UBA · Ubicación: Quito",
        "Banco Pichincha",
    )
    assert not works_there(
        "Telmo Rivadeneira - Gerente de Operaciones Banco Internacional",
        None,
        "Gerente · Experiencia: Banco ... Banco Pichincha. 15 años 9 meses.",
        "Banco Pichincha",
    )


def test_role_first_titles_take_the_name_from_the_url():
    from app.infrastructure.external.search_linkedin import name_from_url

    assert name_from_url("https://ec.linkedin.com/in/ximena-lara-495a04183") == "Ximena Lara"
    assert name_from_url("https://es.linkedin.com/in/ivan-pe%C3%B1asco-maldonado-21667713") == (
        "Ivan Peñasco Maldonado"
    )
    assert name_from_url("https://ec.linkedin.com/in/franklinnaranjo") is None
    assert parse_profile_title(
        "GERENTE DE OPERACIONES en Banco Pichincha - LinkedIn",
        "https://ec.linkedin.com/in/ximena-lara-495a04183",
    ) == ("Ximena Lara", "GERENTE DE OPERACIONES en Banco Pichincha", None)
    # Sin nombre en la URL no se inventa uno; «Gerente General» no es un nombre.
    assert parse_profile_title(
        "Gerente General en Acme - LinkedIn", "https://ec.linkedin.com/in/gg"
    ) == (None, None, None)
    assert parse_profile_title("Gerente General - Acme | LinkedIn") == (None, None, None)


def test_role_first_hit_becomes_a_person():
    web = _Web([
        _hit("https://ec.linkedin.com/in/ximena-lara-495a04183",
             "GERENTE DE OPERACIONES en Banco Pichincha - LinkedIn"),
        _hit("https://ec.linkedin.com/in/vanessa-zapata-98b599344",
             "Supervisor de operaciones en Banco Pichincha - LinkedIn"),  # no es de mando
    ])
    out = SearchLinkedInPeople(web).find_people(
        name="Banco Pichincha", titles=["Gerente de operaciones"], domain="pichincha.com"
    )
    assert [(e.name, e.title) for e in out.employees] == [("Ximena Lara", "GERENTE DE OPERACIONES")]
