declare const __DEV__: boolean;
import {
  connect,
  isApprovalDocument,
  disconnect,
  endpoints,
  session,
  clearSession,
  effectiveSettings,
  resetSharing,
} from "./connection";
import {
  defaults,
  Settings,
  Result,
  VERSION,
  originOnly,
  backendOrigin,
  excluded,
  localCheck,
  cleanAction,
  cleanObservations,
} from "./policy";
const pending = new Set<AbortController>();
let generation = 0;
const actions = new Set([
  "password_focused",
  "card_focused",
  "otp_focused",
  "banking_focused",
  "form_focused",
  "form_submit",
  "download_attempt",
]);
const settings = async (): Promise<Settings> =>
  effectiveSettings({
    ...defaults,
    ...(await chrome.storage.local.get<Settings>(defaults)),
  });
const unavailable = (
  message = "Protection unavailable. No safety conclusion can be made.",
): Result => ({
  availability: "unavailable",
  message,
  requires_intervention: false,
});
const reportKey = (tabId: number) => `report:${tabId}`;
async function badge(tabId: number, result: Result) {
  const s = await settings();
  if (!s.protectionEnabled) return;
  const risk = String(
    (
      result.report?.digital_trust_profile as
        | Record<string, unknown>
        | undefined
    )?.trust_state ||
      result.quick?.tier ||
      "UNKNOWN",
  );
  await chrome.action.setBadgeText({
    tabId,
    text:
      result.availability === "unavailable"
        ? "?"
        : ["HIGH", "HIGH_RISK", "STOP"].includes(risk)
          ? "!"
          : s.showLowRisk
            ? "…"
            : "",
  });
  await chrome.action.setBadgeBackgroundColor({
    tabId,
    color: ["HIGH", "HIGH_RISK", "STOP"].includes(risk) ? "#b91c1c" : "#8a5c12",
  });
}
async function api(
  path: string,
  body?: unknown,
  pairing = false,
): Promise<Record<string, unknown>> {
  const start = generation;
  const s = await settings();
  const base = endpoints(s).api;
  if (
    !pairing &&
    (!s.protectionEnabled || !s.cloudConsent || s.protectionMode === "local")
  )
    throw new Error("Cloud protection is paused or not consented.");
  if (!base)
    throw new Error("Account connection is unavailable in this build.");
  const auth = pairing ? undefined : await session(base);
  const controller = new AbortController();
  pending.add(controller);
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    if (start !== generation) throw new Error("Protection settings changed.");
    const send = (token?: string) =>
      fetch(`${base}${path}`, {
        method: body === undefined ? "GET" : "POST",
        headers: {
          "Content-Type": "application/json",
          ...(!pairing ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        credentials: "omit",
        redirect: "error",
        signal: controller.signal,
      });
    let response = await send(auth?.token);
    if (response.status === 401 && auth?.refresh && start === generation) {
      const latest = (await chrome.storage.session.get("auth")).auth;
      if (latest?.token !== auth.token)
        throw Error("Account changed. Check again.");
      const renewed = await session(base, true);
      if (start !== generation) throw Error("Settings changed.");
      response = await send(renewed.token);
    }
    if (response.status === 401 && start === generation) await clearSession();
    if (!response.ok)
      throw new Error(
        response.status === 401
          ? "Reconnect in Settings. Local checks still work."
          : `Analysis service returned ${response.status}.`,
      );
    const payload = await response.json();
    if (payload?.success === false || !payload?.data)
      throw new Error("Invalid analysis response.");
    if (start !== generation) throw new Error("Protection settings changed.");
    return payload.data;
  } finally {
    clearTimeout(timer);
    pending.delete(controller);
  }
}
async function validTab(
  tabId: number,
  url: string,
  documentId?: string,
): Promise<boolean> {
  try {
    const tab = await chrome.tabs.get(tabId);
    if (tab.url !== url) return false;
    if (documentId) {
      const frame = await chrome.webNavigation.getFrame({ tabId, frameId: 0 });
      if (frame?.documentId !== documentId) return false;
    }
    return true;
  } catch {
    return false;
  }
}
async function inspect(
  tabId: number,
  exactUrl: string,
  deep = false,
  observations?: unknown,
  documentId?: string,
): Promise<Result> {
  const start = generation;
  const s = await settings();
  const url = originOnly(exactUrl);
  if (!s.protectionEnabled)
    return { availability: "paused", message: "Protection paused." };
  if (!url || excluded(url, s))
    return {
      availability: "excluded",
      message: "This page is unsupported or temporarily excluded.",
    };
  let result = localCheck(url);
  if (s.protectionMode !== "local" && s.cloudConsent) {
    if (start !== generation || !(await validTab(tabId, exactUrl, documentId)))
      return unavailable("Page changed.");
    try {
      const obs = cleanObservations(observations);
      const quick = await api("/api/v1/quick-check", {
        url,
        context: obs ? { observations: obs } : {},
      });
      result = {
        availability: "partial",
        message:
          "URL check completed. Redacted paths and queries and unobserved content limit coverage.",
        quick,
      };
      if (
        start !== generation ||
        !(await validTab(tabId, exactUrl, documentId))
      )
        throw Error("Page changed.");
      if (deep || (s.protectionMode === "deep" && quick.deep_required)) {
        const job = await api("/api/v1/investigations", {
          url,
          context: obs ? { observations: obs } : {},
        });
        const deadline = Date.now() + 30000;
        while (Date.now() < deadline) {
          if (
            start !== generation ||
            !(await validTab(tabId, exactUrl, documentId))
          )
            throw new Error("Page or settings changed.");
          const report = await api(
            `/api/v1/investigations/${encodeURIComponent(String(job.id))}`,
          );
          if (report.status === "COMPLETED") {
            result = {
              availability: "partial",
              message: String(
                report.recommendation ||
                  "Review the completed checks and their limitations.",
              ),
              report,
            };
            break;
          }
          if (["FAILED", "CANCELLED"].includes(String(report.status)))
            throw new Error(
              `Investigation ${String(report.status).toLowerCase()}.`,
            );
          await new Promise((resolve) => setTimeout(resolve, 750));
        }
        if (!result.report)
          throw new Error(
            "Investigation still pending; open history in the dashboard.",
          );
      }
    } catch (error) {
      const local = localCheck(url);
      result = {
        ...unavailable(),
        message:
          (error instanceof TypeError
            ? "Cloud check offline."
            : error instanceof Error
              ? error.message
              : "Cloud check unavailable.") +
          " Local check · " +
          local.message,
        evidence: local.evidence,
      };
    }
  }
  if (start === generation && (await validTab(tabId, exactUrl, documentId))) {
    await chrome.storage.session.set({
      [reportKey(tabId)]: {
        value: result,
        origin: url,
        documentId,
        expires: Date.now() + 60000,
        version: VERSION,
      },
    });
    await badge(tabId, result);
    await chrome.tabs
      .sendMessage(
        tabId,
        {
          type: "assessment",
          url: exactUrl,
          result: { availability: result.availability },
        },
        { frameId: 0 },
      )
      .catch(() => {});
    if (
      chrome.notifications &&
      s.automaticNotifications &&
      result.report &&
      ["HIGH", "CRITICAL"].includes(String(result.report.classification))
    )
      chrome.notifications.create(`m-phish-${tabId}`, {
        type: "basic",
        iconUrl: "icons/icon128.png",
        title: "M-PHISH: review this page",
        message: String(
          result.report.recommendation || "Review the observed evidence.",
        ).slice(0, 300),
      });
  } else
    return {
      availability: "stale",
      message: "The page changed. Run a new check.",
    };
  return result;
}
function trustedPage(sender: chrome.runtime.MessageSender): boolean {
  return (
    sender.id === chrome.runtime.id &&
    (sender.frameId === undefined || sender.frameId === 0) &&
    !!sender.url &&
    ["popup.html", "options.html"].some(
      (page) => sender.url === chrome.runtime.getURL(page),
    )
  );
}
async function handle(
  message: Record<string, unknown>,
  sender: chrome.runtime.MessageSender,
): Promise<unknown> {
  if (sender.id !== chrome.runtime.id) return unavailable("Invalid sender.");
  if (message.type === "approval-document")
    return { approval: isApprovalDocument(sender) };
  if (trustedPage(sender)) {
    if (message.type === "connect") return connect();
    if (__DEV__ && message.type === "pair" && (await settings()).manual) {
      if (typeof message.code !== "string" || message.code.length > 256)
        return unavailable("Invalid pairing code.");
      const data = await api(
        "/api/v1/auth/pair/exchange",
        { code: message.code, extension_id: chrome.runtime.id },
        true,
      );
      const s = await settings();
      if (
        typeof data.access_token !== "string" ||
        typeof data.expires_in !== "number"
      )
        throw new Error("Invalid pairing response.");
      await chrome.storage.session.set({
        auth: {
          token: data.access_token,
          base: backendOrigin(s.backendUrl),
          expires: Date.now() + Math.min(data.expires_in, 1800) * 1000,
        },
      });
      return {
        availability: "paired",
        message:
          "Paired for up to 30 minutes. Browser restart clears this pairing.",
      };
    }
    if (message.type === "logout") {
      const s = await settings();
      await invalidate();

      return { availability: "unpaired", message: await disconnect(s) };
    }
    if (message.type === "inspect" && Number.isInteger(message.tabId)) {
      const tab = await chrome.tabs.get(Number(message.tabId));
      if (!tab.url) return unavailable();
      const documentId = (
        await chrome.webNavigation.getFrame({ tabId: tab.id!, frameId: 0 })
      )?.documentId;
      if (!documentId) return unavailable("Reload the website and try again.");
      return inspect(
        Number(message.tabId),
        tab.url,
        message.deep === true,
        undefined,
        documentId,
      );
    }
    if (message.type === "status" && Number.isInteger(message.tabId)) {
      const tab = await chrome.tabs.get(Number(message.tabId));
      const saved = (
        await chrome.storage.session.get(reportKey(Number(message.tabId)))
      )[reportKey(Number(message.tabId))];
      if (!(await settings()).protectionEnabled)
        return { availability: "paused", message: "Protection paused." };
      if (
        tab.url &&
        saved?.origin === originOnly(tab.url) &&
        saved.documentId &&
        saved.expires > Date.now() &&
        saved.version === VERSION &&
        (await validTab(Number(message.tabId), tab.url, saved.documentId))
      )
        return saved.value;
      return {
        availability: "unknown",
        message: "No current assessment. Run a check to begin.",
      };
    }
    return unavailable("Unsupported extension command.");
  }
  const s = await settings();
  if (!s.protectionEnabled)
    return { availability: "paused", message: "Protection paused." };
  if (
    sender.frameId !== 0 ||
    sender.tab?.id === undefined ||
    typeof sender.url !== "string" ||
    message.url !== sender.url ||
    !originOnly(sender.url) ||
    !(await validTab(sender.tab.id, sender.url, sender.documentId))
  )
    return unavailable("Page context changed or is unsupported.");
  if (excluded(sender.url, s))
    return {
      availability: "excluded",
      message: "Origin temporarily excluded.",
    };
  if (message.type === "review" && sender.documentId) {
    await chrome.tabs.create({
      url:
        chrome.runtime.getURL("popup.html") +
        "?review=" +
        sender.tab.id +
        "&doc=" +
        encodeURIComponent(sender.documentId),
    });
    return { availability: "pending" };
  }
  if (message.type === "observations")
    return inspect(
      sender.tab.id,
      sender.url,
      false,
      message.observations,
      sender.documentId,
    );
  if (
    message.type !== "interaction-event" ||
    !actions.has(String(message.action_type))
  )
    return unavailable("Unsupported interaction.");
  if (s.protectionMode === "local" || !s.cloudConsent) {
    const details = cleanAction(message.action_details);
    const target = details.form_action || details.destination;
    const messageText = details.is_executable
      ? "This file type can run software. Its contents have not been scanned. Only continue if you expected the file."
      : !target
        ? "We could not determine where the form sends your details."
        : String(target).startsWith("http:")
          ? "This form sends details over an unencrypted connection. Avoid sharing sensitive details."
          : target !== originOnly(sender.url)
            ? "This form sends details to a different website. It may be a service provider. Check that you recognize the recipient."
            : "This form requests sensitive details. We could not verify who runs this site. Check the address before continuing.";
    return {
      ...localCheck(sender.url),
      requires_intervention: true,
      message: messageText,
    };
  }
  const start = generation;
  try {
    const data = await api("/api/v1/dynamic-trust/evaluate", {
      url: originOnly(sender.url),
      action_type: message.action_type,
      action_details: cleanAction(message.action_details),
      context: { observations: cleanObservations(message.observations) },
    });
    if (
      start !== generation ||
      !(await validTab(sender.tab.id, sender.url, sender.documentId))
    )
      return {
        availability: "stale",
        message: "Page changed; assessment discarded.",
      };
    return {
      availability: "partial",
      message: String(
        (data.intervention_modal as Record<string, unknown> | undefined)
          ?.message || "Review the observed interaction.",
      ),
      requires_intervention: data.requires_intervention === true,
    };
  } catch (error) {
    return unavailable(error instanceof Error ? error.message : undefined);
  }
}
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (!message || typeof message !== "object") return;
  handle(message, sender)
    .then(reply)
    .catch((error) =>
      reply(unavailable(error instanceof Error ? error.message : undefined)),
    );
  return true;
});
async function invalidate(auth = false) {
  generation++;
  for (const controller of pending) controller.abort();
  pending.clear();
  const all = await chrome.storage.session.get(null);
  await chrome.storage.session.remove(
    Object.keys(all).filter((x) => auth || x.startsWith("report:")),
  );
  for (const tab of await chrome.tabs.query({})) {
    if (tab.id === undefined) continue;
    await chrome.action
      .setBadgeText({ tabId: tab.id, text: "" })
      .catch(() => {});
    chrome.tabs
      .sendMessage(tab.id, { type: "settings-changed" })
      .catch(() => {});
    chrome.notifications?.clear(`m-phish-${tab.id}`);
  }
}
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "session" && changes.auth?.oldValue && !changes.auth.newValue)
    void invalidate();
  if (area !== "local") return;
  if (Object.keys(changes).some((key) => key in defaults))
    void invalidate(!!changes.backendUrl || !!changes.manual);
});
async function navigation(details: {
  tabId: number;
  frameId: number;
  url: string;
  documentId?: string;
}) {
  if (details.frameId !== 0) return;
  await chrome.storage.session.remove(reportKey(details.tabId));
  chrome.tabs
    .sendMessage(details.tabId, { type: "navigation" }, { frameId: 0 })
    .catch(() => {});
  await chrome.action.setBadgeText({ tabId: details.tabId, text: "" });
  if (originOnly(details.url))
    void inspect(
      details.tabId,
      details.url,
      false,
      undefined,
      details.documentId,
    );
}
chrome.webNavigation.onCommitted.addListener(navigation);
chrome.webNavigation.onHistoryStateUpdated.addListener(navigation);
chrome.webNavigation.onReferenceFragmentUpdated.addListener(navigation);
chrome.tabs.onRemoved.addListener((tabId) => {
  void chrome.storage.session.remove(reportKey(tabId));
});
chrome.runtime.onStartup.addListener(async () => {
  if (!(await chrome.storage.session.get("auth")).auth) await resetSharing();
});
chrome.runtime.onInstalled.addListener(async (details) => {
  const current = await chrome.storage.local.get<Settings>(defaults);
  if (details.reason === "install" || details.reason === "update")
    await chrome.storage.local.set({
      ...defaults,
      ...current,
      protectionEnabled:
        details.reason === "install" ? false : current.protectionEnabled,
      protectionMode: "local",
      cloudConsent: false,
      manual: false,
      automaticNotifications: false,
    });
  await chrome.storage.session.setAccessLevel({
    accessLevel: "TRUSTED_CONTEXTS",
  });
  if (details.reason === "install") chrome.runtime.openOptionsPage();
});
