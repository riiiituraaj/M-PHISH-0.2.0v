from backend.app.analysis import build_report
from backend.app.services.claims.regions import PENDING_REVIEW, topics


def test_topics_are_neutral_and_dont_echo_text():
    page = {"source": "fixture", "title": "Net banking, KYC, UPI and QR code, placeholder-123"}
    assert topics(page) == ["Banking", "UPI payment", "Identity verification", "QR code"]
    for locale in PENDING_REVIEW:
        assert topics(page, locale) == []
    assert not topics(page | {"source": "client_reported"})
    assert not topics({"title": "KYC"})
    reports = [
        build_report("https://example.com", remote=False, fixture_html=f"<title>{title}</title>")
        for title in ["UPI and KYC", "Home"]
    ]
    assert reports[0]["deceptive_claim_analysis"]["title_topics"] == [
        "UPI payment",
        "Identity verification",
    ]
    assert reports[0]["risk_score"] == reports[1]["risk_score"]
    assert reports[0]["aegis"]["assessments"] == reports[1]["aegis"]["assessments"]
