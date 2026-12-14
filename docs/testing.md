# Verification guide · 0.4.0

Use a fresh checkout, a Python 3.12 virtual environment, Node 22 or 24 and free loopback ports. The captured run used Windows, Python 3.12.6, Node 24.18.0 and Playwright 1.66.0. The test runners use disposable services and profiles. Never reuse production accounts, secrets or databases.

## Clean installations and controlled checks

In a POSIX shell with the virtual environment active, choose the same port values at build and test time.

```sh
export LOCAL_WEB_PORT=18301 LOCAL_API_PORT=18080
export NEXT_PUBLIC_API_URL=http://localhost:18080 NEXT_PUBLIC_REGISTRATION=true
export AEGIS_TEST_BUILD=true
python scripts/verify.py
python -m playwright install chromium firefox webkit
python scripts/browser_check.py --web --matrix
python scripts/visual_check.py
python scripts/browser_check.py --dashboard
python scripts/browser_check.py --real
python scripts/browser_check.py --real --signed-out
python scripts/browser_check.py --real --account-change
python extension/tests/browser.py
python extension/tests/browser.py --archive
python scripts/dependency_check.py
python scripts/benchmark.py
python scripts/browser_cost.py
python scripts/release.py --ci
```

The aggregate installs locked Python and npm dependencies including offline research packages. This can require substantial temporary space, especially on Linux with PyTorch. The supplied Windows training lock records versions for the measured host. Validate the platform-specific wheel set before using a different host. Reuse an existing complete environment with `python scripts/verify.py --skip-install`. AEGIS_TEST_BUILD selects .next-test so a development server can retain .next. After tests unset LOCAL_WEB_PORT and LOCAL_API_PORT and rebuild the source extension for default localhost ports.

The matrix intercepts product API calls and covers Chromium, Firefox and WebKit. The visual check disables WebGL and tests responsive layout and reduced motion. The standalone dashboard test uses migrated SQLite, loopback FastAPI and an explicit worker process. Its web approval callback is intercepted. The three real extension cases use Chromium's own identity flow. Signed-out approval covers sign-in and worker restart. Account change covers logout, privacy across users and offline disconnection. The separate extension tests load the developer build and extracted local ZIP in fresh profiles. Browser behavior outside these controlled configurations remains unverified.

## Queue and model evidence

Run `python scripts/service_check.py` and `python scripts/stack_smoke.py` with private disposable PostgreSQL tools, redis-server and psutil on PATH or in the virtual environment. They create their own temporary databases. The stack smoke also requires the built dashboard with matching ports. On this Windows host PostgreSQL 17.12, Redis 7.4.11 and RQ SimpleWorker were used. The production RQ worker requires its own Linux rehearsal.

Run `python scripts/proxy_check.py` with PowerShell 7 and Caddy on PATH in addition to those prerequisites. The [tested Caddy release](https://github.com/caddyserver/caddy/releases/tag/v2.11.9) was verified against the publisher archive digest. The script validates the unmodified Caddyfile and runs a loopback-only copy with a temporary certificate and key. A dedicated test client trusts this certificate only for the rehearsal. No machine trust roots or running Caddy instances are changed. A fresh ordinary account is created in the disposable database. The server runs in production mode with closed signup. Readiness is checked on the internal port. The rehearsal verifies HTTP routing through TLS, an authenticated job and cleanup. The separate browser runs use development origins.

For the private CPU experiment follow [model reproduction](AEGIS_RELEASE.md). Use an isolated development process, set ML_CNN_ARTIFACT_PATH and ML_CNN_ARTIFACT_SHA256 to the independently reviewed local JSON and digest, and set ML_CNN_ALLOW_UNGATED=true for the diagnostic run only. ML_RESEARCH_RESULTS points to the matching results.json. Repeat `python scripts/browser_check.py --dashboard` to require the actual diagnostic in the report. Clear those variables before other tests. Never enable the override in production.

The normal review bundle command `python scripts/release.py` requires the full local evidence set including the pre-change baseline, experiment and stack measurements, display captures, dependency and HTTPS checks, isolated rebuild evidence, Compose checks and inventory. Use `python scripts/inventory.py` only in a private workspace. It writes a path-level CSV outside the review bundle. The --ci option writes a distinct bundle without local service, model and baseline claims as executable CI results. The hosted CI definition itself was not run here.

Validate the current allowlisted archive against SHA256SUMS and review secret-scan.json and the nested runtime manifest. The scanner checks a limited set of byte patterns. Historical audit logs belong to prior builds. Obtain a current independent dependency, security and privacy review before distribution.
