from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.target_company import TargetCompany
from ...domain.repositories.target_company_repository import (
    TargetCompanyFilter,
    TargetCompanyRepository,
)
from ...domain.clock import utcnow
from ...domain.services.sales_process import STAGES, derive_stage
from ..database.models import TargetCompanyModel
from .mappers import target_company_to_entity, target_company_to_model


class SqlTargetCompanyRepository(TargetCompanyRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, company: TargetCompany) -> TargetCompany:
        with self._sf() as s:
            s.add(target_company_to_model(company))
            s.commit()
        return company

    def get(self, company_id: str) -> TargetCompany | None:
        with self._sf() as s:
            row = s.get(TargetCompanyModel, company_id)
            return target_company_to_entity(row) if row else None

    def find_by_domain(self, workspace_id: str, domain: str) -> TargetCompany | None:
        with self._sf() as s:
            stmt = select(TargetCompanyModel).where(
                TargetCompanyModel.workspace_id == workspace_id,
                TargetCompanyModel.domain == domain,
            )
            row = s.scalars(stmt).first()
            return target_company_to_entity(row) if row else None

    def list(self, flt: TargetCompanyFilter) -> list[TargetCompany]:
        with self._sf() as s:
            stmt = select(TargetCompanyModel).where(
                TargetCompanyModel.workspace_id == flt.workspace_id
            )
            if flt.status:
                stmt = stmt.where(TargetCompanyModel.status == flt.status)
            if flt.tech_category:
                stmt = stmt.where(TargetCompanyModel.tech_category == flt.tech_category)
            if flt.min_score is not None:
                stmt = stmt.where(TargetCompanyModel.qualification_score >= flt.min_score)
            if flt.contacted is True:
                stmt = stmt.where(TargetCompanyModel.contacted_at.is_not(None))
            elif flt.contacted is False:
                stmt = stmt.where(TargetCompanyModel.contacted_at.is_(None))
            if flt.client is True:
                stmt = stmt.where(TargetCompanyModel.client_since.is_not(None))
            elif flt.client is False:
                stmt = stmt.where(TargetCompanyModel.client_since.is_(None))
            if flt.search:
                like = f"%{flt.search.lower()}%"
                stmt = stmt.where(
                    func.lower(TargetCompanyModel.domain).like(like)
                    | func.lower(TargetCompanyModel.name).like(like)
                )
            stmt = (
                stmt.order_by(
                    TargetCompanyModel.qualification_score.desc().nullslast(),
                    TargetCompanyModel.discovered_at.desc(),
                )
                .limit(flt.limit)
                .offset(flt.offset)
            )
            return [target_company_to_entity(r) for r in s.scalars(stmt).all()]

    def update(self, company: TargetCompany) -> TargetCompany:
        with self._sf() as s:
            row = s.get(TargetCompanyModel, company.id)
            if row is None:
                s.add(target_company_to_model(company))
            else:
                fresh = target_company_to_model(company)
                row.domain = fresh.domain
                row.name = fresh.name
                row.industry = fresh.industry
                row.size = fresh.size
                row.technologies = fresh.technologies
                row.tech_category = fresh.tech_category
                row.tech_verdict = fresh.tech_verdict
                row.key_contacts = fresh.key_contacts
                row.qualification_score = fresh.qualification_score
                row.status = fresh.status
                row.source_filter = fresh.source_filter
                row.research_summary = fresh.research_summary
                row.fit_reason = fresh.fit_reason
                row.suggested_approach = fresh.suggested_approach
                row.fit_score = fresh.fit_score
                row.researched_at = fresh.researched_at
                row.research_evidence = fresh.research_evidence
                row.evidence_collected_at = fresh.evidence_collected_at
                row.employee_count = fresh.employee_count
                row.annual_revenue = fresh.annual_revenue
                row.founded_year = fresh.founded_year
                row.firmographics = fresh.firmographics
                row.enriched_at = fresh.enriched_at
                row.enrichment_source = fresh.enrichment_source
                row.pain_hypothesis = fresh.pain_hypothesis
                row.value_hypothesis = fresh.value_hypothesis
                row.discovery_questions = fresh.discovery_questions
                row.brief_generated_at = fresh.brief_generated_at
                row.outreach = fresh.outreach
                row.outreach_generated_at = fresh.outreach_generated_at
                row.buy_signals = fresh.buy_signals
                row.signal_score = fresh.signal_score
                row.signals_summary = fresh.signals_summary
                row.signals_checked_at = fresh.signals_checked_at
                row.last_band = fresh.last_band
                row.prepared_at = fresh.prepared_at
                row.contacted_at = fresh.contacted_at
                row.contact_channel = fresh.contact_channel
                row.contact_note = fresh.contact_note
                row.sales_stage = fresh.sales_stage
                row.stage_changed_at = fresh.stage_changed_at
                row.lost_reason = fresh.lost_reason
                row.client_since = fresh.client_since
                row.updated_at = fresh.updated_at
            s.commit()
        return company

    def list_clients(self, workspace_id: str | None = None) -> list[TargetCompany]:
        with self._sf() as s:
            stmt = select(TargetCompanyModel).where(TargetCompanyModel.client_since.is_not(None))
            if workspace_id:
                stmt = stmt.where(TargetCompanyModel.workspace_id == workspace_id)
            stmt = stmt.order_by(TargetCompanyModel.name)
            return [target_company_to_entity(r) for r in s.scalars(stmt).all()]

    def stats(self, workspace_id: str) -> dict:
        with self._sf() as s:
            base = select(TargetCompanyModel).where(
                TargetCompanyModel.workspace_id == workspace_id
            )
            total = s.scalar(select(func.count()).select_from(base.subquery())) or 0
            by_status = dict(
                s.execute(
                    select(TargetCompanyModel.status, func.count())
                    .where(TargetCompanyModel.workspace_id == workspace_id)
                    .group_by(TargetCompanyModel.status)
                ).all()
            )
            by_tech = dict(
                s.execute(
                    select(TargetCompanyModel.tech_category, func.count())
                    .where(TargetCompanyModel.workspace_id == workspace_id)
                    .group_by(TargetCompanyModel.tech_category)
                ).all()
            )
        return {"total": total, "by_status": by_status, "by_tech": by_tech}

    def names(self, workspace_id: str, company_ids: list[str]) -> dict[str, str]:
        ids = list({i for i in company_ids if i})
        if not ids:
            return {}
        with self._sf() as s:
            rows = s.execute(
                select(TargetCompanyModel.id, TargetCompanyModel.name).where(
                    TargetCompanyModel.workspace_id == workspace_id,
                    TargetCompanyModel.id.in_(ids),
                )
            ).all()
        return {row_id: name for row_id, name in rows}

    def stage_counts(self, workspace_id: str) -> dict[str, int]:
        # Grouped by the raw inputs of the derivation (a handful of rows),
        # then derived in Python with the SAME rule as TargetCompany.stage —
        # the summary never loads every account with its JSON blobs. (A SQL
        # CASE with bound literals in GROUP BY is rejected by Postgres.)
        contacted = TargetCompanyModel.contacted_at.is_not(None)
        with self._sf() as s:
            rows = s.execute(
                select(
                    TargetCompanyModel.sales_stage,
                    contacted,
                    TargetCompanyModel.status,
                    func.count(),
                )
                .where(TargetCompanyModel.workspace_id == workspace_id)
                .group_by(TargetCompanyModel.sales_stage, contacted, TargetCompanyModel.status)
            ).all()
        counts = {key: 0 for key in STAGES}
        for stage, is_contacted, status, n in rows:
            key = stage or derive_stage(
                contacted_at=utcnow() if is_contacted else None, status=status
            )
            if key in counts:
                counts[key] += n
        return counts
