"use client";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ApiError,
  getSession,
  SESSION_EXPIRED_EVENT,
  signOut,
  User,
} from "../lib/api";
type Session = {
  user: User | null;
  loading: boolean;
  error: string;
  refresh: () => Promise<User | null>;
  logout: () => Promise<void>;
};
const Context = createContext<Session>({
  user: null,
  loading: true,
  error: "",
  refresh: async () => null,
  logout: async () => {},
});
export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const requestVersion = useRef(0);
  const refresh = useCallback(async () => {
    const version = ++requestVersion.current;
    setLoading(true);
    setError("");
    try {
      const current = (await getSession()).user;
      if (requestVersion.current !== version) return null;
      setUser(current);
      return current;
    } catch (e) {
      if (requestVersion.current !== version) return null;
      setUser(null);
      if (!(e instanceof ApiError && e.status === 401))
        setError(e instanceof Error ? e.message : "Session unavailable.");
      return null;
    } finally {
      if (requestVersion.current === version) setLoading(false);
    }
  }, []);
  const logout = useCallback(async () => {
    const version = ++requestVersion.current;
    setLoading(true);
    setError("");
    try {
      await signOut();
    } catch (e) {
      if (requestVersion.current !== version) return;
      if (!(e instanceof ApiError && e.status === 401)) {
        setError(e instanceof Error ? e.message : "Sign out failed.");
        setLoading(false);
        return;
      }
    }
    if (requestVersion.current !== version) return;
    setUser(null);
    setLoading(false);
    window.location.assign("/signin");
  }, []);
  useEffect(() => {
    void refresh();
    return () => {
      requestVersion.current += 1;
    };
  }, [refresh]);
  useEffect(() => {
    function expireSession() {
      requestVersion.current += 1;
      setUser(null);
      setError("");
      setLoading(false);
    }
    window.addEventListener(SESSION_EXPIRED_EVENT, expireSession);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, expireSession);
  }, []);
  return (
    <Context.Provider value={{ user, loading, error, refresh, logout }}>
      {children}
    </Context.Provider>
  );
}
export const useSession = () => useContext(Context);
export function SessionControl() {
  const { user, loading, logout, error } = useSession();
  return user ? (
    <div className="account">
      <Link href="/settings">Account</Link>
      <button className="secondary-action" onClick={() => void logout()}>
        Sign out
      </button>
      {error && <small role="alert">{error}</small>}
    </div>
  ) : (
    <Link className="secondary-action" href="/signin">
      {loading ? "Checking session…" : "Sign in"}{" "}
      <ArrowUpRight size={16} aria-hidden="true" />
    </Link>
  );
}
export function RequireSession({ children }: { children: React.ReactNode }) {
  const { user, loading, error, refresh } = useSession();
  const pathname = usePathname();
  const router = useRouter();
  useEffect(() => {
    if (!loading && !user && !error) {
      router.replace(`/signin?next=${encodeURIComponent(pathname)}`);
    }
  }, [error, loading, pathname, router, user]);
  if (loading)
    return (
      <main>
        <p role="status">Checking your session…</p>
      </main>
    );
  if (!user)
    return (
      <main>
        <section className="surface setting-card">
          <h1>{error ? "Service unavailable" : "Redirecting to sign in…"}</h1>
          <p className="subtle">
            {error ||
              "Your investigations and preferences are private to your account."}
          </p>
          {error && (
            <Link className="primary-action" href="/signin">
              Sign in
            </Link>
          )}
          {error && <button onClick={() => void refresh()}>Retry</button>}
        </section>
      </main>
    );
  return <>{children}</>;
}
export function ErrorNotice({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <div className="notice" role="alert">
      <p>{error instanceof Error ? error.message : String(error)}</p>
      {error instanceof ApiError && error.requestId && (
        <small>Request: {error.requestId}</small>
      )}
      {error instanceof ApiError && error.status === 401 && (
        <Link href="/signin">Sign in again</Link>
      )}
    </div>
  );
}
