"""Offline calibration, ablations and validation-only selection. Does not read test examples."""

import argparse
import base64
from importlib.metadata import version
from pathlib import Path

import numpy as np
import torch
from scipy import sparse
from sklearn.linear_model import LogisticRegression

from backend.app.services.ml.offline import metrics, release_gate, wilson
from backend.app.services.ml.page_features import ACTIVE_FIELDS, transform
from backend.app.services.ml.train_url_cnn import select_threshold
from backend.app.services.ml.url_cnn import (
    ALPHABET,
    DUAL_FEATURES,
    DUAL_FORMAT,
    HASH_MULTIPLIER,
    HASH_PRIME,
)

from .dual_data import SOURCE_SHA, digest, dump, load
from .dual_train import predict, restored, tensors

BUCKETS = 262144
MAX_N = 5
TARGET = 0.92


def ngrams(seq):
    # Right-aligned character windows make the valid starting character sufficient.
    mats = []
    for start in range(0, len(seq), 2048):
        x = seq[start : start + 2048]
        x = x[:, :, -int((x[:, 0] != 0).sum(1).max()) :].astype(np.int64)
        chars = x[:, 0]
        key = x[:, 1]
        row_ids = []
        cols = []
        for n in range(1, min(MAX_N, chars.shape[1]) + 1):
            key = key[:, : chars.shape[1] + 1 - n] * 64 + chars[:, n - 1 :]
            row, col = np.nonzero(chars[:, : key.shape[1]])
            row_ids.append(row)
            cols.append((key[row, col] * 8 + n) * HASH_MULTIPLIER % HASH_PRIME % BUCKETS)
        rows = np.concatenate(row_ids)
        values = 1.0 / np.sqrt(np.bincount(rows)[rows])
        mats.append(
            sparse.csr_matrix((values, (rows, np.concatenate(cols))), shape=(len(x), BUCKETS))
        )
    return sparse.vstack(mats, format="csr")


def evaluate(y, p, t):
    result = metrics(y, p, t)
    cm = result["confusion_matrix"]
    result["accuracy_interval_95"] = wilson(cm["tn"] + cm["tp"], len(y))
    result["target_met"] = min(result["accuracy"], result["recall"]) >= TARGET
    result["numerical_safety_gate"] = release_gate(result)
    return result


def points(y, scores):
    """Every distinct validation threshold, counting ties as one decision."""
    order = np.argsort(-scores)
    s = scores[order]
    ends = np.r_[np.flatnonzero(s[1:] != s[:-1]), len(s) - 1]
    true = np.cumsum(y[order], dtype=np.int64)[ends]
    positives = int(y.sum())
    fp = ends + 1 - true
    acc = (len(y) - positives - fp + true) / len(y)
    recall = true / positives
    valid = np.flatnonzero(recall >= TARGET)
    return {
        "joint": float(s[ends[np.argmax(np.minimum(acc, recall))]]),
        "recall_target": float(s[ends[valid[np.argmax(acc[valid])]]]),
        "max_accuracy": float(s[ends[np.argmax(acc)]]),
        "safety": select_threshold(y, scores),
    }


def calibrated(cal, val, y_cal, y_val):
    platt = LogisticRegression(C=1e6, max_iter=1000).fit(cal, y_cal)
    scores = platt.predict_proba(val)[:, 1]
    cuts = points(y_val, scores)
    operating = {k: evaluate(y_val, scores, t) for k, t in cuts.items()}
    # Prefer the existing strict threshold when it also clears both requested metrics.
    choice = (
        "safety"
        if operating["safety"]["target_met"] and operating["safety"]["numerical_safety_gate"]
        else "joint"
    )
    return {
        "coefficients": platt.coef_[0].tolist(),
        "intercept": float(platt.intercept_[0]),
        "choice": choice,
        "operating_points": operating,
    }


def parameters(info):
    m = info["operating_points"][info["choice"]]
    return {
        "calibration_slope": info["coefficients"][0],
        "calibration_intercept": info["intercept"],
        "threshold": m["threshold"],
    }


def pack(array):
    return base64.b64encode(np.asarray(array, dtype="<f4").tobytes()).decode("ascii")


def select(data, run):
    torch.set_num_threads(4)
    model = restored(run)
    train = load(data, "train")
    calibration = load(data, "calibration")
    validation = load(data, "validation")
    y = validation["labels"]
    cal = predict(model, tensors(calibration)).numpy().astype(float)
    val = predict(model, tensors(validation)).numpy().astype(float)
    print(
        "Fitting independent page baseline and an optional lexical path on training groups",
        flush=True,
    )
    page_lr = LogisticRegression(C=1, max_iter=500).fit(
        transform(train["pages"][:, 2:12]), train["labels"]
    )
    page_validation = page_lr.predict_proba(transform(validation["pages"][:, 2:12]))[:, 1]
    # Additional linear character n-gram signal for the hostname-only head.
    word = LogisticRegression(C=8, max_iter=400, tol=1e-6, fit_intercept=False).fit(
        ngrams(train["seq"]), train["labels"]
    )
    extra_cal = word.decision_function(ngrams(calibration["seq"]))
    extra_val = word.decision_function(ngrams(validation["seq"]))
    scores = {}
    for name, ca, va in [
        ("host", cal[:, 0:1], val[:, 0:1]),
        ("wide", np.column_stack((cal[:, 0], extra_cal)), np.column_stack((val[:, 0], extra_val))),
        ("page", cal[:, 1:2], val[:, 1:2]),
    ]:
        info = calibrated(ca, va, calibration["labels"], y)
        scores[name] = info
        for cut, r in info["operating_points"].items():
            print(
                name,
                cut,
                *(
                    round(r[k], 5)
                    for k in [
                        "accuracy",
                        "recall",
                        "precision",
                        "false_positive_rate",
                        "brier_score",
                    ]
                ),
                flush=True,
            )

    def quality(head):
        m = scores[head]["operating_points"]["joint"]
        return min(m["accuracy"], m["recall"])

    host_key = (
        "wide"
        if quality("wide") > quality("host") and min(scores["wide"]["coefficients"]) > 0
        else "host"
    )
    host = scores[host_key]
    weights = {k: pack(v.detach().numpy()) for k, v in model.state_dict().items()}
    artifact = {
        "format": DUAL_FORMAT,
        "feature_version": DUAL_FEATURES,
        "alphabet": ALPHABET,
        "model_version": "phiusiil-dual-1-" + host_key,
        "release_gate": "research",
        "max_length": 253,
        "page_fields": list(ACTIVE_FIELDS),
        "tldextract_version": version("tldextract"),
        "weights": weights,
        **parameters(host),
        "page_calibration": parameters(scores["page"]),
        "dataset_manifest": {
            "source": "Prasad and Chandra, UCI PhiUSIIL, 2024, doi:10.24432/C5Z90W",
            "license": "CC BY 4.0",
            "sha256": SOURCE_SHA,
            "label_mapping": {"phishing": "0", "legitimate": "1"},
            "normalized_positive": "phishing",
        },
    }
    if host_key == "wide":
        # Fold the calibration coefficient into the table. The slope applies to the full logit.
        artifact["wide"] = pack(word.coef_[0] * host["coefficients"][1] / host["coefficients"][0])
    dump(run / "url_cnn.json", artifact)
    out = {
        "checkpoint_sha256": digest(run / "best.npz"),
        "artifact_sha256": digest(run / "url_cnn.json"),
        "manifest_sha256": digest(data / "manifest.json"),
        "host_variant": host_key,
        "page_lr": {
            "coefficients": page_lr.coef_[0].tolist(),
            "intercept": float(page_lr.intercept_[0]),
            "validation": evaluate(y, page_validation, 0.5),
        },
        "validation": scores,
    }
    dump(run / "selection.json", out)
    print("Selected", host_key, out["artifact_sha256"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("data", type=Path)
    cli.add_argument("run", type=Path)
    args = cli.parse_args()
    select(args.data, args.run)
