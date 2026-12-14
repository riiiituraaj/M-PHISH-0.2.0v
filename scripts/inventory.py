"""Local metadata ledger. Never open model checkpoints, secrets or browser profiles."""

import csv
import json
import os
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = {
    ".h5",
    ".hdf5",
    ".keras",
    ".onnx",
    ".pkl",
    ".pickle",
    ".pt",
    ".pth",
    ".ckpt",
    ".tflite",
    ".pb",
    ".safetensors",
    ".joblib",
    ".ipynb",
    ".xgb",
    ".ubj",
    ".npz",
    ".npy",
}


def bucket(p):
    parts = p.parts
    path = p.as_posix()
    if (
        p.suffix in {".db", ".sqlite", ".sqlite3", ".pem", ".key"}
        or p.name.endswith(".env")
        or p.name == ".env"
    ):
        return "local-state"
    if parts[0] in {".private", ".vscode", ".git"}:
        return "private"
    if parts[0] == ".test-tmp":
        if parts[1] in {"aegis-v3", "aegis-uci"}:
            return "local-experiment"
        return "scratch"
    if set(parts) & {
        "node_modules",
        ".venv",
        ".pytest_cache",
        ".ruff_cache",
        "__pycache__",
        ".next",
        ".next-test",
        ".next-dev",
        ".runtime",
    } or p.suffix in {".pyc", ".tsbuildinfo"}:
        return "dependency-or-cache"
    if p.suffix.lower() in MODEL or p.name in {"url_cnn.json", "saved_model.pb", "model.json"}:
        return "inspect-separately"
    for prefix, group in [
        ("artifacts/", "evidence-and-history"),
        ("web/artifacts/", "evidence-and-history"),
        ("extension/release/", "evidence-and-history"),
        ("extension/test-results/", "evidence-and-history"),
        ("backend/app/services/ml/", "model-code"),
        ("backend/app/services/", "analysis"),
        ("backend/app/", "server"),
        ("backend/alembic", "persistence"),
        ("backend/tests/", "tests"),
        ("web/tests/", "tests"),
        ("extension/tests/", "tests"),
        ("backend/", "environment"),
        ("web/", "dashboard"),
        ("extension/", "extension"),
        ("research/", "offline-research"),
        ("docs/", "documentation"),
        ("data/", "fixtures"),
        ("deploy/", "environment"),
        ("scripts/", "verification"),
        (".github/", "verification"),
    ]:
        if path.startswith(prefix):
            return group
    return "root"


def main():
    rows = []
    errors = []
    counts = Counter()
    for base, _folders, files in os.walk(
        ROOT, followlinks=False, onerror=lambda e: errors.append(type(e).__name__)
    ):
        for name in files:
            path = Path(base) / name
            relative = path.relative_to(ROOT)
            group = bucket(relative)
            try:
                size = path.lstat().st_size
            except OSError as e:
                errors.append(type(e).__name__)
                continue
            counts[group] += 1
            rows.append((relative.as_posix(), size, group))
    private = ROOT / ".private"
    private.mkdir(exist_ok=True)
    with (private / "AEGIS_inventory.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["relative_path", "bytes", "ledger_group"])
        writer.writerows(sorted(rows))
    info = {
        "scope": "File metadata immediately before packaging, including generated dependencies, prior artifacts and test scratch. No user data in this summary.",
        "files": len(rows),
        "by_group": dict(sorted(counts.items())),
        "errors": errors,
    }
    out = ROOT / "artifacts/aegis"
    out.mkdir(exist_ok=True, parents=True)
    (out / "inventory-summary.json").write_text(json.dumps(info, indent=2))
    print(info)
    if errors or counts["inspect-separately"]:
        raise SystemExit("Check unclassified items in the private inventory")


if __name__ == "__main__":
    main()
