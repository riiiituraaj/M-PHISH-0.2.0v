"""Standalone development consumer for an API started with LOCAL_WORKER=false."""

import contextlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.local_worker import consume  # noqa: E402

if __name__ == "__main__":
    if os.getenv("APP_ENV", "development").strip().lower() != "development" or os.getenv(
        "REDIS_URL"
    ):
        raise SystemExit("Use the Redis dispatcher and worker outside local development.")
    print("Running local investigation worker. Press Ctrl+C to stop.", flush=True)
    with contextlib.suppress(KeyboardInterrupt):
        consume()
