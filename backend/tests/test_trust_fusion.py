from datetime import UTC, datetime

from backend.app.services.trust.fusion import (
    file_metadata_assessment,
    fuse,
    text_assessment,
)


def report_fixture(**overrides):
    report = {
        "id": "assessment-123",
        "url": "https://example.test",
        "created_at": datetime.now(UTC).isoformat(),
        "evidence": [],
        "page_analysis": {},
        "domain_analysis": {},
        "visual_analysis": {},
        "identity_analysis": {},
        "analyzers": [],
        "campaign_similarity": {},
        "aegis": {"assessments": []},
    }
    report.update(overrides)
    return report


def test_insufficient_evidence_has_no_score():
    trust = fuse(report_fixture())

    assert trust["assessment_id"] == "assessment-123"
    assert trust["target"] == "https://example.test"
    assert trust["state"] == "insufficient"
    assert trust["score"] is None
    assert 0 <= trust["coverage"] <= 100


def test_research_only_model_never_enters_production_score():
    report = report_fixture(
        evidence=[
            {
                "id": "model-evidence",
                "category": "MODEL",
                "source": "url_cnn",
                "title": "Experimental model signal",
                "description": "Research-only inference.",
                "weight": True,
            }
        ],
        analyzers=[
            {
                "analyzer": "url_cnn",
                "status": "research",
                "version": "url-cnn-research-1",
            }
        ],
    )

    trust = fuse(report)

    assert trust["modalities"]["model"]["state"] == "research_only"
    assert all(finding["modality"] != "model" for finding in trust["findings"])
    assert trust["model_versions"]["url_cnn"] == "url-cnn-research-1"


def test_matching_reports_reproduce_matching_scores():
    report = report_fixture(
        evidence=[
            {
                "id": "url-evidence",
                "category": "URL",
                "source": "url_analyzer",
                "title": "Suspicious address",
                "description": "Address structure requires review.",
                "weight": True,
            }
        ],
        domain_analysis={"a_records": ["192.0.2.10"], "tls": {"available": True}},
        page_analysis={
            "availability": "available",
            "html_available": True,
            "redirect_chain": [],
        },
    )

    first = fuse(report)
    second = fuse(report)

    assert first["assessment_id"] == second["assessment_id"] == "assessment-123"
    assert first["score"] == second["score"]
    assert first["score"] is not None
    assert 0 <= first["score"] <= 100


def test_critical_action_remains_visible_when_evidence_is_limited():
    report = report_fixture(
        aegis={
            "assessments": [
                {
                    "action": "form_submit",
                    "outcome": "strong_warning",
                    "sensitivity": "sensitive",
                    "relationship": "unrelated",
                    "destination": "http://collector.test",
                    "explanation": "The form sends sensitive data to an unrelated HTTP recipient.",
                    "guidance": "Cancel and verify the recipient independently.",
                }
            ]
        }
    )

    trust = fuse(report)

    assert trust["critical_actions"]
    assert trust["critical_actions"][0]["guidance"] == (
        "Cancel and verify the recipient independently."
    )


def test_text_assessment_abstains_and_does_not_store_text():
    trust = text_assessment(
        "sms",
        "ACT NOW. Verify your password at https://example.test/login",
        "text-assessment-123",
        datetime.now(UTC),
    )

    assert trust["input_type"] == "sms"
    assert trust["assessment_id"] == "text-assessment-123"
    assert trust["state"] == "insufficient"
    assert trust["score"] is None
    assert trust["modalities"]["communication"]["state"] == "available"
    assert "password" not in str(trust["target"]).lower()
    assert trust["principal_findings"]


def test_file_metadata_assessment_abstains_without_scanning():
    trust = file_metadata_assessment(
        "invoice.exe",
        "application/octet-stream",
        123456,
        "a" * 64,
        "file-assessment-123",
        datetime.now(UTC),
    )

    assert trust["input_type"] == "file"
    assert trust["state"] == "insufficient"
    assert trust["score"] is None
    assert trust["modalities"]["download"]["state"] == "available"
    assert trust["principal_findings"]
