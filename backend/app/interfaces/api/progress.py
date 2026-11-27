from __future__ import annotations

from fastapi import APIRouter, Depends

from ...application import progress
from ...application.errors import NotFoundError
from ...domain.entities.user import User
from .deps import get_current_user

router = APIRouter(tags=["progress"])


@router.get("/progress/{progress_id}")
def request_progress(progress_id: str, user: User = Depends(get_current_user)) -> dict:
    """Steps reported so far by the request the client tagged with
    ``X-Progress-Id: {progress_id}`` — polled while that request is running.
    Only the user who created the log can read it; anyone else gets a 404."""
    found = progress.steps_for(progress_id, user.id)
    if found is None:
        raise NotFoundError("Progreso no encontrado")
    return {"steps": found}
