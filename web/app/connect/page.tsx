"use client";
import { useEffect, useState } from "react";
import { ErrorNotice, useSession } from "../../components/auth";
import { request } from "../../lib/api";
import SignIn from "../signin/page";

export default function Connect() {
  const { user, loading } = useSession();
  const [params, setParams] = useState<Record<string, string> | null>(null);
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [cancelled, setCancelled] = useState(false);
  useEffect(() => {
    const entries = new URLSearchParams(location.hash.slice(1));
    const p = Object.fromEntries(entries);
    if (
      entries.size !== 5 ||
      !/^[a-p]{32}$/.test(p.extension_id) ||
      p.redirect_uri !==
        "https://" + p.extension_id + ".chromiumapp.org/connected" ||
      !/^[\w-]{43}$/.test(p.state) ||
      !/^[\w-]{43}$/.test(p.code_challenge) ||
      p.code_challenge_method !== "S256"
    ) {
      setError(new Error("Open Connect account in your extension to begin."));
      return;
    }
    setParams(p);
  }, []);
  if (!params || loading)
    return (
      <main>
        <p role="status">
          {error ? "Unable to connect" : "Checking your request…"}
        </p>
        <ErrorNotice error={error} />
      </main>
    );
  if (cancelled)
    return (
      <main>
        <h1>Connection cancelled</h1>
        <p>You can close this window.</p>
      </main>
    );
  if (!user) return <SignIn />;
  async function approve() {
    if (!params || busy) return;
    setBusy(true);
    setError(null);
    try {
      const result = await request<{
        state: string;
        code: string;
        redirect_uri: string;
      }>("/api/v1/browser/authorize", {
        method: "POST",
        body: JSON.stringify(params),
      });
      if (
        result.state !== params.state ||
        result.redirect_uri !== params.redirect_uri ||
        !/^[\w-]{43}$/.test(result.code)
      )
        throw Error("Invalid approval response.");
      location.replace(
        params.redirect_uri +
          "#" +
          new URLSearchParams({ state: result.state, code: result.code }),
      );
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }
  return (
    <main className="auth-page">
      <section className="surface setting-card">
        <div className="eyebrow">Browser protection</div>
        <h1>Connect this browser?</h1>
        <p>
          Signed in as <strong>{user.email}</strong>
        </p>
        <p>
          Allow M-PHISH X to check websites, assess actions and request
          investigations for up to eight hours. The extension cannot change
          account settings or delete reports.
        </p>
        <p>
          You choose separately whether to share website addresses and field
          categories. Only approve if you started this request in your
          extension.
        </p>
        <ErrorNotice error={error} />
        <div className="button-row">
          <button className="primary-action" disabled={busy} onClick={approve}>
            Approve connection
          </button>
          <button
            className="secondary-action"
            disabled={busy}
            onClick={() => {
              setCancelled(true);
              location.replace(params.redirect_uri + "#error=cancelled");
            }}
          >
            Cancel
          </button>
        </div>
      </section>
    </main>
  );
}
