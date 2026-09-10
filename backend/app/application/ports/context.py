from __future__ import annotations

from abc import ABC, abstractmethod

from ..dto.context import CommercialContext


class CommercialContextPort(ABC):
    """Provides the cached static commercial context (CAG)."""

    @abstractmethod
    def get(self) -> CommercialContext: ...
