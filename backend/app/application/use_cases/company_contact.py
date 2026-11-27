"""Mark accounts as ALREADY CONTACTED so prospecting stops working them.

The salesperson reaches out outside the app (email, phone, LinkedIn); this is
where they tell the system "ya la contacté". From that moment the account
drops out of the prospecting rotation:

  * the weekly priorities (``/companies/digest``) hide it,
  * the automatic preparation (briefs + band snapshots) skips it,
  * the discovery pipeline ignores its domain (no re-scan, no re-research),

so the same company is never worked — nor paid for in LLM/Apollo credits —
twice. The account itself stays in the DB, fully readable, and one click puts
it back into rotation.

It is also kept coherent with the commercial process: marking an account that
is still in "descubrimiento"/"calificacion" moves it to "contacto" (with its
automatic stage-change activity). Unmarking does NOT move the stage back.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime

from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.sales_activity_repository import SalesActivityRepository
from ...domain.repositories.target_company_repository import TargetCompanyRepository
from ...domain.services.sales_process import PRE_CONTACT_STAGES
from ...domain.value_objects.enums import SalesStage
from ..errors import NotFoundError, ValidationError
from .sales_stage import apply_stage_change

logger = logging.getLogger("prospeccion.contacted")

# Free text would make the badge unreadable and the field unfilterable.
CONTACT_CHANNELS = {"email", "linkedin", "whatsapp", "llamada", "reunion", "otro"}

_MAX_IDS = 500  # a bulk mark is a UI selection, not a data import


@dataclass
class ContactedSummary:
    """What a (possibly bulk) mark/unmark actually changed."""

    updated: int = 0
    skipped: int = 0  # already in the requested state
    companies: list[TargetCompany] = field(default_factory=list)
    message: str = ""


class MarkCompaniesContacted:
    def __init__(
        self,
        companies: TargetCompanyRepository,
        activities: SalesActivityRepository | None = None,
    ) -> None:
        self._companies = companies
        # Optional so the mark keeps working on its own; when wired, the
        # account's sales stage follows the mark (see module docstring).
        self._activities = activities

    def execute(
        self,
        workspace_id: str,
        company_ids: list[str],
        *,
        channel: str | None = None,
        note: str = "",
        when: datetime | None = None,
        actor: str = "",
    ) -> ContactedSummary:
        companies = self._require_all(workspace_id, company_ids)
        channel = self._clean_channel(channel)

        summary = ContactedSummary()
        for company in companies:
            already = company.is_contacted
            promote = (
                self._activities is not None and company.stage in PRE_CONTACT_STAGES
            )
            if promote:
                # Freeze the pre-contact stage first: once contacted_at is set
                # a derived stage would already read "contacto" and the move
                # (and its activity) would be lost.
                company.pin_stage()
            company.mark_contacted(channel=channel, note=note.strip()[:500], when=when)
            if promote:
                apply_stage_change(
                    company, SalesStage.CONTACTO.value, self._activities, actor=actor
                )
            self._companies.update(company)
            summary.companies.append(company)
            if already:
                summary.skipped += 1
            else:
                summary.updated += 1
        logger.info(
            "marked %s account(s) as contacted in workspace %s",
            summary.updated,
            workspace_id,
        )
        summary.message = self._message(summary, contacted=True)
        return summary

    def undo(self, workspace_id: str, company_ids: list[str]) -> ContactedSummary:
        """Put the accounts back into the prospecting rotation."""
        companies = self._require_all(workspace_id, company_ids)
        summary = ContactedSummary()
        for company in companies:
            if company.is_contacted:
                summary.updated += 1
            else:
                summary.skipped += 1
            company.clear_contact()
            self._companies.update(company)
            summary.companies.append(company)
        summary.message = self._message(summary, contacted=False)
        return summary

    # --- helpers ----------------------------------------------------
    def _require_all(self, workspace_id: str, company_ids: list[str]) -> list[TargetCompany]:
        # Dedup while preserving order: the UI can send the same id twice from a
        # selection, and double-counting it would inflate the summary.
        ids = list(dict.fromkeys(i for i in company_ids if i))
        if not ids:
            raise ValidationError("Indica al menos una empresa.")
        if len(ids) > _MAX_IDS:
            raise ValidationError(f"Máximo {_MAX_IDS} empresas por operación.")
        companies: list[TargetCompany] = []
        for company_id in ids:
            company = self._companies.get(company_id)
            # Another workspace's company must 404, never leak by id.
            if company is None or company.workspace_id != workspace_id:
                raise NotFoundError(f"Company {company_id} not found")
            companies.append(company)
        return companies

    @staticmethod
    def _clean_channel(channel: str | None) -> str | None:
        if not channel:
            return None
        value = channel.strip().lower()
        if value not in CONTACT_CHANNELS:
            raise ValidationError(
                f"Canal no válido: {channel}. Usa uno de: {', '.join(sorted(CONTACT_CHANNELS))}."
            )
        return value

    @staticmethod
    def _message(summary: ContactedSummary, *, contacted: bool) -> str:
        one = summary.updated == 1
        noun = "empresa" if one else "empresas"
        marked = "marcada" if one else "marcadas"
        state = ("contactada" if contacted else "pendiente") + ("" if one else "s")
        parts = [f"{summary.updated} {noun} {marked} como {state}"]
        if summary.updated and contacted:
            parts.append("ya no aparecerán en prioridades ni en el pipeline")
        if summary.skipped:
            parts.append(f"{summary.skipped} ya estaban así")
        return " · ".join(parts) + "."
