"""Supervised, separate queue consumer for local file-backed SQLite development."""

import asyncio
import logging
import multiprocessing as mp
import os
import time
from contextlib import asynccontextmanager, suppress

from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from .jobs import pending_ids, run_job

log = logging.getLogger("m_phish.local_worker")


def enabled():
    if (
        os.getenv("APP_ENV", "development").strip().lower() != "development"
        or os.getenv("REDIS_URL")
        or os.getenv("LOCAL_WORKER", "auto").strip().lower() not in {"auto", "true"}
    ):
        return False
    url = make_url(os.getenv("DATABASE_URL", "sqlite:///backend/m_phish.db"))
    return (
        url.get_backend_name() == "sqlite"
        and url.database not in {None, "", ":memory:"}
        and url.query.get("mode") != "memory"
    )


def consume(stop=None, heartbeat=None):
    """A new process owns its engine. A lost parent must not leave a worker behind."""
    parent = mp.parent_process()

    def stopping():
        return (stop is not None and stop.value) or (parent is not None and not parent.is_alive())

    while not stopping():
        try:
            batch = pending_ids(20)
        except SQLAlchemyError as exc:
            log.warning("queue poll failed type=%s", type(exc).__name__)
            time.sleep(2)
            continue
        if heartbeat is not None:
            heartbeat.value = time.monotonic()
        for job_id in batch:
            if stopping():
                return
            try:
                run_job(job_id)
            except Exception as exc:  # noqa: BLE001 -- run_job persists bounded retry state
                log.warning("investigation failed type=%s", type(exc).__name__)
            if heartbeat is not None:
                heartbeat.value = time.monotonic()
        time.sleep(0.5)


class LocalWorker:
    def __init__(self):
        ctx = mp.get_context("spawn")
        self.stop = ctx.RawValue("b", 0)
        self.heartbeat = ctx.RawValue("d", 0.0)
        self.process = ctx.Process(
            name="m-phish-investigations",
            target=consume,
            args=(self.stop, self.heartbeat),
            daemon=True,
        )
        self.started = time.monotonic()
        self.process.start()

    def ready(self):
        return (
            self.process.is_alive()
            and self.heartbeat.value > 0
            and time.monotonic() - self.heartbeat.value < 45
        )

    async def close(self):
        self.stop.value = 1
        await asyncio.to_thread(self.process.join, 3)
        if self.process.is_alive():
            self.process.terminate()
            await asyncio.to_thread(self.process.join, 3)


async def supervise(app):
    while True:
        await asyncio.sleep(2)
        worker = app.state.local_worker
        if (
            worker.process.is_alive()
            and time.monotonic() - (worker.heartbeat.value or worker.started) < 45
        ):
            continue
        log.warning("restarting local investigation worker")
        await worker.close()
        try:
            app.state.local_worker = LocalWorker()
        except OSError:
            log.error("could not restart local investigation worker")


@asynccontextmanager
async def manage_local_worker(app):
    if not enabled():
        yield
        return
    app.state.local_worker = LocalWorker()
    watcher = asyncio.create_task(supervise(app))
    try:
        yield
    finally:
        watcher.cancel()
        with suppress(asyncio.CancelledError):
            await watcher
        await app.state.local_worker.close()
        del app.state.local_worker
