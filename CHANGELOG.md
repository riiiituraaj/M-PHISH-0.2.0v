# 0.4.0 · 14 December 2026

Private review release. Restored shared domain parsing and fixed queue dispatch. Added bounded model execution and analyzer provenance, a documented CPU experiment, English title context, a redesigned local-first dashboard and Atlas, opt-in Chromium setup and verified signed-out approval. See [release evidence, experimental exclusions and operator actions](docs/AEGIS_RELEASE.md).

# M-PHISH X changes

## 0.3.0 · 2026-12-13 · local development

- Added a local first-run experience and a separate account-connection build. Browser approval and observation sharing are separate decisions. Reconnect after a restart or the eight-hour grant limit.
- Supported native form and direct software link continuation now occurs on extension-controlled screens. Users must review again after the page or action changes.
- Restored the dashboard production build, added local address checks and simplified private results and optional receipt downloads.
- Added optional per-action assessments to report 2.0. Separated aggregate browser categories from specific form bindings. Fixed role of unused category weights, reused the bundled suffix parser and tightened queue admission.
- Upgraded Next.js to 15.5.29, filelock to 4.5.3 and the test harness to Playwright 1.66.0.
- Run migration 0005 before deploying. Cloud sharing resets to local mode on extension update. See [API compatibility](docs/api.md) for stricter request validation and [operations](docs/OPERATIONS.md) for rollback.
- Production, store and disclosure gates remain open. [Release assessment](docs/RELEASE_READINESS.md).

Earlier releases are recorded in [0.2.0](CHANGELOG_v0.2.0.md) and [0.1.0](CHANGELOG_v0.1.0.md). Historical results do not describe this build.
