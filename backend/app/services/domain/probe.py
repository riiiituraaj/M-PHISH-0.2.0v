"""Subprocess entry point for bounded, public-address-only DNS observation."""

import json
import socket
import sys
from datetime import UTC, datetime
from urllib.parse import urlsplit

from ...core.network import TargetRejected, resolve_public
from .analyzer import classify_dns_error


def probe(url):
    hostname = urlsplit(url).hostname
    result = {
        "hostname": hostname,
        "availability": "unavailable",
        "reason": "dns_resolver_unavailable",
        "a_records": [],
        "aaaa_records": [],
    }
    try:
        _, hostname, addresses = resolve_public(url)
    except TargetRejected:
        result["reason"] = "target_rejected"
    except socket.gaierror as error:
        result["reason"] = classify_dns_error(error)
    except (TimeoutError, OSError):
        result["reason"] = "dns_resolver_unavailable"
    else:
        result.update(
            availability="available",
            reason=None,
            hostname=hostname,
            a_records=[address for address in addresses if ":" not in address],
            aaaa_records=[address for address in addresses if ":" in address],
            observed_at=datetime.now(UTC).isoformat(),
        )
    return result


if __name__ == "__main__":
    print(json.dumps(probe(sys.stdin.buffer.read(4096).decode()), separators=(",", ":")))
