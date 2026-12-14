"""Disposable loopback PostgreSQL and Redis integration. No existing service is used."""

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import psycopg
from redis import Redis
from redis.exceptions import ConnectionError as RedisUnavailable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RESULT = ROOT / "artifacts/verification/services.json"
HOST = "127.0.0.1"
WEB = "https://dashboard.example"
API = "/api/v1"
JOBS = API + "/investigations"
checks = []
measurements = {}


def port():
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def run(*args, **options):
    return subprocess.run(args, check=True, timeout=60, cwd=ROOT, **options)


@contextmanager
def postgres(folder):
    for key in list(os.environ):
        if key.startswith("PG"):
            os.environ.pop(key)
    password = secrets.token_hex(28)
    password_file = folder / "initial"
    password_file.write_text(password + "\n", encoding="ascii")
    password_file.chmod(0o600)
    cluster = folder / "cluster"
    run(
        "initdb",
        "-D",
        cluster,
        "-U",
        "fixture",
        "-A",
        "scram-sha-256",
        "--pwfile",
        password_file,
        "--no-locale",
        "--encoding=UTF8",
        stdout=subprocess.DEVNULL,
    )
    password_file.unlink()
    number = port()
    options = f"-h {HOST} -p {number}"
    if sys.platform != "win32":
        options += " -k ''"
    run("pg_ctl", "-D", cluster, "-l", folder / "pg.log", "-o", options, "-w", "start")
    try:
        os.environ.update(
            PGHOST=HOST,
            PGPORT=str(number),
            PGUSER="fixture",
            PGPASSWORD=password,
            PGDATABASE="postgres",
            PGCONNECT_TIMEOUT="3",
        )
        with psycopg.connect(autocommit=True) as conn:
            measurements["postgres"] = conn.execute("show server_version").fetchone()[0]
            for name in ("original", "restored"):
                conn.execute("CREATE DATABASE " + name)
        os.environ["DATABASE_URL"] = f"postgresql+psycopg://fixture@{HOST}:{number}/original"
        yield
    finally:
        run("pg_ctl", "-D", cluster, "-m", "fast", "-w", "stop")


@contextmanager
def cache(folder, number, password):
    config = folder / "fixture.conf"
    config.write_text(
        f'bind {HOST}\nport {number}\nrequirepass {password}\nsave ""\nappendonly no\n'
    )
    config.chmod(0o600)
    proc = subprocess.Popen(["redis-server", config.name], cwd=folder, stdout=subprocess.DEVNULL)
    try:
        with Redis.from_url(
            os.environ["REDIS_URL"], socket_connect_timeout=1, socket_timeout=2
        ) as client:
            for _ in range(80):
                if proc.poll() is not None:
                    raise RuntimeError("Fixture queue stopped before startup")
                try:
                    if client.ping():
                        break
                except RedisUnavailable:
                    time.sleep(0.08)
            else:
                raise RuntimeError("Fixture queue did not start")
            measurements["redis"] = client.info("server")["redis_version"]
            yield client
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=12)


def migrate(direction, revision):
    run(sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", direction, revision)


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    for binary in ("pg_ctl", "initdb", "pg_dump", "pg_restore", "redis-server"):
        if not shutil.which(binary):
            raise SystemExit(f"Add {binary} to the test PATH")
    for key in ("CRAWLER_URL", "ML_ARTIFACT_PATH", "GROQ_API_KEY", "M_PHISH_API_KEY"):
        os.environ.pop(key, None)
    os.environ.update(
        APP_ENV="production",
        WEB_ORIGINS=WEB,
        EXTENSION_IDS="a" * 32,
        ALLOW_REGISTRATION="true",
        AI_PROVIDER="fallback",
        LOG_LEVEL="WARNING",
    )
    scratch = ROOT / ".test-tmp"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="stack-") as temp, postgres(Path(temp)):
        number, password = port(), secrets.token_hex(28)
        os.environ["REDIS_URL"] = f"redis://:{password}@{HOST}:{number}/0"
        migrate("upgrade", "head")
        exercise(Path(temp), number, password)


def exercise(folder, number, password):
    from fastapi.testclient import TestClient
    from rq import Queue, SimpleWorker
    from sqlalchemy import delete, select, update

    from backend.app import jobs as work
    from backend.app.core import storage as db
    from backend.app.main import app

    def register(name):
        client = TestClient(app, base_url="https://api.example", headers={"Origin": WEB})
        response = client.post(
            API + "/auth/register",
            json={"email": name + "@example.test", "password": secrets.token_hex(16)},
        )
        assert response.status_code == 200
        assert "Secure" in response.headers["set-cookie"]
        return client

    def submit(client):
        return client.post(JOBS, json={"url": "https://example.com/fixture?private=removed"})

    def simultaneous(functions):
        start = Barrier(len(functions))

        def one(fn):
            start.wait(timeout=10)
            return fn()

        with ThreadPoolExecutor(max_workers=len(functions)) as pool:
            return list(pool.map(one, functions))

    def check_dispatcher(queue):
        # Match both Compose files, including Python's __main__ handling.
        proc = subprocess.Popen([sys.executable, "-m", "backend.app.jobs"], cwd=ROOT)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Dispatcher stopped unexpectedly")
                if queue.count == 4:
                    assert all(job.func_name == "backend.app.jobs.run_job" for job in queue.jobs)
                    return
                time.sleep(0.1)
            raise AssertionError("Compose dispatcher entrypoint did not enqueue four jobs")
        finally:
            proc.terminate()
            proc.wait(timeout=10)

    def consume(connection):
        queue = Queue("investigations", connection=connection)
        worker = SimpleWorker([queue], connection=connection)
        assert worker.work(burst=True, logging_level="ERROR")
        assert queue.count == 0 and worker.failed_job_count == 0

    with TestClient(app, base_url="https://api.example") as probe:
        a, b, c = register("one"), register("two"), register("three")
        checks.append("migrations 0001 to 0005, production startup and Secure account cookies")
        with cache(folder, number, password) as connection:
            assert probe.get(API + "/ready").json()["data"]["queue"] == "available"
            begin = time.perf_counter()
            responses = simultaneous([lambda: submit(a)] * 12)
            measurements["twelve_concurrent_requests_ms"] = round(
                (time.perf_counter() - begin) * 1000, 1
            )
            assert sorted(r.status_code for r in responses) == [200] * 3 + [429] * 9
            ids = [r.json()["data"]["id"] for r in responses if r.status_code == 200]
            checks.append(
                "twelve concurrent creates for one account admitted three and rejected nine"
            )
            first = JOBS + "/" + ids[0]
            assert b.get(first).status_code == 404
            assert a.post(first + "/cancel").status_code == 200
            responses = simultaneous([lambda: submit(a), lambda: a.post(first + "/retry")])
            assert sorted(r.status_code for r in responses) == [200, 429]
            checks.append("retry and creation compete for one remaining account slot")
            with db.transaction() as conn:
                template = dict(
                    conn.execute(select(db.jobs).where(db.jobs.c.status == "QUEUED").limit(1))
                    .mappings()
                    .one()
                )
                placeholders = [dict(template, id=str(uuid4())) for _ in range(196)]
                conn.execute(db.jobs.insert(), placeholders)
            responses = simultaneous([lambda: submit(b), lambda: submit(c)])
            assert sorted(r.status_code for r in responses) == [200, 429]
            with db.transaction() as conn:
                conn.execute(
                    delete(db.jobs).where(db.jobs.c.id.in_([p["id"] for p in placeholders]))
                )
            checks.append(
                "two accounts competing at 199 active jobs admitted exactly one with synthetic backlog"
            )
            queue = Queue("investigations", connection=connection)
            check_dispatcher(queue)
            checks.append("Compose dispatcher entrypoint enqueues importable jobs")
            work.dispatch_once()
            assert queue.count == 4
            checks.append("dispatch is idempotent while jobs are queued")
        assert probe.get(API + "/ready").status_code == 503
        checks.append("readiness reports queue outage")
        with cache(folder, number, password) as connection:
            queue = Queue("investigations", connection=connection)
            assert queue.count == 0
            with db.transaction() as conn:
                conn.execute(
                    update(db.jobs)
                    .where(db.jobs.c.id == ids[1])
                    .values(
                        status="ANALYZING",
                        lease_until=time.time() - 1,
                        lease_token=str(uuid4()),
                        attempts=1,
                    )
                )
            started = time.perf_counter()
            work.dispatch_once()
            assert queue.count == 4
            consume(connection)
            measurements["redis_replay_four_jobs_ms"] = round(
                (time.perf_counter() - started) * 1000, 1
            )
            recovered = JOBS + "/" + ids[1]
            assert a.get(recovered).json()["data"]["status"] == "COMPLETED"
            assert b.get(recovered + "/report").status_code == 404
            work.run_job(ids[1])
            with db.transaction() as conn:
                assert len(conn.execute(select(db.reports.c.id)).all()) == 4
                assert (
                    conn.execute(
                        select(db.jobs.c.attempts).where(db.jobs.c.id == ids[1])
                    ).scalar_one()
                    == 2
                )
            checks.append(
                "empty Redis restart, expired lease replay through RQ and duplicate delivery"
            )
            assert a.patch(API + "/settings", json={"history_enabled": False}).status_code == 200
            hidden = submit(a).json()["data"]["id"]
            cancelled = submit(a).json()["data"]["id"]
            work.dispatch_once()
            assert a.post(JOBS + "/" + cancelled + "/cancel").status_code == 200
            consume(connection)
            assert a.get(JOBS + "/" + cancelled).json()["data"]["status"] == "CANCELLED"
            assert a.get(JOBS + "/" + hidden).json()["data"]["status"] == "COMPLETED"
            assert hidden not in a.get(JOBS).text
            with db.transaction() as conn:
                conn.execute(
                    update(db.jobs).where(db.jobs.c.id == hidden).values(expires_at=time.time() - 1)
                )
            assert db.purge_expired() == 1
            with db.transaction() as conn:
                assert not conn.execute(
                    select(db.reports.c.id).where(db.reports.c.id.in_([hidden, cancelled]))
                ).first()
            checks.append("cancellation after dispatch, hidden history and job/report expiry")
            pending = submit(a).json()["data"]["id"]
            snapshot = folder / "fixture.dump"
            started = time.perf_counter()
            run("pg_dump", "--format=custom", "--file", snapshot, "original")
            measurements["backup_ms"] = round((time.perf_counter() - started) * 1000, 1)
            started = time.perf_counter()
            run(
                "pg_restore",
                "--no-owner",
                "--exit-on-error",
                "--single-transaction",
                "--dbname=restored",
                snapshot,
            )
            measurements["restore_ms"] = round((time.perf_counter() - started) * 1000, 1)
            db.engine().dispose()
            db._engine = None
            os.environ["DATABASE_URL"] = (
                os.environ["DATABASE_URL"].removesuffix("original") + "restored"
            )
            with db.transaction() as conn:
                assert conn.exec_driver_sql("SELECT current_database()").scalar_one() == "restored"
                assert len(conn.execute(select(db.reports.c.id)).all()) == 4
                assert (
                    conn.execute(
                        select(db.jobs.c.status).where(db.jobs.c.id == pending)
                    ).scalar_one()
                    == "QUEUED"
                )
                owner = conn.execute(
                    select(db.users.c.id).where(db.users.c.email == "one@example.test")
                ).scalar_one()
                assert db.owned_job(conn, ids[1], owner)
                for table in (db.sessions, db.grants, db.pairs):
                    conn.execute(delete(table))
            assert a.get(API + "/auth/session").status_code == 401
            checks.append(
                "custom backup restored into a new database, ownership and restored session invalidation"
            )
            migrate("downgrade", "0004_owned_accounts")
            migrate("upgrade", "head")
            work.dispatch_once()
            consume(connection)
            with db.transaction() as conn:
                assert db.owned_job(conn, pending, owner)["status"] == "COMPLETED"
                assert (
                    conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
                    == "0005_extension_grants"
                )
            checks.append(
                "revision 0005 rollback and reapply on isolated restore with outbox recovery"
            )
            d = register("four")
            submitted = submit(d).json()["data"]["id"]
            work.dispatch_once()
            assert d.delete(API + "/auth/account").status_code == 200
            consume(connection)
            with db.transaction() as conn:
                assert not conn.execute(select(db.jobs).where(db.jobs.c.id == submitted)).first()
                assert not conn.execute(
                    select(db.reports).where(db.reports.c.id == submitted)
                ).first()
            checks.append("deletion before RQ delivery cannot recreate a job or report")
    db.engine().dispose()


if __name__ == "__main__":
    completed = False
    try:
        main()
        completed = True
    finally:
        result = {
            "completed": completed,
            "recorded_at": datetime.now(UTC).isoformat(),
            "scope": "Loopback, temporary PostgreSQL and Redis, FastAPI TestClient, RQ SimpleWorker, synthetic fixture, no external collection",
            "platform": sys.platform,
            "checks": checks,
            "measurements": measurements,
        }
        RESULT.parent.mkdir(parents=True, exist_ok=True)
        RESULT.write_text(json.dumps(result, indent=2))
        print(json.dumps(result, indent=2))
