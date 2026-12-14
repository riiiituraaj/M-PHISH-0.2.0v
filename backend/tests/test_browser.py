import time

from fastapi.testclient import TestClient
from sqlalchemy import update

from backend.app.core.browser import challenge
from backend.app.core.storage import grants, sessions, transaction
from backend.app.main import app

eid = "a" * 32
prefix = "/api/v1/browser/"
base = {
    "extension_id": eid,
    "state": "s" * 43,
    "redirect_uri": f"https://{eid}.chromiumapp.org/connected",
}
approval = base | {"code_challenge": challenge("v" * 43), "code_challenge_method": "S256"}


def browser():
    return TestClient(app, headers={"Origin": "chrome-extension://" + eid})


def approve(web):
    response = web.post(prefix + "authorize", json=approval)
    assert response.status_code == 200, response.text
    return base | {"code": response.json()["data"]["code"], "code_verifier": "v" * 43}


def test_callback_and_binding(signed):
    ext = browser()
    for changes in [
        {"redirect_uri": base["redirect_uri"] + "/more"},
        {"extension_id": "b" * 32},
        {"code_challenge_method": "plain"},
    ]:
        assert signed.post(prefix + "authorize", json=approval | changes).status_code in (403, 422)
    payload = approve(signed)
    for changes in [
        {"state": "x" * 43},
        {"code_verifier": "y" * 43},
        {"redirect_uri": base["redirect_uri"] + "?x"},
    ]:
        assert ext.post(prefix + "exchange", json=payload | changes).status_code in (401, 403)
    assert signed.post(prefix + "exchange", json=payload).status_code == 403
    assert ext.post(prefix + "exchange", json=payload).status_code == 200
    assert ext.post(prefix + "exchange", json=payload).status_code == 401
    payload = approve(signed)
    with transaction() as conn:
        conn.execute(update(grants).values(expires_at=time.time() - 1))
    assert ext.post(prefix + "exchange", json=payload).status_code == 401


def test_browser_rotation_scope_and_reuse(signed):
    ext = browser()
    data = ext.post(prefix + "exchange", json=approve(signed)).json()["data"]
    ext.headers["Authorization"] = "Bearer " + data["access_token"]
    assert ext.get("/api/v1/settings").status_code == 403
    assert ext.delete("/api/v1/auth/account").status_code == 403
    assert ext.post(prefix + "authorize", json=approval).status_code == 403
    assert ext.post("/api/v1/quick-check", json={"url": "https://example.com"}).status_code == 200
    with transaction() as conn:
        conn.execute(update(sessions).where(sessions.c.kind == "extension").values(expires_at=1))
    assert ext.get("/api/v1/auth/session").status_code == 401
    rotation = {"extension_id": eid, "refresh_token": data["refresh_token"]}
    current = ext.post(prefix + "renew", json=rotation).json()["data"]
    assert current["audience"] == eid and current["refresh_token"] != rotation["refresh_token"]
    ext.headers["Authorization"] = "Bearer " + current["access_token"]
    assert ext.get("/api/v1/auth/session").status_code == 200
    assert ext.post(prefix + "renew", json=rotation).status_code == 401
    assert ext.get("/api/v1/auth/session").status_code == 401
    assert not signed.get(prefix + "connections").json()["data"]["authorized"]


def test_revocation_and_deletion(signed):
    for action in ("disconnect", "connections", "logout", "account"):
        ext = browser()
        data = ext.post(prefix + "exchange", json=approve(signed)).json()["data"]
        ext.headers["Authorization"] = "Bearer " + data["access_token"]
        rotation = {"extension_id": eid, "refresh_token": data["refresh_token"]}
        assert signed.get(prefix + "connections").json()["data"]["authorized"]
        if action == "disconnect":
            assert ext.post(prefix + action, json=rotation).status_code == 200
        elif action == "connections":
            assert signed.delete(prefix + action).status_code == 200
        elif action == "logout":
            assert signed.post("/api/v1/auth/logout").status_code == 200
            assert (
                signed.post(
                    "/api/v1/auth/login",
                    json={"email": "owner@example.test", "password": "test-password-only-123"},
                ).status_code
                == 200
            )
        else:
            assert signed.delete("/api/v1/auth/account").status_code == 200
        assert ext.get("/api/v1/auth/session").status_code == 401
        assert ext.post(prefix + "renew", json=rotation).status_code == 401


def test_retry_respects_capacity(signed):
    def enqueue():
        return signed.post("/api/v1/investigations", json={"url": "https://example.com"}).json()[
            "data"
        ]["id"]

    job = "/api/v1/investigations/" + enqueue()
    signed.post(job + "/cancel")
    for _ in range(3):
        enqueue()
    assert signed.post(job + "/retry").status_code == 429


def test_readiness_without_private_diagnostics(client, monkeypatch):
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert client.get("/api/v1/ready").json()["data"] == {
        "database": "available",
        "queue": "unconfigured",
    }
    monkeypatch.setenv("REDIS_URL", "rediss://example.invalid")
    monkeypatch.setattr("redis.Redis.ping", lambda *_: False)
    unavailable = client.get("/api/v1/ready")
    assert unavailable.status_code == 503 and "example.invalid" not in unavailable.text
