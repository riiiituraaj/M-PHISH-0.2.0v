#!/bin/sh
set -eu

: "${COLLECTOR_EGRESS_ATTESTATION_FILE:?Set the volatile attestation file path}"
attestation=$COLLECTOR_EGRESS_ATTESTATION_FILE
mkdir -p "$(dirname "$attestation")"
umask 077

write_unverified() {
  if ! printf '{"format":"m-phish-live-egress-v1","verified":false}\n' >"$attestation"; then
    echo "Could not invalidate the collector egress attestation." >&2
    return 1
  fi
}

fail_closed() {
  result=$?
  if [ "$result" -ne 0 ] && ! write_unverified; then
    echo "Live acquisition remains gated by attestation expiry." >&2
  fi
}
trap fail_closed EXIT
write_unverified

: "${MPHISH_DEPLOY_ROOT:?Set the extracted source directory}"
: "${MPHISH_COMPOSE_PROJECT:?Set the Compose project name}"
: "${MPHISH_COMPOSE_ENV_FILE:?Set the protected Compose environment file}"
: "${PRIVATE_NETWORK:?Set the private application network name}"
: "${COLLECTION_NETWORK:?Set the collection bridge name}"
: "${COLLECTION_BRIDGE:?Set the collection bridge interface}"
: "${COLLECTOR_DNS_SERVERS:?Set both approved public IPv4 resolvers}"
: "${COLLECTOR_EGRESS_TEST_URL:?Set an operator-controlled HTTPS test URL}"

compose() {
  docker compose \
    --project-name "$MPHISH_COMPOSE_PROJECT" \
    --env-file "$MPHISH_COMPOSE_ENV_FILE" \
    --file "$MPHISH_DEPLOY_ROOT/deploy/compose.production.yml" \
    --file "$MPHISH_DEPLOY_ROOT/deploy/compose.live.yml" \
    "$@"
}

COLLECTOR_CONTAINER=$(compose ps --quiet collector)
WORKER_CONTAINER=$(compose ps --quiet worker)
if [ -z "$COLLECTOR_CONTAINER" ] || [ -z "$WORKER_CONTAINER" ]; then
  echo "Collector and worker must both be running before attestation." >&2
  exit 1
fi
export COLLECTOR_CONTAINER WORKER_CONTAINER
export PRIVATE_NETWORK COLLECTION_NETWORK COLLECTION_BRIDGE
export COLLECTOR_DNS_SERVERS COLLECTOR_EGRESS_TEST_URL
export COLLECTOR_EGRESS_ATTESTATION_FILE

"$MPHISH_DEPLOY_ROOT/deploy/verify-collector-egress.sh"
