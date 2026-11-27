"""Unit tests for the SRI lookup: a RUC found on the web is only believed when
the tax registry names the company that was asked for."""
from __future__ import annotations

from app.infrastructure.external.sri_registry import SriRegistry

_SRI = {
    "1790010937001": "BANCO PICHINCHA CA",
    "0990004196001": "CORPORACION EL ROSADO S.A.",
    "0190115798001": "COOPERATIVA DE AHORRO Y CRÉDITO JUVENTUD ECUATORIANA PROGRESISTA LTDA.",
}


class _Search:
    def __init__(self, text: str) -> None:
        self._text = text

    def results(self, query, *, limit=5):
        return [{"url": "https://x.ec", "title": "resultado", "snippet": self._text}]


def _registry(search=None) -> SriRegistry:
    reg = SriRegistry(search)

    def _get(path, params):
        ruc = params.get("ruc") or params.get("numeroRuc")
        if ruc not in _SRI:
            return []
        if path.startswith("Establecimiento"):
            return [{"matriz": "SI", "direccionCompleta": "PICHINCHA / QUITO / IÑAQUITO / AV. AMAZONAS"}]
        return [
            {
                "razonSocial": _SRI[ruc],
                "estadoContribuyenteRuc": "ACTIVO",
                "actividadEconomicaPrincipal": "BANCA COMERCIAL",
                "representantesLegales": [{"nombre": "RUIZ ANA"}],
            }
        ]

    reg._get = _get
    return reg


def test_finds_a_company_by_ruc_without_any_search():
    company = _registry().find("1790010937001")

    assert company.name == "BANCO PICHINCHA CA"
    assert (company.province, company.city) == ("PICHINCHA", "QUITO")
    assert company.legal_status == "ACTIVA"
    assert company.legal_rep_name == "RUIZ ANA"


def test_resolves_a_name_through_a_ruc_the_registry_confirms():
    search = _Search("El Rosado 0990004196001 · Banco Pichincha C.A. RUC 1790010937001")

    assert _registry(search).find("Banco Pichincha").ruc == "1790010937001"


def test_rejects_rucs_registered_to_somebody_else():
    search = _Search("Banco Bolivariano compite con Banco Pichincha (RUC 1790010937001)")

    assert _registry(search).find("Banco Bolivariano") is None


def test_a_name_without_a_search_api_is_a_miss_not_a_guess():
    assert _registry().find("Banco Pichincha") is None


def test_accepts_the_acronym_a_company_is_known_by():
    search = _Search("Cooperativa JEP RUC 0190115798001")

    assert _registry(search).find("Cooperativa JEP").ruc == "0190115798001"
