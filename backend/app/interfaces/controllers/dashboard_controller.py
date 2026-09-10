from __future__ import annotations

from ...container import Container
from ..schemas.common import DashboardStatsOut, WhatsAppStatusOut


class DashboardController:
    def __init__(self, container: Container, workspace_id: str) -> None:
        self._c = container
        self._ws = workspace_id

    def stats(self) -> DashboardStatsOut:
        s = self._c.leads_repo.stats(self._ws)
        profiles = self._c.list_profiles_uc.execute(self._ws)
        runs = self._c.list_runs_uc.execute(self._ws, limit=1000)
        pending = self._c.list_drafts_uc.execute(self._ws, "suggested")
        return DashboardStatsOut(
            total_leads=s["total"],
            relevant_leads=s["relevant"],
            avg_score=s["avg_score"],
            hot_leads=int(s["by_band"].get("hot", 0)),
            by_band=s["by_band"],
            by_status=s["by_status"],
            by_stage=s["by_stage"],
            monitored_profiles=len(profiles),
            active_profiles=sum(1 for p in profiles if p.active),
            total_runs=len(runs),
            pending_drafts=len(pending),
        )

    def whatsapp_status(self) -> WhatsAppStatusOut:
        return self._to_out(self._c.whatsapp.status())

    def whatsapp_pair(self) -> WhatsAppStatusOut:
        # Raises ConnectorDisabledError (-> 409) when WhatsApp is off.
        return self._to_out(self._c.whatsapp.request_pairing())

    @staticmethod
    def _to_out(status) -> WhatsAppStatusOut:
        return WhatsAppStatusOut(
            enabled=status.enabled,
            connected=status.connected,
            provider=status.provider,
            detail=status.detail,
            qr=status.qr,
        )
