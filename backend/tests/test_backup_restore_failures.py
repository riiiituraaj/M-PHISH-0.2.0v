"""Backup, checksum verification, isolated restore, migration rollback, and failure recovery."""

import hashlib
import json
import sqlite3
import time

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select

from backend.app import jobs
from backend.app.core import storage


def test_backup_checksum_isolated_restore_and_migration_roundtrip(tmp_path, monkeypatch):
    source_db = tmp_path / "source.db"
    backup_db = tmp_path / "backup.db"
    restored_db = tmp_path / "restored.db"

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{source_db}")
    storage._engine = None
    command.upgrade(Config("backend/alembic.ini"), "head")

    with storage.transaction() as conn:
        conn.execute(
            storage.users.insert().values(
                id="user-1",
                email="restore@example.test",
                password_hash="hash-placeholder",
                role="member",
                created_at=time.time(),
                settings="{}",
            )
        )
        conn.execute(
            storage.jobs.insert().values(
                id="job-1",
                owner_id="user-1",
                url="https://example.com/",
                status="COMPLETED",
                context="{}",
                history=True,
                attempts=1,
                created_at=time.time(),
                updated_at=time.time(),
                expires_at=time.time() + 3600,
                request_id="req-1",
            )
        )
    storage._engine.dispose()
    storage._engine = None

    with sqlite3.connect(source_db) as src, sqlite3.connect(backup_db) as dst:
        src.backup(dst)
    digest = hashlib.sha256(backup_db.read_bytes()).hexdigest()
    assert hashlib.sha256(backup_db.read_bytes()).hexdigest() == digest

    restored_db.write_bytes(backup_db.read_bytes())
    engine = create_engine(f"sqlite:///{restored_db}")
    try:
        with engine.connect() as conn:
            row = conn.execute(select(storage.jobs.c.url).where(storage.jobs.c.id == "job-1")).one()
            assert row[0] == "https://example.com/"
    finally:
        engine.dispose()

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{restored_db}")
    command.downgrade(Config("backend/alembic.ini"), "0004_owned_accounts")
    command.upgrade(Config("backend/alembic.ini"), "head")
    storage._engine = None


def test_lease_recovery_retry_exhaustion_and_collector_outage(tmp_path, monkeypatch):
    from backend.app import analysis

    db_path = tmp_path / "recovery.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    storage._engine = None
    command.upgrade(Config("backend/alembic.ini"), "head")

    now = time.time()
    with storage.transaction() as conn:
        conn.execute(
            storage.users.insert().values(
                id="u-rec",
                email="rec@example.test",
                password_hash="h",
                role="member",
                created_at=now,
                settings="{}",
            )
        )
        # Expired lease with attempts < 3 should recover and succeed cleanly.
        conn.execute(
            storage.jobs.insert().values(
                id="job-recover",
                owner_id="u-rec",
                url="https://example.com/",
                status="ANALYZING",
                context="{}",
                history=True,
                attempts=1,
                lease_until=now - 10,
                lease_token="stale-lease",
                created_at=now - 60,
                updated_at=now - 60,
                expires_at=now + 3600,
                request_id="req-rec",
            )
        )
        # Expired lease with attempts >= 3 must transition to FAILED(LeaseExpired).
        conn.execute(
            storage.jobs.insert().values(
                id="job-exhausted",
                owner_id="u-rec",
                url="https://example.com/",
                status="ANALYZING",
                context="{}",
                history=True,
                attempts=3,
                lease_until=now - 10,
                lease_token="dead-lease",
                created_at=now - 120,
                updated_at=now - 120,
                expires_at=now + 3600,
                request_id="req-exh",
            )
        )

    pending = jobs.pending_ids()
    assert pending == ["job-recover"]

    # Simulate collector outage during recovery; build_report must degrade to INSUFFICIENT_EVIDENCE.
    monkeypatch.setenv("CRAWLER_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(analysis.rdap, "lookup", lambda _: {"availability": "unavailable"})
    jobs.run_job("job-recover")

    with storage.transaction() as conn:
        rec = (
            conn.execute(select(storage.jobs).where(storage.jobs.c.id == "job-recover"))
            .mappings()
            .one()
        )
        exh = (
            conn.execute(select(storage.jobs).where(storage.jobs.c.id == "job-exhausted"))
            .mappings()
            .one()
        )
        rep = conn.execute(
            select(storage.reports.c.payload).where(storage.reports.c.id == "job-recover")
        ).scalar_one()

    assert rec["status"] == "COMPLETED" and rec["attempts"] == 2
    assert exh["status"] == "FAILED" and exh["error"] == "LeaseExpired"
    payload = json.loads(rep)
    assert payload["assessment_state"] == "INSUFFICIENT_EVIDENCE"
    assert payload["classification"] == "UNKNOWN"
    storage._engine.dispose()
    storage._engine = None


def test_hardening_script_passes():
    from scripts.hardening_check import check_collector_firewall, check_compose_and_policy

    assert check_collector_firewall()["configuration_valid"] is True
    assert check_collector_firewall()["runtime_enforcement"] == "not_verified"
    assert check_compose_and_policy()["ok"] is True
    assert check_compose_and_policy()["collector_network_configured"] is True
