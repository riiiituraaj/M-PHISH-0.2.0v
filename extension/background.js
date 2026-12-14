"use strict";
(() => {
  // <define:__SERVICE__>
  var define_SERVICE_default = { api: "http://localhost:8000", web: "http://localhost:3000", id: "" };

  // src/policy.ts
  var VERSION = "local-v3";
  var defaults = {
    protectionEnabled: true,
    protectionMode: "local",
    cloudConsent: false,
    automaticNotifications: false,
    showLowRisk: false,
    explanationLevel: "standard",
    manual: false,
    backendUrl: "",
    dashboardUrl: "",
    exclusions: []
  };
  function originOnly(value) {
    if (typeof value !== "string" || value.length > 4096) return null;
    try {
      const url = new URL(value);
      return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? `${url.origin}/` : null;
    } catch {
      return null;
    }
  }
  function backendOrigin(value) {
    try {
      const u = new URL(value);
      return !u.username && !u.password && !u.search && !u.hash && u.pathname === "/" && (u.protocol === "https:" || u.protocol === "http:" && ["localhost", "127.0.0.1"].includes(u.hostname)) ? u.origin : null;
    } catch {
      return null;
    }
  }
  function excluded(url, settings2) {
    const origin = originOnly(url);
    return settings2.exclusions.some(
      (x) => `${x.origin}/` === origin && x.expires > Date.now()
    );
  }
  function localCheck(value) {
    const url = originOnly(value);
    if (!url)
      return { availability: "unavailable", message: "Unsupported page." };
    const parsed = new URL(url);
    const reasons = [];
    if (parsed.protocol === "http:")
      reasons.push("This page uses unencrypted HTTP transport.");
    if (/^(?:\d{1,3}\.){3}\d{1,3}$/.test(parsed.hostname))
      reasons.push(
        "The host is an IP address; this does not identify an organization."
      );
    if (parsed.hostname.includes("xn--"))
      reasons.push(
        "The hostname uses internationalized encoding. Check its spelling carefully."
      );
    return {
      availability: "partial",
      message: reasons.length ? reasons.join(" ") : "No significant risk observed in the local URL checks completed. Page content and identity were not verified.",
      evidence: reasons.map((description, i) => ({
        id: `local-${i}`,
        title: "Local URL observation",
        description
      })),
      quick: {
        tier: reasons.length ? "MEDIUM" : "UNKNOWN",
        score: null,
        deep_required: true
      }
    };
  }
  function cleanObservations(value) {
    if (!value || typeof value !== "object") return;
    const v = value;
    if (v.consent !== true) return;
    const allowed = [
      "password",
      "email",
      "otp",
      "card",
      "phone",
      "address",
      "banking"
    ];
    return {
      consent: true,
      fields: Array.isArray(v.fields) ? v.fields.filter((x) => typeof x === "string" && allowed.includes(x)).slice(0, 7) : [],
      form_actions: Array.isArray(v.form_actions) ? [
        ...new Set(
          v.form_actions.map(originOnly).filter((x) => !!x)
        )
      ].slice(0, 12) : [],
      password_inputs: Math.max(
        0,
        Math.min(100, Math.floor(Number(v.password_inputs) || 0))
      ),
      forms: Math.max(0, Math.min(100, Math.floor(Number(v.forms) || 0))),
      frame_coverage: "top_frame_only"
    };
  }
  function cleanAction(value) {
    const v = value && typeof value === "object" ? value : {};
    const result = {};
    for (const key of ["form_action", "destination"]) {
      const url = originOnly(v[key]);
      if (url) result[key] = url;
    }
    if (v.is_executable === true) result.is_executable = true;
    if (Array.isArray(v.field_categories))
      result.field_categories = v.field_categories.filter(
        (x) => [
          "password",
          "email",
          "otp",
          "card",
          "phone",
          "address",
          "banking"
        ].includes(String(x))
      ).slice(0, 7);
    return result;
  }

  // src/connection.ts
  var service = define_SERVICE_default;
  var configured = !!service.api && (!service.id || service.id === chrome.runtime.id);
  var endpoints = (s) => s.manual ? {
    api: backendOrigin(s.backendUrl) || "",
    web: backendOrigin(s.dashboardUrl) || ""
  } : configured ? service : { api: "", web: "" };
  var encode = (bytes) => btoa(String.fromCharCode(...bytes)).split("+").join("-").split("/").join("_").replace(/=+$/, "");
  var nonce = () => encode(crypto.getRandomValues(new Uint8Array(32)));
  var load = async () => (await chrome.storage.session.get("auth")).auth;
  var epoch = 0;
  var renewing;
  var connecting = false;
  var approvalWindow;
  function isApprovalDocument(sender) {
    if (!approvalWindow || sender.id !== chrome.runtime.id || sender.frameId !== 0 || !sender.documentId || sender.url !== approvalWindow.url || sender.origin !== service.web)
      return false;
    approvalWindow.document ??= sender.documentId;
    return sender.documentId === approvalWindow.document;
  }
  var expired = "Account disconnected. Reconnect in Settings. Local checks still work.";
  var localOnly = {
    protectionMode: "local",
    cloudConsent: false,
    automaticNotifications: false
  };
  var resetSharing = () => chrome.storage.local.set(localOnly);
  async function effectiveSettings(s) {
    if (!s.cloudConsent || s.protectionMode === "local") return s;
    const auth = await load();
    return auth && auth.base === endpoints(s).api && (auth.until ?? auth.expires) > Date.now() ? s : { ...s, ...localOnly };
  }
  async function clearSession() {
    epoch++;
    await chrome.storage.session.remove("auth");
    await resetSharing();
  }
  async function request(base, name, body) {
    const response = await fetch(base + "/api/v1/browser/" + name, {
      method: "POST",
      credentials: "omit",
      redirect: "error",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      signal: AbortSignal.timeout(8e3),
      body: JSON.stringify({ ...body, extension_id: chrome.runtime.id })
    });
    if (!response.ok) {
      if (response.status === 401) throw new Error(expired);
      throw new Error("Account connection was declined or is unavailable.");
    }
    return (await response.json()).data;
  }
  async function save(data, start) {
    if (start !== epoch || data.audience !== chrome.runtime.id || data.scope !== "checks" || typeof data.access_token !== "string" || typeof data.refresh_token !== "string" || typeof data.expires_in !== "number" || typeof data.refresh_expires_in !== "number" || data.expires_in <= 0 || data.refresh_expires_in <= 0)
      throw Error(expired);
    const auth = {
      base: service.api,
      token: data.access_token,
      refresh: data.refresh_token,
      expires: Date.now() + Math.min(900, data.expires_in) * 1e3,
      until: Date.now() + Math.min(28800, data.refresh_expires_in) * 1e3
    };
    await chrome.storage.session.set({ auth });
    return auth;
  }
  function callback(value, redirect, state) {
    if (!value || value.split("#")[0] !== redirect)
      throw Error("Connection cancelled or invalid.");
    const params = new URLSearchParams(new URL(value).hash.slice(1));
    if (params.size !== 2 || params.get("state") !== state || !/^[\w-]{43}$/.test(params.get("code") || ""))
      throw Error("Connection cancelled or invalid.");
    return params.get("code");
  }
  async function connect() {
    if (connecting || !configured)
      throw Error("Disconnect the current account before connecting.");
    connecting = true;
    const start = epoch;
    try {
      if (await load()) throw Error("Disconnect before switching accounts.");
      await resetSharing();
      const redirect_uri = chrome.identity.getRedirectURL("connected");
      const state = nonce(), code_verifier = nonce();
      const code_challenge = encode(
        new Uint8Array(
          await crypto.subtle.digest(
            "SHA-256",
            new TextEncoder().encode(code_verifier)
          )
        )
      );
      const query = new URLSearchParams({
        extension_id: chrome.runtime.id,
        redirect_uri,
        state,
        code_challenge,
        code_challenge_method: "S256"
      });
      approvalWindow = { url: service.web + "/connect#" + query.toString() };
      const value = await chrome.identity.launchWebAuthFlow({
        url: approvalWindow.url,
        interactive: true
      }).catch(() => void 0);
      approvalWindow = void 0;
      const code = callback(value, redirect_uri, state);
      if (start !== epoch) throw Error(expired);
      await save(
        await request(service.api, "exchange", {
          redirect_uri,
          state,
          code_verifier,
          code
        }),
        start
      );
      return {
        availability: "connected",
        message: "Connected. Choose cloud checks below if you want to share observations."
      };
    } finally {
      approvalWindow = void 0;
      connecting = false;
    }
  }
  async function session(base, force = false) {
    const start = epoch;
    const auth = await load();
    if (!auth || auth.base !== base || start !== epoch) throw Error(expired);
    if (!force && auth.expires > Date.now() + 15e3) return auth;
    if (!auth.refresh || auth.base !== service.api || !configured || (auth.until || 0) <= Date.now()) {
      await clearSession();
      throw Error(expired);
    }
    if (!renewing)
      renewing = request(base, "renew", { refresh_token: auth.refresh }).then((data) => save(data, start)).catch(async (error) => {
        if (start === epoch && error.message === expired) await clearSession();
        throw error;
      }).finally(() => {
        renewing = void 0;
      });
    return renewing;
  }
  async function disconnect(s) {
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
          signal: AbortSignal.timeout(8e3),
          headers: { Authorization: "Bearer " + auth.token }
        });
        if (!res.ok) throw Error();
      }
      return "Disconnected. Local checks are available.";
    } catch {
      return "Disconnected locally. Revoke browser connections in your account when online.";
    }
  }

  // src/background.ts
  var pending = /* @__PURE__ */ new Set();
  var generation = 0;
  var actions = /* @__PURE__ */ new Set([
    "password_focused",
    "card_focused",
    "otp_focused",
    "banking_focused",
    "form_focused",
    "form_submit",
    "download_attempt"
  ]);
  var settings = async () => effectiveSettings({
    ...defaults,
    ...await chrome.storage.local.get(defaults)
  });
  var unavailable = (message = "Protection unavailable. No safety conclusion can be made.") => ({
    availability: "unavailable",
    message,
    requires_intervention: false
  });
  var reportKey = (tabId) => `report:${tabId}`;
  async function badge(tabId, result) {
    const s = await settings();
    if (!s.protectionEnabled) return;
    const risk = String(
      result.report?.digital_trust_profile?.trust_state || result.quick?.tier || "UNKNOWN"
    );
    await chrome.action.setBadgeText({
      tabId,
      text: result.availability === "unavailable" ? "?" : ["HIGH", "HIGH_RISK", "STOP"].includes(risk) ? "!" : s.showLowRisk ? "\u2026" : ""
    });
    await chrome.action.setBadgeBackgroundColor({
      tabId,
      color: ["HIGH", "HIGH_RISK", "STOP"].includes(risk) ? "#b91c1c" : "#8a5c12"
    });
  }
  async function api(path, body, pairing = false) {
    const start = generation;
    const s = await settings();
    const base = endpoints(s).api;
    if (!pairing && (!s.protectionEnabled || !s.cloudConsent || s.protectionMode === "local"))
      throw new Error("Cloud protection is paused or not consented.");
    if (!base)
      throw new Error("Account connection is unavailable in this build.");
    const auth = pairing ? void 0 : await session(base);
    const controller = new AbortController();
    pending.add(controller);
    const timer = setTimeout(() => controller.abort(), 8e3);
    try {
      if (start !== generation) throw new Error("Protection settings changed.");
      const send = (token) => fetch(`${base}${path}`, {
        method: body === void 0 ? "GET" : "POST",
        headers: {
          "Content-Type": "application/json",
          ...!pairing ? { Authorization: `Bearer ${token}` } : {}
        },
        body: body === void 0 ? void 0 : JSON.stringify(body),
        credentials: "omit",
        redirect: "error",
        signal: controller.signal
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
          response.status === 401 ? "Reconnect in Settings. Local checks still work." : `Analysis service returned ${response.status}.`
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
  async function validTab(tabId, url, documentId) {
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
  async function inspect(tabId, exactUrl, deep = false, observations, documentId) {
    const start = generation;
    const s = await settings();
    const url = originOnly(exactUrl);
    if (!s.protectionEnabled)
      return { availability: "paused", message: "Protection paused." };
    if (!url || excluded(url, s))
      return {
        availability: "excluded",
        message: "This page is unsupported or temporarily excluded."
      };
    let result = localCheck(url);
    if (s.protectionMode !== "local" && s.cloudConsent) {
      if (start !== generation || !await validTab(tabId, exactUrl, documentId))
        return unavailable("Page changed.");
      try {
        const obs = cleanObservations(observations);
        const quick = await api("/api/v1/quick-check", {
          url,
          context: obs ? { observations: obs } : {}
        });
        result = {
          availability: "partial",
          message: "URL check completed. Redacted paths and queries and unobserved content limit coverage.",
          quick
        };
        if (start !== generation || !await validTab(tabId, exactUrl, documentId))
          throw Error("Page changed.");
        if (deep || s.protectionMode === "deep" && quick.deep_required) {
          const job = await api("/api/v1/investigations", {
            url,
            context: obs ? { observations: obs } : {}
          });
          const deadline = Date.now() + 3e4;
          while (Date.now() < deadline) {
            if (start !== generation || !await validTab(tabId, exactUrl, documentId))
              throw new Error("Page or settings changed.");
            const report = await api(
              `/api/v1/investigations/${encodeURIComponent(String(job.id))}`
            );
            if (report.status === "COMPLETED") {
              result = {
                availability: "partial",
                message: String(
                  report.recommendation || "Review the completed checks and their limitations."
                ),
                report
              };
              break;
            }
            if (["FAILED", "CANCELLED"].includes(String(report.status)))
              throw new Error(
                `Investigation ${String(report.status).toLowerCase()}.`
              );
            await new Promise((resolve) => setTimeout(resolve, 750));
          }
          if (!result.report)
            throw new Error(
              "Investigation still pending; open history in the dashboard."
            );
        }
      } catch (error) {
        const local = localCheck(url);
        result = {
          ...unavailable(),
          message: (error instanceof TypeError ? "Cloud check offline." : error instanceof Error ? error.message : "Cloud check unavailable.") + " Local check \xB7 " + local.message,
          evidence: local.evidence
        };
      }
    }
    if (start === generation && await validTab(tabId, exactUrl, documentId)) {
      await chrome.storage.session.set({
        [reportKey(tabId)]: {
          value: result,
          origin: url,
          documentId,
          expires: Date.now() + 6e4,
          version: VERSION
        }
      });
      await badge(tabId, result);
      await chrome.tabs.sendMessage(
        tabId,
        {
          type: "assessment",
          url: exactUrl,
          result: { availability: result.availability }
        },
        { frameId: 0 }
      ).catch(() => {
      });
      if (chrome.notifications && s.automaticNotifications && result.report && ["HIGH", "CRITICAL"].includes(String(result.report.classification)))
        chrome.notifications.create(`m-phish-${tabId}`, {
          type: "basic",
          iconUrl: "icons/icon128.png",
          title: "M-PHISH: review this page",
          message: String(
            result.report.recommendation || "Review the observed evidence."
          ).slice(0, 300)
        });
    } else
      return {
        availability: "stale",
        message: "The page changed. Run a new check."
      };
    return result;
  }
  function trustedPage(sender) {
    return sender.id === chrome.runtime.id && (sender.frameId === void 0 || sender.frameId === 0) && !!sender.url && ["popup.html", "options.html"].some(
      (page) => sender.url === chrome.runtime.getURL(page)
    );
  }
  async function handle(message, sender) {
    if (sender.id !== chrome.runtime.id) return unavailable("Invalid sender.");
    if (message.type === "approval-document")
      return { approval: isApprovalDocument(sender) };
    if (trustedPage(sender)) {
      if (message.type === "connect") return connect();
      if (message.type === "pair" && (await settings()).manual) {
        if (typeof message.code !== "string" || message.code.length > 256)
          return unavailable("Invalid pairing code.");
        const data = await api(
          "/api/v1/auth/pair/exchange",
          { code: message.code, extension_id: chrome.runtime.id },
          true
        );
        const s2 = await settings();
        if (typeof data.access_token !== "string" || typeof data.expires_in !== "number")
          throw new Error("Invalid pairing response.");
        await chrome.storage.session.set({
          auth: {
            token: data.access_token,
            base: backendOrigin(s2.backendUrl),
            expires: Date.now() + Math.min(data.expires_in, 1800) * 1e3
          }
        });
        return {
          availability: "paired",
          message: "Paired for up to 30 minutes. Browser restart clears this pairing."
        };
      }
      if (message.type === "logout") {
        const s2 = await settings();
        await invalidate();
        return { availability: "unpaired", message: await disconnect(s2) };
      }
      if (message.type === "inspect" && Number.isInteger(message.tabId)) {
        const tab = await chrome.tabs.get(Number(message.tabId));
        if (!tab.url) return unavailable();
        const documentId = (await chrome.webNavigation.getFrame({ tabId: tab.id, frameId: 0 }))?.documentId;
        if (!documentId) return unavailable("Reload the website and try again.");
        return inspect(
          Number(message.tabId),
          tab.url,
          message.deep === true,
          void 0,
          documentId
        );
      }
      if (message.type === "status" && Number.isInteger(message.tabId)) {
        const tab = await chrome.tabs.get(Number(message.tabId));
        const saved = (await chrome.storage.session.get(reportKey(Number(message.tabId))))[reportKey(Number(message.tabId))];
        if (!(await settings()).protectionEnabled)
          return { availability: "paused", message: "Protection paused." };
        if (tab.url && saved?.origin === originOnly(tab.url) && saved.documentId && saved.expires > Date.now() && saved.version === VERSION && await validTab(Number(message.tabId), tab.url, saved.documentId))
          return saved.value;
        return {
          availability: "unknown",
          message: "No current assessment. Run a check to begin."
        };
      }
      return unavailable("Unsupported extension command.");
    }
    const s = await settings();
    if (!s.protectionEnabled)
      return { availability: "paused", message: "Protection paused." };
    if (sender.frameId !== 0 || sender.tab?.id === void 0 || typeof sender.url !== "string" || message.url !== sender.url || !originOnly(sender.url) || !await validTab(sender.tab.id, sender.url, sender.documentId))
      return unavailable("Page context changed or is unsupported.");
    if (excluded(sender.url, s))
      return {
        availability: "excluded",
        message: "Origin temporarily excluded."
      };
    if (message.type === "review" && sender.documentId) {
      await chrome.tabs.create({
        url: chrome.runtime.getURL("popup.html") + "?review=" + sender.tab.id + "&doc=" + encodeURIComponent(sender.documentId)
      });
      return { availability: "pending" };
    }
    if (message.type === "observations")
      return inspect(
        sender.tab.id,
        sender.url,
        false,
        message.observations,
        sender.documentId
      );
    if (message.type !== "interaction-event" || !actions.has(String(message.action_type)))
      return unavailable("Unsupported interaction.");
    if (s.protectionMode === "local" || !s.cloudConsent) {
      const details = cleanAction(message.action_details);
      const target = details.form_action || details.destination;
      const messageText = details.is_executable ? "This file type can run software. Its contents have not been scanned. Only continue if you expected the file." : !target ? "We could not determine where the form sends your details." : String(target).startsWith("http:") ? "This form sends details over an unencrypted connection. Avoid sharing sensitive details." : target !== originOnly(sender.url) ? "This form sends details to a different website. It may be a service provider. Check that you recognize the recipient." : "This form requests sensitive details. We could not verify who runs this site. Check the address before continuing.";
      return {
        ...localCheck(sender.url),
        requires_intervention: true,
        message: messageText
      };
    }
    const start = generation;
    try {
      const data = await api("/api/v1/dynamic-trust/evaluate", {
        url: originOnly(sender.url),
        action_type: message.action_type,
        action_details: cleanAction(message.action_details),
        context: { observations: cleanObservations(message.observations) }
      });
      if (start !== generation || !await validTab(sender.tab.id, sender.url, sender.documentId))
        return {
          availability: "stale",
          message: "Page changed; assessment discarded."
        };
      return {
        availability: "partial",
        message: String(
          data.intervention_modal?.message || "Review the observed interaction."
        ),
        requires_intervention: data.requires_intervention === true
      };
    } catch (error) {
      return unavailable(error instanceof Error ? error.message : void 0);
    }
  }
  chrome.runtime.onMessage.addListener((message, sender, reply) => {
    if (!message || typeof message !== "object") return;
    handle(message, sender).then(reply).catch(
      (error) => reply(unavailable(error instanceof Error ? error.message : void 0))
    );
    return true;
  });
  async function invalidate(auth = false) {
    generation++;
    for (const controller of pending) controller.abort();
    pending.clear();
    const all = await chrome.storage.session.get(null);
    await chrome.storage.session.remove(
      Object.keys(all).filter((x) => auth || x.startsWith("report:"))
    );
    for (const tab of await chrome.tabs.query({})) {
      if (tab.id === void 0) continue;
      await chrome.action.setBadgeText({ tabId: tab.id, text: "" }).catch(() => {
      });
      chrome.tabs.sendMessage(tab.id, { type: "settings-changed" }).catch(() => {
      });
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
  async function navigation(details) {
    if (details.frameId !== 0) return;
    await chrome.storage.session.remove(reportKey(details.tabId));
    chrome.tabs.sendMessage(details.tabId, { type: "navigation" }, { frameId: 0 }).catch(() => {
    });
    await chrome.action.setBadgeText({ tabId: details.tabId, text: "" });
    if (originOnly(details.url))
      void inspect(
        details.tabId,
        details.url,
        false,
        void 0,
        details.documentId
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
    const current = await chrome.storage.local.get(defaults);
    if (details.reason === "install" || details.reason === "update")
      await chrome.storage.local.set({
        ...defaults,
        ...current,
        protectionEnabled: details.reason === "install" ? false : current.protectionEnabled,
        protectionMode: "local",
        cloudConsent: false,
        manual: false,
        automaticNotifications: false
      });
    await chrome.storage.session.setAccessLevel({
      accessLevel: "TRUSTED_CONTEXTS"
    });
    if (details.reason === "install") chrome.runtime.openOptionsPage();
  });
})();
