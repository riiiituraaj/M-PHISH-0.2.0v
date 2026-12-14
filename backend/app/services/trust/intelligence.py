"""Local, operator-authorized snapshots only. No network client or user lookups."""

import hashlib
import json
import os
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=2)
def load_snapshot(path, digest):
    with Path(path).open("rb") as stream:
        data = stream.read(4_000_001)
    if len(data) > 4_000_000 or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("snapshot integrity")
    sources = json.loads(data)
    if not isinstance(sources, list) or not 1 <= len(sources) <= 16:
        raise ValueError("snapshot format")
    result = {}
    for row in sources:
        name = row["source"]
        if (
            not re.fullmatch(r"[A-Za-z0-9._-]{1,48}", name)
            or name in result
            or row["authorized"] is not True
            or not re.fullmatch(r"[\w.-]{1,64}", row["license"])
            or row["quality"] not in ("reviewed", "community")
            or row["state"] not in ("available", "rate_limited", "offline")
        ):
            raise ValueError("snapshot metadata")
        start, end = (datetime.fromisoformat(row[k]) for k in ("observed_at", "expires_at"))
        if not start.tzinfo or not end.tzinfo or not start < end <= start + timedelta(days=7):
            raise ValueError("snapshot interval")
        if not isinstance(row["hosts"], list) or not all(isinstance(x, str) for x in row["hosts"]):
            raise ValueError("snapshot hosts")
        result[name] = (row, start, end, frozenset(x.lower().rstrip(".") for x in row["hosts"]))
    return result


def lookup(hosts, now):
    path = os.getenv("MPHISH_INTEL_FILE")
    if not path:
        return {"state": "unavailable", "sources": []}
    try:
        data = load_snapshot(path, os.environ["MPHISH_INTEL_SHA256"])
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        return {"state": "failed", "sources": []}
    rows = []
    for name, (row, start, end, blocked) in data.items():
        state = (
            "failed"
            if row["state"] != "available" or now < start
            else "stale"
            if now >= end
            else "available"
        )
        rows.append(
            {
                "source": name,
                "license": row["license"],
                "quality": row["quality"],
                "status": row["state"],
                "state": state,
                "observed_at": start.isoformat(),
                "expires_at": end.isoformat(),
                "matched": state == "available" and bool(blocked.intersection(hosts)),
            }
        )
    state = next(s for s in ("available", "stale", "failed") if any(r["state"] == s for r in rows))
    return {"state": state, "sources": rows}
