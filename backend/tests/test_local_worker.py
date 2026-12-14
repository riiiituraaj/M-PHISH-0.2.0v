"""Checks use disposable SQLite, without Redis, port binding or external services."""

import time

from fastapi.testclient import TestClient

from backend.app.core.storage import jobs, transaction
from backend.app.jobs import pending_ids
from backend.app.local_worker import enabled
from backend.app.main import app


def wait_until(probe, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if probe():
            return
        time.sleep(0.1)
    raise AssertionError("Local queue did not recover before the deadline")


def test_automatic_worker_recovers_and_persists(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("LOCAL_WORKER", raising=False)
    monkeypatch.setenv("DOMAIN_AGE_LOOKUP", "false")
    with TestClient(app, headers={"Origin": "http://localhost:3000"}) as client:
        old = app.state.local_worker
        wait_until(old.ready)
        ready = client.get("/api/v1/ready").json()["data"]
        assert ready == {"database": "available", "queue": "available", "worker": "local"}
        response = client.post(
            "/api/v1/auth/register",
            json={"email": "worker@example.test", "password": "queue-only-test-42"},
        )
        assert response.status_code == 200
        old.process.terminate()
        old.process.join(3)
        job = client.post(
            "/api/v1/investigations", json={"url": "https://example.test/ignored"}
        ).json()["data"]
        assert job["status"] == "QUEUED"
        wait_until(lambda: app.state.local_worker is not old and app.state.local_worker.ready())
        new = app.state.local_worker
        endpoint = "/api/v1/investigations/" + job["id"]
        wait_until(lambda: client.get(endpoint).json()["data"]["status"] == "COMPLETED")
        assert client.get(endpoint + "/report").json()["data"]["url"] == "https://example.test/"
        assert client.get("/api/v1/investigations").json()["data"][0]["status"] == "COMPLETED"
    assert not new.process.is_alive()


def test_local_defaults_and_exclusions(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("REDIS_URL", raising=False)
    assert not enabled()
    monkeypatch.setenv("LOCAL_WORKER", "auto")
    assert enabled()
    for env in ("test", "staging", "production"):
        monkeypatch.setenv("APP_ENV", env)
        assert not enabled()
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("REDIS_URL", "redis://localhost")
    assert not enabled()
    monkeypatch.delenv("REDIS_URL")
    for url in ("sqlite:///:memory:", "postgresql://db.example/sample"):
        monkeypatch.setenv("DATABASE_URL", url)
        assert not enabled()


def test_exhausted_lease_does_not_clog_queue(signed):
    job = signed.post("/api/v1/investigations", json={"url": "https://example.test/"}).json()[
        "data"
    ]
    with transaction() as conn:
        conn.execute(
            jobs.update()
            .where(jobs.c.id == job["id"])
            .values(status="ANALYZING", attempts=3, lease_until=time.time() - 1)
        )
    assert job["id"] not in pending_ids()
    endpoint = "/api/v1/investigations/" + job["id"]
    assert signed.get(endpoint).json()["data"]["status"] == "FAILED"
    assert signed.post(endpoint + "/retry").status_code == 200
    assert signed.get(endpoint).json()["data"]["error"] is None
    assert pending_ids() == [job["id"]]
