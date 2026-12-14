"""Dual classifier, page provenance, integration and aggregate benchmark regressions."""

import json
from importlib.metadata import version

import numpy as np
import pytest
from test_url_cnn import write

from backend.app.analysis import build_report
from backend.app.services.ml import url_cnn
from backend.app.services.ml.page_features import ACTIVE_FIELDS, transform, trusted_counts
from backend.app.services.ml.url_cnn import UrlCnnModel
from backend.app.services.webpage.analyzer import parse_html

ORIGIN = "https://sample.example/"
HTML = """
<title>Sample</title><link rel="shortcut icon"><meta name="description" content="test">
<style></style><link rel="stylesheet"><img><img><script></script><iframe></iframe>
<form><input type="password" value="private-test-value"><button>Submit</button>
<input type="hidden"></form>
"""


def test_passive_features_only_for_complete_same_host_html():
    fixture = parse_html(ORIGIN, HTML, "fixture")
    expected = (1, 1, 1, 1, 1, 1, 1, 2, 2, 1)
    assert trusted_counts(fixture, "sample.example") == expected
    assert "private-test-value" not in str(fixture)
    assert trusted_counts(parse_html(ORIGIN, " ", "fixture"), "sample.example") is None
    collector = parse_html(ORIGIN, HTML) | {"final_url": ORIGIN}
    assert trusted_counts(collector, "sample.example") == expected
    for update in [
        {"source": "client_reported"},
        {"final_url": "https://other.example"},
        {"final_url": "https://["},
        {"final_url": None},
        {"availability": "partial"},
        {"html_available": False},
        {"_cnn_counts": {}},
        *[
            {"_cnn_counts": collector["_cnn_counts"] | {"HasTitle": v}}
            for v in [None, True, -1, 2, "0", np.nan]
        ],
    ]:
        assert trusted_counts(collector | update, "sample.example") is None
    assert transform([100] * 10).tolist() == pytest.approx([np.log(51)] * 10)
    for invalid in [None, [], [np.nan] * 10, [0] * 11, [-1] * 10]:
        with pytest.raises(ValueError):
            transform(invalid)


def test_readonly_suite(signed, monkeypatch, tmp_path):
    path = tmp_path / "results.json"
    monkeypatch.setenv("ML_RESEARCH_RESULTS", str(path))
    endpoint = "/api/v1/research/experiments"
    for payload in ["[1]", "{", '{"schema_version":"evaluation-v2","experiments":[null]}']:
        path.write_text(payload)
        assert signed.get(endpoint).json()["data"]["availability"] == "unavailable"
    path.write_text(
        json.dumps(
            {
                "schema_version": "evaluation-v2",
                "benchmark_dataset_samples": 25,
                "evaluated_at": "2026-01-01T00:00:00Z",
                "limitations": ["Test only"],
                "experiments": [
                    {
                        "experiment_id": "fixture",
                        "accuracy": 0.5,
                        "recall": 0.75,
                        "private": "excluded-field",
                    }
                ],
                "diagnostics": {"private": "excluded-field"},
            }
        )
    )
    data = signed.get(endpoint).json()["data"]
    assert data["benchmark_dataset_samples"] == 25 and data["limitations"] == ["Test only"]
    assert data["experiments"][0]["recall"] == 0.75
    assert "excluded-field" not in str(data)


@pytest.fixture
def dual():
    torch = pytest.importorskip("torch")
    from research.hostname_cnn.dual_select import pack
    from research.hostname_cnn.dual_train import DualCNN

    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(42)
        model = DualCNN().eval()
    params = {"calibration_slope": 1.0, "calibration_intercept": 0.0, "threshold": 1.0}
    artifact = {
        "format": url_cnn.DUAL_FORMAT,
        "feature_version": url_cnn.DUAL_FEATURES,
        "alphabet": url_cnn.ALPHABET,
        "max_length": 253,
        "release_gate": "research",
        "tldextract_version": version("tldextract"),
        "model_version": "phiusiil-dual-1-wide",
        "page_fields": list(ACTIVE_FIELDS),
        **params,
        "page_calibration": params | {"threshold": 0.0},
        "weights": {k: pack(v.detach().numpy()) for k, v in model.state_dict().items()},
        "wide": pack(np.random.default_rng(42).normal(0, 0.01, 262144)),
        "dataset_manifest": {"source": "fixture", "license": "fixture", "sha256": "b" * 64},
    }
    return model, artifact


def test_independent_export_parity(dual, tmp_path):
    from research.hostname_cnn.dual_select import ngrams
    from research.hostname_cnn.dual_train import predict, tensors

    net, artifact = dual
    loaded = UrlCnnModel(*write(tmp_path, artifact), allow_ungated=True)
    assert loaded.ungated and loaded.artifact
    hosts = ["sample.example", "foo.test", "a.b.example.co.uk", "xn--bcher-kva.example", "a"]
    seq = np.array(
        [[url_cnn.encode(h, 253), url_cnn.encode_roles(h, 253)] for h in hosts], dtype=np.uint8
    )
    pages = np.ones((len(hosts), 15), dtype=np.int32)
    pages[:, 9] = np.arange(len(hosts)) * 40
    data = {"seq": seq, "pages": pages, "labels": np.zeros(len(hosts))}
    ref = predict(net, tensors(data)).numpy().astype(float)
    ref[:, 0] += ngrams(seq) @ loaded.dual_wide
    for i, h in enumerate(hosts):
        assert loaded.logit(h) == pytest.approx(ref[i, 0], abs=1e-6)
        assert loaded.dual_logit(h, pages[i, 2:12]) == pytest.approx(ref[i, 1], abs=1e-6)


def test_fails_closed_and_never_changes_a_decision(dual, tmp_path, monkeypatch):
    _, artifact = dual
    path, sha = write(tmp_path, artifact)
    monkeypatch.delenv("ML_CNN_ALLOW_UNGATED", raising=False)
    assert UrlCnnModel(path, sha).artifact is None
    monkeypatch.setenv("ML_CNN_ALLOW_UNGATED", "true")
    assert UrlCnnModel(path, "a" * 64).artifact is None
    for env in ["production", "staging"]:
        monkeypatch.setenv("APP_ENV", env)
        assert UrlCnnModel(path, sha, allow_ungated=True).artifact is None
    monkeypatch.setenv("APP_ENV", "test")
    for change in [
        {"release_gate": "passed"},
        {"wide": "bad"},
        {"page_fields": []},
        {"page_calibration": artifact["page_calibration"] | {"threshold": 2}},
    ]:
        assert UrlCnnModel(*write(tmp_path, artifact | change)).artifact is None
    write(tmp_path, artifact)
    monkeypatch.delenv("ML_CNN_ARTIFACT_PATH", raising=False)
    control = build_report(ORIGIN, remote=False, fixture_html=HTML)
    monkeypatch.setenv("ML_CNN_ARTIFACT_PATH", path)
    monkeypatch.setenv("ML_CNN_ARTIFACT_SHA256", sha)
    monkeypatch.setattr(url_cnn, "_global_model", None)
    report = build_report(ORIGIN, remote=False, fixture_html=HTML)
    assert report["url_cnn_prediction"]["model_name"] == "dual-page-cnn"
    assert report["url_cnn_prediction"]["is_phishing"]
    assert report["risk_score"] == control["risk_score"]
    assert report["decision_evidence_ids"] == control["decision_evidence_ids"]
    assert "_cnn_counts" not in str(report) and "private-test-value" not in str(report)
    run = next(r for r in report["analyzers"] if r["analyzer"] == "url_cnn")
    assert run["status"] == "research" and not run["evidence_ids"]
    assert run["artifact_sha256"] == sha
    fallback = build_report(ORIGIN, remote=False)["url_cnn_prediction"]
    assert fallback["model_name"] == "url-char-cnn" and not fallback["is_phishing"]


def test_cnn_lf_normalization_checksum_and_version_sync(tmp_path):
    import hashlib
    import tomllib
    from pathlib import Path

    from backend.app import APP_VERSION

    root = Path(__file__).resolve().parents[2]
    cnn_dir = root / "artifacts" / "cnn"
    cnn_json = cnn_dir / "url_cnn.json"
    sha_file = cnn_dir / "url_cnn.sha256"
    manifest = json.loads((cnn_dir / "model-manifest-v1.json").read_text(encoding="utf-8"))
    expected_sha = sha_file.read_text(encoding="ascii").strip().split()[0]
    assert b"\r\n" not in cnn_json.read_bytes()
    assert manifest["sha256"] == expected_sha
    assert manifest["app_version"] == APP_VERSION
    raw = url_cnn.verify_artifact_checksum(cnn_json, sha256_file=sha_file, require_lf=True)
    assert len(raw) == manifest["resources"]["artifact_bytes"]
    assert UrlCnnModel(str(cnn_json), expected_sha, allow_ungated=True).artifact is not None

    crlf = tmp_path / "crlf.json"
    crlf_bytes = b'{\r\n  "ok": true\r\n}\r\n'
    crlf.write_bytes(crlf_bytes)
    with pytest.raises(ValueError, match="CRLF"):
        url_cnn.verify_artifact_checksum(
            crlf, hashlib.sha256(crlf_bytes).hexdigest(), require_lf=True
        )

    pyproject = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == APP_VERSION
    for rel in (
        "package.json",
        "web/package.json",
        "extension/package.json",
        "extension/manifest.json",
    ):
        assert json.loads((root / rel).read_text(encoding="utf-8"))["version"] == APP_VERSION
    assert (
        json.loads((root / "docs" / "model-manifest-v1.json").read_text(encoding="utf-8"))[
            "app_version"
        ]
        == APP_VERSION
    )
