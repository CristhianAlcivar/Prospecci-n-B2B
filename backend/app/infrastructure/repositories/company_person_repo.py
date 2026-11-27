from __future__ import annotations

from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.company_person import CompanyPerson
from ...domain.repositories.company_person_repository import CompanyPersonRepository
from ..database.models import CompanyPersonModel
from .mappers import company_person_to_entity, company_person_to_model

# Roster display order, most trustworthy first. Every source outside this
# tuple ranks just above ``mock``: a label we don't know yet may still be a
# real finding, invented demo filler never is — so the two must never tie.
# ``supercias`` (Ecuador's official registry, Fase 1) is listed before anyone
# produces it precisely so the day it lands it does not sort as "unknown"
# alongside the mock rows.
_SOURCE_ORDER = (
    "pipeline",  # decision-makers our own qualification found — the AE's target
    "supercias",  # official registry: authoritative identity (legal rep)
    "apollo",  # paid provider
    "web",  # scraped off a public page: real, but noisy
)
_UNKNOWN_RANK = len(_SOURCE_ORDER)
_MOCK_RANK = _UNKNOWN_RANK + 1  # invented rows sort last, always

# Mirrors the quality ladder in application/use_cases/enrich_person.py, which
# decides when a row may be relabelled. Both encode the same judgement about
# how real a source is; keep them in sync (see the module note there).


class SqlCompanyPersonRepository(CompanyPersonRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def list_by_company(self, company_id: str) -> list[CompanyPerson]:
        with self._sf() as s:
            # Real findings first, demo placeholders last; alphabetical within
            # each group.
            source_rank = case(
                *[
                    (CompanyPersonModel.source == src, rank)
                    for rank, src in enumerate(_SOURCE_ORDER)
                ],
                (CompanyPersonModel.source == "mock", _MOCK_RANK),
                else_=_UNKNOWN_RANK,
            )
            stmt = (
                select(CompanyPersonModel)
                .where(CompanyPersonModel.company_id == company_id)
                .order_by(source_rank, CompanyPersonModel.name)
            )
            return [company_person_to_entity(r) for r in s.scalars(stmt).all()]

    def list_by_companies(self, company_ids: list[str]) -> dict[str, list[CompanyPerson]]:
        ids = list(dict.fromkeys(company_ids))
        if not ids:
            return {}
        with self._sf() as s:
            stmt = select(CompanyPersonModel).where(
                CompanyPersonModel.company_id.in_(ids)
            )
            out: dict[str, list[CompanyPerson]] = {}
            for r in s.scalars(stmt).all():
                out.setdefault(r.company_id, []).append(company_person_to_entity(r))
            return out

    def count_by_company(self, company_id: str) -> int:
        with self._sf() as s:
            stmt = (
                select(func.count())
                .select_from(CompanyPersonModel)
                .where(CompanyPersonModel.company_id == company_id)
            )
            return int(s.scalar(stmt) or 0)

    def get(self, person_id: str) -> CompanyPerson | None:
        with self._sf() as s:
            row = s.get(CompanyPersonModel, person_id)
            return company_person_to_entity(row) if row else None

    def update(self, person: CompanyPerson) -> CompanyPerson:
        with self._sf() as s:
            row = s.get(CompanyPersonModel, person.id)
            if row is None:
                s.add(company_person_to_model(person))
            else:
                fresh = company_person_to_model(person)
                # "name" is here because the per-person match is allowed to
                # extend a censored first-name-only row to the full name.
                for col in (
                    "name", "title", "seniority", "department", "location", "email",
                    "phone", "linkedin_url", "photo_url", "headline", "details", "source",
                ):
                    setattr(row, col, getattr(fresh, col))
            s.commit()
        return person

    def replace_for_company(
        self, company_id: str, people: list[CompanyPerson]
    ) -> int:
        # Destructive by contract: ``people`` must be the COMPLETE roster the
        # caller wants left behind, including rows it did not produce itself.
        # Callers that only regenerate part of the roster (the provider
        # refresh) have to re-send the rest verbatim — re-inserting an entity
        # keeps its id, so the row survives untouched.
        with self._sf() as s:
            s.execute(
                delete(CompanyPersonModel).where(
                    CompanyPersonModel.company_id == company_id
                )
            )
            for p in people:
                s.add(company_person_to_model(p))
            s.commit()
        return len(people)

    def add_people(self, company_id: str, people: list[CompanyPerson]) -> int:
        if not people:
            return 0
        with self._sf() as s:
            for p in people:
                s.add(company_person_to_model(p))
            s.commit()
        return len(people)
