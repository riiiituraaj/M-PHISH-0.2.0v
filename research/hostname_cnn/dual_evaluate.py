"""Score the frozen export through the application's NumPy runtime on held-out hosts."""

import argparse
import json
import platform
import shutil
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from scipy.special import expit

from backend.app.services.ml.page_features import ACTIVE_FIELDS, transform
from backend.app.services.ml.url_cnn import ALPHABET, UrlCnnModel

from .dual_data import digest, dump, load
from .dual_select import evaluate, ngrams
from .dual_train import predict, restored, tensors


def score_export(run, model, records):
    """Check both heads against the independent Torch implementation over the whole test set."""
    seq = records["seq"]
    counts = records["pages"][:, 2:12]
    if 1 in seq[:, 0]:
        raise ValueError("Unknown character prevents reconstructing a hostname")
    hosts = ["".join(ALPHABET[k - 2] for k in row[row > 0].tolist()) for row in seq[:, 0]]
    # Reconstruct the input to model_input if a repeated www survived normalization.
    hosts = ["www." + h if h.startswith("www.") else h for h in hosts]
    reference = predict(restored(run), tensors(records)).numpy().astype(float)
    if model.dual_wide is not None:
        reference[:, 0] += ngrams(seq) @ model.dual_wide
    outputs = {}
    for i, key in enumerate(("host", "page")):
        cal = model.artifact if i == 0 else model.artifact["page_calibration"]
        expected = expit(reference[:, i] * cal["calibration_slope"] + cal["calibration_intercept"])
        scores = np.full(len(seq), np.nan)
        page_inputs = [None] * len(seq) if i == 0 else [tuple(row) for row in counts.tolist()]
        start = perf_counter()
        for j, (host, page) in enumerate(zip(hosts, page_inputs, strict=True)):
            pred = model.predict_hostname(host, page_counts=page)
            if pred.availability == "available":
                scores[j] = pred.calibrated_probability
        latency = (perf_counter() - start) * 1000 / len(seq)
        valid = np.isfinite(scores)
        delta = float(np.max(np.abs(scores[valid] - expected[valid])))
        if not delta < 0.00005:
            raise ValueError(f"Export mismatch {key} {delta}")
        threshold = cal["threshold"]
        disagreement = int(((scores[valid] >= threshold) != (expected[valid] >= threshold)).sum())
        info = {
            "max_probability_delta": delta,
            "decision_disagreements": disagreement,
            "unavailable": int((~valid).sum()),
            "inference_latency_ms": latency,
        }
        print(key, info, flush=True)
        outputs[key] = scores, threshold, info
    return outputs


def summarize(y, scores, threshold):
    # Abstention cannot trigger a warning. Also publish conservative bounds counting
    # all unsupported inputs as errors. Probability metrics cover scored rows only.
    valid = np.isfinite(scores)
    result = evaluate(y[valid], scores[valid], threshold)
    if not valid.all():
        cm = result["confusion_matrix"]
        result["scored_only_accuracy"] = result["accuracy"]
        result["scored_only_recall"] = result["recall"]
        result["accuracy"] = (cm["tn"] + cm["tp"]) / len(y)
        result["recall"] = cm["tp"] / int(y.sum())
        from backend.app.services.ml.offline import wilson

        result["accuracy_interval_95"] = wilson(cm["tn"] + cm["tp"], len(y))
        result["recall_interval_95"] = wilson(cm["tp"], int(y.sum()))
        result["target_met"] = min(result["accuracy"], result["recall"]) >= 0.92
        result["numerical_safety_gate"] = False
    result["unscored"] = {"phishing": int(y[~valid].sum()), "benign": int((y[~valid] == 0).sum())}
    result["total_rows"] = len(y)
    result["coverage"] = float(valid.mean())
    return result


def report(data, run, output):
    torch.set_num_threads(4)
    selection = json.loads((run / "selection.json").read_text())
    for key, path in [
        ("checkpoint", run / "best.npz"),
        ("artifact", run / "url_cnn.json"),
        ("manifest", data / "manifest.json"),
    ]:
        if digest(path) != selection[key + "_sha256"]:
            raise ValueError("Changed " + key)
    model = UrlCnnModel(str(run / "url_cnn.json"), selection["artifact_sha256"], allow_ungated=True)
    if not model.artifact or not model.ungated:
        raise ValueError(model.reason or "Expected a research-only export")
    manifest = json.loads((data / "manifest.json").read_text())
    test = load(data, "test")
    y = test["labels"]
    outputs = score_export(run, model, test)
    baseline = selection["page_lr"]
    page = test["pages"][:, 2:12]
    outputs["baseline"] = (
        expit(transform(page) @ baseline["coefficients"] + baseline["intercept"]),
        0.5,
        {},
    )
    fresh = test["previous"] == 0
    rich = page[:, -3:].sum(1) >= 3
    masks = {
        "new_groups": fresh,
        "all_test": np.ones_like(fresh),
        "prior_v3_test": test["previous"] == 2,
        "new_groups_rich": fresh & rich,
        "new_groups_sparse": fresh & ~rich,
    }
    comparisons = {}
    for cohort, mask in masks.items():
        comparisons[cohort] = {}
        for name, (p, t, _) in outputs.items():
            result = summarize(y[mask], p[mask], t)
            comparisons[cohort][name] = result
            print(
                cohort,
                name,
                len(y[mask]),
                *(
                    round(result[k], 6)
                    for k in ["accuracy", "recall", "precision", "false_positive_rate", "coverage"]
                ),
                flush=True,
            )
    safety = selection["validation"][selection["host_variant"]]["operating_points"]["safety"]
    comparisons["new_groups"]["host_at_strict_cut"] = summarize(
        y[fresh], outputs["host"][0][fresh], safety["threshold"]
    )
    rows = []
    for key, name, features in [
        ("page", "CNN · hostname and page structure", ["hostname", *ACTIVE_FIELDS]),
        ("host", "CNN · hostname only", ["hostname", selection["host_variant"]]),
        ("baseline", "Logistic regression · page only", list(ACTIVE_FIELDS)),
    ]:
        result = comparisons["new_groups"][key]
        rows.append(
            {
                "experiment_id": "dual-1-" + key,
                "name": name,
                "feature_groups": features,
                "release_gate": "Research only",
                "split_support": {**manifest["split_sizes"], "primary_test": int(fresh.sum())},
                "confidence_intervals": {
                    "accuracy": result["accuracy_interval_95"],
                    "recall": result["recall_interval_95"],
                },
                **result,
                **outputs[key][2],
            }
        )
    results = {
        "schema_version": "evaluation-v2",
        "dataset": "UCI PhiUSIIL, Prasad and Chandra (2024), doi:10.24432/C5Z90W",
        "artifact_sha256": model.sha256,
        "benchmark_dataset_samples": int(fresh.sum()),
        "evaluated_at": datetime.now(UTC).isoformat(),
        "experiments": rows,
        "limitations": [
            "The primary test uses held-out UCI PhiUSIIL domains outside the prior 20,000-host experiment. Phishing is the positive class.",
            "Page features come from published measurements. Their coverage and extraction on live pages are unverified. Hostname-only results apply when these features are missing.",
            f"On pages with at least three images, scripts and stylesheets combined, the page-assisted CNN recalled {comparisons['new_groups_rich']['page']['recall']:.2%} of phishing cases.",
            "Page complexity differs sharply across classes. The dataset may contain repeated templates and collection shortcuts. This is a single-source benchmark without a temporal split.",
            "Accuracy and recall count unsupported hosts as errors. Other metrics use scored examples. Wilson intervals treat rows as independent.",
            "These experimental outputs cannot change risk decisions.",
        ],
        "diagnostics": comparisons,
        "density_definition": "Rich means at least three images, CSS and JS resources combined. Sparse covers the remaining pages.",
        "environment": {
            "python": platform.python_version(),
            **{
                pkg: version(pkg)
                for pkg in ("numpy", "scipy", "torch", "scikit-learn", "tldextract")
            },
        },
    }
    output.mkdir(parents=True, exist_ok=False)
    for name in ["training.json", "history.json", "best.json", "selection.json", "url_cnn.json"]:
        shutil.copyfile(run / name, output / name)
    shutil.copyfile(data / "manifest.json", output / "manifest.json")
    dump(output / "results.json", results)
    (output / "url_cnn.sha256").write_text(
        model.sha256 + "  url_cnn.json\n", encoding="ascii", newline="\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for name in ("data", "run", "output"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    report(args.data, args.run, args.output)
