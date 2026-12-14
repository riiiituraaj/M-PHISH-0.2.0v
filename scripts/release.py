"""Build the private review bundle and verify every archive member after writing."""

import argparse
import hashlib
import io
import json
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument(
    "--ci",
    action="store_true",
    help="Package CI checks separately, without local experiments and service evidence",
)
ci = parser.parse_args().ci
version = "0.4.0"
out = root / "artifacts/release" / (version + "-ci" if ci else version)
out.mkdir(parents=True, exist_ok=True)
verify = root / "artifacts/verification"
package = f"m-phish-{version}-local.zip"
archive = out / f"m-phish-source-{version}.zip"
data = {}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(payload):
    return json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=2).encode()


def add(name):
    path = root / name
    if not path.resolve().is_relative_to(root) or path.is_symlink():
        raise ValueError("Unsafe source path")
    raw = path.read_bytes()
    if name == "web/next-env.d.ts":
        raw = raw.replace(b"./.next-test/", b"./.next/").replace(b"./.next-dev/", b"./.next/")
    data[name] = raw


for folder, suffixes in {
    "backend/app": {".py"},
    "backend/tests": {".py"},
    "backend/alembic": {".py", ".mako"},
    "web/app": {".ts", ".tsx", ".css"},
    "web/lib": {".ts"},
    "web/public": {".png"},
    "research/hostname_cnn": {".py"},
    "docs/licenses": {".txt"},
    "web/components": {".tsx"},
    "web/tests": {".py", ".mjs"},
    "extension/src": {".ts"},
    "extension/tests": {".py", ".cjs"},
    "extension/scripts": {".py", ".cjs"},
    "extension/icons": {".png"},
    "data/samples": {".html"},
}.items():
    for path in (root / folder).rglob("*"):
        if path.is_file() and path.suffix in suffixes:
            add(path.relative_to(root).as_posix())
for name in [
    ".gitignore",
    ".dockerignore",
    ".env.example",
    "pyproject.toml",
    "package.json",
    "package-lock.json",
    "README.md",
    "CHANGELOG.md",
    "CHANGELOG_v0.1.0.md",
    "CHANGELOG_v0.2.0.md",
    "SECURITY.md",
    "THIRD_PARTY.md",
    "docker-compose.yml",
    ".github/workflows/ci.yml",
    "deploy/compose.production.yml",
    "deploy/compose.model.yml",
    "deploy/staging.env.example",
    "deploy/local.env.example",
    "deploy/Caddyfile",
    "backend/requirements-cnn.lock",
    "backend/requirements-cnn.txt",
    "research/__init__.py",
    "scripts/service_check.py",
    "scripts/stack_smoke.py",
    "scripts/proxy_check.py",
    "scripts/dependency_check.py",
    "scripts/visual_check.py",
    "scripts/smoke.py",
    "scripts/evaluate_hostname.py",
    "scripts/local_worker.py",
    "scripts/inventory.py",
    "docs/AEGIS_RELEASE.md",
    "docs/INTEGRATION_LEDGER.md",
    "docs/HOSTING.md",
    "docs/model-manifest-v1.json",
    "docs/URL_CNN_V3.md",
    "docs/URL_CNN.md",
    "deploy/collector-firewall.sh",
    "deploy/production.env.example",
    "backend/Dockerfile",
    "backend/alembic.ini",
    "backend/requirements.lock",
    "backend/requirements.txt",
    "backend/requirements-evaluation.lock",
    "backend/requirements-dev.lock",
    "web/.dockerignore",
    "web/.env.example",
    "web/Dockerfile",
    "web/next.config.mjs",
    "web/next-env.d.ts",
    "web/tsconfig.json",
    "web/package.json",
    "web/package-lock.json",
    "extension/icon.svg",
    "extension/manifest.json",
    "extension/package.json",
    "extension/package-lock.json",
    "extension/tsconfig.json",
    "extension/popup.html",
    "extension/options.html",
    "extension/popup.css",
    "scripts/benchmark.py",
    "scripts/browser_check.py",
    "scripts/browser_cost.py",
    "scripts/lock_dependencies.py",
    "scripts/verify.py",
    "scripts/release.py",
    "docs/RELEASE_READINESS.md",
    "docs/FEATURE_MATRIX.md",
    "docs/ML_MODEL_CARD.md",
    "docs/DATASETS.md",
    "docs/EXTENSION_RELEASE.md",
    "docs/COMPARISON.md",
    "docs/OPERATIONS.md",
    "docs/deployment.md",
    "docs/privacy.md",
    "docs/security.md",
    "docs/threat-model.md",
    "docs/api.md",
    "docs/architecture.md",
    "docs/testing.md",
    "extension/release/manifest-local.json",
    "extension/test-results/browser-results.json",
    "extension/test-results/archive/browser-results.json",
    "extension/test-results/archive/form-paused.png",
    "extension/test-results/archive/welcome.png",
    "extension/test-results/archive/settings.png",
    "web/artifacts/browser/results.json",
    "artifacts/verification/integration.json",
    "artifacts/verification/signed-out.json",
    "artifacts/verification/dashboard-integration.json",
    "artifacts/verification/account-change.json",
    "artifacts/aegis/performance.json",
    "extension/test-results/accessibility.json",
    "extension/test-results/archive/accessibility.json",
    "extension/test-results/archive/onboarding.png",
    "extension/test-results/archive/popup.png",
    "extension/test-results/archive/review.png",
    "artifacts/verification/rule-benchmark.json",
]:
    add(name)
for engine in ("", "firefox/", "webkit/"):
    for name in ("results.json", "accessibility.json"):
        ref = "web/artifacts/browser/" + engine + name
        add(ref)
        report = json.loads(data[ref])
        if name == "results.json" and (len(report["checks"]) < 11 or report["browser_errors"]):
            raise SystemExit("Incomplete browser matrix")
        if name == "accessibility.json" and (
            len(report["states"]) < 13 or any(r["violations"] for r in report["states"])
        ):
            raise SystemExit("Browser accessibility checks incomplete")
for ref in (
    "extension/test-results/accessibility.json",
    "extension/test-results/archive/accessibility.json",
):
    checks = json.loads(data[ref])["states"]
    if not checks or any(s["violations"] for s in checks):
        raise SystemExit("Extension accessibility checks incomplete")
for name in ["home-1440", "home-390", "home-768", "report-desktop", "report-mobile", "privacy"]:
    add("web/artifacts/browser/" + name + ".png")
if not ci:
    for ref in (
        "results",
        "evaluation",
        "stack",
        "resources",
        "compose-check",
        "proxy-check",
        "baseline-summary",
        "inventory-summary",
        "rebuild",
    ):
        add("artifacts/aegis/" + ref + ".json")
    for ref in (
        "dashboard",
        "checker",
        "report",
        "sign-in",
        "queued",
        "atlas",
        "research-inference",
        "advanced",
        "settings",
        "home-320",
        "home-390",
        "home-768",
        "home-1280",
        "home-1440",
    ):
        add("artifacts/aegis/screens/" + ref + ".png")
    add("artifacts/verification/services.json")
    add("artifacts/verification/dependency-integrity.json")
    rebuild = json.loads(data["artifacts/aegis/rebuild.json"])
    if not (
        rebuild["completed"]
        and rebuild["byte_identical"]
        and rebuild["fresh_install_runtime_sha256"]
        == json.loads(data["extension/release/manifest-local.json"])["sha256"]
    ):
        raise SystemExit("Runtime reproduction incomplete")
    dependencies = json.loads(data["artifacts/verification/dependency-integrity.json"])
    if (
        not dependencies["completed"]
        or not dependencies["locks"]
        or any(digest(data[k]) != v for k, v in dependencies["locks"].items())
    ):
        raise SystemExit("Dependency evidence is incomplete or outdated")
    proxy = json.loads(data["artifacts/aegis/proxy-check.json"])
    if not (
        proxy["validated"]
        and proxy["adapted"]
        and proxy["smoke"]["completed"]
        and proxy["private_readiness"]
        and proxy["secure_cookie"]
        and proxy["trusted_test_tls"]
        and proxy["hsts"]
        and proxy["config_sha256"] == digest(data["deploy/Caddyfile"])
    ):
        raise SystemExit("Proxy checks incomplete")
    compose = json.loads(data["artifacts/aegis/compose-check.json"])
    if any(compose[k] != 0 for k in ("local", "production", "model_overlay")):
        raise SystemExit("Compose checks incomplete")
    if not all(
        json.loads(data[ref])["completed"]
        for ref in ("artifacts/verification/services.json", "artifacts/aegis/stack.json")
    ):
        raise SystemExit("Local service checks incomplete")
    model = json.loads(data["docs/model-manifest-v1.json"])
    if not (
        model["artifact"]["sha256"]
        == json.loads(data["artifacts/aegis/results.json"])["model_sha256"]
        == json.loads(data["artifacts/aegis/evaluation.json"])["checksum"]
    ):
        raise SystemExit("Evaluation provenance mismatch")
add("extension/release/" + package)
add("extension/release/" + package + ".sha256")

# Include only structured evidence. Drop host paths, command output and XML hostnames.
run = json.loads((verify / "results.json").read_text())
if len(run["results"]) < 7 or any(item["exit_code"] for item in run["results"]):
    raise SystemExit("Incomplete build verification")
for item in run["results"]:
    item["command"] = [arg.replace(str(root), ".").replace("\\", "/") for arg in item["command"]]
data["artifacts/verification/results.json"] = encode(run)
suite = ElementTree.parse(verify / "backend.xml").find("testsuite")
if suite is None or any(int(suite.get(k, "0")) for k in ("failures", "errors", "skipped")):
    raise SystemExit("Backend verification incomplete")
suite.attrib.pop("hostname", None)
data["artifacts/verification/backend.xml"] = ElementTree.tostring(suite)
for name in (
    "integration.json",
    "dashboard-integration.json",
    "signed-out.json",
    "account-change.json",
):
    run_details = json.loads((verify / name).read_text())
    if not run_details["completed"] or not run_details["checks"]:
        raise SystemExit("Incomplete browser integration")
for prefix, count in [("", 9), ("archive/", 8)]:
    if (
        json.loads(data["extension/test-results/" + prefix + "browser-results.json"])["count"]
        != count
    ):
        raise SystemExit("Incomplete loaded checks")
if len(json.loads(data["web/artifacts/browser/results.json"])["checks"]) < 10:
    raise SystemExit("Incomplete browser coverage")
summary = {"backend": {"passed": int(suite.attrib["tests"]), "skipped": 0}}
for i, step in enumerate(run["results"], 1):
    if step["cwd"] in {"web", "extension"} and step["command"][-1] in {"test", "package"}:
        log = (verify / f"{i:02d}.log").read_text(encoding="utf8")
        counts = {
            key: int(number)
            for key, number in re.findall(
                r"(?m)^[^a-zA-Z0-9]*(tests|pass|fail|skipped|cancelled) (\d+)\s*$", log
            )
        }
        if (
            not counts.get("pass")
            or counts["pass"] != counts.get("tests")
            or counts.get("skipped") != 0
            or counts.get("fail") != 0
        ):
            raise SystemExit("Incomplete Node evidence")
        summary[step["cwd"]] = {"passed": counts["pass"], "skipped": counts["skipped"]}
if set(summary) != {"backend", "web", "extension"}:
    raise SystemExit("Missing unit results")
(verify / "unit-summary.json").write_bytes(encode(summary))
data["artifacts/verification/unit-summary.json"] = encode(summary)
if (verify / "browser-cost.json").is_file():
    add("artifacts/verification/browser-cost.json")

components = {}
for project in ("web", "extension"):
    lock = json.loads(data[project + "/package-lock.json"])
    for path, info in lock["packages"].items():
        if not path or not info.get("version"):
            continue
        name = path.split("node_modules/")[-1]
        key = f"npm:{name}@{info['version']}"
        components[key] = {
            "type": "library",
            "name": name,
            "version": info["version"],
            "bom-ref": key,
            "properties": [
                {"name": "lockfile", "value": project + "/package-lock.json"},
                {"name": "license metadata", "value": str(info.get("license", "unrecorded"))},
            ],
        }
for name, content in data.items():
    if name.endswith(".lock"):
        for line in content.decode().splitlines():
            if "==" in line and not line.startswith("#"):
                dist, release = line.split("==", 1)
                key = f"pypi:{dist}@{release}"
                components[key] = {
                    "type": "library",
                    "name": dist,
                    "version": release,
                    "bom-ref": key,
                    "purl": f"pkg:pypi/{dist}@{release}",
                }
sbom = encode(
    {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "components": [components[k] for k in sorted(components)],
    }
)
(out / "sbom.json").write_bytes(sbom)
data["artifacts/release/0.4.0/sbom.json"] = sbom

patterns = [
    re.compile(p)
    for p in [
        rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
        rb"\bAKIA[A-Z0-9]{16}\b",
        rb"\bgh[pousr]_[A-Za-z0-9]{30,}\b",
        rb"\bgsk_[A-Za-z0-9]{30,}",
        rb"\b(?:postgres(?:ql)?|redis(?:s)?)://[^/\s:]+:[^/\s@]+@",
        rb"(?i)authorization\s*:\s*bearer\s+[a-z0-9_.-]{28,}",
    ]
]


def scan(items):
    for name, raw in items.items():
        path = Path(name)
        if (
            path.is_absolute()
            or ".." in path.parts
            or "\\" in name
            or path.suffix in {".db", ".pem", ".key", ".log", ".pyc"}
            or any(
                part in {".private", ".env", ".venv", "node_modules", ".next", "__pycache__"}
                for part in path.parts
            )
        ):
            raise SystemExit("Excluded path in package")
        if any(p.search(raw) for p in patterns):
            raise SystemExit("Review potential secret in " + name)


def inspect(items):
    scan(items)
    runtime = items["extension/release/" + package]
    manifest = json.loads(items["extension/release/manifest-local.json"])
    if (
        digest(runtime) != manifest["sha256"]
        or digest(runtime) != items["extension/release/" + package + ".sha256"].decode().split()[0]
    ):
        raise SystemExit("Stale runtime archive")
    with zipfile.ZipFile(io.BytesIO(runtime)) as nested:
        if (
            nested.testzip()
            or nested.namelist() != manifest["files"]
            or json.loads(nested.read("manifest.json")) != manifest["manifest"]
        ):
            raise SystemExit("Runtime verification failed")
        scan({k: nested.read(k) for k in nested.namelist()})


inspect(data)
inventory = [{"path": k, "bytes": len(data[k]), "sha256": digest(data[k])} for k in sorted(data)]
(out / "source-inventory.json").write_bytes(encode(inventory))
data["artifacts/release/0.4.0/source-inventory.json"] = encode(inventory)
with zipfile.ZipFile(archive, "w") as bundle:
    for name in sorted(data):
        info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = (0o100755 if name.endswith(".sh") else 0o100644) << 16
        bundle.writestr(info, data[name])
with zipfile.ZipFile(archive) as bundle:
    if bundle.testzip() or bundle.namelist() != sorted(data):
        raise SystemExit("ZIP contents mismatch")
    read = {name: bundle.read(name) for name in bundle.namelist()}
    if data != read:
        raise SystemExit("ZIP read-back mismatch")
    inspect(read)
(out / "secret-scan.json").write_bytes(
    encode(
        {
            "checked_at": datetime.now(UTC).isoformat(),
            "archive": archive.name,
            "files": len(data),
            "sha256": digest(archive.read_bytes()),
            "findings": [],
            "read_back": True,
            "scope": "Selected private key, AWS, GitHub, Groq, DSN and bearer patterns in source and unpacked runtime ZIP. No entropy, image OCR or exhaustive review.",
        }
    )
)
for name, dest in [
    ("extension/release/" + package, package),
    ("extension/release/" + package + ".sha256", package + ".sha256"),
    ("extension/release/manifest-local.json", "manifest-local.json"),
    ("docs/AEGIS_RELEASE.md", "AEGIS_RELEASE.md"),
    ("docs/HOSTING.md", "HOSTING.md"),
    ("docs/model-manifest-v1.json", "model-manifest-v1.json"),
    ("artifacts/verification/unit-summary.json", "unit-summary.json"),
]:
    value = data[name]
    if dest in {"AEGIS_RELEASE.md", "HOSTING.md"}:
        value = (
            b"> Extract the source ZIP and open the copy under docs/ to follow the evidence links.\n\n"
            + value
        )
    (out / dest).write_bytes(value)
deliverables = [
    archive.name,
    package,
    package + ".sha256",
    "manifest-local.json",
    "source-inventory.json",
    "secret-scan.json",
    "sbom.json",
    "AEGIS_RELEASE.md",
    "HOSTING.md",
    "model-manifest-v1.json",
    "unit-summary.json",
]
if not ci:
    for name in (
        "artifacts/verification/dependency-integrity.json",
        "artifacts/aegis/proxy-check.json",
        "artifacts/aegis/evaluation.json",
        "artifacts/aegis/rebuild.json",
        "artifacts/aegis/performance.json",
        "artifacts/aegis/screens/home-1440.png",
        "artifacts/aegis/screens/research-inference.png",
    ):
        (out / Path(name).name).write_bytes(data[name])
        deliverables.append(Path(name).name)
(out / "SHA256SUMS").write_text(
    "".join(digest((out / name).read_bytes()) + "  " + name + "\n" for name in sorted(deliverables))
)
print(
    f"Read back {len(data)} files, including the inspected extension. No configured secret patterns found."
)
