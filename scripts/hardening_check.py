"""Static production-hardening, firewall-policy, and operator-template checks."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check_collector_firewall() -> dict:
    script = (ROOT / "deploy/collector-firewall.sh").read_text(encoding="utf-8")
    compose = (ROOT / "deploy/compose.production.yml").read_text(encoding="utf-8")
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
    if "--dports 80,443 -j ACCEPT" not in script or "-j REJECT" not in script:
        raise ValueError("Collector firewall must restrict egress to TCP 80/443 and reject all else")
    if "INPUT -s" not in script or "DOCKER-USER -s" not in script:
        raise ValueError("Collector firewall must hook both DOCKER-USER and INPUT")
    ip_match = re.search(r"subnet=([0-9.]+)/32", script)
    if not ip_match or ip_match.group(1) not in compose:
        raise ValueError("Collector firewall subnet IP does not match compose.production.yml")
    return {"collector_ip": ip_match.group(1), "blocked_ranges": len(required_blocks), "ok": True}


def check_compose_and_policy() -> dict:
    compose = (ROOT / "deploy/compose.production.yml").read_text(encoding="utf-8")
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
    if not (ROOT / "LICENSE").is_file() or "Apache License" not in (ROOT / "LICENSE").read_text(
        encoding="utf-8"
    ):
        raise ValueError("Root Apache-2.0 LICENSE file is missing or invalid")
    return {"license": policy["license"], "compose_hardened": True, "ok": True}


def main() -> None:
    report = {
        "firewall": check_collector_firewall(),
        "policy": check_compose_and_policy(),
    }
    out = ROOT / "artifacts/verification/hardening-check.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
