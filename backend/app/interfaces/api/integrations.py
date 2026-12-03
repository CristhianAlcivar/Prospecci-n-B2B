"""Integraciones (claves, URLs y modelos de proveedores) desde la vista.

Solo administradores. Guardar reconstruye el contenedor con la nueva
configuración y lo pone en servicio sin reiniciar el proceso; si la nueva
configuración no arranca, se deshace lo guardado y se explica por qué.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ...application.errors import ValidationError
from ...application.use_cases.integration_settings import IntegrationSettings
from ...container import Container
from ...domain.entities.user import User
from ...infrastructure.external.provider_health import check
from .deps import get_container, require_admin

logger = logging.getLogger("prospeccion.integrations")
router = APIRouter(tags=["settings"])
_reload_lock = threading.Lock()


class IntegrationFieldOut(BaseModel):
    key: str
    label: str
    group: str
    kind: str
    options: list[str]
    help: str
    placeholder: str
    source: str
    value: str | None
    updated_at: str | None
    updated_by: str | None


class IntegrationGroupOut(BaseModel):
    key: str
    label: str
    description: str
    test: str | None


class IntegrationsOut(BaseModel):
    groups: list[IntegrationGroupOut]
    fields: list[IntegrationFieldOut]
    llm: dict[str, Any]


class IntegrationsUpdate(BaseModel):
    # clave → nuevo valor; null o "" = volver al valor del .env
    values: dict[str, str | bool | None] = Field(default_factory=dict)


class TestOut(BaseModel):
    ok: bool
    message: str
    status: int | None = None
    checked_at: datetime


def _out(c: Container) -> IntegrationsOut:
    view = IntegrationSettings(c.integration_store).view(c.base_settings)
    return IntegrationsOut(
        groups=[IntegrationGroupOut(**g) for g in view["groups"]],
        fields=[IntegrationFieldOut(**f.__dict__) for f in view["fields"]],
        llm=c.llm_status,
    )


def reload_container(request: Request) -> Container:
    """Nuevo contenedor con la configuración guardada; el anterior sigue
    atendiendo las peticiones en curso hasta que terminan."""
    old: Container = request.app.state.container
    new = Container(old.base_settings, reuse={"vector_store": old.vector_store})
    request.app.state.container = new
    return new


@router.get("/settings/integrations", response_model=IntegrationsOut)
def get_integrations(
    c: Container = Depends(get_container), _admin: User = Depends(require_admin)
):
    return _out(c)


@router.put("/settings/integrations", response_model=IntegrationsOut)
def update_integrations(
    body: IntegrationsUpdate,
    request: Request,
    c: Container = Depends(get_container),
    admin: User = Depends(require_admin),
):
    with _reload_lock:
        store = c.integration_store
        before = store.all()
        changed = IntegrationSettings(store).update(body.values, actor=admin.email)
        if not changed:
            return _out(c)
        try:
            new = reload_container(request)
        except Exception as exc:
            # Deshacer: la app sigue con la configuración anterior.
            for key in changed:
                prev = before.get(key)
                if prev is None or prev.value is None:
                    store.delete(key)
                else:
                    store.put(key, prev.value, is_secret=prev.is_secret, actor=prev.updated_by)
            logger.warning("integración rechazada al recargar: %s", type(exc).__name__)
            raise ValidationError(
                f"No se aplicó: con esa configuración la aplicación no arranca ({exc})."
            ) from exc
        logger.info("integraciones actualizadas por %s: %s", admin.email, ", ".join(changed))
        return _out(new)


@router.post("/settings/integrations/{provider}/test", response_model=TestOut)
def test_integration(
    provider: str,
    c: Container = Depends(get_container),
    _admin: User = Depends(require_admin),
):
    testable = ("openai", "anthropic", "apollo", "apify", "serper", "searxng", "openserp")
    if provider not in testable:
        raise ValidationError(f"Solo se puede probar: {', '.join(testable)}")
    res = check(provider, c.settings)
    from ...domain.clock import utcnow

    return TestOut(**res.as_dict(), checked_at=utcnow())
