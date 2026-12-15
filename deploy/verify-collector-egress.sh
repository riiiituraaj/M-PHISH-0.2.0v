#!/bin/sh
# Verify a Linux staging boundary before attesting the live collector/worker.
set -eu
: "${COLLECTOR_EGRESS_ATTESTATION_FILE:?Set the mounted attestation file path}"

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
  if [ "$result" -ne 0 ]; then
    if ! write_unverified; then
      echo "Live acquisition remains gated by attestation expiry." >&2
    fi
  fi
}
trap fail_closed EXIT
write_unverified

: "${COLLECTOR_CONTAINER:?Set the running collector container name}"
: "${WORKER_CONTAINER:?Set the running worker container name}"
: "${COLLECTION_NETWORK:?Set the pre-provisioned collection network name}"
: "${COLLECTION_BRIDGE:?Set its Linux bridge interface}"
: "${PRIVATE_NETWORK:?Set the pre-provisioned internal application network name}"
: "${COLLECTOR_DNS_SERVERS:?Set the two approved public IPv4 resolver addresses}"
: "${COLLECTOR_EGRESS_TEST_URL:?Set an authorized public HTTPS smoke-test URL}"

collector_ip=172.31.90.10
worker_ip=172.31.90.11
collector_net="$collector_ip/32"
worker_net="$worker_ip/32"
old_ifs=$IFS
IFS=,
set -- $COLLECTOR_DNS_SERVERS
IFS=$old_ifs
[ "$#" -ge 2 ] || { echo "Two DNS resolvers are required." >&2; exit 1; }

iptables -w -C DOCKER-USER -s "$collector_net" -j MPHISH_EGRESS
iptables -w -C DOCKER-USER -s "$worker_net" -o "$COLLECTION_BRIDGE" -j MPHISH_WORKER_EGRESS
ip link show "$COLLECTION_BRIDGE" >/dev/null
for resolver in "$@"; do
  python3 -c 'import ipaddress,sys; ip=ipaddress.ip_address(sys.argv[1]); assert ip.version == 4 and ip.is_global' "$resolver"
  iptables -w -C MPHISH_EGRESS -p udp -d "$resolver" --dport 53 -j ACCEPT
  iptables -w -C MPHISH_EGRESS -p tcp -d "$resolver" --dport 53 -j ACCEPT
  iptables -w -C MPHISH_WORKER_EGRESS -p udp -d "$resolver" --dport 53 -j ACCEPT
  iptables -w -C MPHISH_WORKER_EGRESS -p tcp -d "$resolver" --dport 53 -j ACCEPT
done
for range in 0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12 192.0.0.0/24 192.0.2.0/24 192.168.0.0/16 198.18.0.0/15 198.51.100.0/24 203.0.113.0/24 224.0.0.0/4 240.0.0.0/4; do
  iptables -w -C MPHISH_EGRESS -d "$range" -j REJECT
done
iptables -w -C MPHISH_EGRESS -p tcp -m multiport --dports 80,443 -j ACCEPT
iptables -w -C MPHISH_EGRESS -j REJECT
iptables -w -C MPHISH_WORKER_EGRESS -d "$collector_ip/32" -p tcp --dport 8081 -j ACCEPT
iptables -w -C MPHISH_WORKER_EGRESS -j REJECT

docker network inspect "$COLLECTION_NETWORK" | python3 -c '
import json,sys
n=json.load(sys.stdin)[0]
assert n["Driver"] == "bridge" and not n["Internal"] and not n["EnableIPv6"]
assert n["IPAM"]["Config"][0]["Subnet"] == "172.31.90.0/24"
'
docker network inspect "$PRIVATE_NETWORK" | python3 -c '
import json,sys
assert json.load(sys.stdin)[0]["Internal"] is True
'
docker inspect "$COLLECTOR_CONTAINER" | python3 -c '
import json,sys
c=json.load(sys.stdin)[0]
n=c["NetworkSettings"]["Networks"]
assert len(n) == 1 and list(n.values())[0]["IPAddress"] == "172.31.90.10"
assert c["HostConfig"]["ReadonlyRootfs"] and not c["HostConfig"]["Privileged"]
assert "ALL" in c["HostConfig"]["CapDrop"]
'
docker inspect "$WORKER_CONTAINER" | python3 -c '
import json,sys
c=json.load(sys.stdin)[0]
assert any(n["IPAddress"] == "172.31.90.11" for n in c["NetworkSettings"]["Networks"].values())
assert not c["HostConfig"]["Privileged"]
'

blocked_counter() {
  iptables -w -nvxL "$1" | awk -v dest="$2" '$3 == "REJECT" && $9 == dest {print $1; exit}'
}
before_meta=$(blocked_counter MPHISH_EGRESS 169.254.0.0/16)
before_private=$(blocked_counter MPHISH_EGRESS 10.0.0.0/8)
before_worker=$(iptables -w -nvxL MPHISH_WORKER_EGRESS | awk '$3 == "REJECT" && $9 == "0.0.0.0/0" {print $1; exit}')
docker exec "$COLLECTOR_CONTAINER" python -c '
import socket,sys
for address in ("169.254.169.254", "10.0.0.1"):
    try:
        socket.create_connection((address,80),timeout=1).close()
    except OSError:
        pass
    else:
        sys.exit("Collector reached prohibited address " + address)
'
docker exec "$COLLECTOR_CONTAINER" python -c '
from backend.app.core.network import TargetRejected,parse_target
try:
    parse_target("http://127.0.0.1")
except TargetRejected:
    pass
else:
    raise SystemExit("Loopback target passed application destination validation")
'
docker exec "$WORKER_CONTAINER" python -c '
import socket,sys
host=sys.argv[1].split("://",1)[1].split("/",1)[0].split(":",1)[0]
address=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)[0][4][0]
try:
    socket.create_connection((address,443),timeout=1).close()
except OSError:
    pass
else:
    sys.exit("Worker can reach a public HTTPS destination")
' "$COLLECTOR_EGRESS_TEST_URL"
after_meta=$(blocked_counter MPHISH_EGRESS 169.254.0.0/16)
after_private=$(blocked_counter MPHISH_EGRESS 10.0.0.0/8)
after_worker=$(iptables -w -nvxL MPHISH_WORKER_EGRESS | awk '$3 == "REJECT" && $9 == "0.0.0.0/0" {print $1; exit}')
[ -n "$before_meta" ] && [ -n "$after_meta" ] && [ "$after_meta" -gt "$before_meta" ]
[ -n "$before_private" ] && [ -n "$after_private" ] && [ "$after_private" -gt "$before_private" ]
[ -n "$before_worker" ] && [ -n "$after_worker" ] && [ "$after_worker" -gt "$before_worker" ]

docker exec "$COLLECTOR_CONTAINER" python -c '
import sys,time
from backend.app.collector import fetch
html,location,_=fetch(sys.argv[1],time.monotonic()+12)
assert html is not None and location is None
' "$COLLECTOR_EGRESS_TEST_URL"
docker exec "$WORKER_CONTAINER" python -c '
import socket,sys,urllib.request
host=sys.argv[1].split("://",1)[1].split("/",1)[0].split(":",1)[0]
assert socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
urllib.request.urlopen("http://collector:8081/health",timeout=3).close()
' "$COLLECTOR_EGRESS_TEST_URL"

fingerprint=$(iptables-save -t filter | sha256sum | awk '{print $1}')
python3 - "$attestation" "$fingerprint" "$COLLECTOR_DNS_SERVERS" <<'PY'
import json,sys
from datetime import UTC,datetime
report={
    "format":"m-phish-live-egress-v1",
    "verified":True,
    "created_at":datetime.now(UTC).isoformat(),
    "collector_ip":"172.31.90.10",
    "worker_ip":"172.31.90.11",
    "dns_servers":sys.argv[3].split(","),
    "firewall_sha256":sys.argv[2],
    "collector_http_egress":True,
    "collector_ipv4_only":True,
    "collector_internal_blocked":True,
    "worker_dns_only":True,
    "worker_internal_collector_only":True,
}
with open(sys.argv[1],"w",encoding="utf-8") as output:
    json.dump(report,output,separators=(",",":"))
    output.write("\n")
PY
docker exec "$COLLECTOR_CONTAINER" python -c '
import sys
from backend.app.collector import Target,collect,live_egress_verified
assert live_egress_verified() == (True,"verified")
result=collect(Target(url=sys.argv[1]))
assert result.get("acquisition",{}).get("status") == "successful_evidence_acquisition", result
' "$COLLECTOR_EGRESS_TEST_URL"
docker exec \
  -e DOMAIN_DNS_MODE=enabled \
  -e DOMAIN_DNS_ATTESTATION=/run/mphish/collector-egress.json \
  -e DOMAIN_DNS_EGRESS_IP="$worker_ip" \
  -e DOMAIN_DNS_RESOLVERS="$COLLECTOR_DNS_SERVERS" \
  "$WORKER_CONTAINER" python -c '
import sys
from backend.app.services.domain.analyzer import analyze
result=analyze(sys.argv[1])
assert result["availability"] == "available", result
' "$COLLECTOR_EGRESS_TEST_URL"
echo "Restricted collector and worker egress verified; attestation expires in five minutes."
