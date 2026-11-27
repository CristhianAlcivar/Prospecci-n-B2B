"""Port for looking one company up in the national TAX registry.

The SuperCías catalogue only lists what SuperCías regulates. Banks, co-ops,
insurers, public bodies and foundations are missing from it by design, yet a
seller asks for them by name all the time — the tax registry knows them all.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from ...domain.entities.ec_company import EcCompany


class TaxRegistryPort(ABC):
    @abstractmethod
    def find(self, query: str) -> EcCompany | None:
        """The company ``query`` names (a 13-digit RUC or a company name), or
        None when it cannot be identified with certainty. Never raises."""
        ...
