"""Static production-hardening, firewall-policy, and operator-template checks."""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check_collector_firewall() -> dict:
    script = (ROOT / "deploy/collector-firewall.sh").read_text(encoding="utf-8")
    compose = (ROOT / "deploy/compose.production.yml").read_text(encoding="utf-8")
    verifier = (ROOT / "deploy/verify-collector-egress.sh").read_text(encoding="utf-8")
    required_blocks = [
        "10.0.0.0/8",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "100.64.0.0/10",
        "224.0.0.0/4",
        "240.0.0.0/4",
    ]
    missing = [cidr for cidr in required_blocks if cidr not in script]
    if missing:
        raise ValueError(f"Collector firewall missing blocked CIDR ranges: {missing}")
    required_rules = (
        '-p tcp -m multiport --dports 80,443 -j ACCEPT',
        '-p udp -d "$resolver" --dport 53 -j ACCEPT',
        '-p tcp -d "$resolver" --dport 53 -j ACCEPT',
        'MPHISH_EGRESS -j REJECT',
        'MPHISH_WORKER_EGRESS -j REJECT',
        'DOCKER-USER -s "$collector"',
        'DOCKER-USER -s "$worker" -o "$COLLECTION_BRIDGE"',
        'INPUT -s "$collector"',
    )
    missing_rules = [rule for rule in required_rules if rule not in script]
    if missing_rules:
        raise ValueError(
            f"Restricted collector/worker firewall rules are missing: {missing_rules}"
        )
    collector_match = re.search(r"collector=([0-9.]+)/32", script)
    worker_match = re.search(r"worker=([0-9.]+)/32", script)
    if not collector_match or not worker_match:
        raise ValueError("Collector and worker firewall addresses must be fixed /32s.")
    if any(value not in compose for value in (collector_match.group(1), worker_match.group(1))):
        raise ValueError("Firewall addresses do not match compose.production.yml")
    if (
        "169.254.169.254" not in verifier
        or "before_worker" not in verifier
        or "collector_http_egress" not in verifier
    ):
        raise ValueError("Live egress verifier must exercise block counters and allowed collection.")
    ranges_match = re.search(r"for range in (.+); do", script)
    if not ranges_match:
        raise ValueError("Collector firewall blocked CIDR list is missing.")
    configured_ranges = ranges_match.group(1).split()
    return {
        "collector_ip": collector_match.group(1),
        "worker_ip": worker_match.group(1),
        "blocked_cidr_count": len(configured_ranges),
        "required_ranges_verified": len(required_blocks),
        "configuration_valid": True,
        "runtime_enforcement": "not_verified",
    }


def verify_local_collector_isolation(container: str) -> dict:
    networks_raw = subprocess.run(
        ["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", container],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    networks = json.loads(networks_raw)
    if len(networks) != 1:
        return {
            "container": container,
            "verified": False,
            "reason": "Collector must be attached only to its isolated network.",
            "networks": sorted(networks),
        }

    network_name = next(iter(networks))
    network_raw = subprocess.run(
        ["docker", "network", "inspect", network_name],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    network = json.loads(network_raw)[0]
    container_raw = subprocess.run(
        ["docker", "inspect", container],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    host_config = json.loads(container_raw)[0]["HostConfig"]
    routes = subprocess.run(
        ["docker", "exec", container, "cat", "/proc/net/route"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    has_default_route = any(
        len(fields) > 1 and fields[1] == "00000000"
        for fields in (line.split() for line in routes.splitlines()[1:])
    )
    network_isolated = (
        bool(network["Internal"]) and not network["EnableIPv6"] and not has_default_route
    )
    cap_drop_all = "ALL" in host_config["CapDrop"]
    no_new_privileges = "no-new-privileges:true" in host_config["SecurityOpt"]
    container_hardened = bool(host_config["ReadonlyRootfs"]) and cap_drop_all and no_new_privileges
    verified = network_isolated and container_hardened
    return {
        "container": container,
        "network": network_name,
        "network_internal": network["Internal"],
        "ipv6_enabled": network["EnableIPv6"],
        "default_route_present": has_default_route,
        "read_only_rootfs": host_config["ReadonlyRootfs"],
        "cap_drop_all": cap_drop_all,
        "no_new_privileges": no_new_privileges,
        "network_isolation_verified": network_isolated,
        "container_hardening_verified": container_hardened,
        "verified": verified,
        "dns_forwarding": "not_tested",
        "scope": "Local routing and runtime flags only; Docker DNS forwarding and production host firewall/egress are not verified.",
    }


def check_compose_and_policy() -> dict:
    compose = (ROOT / "deploy/compose.production.yml").read_text(encoding="utf-8")
    live_compose = (ROOT / "deploy/compose.live.yml").read_text(encoding="utf-8")
    local_compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    for required in (
        "read_only: true",
        "cap_drop: [ALL]",
        "no-new-privileges:true",
        'ALLOW_REGISTRATION: "false"',
        'ML_CNN_ALLOW_UNGATED: "false"',
        'ML_CNN_ARTIFACT_PATH: ""',
    ):
        if required not in compose:
            raise ValueError(f"compose.production.yml missing required control: {required}")
    policy = json.loads((ROOT / "deploy/operator-policy.example.json").read_text(encoding="utf-8"))
    if policy.get("license") != "Apache-2.0":
        raise ValueError("Operator policy template must declare Apache-2.0 license")
    collector_service = local_compose.split("  collector:\n", maxsplit=1)[1].split(
        "  web:\n", maxsplit=1
    )[0]
    if "networks: [collector-private]" not in collector_service or (
        "  collector-private:\n    internal: true\n    enable_ipv6: false" not in local_compose
    ):
        raise ValueError("Local collector must use an internal IPv4-only Docker network")
    if (
        "COLLECTION_MODE: offline" not in local_compose
        or "COLLECTION_MODE: offline" not in compose
        or "COLLECTOR_EGRESS_ATTESTATION" in compose
        or "COLLECTOR_EGRESS_ATTESTATION_FILE" not in live_compose
        or ":/run/mphish/collector-egress.json:ro" not in live_compose
    ):
        raise ValueError("Live collection must be separate, offline by default, and attestation-gated")
    if not (ROOT / "LICENSE").is_file() or "Apache License" not in (ROOT / "LICENSE").read_text(
        encoding="utf-8"
    ):
        raise ValueError("Root Apache-2.0 LICENSE file is missing or invalid")
    return {
        "license": policy["license"],
        "compose_hardened": True,
        "collector_network_configured": True,
        "live_overlay_gated": True,
        "ok": True,
    }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--collector-container")
    args = parser.parse_args()
    report = {
        "firewall": check_collector_firewall(),
        "policy": check_compose_and_policy(),
        "local_collector_isolation": (
            verify_local_collector_isolation(args.collector_container)
            if args.collector_container
            else {
                "verified": False,
                "reason": "Pass --collector-container to inspect a running container.",
            }
        ),
        "production_egress_verified": False,
        "release_status": "NO-GO",
    }
    out = ROOT / "artifacts/verification/hardening-check.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(report))
    if args.collector_container and not report["local_collector_isolation"]["verified"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
