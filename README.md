# M-PHISH X

**Know before you trust.**

Paste a link to check its address before you share anything. The first check happens in your browser. It explains what stands out and what the address alone cannot tell you. The browser extension can also pause a sensitive form or a software download while you review where it leads.

**14 December 2026 · 0.4.0 private review.** No hosted service or store listing is approved. [Release evidence and decision](docs/AEGIS_RELEASE.md) · [Start locally and rehearse deployment](docs/HOSTING.md) · [Integration ledger](docs/INTEGRATION_LEDGER.md).

## Installation and browser protection

The [local test package](extension/release/m-phish-0.4.0-local.zip) is for developers evaluating this build. Extract it to a new directory and load that directory as an unpacked extension in a dedicated Chromium test profile. Choose **Use local protection**. No account is required. See [installation, permissions and troubleshooting](docs/EXTENSION_RELEASE.md).

Select the toolbar icon to check an address or pause protection. When a supported action pauses, open its review and check both the website and recipient. If you don’t recognize the recipient, cancel and open the organization’s website independently. The extension cannot monitor every way a website sends data.

## Privacy

The website’s first address check stays on your device. A separate signed-in investigation sends the origin, which includes the scheme, host and port. It leaves out paths, queries and fragments. The service may inspect the public page at that origin.

In a connected build, choose **Connect account** and approve access. Sharing still requires a separate choice. Cloud checks can disclose which sites you visit and the categories of information requested. The local ZIP has no account connection. [Privacy and deletion](docs/privacy.md).

## Understanding the result

A warning explains why an action warrants review. Missing information stays visible. A check cannot guarantee safety, verify a business, inspect all scripts or certify downloaded software. Use **View technical details** for the evidence, coverage, relationships and timeline. A downloaded receipt is an unsigned snapshot. Delete it separately when you no longer need it.

## Architecture

The Next.js dashboard and Chromium MV3 extension use a FastAPI service. Account sessions and owned investigations are persisted with SQLAlchemy and Alembic. PostgreSQL is the production target. SQLite supports local work. The dispatcher queues committed jobs with Redis/RQ. A worker obtains bounded observations from a separate passive collector and creates a report. The base report contract is 2.0 with evidence-policy-v2. New report sections identify their own schema and policy versions.

[Architecture](docs/architecture.md) · [API and migration](docs/api.md) · [Feature matrix](docs/FEATURE_MATRIX.md)

## Developer setup

Use Python 3.12 and a recent Node.js release. CI targets Node 22. Local verification used Node 24. Run from the project root with an activated virtual environment. Keep local environment files out of source control. Supply configuration as process environment variables.

The recommended containerized local stack runs PostgreSQL, Redis, the API, dispatcher,
worker, passive collector and Next.js dashboard together. The collector is attached
only to an internal Docker network with no outbound route; it cannot fetch public
sites in this local stack. Do not start a host-networked collector or enable public
collection until the host egress policy has been applied and verified.

```sh
docker compose --env-file deploy/local.env up -d --build
docker compose --env-file deploy/local.env ps
docker compose --env-file deploy/local.env run --rm extension-builder
```

The extension builder is an optional Docker Compose `tools` profile service. It
packages the Chromium extension into `extension/release/`; load the unpacked
runtime or ZIP only in a dedicated test profile. The browser extension itself
cannot run inside a Linux container because it requires Chrome or Chromium.

```sh
python -m pip install -r backend/requirements-dev.lock
npm --prefix web ci
npm --prefix extension ci
python -m alembic -c backend/alembic.ini upgrade head
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

If Uvicorn reports that port 8000 is already in use (Windows `WinError 10048`), do not start a duplicate API. Check the existing service in PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/ready
```

If it responds, an API is already running. `"queue": "unconfigured"` means it is reachable but not ready to process investigation jobs; verify its queue and worker configuration before using it. Environment changes only affect a newly started process. Stop or restart only an API process you own. To run a second API on another port, start it with `--port 8002` and set `$env:NEXT_PUBLIC_API_URL = "http://localhost:8002"` in the dashboard terminal before starting Next.js.

In another terminal run `npm --prefix web run dev` and open http://localhost:3000. The API defaults to http://localhost:8000. Account creation is available by default in development; set ALLOW_REGISTRATION=false on the API and NEXT_PUBLIC_REGISTRATION=false on the dashboard to close it locally. Production registration stays closed unless explicitly approved; enabling it requires both flags to be set to true. Set EXTENSION_IDS before API startup for connected tests. The [browser test runner](scripts/browser_check.py) handles this automatically in a temporary test environment.

With the default file-backed SQLite database and no `REDIS_URL`, the development API automatically starts a separate investigation worker. It checks for pending jobs twice a second when idle and restarts if it exits. Check [local readiness](http://localhost:8000/api/v1/ready) for `"queue": "available"` and `"worker": "local"`. The automatic worker follows the API lifetime. For manual control set `LOCAL_WORKER=false` before starting the API and run `python scripts/local_worker.py` in another terminal using the same database.

When `REDIS_URL` is supplied, start Redis, `python -m backend.app.jobs` and `python -m backend.app.worker` as separate services on Linux. Missing or network-isolated collection limits coverage to address and other available evidence. A completed report may correctly say there is insufficient evidence. The local Compose template expects an injected LOCAL_DB_PASSWORD and matching LOCAL_DATABASE_URL for the db service.

### Optional local CNN research

The local CNN can be enabled for research diagnostics without enabling collection.
Keep `CRAWLER_URL` unset; use synthetic fixtures or an authorized, isolated staging
environment for page-level evaluation. The model remains research-only and must not
be used for production decisions.

For offline report diagnostics, set the checksum-pinned model before starting or
restarting the API:

```powershell
$env:ML_CNN_ARTIFACT_PATH = "$PWD\artifacts\cnn\url_cnn.json"
$env:ML_CNN_ARTIFACT_SHA256 = "faa6b8c188efe1996f15243964e543b3b41c56bdaed7ef04973ecf55a265e6ee"
$env:ML_CNN_ALLOW_UNGATED = "true"
$env:ML_RESEARCH_RESULTS = "$PWD\artifacts\cnn\results.json"
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Then run `npm --prefix web run dev` in another terminal. Signed-in users can
open **Research** for the stored benchmark and its limitations. **View technical
details** on an investigation shows collector availability, observed evidence,
CNN branch, calibrated and raw outputs, threshold, artifact digest and analyzer
timings. The CNN is deliberately marked research-only and does not change the
risk score or action decision: its current upper 95% false-positive bound is
above the project's release limit, and live-page extraction has not been
validated. These local settings are for development only; never enable the
ungated model in production. The collector accepts only bounded passive
page HTML and does not execute page scripts or submit forms. Its application-level
URL checks do not replace network egress isolation.

## Tests, research and release

Run `python scripts/verify.py` for locked installations, checks and builds. See [testing](docs/testing.md) for browser, audit and packaging commands. The verification logs describe local software behavior only.

The new [dual-head CNN](artifacts/cnn/README.md) reached **98.89% accuracy and 98.51% phishing recall** on 27,521 held-out PhiUSIIL hostnames with published page measurements. The hostname-only fallback reached 82.03% accuracy and 81.07% recall. The model remains an opt-in local diagnostic. The upper 95% false-positive bound exceeded 1%, and live HTML extraction has yet to be validated. [Weights](artifacts/cnn/url_cnn.json) · [Results](artifacts/cnn/results.json) · [Dashboard](artifacts/cnn/screens/evaluation.png).

The archived 0.4.0 experiment used the earlier [hostname CNN](docs/model-manifest-v1.json). The [model card](docs/ML_MODEL_CARD.md), [dataset requirements](docs/DATASETS.md) and [comparison scope](docs/COMPARISON.md) describe remaining evaluation work. Demo pages are isolated fixtures.

## Security and deployment

Read [security policy](SECURITY.md), [threat model](docs/threat-model.md), [deployment](docs/HOSTING.md) and [operations and rollback](docs/OPERATIONS.md). No hosting destination, publisher, support contact, project redistribution license or disclosure approval has been established. [Third-party attribution](THIRD_PARTY.md) · [Changes](CHANGELOG.md).
