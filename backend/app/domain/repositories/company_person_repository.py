from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.company_person import CompanyPerson


class CompanyPersonRepository(ABC):
    @abstractmethod
    def list_by_company(self, company_id: str) -> list[CompanyPerson]: ...

    @abstractmethod
    def count_by_company(self, company_id: str) -> int: ...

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
