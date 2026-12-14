"""Stored aggregate research results only. Training is an explicit offline command."""

import json
import os
from pathlib import Path

PUBLIC_FIELDS = {
    "experiment_id",
    "name",
    "model_name",
    "feature_groups",
    "accuracy",
    "precision",
    "recall",
    "f1",
    "roc_auc",
    "pr_auc",
    "false_positive_rate",
    "false_negative_rate",
    "brier_score",
    "inference_latency_ms",
    "release_gate",
    "split_support",
    "support",
    "confusion_matrix",
    "confidence_intervals",
    "precision_interval_95",
    "recall_interval_95",
    "fpr_interval_95",
    "accuracy_interval_95",
    "coverage",
    "unscored",
    "threshold",
}


def stored_suite() -> dict:
    empty = {
        "experiments": [],
        "availability": "unavailable",
        "benchmark_dataset_samples": None,
        "evaluated_at": None,
        "primary_model": None,
        "limitations": ["No independent detection validation is bundled."],
    }
    configured = os.getenv("ML_RESEARCH_RESULTS")
    if not configured:
        return empty
    try:
        with Path(configured).open("rb") as file:
            raw = file.read(4_000_001)
        if len(raw) > 4_000_000:
            return empty
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("schema_version") != "evaluation-v2":
            return empty
        rows = data.get("experiments")
        if (
            not isinstance(rows, list)
            or not rows
            or not all(
                isinstance(r, dict) and isinstance(r.get("experiment_id"), str) for r in rows
            )
        ):
            return empty
        results = {
            **empty,
            "availability": "available",
            "experiments": [{k: v for k, v in r.items() if k in PUBLIC_FIELDS} for r in rows],
        }
        samples = data.get("benchmark_dataset_samples")
        if type(samples) is int and samples > 0:
            results["benchmark_dataset_samples"] = samples
        stamp = data.get("evaluated_at") or data.get("created_at")
        if isinstance(stamp, str):
            results["evaluated_at"] = stamp
        limits = data.get("limitations")
        if isinstance(limits, list) and limits and all(isinstance(s, str) for s in limits):
            results["limitations"] = limits
        json.dumps(results, allow_nan=False)
        return results
    except (OSError, ValueError, TypeError, RecursionError):
        return empty


def run_multimodal_experiments(random_state: int = 42, force_rerun: bool = False) -> list[dict]:
    if force_rerun:
        raise ValueError(
            "Research execution is offline only: python -m backend.app.services.ml.offline"
        )
    return stored_suite()["experiments"]
