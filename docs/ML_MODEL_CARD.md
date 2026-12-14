> The later [dual-head CNN evaluation](../artifacts/cnn/README.md) has its own [model manifest](../artifacts/cnn/model-manifest-v1.json) and is restricted to local research.
>
> This page describes the observation-based linear model. For the separate 0.4.0 hostname CNN, see [its manifest](model-manifest-v1.json) and [evaluation and exclusions](AEGIS_RELEASE.md).

# M-PHISH model card

Status: **no validated deployed model**. Runtime returns unavailable/null probability unless an operator configures `ML_ARTIFACT_PATH` plus matching `ML_ARTIFACT_SHA256`, and the JSON artifact passes its schema and release-gate checks. No pickle/joblib upload or deserialization endpoint exists.

`observations-v2` uses 31 URL/domain/page/behavior/context features plus explicit missingness indicators. Unknown domain age is NaN before train-fitted imputation; it is never 365 by assumption. Inference abstains for unsupported missingness patterns and values outside training ranges. Origin-only product scanning reduces URL coverage and must also be reflected in any supplied training records.

The deployment format is logistic regression coefficients with held-out sigmoid calibration; raw probability, calibrated probability, intercept and per-prediction raw-log-odds contributions are separate. Contributions are additive arithmetic explanations, not causality. Random forest and XGBoost remain offline comparison baselines. A deployed model's validation-selected threshold controls model warnings; policy rules can warn independently.

Training lives in `backend/app/services/ml/offline.py`; HTTP research reads stored `evaluation-v2` JSON only. No startup, scan or GET trains a model. The default split is chronological and groups registrable domains with supplied campaign IDs. All observations in a group stay in one partition; groups spanning a cutoff are excluded and counted. Timestamps must include timezone offsets. Random grouped splits remain available for exploration but cannot qualify an artifact for deployment. Ablations share the same records and splits, with modality coverage disclosed. Exact observation duplicates are removed. The splitter does not verify timestamp accuracy, campaign labels or near-template duplicates; those remain limitations.

Initial gates are fixed before final-test access: 95% precision, 90% recall and at most 1% legitimate false-positive rate. The implementation uses the corresponding 95% interval lower/lower/upper bounds, so small samples cannot silently pass. Threshold selection uses validation only. Reports include confusion matrix, Brier, PR/ROC-AUC, reliability bins, support, Wilson intervals, error record IDs, model/split checksums and dependency/hardware metadata. Final-test outcomes are not used to tune a threshold.

No real precision, recall, accuracy, false-positive rate or latency claim is made. Synthetic generators are labelled controlled fixtures; single-feature threshold audits catch the original dot-count separability. Remaining evaluation work includes licensed independently labelled records, temporal and subgroup evaluation, legitimate SSO/payment false warnings, end-to-end policy evaluation, cold/steady-state inference and uncertainty-supported operating points. The JSON metadata's `release_gate` is not a substitute for operator review of provenance and reproduced results.

Command and input provenance requirements are in `DATASETS.md`. A real-world benchmark cannot be completed with the sample HTML fixtures in this repository.

## 0.3.0 scope

The new action graph is a separate rule policy. It is excluded from observations-v2 inference features. No model was trained or selected for this build. Evaluate action cohorts and compare with the previous rule policy on identical held-out records before making an improvement claim.
