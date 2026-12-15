"""Verify short-lived host attestations for restricted live acquisition."""

import json
import re
import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path


def verify_live_egress(role, *, attestation_path, expected_ip, dns_servers):
    if not attestation_path or not expected_ip or not dns_servers:
        return False, "attestation_not_configured"
    try:
        path = Path(attestation_path)
        if path.stat().st_size > 8192:
            return False, "attestation_too_large"
        attestation = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, "attestation_unavailable"
    if (
        not isinstance(attestation, dict)
        or attestation.get("format") != "m-phish-live-egress-v1"
        or attestation.get("verified") is not True
    ):
        return False, "attestation_invalid"
    try:
        created_at = datetime.fromisoformat(attestation["created_at"])
        if created_at.tzinfo is None:
            return False, "attestation_timestamp_invalid"
        age = datetime.now(UTC) - created_at.astimezone(UTC)
    except (KeyError, TypeError, ValueError):
        return False, "attestation_timestamp_invalid"
    if age > timedelta(minutes=5) or age < -timedelta(seconds=30):
        return False, "attestation_expired"
    fingerprint = attestation.get("firewall_sha256")
    if not isinstance(fingerprint, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", fingerprint):
        return False, "firewall_fingerprint_missing"
    required = {
        "collector": (
            "collector_http_egress",
            "collector_ipv4_only",
            "collector_internal_blocked",
        ),
        "worker": ("worker_dns_only", "worker_internal_collector_only"),
    }
    if role not in required or any(attestation.get(key) is not True for key in required[role]):
        return False, "egress_policy_not_verified"
    if attestation.get(f"{role}_ip") != expected_ip:
        return False, f"{role}_ip_mismatch"
    attested_dns = attestation.get("dns_servers")
    if (
        not isinstance(attested_dns, list)
        or any(not isinstance(address, str) for address in attested_dns)
        or sorted(attested_dns) != sorted(dns_servers)
    ):
        return False, "dns_policy_mismatch"
    try:
        local_ips = {
            entry[4][0]
            for entry in socket.getaddrinfo(socket.gethostname(), None, type=socket.SOCK_STREAM)
            if entry[0] == socket.AF_INET
        }
    except socket.gaierror:
        return False, f"{role}_address_unavailable"
    if expected_ip not in local_ips:
        return False, f"{role}_ip_mismatch"
    try:
        routes = Path("/proc/net/route").read_text(encoding="ascii").splitlines()[1:]
        ipv4_default = any(
            len(fields := line.split()) >= 4
            and fields[1] == "00000000"
            and int(fields[3], 16) & 1
            and int(fields[2], 16) != 0
            for line in routes
        )
        ipv6_routes = Path("/proc/net/ipv6_route").read_text(encoding="ascii").splitlines()
    except (OSError, ValueError):
        return False, "runtime_routes_unavailable"
    if not ipv4_default:
        return False, "ipv4_default_route_missing"
    if any(line.startswith("0" * 32 + " 00 ") for line in ipv6_routes):
        return False, "ipv6_default_route_present"
    return True, "verified"
