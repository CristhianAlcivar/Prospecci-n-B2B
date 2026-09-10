from __future__ import annotations

from abc import ABC, abstractmethod

from ..dto.external import TechDetection


class TechDetectorPort(ABC):
    """Detect which known technologies a company website uses.

    Replaceable adapter: HTTP scraping today, a technographic API
    (BuiltWith / Wappalyzer) tomorrow — the use case never changes.
    """

    @abstractmethod
    def detect(self, domain: str) -> TechDetection: ...
