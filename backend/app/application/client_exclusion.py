"""Clientes actuales: companies we already work with never come back as prospects.

The list lives in ``commercial_context.yaml`` (``clientes_actuales``) and is
applied in two complementary ways:

- **Told to the agents**: ``CommercialContext.as_prompt_block`` lists them, so
  every LLM agent that receives the commercial context knows not to propose
  them.
- **Enforced in code** (this module): a prompt is a request, not a guarantee.
  The registry searches drop them in SQL (so counts and pagination stay
  right) and the external sources (Apollo / web) drop their hits before
  anyone sees them.

Matching: RUC and domain are exact; a name matches when all of its words
appear, in order, in the company name — accents, case, punctuation and legal
suffixes (S.A., Cía. Ltda., …) ignored. "Banco Pichincha" therefore matches
"BANCO PICHINCHA C.A." but not "BANCO DEL PACIFICO".
"""
from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

from ..domain.repositories.ec_company_repository import EcCompanyFilter
from .dto.context import CommercialContext, ExistingClient
from .dto.external import ProspectFilters, ProspectSearchResult
from .ports.context import CommercialContextPort
from .ports.prospect_search import ProspectSearchPort

logger = logging.getLogger("prospeccion.clients")

# Legal-form words that say nothing about WHICH company it is.
_LEGAL_WORDS = {
    "sa", "s", "a", "ca", "c", "cia", "ltda", "cl", "sas", "saa", "sac", "srl",
    "eirl", "ep", "bic", "corp", "inc", "llc",
}
# A shorter name would match half the registry ("ABC" inside every name).
_MIN_NAME_CHARS = 4


def _fold(text: str | None) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def name_tokens(name: str | None) -> list[str]:
    """Distinctive words of a company name (folded, legal suffixes removed)."""
    return [t for t in _fold(name).split() if t not in _LEGAL_WORDS]


def normalize_domain(value: str | None) -> str:
    """"https://www.Empresa.com/x" → "empresa.com"."""
    d = (value or "").strip().lower()
    d = re.sub(r"^[a-z]+://", "", d).split("/")[0]
    return d[4:] if d.startswith("www.") else d


def account_ruc(company) -> str | None:
    """RUC of an account, where the registry promotion stores it."""
    ruc = ((getattr(company, "firmographics", None) or {}).get("supercias") or {}).get("ruc")
    return re.sub(r"\D", "", str(ruc)) or None if ruc else None


@dataclass(frozen=True)
class ClientExclusion:
    rucs: frozenset[str] = frozenset()
    domains: frozenset[str] = frozenset()
    # Each entry: the distinctive words of one client name.
    names: tuple[tuple[str, ...], ...] = ()

    @classmethod
    def from_clients(cls, clients: Iterable[ExistingClient]) -> ClientExclusion:
        rucs, domains, names = set(), set(), []
        for c in clients:
            if c.ruc and c.ruc.strip():
                rucs.add(re.sub(r"\D", "", c.ruc) or c.ruc.strip())
            if c.domain and normalize_domain(c.domain):
                domains.add(normalize_domain(c.domain))
            tokens = tuple(name_tokens(c.name))
            if len(" ".join(tokens)) >= _MIN_NAME_CHARS and tokens not in names:
                names.append(tokens)
            elif c.name and not tokens:
                logger.warning("cliente actual '%s' ignorado: nombre sin palabras útiles", c.name)
            elif c.name and len(" ".join(tokens)) < _MIN_NAME_CHARS:
                logger.warning(
                    "cliente actual '%s' ignorado por nombre: demasiado corto (usa su RUC)", c.name
                )
        return cls(frozenset(rucs), frozenset(domains), tuple(names))

    @classmethod
    def from_context(cls, ctx: CommercialContext | None) -> ClientExclusion:
        return cls.from_clients(ctx.existing_clients if ctx else ())

    @staticmethod
    def clients_from_accounts(accounts: Iterable) -> list[ExistingClient]:
        """Accounts flagged as clients (Clientes page) → ExistingClient."""
        return [
            ExistingClient(
                name=a.name or "", ruc=account_ruc(a), domain=(a.domain or None)
            )
            for a in accounts
        ]

    @property
    def is_empty(self) -> bool:
        return not (self.rucs or self.domains or self.names)

    @property
    def size(self) -> int:
        return len(self.rucs) + len(self.domains) + len(self.names)

    # --- registry (SQL) ---------------------------------------------------
    def name_patterns(self) -> tuple[str, ...]:
        """LIKE patterns over lower(name): "%banco%pichincha%".

        Accented letters cannot appear (names are folded) but the registry may
        write them ("CORPORACIÓN"), and SQLite's lower() does not fold "Ó": a
        token is split around vowels that could carry an accent by turning
        them into the single-char wildcard, exactly like the search itself.
        """
        out = []
        for tokens in self.names:
            parts = [re.sub(r"[aeiou]", "_", t) for t in tokens]
            out.append("%" + "%".join(parts) + "%")
        return tuple(out)

    def apply(self, flt: EcCompanyFilter) -> EcCompanyFilter:
        if self.is_empty:
            return flt
        return replace(
            flt,
            exclude_rucs=tuple(sorted(set(flt.exclude_rucs) | self.rucs)),
            exclude_name_patterns=tuple(
                dict.fromkeys((*flt.exclude_name_patterns, *self.name_patterns()))
            ),
        )

    # --- in memory --------------------------------------------------------
    def matches(
        self, name: str | None = None, *, ruc: str | None = None, domain: str | None = None
    ) -> bool:
        if self.is_empty:
            return False
        if ruc and re.sub(r"\D", "", ruc) in self.rucs:
            return True
        d = normalize_domain(domain)
        if d and any(d == x or d.endswith("." + x) for x in self.domains):
            return True
        if name:
            haystack = " " + " ".join(name_tokens(name)) + " "
            for tokens in self.names:
                if (" " + " ".join(tokens) + " ") in haystack:
                    return True
                # Same order with words in between ("Banco Pichincha" vs
                # "BANCO DE PICHINCHA"), as the SQL LIKE does.
                if re.search(r"\b" + r"\b.*\b".join(map(re.escape, tokens)) + r"\b", haystack):
                    return True
        return False


ExclusionProvider = Callable[..., ClientExclusion]


def exclusion_provider(
    context: CommercialContextPort | None, companies=None
) -> ExclusionProvider:
    """The union of the two sources, read on every call so a change applies
    on the next search: the accounts flagged as clients (Clientes page) and
    the optional ``clientes_actuales`` list of the YAML.

    ``workspace_id`` narrows the accounts to one workspace; without it every
    workspace's clients count — the SuperCías catalogue and the external
    sources are shared, not workspace-scoped.
    """

    def provide(workspace_id: str | None = None) -> ClientExclusion:
        clients: list[ExistingClient] = []
        if context is not None:
            try:
                ctx = context.get()
                clients.extend(ctx.existing_clients if ctx else ())
            except Exception:  # pragma: no cover - a broken YAML must not stop searches
                logger.exception("no pude leer clientes_actuales del contexto comercial")
        if companies is not None:
            try:
                clients.extend(
                    ClientExclusion.clients_from_accounts(companies.list_clients(workspace_id))
                )
            except Exception:  # pragma: no cover - DB hiccup: search anyway
                logger.exception("no pude leer las cuentas marcadas como cliente")
        return ClientExclusion.from_clients(clients)

    return provide


class ExcludingProspectSearch(ProspectSearchPort):
    """Decorator over any prospect source (Apollo, web, composite): drops the
    hits that belong to a current client before they reach anyone."""

    def __init__(self, inner: ProspectSearchPort, exclusion: ExclusionProvider) -> None:
        self._inner = inner
        self._exclusion = exclusion

    def search(self, filters: ProspectFilters) -> ProspectSearchResult:
        result = self._inner.search(filters)
        excl = self._exclusion()
        if excl.is_empty or not result.hits:
            return result
        kept = [
            h for h in result.hits
            if not excl.matches(h.company, domain=h.company_domain)
        ]
        dropped = len(result.hits) - len(kept)
        if dropped:
            logger.info("prospect search: %d resultado(s) de clientes actuales descartados", dropped)
        return replace(result, hits=kept, total=max(0, (result.total or 0) - dropped))

    def __getattr__(self, item):  # keep provider-specific helpers reachable
        return getattr(self._inner, item)
