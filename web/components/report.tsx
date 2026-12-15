"use client";
import { useEffect, useState } from "react";
import {TrustPanel} from "./trust";
import { Atlas } from "./atlas";
import { Evidence, percent, Report } from "../lib/api";
import { receipt } from "../lib/receipt";
import { RiskBadge } from "./risk";
export const formatDate = (value?: string) =>
  value && Number.isFinite(Date.parse(value))
    ? new Date(value).toLocaleString()
    : "Unavailable";
function probabilityLabel(value: unknown): string {
  if (typeof value === "number" && value >= 0 && value <= 1) {
    if (value > 0.999) return ">99.9%";
    if (value < 0.001) return "<0.1%";
  }
  return percent(value);
}

function scalar(value: unknown): string {
  if (value === null || value === undefined) return "Unavailable";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
function pageCollectionReason(report: Report): string | undefined {
  if (report.coverage?.page === "available") return undefined;
  const acquisition = report.page_analysis?.acquisition;
  if (acquisition && typeof acquisition === "object") {
    const outcome = acquisition as Record<string, unknown>;
    const message = typeof outcome.message === "string" ? outcome.message : "";
    const detail = typeof outcome.detail === "string" ? ` (${outcome.detail})` : "";
    if (message) return message + detail;
  }
  const reason = report.page_analysis?.reason;
  if (typeof reason !== "string") return undefined;
  const explanations: Record<string, string> = {
    disabled_provider: "The page collector is not configured for this service.",
    collector_unavailable: "The configured page collector could not be reached.",
    collector_timeout_or_failure:
      "The page collector timed out or could not complete this inspection.",
    offline_mode: "Page acquisition is disabled in offline mode.",
    dns_resolver_unavailable:
      "The collector's DNS resolver is temporarily unavailable; the hostname was not determined to be nonexistent.",
    dns_negative: "The configured resolver returned a name-not-found response.",
    network_access_restricted:
      "The live collection network policy denied this request.",
    tls_failure: "A secure connection could not be validated.",
    http_acquisition_failure:
      "The target returned an HTTP response that could not be acquired.",
    parsing_failure: "The acquired response could not be safely parsed.",
    collector_capacity: "The page collector is busy; try again shortly.",
    collector_output_limit: "The collector response exceeded its output limit.",
    response_size_limit: "The page response exceeded the inspection size limit.",
    redirect_limit: "The page redirected too many times to inspect safely.",
    TimeoutError: "The website did not respond within the inspection time limit.",
    gaierror:
      "The collector's DNS resolver did not complete the lookup; the hostname was not determined to be nonexistent.",
    OSError: "A DNS, network, or TLS error prevented page collection.",
    ValueError: "The response was outside the collector's supported HTML limits.",
    TargetRejected: "The destination did not meet the public-network safety policy.",
  };
  return explanations[reason] || "Page collection was unavailable for this check.";
}

export function investigationStatus(report: Report): string {
  if (report.status !== "COMPLETED") return report.status || "Waiting for a result";
  if (report.trust?.state === "insufficient") {
    return "Investigation processed — insufficient evidence";
  }
  if (report.trust?.state === "assessed" && report.coverage?.page === "available") {
    return "Assessment complete";
  }
  return "Investigation processed — review evidence coverage";
}
function ObservationPanel({
  title,
  value,
}: {
  title: string;
  value?: Record<string, unknown>;
}) {
  const availability =
    value?.availability ||
    (value ? "Reported; review scope below" : "Unavailable");
  return (
    <section className="surface setting-card">
      <h2>{title}</h2>
      <p className="subtle">Availability: {scalar(availability)}</p>
      {value ? (
        <dl className="facts">
          {Object.entries(value)
            .filter(
              ([key]) =>
                ![
                  "html",
                  "raw_html",
                  "screenshot",
                  "screenshot_base64",
                ].includes(key),
            )
            .map(([key, item]) => (
              <div key={key}>
                <dt>{key.replaceAll("_", " ")}</dt>
                <dd>{scalar(item)}</dd>
              </div>
            ))}
        </dl>
      ) : (
        <p>
          This observation was not returned. Its absence does not imply safety.
        </p>
      )}
    </section>
  );
}
export function EvidenceList({ items = [] }: { items: Evidence[] }) {
  return (
    <div className="evidence-list">
      {items.length ? (
        items.map((item) => (
          <details className="surface evidence-detail-card" key={item.id}>
            <summary>
              <strong>{item.title}</strong>{" "}
              <RiskBadge classification={item.severity} />
            </summary>
            <p>{item.description}</p>
            <dl className="facts">
              <div>
                <dt>Evidence ID</dt>
                <dd>{item.id}</dd>
              </div>
              <div>
                <dt>Source / availability</dt>
                <dd>
                  {item.source || "Unspecified"} /{" "}
                  {item.availability || "Unspecified"}
                </dd>
              </div>
              <div>
                <dt>Observed</dt>
                <dd>{formatDate(item.observed_at || item.created_at)}</dd>
              </div>
              <div>
                <dt>Rule indicator weight</dt>
                <dd>{item.weight ?? "Unavailable"} (not a probability)</dd>
              </div>
              <div>
                <dt>Reliability indicator</dt>
                <dd>
                  {percent(item.confidence)} (not calibrated event likelihood)
                </dd>
              </div>
              <div>
                <dt>Rule version</dt>
                <dd>{item.rule_version || "Unavailable"}</dd>
              </div>
            </dl>
          </details>
        ))
      ) : (
        <p className="empty-state">
          No evidence items were returned. Check collection coverage before
          interpreting this result.
        </p>
      )}
    </div>
  );
}
export function Timeline({ events = [] }: { events: Report["events"] }) {
  return (
    <ol className="timeline">
      {events.length ? (
        events.map((event, i) => (
          <li className="timeline-event" key={i}>
            <div>
              <strong>{event.event_type}</strong>
              <p>{event.message}</p>
              <time>{formatDate(event.timestamp)}</time>
            </div>
          </li>
        ))
      ) : (
        <li>No events recorded.</li>
      )}
    </ol>
  );
}
function SaveReceipt({ report }: { report: Report }) {
  const [notice, setNotice] = useState("");
  const [index, setIndex] = useState(0);
  async function save() {
    try {
      const text = await receipt(report, index);
      const url = URL.createObjectURL(
        new Blob([text], { type: "application/json" }),
      );
      const a = document.createElement("a");
      a.href = url;
      a.download = "assessment-receipt.json";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice(
        "Download requested. Delete the file from your device when you no longer need it.",
      );
    } catch {
      setNotice("Receipt unavailable. Run a fresh check and try again.");
    }
  }
  return (
    <details>
      <summary>Save an assessment receipt</summary>
      <p>
        This optional file contains the recipient origin, action, time, outcome
        and evidence references. Its unsigned checksum can detect edits. Anyone
        can replace the checksum. Account deletion cannot erase a downloaded
        copy.
      </p>
      <label>
        Action
        <select
          value={index}
          onChange={(e) => setIndex(Number(e.target.value))}
        >
          {report.aegis?.assessments.map((a, i) => (
            <option key={i} value={i}>
              {a.action.replaceAll("_", " ")} ·{" "}
              {a.destination || "Unknown destination"}
            </option>
          ))}
        </select>
      </label>
      <button className="secondary-action" onClick={save}>
        Download receipt
      </button>
      <p role="status">{notice}</p>
    </details>
  );
}
export function ReportWorkspace({
  report,
  level = "standard",
}: {
  report: Report;
  level?: string;
}) {
  const [technical, setTechnical] = useState(level === "technical");
  useEffect(() => setTechnical(level === "technical"), [level]);
  const [clock, setClock] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setClock(Date.now()), 30000);
    return () => clearInterval(timer);
  }, []);
  const state =
    report.digital_trust_profile?.trust_state ||
    report.classification ||
    "UNKNOWN";
  const expired = report.expires_at
    ? Date.parse(report.expires_at) <= clock
    : false;
  const ml = report.ml_prediction;
  const cnn = report.url_cnn_prediction;
  const pageBased = cnn?.model_name === "dual-page-cnn";
  const inference = report.analyzers?.find((r) => r.analyzer === "url_cnn");
  const restricted = inference?.status === "research";
  const collectionReason = pageCollectionReason(report);
  return (
    <div className="report-workspace-root">
      {report.demo && (
        <div className="notice" role="status">
          <strong>Sample report.</strong> This example stays out of your history
          and does not measure detection accuracy.
        </div>
      )}
      <TrustPanel data={report}/>
      {expired && (
        <div className="notice" role="status">
          This assessment has expired. Run a new investigation before relying on
          it.
        </div>
      )}
      <section
        className={
          "summary-panel " +
          (["STOP", "HIGH_RISK", "HIGH", "CRITICAL"].includes(state)
            ? "warning"
            : "")
        }
      >
        <div className="eyebrow">{report.hostname || report.url}</div>
        <h1>
          {expired
            ? "Check this website again"
            : report.summary || "Assessment unavailable"}
        </h1>
        {!expired && (
          <>
            {report.evidence?.length ? (
              <ul>
                {report.evidence
                  .slice()
                  .sort((a, b) => (b.weight || 0) - (a.weight || 0))
                  .slice(0, 3)
                  .map((e) => (
                    <li key={e.id}>{e.description}</li>
                  ))}
              </ul>
            ) : (
              <p>{report.digital_trust_profile?.state_reason}</p>
            )}
            <h2>What to do next</h2>
            <p>
              {report.recommendation ||
                "Verify the recipient before sharing your details."}
            </p>
            <h2>What we couldn’t check</h2>
            <p>
              {report.coverage?.page !== "available"
                ? "We couldn’t inspect the whole public page. "
                : "This check covered public page content only. "}
              {report.coverage?.domain !== "available"
                ? "Some connection details were unavailable. "
                : ""}
              {report.analyzers?.some(
                (r) =>
                  ["url_cnn", "multimodal"].includes(r.analyzer) &&
                  ["unavailable", "failed"].includes(r.status),
              ) && "An automated prediction was unavailable. "}
              {collectionReason && collectionReason + " "}
              Private paths, signed-in pages and site ownership remain
              unverified.
            </p>
          </>
        )}
      </section>
      {!expired && restricted && cnn?.availability === "available" && (
        <section className="notice" aria-label="Research-only CNN result">
          <h2>Research-only CNN output · excluded from this assessment</h2>
          <p>
            The experimental model returned a{" "}
            {cnn.is_phishing === true
              ? "positive"
              : cnn.is_phishing === false
                ? "negative"
                : "unavailable"}{" "}
            phishing-pattern class for{" "}
            {pageBased ? "hostname and page structure" : "hostname only"}.
            Calibrated output:{" "}
            {probabilityLabel(cnn.calibrated_probability)}; research threshold:{" "}
            {probabilityLabel(cnn.threshold)}. Live accuracy is unverified.
            This result does not change the risk score, findings or guidance.
          </p>
          <a href="/research">Review offline research results and limitations</a>
        </section>
      )}
      {!expired &&
        report.aegis?.assessments.slice(1).map((a, i) => (
          <section className="action-entry" key={i}>
            <h2>
              {(
                {
                  sign_in: "Signing in",
                  personal_details: "Sharing personal details",
                  payment: "Making a payment",
                  download: "Downloading software",
                  provide_otp: "Sharing a one-time code",
                } as Record<string, string>
              )[a.action] || "Sending a form"}{" "}
              ·{" "}
              {a.outcome === "insufficient"
                ? "Not enough information"
                : a.outcome.replaceAll("_", " ")}
            </h2>
            {!!a.destination && <strong>{a.destination}</strong>}
            <p>{a.explanation}</p>
            {a.guidance}
          </section>
        ))}
      <button
        className="secondary-action"
        aria-expanded={technical}
        aria-controls="technical-details"
        onClick={() => setTechnical(!technical)}
      >
        {technical ? "Hide" : "View"} technical details
      </button>
      {!expired && !report.demo && report.aegis && (
        <SaveReceipt report={report} />
      )}
      {technical && (
        <div id="technical-details">
          <Atlas graph={report.aegis?.graph || report.context_graph} />
          {report.analyzers && (
            <section className="surface runs">
              <h2>Checks and sources</h2>
              {report.analyzers.map((r) => (
                <details key={r.analyzer}>
                  <summary>
                    {r.analyzer === "url_cnn"
                      ? pageBased
                        ? "Hostname and page CNN"
                        : "Hostname CNN"
                      : r.analyzer.replaceAll("_", " ")}{" "}
                    · {r.status} · {r.duration_ms.toFixed(2)} ms
                  </summary>
                  <p>
                    {r.scope} · {r.version} · {r.schema_version}{" "}
                    {r.error_category && " · " + r.error_category}
                  </p>
                  {r.limitations.join(" ")}
                  {!!r.evidence_ids.length && (
                    <p>Evidence · {r.evidence_ids.join(", ")}</p>
                  )}
                  {r.artifact_sha256 && (
                    <p>Artifact SHA-256 · {r.artifact_sha256}</p>
                  )}
                </details>
              ))}
              {cnn?.availability === "available" &&
                inference &&
                ["available", "research"].includes(inference.status) && (
                  <div className="notice">
                    <h3>
                      {restricted
                        ? "Research only · excluded from decisions"
                        : "Hostname model result"}
                    </h3>
                    <p>
                      {cnn.model_version} · {cnn.calibration_method} ·
                      calibrated output{" "}
                      {probabilityLabel(cnn.calibrated_probability)}
                    </p>
                    <p>
                      {restricted ? "Research class: " : "Model class: "}
                      {cnn.is_phishing === null ||
                      cnn.is_phishing === undefined
                        ? "Unavailable"
                        : cnn.is_phishing
                          ? "phishing-pattern"
                          : "non-phishing-pattern"}{" "}
                      · threshold {probabilityLabel(cnn.threshold)} · raw output{" "}
                      {probabilityLabel(cnn.raw_probability)}
                    </p>
                    {pageBased
                      ? "This estimate uses the hostname and ten counts from the page HTML. Its accuracy on live pages is unknown."
                      : "This estimate uses only the hostname. It cannot establish whether a particular page is fraudulent."}
                    <p>
                      <a href="/research">
                        View offline research results and limitations
                      </a>
                    </p>
                  </div>
                )}
            </section>
          )}
          <section className="surface setting-card">
            <h2>Assessment record</h2>
            {!report.trust && <RiskBadge classification={state} />}
            <p>
              {report.url} · {report.id}
            </p>
            <p>{report.summary}</p>
            <dl className="facts">
              <div>
                <dt>Evidence coverage</dt>
                <dd>
                  {report.trust ? report.trust.coverage+"%" : percent(report.coverage?.fraction)+"; availability is separate from severity"}
                </dd>
              </div>
              <div>
                <dt>Legacy rule risk indicator</dt>
                <dd>
                  {report.risk_score ?? "Unavailable"}
                  {typeof report.risk_score === "number"
                    ? " / 100 (rule score, not probability)"
                    : ""}
                </dd>
              </div>
              <div>
                <dt>Observed / expires</dt>
                <dd>
                  {formatDate(report.completed_at || report.created_at)} /{" "}
                  {formatDate(report.expires_at)}
                </dd>
              </div>
              <div>
                <dt>Contract / policy</dt>
                <dd>
                  {report.contract_version || "Unavailable"} /{" "}
                  {report.digital_trust_profile?.policy_version ||
                    report.policy_version ||
                    "Unavailable"}
                </dd>
              </div>
              <div>
                <dt>Decision evidence</dt>
                <dd>
                  {report.digital_trust_profile?.decision_evidence_ids?.join(
                    ", ",
                  ) || "No evidence IDs returned"}
                </dd>
              </div>
            </dl>
            {report.limitations?.length ? (
              <ul>
                {report.limitations.map((text, i) => (
                  <li key={i}>{text}</li>
                ))}
              </ul>
            ) : (
              <p>
                Checks describe only the observations completed at the stated
                time.
              </p>
            )}
          </section>
          <section className="surface setting-card">
            <h2>Observed evidence</h2>
            <EvidenceList items={report.evidence} />
          </section>
          <details>
            <summary>Analysis modules and availability</summary>
            <div className="observation-grid">
              <ObservationPanel
                title="Threat intelligence"
                value={report.threat_intelligence}
              />
              <ObservationPanel
                title="Domain and transport"
                value={report.domain_analysis}
              />
              <ObservationPanel
                title="Identity and destinations"
                value={report.identity_analysis}
              />
              <ObservationPanel
                title="Privacy and requested fields"
                value={report.privacy_assessment}
              />
              <ObservationPanel
                title="Templated-language indicators"
                value={report.synthetic_web_analysis}
              />
              <ObservationPanel
                title="Observed claim patterns"
                value={report.deceptive_claim_analysis}
              />
              <ObservationPanel
                title="Download assessment (not antivirus)"
                value={report.download_safety}
              />
              <ObservationPanel
                title="Visual/OCR observations"
                value={report.visual_analysis}
              />
              <ObservationPanel
                title="Technical similarity"
                value={report.campaign_similarity}
              />
            </div>
          </details>
          <section className="surface setting-card">
            <h2>Observation model</h2>
            <p>
              {ml?.availability || "Unavailable"} {ml?.reason}
            </p>
            <dl className="facts">
              <div>
                <dt>Model version</dt>
                <dd>{ml?.model_version || "Unavailable"}</dd>
              </div>
              <div>
                <dt>Raw model probability</dt>
                <dd>{percent(ml?.raw_probability)}</dd>
              </div>
              <div>
                <dt>Calibrated model probability</dt>
                <dd>{probabilityLabel(ml?.calibrated_probability)}</dd>
              </div>
              <div>
                <dt>Calibration method</dt>
                <dd>{ml?.calibration_method || "Unavailable"}</dd>
              </div>
            </dl>
            <p>
              Model probability is separate from observation coverage and
              deterministic rule scores.
            </p>
          </section>

          <section className="surface setting-card">
            <h2>Event timeline</h2>
            <Timeline events={report.events} />
          </section>
          <details>
            <summary>Policy, feature and attribution details</summary>
            <div className="observation-grid">
              <ObservationPanel
                title="Rule contributions"
                value={report.risk_attribution}
              />
              <ObservationPanel
                title="Action policy and references"
                value={
                  report.aegis
                    ? {
                        version: report.aegis.policy_version,
                        actions: report.aegis.assessments,
                      }
                    : undefined
                }
              />
              <ObservationPanel
                title="Page observations"
                value={report.page_analysis}
              />
              <ObservationPanel
                title="Feature extraction"
                value={report.features}
              />
              <ObservationPanel
                title="Attribution (not causality)"
                value={ml?.feature_contributions}
              />
              <ObservationPanel
                title="Explanation provider"
                value={report.ai_report}
              />
              <ObservationPanel
                title="Rule-based profile"
                value={report.digital_trust_profile}
              />
              <ObservationPanel
                title="Authenticity limitations"
                value={report.website_authenticity}
              />
            </div>
          </details>
        </div>
      )}
    </div>
  );
}
