"""Runtime-only reproducible ZIP, read-back validation and policy inventory."""

import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
mode = sys.argv[1] if len(sys.argv) == 2 else "local"
if mode not in {"local", "production"}:
    raise SystemExit("Select local or production.")
runtime = root / ".runtime"
manifest = json.loads((runtime / "manifest.json").read_text())
files = [
    "manifest.json",
    "background.js",
    "content.js",
    "popup.js",
    "options.js",
    "popup.html",
    "options.html",
    "popup.css",
]
files += [f"icons/icon{size}.png" for size in (16, 32, 48, 128)]
output = root / "release"
output.mkdir(exist_ok=True)
archive = output / f"m-phish-{manifest['version']}-{mode}.zip"
inputs = {
    name: (
        (runtime if name.endswith(".js") or name == "manifest.json" else root) / name
    ).read_bytes()
    for name in sorted(files)
}
expected_permissions = {"tabs", "storage", "webNavigation", "alarms"}
hosts = []
if mode == "production":
    expected_permissions.update({"identity", "notifications"})
    hosts = [os.environ["MPHISH_API"] + "/*"]
if (
    manifest["manifest_version"] != 3
    or set(manifest["permissions"]) != expected_permissions
    or manifest.get("host_permissions", []) != hosts
    or manifest.get("optional_host_permissions")
    or manifest["background"] != {"service_worker": "background.js"}
    or manifest.get("externally_connectable")
    or manifest["content_scripts"]
    != [
        {
            "matches": ["http://*/*", "https://*/*"],
            "js": ["content.js"],
            "run_at": "document_start",
            "all_frames": False,
        }
    ]
    or "script-src 'self'" not in manifest["content_security_policy"]["extension_pages"]
):
    raise SystemExit("Unexpected permissions, worker or script scope.")
if any(
    b"Advanced developer mode" in data or b"http://localhost:8000" in data
    for data in inputs.values()
):
    raise SystemExit("Developer UI or service present.")
with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
    for name, data in inputs.items():
        info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o100644 << 16
        bundle.writestr(info, data)
with zipfile.ZipFile(archive) as bundle:
    if (
        bundle.testzip()
        or bundle.namelist() != list(inputs)
        or any(bundle.read(k) != v for k, v in inputs.items())
    ):
        raise SystemExit("Runtime ZIP mismatch")
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
(output / (archive.name + ".sha256")).write_text(
    f"{digest}  {archive.name}\n", encoding="ascii", newline="\n"
)
(output / f"manifest-{mode}.json").write_text(
    json.dumps(
        {
            "version": manifest["version"],
            "mode": mode,
            "files": list(inputs),
            "sha256": digest,
            "manifest": manifest,
            "status": "runtime archive read back",
            "store_approval": False,
        },
        indent=2,
    ),
    encoding="utf8",
    newline="\n",
)
print(f"Verified {archive.name} SHA256 {digest}")
