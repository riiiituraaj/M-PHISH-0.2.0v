"""Isolated passive fetcher. Approved numeric-IP connections, TLS SNI validation.

No browser execution, cookies, form submission or automatic binary downloads.
Production requires the deployment network policy as a second boundary.
"""

import errno
import http.client
import json
import os
import socket
import ssl
import subprocess
import sys
import threading
import time
from urllib.parse import urljoin

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from .core.egress import verify_live_egress
from .core.network import TargetRejected, parse_target, redact_url, resolve_public
from .core.process import bounded_run
from .services.webpage.analyzer import acquisition, parse_html, unavailable

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
slots = threading.BoundedSemaphore(2)


class HTTPAcquisitionFailure(Exception):
    pass


def classify_failure(error):
    if isinstance(error, TargetRejected):
        return "target_rejected", "destination_validation"
    if isinstance(error, socket.gaierror):
        if error.errno in {socket.EAI_NONAME, getattr(socket, "EAI_NODATA", socket.EAI_NONAME)}:
            return "dns_negative", "dns_resolution"
        return "dns_resolver_unavailable", "dns_resolution"
    if isinstance(error, ssl.SSLError):
        return "tls_failure", "tls_handshake"
    if isinstance(error, (TimeoutError, socket.timeout)):
        return "connection_timeout", "network_acquisition"
    if isinstance(error, OSError) and error.errno in {
        errno.EACCES,
        errno.EPERM,
        errno.EHOSTUNREACH,
        errno.ENETUNREACH,
    }:
        return "network_access_restricted", "network_acquisition"
    if isinstance(error, (HTTPAcquisitionFailure, http.client.HTTPException)):
        return "http_acquisition_failure", "http_response"
    if isinstance(error, ValueError):
        return "parsing_failure", "response_validation"
    return "collector_service_unavailable", "collection"


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=4096)
    visual_consent: bool = False


def fetch(url, deadline):
    parsed, host, addresses = resolve_public(url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    sock = socket.create_connection(
        (addresses[0], port), timeout=max(0.1, min(3, deadline - time.monotonic()))
    )
    conn = http.client.HTTPConnection(host, port, timeout=3)
    tls = {"available": False, "reason": "http_transport"}
    try:
        if sock.getpeername()[0] not in addresses:
            raise TargetRejected("Connection destination mismatch.")
        if parsed.scheme == "https":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            certificate = sock.getpeercert()
            tls = {
                "available": True,
                "chain_validated": True,
                "hostname_validated": True,
                "protocol": sock.version() if hasattr(sock, "version") else None,
                "not_after": certificate.get("notAfter"),
                "issuer": certificate.get("issuer"),
            }
        conn.sock = sock
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        conn.request(
            "GET",
            path,
            headers={
                "Host": parsed.netloc,
                "Accept": "text/html",
                "Accept-Encoding": "identity",
                "User-Agent": "M-PHISH/0.2 passive-inspector",
                "Connection": "close",
            },
        )
        response = conn.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            return (
                None,
                response.getheader("Location"),
                {"tls": tls, "addresses": addresses},
            )
        if not 200 <= response.status < 300:
            raise HTTPAcquisitionFailure(f"HTTP status {response.status}.")
        if response.getheader("Content-Encoding", "identity") not in ("identity", ""):
            raise ValueError("Compressed responses are unsupported.")
        if "text/html" not in response.getheader("Content-Type", "").lower():
            raise ValueError("Only HTML is inspected.")
        if int(response.getheader("Content-Length", "0")) > 1_000_000:
            raise ValueError("Response size limit.")
        body = bytearray()
        while not response.isclosed():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Collection timeout.")
            sock.settimeout(min(3, remaining))
            chunk = response.read(min(16384, 1_000_001 - len(body)))
            if not chunk:
                break
            body.extend(chunk)
            if len(body) > 1_000_000:
                raise ValueError("Response size limit.")
        return (
            body.decode("utf-8", errors="replace"),
            None,
            {"tls": tls, "addresses": addresses},
        )
    finally:
        conn.close()
        sock.close()


@app.get("/health")
def health():
    return {
        "status": "ok",
        "operating_mode": os.getenv("COLLECTION_MODE", "offline").lower(),
    }


def live_egress_status():
    expected_dns = [
        value.strip()
        for value in os.getenv("COLLECTOR_DNS_SERVERS", "").split(",")
        if value.strip()
    ]
    return verify_live_egress(
        "collector",
        attestation_path=os.getenv("COLLECTOR_EGRESS_ATTESTATION"),
        expected_ip=os.getenv("COLLECTOR_EGRESS_IP"),
        dns_servers=expected_dns,
    )


def live_egress_verified():
    return live_egress_status()


def collect(payload: Target):
    mode = os.getenv("COLLECTION_MODE", "offline").lower()
    if mode == "offline":
        return unavailable("offline_mode", stage="mode")
    if mode != "live":
        return unavailable(
            "network_access_restricted",
            stage="mode",
            detail="unsupported_collection_mode",
        )
    verified, reason = live_egress_verified()
    if not verified:
        return unavailable(
            "network_access_restricted",
            stage="egress_policy",
            detail=reason,
        )
    target, chain, deadline = payload.url, [], time.monotonic() + 15
    try:
        for _ in range(6):
            parse_target(target)
            html, location, observations = fetch(target, deadline)
            if html is not None:
                result = parse_html(target, html)
                from .visual import inspect_visual

                result["visual_analysis"] = inspect_visual(
                    html,
                    payload.visual_consent,
                    sensitive=bool(result.get("controls") or result.get("forms")),
                )
                result.update(
                    final_url=redact_url(target),
                    redirect_chain=chain,
                    redirect_count=len(chain),
                    acquisition=acquisition(
                        "successful_evidence_acquisition", "html_parsing"
                    ),
                    domain_analysis={
                        "availability": "available",
                        "hostname": parse_target(target)[1],
                        "a_records": [a for a in observations["addresses"] if ":" not in a],
                        "aaaa_records": [a for a in observations["addresses"] if ":" in a],
                        "tls": observations["tls"],
                        "age_days": None,
                        "registration": {
                            "availability": "unavailable",
                            "reason": "provider_not_configured",
                        },
                    },
                )
                return result
            if not location:
                raise ValueError("Redirect destination missing.")
            target = urljoin(target, location)
            parse_target(target)
            chain.append(redact_url(target))
        return unavailable(
            "redirect_limit",
            status="partial_evidence",
            stage="redirect_validation",
        )
    except (
        TargetRejected,
        socket.gaierror,
        ssl.SSLError,
        TimeoutError,
        OSError,
        HTTPAcquisitionFailure,
        http.client.HTTPException,
        ValueError,
    ) as error:
        status, stage = classify_failure(error)
        return unavailable(status, stage=stage)


@app.post("/inspect")
def inspect(payload: Target):
    if not slots.acquire(blocking=False):
        return unavailable(
            "collector_capacity",
            status="partial_evidence",
            stage="capacity",
        )
    try:
        # DNS and slow/trickling HTTP servers are bounded by process termination.
        result = bounded_run(
            [sys.executable, "-m", "backend.app.collector"],
            data=payload.model_dump_json().encode(),
            timeout=24,
        )
        if len(result) > 2_000_000:
            return unavailable("collector_output_limit", status="parsing_failure")
        parsed = json.loads(result)
        if not isinstance(parsed, dict):
            return unavailable("invalid_collector_response", status="parsing_failure")
        return parsed
    except subprocess.TimeoutExpired:
        return unavailable("connection_timeout", stage="collector_process")
    except (OSError, subprocess.SubprocessError):
        return unavailable("collector_service_unavailable", stage="collector_process")
    except ValueError:
        return unavailable("invalid_collector_response", status="parsing_failure")
    finally:
        slots.release()


if __name__ == "__main__":
    print(
        json.dumps(
            collect(Target.model_validate_json(sys.stdin.buffer.read(32768))),
            ensure_ascii=False,
        )
    )
