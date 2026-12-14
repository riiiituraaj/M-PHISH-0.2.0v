> Historical 0.3.0 record. For current results and commands use [the 0.4.0 assessment](AEGIS_RELEASE.md) and [hosting guide](HOSTING.md).

# M-PHISH X • Release assessment • 13 December 2026

**NO-GO for public release on 14 December.** Version 0.3.0 is a **development build** for internal evaluation. No public preview or reduced scope has been approved. Local builds and controlled tests passed. Production, independent detection, legal review and distribution remain open.

## 1. Executive summary

The strongest verified path starts with an account-free check and adds separately authorized account checks on a developer build. Chromium completed a real local approval, renewal and revocation cycle. A separate account-free runtime ZIP was loaded and tested. Neither artifact is authorized for publication.

## 2. Original repository assessment

The supplied 0.2.0 snapshot had a service, isolated collector, owned jobs, evidence rules, offline research and Chromium extension. There was no Git history in the workspace. The aggregate baseline initially failed during pytest setup because Windows denied access to its temporary directory. Using a workspace directory allowed 44 backend, six web and 13 extension unit tests to pass. The homepage referenced absent session properties and blocked the production build. The old dashboard journey could not run against a successful baseline build. The loaded extension timed out on its final screenshot. See local artifacts/baseline-020, especially retry.log, build.log and extension.log. The November report is historical.

## 3. Implemented changes

[Changes and migration notes](../CHANGELOG.md) cover v0.3.0. The API security boundary, extension and dashboard remain separate. The base contract stays at 2.0. Omit retired free-form fingerprint and session fields. Legacy pairing is development-only. Approval, consent and browser-session lifetime are distinct.

## 4. Architectural improvements

[Migration 0005](../backend/alembic/versions/0005_extension_grants.py) adds authorization and renewal records. [Browser service](../backend/app/core/browser.py) handles short grants and revocation. [API](../backend/app/api.py) applies capacity checks on create and retry and exposes a dependency probe. [Observations](../backend/app/services/observations.py) reuses the bundled suffix extractor without caching private target results. SQLite is the only database tested in this run.

## 5. AEGIS methodology

**Partially implemented.** An additive versioned graph drives action-specific guidance. It carries source, time, quality, limitations and evidence references. Controlled checks cover form association, missing observations, contextual providers, graph validation, decision sensitivity and duplicates. [Action policy](../backend/app/services/context/aegis.py) and [tests](../backend/tests/test_aegis.py). [Risk rules](../backend/app/services/risk/engine.py) use point caps and one strongest finding per category. A severity floor can exceed the sum of those points. No probability is inferred. Sensitivity analysis is offline only. Reference coverage, historical supersession, configurable policy variants, regional verification and representative evaluation remain incomplete.

## 6. Consumer experience

**Implemented and verified** for tested journeys. [Homepage](../web/app/page.tsx) includes a local address check, private investigation opt-in and signed-in recent reports. [Report view](../web/components/report.tsx) separates advice, missing checks, graph, technical evidence and optional [receipt](../web/lib/receipt.ts). Keyboard skip navigation and widths of 390, 768 and 1440 pixels were checked. Full keyboard, screen-reader and WCAG review are outstanding.

## 7. Extension onboarding before and after

Previously a developer had to manually configure the service, allowlist an ID and transfer a code. [Options](../extension/src/options.ts) now starts local checks immediately. The account-enabled development build opens an approval page, receives the exact Chromium callback and offers separate sharing settings. [Connection code](../extension/src/connection.ts) was exercised on loopback. The packaged local ZIP deliberately has no connection option. Production connection is **blocked by external dependency**.

## 8. Security improvements

S256 exchange uses a one-use 90-second code. Check-scoped access lasts up to 15 minutes with rotation through an eight-hour grant. Reuse revokes the family. Signing out revokes browser grants. Extension review checks the current document and action and requires a trusted click. See [browser tests](../backend/tests/test_browser.py), [extension fixture](../extension/tests/browser.py) and [threat model](threat-model.md). A private review of the actual production build is still required. Package dependency checks covered 44 runtime Python pins and both npm projects. First scans flagged filelock and Next.js. Repeat scans found no known advisories in scope after updates to 4.5.3 and 15.5.29. See artifacts/verification/*-audit.json. No blanket assurance follows.

## 9. Privacy and limitations

The [privacy disclosure](privacy.md) covers origins, consent, session storage, operator records and deletion. Origins can reveal browsing interests. Page-specific checks omit private URL components. The collector can see public HTML. Field categories never require entered values. An unsigned receipt detects accidental changes when compared with its original digest. Downloaded copies survive account deletion. The extension cannot protect every frame, script or download. Server revocation after offline disconnect requires a web action or expiry.

## 10. Test execution

**Implemented and verified** within these local scopes. Windows, Python 3.12.6, Node 24.18.0, Playwright 1.66.0 and Chromium 160.0.8195.19. Counts represent checks within each suite. Some flows overlap.

| Verification | Result | Evidence |
| --- | --- | --- |
| Locked installs, Python lint and format, TS checks, production web build and packaging | 10 aggregate steps passed | artifacts/verification/results.json |
| Backend | 62 passed, no skips, one TestClient deprecation warning | artifacts/verification/backend.xml |
| Web unit and extension unit | 9 and 17 passed, no skips | artifacts/verification/07.log and 10.log in workspace, structured summary in bundle |
| Controlled dashboard Chromium | 10 passed | web/artifacts/browser/results.json |
| Loaded developer extension with controlled API | 9 passed | extension/test-results/browser-results.json |
| Unpacked runtime ZIP | 8 passed | extension/test-results/archive/browser-results.json |
| Real API, SQLite, loaded extension and dashboard | 8 passed including actual cancellation, approval, automatic renewal and disconnect | artifacts/verification/integration.json |
| Signed-out connection variant | 10 passed, including sign-in inside Chromium’s authorization window, service worker shutdown, restart and subsequent renewal | artifacts/verification/signed-out.json |
| Real dashboard without extension | 8 passed including sign-in, receipt export, revocation and deletion. Callback intercepted for this separate run | artifacts/verification/dashboard-integration.json |

No skipped check is counted. Older Chromium launches with extension flags timed out. Final runs use Chromium for Testing in disposable profiles with private Playwright pipes. npm blocked esbuild’s postinstall script. The installed platform binary still built both extension variants. The Python environment was reused. Clean Linux/Node 22 execution has not been observed. [Reproduction](testing.md).

## 11. Performance measurements

One thousand sequential warm in-process quick checks on a repeated origin had median 0.035 ms and p95 0.063 ms. This excludes HTTP, authentication, queue, collection and inference. See artifacts/verification/rule-benchmark.json. In one connected browser run, Chromium plus extension worker startup took 562.2 ms, a single authenticated loopback quick request took 183.8 ms, navigation to the history heading took 194.9 ms and direct job subprocess execution took 1544.6 ms. See integration.json. These are single local samples. Queue delay, full collection latency and sustained capacity remain unmeasured.

The [paired browser cost check](../scripts/browser_cost.py) used three fresh profiles per mode, each performing 12 intercepted same-origin navigations with 150 ms dwell. See artifacts/verification/browser-cost.json. Median cumulative CPU time was 1116.1 ms without the extension and 1201.3 ms with local protection. This counts browser processes present at both sampling points and misses process churn. Median final page JavaScript heap was 6,080,280 and 9,371,272 bytes respectively. Heap samples exclude extension worker memory and are affected by garbage collection. This small controlled sample does not estimate whole-browser RAM or typical user overhead.

## 12. Detection evaluation

**Blocked by external dependency.** No licensed independently labelled real data or validated model. The [model card](ML_MODEL_CARD.md) retains the 95% precision, 90% recall and maximum 1% false-positive targets. No achievement is claimed. [Data requirements](DATASETS.md) include the remaining temporal and subgroup work. Software fixtures do not establish accuracy.

## 13. Competitive differentiation

[Comparison matrix](COMPARISON.md) distinguishes vendor descriptions and local tests. Action guidance, known limitations, local controls and inspectable evidence can be compared under a shared protocol. No equivalent trial or superiority result exists.

## 14. Patent and disclosure review

**Partially implemented.** A private technical review and preliminary literature comparison were prepared separately. No patent filing, novelty opinion, inventorship determination or right to publish has been verified. **Disclosure approval is a separate release blocker.** Keep source and runtime packages private pending operator and professional review.

## 15. Deployment verification

**Implemented but not fully verified.** Local API startup configuration, migrations, readiness and SQLite behavior were exercised. Both Compose documents and CI YAML parsed. Static checks covered collector environment, port scope, closed registration and migration ordering. See local artifacts/verification/templates.json. Docker, PostgreSQL server, Redis server and an authorized remote environment were unavailable here. [Deployment](deployment.md) and [operations](OPERATIONS.md) describe staging, retention, recovery and rollback.

## 16. Browser distribution

**Blocked by external dependency.** The tested ZIP contains only local runtime files. [Distribution guide](EXTENSION_RELEASE.md) includes permissions, installation, troubleshooting, drafts and fixed-service packaging inputs. Test screenshots are under extension/test-results/archive. An operator-owned domain, publisher identity, reviewed store assets, real support contact, production build, submission and approval are outstanding.

## 17. Remaining blockers

No approved host, secrets injection, release identity, commercial license decision, publisher, legal contacts, disclosure approval, independent security assessment or validated detection corpus. No evidence of PostgreSQL concurrency, Redis recovery, Linux collector egress enforcement, backup restore, monitoring, load or browser-matrix completion. Offline account switching and long-running session behavior need expanded tests. [Acceptance matrix](FEATURE_MATRIX.md).

## 18. Disabled experimental features

**Disabled** in the supplied configuration are model inference, visual/OCR capture and external AI selection. Cross-account correlation is unavailable. Regional intelligence, critical Hindi and Assamese warnings, QR decoding and large-scale intelligence integrations are **not implemented**. No official regional reference list has been invented.

## 19. Artifact locations

- artifacts/release/m-phish-source-0.3.0.zip and SHA256SUMS contain the internal review bundle and its external digest.
- artifacts/release/source-inventory.json, sbom.json and secret-scan.json contain per-file digests, dependency inventory and limited secret-pattern results. The scan covers selected patterns and read-back of both ZIPs. It cannot establish absence of all secrets.
- extension/release/m-phish-0.3.0-local.zip, its adjacent .sha256 and manifest-local.json describe the local runtime package. Older 0.2.0 files are historical.
- web/.next is the locally built dashboard. Rebuild images from the locked sources for the actual environment. Browser profiles, raw command logs, private notes and databases are excluded.

## 20. Required operator actions

1. Keep distribution on hold. Review disclosure with qualified counsel. Establish project licensing, third-party notices, support, privacy and private reporting channels.
2. Provision a private Linux staging environment, TLS and same-site web/API domains, private PostgreSQL and Redis, image registry, scoped secret injection, access controls, monitoring and encrypted backups. Assign a publisher and exact extension identity.
3. Populate deploy/production.env.example through the approved environment. Keep registration closed. Build immutable images and the fixed-service ZIP using [the release guide](EXTENSION_RELEASE.md). Validate host network policy before starting collection.
4. Rehearse migration 0005, restore and rollback. Prove isolation, concurrency limits, queue restart, cancellation, expiry, deletion, no-history retention, load, alert routing and revocation with the intended infrastructure. Validate the final browser approval and interaction flows across supported browsers and assistive technologies.
5. Supply licensed labelled observations and complete the frozen detection protocol. Retain disabled features until their own acceptance gates pass. Obtain written approval for any narrower scope.
6. Only after the relevant gates and explicit publication authorization, submit the final reviewed store artifact and deploy approved digests. Record actual outcomes and repeat remote smoke checks.

## 21. Final classification

**Development build.** Local checks passed. Essential full-scope acceptance, independent security review and production identity checks remain incomplete. No preview or general availability classification is assigned.

## 22. Decision

**NO-GO for the intended public launch on December 14, 2026.** Continue private testing. No external publication, deployment or store submission was performed.
