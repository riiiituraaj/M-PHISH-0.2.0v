"""Loopback Caddy validation plus a temporary HTTPS account and queued job.

Uses PowerShell 7 to issue a temporary test identity. Does not install trust
roots, edit an existing proxy, or access existing accounts or databases.
"""

import hashlib
import json
import os
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
from browser_check import API_PORT, ROOT, WEB_PORT
from service_check import port
from stack_smoke import stack

CERT_SCRIPT = r"""
$ErrorActionPreference = "Stop"
$key = [System.Security.Cryptography.RSA]::Create(2048)
$request = [System.Security.Cryptography.X509Certificates.CertificateRequest]::new(
    "CN=localhost", $key, [System.Security.Cryptography.HashAlgorithmName]::SHA256,
    [System.Security.Cryptography.RSASignaturePadding]::Pkcs1)
$names = [System.Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder]::new()
$names.AddDnsName("localhost")
$request.CertificateExtensions.Add($names.Build())
$cert = $request.CreateSelfSigned([DateTimeOffset]::UtcNow.AddMinutes(-1), [DateTimeOffset]::UtcNow.AddHours(1))
[System.IO.File]::WriteAllText("cert.pem", $cert.ExportCertificatePem())
[System.IO.File]::WriteAllText("key.pem", $key.ExportPkcs8PrivateKeyPem())
$key.Dispose()
$cert.Dispose()
"""


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


@contextmanager
def proxy(binary, work, web_port, api_port):
    def call(*args):
        return subprocess.run(
            [binary, *args],
            check=True,
            timeout=20,
            env=env,
            cwd=work,
            capture_output=True,
            text=True,
        ).stdout

    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR"}
    }
    env.update(
        APPDATA=str(work),
        LOCALAPPDATA=str(work),
        HOME=str(work),
        USERPROFILE=str(work),
        XDG_CONFIG_HOME=str(work),
        XDG_DATA_HOME=str(work),
        WEB_HOST="dashboard.example.test",
        API_HOST="api.example.test",
    )
    template = ROOT / "deploy/Caddyfile"
    options = ["--config", str(template), "--adapter", "caddyfile"]
    call("validate", *options)
    parsed = json.loads(call("adapt", *options))
    check(parsed.get("apps", {}).get("http"), "Proxy adaptation failed")
    version = call("version").split()[0]
    subprocess.run(
        ["pwsh", "-NoProfile", "-NonInteractive", "-Command", CERT_SCRIPT],
        cwd=work,
        timeout=20,
        check=True,
    )
    cert = work / "cert.pem"
    (work / "key.pem").chmod(0o600)
    env.update(WEB_HOST=f"localhost:{web_port}", API_HOST=f"localhost:{api_port}")
    # Only the test copy uses a self-signed certificate, alternate ports and
    # loopback listeners. No DNS/ACME, privileged ports or admin API are used.
    local = (
        template.read_text()
        .replace("127.0.0.1:3000", f"127.0.0.1:{WEB_PORT}")
        .replace("127.0.0.1:8000", f"127.0.0.1:{API_PORT}")
    )
    for key in ("WEB_HOST", "API_HOST"):
        site = "{$" + key + "} {"
        check(local.count(site) == 1, "Unexpected proxy template")
        local = local.replace(site, site + "\n    bind 127.0.0.1\n    tls cert.pem key.pem")
    local = "{\n    admin off\n    auto_https off\n    persist_config off\n}\n" + local
    (work / "Caddyfile").write_text(local)
    process = subprocess.Popen(
        [binary, "run", "--config", "Caddyfile", "--adapter", "caddyfile"],
        cwd=work,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(
            verify=ssl.create_default_context(cafile=str(cert)), timeout=5, trust_env=False
        ) as c:
            api = f"https://localhost:{api_port}"
            for _ in range(60):
                check(process.poll() is None, "Caddy rehearsal startup failed")
                try:
                    resp = c.get(api + "/api/v1/health")
                except httpx.ConnectError:
                    time.sleep(0.2)
                else:
                    break
            else:
                raise RuntimeError("API unavailable through HTTPS")
            check(
                resp.status_code == 200
                and resp.headers.get("strict-transport-security") == "max-age=31536000",
                "API headers",
            )
            check(c.get(api + "/api/v1/ready").status_code == 404, "Readiness must be private")
            check(
                c.get(f"http://127.0.0.1:{API_PORT}/api/v1/ready").json()["data"]["queue"]
                == "available",
                "Internal readiness",
            )
            web = c.get(f"https://localhost:{web_port}")
            check(
                web.status_code == 200
                and web.headers.get("strict-transport-security") == "max-age=31536000",
                "Web headers",
            )
            yield cert, version
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)


def main():
    binary = shutil.which("caddy")
    check(binary and shutil.which("pwsh"), "Add Caddy and PowerShell 7 to PATH")
    web_port, api_port = port(), port()
    check(len({API_PORT, WEB_PORT, web_port, api_port}) == 4, "Select distinct rehearsal ports")
    web = f"https://localhost:{web_port}"
    api = f"https://localhost:{api_port}"
    with stack(https_origin=web) as (work, output), tempfile.TemporaryDirectory(dir=work) as temp:
        from backend.app.contracts import RegistrationCredentials
        from backend.app.manage import create_account, db

        email = "smoke-" + secrets.token_hex(8) + "@example.test"
        password = secrets.token_urlsafe(25)
        try:
            create_account(RegistrationCredentials(email=email, password=password))
        finally:
            db.engine().dispose()
        with proxy(binary, Path(temp), web_port, api_port) as (cert, version):
            smoke = Path(temp) / "smoke.json"
            subprocess.run(
                [
                    sys.executable,
                    "scripts/smoke.py",
                    "--web",
                    web,
                    "--api",
                    api,
                    "--ca-file",
                    str(cert),
                    "--out",
                    str(smoke),
                ],
                check=True,
                timeout=90,
                env=dict(os.environ, SMOKE_EMAIL=email, SMOKE_PASSWORD=password),
            )
            report = json.loads(smoke.read_text())
        result = {
            "scope": "Windows loopback. Original Caddyfile validated and adapted. Alternate hosts, ports and ephemeral TLS certificate for HTTP smoke. Production API settings, closed registration, ordinary user, disposable PostgreSQL and Redis, RQ SimpleWorker. No Linux, Docker, public DNS, public certificate, collector or browser frontend integration in this run.",
            "version": version,
            "config_sha256": hashlib.sha256((ROOT / "deploy/Caddyfile").read_bytes()).hexdigest(),
            "validated": True,
            "adapted": True,
            "private_readiness": True,
            "hsts": True,
            "trusted_test_tls": True,
            "secure_cookie": True,
            "smoke": report,
        }
        (output / "proxy-check.json").write_text(json.dumps(result, indent=2))
        print("Verified loopback HTTPS", version)


if __name__ == "__main__":
    main()
