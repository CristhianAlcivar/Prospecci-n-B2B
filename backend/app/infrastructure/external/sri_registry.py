"""Company lookup in the SRI (Ecuador's tax authority) public RUC registry.

Covers what the SuperCías catalogue cannot: banks, co-ops, insurers, public
bodies. The SRI answers by RUC only, so a name is resolved in two steps — a web
search proposes RUCs, the SRI confirms one. Nothing is taken from the search on
trust: a RUC is kept only when the SRI knows it AND the name it is registered
under matches what was asked.
"""
from __future__ import annotations

import logging
import re
import threading
import unicodedata

import httpx

from ...application import progress
from ...application.ports.tax_registry import TaxRegistryPort
from ...domain.entities.ec_company import EcCompany

logger = logging.getLogger("prospeccion.sri")

_BASE = "https://srienlinea.sri.gob.ec/sri-catastro-sujeto-servicio-internet/rest"
# Company RUCs: 13 digits ending in the establishment code 001.
_RUC_RE = re.compile(r"(?<!\d)\d{10}001(?!\d)")
_MAX_CANDIDATES = 4
# Words that say nothing about WHICH company it is.
_NOISE = frozenset(
    {"sa", "ca", "cia", "ltda", "cl", "sas", "the", "del", "los", "las", "ecuador", "compania"}
)
# The SRI says ACTIVO/SUSPENDIDO; the catalogue speaks SuperCías' feminine.
_STATUS = {"ACTIVO": "ACTIVA", "SUSPENDIDO": "INACTIVA", "PASIVO": "INACTIVA"}


def _word_list(text: str | None) -> list[str]:
    decomposed = unicodedata.normalize("NFKD", text or "")
    plain = "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
    return [w for w in re.sub(r"[^\w\s]", "", plain).split() if len(w) > 1 and w not in _NOISE]


def _words(text: str | None) -> set[str]:
    return set(_word_list(text))


def _names(wanted: set[str], *registered: str | None) -> bool:
    """Every asked word is in a registered name, spelled out or as the
    acronym people actually use ("JEP" = Juventud Ecuatoriana Progresista)."""
    known: set[str] = set()
    initials: list[str] = []
    for name in registered:
        words = _word_list(name)
        known |= set(words)
        initials.append("".join(w[0] for w in words if len(w) > 2))
    return all(
        w in known or (2 < len(w) <= 6 and any(w in run for run in initials)) for w in wanted
    )


class SriRegistry(TaxRegistryPort):
    def __init__(self, search_api=None, *, timeout: float = 15.0) -> None:
        # Optional ``results(query, limit=)`` search API (Serper / OpenAI).
        # Without it only RUC lookups work: the SRI has no search by name.
        self._search = search_api
        self._timeout = timeout
        # Callers fan out over a thread pool; one lookup at a time keeps us
        # polite with a government endpoint.
        self._lock = threading.Lock()

    def find(self, query: str) -> EcCompany | None:
        query = (query or "").strip()
        if not query:
            return None
        with self._lock:
            try:
                direct = _RUC_RE.fullmatch(query)
                if direct:
                    return self._by_ruc(query)
                return self._by_name(query)
            except Exception as exc:  # network/shape: a miss, never a crash
                logger.warning("SRI lookup failed for %r: %s", query, exc)
                return None

    def _by_name(self, name: str) -> EcCompany | None:
        wanted = _words(name)
        if not wanted or self._search is None:
            return None
        tried: set[str] = set()
        # Two phrasings: one page of results does not always print the RUC.
        for query in (f'"{name}" RUC Ecuador', f"número de RUC de {name} Ecuador SRI"):
            progress.step("Busca el RUC en la web", agent="sri", detail=[f"Búsqueda web: {query}"])
            rows = self._search.results(query, limit=8)
            text = " ".join(f"{r.get('title') or ''} {r.get('snippet') or ''}" for r in rows or [])
            fresh = [r for r in dict.fromkeys(_RUC_RE.findall(text)) if r not in tried]
            for ruc in fresh[:_MAX_CANDIDATES]:
                tried.add(ruc)
                progress.step(
                    f"Verifica el RUC {ruc} en el registro del SRI",
                    agent="sri",
                    detail=["SRI en línea: catastro de contribuyentes y establecimientos"],
                )
                company = self._by_ruc(ruc, wanted=wanted)
                if company is not None:
                    return company
        return None

    def _by_ruc(self, ruc: str, *, wanted: set[str] | None = None) -> EcCompany | None:
        rows = self._get("ConsolidadoContribuyente/obtenerPorNumerosRuc", {"ruc": ruc})
        row = rows[0] if isinstance(rows, list) and rows else None
        if not isinstance(row, dict) or not row.get("razonSocial"):
            return None
        places = self._get("Establecimiento/consultarPorNumeroRuc", {"numeroRuc": ruc})
        places = [p for p in places or [] if isinstance(p, dict)] if isinstance(places, list) else []
        head = next((p for p in places if p.get("matriz") == "SI"), places[0] if places else {})
        if wanted is not None:
            # A RUC printed next to the name on some page is not proof: the
            # registered name (or its trade name) must contain what was asked.
            if not _names(wanted, row["razonSocial"], head.get("nombreFantasiaComercial")):
                logger.info("SRI: %s is %r, not %r", ruc, row["razonSocial"], wanted)
                return None
        # "PICHINCHA / QUITO / IÑAQUITO / AV. AMAZONAS N45-60 Y ..."
        parts = [p.strip() for p in str(head.get("direccionCompleta") or "").split(" / ")]
        parts += [""] * (4 - len(parts))
        reps = [r for r in row.get("representantesLegales") or [] if isinstance(r, dict)]
        status = str(row.get("estadoContribuyenteRuc") or "").strip().upper()
        return EcCompany(
            ruc=ruc,
            name=str(row["razonSocial"]).strip(),
            activity=(str(row.get("actividadEconomicaPrincipal") or "").strip() or None),
            legal_status=_STATUS.get(status, status or None),
            legal_rep_name=(str(reps[0].get("nombre") or "").strip() or None) if reps else None,
            legal_rep_title="REPRESENTANTE LEGAL" if reps else None,
            province=parts[0] or None,
            city=parts[1] or None,
            canton=parts[1] or None,
            address=" / ".join(p for p in parts[2:] if p) or None,
        )

    def _get(self, path: str, params: dict):
        resp = httpx.get(f"{_BASE}/{path}", params=params, timeout=self._timeout)
        resp.raise_for_status()
        return resp.json() if resp.text.strip() else None
