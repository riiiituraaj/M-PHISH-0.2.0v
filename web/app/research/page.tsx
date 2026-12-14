"use client";
import { useEffect, useMemo, useState } from "react";
import {
  getResearchExperiments,
  ResearchExperiment,
  ResearchSuite,
} from "../../lib/api";
import { ErrorNotice, RequireSession, useSession } from "../../components/auth";
const metrics: [keyof ResearchExperiment, string, boolean][] = [
  ["accuracy", "Accuracy", true],
  ["recall", "Recall", true],
  ["precision", "Precision", true],
  ["false_positive_rate", "False-positive rate", true],
  ["f1", "F1", false],
  ["brier_score", "Brier score", false],
];
export default function ResearchPage() {
  const { user } = useSession();
  const [suite, setSuite] = useState<ResearchSuite | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [criterion, setCriterion] = useState<
    "accuracy" | "precision" | "recall" | "brier_score"
  >("accuracy");
  useEffect(() => {
    if (user) getResearchExperiments().then(setSuite).catch(setError);
  }, [user]);
  const best = useMemo(() => {
    const rows =
      suite?.experiments.filter((row) => typeof row[criterion] === "number") ||
      [];
    if (!rows.length) return [];
    const value = (criterion === "brier_score" ? Math.min : Math.max)(
      ...rows.map((row) => row[criterion] as number),
    );
    return rows
      .filter((row) => Math.abs((row[criterion] as number) - value) < 1e-10)
      .map((row) => row.experiment_id);
  }, [suite, criterion]);
  const primary = suite?.experiments.find(
    (r) => r.experiment_id === "dual-1-page",
  );
  const upperFpr = primary?.fpr_interval_95?.[1];
  return (
    <RequireSession>
      <main className="research-page">
        <div className="section-head">
          <div>
            <div className="eyebrow">Stored offline evaluation</div>
            <h1>Research results</h1>
            <p className="subtle">
              These results describe offline tests. Reading them leaves the live
              decision rules unchanged.
            </p>
          </div>
        </div>
        <ErrorNotice error={error} />
        {!suite && !error && <p role="status">Loading stored results…</p>}
        {suite &&
          (!suite.experiments.length ? (
            <section className="surface setting-card">
              <h2>No stored evaluation is available</h2>
              <p>
                No accuracy, winner, or deployment-ready model is being claimed.
                The operator must provide a licensed labelled dataset,
                reproducible evaluation artifacts and a passing release gate.
              </p>
            </section>
          ) : (
            <section className="surface setting-card">
              <h2>Measured comparison</h2>
              {primary && (
                <p>
                  UCI PhiUSIIL ·{" "}
                  {suite.benchmark_dataset_samples?.toLocaleString("en-US")}{" "}
                  held-out hostnames · Research only
                </p>
              )}
              <label>
                Comparison criterion
                <select
                  value={criterion}
                  onChange={(e) =>
                    setCriterion(e.target.value as typeof criterion)
                  }
                >
                  <option value="brier_score">Lowest Brier score</option>
                  <option value="accuracy">Highest accuracy</option>
                  <option value="precision">Highest precision</option>
                  <option value="recall">Highest recall</option>
                </select>
              </label>
              <p>
                {best.length
                  ? "Best on this measure · " +
                    best
                      .map(
                        (id) =>
                          suite.experiments.find(
                            (row) => row.experiment_id === id,
                          )?.name || id,
                      )
                      .join(", ") +
                    (best.length > 1 ? " (tie)" : "")
                  : "Criterion unavailable."}{" "}
              </p>
              <div className="table-scroll">
                <table aria-label="Held-out measurements">
                  <thead>
                    <tr>
                      <th>Experiment</th>
                      {metrics.map(([, label]) => (
                        <th key={label}>{label}</th>
                      ))}
                      <th>Release gate</th>
                    </tr>
                  </thead>
                  <tbody>
                    {suite.experiments.map((row) => (
                      <tr key={row.experiment_id}>
                        <th scope="row">{row.name || row.experiment_id}</th>
                        {metrics.map(([key, label, pct]) => (
                          <td key={key} data-label={label}>
                            {typeof row[key] === "number"
                              ? pct
                                ? ((row[key] as number) * 100).toFixed(2) + "%"
                                : (row[key] as number).toFixed(4)
                              : "Unavailable"}
                          </td>
                        ))}
                        <td data-label="Release gate">
                          {row.release_gate || "Unavailable"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {typeof upperFpr === "number" && upperFpr > 0.01 && (
                <p>
                  For the page-assisted CNN, the upper 95% confidence bound on
                  false positives is {(upperFpr * 100).toFixed(2)}%. That
                  exceeds the 1% release limit.
                </p>
              )}
              {suite.experiments.map((row) => (
                <details key={row.experiment_id}>
                  <summary>
                    {row.name || row.experiment_id} · sample sizes and
                    uncertainty
                  </summary>
                  <pre>
                    {JSON.stringify(
                      {
                        roc_auc: row.roc_auc,
                        pr_auc: row.pr_auc,
                        inference_latency_ms: row.inference_latency_ms,
                        feature_groups: row.feature_groups,
                        split_support: row.split_support,
                        support: row.support,
                        unscored: row.unscored,
                        threshold: row.threshold,
                        confusion_matrix: row.confusion_matrix,
                        precision_interval_95: row.precision_interval_95,
                        recall_interval_95: row.recall_interval_95,
                        fpr_interval_95: row.fpr_interval_95,
                        confidence_intervals: row.confidence_intervals,
                      },
                      null,
                      2,
                    )}
                  </pre>
                </details>
              ))}
            </section>
          ))}
        <section className="surface setting-card">
          <h2>Requirements for release</h2>
          <p>
            At least 95% precision, 90% recall, and no more than 1%
            legitimate-page false positives on a scoped, independently labelled
            evaluation set. These targets apply to the 95% confidence bounds.
          </p>
          <p>
            A deployment decision also requires independent testing on live
            inputs and a review of how the data was collected.
          </p>
        </section>
        {suite?.limitations && (
          <section className="surface setting-card">
            <h2>Evaluation limitations</h2>
            <ul>
              {suite.limitations.map((text, i) => (
                <li key={i}>{text}</li>
              ))}
            </ul>
            <p>
              Evaluation samples ·{" "}
              {suite.benchmark_dataset_samples ?? "Unavailable"} · Evaluated ·{" "}
              {suite.evaluated_at
                ? new Date(suite.evaluated_at).toLocaleString()
                : "Unavailable"}
            </p>
          </section>
        )}
      </main>
    </RequireSession>
  );
}
