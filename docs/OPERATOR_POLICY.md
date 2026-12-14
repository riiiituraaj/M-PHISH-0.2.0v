# M-PHISH X Operator Policy Template (v0.4.0)

This template defines the required operator, extension identity, privacy, retention, and incident-response policies that must be populated and signed off before staging or production deployment.

## 1. Licensing
- **Software source license:** Apache License 2.0 (see [LICENSE](../LICENSE)).
- **Third-party components & datasets:** Preserve attributions in [THIRD_PARTY.md](../THIRD_PARTY.md), bundled font OFL notices under `docs/licenses/`, and dataset terms (e.g., UCI PhiUSIIL CC BY 4.0) for any research artifacts.
- **Research weights:** Experimental weights under `artifacts/cnn/` remain excluded from production decisions (`production_eligible: false`).

## 2. Extension Identity & Service Binding
Operators deploying connected builds MUST replace all placeholder values in `deploy/operator-policy.example.json` (stored privately outside source control) and inject matching environment values:

| Parameter | Requirement | Placeholder |
| --- | --- | --- |
| `publisher_name` | Legal organization or maintainer name | `<OPERATOR_PUBLISHER_NAME>` |
| `support_email` | Monitored support address | `<security-or-support@operator.example>` |
| `security_contact` | Private vulnerability disclosure channel | `<security@operator.example>` |
| `privacy_policy_url` | Published HTTPS privacy disclosure | `https://<web-host>/privacy` |
| `extension_id` | Assigned Chrome Web Store 32-char `[a-p]{32}` ID | `<ASSIGNED_EXTENSION_ID>` |
| `api_origin` | Exact HTTPS API origin (no trailing slash) | `https://<api-host>` |
| `web_origin` | Exact HTTPS dashboard origin (no trailing slash) | `https://<web-host>` |

## 3. Mandatory Runtime Controls
- **Closed registration by default:** Keep `ALLOW_REGISTRATION=false` and `NEXT_PUBLIC_REGISTRATION=false` unless explicitly approved by the operator.
- **Model gating:** Keep `ML_CNN_ALLOW_UNGATED=false` in staging and production. Only checksum-verified artifacts with `release_gate == "passed"` and complete provenance may be loaded.
- **Collector egress isolation:** Enforce `deploy/collector-firewall.sh` on the dedicated Linux container host and verify private IP/DNS/port-80/443 restrictions prior to traffic.
- **Data minimization & retention:** Store only origin-level URLs (no paths/queries/fragments, form values, cookies, or raw HTML in reports) and schedule `python -m backend.app.manage retention` to purge expired reports and sessions.
- **Signing keys:** Configure `RECEIPT_SIGNING_SECRET` / Ed25519 signing key via secret manager (never committed to git) if enabling signed evidence receipts.

## 4. Incident Response & Revocation
1. Confirm incident scope using redacted `X-Request-ID` logs and owner-scoped audit records.
2. Rotate compromised session secrets, receipt signing keys, and database/Redis credentials.
3. Revoke active extension browser grants (`browser_grants` / sign-out) and pause queue dispatch if collector compromise is suspected.
4. Notify affected users per applicable regulatory timelines using `<security@operator.example>`.
