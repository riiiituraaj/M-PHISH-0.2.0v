"use client";

import { useEffect, useState } from "react";
import { DemoScenario, getDemoScenarios, Report, runDemo } from "../../lib/api";
import { ErrorNotice, RequireSession, useSession } from "../../components/auth";
import { ReportWorkspace } from "../../components/report";

export default function DemoPage() {
  const { user } = useSession();
  const [scenarios, setScenarios] = useState<DemoScenario[] | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    if (!user) return;
    let current = true;
    setError(null);
    setScenarios(null);
    setReport(null);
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
  async function run(id: string) {
    setBusy(true);
    setError(null);
    setReport(null);
    try {
      setReport(await runDemo(id));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  return (
    <RequireSession>
      <main>
        <div className="eyebrow">Demonstration</div>
        <h1>Explore a sample report</h1>
        <p className="intro">
          These examples use made-up pages. We won’t visit a website or add
          anything to your history.
        </p>
        <ErrorNotice error={error} />
        {!scenarios && !error && <p role="status">Loading examples…</p>}
        {scenarios?.length === 0 && (
          <p role="status">No examples are available right now.</p>
        )}
        {((!scenarios && !!error) || scenarios?.length === 0) && (
          <button
            className="secondary-action"
            onClick={() => retry((i) => i + 1)}
          >
            Try again
          </button>
        )}
        <div className="observation-grid">
          {scenarios?.map((scenario) => (
            <article className="surface setting-card" key={scenario.id}>
              <h2>{scenario.title}</h2>
              <p>{scenario.description}</p>
              <button
                className="secondary-action"
                disabled={busy}
                onClick={() => void run(scenario.id)}
              >
                View example
              </button>
            </article>
          ))}
        </div>
        {busy && <p role="status">Preparing your example…</p>}
        {report && <ReportWorkspace report={report} />}
      </main>
    </RequireSession>
  );
}
