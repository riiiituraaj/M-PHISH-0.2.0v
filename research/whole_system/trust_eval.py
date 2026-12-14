"""Offline regression measurements only. No collector, DNS, target visits or telemetry."""

import argparse
import hashlib
import json
import math
import os
import time
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import numpy as np

from backend.app.analysis import build_report, quick_check
from backend.app.services.ml.url_cnn import ALPHABET, UrlCnnModel
from backend.app.services.trust.fusion import VERSION, Finding, combine
from backend.app.services.webpage.analyzer import parse_html


def ratio(a, b):
    return round(a / b, 5) if b else None


def interval(n, d):
    if not d:
        return None
    p = n / d
    z = 1.96
    scale = 1 + z * z / d
    width = z * math.sqrt(p * (1 - p) / d + z * z / (4 * d * d))
    return [round((p + z * z / (2 * d) + s * width) / scale, 5) for s in (-1, 1)]


def metrics(truth, decisions):
    paired = [(bool(a), bool(b)) for a, b in zip(truth, decisions, strict=True) if b is not None]
    tp, fp, tn, fn = [paired.count(x) for x in ((1, 1), (0, 1), (0, 0), (1, 0))]
    return {
        "n": len(truth),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "coverage": ratio(len(paired), len(truth)),
        "abstention": ratio(len(truth) - len(paired), len(truth)),
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "fpr": ratio(fp, fp + tn),
        "fnr": ratio(fn, tp + fn),
        "wilson95": {
            "precision": interval(tp, tp + fp),
            "recall": interval(tp, tp + fn),
            "fpr": interval(fp, tn + fp),
        },
    }


def ece(pairs):
    bins = defaultdict(list)
    for y, p in pairs:
        if p is not None:
            bins[min(9, int(p * 10))].append(y - p)
    n = sum(map(len, bins.values()))
    return ratio(sum(abs(sum(v)) for v in bins.values()), n)


def controlled():
    # Label means a reviewer should pause, including non-phishing transport dangers.
    cases = [
        (0, "<p>Library catalogue</p>"),
        (0, "<p>Urgent verification training</p>"),
        (0, "<title>Google Drive tutorial</title><p>Documentation</p>"),
        (0, "<form><input type=password></form>"),
        (0, '<form action="https://accounts.google.com/"><input type=password></form>'),
        (0, '<form action="https://checkout.stripe.com/"><input autocomplete=cc-number></form>'),
        (0, '<a href="/package.exe">Intended software installer</a>'),
        (0, "<p>Act now to submit your application</p>"),
        (1, '<form action="http://other.example/"><input autocomplete=one-time-code></form>'),
        (1, '<form action="https://other.example/"><input type=password></form>'),
        (1, "<title>Microsoft account login</title><form><input type=password></form>"),
        (1, '<form action="https://other.example/"><input autocomplete=cc-number></form>'),
        (1, "<p>Pay now. You have won. Act now!</p>"),
        (1, "<p>Act now. Share your password</p><iframe hidden></iframe>"),
        (1, '<a href="/receipt.pdf.exe" type="application/pdf">Receipt</a>'),
        (1, "<meta http-equiv=refresh><p>Account suspended. Send your OTP</p>"),
    ]
    out = defaultdict(list)
    elapsed = []
    truth = []
    for i, (label, html) in enumerate(cases):
        origin = f"https://case-{i}.example/"
        page = parse_html(origin, html, "fixture")
        page.update(
            final_url=origin,
            redirect_chain=[],
            domain_analysis={
                "availability": "available",
                "a_records": ["192.0.2.1"],
                "tls": {"available": True},
            },
        )
        with (
            patch("backend.app.analysis.analyze_sync", return_value=page),
            patch("backend.app.analysis.rdap.lookup", return_value={"availability": "unavailable"}),
        ):
            start = time.perf_counter()
            r = build_report(origin)
            elapsed.append(1000 * (time.perf_counter() - start))
        t = r["trust"]
        truth.append(label)
        records = [Finding.model_validate(x) for x in t["findings"]]
        out["legacy_high"].append(r["classification"] in {"HIGH", "CRITICAL"})
        out["trust"].append(t["score"] < 50 if t["score"] is not None else None)
        out["trust_or_critical_action"].append(bool(t["critical_actions"]) or out["trust"][-1])
        for key, m in t["modalities"].items():
            out["concern_" + key].append(
                any(x.proposed_points < 0 for x in records if x.modality == key)
                if m["state"] == "available"
                else None
            )
            # Evidence-only ablation retains the original collection coverage.
            score, _ = combine([x for x in records if x.modality != key], True)
            out["without_" + key].append(score < 50)
    return {
        "metrics": {k: metrics(truth, v) for k, v in out.items()},
        "missed_case_indices": [i for i, y in enumerate(truth) if y and not out["trust"][i]],
        "false_alarm_indices": [i for i, y in enumerate(truth) if not y and out["trust"][i]],
        "worker_ms_p50_p95": np.round(np.percentile(elapsed, [50, 95]), 3).tolist(),
    }


def held_out(directory, n):
    root = Path("artifacts/cnn")
    manifest = json.loads((root / "model-manifest-v1.json").read_text())
    path = root / manifest["artifact"]
    legacy=json.loads(Path("docs/model-manifest-v1.json").read_text())
    assert legacy["format"]!=manifest["format"]
    assert legacy["production_eligible"] is False and manifest["production_eligible"] is False
    assert (
        hashlib.sha256(path.read_bytes()).hexdigest()
        == manifest["sha256"]
        == (root / "url_cnn.sha256").read_text().split()[0]
    )
    model = UrlCnnModel(str(path), manifest["sha256"], allow_ungated=True)
    assert model.ungated and model.artifact["model_version"] == manifest["model_version"]
    file = directory / "test.npz"
    assert (
        hashlib.sha256(file.read_bytes()).hexdigest()
        == json.loads((root / "manifest.json").read_text())["file_sha256"]["test"]
    )
    with np.load(file, allow_pickle=False) as data:
        rows, pages, y, previous = [data[k] for k in ("seq", "pages", "labels", "previous")]
    ids = np.random.default_rng(42).choice(np.flatnonzero(previous == 0), n, replace=False)
    truth = []
    pred = defaultdict(list)
    prob = defaultdict(list)
    timing = []
    for i in ids:
        chars = rows[i, 0]
        truth.append(int(y[i]))
        host = "".join(ALPHABET[int(j) - 2] for j in chars if j >= 2)
        try:
            if 1 in chars:
                raise ValueError("unknown symbol")
            start = time.perf_counter()
            r = quick_check("https://" + host + "/")
            timing.append(1000 * (time.perf_counter() - start))
        except ValueError:
            for k in ("url_concern", "trust_quick", "research_host", "research_page"):
                pred[k].append(None)
            continue
        pred["url_concern"].append(any(f["direction"] == "risk" for f in r["trust"]["findings"]))
        pred["trust_quick"].append(
            None if r["trust"]["score"] is None else r["trust"]["score"] < 50
        )
        for key, counts in (
            ("research_host", None),
            ("research_page", tuple(int(x) for x in pages[i, 2:12])),
        ):
            p = model.predict_hostname(host, page_counts=counts)
            pred[key].append(p.is_phishing)
            prob[key].append((int(y[i]), p.calibrated_probability))
    return {
        "model": manifest["model_version"],
        "sha256": manifest["sha256"],
        "metrics": {k: metrics(truth, v) for k, v in pred.items()},
        "ece10": {k: ece(v) for k, v in prob.items()},
        "quick_ms_p50_p95": np.round(np.percentile(timing, [50, 95]), 3).tolist(),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--prepared", type=Path)
    cli.add_argument("--samples", type=int, default=2000)
    args = cli.parse_args()
    for key in ("ML_CNN_ARTIFACT_PATH", "ML_ARTIFACT_PATH", "MPHISH_INTEL_FILE", "CRAWLER_URL"):
        os.environ.pop(key, None)
    results = {
        "policy": VERSION,
        "scope": "Synthetic policy probes, conditional metrics. No release validation.",
        "controlled": controlled(),
    }
    if args.prepared:
        results["phiusiil_test"] = held_out(args.prepared, args.samples)
    Path("docs/trust-evaluation.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf8"
    )
