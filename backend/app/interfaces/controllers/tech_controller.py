from __future__ import annotations

from ...container import Container
from ..schemas.tech import TechDetectionOut


class TechController:
    def __init__(self, container: Container) -> None:
        self._c = container

    def analyze(self, domains: list[str]) -> list[TechDetectionOut]:
        results = self._c.analyze_companies_uc.execute(domains)
        return [TechDetectionOut.from_dto(r) for r in results]
