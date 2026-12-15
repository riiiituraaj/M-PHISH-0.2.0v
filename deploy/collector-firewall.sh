#!/bin/sh
# Linux iptables backend. Review subnet conflicts first. No global flush.
set -eu
collector=172.31.90.10/32
worker=172.31.90.11/32
: "${COLLECTOR_DNS_SERVERS:?Set comma-separated approved public IPv4 DNS resolver addresses}"
: "${COLLECTION_BRIDGE:?Set the Linux bridge interface for the collection network}"
if ! iptables -w -S DOCKER-USER >/dev/null 2>&1; then
  echo "DOCKER-USER is unavailable; refusing to claim collector egress enforcement." >&2
  exit 1
fi
old_ifs=$IFS
IFS=,
set -- $COLLECTOR_DNS_SERVERS
IFS=$old_ifs
if [ "$#" -lt 2 ]; then
  echo "Configure at least two controlled resolver addresses." >&2
  exit 1
fi
for resolver in "$@"; do
  python3 -c 'import ipaddress,sys; ip=ipaddress.ip_address(sys.argv[1]); assert ip.version == 4 and ip.is_global' "$resolver" || {
    echo "Resolver must be a public IPv4 address: $resolver" >&2
    exit 1
  }
done
iptables -w -N MPHISH_EGRESS 2>/dev/null || true
iptables -w -F MPHISH_EGRESS
for range in 0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 169.254.0.0/16 172.16.0.0/12 192.0.0.0/24 192.0.2.0/24 192.168.0.0/16 198.18.0.0/15 198.51.100.0/24 203.0.113.0/24 224.0.0.0/4 240.0.0.0/4; do
  iptables -w -A MPHISH_EGRESS -d "$range" -j REJECT
done
for resolver in "$@"; do
  iptables -w -A MPHISH_EGRESS -p udp -d "$resolver" --dport 53 -j ACCEPT
  iptables -w -A MPHISH_EGRESS -p tcp -d "$resolver" --dport 53 -j ACCEPT
done
iptables -w -A MPHISH_EGRESS -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -w -A MPHISH_EGRESS -p tcp -m multiport --dports 80,443 -j ACCEPT
iptables -w -A MPHISH_EGRESS -j REJECT
iptables -w -C DOCKER-USER -s "$collector" -j MPHISH_EGRESS 2>/dev/null || iptables -w -I DOCKER-USER 1 -s "$collector" -j MPHISH_EGRESS
iptables -w -C INPUT -s "$collector" -m conntrack --ctstate NEW -j REJECT 2>/dev/null || iptables -w -I INPUT 1 -s "$collector" -m conntrack --ctstate NEW -j REJECT

iptables -w -N MPHISH_WORKER_EGRESS 2>/dev/null || true
iptables -w -F MPHISH_WORKER_EGRESS
iptables -w -A MPHISH_WORKER_EGRESS -d 172.31.90.10/32 -p tcp --dport 8081 -j ACCEPT
for resolver in "$@"; do
  iptables -w -A MPHISH_WORKER_EGRESS -p udp -d "$resolver" --dport 53 -j ACCEPT
  iptables -w -A MPHISH_WORKER_EGRESS -p tcp -d "$resolver" --dport 53 -j ACCEPT
done
iptables -w -A MPHISH_WORKER_EGRESS -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -w -A MPHISH_WORKER_EGRESS -j REJECT
iptables -w -C DOCKER-USER -s "$worker" -o "$COLLECTION_BRIDGE" -j MPHISH_WORKER_EGRESS 2>/dev/null || iptables -w -I DOCKER-USER 1 -s "$worker" -o "$COLLECTION_BRIDGE" -j MPHISH_WORKER_EGRESS
