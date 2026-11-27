from __future__ import annotations

from fastapi import APIRouter

from ...application import progress

router = APIRouter(tags=["progress"])


@router.get("/progress/{progress_id}")
def request_progress(progress_id: str) -> dict:
    """Steps reported so far by the request the client tagged with
    ``X-Progress-Id: {progress_id}`` — polled while that request is running."""
    return {"steps": progress.steps(progress_id)}
