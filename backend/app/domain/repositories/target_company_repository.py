from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..entities.target_company import TargetCompany


@dataclass
class TargetCompanyFilter:
    workspace_id: str
    status: str | None = None
    tech_category: str | None = None
    min_score: int | None = None
    search: str | None = None  # domain or name
    # None = every account; False = only the ones NOT contacted yet (the
    # prospecting rotation); True = only the ones already contacted.
    contacted: bool | None = None
    # None = every account; True = only current clients; False = prospects.
    client: bool | None = None
    limit: int = 100
    offset: int = 0


class TargetCompanyRepository(ABC):
    @abstractmethod
    def add(self, company: TargetCompany) -> TargetCompany: ...

    @abstractmethod
    def get(self, company_id: str) -> TargetCompany | None: ...

    @abstractmethod
    def find_by_domain(self, workspace_id: str, domain: str) -> TargetCompany | None: ...

    @abstractmethod
    def list(self, flt: TargetCompanyFilter) -> list[TargetCompany]: ...

    @abstractmethod
    def update(self, company: TargetCompany) -> TargetCompany: ...

    @abstractmethod
    def stats(self, workspace_id: str) -> dict: ...

    @abstractmethod
    def names(self, workspace_id: str, company_ids: list[str]) -> dict[str, str]:
        """``{id: name}`` for the given accounts of the workspace (one query)."""

    def list_clients(self, workspace_id: str | None = None) -> list[TargetCompany]:
        """Current clients of a workspace (every workspace when None). Not
        abstract: a repository that does not track clients simply has none."""
        return []

    @abstractmethod
    def stage_counts(self, workspace_id: str) -> dict[str, int]:
        """Accounts per sales stage — derived stages included (one query)."""
