"""Functional smoke for a disposable local installation or a controlled staging account."""

import argparse
import json
import os
import secrets
import ssl
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx


def origin(value):
    url = urlsplit(value)
    if not url.hostname or url.username or url.password or url.path or url.query or url.fragment:
        raise ValueError("Set an exact origin without path or credentials")
    if url.scheme != "https" and not (
        url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"}
    ):
        raise ValueError("Use HTTPS outside loopback")
    return value


def verify(ok, message):
    if not ok:
        raise RuntimeError(message)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--web", type=origin, required=True)
    cli.add_argument("--api", type=origin, required=True)
    cli.add_argument("--local", action="store_true")
    cli.add_argument("--ca-file", type=Path, help="PEM trust anchor for an isolated TLS rehearsal")
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    if args.local:
        verify(
            all(urlsplit(x).hostname in {"localhost", "127.0.0.1"} for x in [args.web, args.api]),
            "Local setup requires loopback",
        )
        login = {
            "email": "smoke-" + secrets.token_hex(8) + "@example.test",
            "password": secrets.token_urlsafe(24),
        }
    else:
        verify(
            args.api.startswith("https://") and args.web.startswith("https://"),
            "The hosted smoke requires HTTPS",
        )
        login = {"email": os.environ["SMOKE_EMAIL"], "password": os.environ["SMOKE_PASSWORD"]}
    times = {}
    with httpx.Client(
        base_url=args.api + "/api/v1/",
        headers={"Origin": args.web},
        timeout=12,
        trust_env=False,
        verify=ssl.create_default_context(cafile=str(args.ca_file)) if args.ca_file else True,
    ) as c:

        def call(method, path, data=None):
            response = c.request(method, path, json=data)
            verify(
                response.status_code == 200 and response.json().get("success"),
                f"Smoke request failed ({response.status_code})",
            )
            return response.json()["data"]

        start = time.perf_counter()
        page = c.get(args.web + "/")
        verify(page.status_code == 200 and "Know before" in page.text, "Dashboard missing")
        times["home_http_ms"] = round((time.perf_counter() - start) * 1000, 1)
        health = call("GET", "health")
        verify(health["status"] == "ok", "Service health")
        if args.local:
            verify(call("GET", "ready")["queue"] == "available", "Queue readiness")
        call("POST", "auth/register" if args.local else "auth/login", login)
        if not args.local:
            session = next(
                (cookie for cookie in c.cookies.jar if cookie.name == "m_phish_session"), None
            )
            verify(session is not None and session.secure, "Expected a Secure session cookie")
        iid = None
        try:
            body = {"url": "https://example.test/controlled?omit=fixture-only"}
            start = time.perf_counter()
            quick = call("POST", "quick-check", body)
            times["quick_http_ms"] = round((time.perf_counter() - start) * 1000, 1)
            verify(quick["url"] == "https://example.test/", "Origin minimization")
            start = time.perf_counter()
            job = call("POST", "investigations", body)
            iid = "investigations/" + job["id"]
            for _ in range(130):
                report = call("GET", iid)
                if report["status"] not in ("QUEUED", "ANALYZING", "RETRYING"):
                    break
                time.sleep(0.5)
            times["investigation_including_queue_ms"] = round(
                (time.perf_counter() - start) * 1000, 1
            )
            verify(
                report["status"] == "COMPLETED" and report["aegis"]["assessments"],
                "Investigation incomplete",
            )
            verify("fixture-only" not in json.dumps(report), "Private query visible")
            verify(
                report["assessment_state"] == "INSUFFICIENT_EVIDENCE",
                "Reserved fixture must have limited coverage",
            )
            verify(
                report["aegis"]["assessments"][0]["outcome"] == "insufficient", "Missing evidence"
            )
            verify(any(r["analyzer"] == "fusion" for r in report["analyzers"]), "No analyzer trace")
            result = {
                "completed": True,
                "service": health,
                "times": times,
                "scope": "Single controlled reserved domain, dashboard HTTP, authenticated quick check, queue, report, origin minimization, cleanup",
                "assessment_state": report["assessment_state"],
            }
        finally:
            try:
                if iid:
                    call("DELETE", iid)
            finally:
                call("DELETE", "auth/account") if args.local else call("POST", "auth/logout")
        verify(c.get("auth/session").status_code == 401, "Session still active")
        print(json.dumps(result, indent=2))
        if args.out:
            args.out.write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
