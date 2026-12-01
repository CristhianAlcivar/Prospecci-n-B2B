"""Almacén de los valores de integraciones guardados desde la vista."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass
class StoredSetting:
    key: str
    value: str | None  # ya descifrado; None si no se pudo descifrar
    is_secret: bool
    updated_at: datetime
    updated_by: str | None


class IntegrationSettingsStore(ABC):
    @abstractmethod
    def all(self) -> dict[str, StoredSetting]: ...

    @abstractmethod
    def put(self, key: str, value: str, *, is_secret: bool, actor: str | None) -> None: ...

    @abstractmethod
    def delete(self, key: str) -> None: ...
