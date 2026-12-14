# Dataset and evaluation procedure

No external dataset was downloaded or labelled during this upgrade. A user's dataset/license/ownership must be established before ingestion. Absence from a phishing feed is not a benign label.

Supply a local UTF-8 JSONL file with `target_url`, explicit binary `label`, timezone-aware ISO 8601 `observed_at`, `url_features`, `domain_analysis`, `page_analysis`, `context`, and optional `campaign_id`. Records must be actual consented observations, use the same origin-only input preprocessing and `extract_features_vector` schema as production, and exclude credential values/tokens/private URLs.

The separate manifest requires `dataset_version`, `source`, `license`, `usage_permission`, `collected_at`, `label_methodology`, immutable file `sha256`, and `kind` (`real_labelled` for eligible real observations; synthetic runs cannot pass deployment gates). Record collection, label adjudication, uncertainty, grouping and population limitations before evaluation. Review source terms; a manifest is not legal approval.

```powershell
.venv/Scripts/python -m pip install -r backend/requirements-evaluation.lock
.venv/Scripts/python -m backend.app.services.ml.offline --dataset <private-observations.jsonl> --manifest <provenance.json> --output <new-empty-run-directory> --split-strategy temporal_grouped
```

The default temporal strategy uses timestamp-only quantiles for train, calibration, validation and test boundaries. Registrable domains and shared campaign IDs are joined into indivisible groups. Any group whose observations cross a boundary is excluded and counted; it is never split across partitions. Exact duplicate removal is scoped to the same origin, timestamp, campaign ID and feature observation; paths and queries are ignored, and conflicting labels for the same observation fail closed. `split_metadata.json` records cutoffs, per-split time ranges and class counts, excluded groups/records, and ingestion duplicate counts. Targets and splits are written before test evaluation. Only a passing temporal split on a real labelled dataset with no training shortcut can qualify the model artifact; `random_grouped` is retained for exploratory comparisons and cannot pass the deployment gate. Outputs include `release_targets.json`, `splits.json`, `split_metadata.json`, `model.json`, `results.json` and checksums. Keep datasets and reports outside source control. Review shortcut findings, exclusions, failure examples, supports and confidence intervals before considering deployment. Configure research reads with `ML_RESEARCH_RESULTS`; do not expose private input records through the research artifact.

The temporal splitter does not create or validate labels, identify campaigns automatically, remove near-duplicate templates, or prove that timestamps are accurate. Supply a fresh, licensed, adjudicated dataset and freeze the evaluation protocol before inspecting test outcomes. Source-specific and language/device subgroups, warning-policy performance including deterministic rules, coverage/abstention population estimates, and independent replication remain required. These are launch blockers for real-world detection claims, not zero-error results.

## 0.3.0 evaluation boundary

The new form-binding and browser cases are software regression fixtures, excluded from the labelled corpus. Before evaluating action-level decisions, establish licensed per-action labels and observation times. Reserve a later campaign-disjoint window, group template variants and report the number of ineligible and unobserved actions by cohort. The temporal split utility applies only to supplied groups; it does not supply these missing labels or validate campaign membership.
