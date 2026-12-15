"""Independent, bounded DNS observations for website assessments."""

import json
import os
import socket
import subprocess
import sys
from urllib.parse import urlsplit

from ...core.egress import verify_live_egress
from ...core.process import bounded_run


def _result(hostname, *, availability="unavailable", reason):
    return {
        "hostname": hostname,
        "availability": availability,
        "reason": reason,
        "a_records": [],
        "aaaa_records": [],
        "mx_records": None,
        "ns_records": None,
        "age_days": None,
        "registration": {
            "availability": "unavailable",
            "reason": "provider_not_configured",
        },
        "tls": {"available": False, "reason": "not_observed"},
    }


def analyze(url, timeout=3.0, *, allow_network=True):
    hostname = urlsplit(url).hostname
    if not allow_network or os.getenv("DOMAIN_DNS_MODE", "offline").lower() != "enabled":
        return _result(hostname, reason="offline_mode")
    resolvers = [
        value.strip()
        for value in os.getenv("DOMAIN_DNS_RESOLVERS", "").split(",")
        if value.strip()
    ]
    verified, reason = verify_live_egress(
        "worker",
        attestation_path=os.getenv("DOMAIN_DNS_ATTESTATION"),
        expected_ip=os.getenv("DOMAIN_DNS_EGRESS_IP"),
        dns_servers=resolvers,
    )
    if not verified:
        return _result(hostname, reason="network_access_restricted:" + reason)
    try:
        raw = bounded_run(
            [sys.executable, "-m", "backend.app.services.domain.probe"],
            url.encode(),
            timeout,
        )
        observation = json.loads(raw)
        if not isinstance(observation, dict):
            return _result(hostname, reason="dns_probe_invalid_response")
        return {
            **_result(
                observation.get("hostname", hostname),
                availability=observation.get("availability", "unavailable"),
                reason=observation.get("reason", "dns_probe_invalid_response"),
            ),
            "a_records": observation.get("a_records", []),
            "aaaa_records": observation.get("aaaa_records", []),
            "dns_observed_at": observation.get("observed_at"),
        }
    except subprocess.TimeoutExpired:
        return _result(hostname, reason="dns_resolver_unavailable")
    except (OSError, subprocess.SubprocessError):
        return _result(hostname, reason="dns_probe_unavailable")
    except (ValueError, TypeError):
        return _result(hostname, reason="dns_probe_invalid_response")


def classify_dns_error(error):
    if isinstance(error, socket.gaierror):
        if error.errno in {socket.EAI_NONAME, getattr(socket, "EAI_NODATA", socket.EAI_NONAME)}:
            return "dns_negative"
        return "dns_resolver_unavailable"
    if isinstance(error, TimeoutError):
        return "dns_resolver_unavailable"
    return "dns_resolver_unavailable"
