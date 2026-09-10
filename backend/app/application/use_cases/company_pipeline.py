"""Run the integrated company-qualification pipeline for a workspace.

Reads the workspace's editable InterestFilter, turns it into Apollo
``ProspectFilters``, and runs the single workflow (discover → detect tech →
research → import contacts → qualify → consolidate). Also home of
``BuildInterestFilterFromPrompt``: describe the ideal customer in plain
language and the LLM drafts the structured filter.
"""
from __future__ import annotations

import logging

from ...domain.entities.agent_run import AgentRun
from ...domain.entities.interest_filter import InterestFilter
from ...domain.repositories.interest_filter_repository import InterestFilterRepository
from ..dto.commands import RunCompanyPipelineCommand
from ..dto.external import ProspectFilters
from ..llm_json import extract_json_object, str_list
from ..ports.llm import LLMPort
from ..workflows.company_pipeline import CompanyPipelineWorkflow

logger = logging.getLogger("prospeccion.interest_filter")


def default_interest_filter(workspace_id: str) -> InterestFilter:
    """A sensible starting filter (CX / contact-center decision makers)."""
    return InterestFilter(
        workspace_id=workspace_id,
        name="Contact center / CX (desplazar competencia)",
        titles=[
            "Head of Customer Experience",
            "Director de Experiencia de Cliente",
            "Contact Center Manager",
            "Director de Operaciones",
            "VP Customer Service",
        ],
        seniorities=["c_suite", "vp", "director", "head", "manager"],
        keywords="contact center customer experience call center",
    )


# Apollo's people-search seniority vocabulary (anything else is dropped).
_APOLLO_SENIORITIES = {
    "owner", "founder", "c_suite", "partner", "vp", "head",
    "director", "manager", "senior", "entry", "intern",
}

_FILTER_PROMPT = """Convierte la descripción del cliente ideal en un filtro \
de prospección estructurado. Devuelve SOLO este JSON (claves exactas; usa \
listas vacías o null cuando la descripción no diga nada):
{{
  "name": "nombre corto y descriptivo del filtro",
  "titles": ["cargos de las personas a contactar, en su idioma local"],
  "seniorities": ["solo valores de: owner, founder, c_suite, partner, vp, head, director, manager, senior, entry"],
  "industries": ["industrias objetivo"],
  "org_locations": ["países o ciudades de las empresas"],
  "employee_ranges": ["rangos de empleados formato Apollo, p.ej. \\"11,50\\" o \\"201,500\\""],
  "keywords": "palabras clave para buscar estas empresas en la web (frase corta)"
}}

## DESCRIPCIÓN DEL CLIENTE IDEAL
{prompt}"""


class BuildInterestFilterFromPrompt:
    """Draft the workspace's InterestFilter from a natural-language prompt.

    Offline-safe: if the LLM is unavailable or answers in a non-JSON shape
    (e.g. the FakeLLM), the prompt itself becomes the keyword query so the
    feature still produces a usable filter.
    """

    def __init__(self, llm: LLMPort, interest_filters: InterestFilterRepository) -> None:
        self._llm = llm
        self._filters = interest_filters

    def execute(self, workspace_id: str, prompt: str, *, save: bool = False) -> InterestFilter:
        prompt = prompt.strip()
        data = self._ask_llm(prompt)
        if data is not None:
            flt = self._from_payload(workspace_id, data, prompt)
        else:
            logger.info("filter-from-prompt: LLM unavailable/non-JSON; keyword fallback")
            flt = InterestFilter(
                workspace_id=workspace_id,
                name=f"Filtro: {prompt[:60]}",
                keywords=prompt[:300],
            )
        if save:
            flt = self._filters.upsert(flt)
        return flt

    def _ask_llm(self, prompt: str) -> dict | None:
        try:
            raw = self._llm.complete(
                _FILTER_PROMPT.format(prompt=prompt),
                system=(
                    "Eres un experto en prospección B2B. Respondes SIEMPRE con "
                    "JSON válido y nada más."
                ),
                temperature=0.2,
                max_tokens=500,
            )
        except Exception as exc:  # provider/network failure -> fallback
            logger.warning("filter-from-prompt LLM failed: %s", exc)
            return None
        return extract_json_object(raw)

    @staticmethod
    def _from_payload(workspace_id: str, data: dict, prompt: str) -> InterestFilter:
        seniorities = [
            s for s in (x.lower() for x in str_list(data.get("seniorities")))
            if s in _APOLLO_SENIORITIES
        ]
        keywords = str(data.get("keywords") or "").strip() or prompt[:200]
        return InterestFilter(
            workspace_id=workspace_id,
            name=str(data.get("name") or "").strip()[:200] or f"Filtro: {prompt[:60]}",
            titles=str_list(data.get("titles")),
            seniorities=seniorities,
            industries=str_list(data.get("industries")),
            org_locations=str_list(data.get("org_locations")),
            employee_ranges=str_list(data.get("employee_ranges"), limit=6, max_len=20),
            keywords=keywords[:300],
        )


class RunCompanyPipeline:
    def __init__(
        self,
        workflow: CompanyPipelineWorkflow,
        interest_filters: InterestFilterRepository,
    ) -> None:
        self._workflow = workflow
        self._filters = interest_filters

    def execute_for_workspace(
        self,
        workspace_id: str,
        *,
        trigger: str = "manual",
        max_companies: int = 50,
    ) -> AgentRun:
        flt = self._filters.get_for_workspace(workspace_id) or default_interest_filter(workspace_id)
        # Industries have no native Apollo people-search field; fold them into
        # the free-text keyword query as a best effort.
        keyword_parts = [p for p in [flt.keywords, *flt.industries] if p]
        prospect_filters = ProspectFilters(
            titles=flt.titles,
            seniorities=flt.seniorities,
            org_locations=flt.org_locations,
            employee_ranges=flt.employee_ranges,
            keywords=" ".join(keyword_parts) or None,
            per_page=min(100, max(25, max_companies * 2)),
        )
        cmd = RunCompanyPipelineCommand(
            workspace_id=workspace_id,
            filters=prospect_filters,
            trigger=trigger,
            max_companies=max_companies,
            source_filter_name=flt.name,
        )
        return self._workflow.run(cmd)
