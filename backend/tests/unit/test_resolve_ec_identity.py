"""Unit tests for the Ecuador commercial-identity resolver.

The registry only has the legal razón social; resolving the wrong domain makes
Apollo return another company's employees. The resolver must:
  * mark an EC-confirmed, confident match as ``verified``;
  * NOT verify a foreign namesake / low-confidence match (so the caller asks
    the user instead of pulling the wrong roster).
"""
from __future__ import annotations

import json

from app.application.use_cases.resolve_ec_identity import EcIdentityResolver


class _FinderStub:
    def __init__(self, candidates: list[str]) -> None:
        self._candidates = candidates

    def find_candidates(self, name, ruc="", province="", limit=6):
        return list(self._candidates)


class _LLMStub:
    def __init__(self, payload: dict | None) -> None:
        self._payload = payload

    @property
    def name(self) -> str:
        return "stub"

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        if self._payload is None:
            return "no soy json"
        return json.dumps(self._payload)


def test_verified_when_ec_and_confident():
    resolver = EcIdentityResolver(
        _LLMStub(
            {
                "nombre_comercial": "Banco Pichincha",
                "dominio": "pichincha.com",
                "es_empresa_ecuatoriana": True,
                "confianza_pct": 90,
                "motivo": "dominio oficial .com de la marca",
            }
        ),
        _FinderStub(["pichincha.com", "otra.com"]),
    )
    out = resolver.resolve(name="BANCO PICHINCHA C.A.", ruc="1790010937001")
    assert out.verified is True
    assert out.domain == "pichincha.com"
    assert out.commercial_name == "Banco Pichincha"


def test_not_verified_for_foreign_namesake():
    resolver = EcIdentityResolver(
        _LLMStub(
            {
                "nombre_comercial": "TransUnion",
                "dominio": "transunion.com",
                "es_empresa_ecuatoriana": False,
                "confianza_pct": 80,
                "motivo": "parece la empresa estadounidense homónima",
            }
        ),
        _FinderStub(["transunion.com"]),
    )
    out = resolver.resolve(name="TRANSFERUNION S.A.", province="Pichincha")
    assert out.verified is False  # is_ec=False blocks verification
    assert out.domain == "transunion.com"  # still returned as a hint


def test_foreign_generic_com_blocked_even_if_llm_says_ec():
    # El caso peligroso (bug TRANSFERUNION): el LLM se EQUIVOCA y marca
    # es_empresa_ecuatoriana=true sobre un .com extranjero, con confianza media,
    # y la web no corroboró (candidatos vacíos, como en producción). Sin señal de
    # país independiente, NO debe verificarse -> se pide confirmar el sitio.
    resolver = EcIdentityResolver(
        _LLMStub(
            {
                "nombre_comercial": "TransferUnion",
                "dominio": "transferunion.com",
                "es_empresa_ecuatoriana": True,  # el LLM se equivoca
                "confianza_pct": 80,  # >= min pero < strong
                "motivo": "creo que es la empresa",
            }
        ),
        _FinderStub([]),  # la búsqueda web no devolvió nada
    )
    out = resolver.resolve(name="TRANSFERUNION S.A.", province="Pichincha")
    assert out.verified is False
    assert out.ec_corroborated is False


def test_ec_tld_verified_without_web_candidates():
    # Banco Pichincha / Supermaxi reales: .com.ec con la búsqueda web caída
    # (candidatos vacíos). El TLD .ec es la señal de país que basta para verificar.
    resolver = EcIdentityResolver(
        _LLMStub(
            {
                "nombre_comercial": "Banco Pichincha",
                "dominio": "bancopichincha.com.ec",
                "es_empresa_ecuatoriana": True,
                "confianza_pct": 70,
                "motivo": "sitio oficial .com.ec",
            }
        ),
        _FinderStub([]),
    )
    out = resolver.resolve(name="BANCO PICHINCHA C.A.")
    assert out.verified is True
    assert out.ec_corroborated is True


def test_generic_com_corroborated_by_candidates_is_verified():
    # Un .com genérico SÍ se acepta si la búsqueda web lo corroboró (en candidatos).
    resolver = EcIdentityResolver(
        _LLMStub(
            {
                "nombre_comercial": "Marca",
                "dominio": "marca.com",
                "es_empresa_ecuatoriana": True,
                "confianza_pct": 70,
                "motivo": "coincide con la marca",
            }
        ),
        _FinderStub(["marca.com", "otro.com"]),
    )
    out = resolver.resolve(name="MARCA CIA LTDA")
    assert out.verified is True
    assert out.ec_corroborated is True


def test_generic_com_high_confidence_escape():
    # Marca ecuatoriana legítima en .com (sin .ec, sin candidatos): solo se
    # acepta si el LLM está casi seguro (>= strong).
    resolver = EcIdentityResolver(
        _LLMStub(
            {
                "nombre_comercial": "MarcaEC",
                "dominio": "marcaec.com",
                "es_empresa_ecuatoriana": True,
                "confianza_pct": 95,
                "motivo": "marca ecuatoriana conocida en .com",
            }
        ),
        _FinderStub([]),
    )
    out = resolver.resolve(name="MARCAEC S.A.")
    assert out.verified is True


def test_not_verified_when_low_confidence():
    resolver = EcIdentityResolver(
        _LLMStub(
            {
                "nombre_comercial": "Acme",
                "dominio": "acme.ec",
                "es_empresa_ecuatoriana": True,
                "confianza_pct": 30,
                "motivo": "no estoy seguro",
            }
        ),
        _FinderStub(["acme.ec"]),
        min_confidence=60,
    )
    out = resolver.resolve(name="ACME CIA LTDA")
    assert out.verified is False


def test_offline_llm_falls_back_to_first_candidate_unverified():
    resolver = EcIdentityResolver(_LLMStub(None), _FinderStub(["primera.ec", "segunda.com"]))
    out = resolver.resolve(name="ALGUNA EMPRESA S.A.")
    assert out.verified is False
    assert out.domain == "primera.ec"
