"""Cifrado y superposición de integraciones (sin base de datos)."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.application.errors import ValidationError
from app.application.integrations import apply_overrides, mask, normalize
from app.application.ports.integration_settings import StoredSetting
from app.config.settings import Settings
from app.infrastructure.security.secret_box import SecretBox


def test_secret_box_roundtrip_and_wrong_key():
    box = SecretBox("clave-a")
    token = box.encrypt("sk-secreto")
    assert "sk-secreto" not in token
    assert box.decrypt(token) == "sk-secreto"
    assert SecretBox("clave-b").decrypt(token) is None  # cambió la clave → None, no excepción


def test_mask_never_reveals_short_values():
    assert mask("clave-de-ejemplo-ABCD") == "••••ABCD"
    assert mask("corta") == "••••"
    assert mask(None) is None


@pytest.mark.parametrize(
    "key,raw,expected",
    [
        ("prospect_scraping_enabled", "sí", "true"),
        ("prospect_scraping_enabled", False, "false"),
        ("openai_base_url", " https://gw/v1 ", "https://gw/v1"),
        ("llm_provider", "anthropic", "anthropic"),
        ("apollo_api_key", "", None),
    ],
)
def test_normalize_valid(key, raw, expected):
    assert normalize(key, raw) == expected


@pytest.mark.parametrize(
    "key,raw",
    [
        ("llm_provider", "gemini"),
        ("openai_base_url", "gw.local"),
        ("llm_routes", "nadie=openai:x"),
        ("llm_fallback", "openai"),
        ("jwt_secret", "x"),
    ],
)
def test_normalize_rejects(key, raw):
    with pytest.raises(ValidationError):
        normalize(key, raw)


class _Store:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        now = datetime.now(timezone.utc)
        return {k: StoredSetting(k, v, False, now, "admin") for k, v in self.rows.items()}


def test_overrides_win_and_unreadable_values_fall_back_to_env():
    base = Settings(_env_file=None, apollo_api_key="del-env", llm_model="env-model")
    out = apply_overrides(
        base,
        _Store({"llm_model": "vista-model", "apollo_api_key": None, "prospect_scraping_enabled": "false"}),
    )
    assert out.llm_model == "vista-model"
    assert out.apollo_api_key == "del-env"  # no se pudo descifrar → .env
    assert out.prospect_scraping_enabled is False
    assert base.llm_model == "env-model"  # la base no se muta


def test_int_field_is_validated_and_typed():
    from app.application.integrations import as_setting

    assert normalize("apify_max_profiles", " 25 ") == "25"
    assert as_setting("apify_max_profiles", "25") == 25
    for bad in ("0", "101", "diez", "2.5"):
        with pytest.raises(ValidationError):
            normalize("apify_max_profiles", bad)


def test_apify_fields_are_configurable_from_the_view():
    from app.application.integrations import BY_KEY, GROUPS

    assert BY_KEY["apify_api_token"].kind == "secret"
    assert {"apify_api_token", "apify_linkedin_actor", "apify_max_profiles"} <= set(BY_KEY)
    assert next(g for g in GROUPS if g.key == "apify").test == "apify"
