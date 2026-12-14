# Acceptance matrix · 0.4.0

| Capability | Status | Evidence and boundary |
| --- | --- | --- |
| Local setup and native action review | Implemented and verified | extension/tests/browser.py, archive/browser-results.json. Main-page forms and direct software links only |
| Connected developer build | Implemented and verified | scripts/browser_check.py and artifacts/verification/integration.json. Actual local Chromium callback, cancellation, renewal and disconnect |
| Production connection | Blocked by external dependency | Approved service origins, publisher ID and staging missing |
| Restart, races and account switching | Partially implemented | Chromium worker shutdown and renewal passed in signed-out.json. Cross-device changes and offline revocation need broader testing |
| Public address check and signed-in history | Implemented and verified | web/tests/browser_smoke.py and dashboard-integration.json. Address check stays local |
| Ownership, roles, deletion and exports | Implemented and verified | backend/tests/test_api.py, test_browser.py and test_jobs_ml_exports.py. SQLite and isolated PostgreSQL |
| Queue capacity, cancellation and retries | Implemented but not fully verified | SQLite, PostgreSQL and Redis rehearsal in services.json passed. Production Linux worker and service failover pending |
| Passive collector and transport | Implemented but not fully verified | backend/tests/test_security.py and test_review_regressions.py. No host egress verification or registration source |
| Per-form graph and action guidance | Implemented and verified | backend/tests/test_aegis.py. Controlled bindings, schema, cross-form isolation, missing data and counterfactual checks |
| Identity and recipient context | Partially implemented | Catalog sources limited. Matches and provider context cannot certify authorization |
| Receipt export | Implemented and verified | web/tests/receipt.test.mjs and dashboard-integration.json. Local and unsigned |
| Pressure, synthetic, privacy and download indicators | Implemented but not fully verified | backend/app/services. No attribution, malware or accuracy certification |
| Owned campaign similarity | Partially implemented | Existing endpoint hashes only. No shared owner history or validated campaign classification |
| Optional external explanation selection | Disabled | Fallback and invalid-output tests exist. No live provider enabled |
| Model deployment and OCR | Disabled | The UCI hostname experiment failed recall. No approved artifact or validated OCR |
| Indian regional verification and multilingual warnings | Partially implemented | Neutral English title terms in test_regions.py. No authoritative regional dataset or reviewed translations supplied |
| Browser and human accessibility | Partially implemented | Responsive screenshots and keyboard checks. No WCAG conformance claim |
| Operator provisioning and local HTTPS | Implemented and verified | test_provisioning.py and proxy-check.json. Native Windows processes and an ephemeral test certificate |
| Deployment and distribution | Blocked by external dependency | See AEGIS_RELEASE.md |
| Independent patent and licensing review | Blocked by external dependency | Operator and professional review required |
