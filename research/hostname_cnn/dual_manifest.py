"""Record inference-only CPU measurements and the reviewed model contract."""

import argparse
import hashlib
import json
import platform
from pathlib import Path
from time import perf_counter

import numpy as np
import psutil

from backend.app import APP_VERSION
from backend.app.services.ml.url_cnn import UrlCnnModel


def profile(folder):
    def read(file):
        return json.loads((folder / file).read_text(encoding="utf8"))

    results = read("results.json")
    selection = read("selection.json")
    path = folder / "url_cnn.json"
    sha = selection["artifact_sha256"]
    if sha != results["artifact_sha256"] or hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError("The selection, report and weights must belong to one run")
    process = psutil.Process()
    before = process.memory_info().rss
    start = perf_counter()
    runtime = UrlCnnModel(str(path), sha, allow_ungated=True)
    elapsed = 1000 * (perf_counter() - start)
    if not runtime.artifact or not runtime.ungated:
        raise ValueError(runtime.reason or "Expected a research artifact")
    a = runtime.artifact
    resources = {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "device": "CPU",
        "artifact_bytes": path.stat().st_size,
        "load_with_warmup_ms": elapsed,
        "process_rss_before_bytes": before,
        "process_rss_after_bytes": process.memory_info().rss,
        "scope": "1,000 serial cached calls per input type using reserved example hosts. Includes encoding and prediction. Excludes HTML collection and parsing.",
    }
    for mode, counts in [("host", None), ("page", (1, 0, 1, 0, 1, 0, 0, 3, 2, 4))]:
        times = []
        for i in range(1000):
            host = f"sample-{i}.example.com"
            start = perf_counter()
            prediction = runtime.predict_hostname(host, page_counts=counts)
            times.append(1000 * (perf_counter() - start))
            if prediction.availability != "available":
                raise ValueError("Unexpected abstention")
        resources[mode + "_latency_ms"] = {
            "median": float(np.median(times)),
            "p95": float(np.quantile(times, 0.95)),
        }
    print(resources)

    def calibration(info):
        return {k: info[k] for k in ("calibration_slope", "calibration_intercept", "threshold")}

    manifest = {
        "schema_version": "dual-model-manifest-v1",
        "app_version": APP_VERSION,
        "model_id": "m-phish-dual-cnn",
        "model_version": a["model_version"],
        "task": "Estimate the published phishing label of a hostname, optionally with passive HTML measurements.",
        "artifact": "url_cnn.json",
        "sha256": sha,
        "framework": "PyTorch CPU training, scikit-learn logistic calibration and optional lexical features, NumPy CPU inference",
        "versions": results["environment"],
        "format": a["format"],
        "feature_version": a["feature_version"],
        "training": read("training.json"),
        "input": {
            "hostname": "int64 N x 2 x 253, character and domain role. Pad 0, unknown 1, alphabet offset 2. Roles 1 subdomain, 2 name, 3 suffix.",
            "alphabet": a["alphabet"],
            "normalization": "Lowercase, strip trailing dots, IDNA, remove one leading www., private-aware offline suffix extraction. Right-align, mask pads, reject unsupported hostnames.",
            "page_fields": a["page_fields"],
            "page_transform": "N x 10. Natural log of 1 + min(count,50). Presence flags are binary.",
            "fallback": "No eligible measurements selects the hostname head. Leave out the page branch entirely.",
            "wide_buckets": len(runtime.dual_wide) if runtime.dual_wide is not None else 0,
        },
        "output": {
            "shape": "One calibrated scalar per input using the eligible head",
            "calibration": "Fit on the calibration partition. sigmoid(slope * margin + intercept). Positive at or above the validation-selected threshold.",
            "class_mapping": {"1": "phishing", "0": "legitimate"},
            "host": calibration(a),
            "page": calibration(a["page_calibration"]),
        },
        "source": a["dataset_manifest"],
        "license": "Dataset CC BY 4.0. Local evaluation only. Project and weight redistribution permission has not been established.",
        "resources": resources,
        "evaluation": {
            "report": "results.json",
            "partitions": "manifest.json",
            "evaluated_at": results["evaluated_at"],
            "primary_examples": results["benchmark_dataset_samples"],
            "requested_minimum": {"accuracy": 0.92, "recall": 0.92},
            "results": {
                r["experiment_id"]: {
                    k: r[k]
                    for k in (
                        "accuracy",
                        "recall",
                        "precision",
                        "false_positive_rate",
                        "fpr_interval_95",
                        "target_met",
                        "numerical_safety_gate",
                    )
                }
                for r in results["experiments"]
            },
        },
        "limitations": results["limitations"],
        "production_eligible": False,
        "policy": "Research diagnostics only. Excluded from risk scores and interventions.",
    }
    (folder / "model-manifest-v1.json").write_text(
        json.dumps(manifest, indent=2, allow_nan=False), encoding="utf8", newline="\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    profile(cli.parse_args().folder)
