"use client";
import { FormEvent, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { safeReturnPath, signIn } from "../../lib/api";
import { ErrorNotice, useSession } from "../../components/auth";
const registrationEnabled =
  process.env.NEXT_PUBLIC_REGISTRATION === "true" ||
  (process.env.NODE_ENV === "development" &&
    process.env.NEXT_PUBLIC_REGISTRATION !== "false");
export default function SignIn() {
  const { refresh, user, loading, error: sessionError } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const [register, setRegister] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    if (loading || !user || pathname === "/connect") return;
    const next = new URLSearchParams(window.location.search).get("next");
    router.replace(safeReturnPath(next));
  }, [loading, pathname, router, user]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await signIn(email, password, register);
      setPassword("");
      const current = await refresh();
      if (!current || current.id !== result.user.id)
        throw new Error("Your session could not be confirmed. Please try again.");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  if (loading || (user && pathname !== "/connect"))
    return (
      <main>
        <p role="status">
          {user
            ? "You’re already signed in. Returning…"
            : "Checking your session…"}
        </p>
      </main>
    );
  return (
    <main className="auth-page">
      <section className="surface setting-card">
        <div className="eyebrow">Private investigations</div>
        <h1>{register ? "Create an account" : "Sign in"}</h1>
        <p className="subtle">
          Use the email address and password for your account.
        </p>
        <form className="stack-form" onSubmit={submit}>
          <label>
            Email
            <input
              type="email"
              autoComplete="username"
              required
              maxLength={254}
              pattern="[^\s@]+@[^\s@]+\.[^\s@]+"
              title="Enter a valid email address."
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label>
            Password
            <input
              type="password"
              autoComplete={register ? "new-password" : "current-password"}
              minLength={register ? 12 : undefined}
              maxLength={128}
              required
              aria-describedby={register ? "password-hint" : undefined}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {register && (
            <small id="password-hint">
              New passwords must be 12 to 128 characters.
            </small>
          )}
          <button className="primary-action" disabled={busy}>
            {busy ? "Please wait…" : register ? "Create account" : "Sign in"}
          </button>
          <ErrorNotice error={error || sessionError} />
        </form>
        {registrationEnabled && (
          <button
            className="text-button"
            onClick={() => {
              setRegister(!register);
              setError(null);
            }}
          >
            {register ? "Use an existing account" : "Create an account"}
          </button>
        )}
      </section>
    </main>
  );
}
