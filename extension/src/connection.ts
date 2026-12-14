import { backendOrigin, Settings } from "./policy";

declare const __SERVICE__: { api: string; web: string; id: string };
declare const __DEV__: boolean;

export const service = __SERVICE__;
export const configured =
  !!service.api && (!service.id || service.id === chrome.runtime.id);
export const endpoints = (s: Settings) =>
  __DEV__ && s.manual
    ? {
        api: backendOrigin(s.backendUrl) || "",
        web: backendOrigin(s.dashboardUrl) || "",
      }
    : configured
      ? service
      : { api: "", web: "" };

type Session = {
  base: string;
  token: string;
  expires: number;
  refresh?: string;
  until?: number;
};
const encode = (bytes: Uint8Array) =>
  btoa(String.fromCharCode(...bytes))
    .split("+")
    .join("-")
    .split("/")
    .join("_")
    .replace(/=+$/, "");
const nonce = () => encode(crypto.getRandomValues(new Uint8Array(32)));
const load = async (): Promise<Session | undefined> =>
  (await chrome.storage.session.get("auth")).auth;
let epoch = 0;
let renewing: Promise<Session> | undefined;
let connecting = false;
let approvalWindow: { url: string; document?: string } | undefined;

// Chromium identity windows do not always behave like ordinary tabs. Recognise
// only the first top-level document of our exact in-flight PKCE request.
export function isApprovalDocument(
  sender: chrome.runtime.MessageSender,
): boolean {
  if (
    !approvalWindow ||
    sender.id !== chrome.runtime.id ||
    sender.frameId !== 0 ||
    !sender.documentId ||
    sender.url !== approvalWindow.url ||
    sender.origin !== service.web
  )
    return false;
  approvalWindow.document ??= sender.documentId;
  return sender.documentId === approvalWindow.document;
}
const expired =
  "Account disconnected. Reconnect in Settings. Local checks still work.";
const localOnly = {
  protectionMode: "local",
  cloudConsent: false,
  automaticNotifications: false,
};
export const resetSharing = () => chrome.storage.local.set(localOnly);

// Persistent preferences alone cannot establish that a cloud session still exists.
export async function effectiveSettings(s: Settings): Promise<Settings> {
  if (!s.cloudConsent || s.protectionMode === "local") return s;
  const auth = await load();
  return auth &&
    auth.base === endpoints(s).api &&
    (auth.until ?? auth.expires) > Date.now()
    ? s
    : { ...s, ...localOnly };
}
export async function clearSession() {
  epoch++;
  await chrome.storage.session.remove("auth");
  await resetSharing();
}
async function request(base: string, name: string, body: object) {
  const response = await fetch(base + "/api/v1/browser/" + name, {
    method: "POST",
    credentials: "omit",
    redirect: "error",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    signal: AbortSignal.timeout(8000),
    body: JSON.stringify({ ...body, extension_id: chrome.runtime.id }),
  });
  if (!response.ok) {
    if (response.status === 401) throw new Error(expired);
    throw new Error("Account connection was declined or is unavailable.");
  }
  return (await response.json()).data;
}
async function save(data: Record<string, unknown>, start: number) {
  if (
    start !== epoch ||
    data.audience !== chrome.runtime.id ||
    data.scope !== "checks" ||
    typeof data.access_token !== "string" ||
    typeof data.refresh_token !== "string" ||
    typeof data.expires_in !== "number" ||
    typeof data.refresh_expires_in !== "number" ||
    data.expires_in <= 0 ||
    data.refresh_expires_in <= 0
  )
    throw Error(expired);
  const auth: Session = {
    base: service.api,
    token: data.access_token,
    refresh: data.refresh_token,
    expires: Date.now() + Math.min(900, data.expires_in) * 1000,
    until: Date.now() + Math.min(28800, data.refresh_expires_in) * 1000,
  };
  await chrome.storage.session.set({ auth });
  return auth;
}
export function callback(
  value: string | undefined,
  redirect: string,
  state: string,
) {
  if (!value || value.split("#")[0] !== redirect)
    throw Error("Connection cancelled or invalid.");
  const params = new URLSearchParams(new URL(value).hash.slice(1));
  if (
    params.size !== 2 ||
    params.get("state") !== state ||
    !/^[\w-]{43}$/.test(params.get("code") || "")
  )
    throw Error("Connection cancelled or invalid.");
  return params.get("code");
}
export async function connect() {
  if (connecting || !configured)
    throw Error("Disconnect the current account before connecting.");
  connecting = true;
  const start = epoch;
  try {
    if (await load()) throw Error("Disconnect before switching accounts.");
    await resetSharing();
    const redirect_uri = chrome.identity.getRedirectURL("connected");
    const state = nonce(),
      code_verifier = nonce();
    const code_challenge = encode(
      new Uint8Array(
        await crypto.subtle.digest(
          "SHA-256",
          new TextEncoder().encode(code_verifier),
        ),
      ),
    );
    const query = new URLSearchParams({
      extension_id: chrome.runtime.id,
      redirect_uri,
      state,
      code_challenge,
      code_challenge_method: "S256",
    });
    approvalWindow = { url: service.web + "/connect#" + query.toString() };
    const value = await chrome.identity
      .launchWebAuthFlow({
        url: approvalWindow.url,
        interactive: true,
      })
      .catch(() => undefined);
    approvalWindow = undefined;
    const code = callback(value, redirect_uri, state);
    if (start !== epoch) throw Error(expired);
    await save(
      await request(service.api, "exchange", {
        redirect_uri,
        state,
        code_verifier,
        code,
      }),
      start,
    );
    return {
      availability: "connected",
      message:
        "Connected. Choose cloud checks below if you want to share observations.",
    };
  } finally {
    approvalWindow = undefined;
    connecting = false;
  }
}
export async function session(base: string, force = false): Promise<Session> {
  const start = epoch;
  const auth = await load();
  if (!auth || auth.base !== base || start !== epoch) throw Error(expired);
  if (!force && auth.expires > Date.now() + 15000) return auth;
  if (
    !auth.refresh ||
    auth.base !== service.api ||
    !configured ||
    (auth.until || 0) <= Date.now()
  ) {
    await clearSession();
    throw Error(expired);
  }
  if (!renewing)
    renewing = request(base, "renew", { refresh_token: auth.refresh })
      .then((data) => save(data, start))
      .catch(async (error) => {
        if (start === epoch && error.message === expired) await clearSession();
        throw error;
      })
      .finally(() => {
        renewing = undefined;
      });
  return renewing;
}
export async function disconnect(s: Settings) {
  const auth = await load();
  await clearSession();
  if (!auth || auth.base !== endpoints(s).api)
    return "Disconnected on this device.";
  try {
    if (auth.refresh)
      await request(auth.base, "disconnect", { refresh_token: auth.refresh });
    else {
      const res = await fetch(auth.base + "/api/v1/auth/logout", {
        method: "POST",
        redirect: "error",
        credentials: "omit",
        signal: AbortSignal.timeout(8000),
        headers: { Authorization: "Bearer " + auth.token },
      });
      if (!res.ok) throw Error();
    }
    return "Disconnected. Local checks are available.";
  } catch {
    return "Disconnected locally. Revoke browser connections in your account when online.";
  }
}
