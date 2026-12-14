"""A disposable networked rehearsal with PostgreSQL, Redis, API, Next and RQ SimpleWorker."""

import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import psutil
from browser_check import API, API_PORT, ROOT, WEB, WEB_PORT, server
from service_check import cache, migrate, port, postgres


@contextmanager
def background(cmd):
    proc = subprocess.Popen(
        [sys.executable, *cmd], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        yield
    finally:
        proc.terminate()
        proc.wait(timeout=10)


@contextmanager
def observe(work, output):
    # The disposable pg_ctl process has already exited. Include its detached server.
    db_pid = int((work / "cluster/postmaster.pid").read_text().splitlines()[0])
    own = psutil.Process()
    db = psutil.Process(db_pid)
    done = threading.Event()
    samples = []
    cpu = {}
    errors = []

    def measure():
        try:
            while not done.is_set():
                procs = set(own.children(recursive=True) + [db] + db.children(recursive=True))
                rss = 0
                for proc in procs:
                    try:
                        key = (proc.pid, proc.create_time())
                        used = proc.cpu_times()
                        rss += proc.memory_info().rss
                        v = used.user + used.system
                        a, _ = cpu.get(key, (v, v))
                        cpu[key] = (a, v)
                    except psutil.NoSuchProcess:
                        continue
                samples.append(rss)
                done.wait(0.25)
        except (OSError, psutil.Error) as exc:
            errors.append(type(exc).__name__)

    started = time.monotonic()
    sampler = threading.Thread(target=measure, daemon=True)
    sampler.start()
    try:
        yield
    finally:
        done.set()
        sampler.join(timeout=10)
    if errors or sampler.is_alive() or not samples:
        raise RuntimeError("Resource sampling incomplete")
    doc = {
        "scope": "One loopback smoke after startup. Descendant processes including web, API, smoke client, RQ SimpleWorker, dispatcher, Redis and disposable PostgreSQL tree. No collector, Docker, GPU or models. RSS includes shared memory repeatedly. CPU deltas omit process churn at boundaries.",
        "samples": len(samples),
        "elapsed_s": round(time.monotonic() - started, 3),
        "max_sampled_rss_sum_bytes": max(samples),
        "observed_cpu_seconds": round(sum(b - a for a, b in cpu.values()), 3),
        "fixture_cluster_logical_bytes": sum(
            f.stat().st_size for f in (work / "cluster").rglob("*") if f.is_file()
        ),
    }
    (output / "resources.json").write_text(json.dumps(doc, indent=2))


@contextmanager
def stack(*, https_origin=None):
    scratch = ROOT / ".test-tmp"
    scratch.mkdir(exist_ok=True)
    output = ROOT / "artifacts/aegis"
    output.mkdir(parents=True, exist_ok=True)
    for k in (
        "CRAWLER_URL",
        "ML_CNN_ARTIFACT_PATH",
        "ML_ARTIFACT_PATH",
        "AI_PROVIDER",
        "DOMAIN_AGE_LOOKUP",
    ):
        os.environ.pop(k, None)
    os.environ.update(
        WEB_ORIGINS=https_origin or WEB,
        APP_ENV="production" if https_origin else "development",
        ALLOW_REGISTRATION="false" if https_origin else "true",
        EXTENSION_IDS="a" * 32,
    )
    with (
        tempfile.TemporaryDirectory(dir=scratch, prefix="rehearsal-") as name,
        postgres(Path(name)),
    ):
        number, password = port(), secrets.token_hex(24)
        os.environ["REDIS_URL"] = f"redis://:{password}@127.0.0.1:{number}/0"
        migrate("upgrade", "head")
        worker = """import os
from redis import Redis
from rq import SimpleWorker,Queue
r=Redis.from_url(os.environ["REDIS_URL"])
SimpleWorker([Queue("investigations",connection=r)],connection=r).work(logging_level="WARNING")
"""
        with (
            cache(Path(name), number, password),
            server(
                [
                    "node",
                    "node_modules/next/dist/bin/next",
                    "start",
                    "-H",
                    "127.0.0.1",
                    "-p",
                    str(WEB_PORT),
                ],
                WEB,
                {
                    k: v
                    for k, v in os.environ.items()
                    if k
                    in {
                        "Path",
                        "PATH",
                        "SystemRoot",
                        "SYSTEMROOT",
                        "TEMP",
                        "TMP",
                        "AEGIS_TEST_BUILD",
                        "NEXT_TELEMETRY_DISABLED",
                    }
                },
                ROOT / "web",
            ),
            server(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "backend.app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(API_PORT),
                    "--no-access-log",
                ],
                API + "/health",
                os.environ.copy(),
            ),
            background(["-m", "backend.app.jobs"]),
            background(["-c", worker]),
        ):
            yield Path(name), output


def main():
    with stack() as (work, output), observe(work, output):
        subprocess.run(
            [
                sys.executable,
                "scripts/smoke.py",
                "--local",
                "--api",
                API.removesuffix("/api/v1"),
                "--web",
                WEB,
                "--out",
                str(output / "stack.json"),
            ],
            check=True,
            timeout=90,
        )


if __name__ == "__main__":
    main()
