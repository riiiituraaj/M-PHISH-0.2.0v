"""Reproduce the held-out CPU check using the training manifest. No URL requests."""

import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path

import numpy as np
import psutil
from sklearn.metrics import confusion_matrix, precision_recall_curve

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.analysis import build_report, quick_check
from backend.app.services.ml.offline import canonical_hash
from backend.app.services.ml.train_url_cnn import load_csv
from backend.app.services.ml.url_cnn import get_url_cnn
from backend.app.services.observations import registrable_domain

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("run", type=Path)
parser.add_argument("csv", type=Path)
parser.add_argument("--sha256", required=True)
args = parser.parse_args()
if os.getenv("APP_ENV", "development") not in ("development", "research"):
    raise SystemExit("Use an isolated research process")
snapshot = json.loads((args.run / "results.json").read_text())
if (
    snapshot["model_sha256"] != args.sha256
    or hashlib.sha256(args.csv.read_bytes()).hexdigest() != snapshot["provenance"]["sha256"]
):
    raise SystemExit("Run manifest mismatch")
os.environ.update(
    ML_CNN_ARTIFACT_PATH=str(args.run / "url_cnn.json"),
    ML_CNN_ARTIFACT_SHA256=args.sha256,
    ML_CNN_ALLOW_UNGATED="true",
)
process = psutil.Process()
before = process.memory_info().rss
t = time.perf_counter()
model = get_url_cnn()
load_ms = (time.perf_counter() - t) * 1000
after = process.memory_info().rss
if model.artifact is None or not model.ungated:
    raise SystemExit("Expected an experimental model")
report = build_report("https://example.com/private?redacted=discard-me", remote=False)
assert "discard-me" not in str(report)
assert report["risk_score"] == 0 and report["aegis"]["assessments"][0]["outcome"] == "insufficient"
trace = next(x for x in report["analyzers"] if x["analyzer"] == "url_cnn")
assert trace["status"] == "research" and trace["artifact_sha256"] == args.sha256
cfg = snapshot["training_config"]
hosts, y = load_csv(
    args.csv, cfg["url_column"], cfg["label_column"], cfg["legit_label"], cfg["phishing_label"]
)
members = json.loads((args.run / "splits.json").read_text())
which = {h: s for s, items in members.items() for h in items}
assert len(which) == sum(map(len, members.values())) == snapshot["provenance"]["rows_used"]
domain_split = {}
test = []
for i, host in enumerate(hosts):
    split = which.get(canonical_hash(host))
    if not split:
        continue
    assert domain_split.setdefault(registrable_domain(host), split) == split
    if split == "test":
        test.append(i)
assert len(test) == len(members["test"])
latencies = []
scores = []
start = time.process_time()
for i in test:
    begin = time.perf_counter()
    score = model.predict_hostname(hosts[i]).calibrated_probability
    latencies.append((time.perf_counter() - begin) * 1000)
    scores.append(score)
cpu = time.process_time() - start
ok = [i for i, x in enumerate(scores) if x is not None]
observed = y[[test[i] for i in ok]]
values = np.array([scores[i] for i in ok])
prediction = values >= float(model.artifact["threshold"])
tn, fp, fn, tp = map(int, confusion_matrix(observed, prediction, labels=[0, 1]).ravel())
p, r, _ = precision_recall_curve(observed, values)
# Reconstruct only the hostname scope. HTTP scheme, path and private data are absent.
rules = np.asarray([quick_check("https://" + hosts[test[i]] + "/")["deep_required"] for i in ok])


def count_flags(values):
    negative, extra, missed, positive = map(
        int, confusion_matrix(observed, values, labels=[0, 1]).ravel()
    )
    return {
        "legitimate_unflagged": negative,
        "legitimate_flagged": extra,
        "phishing_unflagged": missed,
        "phishing_flagged": positive,
        "fraction_phishing_flagged": positive / (positive + missed),
        "fraction_legitimate_flagged": extra / (extra + negative),
    }


results = {
    "offline_comparison": {
        "scope": "Same accepted test hosts. HTTPS origins only. A rule flag requests further review. Unflagged is inconclusive. Union is hypothetical, never applied to users.",
        "quick_review": count_flags(rules),
        "cnn_threshold": count_flags(prediction),
        "hypothetical_either": count_flags(prediction | rules),
    },
    "scope": "CPU, one experimental v3 model. Retrospective held-out test. No live requests or threshold tuning.",
    "checksum": args.sha256,
    "train_test_domain_overlap": 0,
    "memberships": len(which),
    "registered_domain_groups": len(domain_split),
    "accepted": len(ok),
    "abstentions": len(test) - len(ok),
    "accepted_fraction": len(ok) / len(test),
    "accepted_confusion": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
    "precision_recall_samples": [
        {"precision": float(p[i]), "recall": float(r[i])}
        for i in np.linspace(0, len(p) - 1, 80, dtype=int)
    ],
    "load_with_warmup_ms": round(load_ms, 3),
    "process_rss_before_bytes": before,
    "process_rss_after_bytes": after,
    "cpu_seconds_inference_loop": round(cpu, 4),
    "latency_ms": {
        "median": statistics.median(latencies),
        "p95": float(np.percentile(latencies, 95)),
    },
    "controlled_investigation": {
        "origin": report["url"],
        "trace": trace,
        "decision": report["classification"],
        "prediction": report["url_cnn_prediction"]["calibrated_probability"],
    },
}
out = root / "artifacts/aegis"
out.mkdir(exist_ok=True, parents=True)
(out / "evaluation.json").write_text(json.dumps(results, indent=2), encoding="utf8", newline="\n")
(out / "results.json").write_text(json.dumps(snapshot, indent=2), encoding="utf8", newline="\n")
print({k: v for k, v in results.items() if k != "precision_recall_samples"})
