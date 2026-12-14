"""One verification entrypoint; stops on failure and records command outcomes."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--skip-install", action="store_true")
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
artifact = root / "artifacts" / "verification"
artifact.mkdir(parents=True, exist_ok=True)
if sys.platform == "win32":
    sys.stdout.reconfigure(errors="backslashreplace")
    temp = root / ".test-tmp"
    temp.mkdir(exist_ok=True)
    # pytest removes its base directory. Allocate a new one, never reuse a user path.
    os.environ["PYTEST_ADDOPTS"] = "--basetemp=" + chr(34) + tempfile.mkdtemp(dir=temp) + chr(34)
commands = []
if not args.skip_install:
    commands += [
        (root, [sys.executable, "-m", "pip", "install", "-r", "backend/requirements-dev.lock"]),
        (root, [sys.executable, "-m", "pip", "install", "-r", "backend/requirements-cnn.lock"]),
        (root / "web", ["npm", "ci"]),
        (root / "extension", ["npm", "ci"]),
    ]
commands += [
    (root, [sys.executable, "-m", "ruff", "check", "backend/app", "backend/tests"]),
    (root, [sys.executable, "-m", "ruff", "format", "--check", "backend/app", "backend/tests"]),
    (
        root,
        [
            sys.executable,
            "-m",
            "pytest",
            "backend/tests",
            "research/hostname_cnn/tests",
            "-q",
            "--junitxml=" + str(artifact / "backend.xml"),
        ],
    ),
    (root / "web", ["npm", "test"]),
    (root / "web", ["npm", "run", "typecheck"]),
    (root / "web", ["npm", "run", "build"]),
    (root / "extension", ["npm", "run", "package"]),
]
results = []
for cwd, cmd in commands:
    env = os.environ.copy()
    if sys.platform == "win32":
        env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    if sys.platform == "win32" and cmd[0] == "npm":
        cmd[0] = "npm.cmd"
    result = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        encoding="utf8",
        errors="replace",
    )
    name = str(len(results) + 1).zfill(2)
    (artifact / (name + ".log")).write_text(result.stdout + "\n" + result.stderr, encoding="utf-8")
    results.append(
        {"command": cmd, "cwd": str(cwd.relative_to(root)), "exit_code": result.returncode}
    )
    (artifact / "results.json").write_text(
        json.dumps({"recorded_at": datetime.now(UTC).isoformat(), "results": results}, indent=2)
    )
    print("PASS" if result.returncode == 0 else "FAIL", " ".join(cmd))
    if result.returncode:
        print(result.stdout[-3000:] + result.stderr[-3000:])
        raise SystemExit(result.returncode)
