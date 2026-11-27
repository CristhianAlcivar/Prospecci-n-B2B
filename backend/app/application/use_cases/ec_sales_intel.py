"""Sales intel ("ficha de venta") for a company of the Ecuador registry, by RUC.

The registry (SuperCías) says WHO a company is — razón social, CIIU, revenue,
employees, legal representative — but nothing a seller can open a call with.
That lives in other use cases, three clicks away from the chat:

1. ``ProspectEcCompany`` promotes the registry row into an account (resolves
   the official website, creates the ``TargetCompany``, pulls the roster). An
   account that already exists for the RUC (or for the explicit domain) is
   REUSED instead: re-promoting would re-run the provider enrichment, which
   replaces the roster and costs a paid lookup for nothing.
2. ``ConsolidateCompany`` runs the deep investigation (site + web research, buy
   signals, people, evidence) and the consultative brief in one pass.
3. The account is read back into ONE flat, JSON-safe record — the ``SalesIntel``
   below — which the endpoint serves as-is and the chat stores in its payload,
   so reopening a thread replays the ficha without investigating again.

Cache policy: the investigation is slow (tens of seconds of sequential
scraping), so a ficha investigated less than ``max_age`` ago is returned as
stored unless ``refresh`` is asked for. A stale or never-investigated account
is investigated deeply; a fresh one missing only its brief gets just the cheap
brief pass. When the official website cannot be confirmed the use case stops
BEFORE investigating and answers ``needs_domain`` with the best suggestion:
investigating a namesake's site would produce a confident ficha of the wrong
company, which is worse than asking.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .. import progress
from ...domain.clock import utcnow
from ...domain.entities.company_person import CompanyPerson, source_quality
from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.company_person_repository import CompanyPersonRepository
from ...domain.repositories.ec_company_repository import EcCompanyRepository
from ...domain.repositories.target_company_repository import (
    TargetCompanyFilter,
    TargetCompanyRepository,
)
from ...domain.services.account_scoring import AccountScoringPolicy
from ...domain.services.company_qualification import is_decision_maker
from ..errors import NotFoundError
from .account_brief import GenerateAccountBrief
from .consolidate_company import ConsolidateCompany
from .prospect_ec_company import ProspectEcCompany, _clean_domain

logger = logging.getLogger("prospeccion.ec_sales_intel")

# How long a stored investigation counts as fresh. A week matches the weekly
# preparation cadence: older than that, hiring/news signals have moved.
DEFAULT_MAX_AGE = timedelta(days=7)

# Contacts surfaced in the ficha: enough to pick who to call, not the whole
# provider roster (which can be hundreds of rows).
_MAX_CONTACTS = 12
_MAX_EVIDENCE = 20

# Who to call first for a contact-center sale: the people who own customer
# contact (CX, service, operations) and the IT that would integrate it. They
# are matched on the accent-folded title, as whole words where short.
_CX_OPS_IT = re.compile(
    r"\b("
    r"cx|cco|coo|cio|cto|ti|it|tic|tics|"
    r"experiencia|customer|cliente|clientes|servicio|servicios|service|"
    r"atencion|contact|call|center|centro|"
    r"operacion|operaciones|operations|operativo|operativa|"
    r"tecnologia|tecnologias|technology|sistemas|systems|informatica|"
    r"digital|transformacion|innovacion|cobranza|cobranzas|"
    r"canales|omnicanal|omnichannel"
    r")\b"
)
# Top management signs the contract even when it does not run the operation.
_MANAGEMENT = re.compile(
    r"\b("
    r"gerente general|general manager|ceo|presidente|president|"
    r"vicepresidente|vice president|vp|director general|managing director|"
    r"gerente|director|directora|fundador|founder|owner|propietario|"
    r"representante legal"
    r")\b"
)
# Mid-level owners ("Jefe de Sistemas", "Coordinadora de Servicio al Cliente")
# run the operation day to day: with a CX/IT word they rank with the top.
_SENIOR = re.compile(r"\b(jefe|jefa|coordinador|coordinadora|subgerente|head)\b")


@dataclass
class SalesIntel:
    """The ficha de venta. ``as_dict`` is the exact wire/payload shape
    (``SalesIntelOut``): keep both in sync — the frontend builds against it."""

    status: str  # "ok" | "needs_domain"
    message: str
    ruc: str
    suggested_domain: str | None = None
    commercial_name: str | None = None
    company_id: str | None = None
    name: str | None = None
    domain: str | None = None
    account_band: str | None = None
    summary: str = ""
    fit_score: int | None = None
    fit_reason: str = ""
    suggested_approach: str = ""
    pain_hypothesis: str = ""
    value_hypothesis: str = ""
    discovery_questions: list[str] = field(default_factory=list)
    technologies: list[str] = field(default_factory=list)
    tech_verdict: str = ""
    findings: list[dict] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    web_evidence: bool = False
    buy_signals: list[dict] = field(default_factory=list)
    signals_summary: str = ""
    contacts: list[dict] = field(default_factory=list)
    evidence: list[dict] = field(default_factory=list)
    researched_at: str | None = None  # ISO-8601

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "message": self.message,
            "suggested_domain": self.suggested_domain,
            "commercial_name": self.commercial_name,
            "ruc": self.ruc,
            "company_id": self.company_id,
            "name": self.name,
            "domain": self.domain,
            "account_band": self.account_band,
            "summary": self.summary,
            "fit_score": self.fit_score,
            "fit_reason": self.fit_reason,
            "suggested_approach": self.suggested_approach,
            "pain_hypothesis": self.pain_hypothesis,
            "value_hypothesis": self.value_hypothesis,
            "discovery_questions": list(self.discovery_questions),
            "technologies": list(self.technologies),
            "tech_verdict": self.tech_verdict,
            "findings": [dict(f) for f in self.findings],
            "gaps": list(self.gaps),
            "web_evidence": self.web_evidence,
            "buy_signals": [dict(s) for s in self.buy_signals],
            "signals_summary": self.signals_summary,
            "contacts": [dict(c) for c in self.contacts],
            "evidence": [dict(e) for e in self.evidence],
            "researched_at": self.researched_at,
        }


class EcSalesIntel:
    def __init__(
        self,
        ec_companies: EcCompanyRepository,
        target_companies: TargetCompanyRepository,
        people: CompanyPersonRepository,
        prospect: ProspectEcCompany,
        consolidate: ConsolidateCompany,
        brief: GenerateAccountBrief,
        scoring: AccountScoringPolicy,
        *,
        max_age: timedelta = DEFAULT_MAX_AGE,
    ) -> None:
        self._ec = ec_companies
        self._targets = target_companies
        self._people = people
        self._prospect = prospect
        self._consolidate = consolidate
        self._brief = brief
        self._scoring = scoring
        self._max_age = max_age

    def execute(
        self,
        workspace_id: str,
        ruc: str,
        *,
        domain: str | None = None,
        refresh: bool = False,
    ) -> SalesIntel:
        ruc = (ruc or "").strip()
        ec = self._ec.get_by_ruc(ruc)
        if ec is None:
            raise NotFoundError(f"Compañía con RUC {ruc} no encontrada")
        # Raises ValidationError on garbage ("hola"), like the registry promote.
        user_domain = _clean_domain(domain)

        # 1) Reuse the account when it already exists: by the explicit domain
        # (the user pointed at it) or by the RUC the registry promote stamps.
        company = (
            self._targets.find_by_domain(workspace_id, user_domain)
            if user_domain
            else self._find_by_ruc(workspace_id, ruc)
        )
        commercial_name = None
        promote_message = ""
        promoting = None
        if company is None:
            # ``begin`` leaves the provider lookups running: the investigation
            # below does not need them, so the two overlap instead of queueing.
            begin = getattr(self._prospect, "begin", None) or self._prospect.execute
            outcome = begin(workspace_id, ruc, domain=user_domain)
            if outcome.needs_domain or outcome.company is None:
                return SalesIntel(
                    status="needs_domain",
                    message=outcome.message,
                    suggested_domain=outcome.suggested_domain,
                    commercial_name=outcome.commercial_name,
                    ruc=ruc,
                )
            company = outcome.company
            commercial_name = outcome.commercial_name
            promote_message = outcome.message
            promoting = getattr(outcome, "pending", None)

        # 2) Investigate + brief, honouring the cache.
        cached = False
        last = _latest(
            company.researched_at, company.signals_checked_at, company.evidence_collected_at
        )
        fresh = last is not None and utcnow() - last < self._max_age
        if refresh or not fresh:
            try:
                company = self._consolidate.execute(workspace_id, company.id, deep=True)
            finally:
                # Writes of the promotion land after the investigation's, over
                # the company as it is stored now — never side by side.
                if promoting is not None:
                    promote_message = self._finish_promotion(promoting)
                    promoting = None
            company = self._targets.get(company.id) or company
        elif company.brief_generated_at is None:
            # Investigated recently but never briefed: only the cheap pass.
            # (ConsolidateCompany would re-scrape when the investigation found
            # no evidence, which is exactly the offline case.)
            company = self._brief.execute(workspace_id, company.id)
        else:
            cached = True
            progress.done(
                "investigacion",
                "Ya estaba investigada hace poco: se usa la ficha guardada",
                detail=[f"Última investigación: {_iso_date(last)}"],
            )

        if promoting is not None:
            promote_message = self._finish_promotion(promoting)
            company = self._targets.get(company.id) or company

        intel = self._build(company, ruc=ruc)
        intel.commercial_name = (
            commercial_name
            or (company.firmographics or {}).get("commercial_name")
            or None
        )
        when = _iso_date(last) if cached else None
        if cached:
            intel.message = (
                f"Ficha de venta de {company.name} guardada el {when}; pide "
                "actualizarla si quieres volver a investigar."
            )
        else:
            intel.message = (
                f"Investigué a {company.name} ({company.domain}) y preparé su "
                "ficha de venta."
            )
            if promote_message:
                intel.message += " " + promote_message
        return intel

    # --- helpers ---------------------------------------------------------
    @staticmethod
    def _finish_promotion(promoting) -> str:
        """Wait for the account's provider lookups; their message, or "" when
        they failed — the ficha is the investigation, the roster is a bonus."""
        try:
            return promoting().message
        except Exception as exc:
            logger.warning("account enrichment failed after promotion: %s", exc)
            return ""

    def _find_by_ruc(self, workspace_id: str, ruc: str) -> TargetCompany | None:
        """The account promoted from this RUC, if any.

        The repository has no RUC index (the RUC lives in the
        ``firmographics["supercias"]`` JSON written by the registry promote),
        so this pages through the workspace's accounts — a few hundred rows in
        practice, and far cheaper than a duplicate promote + enrichment."""
        page, offset = 200, 0
        while offset < 5000:
            rows = self._targets.list(
                TargetCompanyFilter(workspace_id=workspace_id, limit=page, offset=offset)
            )
            for c in rows:
                reg = (c.firmographics or {}).get("supercias")
                if isinstance(reg, dict) and str(reg.get("ruc") or "") == ruc:
                    return c
            if len(rows) < page:
                return None
            offset += page
        return None

    def _build(self, company: TargetCompany, *, ruc: str) -> SalesIntel:
        score = self._scoring.for_company(company)
        findings, gaps, web_evidence = read_sales_intel(company.firmographics)
        try:
            people = self._people.list_by_company(company.id)
        except Exception as exc:  # roster is a nice-to-have in the ficha
            logger.warning("roster read failed for %s: %s", company.id, exc)
            people = []
        # The demo roster (source="mock": invented names and emails, shown
        # in the account page under a red "FICTICIO" flag) must never reach
        # the ficha: here nothing flags it, and the advisor answer written
        # from this ficha went on to recommend calling one of those people.
        people = [p for p in people if p.source != "mock"]
        if not people:
            gaps = [*gaps, _NO_CONTACTS_GAP]
        researched = company.researched_at or company.signals_checked_at
        return SalesIntel(
            status="ok",
            message="",
            ruc=ruc,
            company_id=company.id,
            name=company.name,
            domain=company.domain,
            account_band=score.band or None,
            summary=company.research_summary or "",
            fit_score=company.fit_score,
            fit_reason=company.fit_reason or "",
            suggested_approach=company.suggested_approach or "",
            pain_hypothesis=company.pain_hypothesis or "",
            value_hypothesis=company.value_hypothesis or "",
            discovery_questions=[str(q) for q in (company.discovery_questions or []) if q],
            technologies=[str(t) for t in (company.technologies or []) if t],
            tech_verdict=company.tech_verdict or "",
            findings=findings,
            gaps=gaps,
            web_evidence=web_evidence,
            buy_signals=_buy_signals(company.buy_signals),
            signals_summary=company.signals_summary or "",
            contacts=rank_contacts(people)[:_MAX_CONTACTS],
            evidence=_evidence(company.research_evidence),
            researched_at=_as_utc(researched).isoformat() if researched else None,
        )


# --- tolerant readers (stored JSON can be partial or from older shapes) ---
def _s(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _opt(value) -> str | None:
    text = _s(value)
    # LLM JSON sometimes carries the literal string "null" for a missing URL.
    return None if text.lower() in ("", "null", "none") else text


_NO_CONTACTS_GAP = (
    "Sin decisores identificados: no hay una fuente real de empleados "
    "(Apollo) configurada y la web pública no nombra a nadie."
)


def read_sales_intel(firmographics) -> tuple[list[dict], list[str], bool]:
    """``firmographics["sales_intel"]`` → (findings, gaps, web_evidence).

    Written by the investigation (another component), so read defensively:
    anything missing or malformed degrades to "no findings" rather than
    breaking the ficha."""
    data = (firmographics or {}).get("sales_intel") if isinstance(firmographics, dict) else None
    if not isinstance(data, dict):
        return [], [], False
    findings: list[dict] = []
    raw = data.get("findings")
    for f in raw if isinstance(raw, list) else []:
        if not isinstance(f, dict) or not _s(f.get("finding")):
            continue
        findings.append(
            {
                "topic": _s(f.get("topic")),
                "finding": _s(f.get("finding")),
                "confidence": _s(f.get("confidence")) or "baja",
                "source": _opt(f.get("source")),
            }
        )
    raw_gaps = data.get("gaps")
    gaps = [g.strip() for g in (raw_gaps if isinstance(raw_gaps, list) else []) if _s(g)]
    return findings, gaps, data.get("web_evidence") is True


def _buy_signals(raw) -> list[dict]:
    out: list[dict] = []
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict) or not _s(s.get("description")):
            continue
        out.append(
            {
                "category": _s(s.get("category")),
                "description": _s(s.get("description")),
                "strength": _s(s.get("strength")),
                "source": _opt(s.get("source")),
            }
        )
    return out


def _evidence(raw) -> list[dict]:
    out: list[dict] = []
    for e in raw if isinstance(raw, list) else []:
        if not isinstance(e, dict) or not _s(e.get("url")):
            continue
        out.append(
            {
                "url": _s(e.get("url")),
                "title": _opt(e.get("title")),
                "source": _s(e.get("source")) or "web",
                "snippet": _s(e.get("snippet"))[:500],
            }
        )
    return out[:_MAX_EVIDENCE]


def _fold(text: str | None) -> str:
    norm = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def contact_rank(person: CompanyPerson) -> int:
    """0 = owns customer contact / operations / IT, 1 = top management,
    2 = other decision-makers, 3 = everyone else."""
    title = _fold(f"{person.title or ''} {person.department or ''}")
    if _CX_OPS_IT.search(title):
        # "Asistente de servicio al cliente" is not who buys a platform:
        # the CX words only promote someone with decision weight.
        if (
            is_decision_maker(person.title, person.seniority)
            or _MANAGEMENT.search(title)
            or _SENIOR.search(title)
        ):
            return 0
    if _MANAGEMENT.search(title):
        return 1
    if is_decision_maker(person.title, person.seniority):
        return 2
    return 3


def rank_contacts(people: list[CompanyPerson]) -> list[dict]:
    """The roster as ficha contacts, who-to-call first. Stable within a rank
    (keeps the repository's own source-quality order). Callers drop the
    invented ``mock`` filler first; the sort key still sinks it as a guard."""
    ordered = sorted(
        enumerate(people),
        key=lambda ip: (
            ip[1].source == "mock",
            contact_rank(ip[1]),
            source_quality(ip[1].source),
            ip[0],
        ),
    )
    return [
        {
            "name": p.name,
            "title": p.title or None,
            "email": p.email or None,
            "phone": p.phone or None,
            "linkedin_url": p.linkedin_url or None,
            "source": p.source or None,
        }
        for _, p in ordered
        if (p.name or "").strip()
    ]


def _as_utc(dt: datetime) -> datetime:
    # SQLite hands back naive datetimes, Postgres tz-aware: both are UTC here.
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _latest(*values: datetime | None) -> datetime | None:
    present = [_as_utc(v) for v in values if v is not None]
    return max(present) if present else None


def _iso_date(dt: datetime | None) -> str:
    return dt.date().isoformat() if dt else "s/f"
