import json
import subprocess

from backend.app.analysis import build_report
from backend.app.collector import Target, inspect
from backend.app.services.webpage.analyzer import parse_html
from backend.app.visual import inspect_visual


def test_negative_client_observation_cannot_erase_collected_danger(monkeypatch):
    html = '<form action="https://collector.example/submit"><input type="password"></form>'
    monkeypatch.setattr(
        "backend.app.analysis.analyze_sync",
        lambda *a, **kw: parse_html("https://site.example", html) | {"raw_html": html},
    )
    report = build_report(
        "https://site.example",
        context={
            "observations": {
                "consent": True,
                "password_inputs": 0,
                "forms": 0,
                "form_actions": [],
                "fields": [],
            }
        },
    )
    assert report["classification"] in ("HIGH", "CRITICAL")
    assert report["page_analysis"]["password_inputs"] == 1
    assert report["page_analysis"]["client_observations"]["password_inputs"] == 0


def test_collector_deadline_becomes_unavailable(monkeypatch):
    def timeout(*a, **kw):
        raise subprocess.TimeoutExpired("collector", 24)

    monkeypatch.setattr("backend.app.collector.bounded_run", timeout)
    result = inspect(Target(url="https://example.com"))
    assert result["availability"] == "unavailable"
    assert result["acquisition"]["status"] == "connection_timeout"


def test_dns_evidence_survives_collector_resolver_failure(monkeypatch):
    from backend.app import analysis
    from backend.app.services.webpage.analyzer import unavailable

    monkeypatch.setenv("DOMAIN_DNS_MODE", "enabled")
    monkeypatch.setattr(
        "backend.app.services.domain.analyzer.verify_live_egress",
        lambda *_args, **_kwargs: (True, "verified"),
    )
    monkeypatch.setattr(
        "backend.app.services.domain.analyzer.bounded_run",
        lambda *_args, **_kwargs: json.dumps(
            {
                "hostname": "example.com",
                "availability": "available",
                "reason": None,
                "a_records": ["93.184.216.34"],
                "aaaa_records": [],
                "observed_at": "2026-01-01T00:00:00+00:00",
            }
        ).encode(),
    )
    monkeypatch.setattr(
        analysis,
        "analyze_sync",
        lambda *_args, **_kwargs: unavailable(
            "dns_resolver_unavailable", stage="dns_resolution"
        ),
    )

    report = build_report("https://example.com", remote=True)

    assert report["domain_analysis"]["a_records"] == ["93.184.216.34"]
    assert next(r for r in report["analyzers"] if r["analyzer"] == "domain_dns")["status"] == (
        "available"
    )
    assert report["page_analysis"]["acquisition"]["status"] == "dns_resolver_unavailable"
    assert report["trust"]["modalities"]["domain"]["state"] == "available"
    assert report["trust"]["modalities"]["dom"]["state"] == "failed"
    assert report["trust"]["modalities"]["identity"]["state"] == "partial"


def test_domain_dns_probe_distinguishes_transient_and_negative_answers(monkeypatch):
    import socket

    from backend.app.services.domain.probe import probe

    def temporary_failure(*_args, **_kwargs):
        raise socket.gaierror(socket.EAI_AGAIN, "temporary resolver failure")

    def negative_answer(*_args, **_kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "name not found")

    monkeypatch.setattr(socket, "getaddrinfo", temporary_failure)
    assert probe("https://example.com")["reason"] == "dns_resolver_unavailable"

    monkeypatch.setattr(socket, "getaddrinfo", negative_answer)
    assert probe("https://example.com")["reason"] == "dns_negative"


def test_identity_check_runs_without_page_and_does_not_infer_impersonation():
    from backend.app.services.identity.analyzer import analyze_identity

    identity = analyze_identity(
        "https://google-login.example.com",
        {"availability": "unavailable"},
    )

    assert identity.availability == "partial"
    assert identity.identity_consistency == "UNKNOWN"
    assert identity.is_impersonation_suspected is False
    assert "does not establish an identity claim" in identity.explanation


def test_visual_consent_sensitive_and_disabled_states(monkeypatch):
    monkeypatch.delenv("ENABLE_VISUAL", raising=False)
    assert inspect_visual("<p>test</p>")["reason"] == "consent_absent"
    assert inspect_visual("<p>test</p>", True)["reason"] == "disabled_provider"
    assert (
        inspect_visual('<input type="password">', True, True)["reason"]
        == "sensitive_form_capture_not_supported"
    )


def test_campaign_requires_specific_owned_endpoint():
    html = '<form action="https://collector.example/submit"><input type="password"></form>'
    first = build_report("https://one.example", fixture_html=html, remote=False, owner_id="alice")
    second = build_report(
        "https://two.example",
        fixture_html=html,
        remote=False,
        owner_id="alice",
        recent_reports=[first | {"owner_id": "alice"}],
    )
    assert second["campaign_similarity"]["has_related_campaign"]
    isolated = build_report(
        "https://two.example",
        fixture_html=html,
        remote=False,
        owner_id="bob",
        recent_reports=[first | {"owner_id": "alice"}],
    )
    assert not isolated["campaign_similarity"]["has_related_campaign"]
