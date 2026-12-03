"""Integraciones desde la vista: solo admin, secretos cifrados y enmascarados,
validación todo-o-nada, recarga en caliente y vuelta atrás."""
from __future__ import annotations

import pytest

from app.infrastructure.database.models import IntegrationSettingModel

URL = "/api/settings/integrations"
FAKE_KEY = "apollo-test-key-1234567890"


@pytest.fixture()
def clean(_live_app, client):
    """Cada prueba deja la configuración como la encontró (la app es compartida)."""
    yield
    keys = [f["key"] for f in client.get(URL).json()["fields"] if f["source"] == "vista"]
    if keys:
        client.put(URL, json={"values": {k: None for k in keys}})


def _field(body, key):
    return next(f for f in body["fields"] if f["key"] == key)


def test_requires_admin(_live_app, client, anon_client, clean):
    assert anon_client.get(URL).status_code == 401
    client.post(
        "/api/auth/users",
        json={"email": "integ-sales@test.local", "full_name": "Ventas", "password": "ventas-pass-1", "role": "sales"},
    )
    tok = anon_client.post(
        "/api/auth/login", json={"email": "integ-sales@test.local", "password": "ventas-pass-1"}
    ).json()["access_token"]
    r = anon_client.get(URL, headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403


def test_secret_is_encrypted_masked_and_applied_live(_live_app, client, clean):
    app, _c = _live_app
    before = app.state.container

    r = client.put(URL, json={"values": {"apollo_api_key": FAKE_KEY}})
    assert r.status_code == 200, r.text
    f = _field(r.json(), "apollo_api_key")
    assert f["source"] == "vista" and f["value"] == "••••7890"
    assert FAKE_KEY not in r.text  # nunca sale completa

    # Aplicado en caliente: hay un contenedor nuevo con la clave.
    now = app.state.container
    assert now is not before
    assert now.settings.apollo_api_key == FAKE_KEY
    assert now.base_settings.apollo_api_key != FAKE_KEY  # el .env no se toca

    # En la base va cifrada.
    with now.session_factory() as s:
        row = s.get(IntegrationSettingModel, "apollo_api_key")
        assert row.is_secret and FAKE_KEY not in row.value

    # Reenviar el valor enmascarado no la pisa.
    client.put(URL, json={"values": {"apollo_api_key": "••••7890"}})
    assert app.state.container.settings.apollo_api_key == FAKE_KEY

    # Vaciarla devuelve el valor del .env.
    r = client.put(URL, json={"values": {"apollo_api_key": None}})
    assert _field(r.json(), "apollo_api_key")["source"] in ("env", "ninguno")
    assert app.state.container.settings.apollo_api_key == app.state.container.base_settings.apollo_api_key


def test_invalid_value_saves_nothing(_live_app, client, clean):
    r = client.put(
        URL,
        json={"values": {"openai_base_url": "https://gw.local/v1", "llm_routes": "research=gemini:x"}},
    )
    assert r.status_code in (400, 422)
    body = client.get(URL).json()
    assert _field(body, "openai_base_url")["source"] != "vista"  # todo o nada


def test_plain_values_routes_and_bool(_live_app, client, clean):
    app, _c = _live_app
    r = client.put(
        URL,
        json={
            "values": {
                "openai_base_url": "https://gw.local/v1",
                "llm_routes": "validator=openai:gpt-test",
                "prospect_scraping_enabled": False,
            }
        },
    )
    assert r.status_code == 200, r.text
    s = app.state.container.settings
    assert s.openai_base_url == "https://gw.local/v1"
    assert s.llm_routes == "validator=openai:gpt-test"
    assert s.prospect_scraping_enabled is False
    assert _field(r.json(), "openai_base_url")["value"] == "https://gw.local/v1"  # no es secreto
    assert "routes" in r.json()["llm"]


def test_unknown_key_is_rejected(_live_app, client, clean):
    r = client.put(URL, json={"values": {"database_url": "sqlite:///x.db"}})
    assert r.status_code in (400, 422)


def test_connection_test_without_key_explains(_live_app, client, clean):
    r = client.post(f"{URL}/apollo/test")
    assert r.status_code == 200
    body = r.json()
    if not app_has_apollo_key(_live_app):
        assert body["ok"] is False and "Falta" in body["message"]
    assert client.post(f"{URL}/nope/test").status_code in (400, 422)


def test_config_that_cannot_boot_is_rolled_back(_live_app, client, clean, monkeypatch):
    app, _c = _live_app
    from app.interfaces.api import integrations as api

    before = app.state.container

    class _Boom:
        def __init__(self, *a, **k):
            raise RuntimeError("LLM simulado rechazado")

    monkeypatch.setattr(api, "Container", _Boom)
    r = client.put(URL, json={"values": {"llm_model": "modelo-que-rompe"}})
    assert r.status_code in (400, 422)
    assert "no arranca" in r.text
    assert app.state.container is before  # sigue la configuración anterior
    monkeypatch.undo()
    assert _field(client.get(URL).json(), "llm_model")["source"] != "vista"


def app_has_apollo_key(live):
    app, _c = live
    return bool((app.state.container.settings.apollo_api_key or "").strip())


def test_apify_is_configurable_from_the_view(_live_app, client, clean):
    """Token cifrado y aplicado en caliente: el mapa de decisores pasa a buscar
    en LinkedIn sin tocar el .env."""
    app, _c = _live_app
    body = client.get(URL).json()
    assert any(g["key"] == "apify" and g["test"] == "apify" for g in body["groups"])

    token = "apify_api_test_token_0123456789"
    r = client.put(URL, json={"values": {"apify_api_token": token, "apify_max_profiles": "5"}})
    assert r.status_code == 200, r.text
    assert token not in r.text
    assert _field(r.json(), "apify_max_profiles")["value"] == "5"
    s = app.state.container.settings
    assert s.apify_api_token == token and s.apify_max_profiles == 5
    assert app.state.container.company_enrichment._linkedin is not None

    bad = client.put(URL, json={"values": {"apify_max_profiles": "500"}})
    assert bad.status_code in (400, 422)


def test_serper_searxng_and_openserp_are_configurable_from_the_view(
    _live_app, client, clean, monkeypatch
):
    """La clave de Serper se cambia desde la vista como las de OpenAI/Claude:
    cifrada, enmascarada y aplicada en caliente a la búsqueda web."""
    app, _c = _live_app
    body = client.get(URL).json()
    tests = {g["key"]: g["test"] for g in body["groups"]}
    assert tests["serper"] == "serper" and tests["searxng"] == "searxng"
    assert tests["openserp"] == "openserp"
    assert _field(body, "search_api_key")["group"] == "serper"
    assert _field(body, "search_api_key")["kind"] == "secret"

    key = "serper-test-key-0123456789abcdef"
    r = client.put(
        URL,
        json={"values": {
            "search_api_key": key,
            "search_api_provider": "serper",
            "searxng_url": "http://searxng.test:8080",
        }},
    )
    assert r.status_code == 200, r.text
    assert key not in r.text
    assert _field(r.json(), "search_api_key")["value"].startswith("••••")
    s = app.state.container.settings
    assert s.search_api_key == key and s.searxng_url == "http://searxng.test:8080"
    # La cadena nueva ya está en servicio: SearXNG delante de Serper.
    from app.infrastructure.external.searxng_search import ChainedSearch, SearxngSearch

    chain = app.state.container.search_ladder._search_api
    assert isinstance(chain, ChainedSearch) and isinstance(chain._primary, SearxngSearch)

    # «Probar conexión» acepta los tres (simulado: nunca sale a la red).
    from app.infrastructure.external.provider_health import HealthResult
    from app.interfaces.api import integrations as api

    asked = []
    monkeypatch.setattr(api, "check", lambda p, _s: asked.append(p) or HealthResult(True, "ok", 200))
    for provider in ("serper", "searxng", "openserp"):
        r = client.post(f"{URL}/{provider}/test")
        assert r.status_code == 200 and r.json()["ok"], r.text
    assert asked == ["serper", "searxng", "openserp"]
