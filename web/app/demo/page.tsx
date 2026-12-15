"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  DemoScenario,
  Report,
  getDemoScenarios,
  request,
  runDemo,
} from "../../lib/api";
import { ErrorNotice, RequireSession, useSession } from "../../components/auth";
import { EvidenceList } from "../../components/report";
import { TrustPanel } from "../../components/trust";

type AssessmentInput = "email" | "sms" | "qr" | "document";
type AegisResult = {
  protection_status: string;
  requires_intervention: boolean;
  intervention_modal?: {
    title: string;
    message: string;
    recommended_action: string;
  };
  aegis?: {
    assessments?: {
      action: string;
      outcome: string;
      coverage: string;
      explanation: string;
      guidance: string;
      destination?: string | null;
    }[];
  };
};
type BarcodeReader = new (options: { formats: string[] }) => {
  detect: (image: ImageBitmap) => Promise<{ rawValue: string }[]>;
};
type BarcodeWindow = typeof window & { BarcodeDetector?: BarcodeReader };

const fixtureNotes: Record<string, string> = {
  "benign-login":
    "Synthetic same-origin sign-in form. The page owner is not verified; abstention is a valid result.",
  "download-risk":
    "A synthetic software-update link points to a reserved .invalid host. No file is fetched or executed.",
  "identity-mismatch":
    "A familiar brand name is claimed on an unrelated synthetic host. Text and structure are inspected; appearance alone cannot prove identity.",
  "privacy-heavy":
    "Synthetic page text and form requests are assessed without sending data to a live site.",
  "redirect-example":
    "Static redirect-like markup only. The destination is not opened and no redirect is followed.",
  "simple-site":
    "Minimal benign HTML fixture. It does not establish real-world ownership or safety.",
  "suspicious-login":
    "Synthetic brand claim and credential form with an external reserved .invalid recipient. No credentials are entered or submitted.",
  "synthetic-content":
    "Synthetic content fixture evaluated by the same report pipeline as the other sample pages.",
};

const walkthrough = [
  {
    title: "Phishing uses deception",
    detail:
      "A message or page can imitate a familiar service and pressure someone to act. These examples are synthetic and use reserved .invalid destinations.",
  },
  {
    title: "A URL is only one clue",
    detail:
      "An address check cannot verify page content, account ownership, form behavior, or who receives submitted information.",
  },
  {
    title: "Evidence stays attributable",
    detail:
      "The report combines only observations produced by available detectors. Missing checks remain unavailable instead of being treated as safe.",
  },
  {
    title: "Trust Score can abstain",
    detail:
      "The score is shown only when the evidence policy supports one. Text, QR, and metadata-only examples often remain unscored by design.",
  },
  {
    title: "AEGIS reviews the action",
    detail:
      "The interaction example asks the local policy engine to evaluate a synthetic password form and its recipient before submission.",
  },
  {
    title: "The extension adds context",
    detail:
      "The paired browser extension can show supported page and action observations. It does not read entered passwords or make every page safe.",
  },
];

const messages: {
  id: string;
  title: string;
  inputType: AssessmentInput;
  text: string;
  detail: string;
}[] = [
  {
    id: "email",
    title: "Phishing email",
    inputType: "email",
    text: "Subject: Action required: account suspended\n\nWe detected an issue. Verify your account and password immediately within 24 hours: https://account-review.invalid/verify",
    detail: "Urgency, credential language, and a reserved-domain link.",
  },
  {
    id: "sms",
    title: "SMS delivery scam",
    inputType: "sms",
    text: "Parcel delivery failed. Pay now to release your package: https://parcel-fee.invalid/track",
    detail: "Payment language and a reserved-domain link.",
  },
  {
    id: "qr-text",
    title: "QR destination text",
    inputType: "qr",
    text: "https://parcel-status.invalid/track",
    detail:
      "Explicit text fallback. The destination is assessed without opening it; this button does not claim to decode an image.",
  },
  {
    id: "neutral",
    title: "Insufficient evidence",
    inputType: "document",
    text: "Meeting notes: the team will review the project schedule next week.",
    detail:
      "A neutral note should not receive an invented phishing score or sender verdict.",
  },
];

export default function DemoPage() {
  const { user } = useSession();
  const [scenarios, setScenarios] = useState<DemoScenario[] | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [interaction, setInteraction] = useState<AegisResult | null>(null);
  const [active, setActive] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState("");
  const [walkthroughStep, setWalkthroughStep] = useState(0);
  const [attempt, retry] = useState(0);
  const [qrError, setQrError] = useState("");
  const [qrSupported, setQrSupported] = useState(false);

  useEffect(() => {
    setQrSupported(typeof (window as BarcodeWindow).BarcodeDetector === "function");
  }, []);

  useEffect(() => {
    if (!user) return;
    let current = true;
    setError(null);
    setScenarios(null);
    getDemoScenarios()
      .then((items) => {
        if (current) setScenarios(items);
      })
      .catch((e) => {
        if (current) setError(e);
      });
    return () => {
      current = false;
    };
  }, [user?.id, attempt]);

  function begin(label: string) {
    setBusy(true);
    setProgress(label);
    setActive(label);
    setError(null);
    setReport(null);
    setInteraction(null);
  }

  async function runFixture(id: string) {
    const scenario = scenarios?.find((item) => item.id === id);
    begin("Running the controlled HTML fixture through the report pipeline…");
    try {
      setReport(await runDemo(id));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setProgress("");
    }
    if (scenario) setActive(scenario.title);
  }

  async function runText(inputType: AssessmentInput, text: string, label: string) {
    begin("Running the local " + inputType.toUpperCase() + " assessment…");
    try {
      setReport(
        await request<Report>("/api/v1/assess/text", {
          method: "POST",
          body: JSON.stringify({ input_type: inputType, text }),
        }),
      );
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setProgress("");
      setActive(label);
    }
  }

  async function runFileMetadata() {
    begin("Assessing filename and MIME metadata; no file bytes are sent…");
    try {
      setReport(
        await request<Report>("/api/v1/assess/file", {
          method: "POST",
          body: JSON.stringify({
            file_name: "invoice-confirmation.js",
            mime_type: "text/javascript",
            size_bytes: 48120,
          }),
        }),
      );
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setProgress("");
      setActive("Suspicious download · metadata only");
    }
  }

  async function runAegis() {
    begin("Evaluating the synthetic sensitive-form action with AEGIS…");
    try {
      setInteraction(
        await request<AegisResult>("/api/v1/dynamic-trust/evaluate", {
          method: "POST",
          body: JSON.stringify({
            url: "https://demo.example/login",
            action_type: "form_submit",
            action_details: {
              form_action: "https://credential-collector.invalid/submit",
              field_categories: ["email", "password"],
            },
          }),
        }),
      );
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setProgress("");
      setActive("AEGIS interaction review");
    }
  }

  async function decodeQr(file?: File) {
    setQrError("");
    if (!file) return;
    const Reader = (window as BarcodeWindow).BarcodeDetector;
    if (!Reader) {
      setQrError(
        "Image decoding is unavailable in this browser. Use the clearly labeled QR destination text fallback below.",
      );
      return;
    }
    if (!["image/png", "image/jpeg"].includes(file.type) || file.size > 2_000_000) {
      setQrError("Choose a PNG or JPEG under 2 MB. The image stays in this browser.");
      return;
    }
    try {
      const image = await createImageBitmap(file, { resizeWidth: 1024 });
      let payload = "";
      try {
        if (image.height > 4096) throw new Error("Image dimensions exceed the limit.");
        const codes = await new Reader({ formats: ["qr_code"] }).detect(image);
        payload = codes[0]?.rawValue || "";
      } finally {
        image.close();
      }
      if (!payload) {
        setQrError("No QR code was found. Use the text fallback; no navigation occurred.");
        return;
      }
      await runText("qr", payload, "QR image decoded locally");
    } catch {
      setQrError("Could not decode this image. It was not uploaded or opened.");
    }
  }

  function reset() {
    setReport(null);
    setInteraction(null);
    setActive("");
    setError(null);
    setQrError("");
    setWalkthroughStep(0);
  }

  const step = walkthrough[walkthroughStep];

  return (
    <RequireSession>
      <main className="demo-page">
        <section className="demo-hero surface">
          <div className="eyebrow">M-PHISH · guided experience</div>
          <h1>Demo Lab</h1>
          <p className="intro">
            Run controlled examples through the actual local assessment
            engines. Nothing here opens a public website or enters investigation
            history.
          </p>
          <p className="demo-scope" role="note">
            Signed-in demo workspace · synthetic inputs only · no live DNS or
            page collection
          </p>
          <div className="button-row">
            <a className="primary-action" href="#demo-scenarios">
              Start the experience
            </a>
            <button className="secondary-action" onClick={reset} disabled={busy}>
              Reset demo
            </button>
          </div>
        </section>

        <ErrorNotice error={error} />

        <section className="surface demo-walkthrough" aria-labelledby="walkthrough-title">
          <div className="demo-section-head">
            <div>
              <div className="eyebrow">Professor walkthrough</div>
              <h2 id="walkthrough-title">How M-PHISH reasons</h2>
            </div>
            <span>
              Step {walkthroughStep + 1} of {walkthrough.length}
            </span>
          </div>
          <nav className="demo-steps" aria-label="Presentation steps">
            {walkthrough.map((item, index) => (
              <button
                type="button"
                key={item.title}
                aria-pressed={index === walkthroughStep}
                onClick={() => setWalkthroughStep(index)}
              >
                <span>0{index + 1}</span> {item.title}
              </button>
            ))}
          </nav>
          <div className="demo-step-detail" aria-live="polite">
            <h3>{step.title}</h3>
            <p>{step.detail}</p>
            {walkthroughStep === 5 && (
              <Link className="secondary-action" href="/browser">
                Open browser protection
              </Link>
            )}
          </div>
        </section>

        <section id="demo-scenarios" className="demo-section">
          <div className="demo-section-head">
            <div>
              <div className="eyebrow">Actual report engine</div>
              <h2>Website and identity fixtures</h2>
              <p>
                These static HTML samples run through the backend report and
                Trust Score fusion. They are synthetic, not a detection
                benchmark.
              </p>
            </div>
            {!scenarios && !error && <span role="status">Loading fixtures…</span>}
          </div>
          {scenarios?.length === 0 && (
            <p role="status">No HTML fixtures are available right now.</p>
          )}
          {((!scenarios && !!error) || scenarios?.length === 0) && (
            <button
              className="secondary-action"
              onClick={() => retry((value) => value + 1)}
            >
              Reload fixtures
            </button>
          )}
          <div className="observation-grid">
            {scenarios?.map((scenario) => (
              <article className="surface setting-card demo-card" key={scenario.id}>
                <div className="eyebrow">Controlled HTML · no network</div>
                <h3>{scenario.title}</h3>
                <p>{fixtureNotes[scenario.id] || scenario.description}</p>
                <button
                  className="secondary-action"
                  disabled={busy}
                  onClick={() => void runFixture(scenario.id)}
                >
                  Run fixture
                </button>
              </article>
            ))}
          </div>
        </section>

        <section className="demo-section">
          <div className="demo-section-head">
            <div>
              <div className="eyebrow">Communication and metadata</div>
              <h2>Email, SMS, QR and download</h2>
              <p>
                Text and file metadata use the existing API assessment
                endpoints. Content is not stored; file bytes are never sent.
              </p>
            </div>
          </div>
          <div className="observation-grid">
            {messages.map((item) => (
              <article className="surface setting-card demo-card" key={item.id}>
                <div className="eyebrow">{item.inputType.toUpperCase()} · advisory</div>
                <h3>{item.title}</h3>
                <p>{item.detail}</p>
                <button
                  className="secondary-action"
                  disabled={busy}
                  onClick={() => void runText(item.inputType, item.text, item.title)}
                >
                  {item.id === "qr-text" ? "Run QR text fallback" : "Assess example"}
                </button>
              </article>
            ))}
            <article className="surface setting-card demo-card demo-qr-card">
              <div className="eyebrow">Local image decoding</div>
              <h3>Scan the safe QR fixture</h3>
              <p>
                This locally generated code contains only a reserved
                parcel-status.invalid URL. It is never opened.
              </p>
              <img
                src="/demo-qr.png"
                alt="QR code encoding https://parcel-status.invalid/track"
                width="180"
                height="180"
              />
              <label>
                {qrSupported ? "Decode an image locally" : "Image decoding unavailable in this browser"}
                <input
                  type="file"
                  accept="image/png,image/jpeg"
                  disabled={busy || !qrSupported}
                  onChange={(event) => {
                    void decodeQr(event.target.files?.[0]);
                    event.target.value = "";
                  }}
                />
              </label>
              {qrError && <p role="status">{qrError}</p>}
              {!qrSupported && (
                <p role="note">
                  Use the QR text fallback card. It analyzes the reserved-domain
                  destination without navigating to it.
                </p>
              )}
            </article>
            <article className="surface setting-card demo-card">
              <div className="eyebrow">Metadata only · no antivirus scan</div>
              <h3>Suspicious download</h3>
              <p>
                Example filename and MIME type are assessed. No download,
                execution, or byte inspection occurs.
              </p>
              <button
                className="secondary-action"
                disabled={busy}
                onClick={() => void runFileMetadata()}
              >
                Assess metadata
              </button>
            </article>
          </div>
        </section>

        <section className="surface setting-card demo-aegis">
          <div className="eyebrow">AEGIS · before submit</div>
          <h2>Review a sensitive form action</h2>
          <p>
            Sends only a synthetic page, reserved .invalid destination, and
            field categories to the local interaction evaluator. No form is
            submitted and no entered value exists.
          </p>
          <button className="secondary-action" disabled={busy} onClick={() => void runAegis()}>
            Evaluate interaction
          </button>
          <p>
            For the extension walkthrough, resume protection in its existing
            toolbar popup if paused, then open this local-only form fixture:
          </p>
          <a
            className="secondary-action"
            href="/demo-fixtures/sensitive-form.html"
            target="_blank"
            rel="noreferrer"
          >
            Open safe extension fixture
          </a>
        </section>

        {(busy || active || report || interaction) && (
          <section className="demo-results" aria-live="polite">
            <div className="demo-section-head">
              <div>
                <div className="eyebrow">Live result</div>
                <h2>{active || "Assessment in progress"}</h2>
              </div>
            </div>
            {busy && <p role="status">{progress}</p>}
            {report && (
              <>
                <p className="demo-scope" role="status">
                  {report.demo
                    ? "Synthetic HTML fixture · backend analysis executed · excluded from history"
                    : "Assessment API executed · no public website was opened"}
                </p>
                <TrustPanel data={report} />
                <section className="surface setting-card">
                  <h3>What the engine returned</h3>
                  <p>{report.summary}</p>
                  <p>{report.recommendation}</p>
                  {report.evidence.length > 0 && (
                    <>
                      <h4>Observed evidence</h4>
                      <EvidenceList items={report.evidence} />
                    </>
                  )}
                  {report.limitations?.length ? (
                    <details>
                      <summary>Scope and limitations</summary>
                      <ul>
                        {report.limitations.map((limitation) => (
                          <li key={limitation}>{limitation}</li>
                        ))}
                      </ul>
                    </details>
                  ) : null}
                </section>
              </>
            )}
            {interaction && (
              <section
                className={
                  "surface setting-card demo-interaction " +
                  (interaction.requires_intervention ? "danger" : "")
                }
              >
                <h3>
                  {interaction.intervention_modal?.title || "AEGIS interaction result"}
                </h3>
                {interaction.requires_intervention && (
                  <div className="action-alert" role="alert">
                    <strong>AEGIS warning · pause before submitting</strong>
                    <p>
                      This controlled action was marked for intervention. No
                      credentials were entered or sent.
                    </p>
                  </div>
                )}
                <p>
                  {interaction.requires_intervention
                    ? interaction.intervention_modal?.message
                    : "The engine did not require an intervention for this action."}
                </p>
                {interaction.intervention_modal?.recommended_action && (
                  <p>{interaction.intervention_modal.recommended_action}</p>
                )}
                <details>
                  <summary>Technical action evidence</summary>
                  <pre>
                    {JSON.stringify(interaction.aegis?.assessments || [], null, 2)}
                  </pre>
                </details>
              </section>
            )}
          </section>
        )}
      </main>
    </RequireSession>
  );
}
