"""Analyze company websites for known technologies (technographics).

Genesys vs competitors is the example use; the detector itself is generic.
Dedups domains and skips blanks before delegating to the detector port.
"""
from __future__ import annotations

from ..dto.external import TechDetection
from ..ports.tech_detector import TechDetectorPort


class AnalyzeCompanies:
    def __init__(self, detector: TechDetectorPort) -> None:
        self._detector = detector

    def execute(self, domains: list[str]) -> list[TechDetection]:
        seen: set[str] = set()
        results: list[TechDetection] = []
        for raw in domains:
            key = raw.strip().lower().rstrip("/")
            if not key or key in seen:
                continue
            seen.add(key)
            results.append(self._detector.detect(raw))
        return results
