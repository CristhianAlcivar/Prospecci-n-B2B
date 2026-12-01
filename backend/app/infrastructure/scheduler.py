"""In-app weekly scheduler for the company-qualification pipeline.

No external dependency: a single asyncio background task (started in the
FastAPI lifespan) re-checks hourly and runs the pipeline for each workspace
whose enabled interest filter is due (default every 7 days). The pipeline is
synchronous and does network IO, so each run is offloaded with
``asyncio.to_thread`` to keep the event loop responsive.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from ..domain.clock import utcnow

logger = logging.getLogger("prospeccion.scheduler")

_WORKFLOW = "CompanyQualificationGraph"
_CHECK_EVERY_SECONDS = 3600  # hourly; the per-workspace interval gates real runs


def is_due(last_run: datetime | None, now: datetime, interval_days: int) -> bool:
    """True if a workspace's last scheduled run is older than the interval."""
    if last_run is None:
        return True
    if last_run.tzinfo is None:  # SQLite may hand back naive datetimes
        last_run = last_run.replace(tzinfo=timezone.utc)
    return (now - last_run) >= timedelta(days=interval_days)


def _last_scheduled_run(container, workspace_id: str) -> datetime | None:
    # runs_repo.list returns newest-first.
    for run in container.runs_repo.list(workspace_id, limit=50):
        if run.workflow == _WORKFLOW and run.trigger == "scheduled":
            return run.created_at
    return None


def run_due_workspaces(container) -> int:
    """Run the pipeline for every enabled workspace that is due. Sync."""
    s = container.settings
    ran = 0
    for flt in container.interest_filters_repo.list_enabled():
        if is_due(_last_scheduled_run(container, flt.workspace_id), utcnow(), s.company_pipeline_interval_days):
            logger.info("Weekly company pipeline due for workspace %s", flt.workspace_id)
            container.run_company_pipeline_uc.execute_for_workspace(
                flt.workspace_id,
                trigger="scheduled",
                max_companies=s.company_pipeline_max_companies,
            )
            # Surface a fresh batch of registry companies (different each week).
            try:
                container.discover_from_registry_uc.execute(flt.workspace_id)
            except Exception:  # pragma: no cover - best-effort, never break the tick
                logger.exception("registry discovery failed for %s", flt.workspace_id)
            # Leave the accounts 'ready to converse': briefs + band snapshots.
            try:
                container.prepare_accounts_uc.execute(flt.workspace_id)
            except Exception:  # pragma: no cover - best-effort, never break the tick
                logger.exception("account preparation failed for %s", flt.workspace_id)
            ran += 1
    return ran


async def run_pipeline_scheduler(container) -> None:
    """``container`` is the Container or a zero-arg callable returning the
    current one (the app swaps it when integrations change in the view)."""
    current = container if callable(container) else (lambda: container)
    logger.info(
        "Company pipeline scheduler started (interval=%sd).",
        current().settings.company_pipeline_interval_days,
    )
    while True:
        try:
            await asyncio.to_thread(run_due_workspaces, current())
        except asyncio.CancelledError:
            raise
        except Exception:  # pragma: no cover - keep the loop alive on any error
            logger.exception("pipeline scheduler tick failed")
        await asyncio.sleep(_CHECK_EVERY_SECONDS)
