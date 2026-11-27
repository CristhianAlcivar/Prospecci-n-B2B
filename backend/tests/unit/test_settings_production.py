"""Production start-up guards."""
from __future__ import annotations

import pytest

from app.config.settings import Settings

_STRONG = {"jwt_secret": "x" * 40, "seed_admin_password": "una-clave-larga-y-unica-9"}


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    # conftest exports test credentials; these tests exercise the defaults.
    for var in ("JWT_SECRET", "SEED_ADMIN_PASSWORD", "DEBUG", "ENVIRONMENT"):
        monkeypatch.delenv(var, raising=False)


def _s(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_production_rejects_default_seed_admin_password():
    with pytest.raises(ValueError, match="SEED_ADMIN_PASSWORD"):
        _s(environment="production", jwt_secret="x" * 40)  # default password
    with pytest.raises(ValueError, match="SEED_ADMIN_PASSWORD"):
        _s(environment="production", jwt_secret="x" * 40, seed_admin_password="changeme123")


def test_production_still_rejects_default_jwt_secret():
    with pytest.raises(ValueError, match="JWT_SECRET"):
        _s(environment="production", seed_admin_password="una-clave-larga-y-unica-9")


def test_production_forces_debug_off():
    s = _s(environment="production", debug=True, **_STRONG)
    assert s.debug is False


def test_non_production_keeps_defaults():
    s = _s(environment="local")
    assert s.seed_admin_password == "changeme123" and s.debug is True
