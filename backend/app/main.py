"""M-PHISH application entry point. Run migrations before starting the service."""

import os
import re
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI

from . import APP_VERSION
from .analysis import build_report, quick_check
from .api import install
from .core.config import settings
from .core.logging import configure_logging
from .core.network import parse_target
from .core.security import extensions, origins
from .local_worker import manage_local_worker


def validate_target(url):
    from fastapi import HTTPException

    try:
        parse_target(url)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@asynccontextmanager
async def lifespan(app):
    if os.getenv("APP_ENV") == "production":
        db = urlsplit(os.getenv("DATABASE_URL", ""))
        redis = urlsplit(os.getenv("REDIS_URL", ""))
        if (
            db.scheme not in ("postgresql", "postgresql+psycopg")
            or not db.hostname
            or redis.scheme not in {"redis", "rediss"}
            or not redis.hostname
        ):
            raise RuntimeError("Production requires PostgreSQL and Redis.")
        if not origins() or any(
            not re.fullmatch(r"https://[a-z0-9.-]+(?::[0-9]{1,5})?", o) or not urlsplit(o).hostname
            for o in origins()
        ):
            raise RuntimeError("Set exact HTTPS dashboard origins.")
        if not extensions() or any(not re.fullmatch(r"[a-p]{32}", eid) for eid in extensions()):
            raise RuntimeError("Set approved Chromium IDs.")
    async with manage_local_worker(app):
        yield


configure_logging(settings.log_level)
app = FastAPI(
    title="M-PHISH",
    version=APP_VERSION,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
install(app, build_report, quick_check)
