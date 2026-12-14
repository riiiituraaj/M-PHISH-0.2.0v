# API contract

Public schema routes are disabled. See backend/app/contracts.py and backend/app/core/browser.py. JSON responses carry `success`, `data` or `error`, and a request correlation ID. Unknown fields are rejected. Request bodies are bounded to 32 KiB; protected responses are not cached.

All business routes require a session. Web mutations require an exact configured Origin; extension bearer requests require the bound allowlisted extension Origin. Health, readiness, login, operator-enabled registration, code exchange, browser renewal and disconnect are the limited unauthenticated exceptions. No API key belongs in client source.

| Route under `/api/v1` | Operation |
| --- | --- |
| `/auth/register`, `/auth/login`, `/auth/logout` | POST account/session actions |
| `/auth/session` | GET signed-in identity |
| `/auth/account` | DELETE current account and owned data |
| `/auth/pair`, `/auth/pair/exchange` | POST single-use extension pairing |
| `/browser/authorize` | POST signed-in web approval with state, exact callback and S256 challenge |
| `/browser/exchange`, `/browser/renew`, `/browser/disconnect` | POST bound browser request with one-time code and verifier or rotating renewal credential |
| `/browser/connections` | Web GET active grant indicator or DELETE all browser access for this account |
| `/ready` | Operator probe for migrated storage and configured queue |
| `/settings` | GET/PATCH account preferences |
| `/investigations` | POST queued job; GET owned, filtered/paginated history |
| `/investigations/{id}` | GET status/report; DELETE owned job |
| `/investigations/{id}/cancel`, `/retry` | POST bounded lifecycle action |
| `/investigations/{id}/evidence`, `/timeline`, `/graph` | GET authorized report sections |
| `/investigations/{id}/export?format=json` | GET authorized JSON or PDF export |
| `/dynamic-trust/evaluate` | POST bounded contextual observations; no training or target fetching |
| `/research/experiments` | GET stored evaluations only; force rerun forbidden |
| `/demo/scenarios` | GET fixtures; POST selected fixture route to run an isolated demo |
| `/admin/status`, `/admin/retention` | Administrator-only operations |

URLs are reduced to their origin, deliberately losing path-specific coverage. Observation fields describe categories and destinations, never credential values. Report contract 2.0 distinguishes rule risk, observation coverage, raw model probability, calibrated probability and unknown authenticity. Model and authenticity fields may be null. Consumers must preserve null rather than show 0% or 100%.

## Migration to 0.3.0

Report 2.0 gains optional aegis and risk_attribution fields. Read older reports without them. The legacy graph route is unchanged. Update extension clients before enabling cloud checks. Free-form page_fingerprint and session_id values now receive 422. Omit them and send only the documented category and count fields. Unconsented observations are dropped before job persistence. Browser sessions are limited to checking, submitting jobs, reading individual owned job IDs, reading the session and logout. Account-level settings, history lists, deletion, export, research and administration require web authentication. Developer pairing routes are disabled in production.

## Release 0.4.0

The investigation report can now contain an analyzers array of analyzer-1 records. Each includes an analyzer identifier, version, scope, status, elapsed milliseconds, evidence IDs and limitations. Error category, calibration and SHA-256 are optional. Research state indicates diagnostic output excluded from assessment. Disabled and missing observations do not certify a site. Existing stored reports can omit these fields. The dashboard reads the optional records and legacy graph. See backend/app/services/ml/registry.py, backend/app/analysis.py and web/lib/api.ts.
