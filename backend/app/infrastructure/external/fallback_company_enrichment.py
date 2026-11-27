"""Company enrichment without Apollo: AI/web estimate + deterministic mock.

Firmographics: gather a small web dossier about the company (its own site
plus revenue/size searches) and have the LLM produce an estimated profile,
clearly marked ``source="ai_estimate"``. With the FakeLLM (offline) it
degrades to a deterministic mock profile, marked ``source="mock"``.

Employees: there is NO legitimate free roster source (scraping LinkedIn
violates its ToS), so — consistent with the project's mock lead pool — it
generates a deterministic fictitious roster per domain, ``source="mock"``.
The UI labels these as demo data; a real roster needs APOLLO_API_KEY.
"""
from __future__ import annotations

import hashlib
import logging

from ...application.dto.external import (
    EmployeeDirectory,
    EmployeeRecord,
    OrganizationProfile,
)
from ...application.llm_json import clamp_int, extract_json_object
from ...application.ports.company_enrichment import CompanyEnrichmentPort
from ...application.ports.llm import LLMPort
from ...application.ports.web_intel import WebIntelPort
from ...application.untrusted import with_untrusted_notice, wrap_untrusted

logger = logging.getLogger("prospeccion.enrichment")

_SYSTEM = (
    "Eres un analista de inteligencia comercial B2B. Respondes SIEMPRE con "
    "JSON válido y nada más, en español. Si la evidencia no permite estimar "
    "un dato, usa null en lugar de inventarlo."
)

_PAGE_CHARS = 1000
_MAX_PROMPT_PAGES = 6

_FIRST_NAMES = [
    "María", "Carlos", "Lucía", "Javier", "Ana", "Diego", "Sofía", "Andrés",
    "Valeria", "Fernando", "Camila", "Ricardo", "Paula", "Jorge", "Daniela",
    "Miguel", "Gabriela", "Sebastián", "Isabel", "Hugo",
]
_LAST_NAMES = [
    "García", "Rodríguez", "Martínez", "López", "Pérez", "Sánchez", "Torres",
    "Ramírez", "Flores", "Castro", "Morales", "Ortiz", "Vargas", "Rojas", "Mendoza",
]
_ROLES: list[tuple[str, str, str]] = [  # (title, seniority, department)
    ("CEO", "c_suite", "Dirección"),
    ("Director/a de Operaciones", "director", "Operaciones"),
    ("Director/a de Tecnología", "c_suite", "Tecnología"),
    ("Gerente de Atención al Cliente", "manager", "Customer Experience"),
    ("Gerente de Contact Center", "manager", "Operaciones"),
    ("Jefe/a de Calidad", "head", "Operaciones"),
    ("Responsable de CX", "head", "Customer Experience"),
    ("Gerente Comercial", "manager", "Ventas"),
    ("Analista de Workforce", "senior", "Operaciones"),
    ("Supervisor/a de Plataforma", "senior", "Tecnología"),
    ("Coordinador/a de Formación", "senior", "Recursos Humanos"),
    ("Gerente de RRHH", "manager", "Recursos Humanos"),
    ("Analista de Datos", "senior", "Tecnología"),
    ("Ejecutivo/a de Cuentas", "entry", "Ventas"),
    ("Agente Senior de Soporte", "senior", "Customer Experience"),
    ("Team Leader de Atención", "manager", "Customer Experience"),
]
_REVENUE_BANDS = [
    "US$ 1M–5M (estimado)",
    "US$ 5M–10M (estimado)",
    "US$ 10M–25M (estimado)",
    "US$ 25M–50M (estimado)",
    "US$ 50M–100M (estimado)",
]
_HQ_CITIES = [
    "Madrid, España", "Ciudad de México, México", "Bogotá, Colombia",
    "Quito, Ecuador", "Lima, Perú", "Santiago, Chile", "Buenos Aires, Argentina",
]


def _seed(domain: str) -> int:
    return int(hashlib.md5(domain.lower().encode("utf-8")).hexdigest(), 16)


class FallbackCompanyEnrichment(CompanyEnrichmentPort):
    """AI-estimated firmographics + deterministic mock roster (no Apollo)."""

    def __init__(self, llm: LLMPort, web_intel: WebIntelPort | None = None) -> None:
        self._llm = llm
        self._web = web_intel

    # --- firmographics ------------------------------------------------
    def enrich_organization(
        self, *, domain: str, name: str
    ) -> OrganizationProfile | None:
        profile = self._ai_estimate(domain, name)
        if profile is not None:
            return profile
        return self._mock_profile(domain, name)

    def estimate_organization(
        self, *, domain: str, name: str
    ) -> OrganizationProfile | None:
        """AI/web estimate only — None instead of the mock profile, for when a
        real provider was asked first and simply had no record."""
        return self._ai_estimate(domain, name)

    def _ai_estimate(self, domain: str, name: str) -> OrganizationProfile | None:
        evidence = self._collect_evidence(domain, name)
        prompt = self._estimate_prompt(domain, name, evidence)
        try:
            raw = self._llm.complete(
                prompt, system=with_untrusted_notice(_SYSTEM), temperature=0.2, max_tokens=500
            )
        except Exception as exc:
            logger.warning("AI firmographics failed for %s: %s", domain, exc)
            return None
        data = extract_json_object(raw)
        if data is None:
            return None  # offline FakeLLM or malformed reply -> mock fallback

        revenue = str(data.get("facturacion_anual_estimada") or "").strip() or None
        if revenue and "estim" not in revenue.lower():
            revenue = f"{revenue} (estimado)"
        founded = clamp_int(data.get("ano_fundacion"), lo=1800, hi=2026)
        confidence = clamp_int(data.get("confianza_pct"), lo=0, hi=100)
        return OrganizationProfile(
            name=name,
            domain=domain,
            industry=(str(data.get("industria")).strip()[:120] or None)
            if data.get("industria")
            else None,
            description=str(data.get("descripcion") or "").strip()[:600] or None,
            employee_count=clamp_int(data.get("empleados_estimados"), lo=1, hi=2_000_000),
            annual_revenue=revenue,
            founded_year=founded,
            location=str(data.get("sede") or "").strip()[:200] or None,
            website_url=f"https://{domain}",
            revenue_notes=str(data.get("notas_financieras") or "").strip()[:600] or None,
            source="ai_estimate",
            confidence=(confidence or 40) / 100,
        )

    def _collect_evidence(self, domain: str, name: str) -> str:
        if self._web is None:
            return ""
        try:
            intel = self._web.collect(
                domain,
                search_queries=[
                    f'"{name}" empleados OR facturación OR revenue',
                    f'"{name}" {domain} empresa',
                ],
                max_pages=4,
            )
        except Exception as exc:
            logger.warning("web intel failed for %s: %s", domain, exc)
            return ""
        if not intel or not intel.pages:
            return ""
        blocks = []
        for p in intel.pages[:_MAX_PROMPT_PAGES]:
            label = "WEB EXTERNA" if p.source == "web" else "SITIO DE LA EMPRESA"
            head = f"### [{label}] {p.url}" + (f" — {p.title}" if p.title else "")
            blocks.append(f"{head}\n{wrap_untrusted(p.text[:_PAGE_CHARS])}")
        return "\n\n".join(blocks)

    @staticmethod
    def _estimate_prompt(domain: str, name: str, evidence: str) -> str:
        blocks = [f"## EMPRESA\n{name} (dominio: {domain})"]
        if evidence:
            blocks.append(f"## PÁGINAS LEÍDAS\n{evidence}")
        blocks.append(
            "## TAREA\n"
            "Estima el perfil firmográfico de la empresa con la evidencia anterior "
            "(y conocimiento general verificable). Devuelve SOLO este JSON:\n"
            "{\n"
            '  "descripcion": "qué hace la empresa (2-3 frases)",\n'
            '  "industria": "industria principal o null",\n'
            '  "empleados_estimados": número entero o null,\n'
            '  "facturacion_anual_estimada": "p.ej. US$ 5M–10M, o null",\n'
            '  "ano_fundacion": número o null,\n'
            '  "sede": "ciudad, país o null",\n'
            '  "notas_financieras": "señales usadas para la estimación (1-2 frases)",\n'
            '  "confianza_pct": 0-100\n'
            "}"
        )
        return "\n\n".join(blocks)

    def _mock_profile(self, domain: str, name: str) -> OrganizationProfile:
        seed = _seed(domain)
        employee_count = 40 + (seed % 460)
        return OrganizationProfile(
            name=name,
            domain=domain,
            description=f"{name} — perfil de demostración generado localmente.",
            employee_count=employee_count,
            annual_revenue=_REVENUE_BANDS[seed % len(_REVENUE_BANDS)],
            founded_year=1995 + (seed >> 6) % 28,
            location=_HQ_CITIES[(seed >> 3) % len(_HQ_CITIES)],
            website_url=f"https://{domain}",
            revenue_notes=(
                "Datos de demostración (sin proveedor configurado). Configura "
                "APOLLO_API_KEY o un proveedor LLM real para datos verdaderos."
            ),
            source="mock",
            confidence=0.2,
        )

    # --- deep per-person match (deterministic demo, no Apollo) ---------
    def match_person(
        self,
        *,
        name: str,
        linkedin_url: str | None = None,
        company: str | None = None,
        person_id: str | None = None,
    ) -> EmployeeRecord | None:
        seed = _seed(name + (company or ""))
        title, seniority, department = _ROLES[seed % len(_ROLES)]
        prev_title = _ROLES[(seed // 3) % len(_ROLES)][0]
        org = company or "la empresa"
        return EmployeeRecord(
            name=name,
            title=title,
            seniority=seniority,
            department=department,
            location=_HQ_CITIES[seed % len(_HQ_CITIES)],
            # Never invent a contact: a pattern-built address looks real and
            # gets stored as if it were. Demo rows carry no email/phone.
            email=None,
            phone=None,
            headline=f"{title} en {org}",
            functions=[department.lower()],
            employment_history=[
                {"company": org, "title": title, "start": "2021", "end": None, "current": True},
                {"company": "Empresa anterior", "title": prev_title, "start": "2017", "end": "2021", "current": False},
            ],
            email_status=None,
            source="mock",
        )

    # --- employee roster (deterministic mock) --------------------------
    def list_employees(
        self, *, domain: str, name: str, limit: int = 100
    ) -> EmployeeDirectory:
        seed = _seed(domain)
        count = min(8 + (seed % 9), limit)  # 8..16 fictitious employees
        employees: list[EmployeeRecord] = []
        for i in range(count):
            first = _FIRST_NAMES[(seed + i * 7) % len(_FIRST_NAMES)]
            last = _LAST_NAMES[(seed // 5 + i * 11) % len(_LAST_NAMES)]
            title, seniority, department = _ROLES[(seed // 9 + i * 5) % len(_ROLES)]
            employees.append(
                EmployeeRecord(
                    name=f"{first} {last}",
                    title=title,
                    seniority=seniority,
                    department=department,
                    location=_HQ_CITIES[(seed + i) % len(_HQ_CITIES)],
                    email=None,
                    phone=None,
                    source="mock",
                    raw={"mock": True},
                )
            )
        return EmployeeDirectory(
            employees=employees, total=len(employees), provider="mock"
        )
