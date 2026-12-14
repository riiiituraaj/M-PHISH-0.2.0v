import hashlib
import json
import time
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from sqlalchemy import select, update

from backend.app.core import storage as db
from backend.app.jobs import run_job
from backend.app.services.ml.dataset import FEATURE_NAMES, single_feature_shortcuts
from backend.app.services.ml.model import ThreatModel
from backend.app.services.ml.offline import (
    deployment_eligible,
    load_dataset,
    metrics,
    release_gate,
    split_indices,
    temporal_split_indices,
)


def test_expired_lease_recovery_and_failure_retry(signed, monkeypatch):
    iid = signed.post("/api/v1/investigations", json={"url": "https://example.com"}).json()["data"][
        "id"
    ]
    with db.transaction() as conn:
        conn.execute(
            update(db.jobs)
            .where(db.jobs.c.id == iid)
            .values(status="ANALYZING", lease_until=time.time() - 10, attempts=1)
        )
    run_job(iid)
    assert signed.get("/api/v1/investigations/" + iid).json()["data"]["status"] == "COMPLETED"
    other = signed.post("/api/v1/investigations", json={"url": "https://example.com"}).json()[
        "data"
    ]["id"]

    def crash(*args, **kw):
        raise TimeoutError("private URL must not enter logs")

    monkeypatch.setattr("backend.app.main.build_report", crash)
    import pytest

    for _ in range(3):
        with pytest.raises(TimeoutError):
            run_job(other)
    assert signed.get("/api/v1/investigations/" + other).json()["data"]["status"] == "FAILED"


def test_retention_deletes_jobs_and_reports(signed):
    iid = signed.post("/api/v1/investigations", json={"url": "https://example.com"}).json()["data"][
        "id"
    ]
    run_job(iid)
    with db.transaction() as conn:
        conn.execute(update(db.jobs).where(db.jobs.c.id == iid).values(expires_at=time.time() - 1))
    assert signed.get("/api/v1/investigations/" + iid).status_code == 404
    assert db.purge_expired() == 1
    with db.transaction() as conn:
        assert conn.execute(select(db.reports).where(db.reports.c.id == iid)).first() is None


def test_pdf_json_export_authorized_and_escaped(signed):
    iid = signed.post("/api/v1/investigations", json={"url": "https://example.com"}).json()["data"][
        "id"
    ]
    run_job(iid)
    response = signed.get("/api/v1/investigations/" + iid + "/export?format=pdf")
    assert response.status_code == 200 and response.content.startswith(b"%PDF")
    assert signed.get("/api/v1/investigations/" + iid + "/export?format=json").json()["id"] == iid


def test_synthetic_shortcut_and_uncertainty_gate():
    X = np.zeros((200, len(FEATURE_NAMES)))
    labels = np.array([0] * 100 + [1] * 100)
    X[:, 3] = np.where(labels, 6, 2)
    assert single_feature_shortcuts(X, labels)
    perfect = metrics(labels, labels)
    assert perfect["accuracy"] == 1
    assert not release_gate(perfect)  # 100 negatives cannot support <=1% FPR upper bound


def test_group_splits_are_disjoint():
    labels = np.array([0, 1] * 200)
    groups = np.repeat(np.arange(100), 4)
    splits = split_indices(labels, groups)
    names = list(splits)
    for i, name in enumerate(names):
        for other in names[i + 1 :]:
            assert set(groups[splits[name]]).isdisjoint(groups[splits[other]])


def test_temporal_group_splits_are_ordered_and_drop_cross_boundary_campaigns():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    labels, groups, timestamps = [], [], []
    for group in range(120):
        labels.append(group % 2)
        groups.append(f"domain-{group}")
        timestamps.append(start + timedelta(days=group))
    labels.extend([0, 1])
    groups.extend(["crossing-campaign", "crossing-campaign"])
    timestamps.extend([start + timedelta(days=40), start + timedelta(days=90)])

    splits, metadata = temporal_split_indices(np.asarray(labels), np.asarray(groups), timestamps)
    assert metadata["excluded_cross_boundary_groups"] == 1
    assert metadata["excluded_cross_boundary_records"] == 2
    times = np.asarray([value.timestamp() for value in timestamps])
    names = list(splits)
    for index, name in enumerate(names):
        assert len(np.unique(np.asarray(labels)[splits[name]])) == 2
        for other in names[index + 1 :]:
            assert set(np.asarray(groups)[splits[name]]).isdisjoint(
                np.asarray(groups)[splits[other]]
            )
        if index:
            assert times[splits[names[index - 1]]].max() < times[splits[name]].min()


def test_temporal_split_requires_timezone_and_only_it_can_qualify_for_release():
    with pytest.raises(ValueError, match="timezone-aware"):
        temporal_split_indices(
            np.asarray([0, 1]),
            np.asarray(["domain-a", "domain-b"]),
            [datetime(2026, 1, 1), datetime(2026, 1, 2)],
        )

    result = {
        "precision_interval_95": [0.96, 0.99],
        "recall_interval_95": [0.91, 0.95],
        "fpr_interval_95": [0.0, 0.009],
    }
    assert deployment_eligible(result, "real_labelled", [], "temporal_grouped")
    assert not deployment_eligible(result, "real_labelled", [], "random_grouped")
    assert not deployment_eligible(result, "synthetic", [], "temporal_grouped")
    assert not deployment_eligible(result, "real_labelled", ["shortcut"], "temporal_grouped")


def test_dataset_loader_joins_campaigns_and_normalizes_observation_times(tmp_path):
    observed_at = datetime(2026, 1, 1, tzinfo=UTC)
    records = [
        {
            "target_url": f"https://tenant{index}.site{index}.com",
            "label": index % 2,
            "observed_at": (observed_at + timedelta(days=index)).isoformat(),
            "url_features": {"url_length": index + 20},
            "campaign_id": "shared-campaign" if index < 2 else f"campaign-{index}",
        }
        for index in range(80)
    ]
    records.extend(
        [
            records[0] | {"target_url": records[0]["target_url"] + "/login?ref=fixture"},
            records[0] | {"target_url": "https://other.example.net"},
            records[0] | {"target_url": records[0]["target_url"].replace("https://", "http://")},
        ]
    )

    def write_fixture(name, rows):
        dataset = tmp_path / f"{name}.jsonl"
        raw = "".join(json.dumps(record) + "\n" for record in rows).encode()
        dataset.write_bytes(raw)
        manifest = tmp_path / f"{name}.manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "dataset_version": "fixture-v1",
                    "source": "synthetic unit-test fixture",
                    "license": "internal test fixture",
                    "usage_permission": "test only",
                    "collected_at": observed_at.isoformat(),
                    "label_methodology": "deterministic fixture labels",
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "kind": "synthetic",
                }
            ),
            encoding="utf-8",
        )
        return dataset, manifest

    dataset, manifest = write_fixture("valid", records)
    _, labels, groups, _, timestamps, _, ingestion = load_dataset(dataset, manifest)
    assert len(labels) == 82
    assert ingestion == {
        "records_read": 83,
        "exact_duplicates_removed": 1,
        "records_retained": 82,
    }
    assert groups[0] == groups[1]
    assert groups[1] != groups[2]
    assert groups[0] == groups[-1]
    assert timestamps[0] == observed_at
    assert timestamps[79] == observed_at + timedelta(days=79)

    conflicting = records + [
        records[0] | {"target_url": records[0]["target_url"] + "/different", "label": 1}
    ]
    dataset, manifest = write_fixture("conflicting", conflicting)
    with pytest.raises(ValueError, match="Conflicting labels"):
        load_dataset(dataset, manifest)


def test_untrusted_model_never_deserialized(tmp_path):
    target = tmp_path / "payload.pkl"
    target.write_bytes(b"not a model")
    result = ThreatModel(artifact_path=str(target), expected_checksum="0" * 64).predict_multimodal(
        {"url_length": 20}
    )
    assert result.availability == "unavailable"


def test_provider_injection_cannot_override_policy(monkeypatch):
    from backend.app.services.ai import grounded

    monkeypatch.setenv("AI_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-only")

    class Reply:
        content = b"{}"

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "evidence_ids": ["invented"],
                                    "safe_route": "https://attacker.example",
                                }
                            )
                        }
                    }
                ]
            }

    monkeypatch.setattr(grounded.httpx.Client, "post", lambda *a, **kw: Reply())
    fallback = {
        "provider": "fallback",
        "summary": "Observed warning",
        "recommended_action": "Pause",
    }
    result = grounded.explain(
        [{"id": "real", "category": "URL", "title": "Observed", "severity": "HIGH"}],
        fallback,
        True,
    )
    assert result["provider"] == "fallback" and result["recommended_action"] == "Pause"
    assert "safe_route" not in result
