"""Valores de integraciones en la tabla ``integration_settings`` (secretos cifrados)."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session, sessionmaker

from ...application.ports.integration_settings import IntegrationSettingsStore, StoredSetting
from ...domain.clock import utcnow
from ..database.models import IntegrationSettingModel
from ..security.secret_box import SecretBox

logger = logging.getLogger("prospeccion.integrations")


class SqlIntegrationSettingsStore(IntegrationSettingsStore):
    def __init__(self, session_factory: sessionmaker[Session], box: SecretBox) -> None:
        self._sf = session_factory
        self._box = box

    def all(self) -> dict[str, StoredSetting]:
        out: dict[str, StoredSetting] = {}
        with self._sf() as s:
            for row in s.query(IntegrationSettingModel).all():
                value: str | None = row.value
                if row.is_secret:
                    value = self._box.decrypt(row.value)
                    if value is None:
                        # Cambió la clave de cifrado: se ignora (vuelve al .env)
                        # y se avisa, en lugar de tumbar el arranque.
                        logger.error(
                            "No se pudo descifrar la integración %s: vuelve a cargarla "
                            "desde Configuración (¿cambió JWT_SECRET o SECRETS_ENCRYPTION_KEY?)",
                            row.key,
                        )
                out[row.key] = StoredSetting(
                    key=row.key,
                    value=value,
                    is_secret=row.is_secret,
                    updated_at=row.updated_at,
                    updated_by=row.updated_by,
                )
        return out

    def put(self, key: str, value: str, *, is_secret: bool, actor: str | None) -> None:
        stored = self._box.encrypt(value) if is_secret else value
        with self._sf() as s:
            row = s.get(IntegrationSettingModel, key)
            if row is None:
                row = IntegrationSettingModel(key=key)
                s.add(row)
            row.value = stored
            row.is_secret = is_secret
            row.updated_at = utcnow()
            row.updated_by = actor
            s.commit()

    def delete(self, key: str) -> None:
        with self._sf() as s:
            row = s.get(IntegrationSettingModel, key)
            if row is not None:
                s.delete(row)
                s.commit()
