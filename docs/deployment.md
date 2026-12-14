> Historical 0.3.0 record. For current results and commands use [the 0.4.0 assessment](AEGIS_RELEASE.md) and [hosting guide](HOSTING.md).

# Deployment path: Linux Docker with private PostgreSQL and Redis

Status: configuration prepared, not runtime verified or deployed. This Windows workspace has no Docker runtime and no verified M-PHISH hosting destination. Historical service URLs are not deployment authorization. Do not expose the API or collector until the following gates pass in an authorized Linux staging environment.

1. Provision private PostgreSQL/Redis with scoped TLS credentials, a dedicated private Docker network, encrypted backups, an HTTPS reverse proxy, and an operator-controlled domain. Supply secrets via the deployment environment, never images or source. Use deploy/production.env.example for the variable inventory. Set exact WEB_ORIGINS and approved EXTENSION_IDS; keep ALLOW_REGISTRATION=false.
2. Build backend from the repository root (`docker build -f backend/Dockerfile ...`) and dashboard from `web/`, supplying its public HTTPS API URL as NEXT_PUBLIC_API_URL build argument. Push only to an approved registry. Record immutable image digests in BACKEND_IMAGE and WEB_IMAGE. Verify locks and scans first.
3. Review `deploy/collector-firewall.sh` against host routing and the configured collector address 172.31.90.10. Apply it on the Docker host before starting collection. It installs dedicated DOCKER-USER/INPUT restrictions without flushing global rules; apply during a controlled maintenance window. Prove private/link-local/metadata/loopback and IPv6 cannot be reached from the collector, including redirects and mixed DNS responses. Validate host DNS resolution separately. A script existing in source is not evidence of enforcement.
4. Set PRIVATE_NETWORK, DATABASE_URL, REDIS_URL, WEB_ORIGINS and EXTENSION_IDS. Run `docker compose -f deploy/compose.production.yml config` with secrets protected from logs, then `up -d`. Migration completes before API/dispatcher/worker startup. No development server or source bind mount is used. The collector has no persistence/provider secrets.
5. Create an administrator with the local management command inside an approved operator session. Keep account creation controlled. Configure reverse-proxy request limits, HTTPS/security headers, narrowly trusted proxy addresses and restricted health/admin exposure. Verify cross-origin cookies with the actual site topology; Strict cookies require a suitable same-site deployment.
6. In staging, verify health, login/logout, two-account history isolation, safe investigation completion, queue restart, collector failures, expiry, cancellation, exports, static assets and browser-mediated account approval and renewal. Run backup/restore and rollback rehearsals before approving production. Record deployed image digests, schema revision and test evidence.

Production resource defaults are bounded but not a measured capacity promise: collector concurrency 2 internally, 24-second hard collection deadline, 1 MiB response cap, five redirects, worker job timeout 30 seconds, three attempts, per-user three active jobs and global admission target 200. Start with one worker and measure throughput/backlog before increasing replicas. Rule-only fallback must remain visible when collection or models are unavailable.

The optional visual/OCR stack is not included in production images. To enable it, build a separately reviewed Linux collector image with compatible Playwright Chromium, OS sandbox dependencies, pytesseract and Tesseract; validate sandbox operation, offline rendering, deadline/process cleanup and image disposal before setting ENABLE_VISUAL. Do not use `--no-sandbox` to make it pass. Model deployment also requires a licensed, independently evaluated checksum-pinned artifact.

See OPERATIONS.md for retention, recovery and rollback. No store submission, paid infrastructure provisioning or remote publishing has been performed.

## Authorized staging bootstrap

This repository contains a configuration scaffold only; it does not provision cloud resources, DNS, TLS certificates, secrets, or a Chromium publisher identity. Use only an organization-controlled account and domain, and keep the environment private until its acceptance checks pass.

1. Provision an isolated Linux Docker host, HTTPS reverse proxy, private PostgreSQL database, private Redis instance, encrypted backups and a dedicated private Docker network. Use separate staging credentials, databases, registry images and monitoring from production. Restrict access to named testers and keep registration disabled.
2. Select exact HTTPS origins on an organization-owned domain. Put the dashboard and API on a compatible same-site topology for the app's `SameSite=Strict` cookies. Set `WEB_ORIGINS` to the dashboard origin only; set `NEXT_PUBLIC_API_URL` to the API origin at dashboard image build time. Do not use wildcard origins or production resources for staging.
3. Obtain a staging extension ID from the organization's Chromium publisher identity. Keep it separate from the production ID. Set `EXTENSION_IDS` to that staging ID, then set `MPHISH_ID`, `MPHISH_API` and `MPHISH_WEB` to the matching staging package values. The package build validates an assigned 32-character Chromium ID and exact HTTPS origins; it cannot assign them.
4. Copy `deploy/staging.env.example` to the protected `deploy/staging.env` on the staging host. Fill in the approved origins, ID, immutable image digests, network name and secret-manager-injected database/Redis URLs. Never put secrets in source, images, browser-visible `NEXT_PUBLIC_*` values or logs. The populated env file is git-ignored.
5. Build the dashboard with its staging API URL and the extension with staging-only values using `npm --prefix extension run package:production`. Deploy the immutable images with the hardened Compose topology:

   ```sh
   docker compose --env-file deploy/staging.env -f deploy/compose.production.yml config --quiet
   docker compose --env-file deploy/staging.env -f deploy/compose.production.yml up -d
   ```

   Provision the named private network and verify the host firewall and collector egress restrictions before starting collection. Do not print resolved Compose configuration into shared logs.
6. Exercise the staging acceptance checks in this guide, including cross-account isolation, approval/renewal/revocation, queue restart, collector failure, expiry/cancellation, deletion, backup restore, rollback and alert routing. Record image digests, schema revision and evidence. Promote nothing to production until the authorized operator approves the checks and separately provisions production origins and identity.

The template intentionally leaves environment-specific values blank. A populated staging environment and an assigned staging extension ID still require operator-owned infrastructure and publisher access.

## 0.3.0 preflight

Prepare a same-site dashboard and API on HTTPS. Set NEXT_PUBLIC_API_URL on the web build. Keep LOCAL_WEB_BUILD unset for production. Disable developer pairing and leave registration closed. Match the connected extension inputs from EXTENSION_RELEASE.md with the provisioned allowlist. No production runtime package exists until those values are supplied. Restrict /api/v1/ready and operational routes at ingress. The readiness route queries the migrated grants and jobs tables and pings configured Redis. It cannot establish dispatcher health, queue progress, collector isolation or backup recoverability. Monitor those separately.

Migrate to 0005_extension_grants and check that all old clients are updated before enabling cloud checks. Use a secret manager and run docker compose -f deploy/compose.production.yml config --quiet with the deployment environment populated. Restrict proxy and service logs to sanitized metadata. Never print the resolved configuration into a shared log. No hosting actions are authorized by this document.
