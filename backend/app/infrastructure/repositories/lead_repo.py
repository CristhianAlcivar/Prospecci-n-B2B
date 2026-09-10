from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.lead import Lead
from ...domain.entities.lead_score import LeadScore
from ...domain.repositories.lead_repository import LeadFilter, LeadRepository
from ...domain.value_objects.enums import ScoreBand
from ..database.models import LeadEnrichmentModel, LeadModel, LeadScoreModel
from .mappers import (
    enrichment_to_model,
    lead_to_entity,
    lead_to_model,
    score_to_model,
)


class SqlLeadRepository(LeadRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    # --- writes ----------------------------------------------------
    def add(self, lead: Lead) -> Lead:
        with self._sf() as s:
            s.add(lead_to_model(lead))
            s.flush()  # ensure the parent row exists before child FKs
            if lead.enrichment is not None:
                s.add(enrichment_to_model(lead.enrichment))
            if lead.score is not None:
                s.add(score_to_model(lead.score))
            s.commit()
        return lead

    def update(self, lead: Lead) -> Lead:
        with self._sf() as s:
            row = s.get(LeadModel, lead.id)
            if row is None:
                # fall back to insert to stay idempotent
                s.add(lead_to_model(lead))
            else:
                self._apply(row, lead)
            s.flush()  # parent row must exist before child FK inserts
            # upsert enrichment (one per lead)
            if lead.enrichment is not None:
                enr_row = s.get(LeadEnrichmentModel, lead.enrichment.id)
                existing = s.scalars(
                    select(LeadEnrichmentModel).where(
                        LeadEnrichmentModel.lead_id == lead.id
                    )
                ).first()
                if existing is not None and (enr_row is None or existing.id != lead.enrichment.id):
                    s.delete(existing)
                    s.flush()
                if enr_row is None:
                    s.add(enrichment_to_model(lead.enrichment))
            # append a new score row when a fresh score was attached
            if lead.score is not None and s.get(LeadScoreModel, lead.score.id) is None:
                s.add(score_to_model(lead.score))
            s.commit()
        return lead

    @staticmethod
    def _apply(row: LeadModel, lead: Lead) -> None:
        row.full_name = lead.full_name
        row.dedup_key = lead.dedup_key
        row.linkedin_url = lead.linkedin_url
        row.headline = lead.headline
        row.company = lead.company
        row.location = lead.location
        row.status = lead.status.value
        row.pipeline_stage = lead.pipeline_stage.value
        row.relevant = lead.relevant
        row.relevance_reason = lead.relevance_reason
        row.sentiment = lead.sentiment.value if lead.sentiment else None
        row.tags = list(lead.tags)
        row.current_score = lead.score_value
        row.score_band = lead.score_band.value if lead.score_band else None
        row.updated_at = lead.updated_at
        row.last_activity_at = lead.last_activity_at

    # --- reads -----------------------------------------------------
    def get(self, lead_id: str) -> Lead | None:
        with self._sf() as s:
            row = s.get(LeadModel, lead_id)
            if row is None:
                return None
            enrichment = s.scalars(
                select(LeadEnrichmentModel).where(LeadEnrichmentModel.lead_id == lead_id)
            ).first()
            score = s.scalars(
                select(LeadScoreModel)
                .where(LeadScoreModel.lead_id == lead_id)
                .order_by(LeadScoreModel.created_at.desc())
            ).first()
            return lead_to_entity(row, enrichment, score)

    def find_by_dedup_key(self, workspace_id: str, dedup_key: str) -> Lead | None:
        with self._sf() as s:
            stmt = select(LeadModel).where(
                LeadModel.workspace_id == workspace_id,
                LeadModel.dedup_key == dedup_key,
            )
            row = s.scalars(stmt).first()
            return self.get(row.id) if row else None

    def list(self, flt: LeadFilter) -> list[Lead]:
        with self._sf() as s:
            stmt = select(LeadModel).where(LeadModel.workspace_id == flt.workspace_id)
            if flt.status is not None:
                stmt = stmt.where(LeadModel.status == flt.status.value)
            if flt.stage is not None:
                stmt = stmt.where(LeadModel.pipeline_stage == flt.stage.value)
            if flt.relevant is not None:
                stmt = stmt.where(LeadModel.relevant.is_(flt.relevant))
            if flt.min_score is not None:
                stmt = stmt.where(LeadModel.current_score >= flt.min_score)
            if flt.search:
                like = f"%{flt.search.lower()}%"
                stmt = stmt.where(
                    func.lower(LeadModel.full_name).like(like)
                    | func.lower(func.coalesce(LeadModel.company, "")).like(like)
                    | func.lower(func.coalesce(LeadModel.headline, "")).like(like)
                )
            stmt = (
                stmt.order_by(
                    LeadModel.current_score.desc().nullslast(),
                    LeadModel.created_at.desc(),
                )
                .limit(flt.limit)
                .offset(flt.offset)
            )
            return [self._row_to_summary(r) for r in s.scalars(stmt).all()]

    @staticmethod
    def _row_to_summary(row: LeadModel) -> Lead:
        """List view: uses the denormalized score (no extra queries)."""
        lead = lead_to_entity(row)
        if row.current_score is not None:
            lead.score = LeadScore(
                lead_id=row.id,
                value=row.current_score,
                band=ScoreBand(row.score_band or "cold"),
            )
        return lead

    def stats(self, workspace_id: str) -> dict:
        with self._sf() as s:
            base = select(LeadModel).where(LeadModel.workspace_id == workspace_id)
            total = s.scalar(select(func.count()).select_from(base.subquery())) or 0

            by_status = dict(
                s.execute(
                    select(LeadModel.status, func.count())
                    .where(LeadModel.workspace_id == workspace_id)
                    .group_by(LeadModel.status)
                ).all()
            )
            by_stage = dict(
                s.execute(
                    select(LeadModel.pipeline_stage, func.count())
                    .where(LeadModel.workspace_id == workspace_id)
                    .group_by(LeadModel.pipeline_stage)
                ).all()
            )
            by_band = dict(
                s.execute(
                    select(LeadModel.score_band, func.count())
                    .where(
                        LeadModel.workspace_id == workspace_id,
                        LeadModel.score_band.is_not(None),
                    )
                    .group_by(LeadModel.score_band)
                ).all()
            )
            avg_score = s.scalar(
                select(func.avg(LeadModel.current_score)).where(
                    LeadModel.workspace_id == workspace_id
                )
            )
            relevant_count = s.scalar(
                select(func.count()).where(
                    LeadModel.workspace_id == workspace_id,
                    LeadModel.relevant.is_(True),
                )
            ) or 0

        return {
            "total": total,
            "relevant": relevant_count,
            "avg_score": round(float(avg_score), 1) if avg_score is not None else 0.0,
            "by_status": by_status,
            "by_stage": by_stage,
            "by_band": by_band,
        }
