# M-PHISH X 0.4.0 hosting and recovery

**Internal review only.** The examples run from the extracted source root. Run on a new, authorized environment. A previous installation may hold real accounts. Never point development or smoke fixtures at its volumes.

## Local rehearsal

Use Docker Compose v2, Python 3.12 and a working Linux container engine with adequate free disk space. In a POSIX shell on a fresh checkout, run the following commands. Use a dedicated project name and free ports. Python generates a new local secret without printing it. Preserve an existing environment file and volume together.

```sh
umask 077
python - <<'PY'
from pathlib import Path
from secrets import token_hex
password = token_hex(28)
with Path("deploy/local.env").open("x") as f:
    print("LOCAL_DB_PASSWORD=" + password, file=f)
    print("LOCAL_DATABASE_URL=postgresql+psycopg://mphish:" + password + "@db:5432/mphish", file=f)
    print("LOCAL_API_PORT=18080", "LOCAL_WEB_PORT=18301", sep="\n", file=f)
PY
docker compose -p aegis040 --env-file deploy/local.env config --quiet
docker compose -p aegis040 --env-file deploy/local.env up -d --build
docker compose -p aegis040 --env-file deploy/local.env ps
python -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements-dev.lock
python scripts/smoke.py --local --web http://localhost:18301 --api http://localhost:18080
```

Wait for readiness before the smoke run. The local smoke creates and deletes a disposable account. It loads the home page, checks readiness, verifies origin minimization, queues a reserved-domain investigation, checks the evidence and removes the result. It expects limited coverage. The local Compose collector is restricted to an internal Docker network with no default route, so it cannot fetch public pages; its health check does not prove outbound isolation. Verify the running collector with `python scripts/hardening_check.py --collector-container <container-name>`. This verifies only local routing; it does not verify the production host firewall or controlled public egress. Stop with `docker compose -p aegis040 --env-file deploy/local.env stop`. Preserve volumes.

For a connected development extension, use `npm --prefix extension ci` and `LOCAL_WEB_PORT=18301 LOCAL_API_PORT=18080 npm --prefix extension run build`. Load the extension directory in a dedicated Chromium profile. Supply its unpacked ID as EXTENSION_IDS in deploy/local.env, then run the same Compose up command. The separate local ZIP has no account service. [Extension instructions](EXTENSION_RELEASE.md).

## Staging and production

Use separate Linux hosts, accounts, networks, image digests, extension identities and databases for each stage. Provide DNS for two same-site HTTPS origins such as sibling hosts. The dashboard session uses Strict cookies. Provision private PostgreSQL and Redis with access controls, TLS and trusted CAs. Provide working client trust inside the containers. Keep Redis isolated and configure persistence, backup retention, alerts and restore rehearsal. Production uses two pre-provisioned external networks: an internal application network for the private services and a dedicated IPv4-only collection bridge (`172.31.90.0/24`). Supply both network names. No database, queue, worker or collector port is published.

Use deploy/staging.env.example and deploy/production.env.example as names-only references. Create private env files with mode 0600 outside version control or inject secrets with the deployment platform. Review [Compose interpolation and precedence](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/). Remove conflicting exported variables before switching stages. The commands below assume the host shell separately receives the public build variables and image tags. Compose env files do not export them to the shell.

| Name | Required value |
| --- | --- |
| BACKEND_IMAGE, WEB_IMAGE | Approved immutable registry references including @sha256 and digest |
| PRIVATE_NETWORK | Existing network reaching only required private services |
| COLLECTION_NETWORK | Pre-created bridge, subnet `172.31.90.0/24`, IPv6 disabled; attach only worker and collector |
| DATABASE_URL | PostgreSQL DSN for psycopg using verified TLS and scoped application credentials. Provision migration rights in the release environment |
| REDIS_URL | Private authenticated rediss DSN with certificate verification |
| WEB_ORIGINS, EXTENSION_IDS | Exact dashboard HTTPS origin without a trailing slash and the approved Chromium ID for this stage |
| WEB_HOST, API_HOST | Public DNS names exposed to the host Caddy service. Keep service secrets out of its environment |
| NEXT_PUBLIC_API_URL | Exact HTTPS API origin baked into the web image. Rebuild on change |
| NEXT_PUBLIC_REGISTRATION, NEXT_PUBLIC_DEVELOPER_MODE | Keep both false. The template sets ALLOW_REGISTRATION false |
| MPHISH_WEB, MPHISH_API, MPHISH_ID | Same approved web origin, API origin and extension ID for the connected package |
| BACKEND_TAG, WEB_TAG | Operator-selected review image tags for the two build commands |
| SMOKE_EMAIL, SMOKE_PASSWORD | Disposable smoke account in the target environment. Provide to the smoke process only |
| COLLECTOR_DNS_1, COLLECTOR_DNS_2 | Two operator-approved public IPv4 resolver addresses; no defaults are provided |
| COLLECTOR_EGRESS_ATTESTATION_FILE | Set to `/run/mphish/collector-egress.json`; volatile host file, invalidated on reboot |

```sh
docker build -f backend/Dockerfile -t "$BACKEND_TAG" .
docker build --build-arg NEXT_PUBLIC_API_URL="$NEXT_PUBLIC_API_URL" --build-arg NEXT_PUBLIC_REGISTRATION=false -t "$WEB_TAG" web
```

Use the authorized image approval and distribution process. Set the resulting image digests before startup. No registry upload is automated. The base production Compose file keeps collection offline. Live mode is a separate overlay and fails closed unless a fresh host attestation exists. The Linux iptables policy blocks private, loopback, link-local, metadata and reserved IPv4 ranges; the collector permits only approved DNS plus TCP 80/443, while the worker permits approved DNS plus its collector connection. The app also validates every destination and redirect, rejects non-public or mixed DNS answers, pins numeric addresses and checks the connected peer. IPv6 is disabled on the dedicated bridge.

First review subnet conflicts and firewall implementation. Provision `COLLECTION_NETWORK` as an external IPv4-only bridge on `172.31.90.0/24`, and provision `PRIVATE_NETWORK` with Docker's `Internal` flag enabled. Derive the collection bridge interface with `docker network inspect -f '{{.Id}}' "$COLLECTION_NETWORK"` (prefix it with `br-`). Set `COLLECTOR_DNS_SERVERS` to the same comma-separated resolver IPs as `COLLECTOR_DNS_1` and `_2`. Use `/run/mphish/collector-egress.json` for `COLLECTOR_EGRESS_ATTESTATION_FILE`; do not store the attestation on a persistent volume.

Install the boot-time invalidation and renewal units. Copy the protected staging environment file to `/etc/mphish/staging.env`; set `MPHISH_COMPOSE_ENV_FILE` to that absolute path. Populate `/etc/mphish/live-attestation.env` from the example with the source root, project name, external networks, bridge interface, approved resolver IPs, authorized test URL and volatile attestation path. Keep it root-owned and mode 0600.

```sh
sudo install -D -m 0644 deploy/mphish-attestation-tmpfiles.conf /etc/tmpfiles.d/mphish-attestation.conf
sudo install -D -m 0755 deploy/collector-firewall.sh /usr/local/sbin/mphish-install-collector-firewall
sudo install -D -m 0755 deploy/refresh-egress-attestation.sh /usr/local/sbin/mphish-refresh-egress-attestation
sudo install -D -m 0644 deploy/mphish-collector-firewall.service /etc/systemd/system/mphish-collector-firewall.service
sudo install -D -m 0644 deploy/mphish-egress-attestation.service /etc/systemd/system/mphish-egress-attestation.service
sudo install -D -m 0644 deploy/mphish-egress-attestation.timer /etc/systemd/system/mphish-egress-attestation.timer
sudo install -D -m 0644 deploy/docker.service.d/10-mphish-attestation.conf /etc/systemd/system/docker.service.d/10-mphish-attestation.conf
sudo install -D -m 0600 deploy/live-attestation.env.example /etc/mphish/live-attestation.env
sudoedit /etc/mphish/live-attestation.env
sudo systemctl daemon-reload
sudo systemd-tmpfiles --create /etc/tmpfiles.d/mphish-attestation.conf
sudo systemctl enable --now mphish-egress-attestation.timer
```

The host must be dedicated to this deployment: the Docker drop-in makes Docker wait for systemd-tmpfiles. The tmpfiles rule creates an empty, invalid attestation before Docker starts. The firewall unit reinstalls the scoped rules after Docker is available; attestation renewal requires that unit to succeed. The timer verifies every two minutes, while application attestations expire after five minutes. A failed verification writes `verified:false`; if writing fails, the application gate still rejects expired or invalid data. Alert on failures of either systemd service and inspect `journalctl -u mphish-collector-firewall.service -u mphish-egress-attestation.service`. At boot, live collection remains closed until both firewall installation and verification succeed. If firewall state is changed or lost later, restart `mphish-collector-firewall.service` and then rerun the attestation service; never manually mark an attestation verified.

Set `COLLECTOR_EGRESS_ATTESTATION_FILE=/run/mphish/collector-egress.json` in the protected Compose env file and apply the firewall before attaching any containers:

```sh
docker network create --driver bridge --subnet 172.31.90.0/24 --ipv6=false "$COLLECTION_NETWORK"
export COLLECTION_BRIDGE="br-$(docker network inspect -f '{{.Id}}' "$COLLECTION_NETWORK" | cut -c1-12)"
export COLLECTOR_DNS_SERVERS="$COLLECTOR_DNS_1,$COLLECTOR_DNS_2"
sudo --preserve-env=COLLECTOR_DNS_SERVERS,COLLECTION_BRIDGE sh deploy/collector-firewall.sh
docker compose -p aegis-staging --env-file /etc/mphish/staging.env -f deploy/compose.production.yml config --quiet
docker compose -p aegis-staging --env-file /etc/mphish/staging.env -f deploy/compose.production.yml -f deploy/compose.live.yml config --quiet
docker compose -p aegis-staging --env-file /etc/mphish/staging.env -f deploy/compose.production.yml -f deploy/compose.live.yml up -d
docker compose -p aegis-staging --env-file /etc/mphish/staging.env -f deploy/compose.production.yml ps -a
sudo systemctl start mphish-egress-attestation.service
sudo systemctl show mphish-egress-attestation.service --property=Result --value
docker exec "$(docker compose -p aegis-staging --env-file /etc/mphish/staging.env -f deploy/compose.production.yml ps -q collector)" python -c "from backend.app.collector import live_egress_verified; assert live_egress_verified() == (True, 'verified')"
docker compose -p aegis-staging --env-file /etc/mphish/staging.env -f deploy/compose.production.yml run --rm --no-deps api python -m backend.app.manage create-user --email "$SMOKE_EMAIL"
```

Replace the test URL with an operator-authorized HTTPS host that returns bounded HTML; the verifier performs passive GETs. It must observe actual firewall counter increments for blocked metadata/private destinations, prove worker public HTTPS egress is denied, verify independent worker DNS, and exercise the real collector gate before writing the attestation. `systemctl start` must succeed and the result must be `success` before enabling collection. The `/run` file is read-only in both containers and expires after five minutes; each failed refresh overwrites it with an invalid value. The timer renews at two-minute intervals. This procedure is Linux-only and is not certified by the Windows Docker Desktop deployment. Never use the live overlay until the host firewall and verifier pass on the actual staging host.

Create the isolated staging account once, entering its password interactively. The create-user command provisions an ordinary account. Reserve create-admin for an authorized administrator. There is no invitation or password-reset workflow. Existing users can sign in. Public signup remains closed. Migration revision 0005 must complete before API, worker and dispatcher startup.

The supplied host Caddyfile forwards to loopback ports 3000 and 8000. Reserve ports 80 and 443 for an approved proxy. Validate support for the [request body limit](https://caddyserver.com/docs/caddyfile/directives/request_body) and [automatic HTTPS prerequisites](https://caddyserver.com/docs/automatic-https). Load only on a dedicated host running a managed Caddy service. Use the [Caddy CLI](https://caddyserver.com/docs/command-line) with WEB_HOST and API_HOST exported in the operator shell and available to the persistent service. Persist the configuration in the service's managed path. The following reload assumes the service is already running.

```sh
caddy validate --config deploy/Caddyfile --adapter caddyfile
caddy reload --config deploy/Caddyfile --adapter caddyfile
curl --fail --silent --show-error "http://127.0.0.1:8000/api/v1/ready"
python scripts/smoke.py --web "https://$WEB_HOST" --api "https://$API_HOST"
npm --prefix extension ci
npm --prefix extension run package:production
```

[Caddy validation and local TLS smoke](../artifacts/aegis/proxy-check.json) covered an ephemeral test certificate, alternate loopback ports, ordinary user login with signup closed, HSTS and private readiness. Production DNS and certificates require separate testing.

Use a dedicated smoke account. The hosted smoke deletes its own job and signs out, revoking that account's extension grants. Separately test ordinary account isolation, the real published identity, collection of an authorized controlled site, backup restoration and rollback. The reserved-domain smoke deliberately exercises missing coverage. It cannot confirm successful public collection.

**Production remains on hold.** Once all release gates pass, repeat the host and proxy preparation on the dedicated production host. Use the approved production credentials and public variables, then run the following commands. Keep external traffic gated until verification. If a dedicated production smoke account does not already exist, use the staging create-user command once with -p aegis-production and --env-file deploy/production.env after startup, before the smoke request.

```sh
docker compose -p aegis-production --env-file deploy/production.env -f deploy/compose.production.yml config --quiet
docker compose -p aegis-production --env-file deploy/production.env -f deploy/compose.production.yml up -d
docker compose -p aegis-production --env-file deploy/production.env -f deploy/compose.production.yml ps -a
curl --fail --silent --show-error "http://127.0.0.1:8000/api/v1/ready"
python scripts/smoke.py --web "https://$WEB_HOST" --api "https://$API_HOST"
```

The API uses /api/v1/health for liveness and /api/v1/ready for database and queue readiness. The proxy excludes readiness from public routes. Run readiness commands on the Docker host. Monitor migrations, dispatcher progress, oldest queued jobs, retry and failure counts, worker activity, collector timeouts, disk, RSS, response latency, certificate expiry and database connections. Alert on stalled processing even if readiness succeeds. Schedule `docker compose -p aegis-production --env-file deploy/production.env -f deploy/compose.production.yml run --rm --no-deps api python -m backend.app.manage retention` and confirm deletion. Configure log access and avoid recording request bodies, cookies or query strings. No managed monitoring is provisioned here.

## Capacity and models

[Measured Windows rehearsal](../artifacts/aegis/resources.json) used 3.906 observed CPU seconds over 8.984 seconds, 622,788,608 bytes of peak sampled summed RSS and 57,929,540 logical bytes for the temporary cluster. Samples count shared pages repeatedly and miss short-lived processes. [Functional smoke](../artifacts/aegis/stack.json) used one job, FastAPI, Next, PostgreSQL, Redis, dispatcher and RQ SimpleWorker. There was no container runtime, GPU, remote collection or inference in that measurement. These figures cannot establish production sizing. The production backend template caps individual services at one CPU and 768 MiB. Load-test the actual images, data volume, web server, standard RQ worker, collector and backups before selecting hardware. Reserve separate build and runtime disk capacity.

Keep the default model configuration. No approved model is distributed. For a future approved artifact, obtain the signed-off JSON through an access-controlled channel, verify its independent SHA-256 and source manifest, and grant the worker read access. Set APPROVED_CNN_FILE and APPROVED_CNN_SHA256, append `-f deploy/compose.model.yml` after the production file in both validation and launch commands, recreate the worker and verify a known investigation. The optional overlay was syntax-checked only. Never use the failed example artifact for this step. The runtime uses NumPy on CPU. Optional OCR, live RDAP, external explanations and experimental inference remain disabled.

## Backup, restore and rollback

Use a trusted database administration client with an operator-managed password file and verified TLS. PGDATABASE names the source and RESTORE_DATABASE a **new isolated** database, with PGHOST, PGPORT and PGUSER configured by the operator. Run the following commands in protected storage with a unique backup path. Encrypt and restrict backup access, verify checksums, retention, and restore consistency.

```sh
umask 077
pg_dump -Fc --file="$BACKUP_PATH" "$PGDATABASE"
sha256sum "$BACKUP_PATH" > "$BACKUP_PATH.sha256"
sha256sum --check "$BACKUP_PATH.sha256"
createdb "$RESTORE_DATABASE"
pg_restore --exit-on-error --no-owner --dbname="$RESTORE_DATABASE" "$BACKUP_PATH"
```

Before rollback, suspend ingress and dispatch, drain or stop workers, and preserve the current state. Switch to the prior approved image digests when the database is compatible. Otherwise restore the matching snapshot in isolation and reconcile writes and deletion requests before reconnecting it. Invalidate restored sessions and grants, ensure stale queue messages cannot act on restored data, then restart with the approved environment. Run readiness, smoke, account isolation and retention checks before reopening traffic. Keep the old deployment available for investigation. [Local recovery checks](../artifacts/verification/services.json) cover a disposable restore and a single revision rollback. They leave production disaster recovery unverified.
