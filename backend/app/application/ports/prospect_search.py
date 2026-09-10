from __future__ import annotations

from abc import ABC, abstractmethod

from ..dto.external import ProspectFilters, ProspectSearchResult


class ProspectSearchPort(ABC):
    """Search for net-new prospects by filters (e.g. Apollo people search).

    Replaceable adapter: a paid technographic/contact API today, another
    provider tomorrow — the use case never changes.
    """

    @abstractmethod
    def search(self, filters: ProspectFilters) -> ProspectSearchResult: ...
