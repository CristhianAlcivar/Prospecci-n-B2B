"""Shared pytest fixtures. Sets a temp SQLite DB + fake providers + known
auth config BEFORE importing the app so settings pick them up."""
from __future__ import annotations

import os
import pathlib
import tempfile

ADMIN_EMAIL = "admin@test.local"
ADMIN_PASSWORD = "test-admin-pass-123"

_TMP = tempfile.mkdtemp(prefix="prospeccion_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{pathlib.Path(_TMP, 'test.db').as_posix()}"
os.environ["LLM_PROVIDER"] = "fake"
os.environ["EMBEDDING_PROVIDER"] = "fake"
os.environ["CRAWLER_PROVIDER"] = "mock"
os.environ["WHATSAPP_ENABLED"] = "false"
os.environ["COMPANY_PIPELINE_ENABLED"] = "false"  # no background scheduler in tests
os.environ["PROSPECT_SCRAPING_ENABLED"] = "false"  # no outbound scraping in tests
os.environ["COMPANY_RESEARCH_DEEP"] = "false"  # no outbound crawling in tests
os.environ["SEED_DEMO"] = "true"  # existing tests rely on seeded data
os.environ["JWT_SECRET"] = "test-secret-key-for-pytest-0123456789"
os.environ["SEED_ADMIN_EMAIL"] = ADMIN_EMAIL
os.environ["SEED_ADMIN_PASSWORD"] = ADMIN_PASSWORD
# Never reach a real provider from the test suite, whatever backend/.env holds:
# environment variables win over the .env file, and empty = not configured.
for _key in (
    "APOLLO_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "SEARCH_API_KEY",
    "ENRICHMENT_API_KEY",
    "OPENAI_BASE_URL",
    "ANTHROPIC_BASE_URL",
    "LLM_ROUTES",
    "LLM_FALLBACK",
    "APIFY_API_TOKEN",
    "SEARXNG_URL",
    "OPENSERP_URL",
):
    os.environ[_key] = ""
os.environ["ENRICHMENT_PROVIDER"] = "mock"

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def _live_app():
    """Create the app once and run its lifespan (seeds admin + demo data)."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app()
    with TestClient(app) as test_client:  # triggers lifespan -> seeds
        yield app, test_client


@pytest.fixture(scope="session")
def admin_credentials() -> tuple[str, str]:
    return ADMIN_EMAIL, ADMIN_PASSWORD


@pytest.fixture(scope="session")
def admin_token(_live_app, admin_credentials) -> str:
    _app, c = _live_app
    email, password = admin_credentials
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def client(_live_app, admin_token):
    """Authenticated client (admin). Used by the existing test suite."""
    _app, c = _live_app
    c.headers.update({"Authorization": f"Bearer {admin_token}"})
    return c


@pytest.fixture()
def anon_client(_live_app):
    """Unauthenticated client over the same live app (no Authorization header).

    The lifespan already ran via ``_live_app``, so the container is on
    ``app.state`` and requests work without re-entering the context manager.
    """
    from fastapi.testclient import TestClient

    app, _c = _live_app
    return TestClient(app)


@pytest.fixture(autouse=True)
def _no_recent_people_extractions():
    """The people agent reuses a company's extraction process-wide for a few
    minutes; tests share company names, so each one starts with none."""
    from app.application.agents import people_scrape_agent

    people_scrape_agent._CACHE.clear()
    yield
    people_scrape_agent._CACHE.clear()


@pytest.fixture(autouse=True)
def _no_real_dns(monkeypatch):
    """The SSRF guard resolves hostnames; tests must never touch real DNS.
    Every name resolves to a public documentation-range address unless a test
    overrides ``safe_http._resolve`` itself."""
    from app.infrastructure.external import safe_http

    monkeypatch.setattr(safe_http, "_resolve", lambda host: ["93.184.216.34"])
