"""Ver y cambiar las integraciones (claves, URLs, modelos) desde la vista.

Reglas:
* Los secretos nunca salen completos: solo enmascarados («••••EdA»).
* Guardar es todo o nada: si un campo no valida, no se guarda ninguno.
* Vacío = borrar el valor de la vista y volver al del ``.env``.
* Un secreto enviado enmascarado (el mismo «••••…» que se mostró) se ignora:
  la vista lo reenvía sin tocar y no debe sobrescribir la clave real.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..integrations import BY_KEY, FIELDS, GROUPS, mask, normalize
from ..ports.integration_settings import IntegrationSettingsStore


@dataclass
class FieldView:
    key: str
    label: str
    group: str
    kind: str
    options: list[str]
    help: str
    placeholder: str
    source: str  # vista | env | ninguno
    value: str | None
    updated_at: str | None
    updated_by: str | None


def _env_value(base, key: str) -> str | None:
    raw = getattr(base, key, None)
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        return "true" if raw else "false"
    return str(raw)


class IntegrationSettings:
    def __init__(self, store: IntegrationSettingsStore) -> None:
        self._store = store

    def view(self, base_settings) -> dict:
        stored = self._store.all()
        fields: list[FieldView] = []
        for f in FIELDS:
            s = stored.get(f.key)
            secret = f.kind == "secret"
            if s is not None and s.value is not None:
                value, source = s.value, "vista"
            else:
                value = _env_value(base_settings, f.key)
                source = "env" if value is not None else "ninguno"
            fields.append(
                FieldView(
                    key=f.key,
                    label=f.label,
                    group=f.group,
                    kind=f.kind,
                    options=list(f.options),
                    help=f.help,
                    placeholder=f.placeholder,
                    source=source,
                    value=mask(value) if secret else value,
                    updated_at=s.updated_at.isoformat() if s and source == "vista" else None,
                    updated_by=s.updated_by if s and source == "vista" else None,
                )
            )
        return {
            "groups": [
                {"key": g.key, "label": g.label, "description": g.description, "test": g.test}
                for g in GROUPS
            ],
            "fields": fields,
        }

    def update(self, changes: dict[str, object], *, actor: str | None) -> list[str]:
        """Aplica ``changes`` (clave → valor | None). Devuelve las claves cambiadas."""
        plan: list[tuple[str, str | None]] = []
        for key, raw in changes.items():
            f = BY_KEY.get(key)
            if f is not None and f.kind == "secret" and isinstance(raw, str) and raw.startswith("••••"):
                continue  # reenvío del valor enmascarado: no tocar
            plan.append((key, normalize(key, raw)))  # valida TODO antes de escribir
        for key, value in plan:
            if value is None:
                self._store.delete(key)
            else:
                self._store.put(key, value, is_secret=BY_KEY[key].kind == "secret", actor=actor)
        return [k for k, _ in plan]
