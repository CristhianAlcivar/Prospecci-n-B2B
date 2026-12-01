"""FastAPI entrypoint. Thin: builds the app, wires CORS, error handlers
and routers. All business logic lives behind the use cases."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .application import progress
from .config.settings import get_settings
from .container import Container
from .infrastructure.scheduler import run_pipeline_scheduler
from .interfaces.api.errors import register_exception_handlers
from .interfaces.api.router import api_router

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    container = Container(settings)
    container.seed_admin()
    container.seed_interest_filter()
    if settings.seed_demo:
        container.seed_demo()
    app.state.container = container

    # Weekly company-qualification pipeline (in-app scheduler).
    scheduler_task = None
    if settings.company_pipeline_enabled:
        # Reads app.state.container each tick: a change saved from the view
        # (new keys, new models) reaches the weekly pipeline too.
        scheduler_task = asyncio.create_task(
            run_pipeline_scheduler(lambda: app.state.container)
        )

    yield

    if scheduler_task is not None:
        scheduler_task.cancel()
        with suppress(asyncio.CancelledError):
            await scheduler_task


def _token_subject(request: Request) -> str | None:
    """User id of the request's bearer token, or None if absent/invalid."""
    auth = request.headers.get("authorization") or ""
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    container = getattr(request.app.state, "container", None)
    if container is None:
        return None
    try:
        return container.token_service.verify(token.strip()).get("sub")
    except Exception:
        return None


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Plataforma de prospección B2B (Clean Architecture + LangGraph + RAG).",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)

    @app.middleware("http")
    async def track_progress(request: Request, call_next):
        # A client that wants to watch a slow request names it; whatever the
        # agents report meanwhile is readable at /progress/{id}.
        # The log is bound to the user who creates it (taken from the bearer
        # token; no valid token -> untracked), so only they can read it.
        progress_id = request.headers.get("x-progress-id")
        owner = _token_subject(request) if progress_id else None
        with progress.track(progress_id if owner else None, owner):
            return await call_next(request)

    app.include_router(api_router, prefix=settings.api_prefix)

    @app.get("/", tags=["meta"])
    def root() -> dict:
        return {
            "name": settings.app_name,
            "docs": "/docs",
            "api": settings.api_prefix,
            "health": f"{settings.api_prefix}/health",
        }

    return app


app = create_app()
