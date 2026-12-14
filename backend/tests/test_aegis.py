import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.analysis import build_report
from backend.app.main import app
from backend.app.services.context.aegis import Graph, Result, sensitivity
from backend.app.services.risk.engine import assess


def check(html):
    return build_report(
        "https://shop.example.com/private?q=private", fixture_html=html, remote=False
    )


def test_only_bound_recipients_influence_actions():
    report = check(
        '<form action="/home"><input type="password"></form><form action="https://support.example/help"><input type="email"></form>'
    )
    assert report["classification"] == "UNKNOWN"
    view, login, contact = report["aegis"]["assessments"]
    assert view["outcome"] == login["outcome"] == "insufficient"
    assert login["destination"] == "https://shop.example.com/"
    assert contact["destination"] == "https://support.example/" and contact["outcome"] == "review"
    assert all(not a["intervention_eligible"] for a in [view, login, contact])


def test_provenance_serialization_and_unknown_references():
    report = check(
        '<form action="http://recipient.example/private?token=sentinel"><input autocomplete="cc-number"><input autocomplete="one-time-code"></form>'
    )
    result = Result.model_validate(report["aegis"])
    text = result.graph.canonical()
    assert "private" not in text and "sentinel" not in text
    assert Graph.model_validate_json(text).canonical() == text
    assert [a.action for a in result.assessments] == ["view", "payment", "provide_otp"]
    assert result.assessments[1].outcome == "strong_warning"
    assert result.assessments[0].outcome == "insufficient"
    assert sensitivity(result.graph, 0.5)[0]["hypothetical"]
    bad = json.loads(text)
    bad["edges"][0]["target"] = "unknown"
    with pytest.raises(ValidationError):
        Graph.model_validate(bad)
    bad = json.loads(text)
    bad["nodes"].append(bad["nodes"][0])
    with pytest.raises(ValidationError):
        Graph.model_validate(bad)
    report["aegis"]["assessments"][0]["refs"] = ["missing"]
    with pytest.raises(ValidationError):
        Result.model_validate(report["aegis"])


@pytest.mark.parametrize(
    "target",
    ["https://accounts.google.com/", "https://checkout.stripe.com/", "https://auth.example.com/"],
)
def test_provider_context_does_not_prove_identity(target):
    view, action = check(f'<form action="{target}"><input type="password"></form>')["aegis"][
        "assessments"
    ]
    assert action["outcome"] == view["outcome"] == "insufficient"
    assert action["relationship"] != "unrelated"


def test_client_aggregate_cannot_invent_form_binding():
    result = build_report(
        "https://shop.example.com",
        remote=False,
        context={
            "observations": {
                "consent": True,
                "forms": 2,
                "password_inputs": 1,
                "fields": ["password"],
                "form_actions": ["https://other.example/"],
            }
        },
    )
    assert len(result["aegis"]["assessments"]) == 1
    assert result["classification"] == "UNKNOWN"
    assert result["identity_analysis"]["destination_relationship"] == "unknown"


def test_unsupported_associations_and_unsourced_claims():
    value = check(
        '<title>Netflix login</title><form><input type="password"><button formaction="https://other.example/">Send</button></form>'
    )
    assert not value["identity_analysis"]["is_impersonation_suspected"]
    assert value["aegis"]["assessments"][1]["destination"] is None
    assert not check('<title>Google Account tutorial</title><form><input type="password"></form>')[
        "identity_analysis"
    ]["is_impersonation_suspected"]


def test_dedup_caps_and_missingness():
    sample = {"category": "URL", "weight": 15, "id": "sample"}
    result = assess(
        [sample, sample, sample | {"category": "DOMAIN"}, sample | {"id": "other", "weight": 9}]
    )
    assert (
        result.score == 15
        and result.decision_evidence_ids == ["sample"]
        and result.level == "UNKNOWN"
    )
    assert assess([sample | {"weight": 100}]).score == 40
    assert assess([sample | {"availability": "unavailable"}]).score == 0


def test_rejected_sensitive_free_text_and_actual_action(signed):
    for extra in (
        {"session_id": "sentinel"},
        {"observations": {"consent": True, "page_fingerprint": "sentinel"}},
        {"observations": {"password": "sentinel"}},
    ):
        resp = signed.post(
            "/api/v1/investigations", json={"url": "https://example.com", "context": extra}
        )
        assert resp.status_code == 422 and "sentinel" not in resp.text
    result = signed.post(
        "/api/v1/dynamic-trust/evaluate",
        json={
            "url": "https://example.com",
            "action_type": "form_submit",
            "action_details": {
                "field_categories": ["otp"],
                "form_action": "http://recipient.example/path?token=sentinel",
            },
        },
    ).json()["data"]
    assert result["requires_intervention"]
    assert result["aegis"]["assessments"][1]["outcome"] == "strong_warning"
    assert "sentinel" not in str(result)


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("WEB_ORIGINS", "https://ok.example,http://localhost"),
        ("EXTENSION_IDS", "*"),
        ("DATABASE_URL", "sqlite:///test.db"),
        ("REDIS_URL", "invalid"),
    ],
)
def test_production_configuration(monkeypatch, key, bad):
    for name, v in {
        "APP_ENV": "production",
        "WEB_ORIGINS": "https://web.example",
        "EXTENSION_IDS": "a" * 32,
        "DATABASE_URL": "postgresql+psycopg://db.example/db",
        "REDIS_URL": "rediss://queue.example",
    }.items():
        monkeypatch.setenv(name, v)
    with TestClient(app):
        pass
    monkeypatch.setenv(key, bad)
    with pytest.raises(RuntimeError), TestClient(app):
        pass
