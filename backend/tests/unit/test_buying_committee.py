"""Mapa de decisores: roles por producto, huecos, primer contacto y organigrama."""
from __future__ import annotations

import pathlib

import pytest

from app.domain.entities.company_person import CompanyPerson
from app.domain.services.buying_committee import (
    ECONOMIC,
    INFLUENCER,
    OTHER,
    PROBLEM_OWNER,
    PROCUREMENT,
    TECHNICAL,
    build_committee,
    classify_area,
    seniority_rank,
)
from app.infrastructure.context.product_catalog import YamlProductCatalog

_PRODUCTS = pathlib.Path(__file__).resolve().parents[2] / "app" / "config" / "products.yaml"


@pytest.fixture(scope="module")
def catalog():
    return YamlProductCatalog(str(_PRODUCTS)).get()


def _p(name, title=None, *, source="apollo", email=None, phone=None, seniority=None, department=None):
    return CompanyPerson(
        workspace_id="ws",
        company_id="c1",
        name=name,
        title=title,
        source=source,
        email=email,
        phone=phone,
        seniority=seniority,
        department=department,
    )


def _roles(committee):
    return {m.name: m.role for m in committee.members}


@pytest.mark.parametrize(
    "title,area",
    [
        ("Gerente General", "direccion"),
        ("Gerente de Operaciones de Contact Center", "servicio"),
        ("Jefe Nacional de Cobranzas", "cobranzas"),
        ("Gerente de Marketing Digital", "marketing"),
        ("Head of IT", "tecnologia"),
        ("Jefe de Sistemas", "tecnologia"),
        ("Gerente Administrativo Financiero", "finanzas"),
        ("Asistente", "otras"),
    ],
)
def test_area_from_spanish_and_english_titles(title, area):
    assert classify_area(title) == area


@pytest.mark.parametrize(
    "title,rank",
    [
        ("GERENTE GENERAL", 5),
        ("CFO", 4),
        ("Vicepresidente de Operaciones", 4),
        ("Gerente de Cartera", 3),
        ("Subgerente General", 2),
        ("Jefa de Atención al Cliente", 2),
        ("Analista de Sistemas", 1),
    ],
)
def test_seniority_rank(title, rank):
    assert seniority_rank(title) == rank


def test_apollo_seniority_lifts_rank_when_title_is_vague():
    assert seniority_rank("Responsable", "c_suite") == 4


def test_roles_for_collections_product(catalog):
    people = [
        _p("Ana", "Gerente General", source="supercias"),
        _p("Bruno", "Gerente de Cartera", email="b@x.ec"),
        _p("Carla", "Coordinadora de Cobranzas"),
        _p("Diego", "Gerente de Tecnología"),
        _p("Elena", "Jefa de Compras"),
        _p("Fabián", "Analista de Marketing"),
    ]
    c = build_committee(people, catalog.product("agentes_ia"), excluded_titles=catalog.excluded_titles)
    assert _roles(c) == {
        "Ana": ECONOMIC,
        "Bruno": PROBLEM_OWNER,
        "Carla": INFLUENCER,
        "Diego": TECHNICAL,
        "Elena": PROCUREMENT,
        "Fabián": OTHER,
    }
    assert c.gaps == []
    assert c.first_contact_id == next(m.person_id for m in c.members if m.name == "Bruno")


def test_registry_legal_capacity_is_never_a_buyer(catalog):
    c = build_committee(
        [_p("Rosa", "Representante Legal", source="supercias")],
        catalog.product("genesys_cloud_cx"),
        excluded_titles=catalog.excluded_titles,
    )
    m = c.members[0]
    assert m.role == OTHER
    assert "registro" in m.reason
    assert {g.role for g in c.gaps} == {PROBLEM_OWNER, ECONOMIC, TECHNICAL}
    assert c.first_contact_id is None


def test_gaps_ignore_demo_people_and_suggest_titles(catalog):
    product = catalog.product("genesys_cloud_cx")
    c = build_committee(
        [_p("Demo", "Gerente de Contact Center", source="mock"), _p("Luis", "CEO")],
        product,
    )
    gap_roles = [g.role for g in c.gaps]
    assert PROBLEM_OWNER in gap_roles  # el demo no cuenta como cubierto
    assert ECONOMIC not in gap_roles
    owner_gap = next(g for g in c.gaps if g.role == PROBLEM_OWNER)
    assert set(owner_gap.search_titles) <= set(product.titles) | {
        t for uc in product.use_cases for t in uc.titles
    }
    demo = next(m for m in c.members if m.name == "Demo")
    assert demo.is_demo and demo.confidence == "baja"
    # Sin dueño real, el primer contacto es el decisor económico.
    assert c.first_contact_id == next(m.person_id for m in c.members if m.name == "Luis")


def test_first_contact_prefers_a_reachable_owner(catalog):
    c = build_committee(
        [
            _p("Sin canal", "Gerente de Experiencia del Cliente"),
            _p("Con correo", "Gerente de Contact Center", email="x@y.ec"),
        ],
        catalog.product("genesys_cloud_cx"),
    )
    assert c.first_contact_id == next(m.person_id for m in c.members if m.name == "Con correo")
    assert "correo" in c.first_contact_reason


def test_department_only_gives_medium_confidence(catalog):
    c = build_committee(
        [_p("Pat", "Responsable", seniority="director", department="master_information_technology")],
        catalog.product("smartnoc"),
    )
    m = c.members[0]
    assert m.role == TECHNICAL
    assert m.confidence == "media"


def test_org_chart_puts_top_authority_first_and_groups_by_area(catalog):
    people = [
        _p("Top", "Presidente Ejecutivo"),
        _p("Fin", "Gerente Financiero"),
        _p("Fin2", "Contador"),
        _p("Cx", "Gerente de Servicio al Cliente"),
        _p("Cx2", "Supervisora de Call Center"),
    ]
    c = build_committee(people, catalog.product("genesys_cloud_cx"))
    names = {m.person_id: m.name for m in c.members}
    assert [names[i] for i in c.org_top_ids] == ["Top"]
    areas = {a.key: [names[i] for i in a.member_ids] for a in c.org_areas}
    assert areas["finanzas"] == ["Fin", "Fin2"]  # ordenado por nivel
    assert areas["servicio"] == ["Cx", "Cx2"]
    assert "direccion" not in areas


def test_never_invents_people(catalog):
    c = build_committee([], catalog.product("agentes_ia"))
    assert c.members == [] and c.org_top_ids == [] and c.org_areas == []
    assert len(c.gaps) == 3
