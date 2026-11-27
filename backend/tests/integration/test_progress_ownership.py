"""A progress log belongs to the user who created it."""
from __future__ import annotations


def _login(anon_client, email, password):
    r = anon_client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_progress_is_only_readable_by_its_creator(client, anon_client, admin_credentials):
    admin = _login(anon_client, *admin_credentials)
    other = {"email": "otro-progreso@test.local", "full_name": "Otro", "password": "otro-pass-123", "role": "sales"}
    assert client.post("/api/auth/users", json=other).status_code in (201, 409)
    other_h = _login(anon_client, other["email"], other["password"])

    pid = "own-test-progress-1"
    # The admin's tracked request creates the log.
    assert anon_client.get("/api/auth/me", headers={**admin, "X-Progress-Id": pid}).status_code == 200

    mine = anon_client.get(f"/api/progress/{pid}", headers=admin)
    assert mine.status_code == 200 and "steps" in mine.json()
    # Another authenticated user: 404, indistinguishable from "not there".
    assert anon_client.get(f"/api/progress/{pid}", headers=other_h).status_code == 404
    # Nor can they hijack the id by sending a request with it.
    anon_client.get("/api/auth/me", headers={**other_h, "X-Progress-Id": pid})
    assert anon_client.get(f"/api/progress/{pid}", headers=other_h).status_code == 404
    assert anon_client.get(f"/api/progress/{pid}", headers=admin).status_code == 200
    # No token: still rejected.
    assert anon_client.get(f"/api/progress/{pid}").status_code == 401
