from threading import Event

from test_url_cnn import artifact, write

from backend.app.analysis import build_report
from backend.app.services.ml import registry, url_cnn


def setup_model(monkeypatch, path, sha):
    monkeypatch.setenv("ML_CNN_ARTIFACT_PATH", path)
    monkeypatch.setenv("ML_CNN_ARTIFACT_SHA256", sha)
    monkeypatch.setattr(url_cnn, "_global_model", None)


def test_experimental_inference_never_changes_policy(tmp_path, monkeypatch):
    path, sha = write(tmp_path, artifact(gate="failed", threshold=0))
    setup_model(monkeypatch, path, sha)
    monkeypatch.setenv("ML_CNN_ALLOW_UNGATED", "true")
    report = build_report("https://example.com/private?secret=ignored", remote=False)
    assert report["url_cnn_prediction"]["is_phishing"]
    assert report["risk_score"] == 0
    assert report["aegis"]["assessments"][0]["outcome"] == "insufficient"
    assert "ignored" not in str(report)
    run = next(r for r in report["analyzers"] if r["analyzer"] == "url_cnn")
    assert run["status"] == "research" and run["artifact_sha256"] == sha
    assert not run["evidence_ids"]
    monkeypatch.setenv("APP_ENV", "production")
    assert url_cnn.UrlCnnModel(path, sha, allow_ungated=True).artifact is None


def test_cnn_decision_has_provenance(tmp_path, monkeypatch):
    setup_model(monkeypatch, *write(tmp_path, artifact(threshold=0)))
    report = build_report("https://example.com", remote=False)
    run = next(r for r in report["analyzers"] if r["analyzer"] == "url_cnn")
    assert run["status"] == "available" and run["duration_ms"] >= 0
    assert run["evidence_ids"] == report["decision_evidence_ids"]
    view = report["aegis"]["assessments"][0]
    assert view["outcome"] == "review" and run["evidence_ids"][0] in view["refs"]
    assert report["risk_score"] == 50
    assert report["risk_attribution"]["MODEL_FLOOR_INCREMENT"] == 50
    assert (
        url_cnn.get_url_cnn().predict_hostname("https://example.com/").availability == "unavailable"
    )


def test_missing_model_with_full_observations_abstains(tmp_path, monkeypatch):
    from backend.app import analysis

    setup_model(monkeypatch, str(tmp_path / "private-path.json"), "0" * 64)
    monkeypatch.setattr(
        analysis,
        "analyze_sync",
        lambda *args, **kw: {
            "availability": "available",
            "source": "isolated_collector",
            "domain_analysis": {
                "availability": "available",
                "a_records": ["example"],
                "tls": {"available": True},
            },
        },
    )
    report = build_report("https://example.com")
    assert report["coverage"]["fraction"] == 1
    assert report["assessment_state"] == "INSUFFICIENT_EVIDENCE"
    assert report["classification"] == "UNKNOWN"
    assert report["aegis"]["assessments"][0]["outcome"] == "insufficient"
    assert "private-path" not in str(report)


def test_deadline_and_capacity(monkeypatch):
    ready, release = Event(), Event()

    def slow(_host):
        ready.set()
        release.wait(4)

    monkeypatch.setattr(registry, "_predict", slow)
    monkeypatch.setenv("ML_CNN_ARTIFACT_PATH", "fixture")
    try:
        assert registry.bounded_prediction("example.com", timeout=0.04)[2] == "timeout"
        assert ready.wait(1)
        assert registry.bounded_prediction("example.com")[2] == "capacity"
    finally:
        release.set()
        registry._pool.submit(lambda: None).result(timeout=1)


def test_model_contract_and_provenance_required_for_deployment(tmp_path, monkeypatch):
    from importlib.metadata import version

    monkeypatch.setenv("APP_ENV", "production")
    model = artifact()
    model["tldextract_version"] = "incompatible"
    assert url_cnn.UrlCnnModel(*write(tmp_path, model)).artifact is None
    model["tldextract_version"] = version("tldextract")
    assert url_cnn.UrlCnnModel(*write(tmp_path, model)).artifact is None
    model["dataset_manifest"] = {"source": "fixture", "license": "test-only", "sha256": "a" * 64}
    assert url_cnn.UrlCnnModel(*write(tmp_path, model)).artifact is not None
    model["release_gate"] = "failed"
    assert url_cnn.UrlCnnModel(*write(tmp_path, model), allow_ungated=True).artifact is None
