"""Unit tests for keeping web evidence in the company's own country."""
from __future__ import annotations

from app.application.ports.web_intel import PageContent, SearchHit, WebIntel
from app.application.web_scope import (
    home_country,
    host_country,
    is_foreign,
    scope_to_country,
)
from app.domain.entities.target_company import TargetCompany


def test_host_country_reads_cctlds_and_country_subdomains():
    assert host_country("https://www.mipleo.com.pe/oferta/123") == "pe"
    assert host_country("https://www.bancopichincha.es/atencion") == "es"
    assert host_country("https://www.expreso.ec/actualidad") == "ec"
    assert host_country("https://empresa.com.co/x") == "co"
    assert host_country("https://pe.linkedin.com/in/victor-montero") == "pe"
    assert host_country("https://ec.computrabajo.com/banco-pichincha") == "ec"


def test_generic_and_vanity_hosts_name_no_country():
    for url in (
        "https://www.businessinsider.com/x",
        "https://startup.co/about",  # bare .co is sold as a .com alternative
        "https://www.linkedin.com/in/ana-ruiz",
        "https://es.wikipedia.org/wiki/Banco",  # a language, not a country
        "https://app.io",
        "",
    ):
        assert host_country(url) is None, url


def test_home_country_defaults_to_the_product_market():
    assert home_country(TargetCompany(workspace_id="w", domain="pichincha.com", name="B")) == "ec"
    assert home_country(TargetCompany(workspace_id="w", domain="acme.com.pe", name="A")) == "pe"
    assert home_country(None) == "ec"


def test_a_peruvian_company_keeps_peruvian_evidence():
    assert not is_foreign("https://diario.com.pe/acme", "pe")
    assert is_foreign("https://diario.ec/acme", "pe")


def test_scope_drops_only_foreign_web_evidence():
    intel = WebIntel(
        pages=[
            PageContent(url="https://pichincha.com", text="home", source="site"),
            PageContent(url="https://bancopichincha.es/x", text="es", source="web"),
            PageContent(url="https://expreso.ec/disculpas", text="ec", source="web"),
        ],
        hits=[
            SearchHit(url="https://www.mipleo.com.pe/oferta"),
            SearchHit(url="https://finformas.com/banco-pichincha"),
        ],
        queries_run=["q"],
    )
    scoped = scope_to_country(intel, "ec")
    assert [p.url for p in scoped.pages] == ["https://pichincha.com", "https://expreso.ec/disculpas"]
    assert [h.url for h in scoped.hits] == ["https://finformas.com/banco-pichincha"]
    assert scoped.queries_run == ["q"]


def test_scope_returns_the_same_dossier_when_nothing_is_foreign():
    intel = WebIntel(hits=[SearchHit(url="https://expreso.ec/a")])
    assert scope_to_country(intel, "ec") is intel
    assert scope_to_country(None, "ec") is None
