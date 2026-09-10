from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class WhatsAppStatus:
    enabled: bool
    connected: bool
    provider: str
    detail: str = ""
    qr: str | None = None


class WhatsAppConnectorPort(ABC):
    """EXPERIMENTAL, opt-in connector. Strictly human-in-the-loop:

    - Disabled unless the user explicitly enables it.
    - Uses the user's own QR-paired session (no shared numbers).
    - The agent only PREPARES drafts; ``send_approved`` refuses to run
      unless the draft was approved by a human, and never bulk-sends.
    """

    @property
    @abstractmethod
    def enabled(self) -> bool: ...

    @abstractmethod
    def status(self) -> WhatsAppStatus: ...

    @abstractmethod
    def request_pairing(self) -> WhatsAppStatus:
        """Start a pairing session and return a QR for the user to scan."""

    @abstractmethod
    def send_approved(self, *, to: str, message: str, draft_id: str) -> dict:
        """Send a single, already human-approved message. Raises if the
        connector is disabled or the draft was not approved."""
