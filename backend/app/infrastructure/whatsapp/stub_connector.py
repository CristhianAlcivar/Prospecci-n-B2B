"""EXPERIMENTAL WhatsApp connector stub.

Off by default. When enabled it only simulates pairing/sending — it never
sends real messages. This is the seam where an OpenWA adapter would plug
in later, keeping the strict opt-in + human-approval policy intact.
"""
from __future__ import annotations

from ...application.errors import ConnectorDisabledError
from ...application.ports.whatsapp import WhatsAppConnectorPort, WhatsAppStatus


class StubWhatsAppConnector(WhatsAppConnectorPort):
    def __init__(self, enabled: bool, provider: str = "stub") -> None:
        self._enabled = enabled
        self._provider = provider
        self._paired = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def status(self) -> WhatsAppStatus:
        detail = (
            "Conector experimental: opt-in, sesión/QR propios del usuario y "
            "aprobación humana obligatoria antes de enviar."
            if self._enabled
            else "Conector deshabilitado (WHATSAPP_ENABLED=false)."
        )
        return WhatsAppStatus(
            enabled=self._enabled,
            connected=self._paired,
            provider=self._provider,
            detail=detail,
        )

    def request_pairing(self) -> WhatsAppStatus:
        if not self._enabled:
            raise ConnectorDisabledError(
                "WhatsApp está deshabilitado. Actívalo con WHATSAPP_ENABLED=true (experimental)."
            )
        self._paired = True  # simulated pairing
        return WhatsAppStatus(
            enabled=True,
            connected=True,
            provider=self._provider,
            detail="Escanea el QR con tu WhatsApp personal (simulado en el stub).",
            qr="data:text/plain;base64,UVJfU0lNVUxBRE8=",
        )

    def send_approved(self, *, to: str, message: str, draft_id: str) -> dict:
        if not self._enabled:
            raise ConnectorDisabledError("WhatsApp deshabilitado.")
        if not self._paired:
            raise ConnectorDisabledError(
                "Sesión de WhatsApp no emparejada. Llama a request_pairing primero."
            )
        # The stub NEVER sends. A real adapter would send here, but only for
        # drafts a human already approved.
        return {
            "status": "simulated",
            "to": to,
            "draft_id": draft_id,
            "note": "Envío simulado: el stub nunca envía mensajes reales.",
        }
