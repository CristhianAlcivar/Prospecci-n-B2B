"""Unit tests for BuildInterestFilterFromPrompt (prompt -> structured filter)."""
from __future__ import annotations

import json

from app.application.use_cases.company_pipeline import BuildInterestFilterFromPrompt
from app.domain.entities.interest_filter import InterestFilter
from app.infrastructure.llm.fake import FakeLLM

from .test_company_research import StubLLM


class FakeFilterRepo:
    def __init__(self) -> None:
        self.saved: dict[str, InterestFilter] = {}

    def get_for_workspace(self, ws):
        return self.saved.get(ws)

    def upsert(self, flt):
        self.saved[flt.workspace_id] = flt
        return flt

    def list_enabled(self):
        return [f for f in self.saved.values() if f.enabled]


FILTER_JSON = json.dumps(
    {
        "name": "BPOs medianos en Ecuador",
        "titles": ["Gerente de Operaciones", "Director de Experiencia de Cliente"],
        "seniorities": ["director", "manager", "astronauta"],  # last one invalid
        "industries": ["BPO", "Telecomunicaciones"],
        "org_locations": ["Ecuador"],
        "employee_ranges": ["51,200"],
        "keywords": "BPO contact center Ecuador",
    }
)

PROMPT = (
    "Quiero empresas BPO medianas de Ecuador que tengan contact center y "
    "hablar con sus gerentes de operaciones"
)


def test_builds_structured_filter_from_llm_json():
    repo = FakeFilterRepo()
    uc = BuildInterestFilterFromPrompt(StubLLM(FILTER_JSON), repo)
    flt = uc.execute("ws1", PROMPT)

    assert flt.name == "BPOs medianos en Ecuador"
    assert flt.titles == ["Gerente de Operaciones", "Director de Experiencia de Cliente"]
    assert flt.seniorities == ["director", "manager"]  # invalid value dropped
    assert flt.org_locations == ["Ecuador"]
    assert flt.employee_ranges == ["51,200"]
    assert flt.keywords == "BPO contact center Ecuador"
    assert flt.enabled is True
    assert repo.saved == {}  # save=False by default: proposal only


def test_save_true_upserts_for_workspace():
    repo = FakeFilterRepo()
    uc = BuildInterestFilterFromPrompt(StubLLM(FILTER_JSON), repo)
    flt = uc.execute("ws1", PROMPT, save=True)
    assert repo.saved["ws1"] is flt


def test_fallback_to_keywords_when_llm_is_not_json():
    repo = FakeFilterRepo()
    uc = BuildInterestFilterFromPrompt(FakeLLM(), repo)  # fake -> non-JSON reply
    flt = uc.execute("ws1", PROMPT)

    assert flt.keywords.startswith("Quiero empresas BPO")
    assert flt.name.startswith("Filtro: ")
    assert flt.titles == []


def test_fallback_when_llm_raises():
    class BoomLLM(FakeLLM):
        def complete(self, *a, **k):
            raise RuntimeError("api down")

    uc = BuildInterestFilterFromPrompt(BoomLLM(), FakeFilterRepo())
    flt = uc.execute("ws1", PROMPT)
    assert flt.keywords.startswith("Quiero empresas BPO")
