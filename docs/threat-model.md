# Threat model and residual risks

Assets: account credentials/sessions, private reports, provider secrets, service network, queue capacity and users' interpretation of evidence. Untrusted boundaries include target URLs/DNS/redirects/content, browser messages, model artifacts and provider output.

Controls implemented and regression-tested include owner-scoped access, exact-origin checks, opaque hashed sessions, bounded schemas/quotas, single-use pairing, DNS/redirect/IP restrictions, peer verification, subprocess deadline, escaped exports, safe output rendering, client/server provenance separation, stale-result invalidation, offline model training and provider output grounding.

Deployment must independently enforce collector egress. Application URL checks alone are insufficient against network/configuration mistakes. Real Linux firewall behavior, PostgreSQL locking, Redis crash recovery and restore rehearsal remain unverified. Create and retry use a shared transaction lock on PostgreSQL and immediate writes on SQLite. Validate the global limit under concurrent staging load before relying on it.

A malicious page can remove or spoof page-injected warnings and transmit data outside native submissions. The extension owns the continuation UI and binds each pending review to one browser document and action. Injected notices remain untrusted. A hostile page can change its own behavior during submission. DOM categories and client observations are claims with separate provenance. Synthetic language, brand mentions, TLS and shared infrastructure alone do not establish fraud or legitimacy.

No real-world detection operating point, independent penetration test, uptime commitment or legal certification is claimed. See FEATURE_MATRIX.md for incomplete feature-specific validation.

## Browser and receipt boundaries

Authorization approval requires an authenticated dashboard, an approved extension identity, exact callback, state and S256 proof at redemption. Grants rotate on use and retain spent digests until grant expiry or revocation. Offline disconnect removes the local copy and may leave the server grant active. Use web settings to revoke all browser access. Trusted session storage limits exposure to web content but cannot protect against a compromised browser or OS. Script policy still permits inline scripts for Next.js hydration. Review a nonce-based configuration before broader exposure.

A receipt contains only selected action metadata and a recomputable digest. Anyone with the file can replace it. It can reveal the destination to other users of the device. Private exports and backups require separate handling. Do not infer identity or fraud from a checksum.
