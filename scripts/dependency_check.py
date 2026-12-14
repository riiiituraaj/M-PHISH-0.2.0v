"""Offline dependency integrity evidence. Does not send the package inventory anywhere."""

import base64
import hashlib
import json
import re
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def python_locks():
    records = {}
    checked = 0
    unhashed = 0
    for path in sorted((ROOT / "backend").glob("requirements*.lock")):
        for line in path.read_text().splitlines():
            if line.startswith("#") or not line.strip():
                continue
            require(
                re.fullmatch(r"[a-zA-Z0-9_.-]+==[a-zA-Z0-9_.+-]+", line),
                f"Review lock entry in {path.name}",
            )
            name, version = line.split("==")
            key = re.sub(r"[-_.]+", "-", name.lower())
            require(records.setdefault(key, version) == version, f"Conflicting pins for {key}")
            distribution = metadata.distribution(name)
            require(distribution.version.split("+")[0] == version, f"Version differs for {name}")
            if path.name != "requirements.lock":
                continue
            require(distribution.files, f"Missing runtime inventory for {name}")
            for resource in distribution.files:
                if not resource.hash:
                    unhashed += 1
                    continue
                file = Path(distribution.locate_file(resource))
                require(file.is_file(), f"Missing installed file for {name}")
                with file.open("rb") as stream:
                    actual = hashlib.file_digest(stream, resource.hash.mode)
                value = base64.urlsafe_b64encode(actual.digest()).decode().rstrip("=")
                require(resource.hash.value == value, f"Installed file differs for {name}")
                checked += 1
    return {
        "unique_pins_matched": len(records),
        "runtime_files_matching_installed_RECORD": checked,
        "runtime_entries_without_record_hash": unhashed,
    }


def npm_lock(project):
    folder = ROOT / project
    lock = json.loads((folder / "package-lock.json").read_bytes())["packages"]
    installed = 0
    for package, entry in lock.items():
        if not package:
            continue
        require(
            package.startswith("node_modules/") and ".." not in Path(package).parts,
            "Unexpected lock path",
        )
        url = urlsplit(entry.get("resolved", ""))
        require(
            url.scheme == "https" and url.hostname == "registry.npmjs.org",
            f"Review package source in {project}",
        )
        algo, encoded = entry["integrity"].split("-", 1)
        require(
            algo == "sha512" and len(base64.b64decode(encoded, validate=True)) == 64,
            "Review package integrity",
        )
        file = folder / package / "package.json"
        if file.is_file():
            actual = json.loads(file.read_bytes())["version"]
            require(actual == entry["version"], f"Installed package mismatch for {package}")
            installed += 1
        else:
            require(entry.get("optional"), f"Missing dependency {package}")
    return {
        "sha512_pins": len(lock) - 1,
        "installed_versions_matched": installed,
        "optional_absent": len(lock) - 1 - installed,
    }


def main():
    paths = [
        *(ROOT / "backend").glob("requirements*.lock"),
        ROOT / "extension/package-lock.json",
        ROOT / "web/package-lock.json",
    ]
    result = {
        "scope": "Offline local check. Installed Python versions and runtime RECORD hashes, npm registry URLs, SHA-512 metadata and installed versions. Optional platform packages may be absent. Installed metadata is not independent authentication. No vulnerability, license or platform clearance.",
        "at": datetime.now(UTC).isoformat(),
        "locks": {
            p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in paths
        },
        "python": python_locks(),
        "web": npm_lock("web"),
        "extension": npm_lock("extension"),
        "completed": True,
    }
    out = ROOT / "artifacts/verification/dependency-integrity.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8", newline="\n")
    print(result["python"], result["web"], result["extension"])


if __name__ == "__main__":
    main()
