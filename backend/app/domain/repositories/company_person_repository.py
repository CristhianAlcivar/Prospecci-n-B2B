from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.company_person import CompanyPerson


class CompanyPersonRepository(ABC):
    @abstractmethod
    def list_by_company(self, company_id: str) -> list[CompanyPerson]: ...

    @abstractmethod
    def count_by_company(self, company_id: str) -> int: ...

    def list_by_companies(self, company_ids: list[str]) -> dict[str, list[CompanyPerson]]:
        """Rosters of many companies at once, keyed by company id (companies
        without people are absent). List views use it to count people and
        decision-makers per row; implementations should answer it in ONE
        query — this default is the N-query fallback for in-memory fakes."""
        out: dict[str, list[CompanyPerson]] = {}
        for cid in dict.fromkeys(company_ids):
            people = self.list_by_company(cid)
            if people:
                out[cid] = people
        return out

    @abstractmethod
    def get(self, person_id: str) -> CompanyPerson | None: ...

    @abstractmethod
    def update(self, person: CompanyPerson) -> CompanyPerson: ...

    @abstractmethod
    def replace_for_company(
        self, company_id: str, people: list[CompanyPerson]
    ) -> int:
        """Swap the company's roster for ``people`` (enrich = full refresh).
        Returns how many rows were stored."""
        ...

    @abstractmethod
    def add_people(self, company_id: str, people: list[CompanyPerson]) -> int:
        """Append people to the roster WITHOUT wiping existing rows (used when
        scraping finds officials to merge with the Apollo roster)."""
        ...
