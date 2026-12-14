"use strict";
(() => {
  // <define:__SERVICE__>
  var define_SERVICE_default = { api: "http://localhost:8000", web: "http://localhost:3000", id: "" };

  // src/policy.ts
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
  function escapeHtml(value) {
    return String(value ?? "").replace(
      /[&<>"']/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
    );
  }

  // src/connection.ts
  var service = define_SERVICE_default;
  var configured = !!service.api && (!service.id || service.id === chrome.runtime.id);
  var endpoints = (s) => s.manual ? {
    api: backendOrigin(s.backendUrl) || "",
    web: backendOrigin(s.dashboardUrl) || ""
  } : configured ? service : { api: "", web: "" };
  var load = async () => (await chrome.storage.session.get("auth")).auth;
  var localOnly = {
    protectionMode: "local",
    cloudConsent: false,
    automaticNotifications: false
  };
  async function effectiveSettings(s) {
    if (!s.cloudConsent || s.protectionMode === "local") return s;
    const auth = await load();
    return auth && auth.base === endpoints(s).api && (auth.until ?? auth.expires) > Date.now() ? s : { ...s, ...localOnly };
  }

  // src/popup.ts
  var root = document.getElementById("app");
  var query = new URLSearchParams(location.search);
  var tabId;
  var address = "";
  var doc = "";
  var seq = 0;
  var prefs = { ...defaults };
  var header = '<header><img alt="" width="28" height="28" src="icons/icon32.png"> M-PHISH X <button class="link" id="settings">Settings</button></header>';
  function settings() {
    document.getElementById("settings").onclick = () => chrome.runtime.openOptionsPage();
  }
  var linked = false;
  function render(result) {
    const report = result.report;
    const reasons = report?.evidence || result.evidence || [];
    const cloud = prefs.cloudConsent && prefs.protectionMode !== "local";
    const state = !prefs.protectionEnabled ? "Protection paused" : cloud ? "Cloud checks enabled" : "Local protection is on";
    const warning = ["HIGH", "MEDIUM", "CRITICAL"].includes(
      String(report?.classification || result.quick?.tier)
    );
    const title = !prefs.protectionEnabled ? "Checks are off" : result.availability === "pending" ? "Checking\u2026" : result.availability === "unavailable" ? "Check unavailable" : result.availability === "excluded" ? "Checks skipped" : warning ? "Review recommended" : report?.classification === "LOW" ? "No specific concern detected" : "Not enough information";
    const canCheck = prefs.protectionEnabled && tabId !== void 0 && !excluded(address, prefs);
    root.innerHTML = `<main class="popup">${header}<p class="state">${state}</p>
    <small>Current website</small><strong class="host">${escapeHtml(address || "No supported website")}</strong>
    <h1>${title}</h1><p role="status">${escapeHtml(!prefs.protectionEnabled ? "Resume protection to check this page." : result.message)}</p>
    ${canCheck ? `<button id="check" ${result.availability === "pending" ? "disabled" : ""}>Check this website</button>
    ${cloud ? `<button class="quiet" id="deep" ${result.availability === "pending" ? "disabled" : ""}>Request investigation</button>` : ""}` : ""}
    ${report?.id && endpoints(prefs).web ? '<button id="report" class="quiet">View full report</button>' : ""}
    ${prefs.explanationLevel !== "simple" && canCheck ? `<details><summary>What was checked</summary>
    ${reasons.slice(0, 6).map(
      (e) => `<p><strong>${escapeHtml(e.title)}</strong> ${escapeHtml(e.description)}${prefs.explanationLevel === "technical" ? " \xB7 " + escapeHtml(e.id) : ""}</p>`
    ).join("")}
    <p>Address checks omit private paths and queries. They cannot verify the owner or every action on the page.</p></details>` : ""}
    ${canCheck && result.availability !== "pending" ? `<details><summary>Recent activity</summary><p>${result.availability === "unknown" ? "No current check in this tab." : "Latest check in this tab \xB7 " + escapeHtml(result.message)}</p><p>Only the current tab\u2019s latest result is shown. Other visits aren\u2019t listed.</p></details>` : ""}
    ${configured && !linked && !prefs.manual ? '<button class="quiet" id="connect">Connect account</button><small>Open settings to approve private investigations.</small>' : ""}
    <button class="link" id="toggle">${prefs.protectionEnabled ? "Pause" : "Resume"} protection</button></main>`;
    settings();
    document.getElementById("connect")?.addEventListener("click", () => chrome.runtime.openOptionsPage());
    document.getElementById("toggle").onclick = async () => {
      await chrome.storage.local.set({
        protectionEnabled: !prefs.protectionEnabled
      });
    };
    for (const id of ["check", "deep"])
      document.getElementById(id)?.addEventListener("click", () => void inspect(id === "deep"));
    document.getElementById("report")?.addEventListener(
      "click",
      () => chrome.tabs.create({
        url: endpoints(prefs).web + "/investigations/" + encodeURIComponent(String(report?.id))
      })
    );
  }
  async function inspect(deep) {
    const run = ++seq;
    render({ availability: "pending", message: "Waiting for your check." });
    const result = await chrome.runtime.sendMessage({ type: "inspect", tabId, deep }).catch(() => ({
      availability: "unavailable",
      message: "Could not finish this check."
    }));
    if (run === seq) render(result);
  }
  async function review() {
    if (tabId === void 0 || !doc) return false;
    const send = (type, id) => chrome.tabs.sendMessage(tabId, { type, id }, { documentId: doc }).catch(() => null);
    const info = await send("pending");
    if (!info || info.until <= Date.now() || info.origin !== address)
      return false;
    root.innerHTML = `<main class="popup warning">${header}<p class="state">Action paused</p><h1>Review before continuing</h1>
    <p>${escapeHtml(info.message)}</p><small>From</small><strong class="host">${escapeHtml(info.origin)}</strong>
    <small>To</small><strong class="host">${escapeHtml(info.destination || "Unknown recipient")}</strong>
    <p>${info.fields.length ? "Requested information \xB7 " + escapeHtml(info.fields.join(", ")) : "Software download"}</p>
    <button id="cancel">Cancel action</button>${info.destination ? '<button class="quiet" id="continue">Continue once</button>' : ""}
    <p>Only this action can continue. Other ways the site shares data may go unseen.</p></main>`;
    settings();
    for (const id of ["cancel", "continue"])
      document.getElementById(id)?.addEventListener(
        "click",
        async (e) => {
          if (!e.isTrusted) return;
          const done = await send(id, info.id);
          root.textContent = done ? id === "cancel" ? "Action cancelled." : "Review complete. Return to the website." : "This request is no longer current.";
        },
        { once: false }
      );
    return true;
  }
  async function init() {
    const run = ++seq;
    prefs = await effectiveSettings({
      ...defaults,
      ...await chrome.storage.local.get(defaults)
    });
    const { auth } = await chrome.storage.session.get("auth");
    linked = !!auth && auth.base === endpoints(prefs).api && (auth.until || auth.expires) > Date.now();
    const dedicated = query.has("review");
    const tab = dedicated ? await chrome.tabs.get(Number(query.get("review"))).catch(() => void 0) : (await chrome.tabs.query({ active: true, currentWindow: true }))[0];
    address = originOnly(tab?.url) || "";
    tabId = address ? tab?.id : void 0;
    doc = tabId === void 0 ? "" : (await chrome.webNavigation.getFrame({ tabId, frameId: 0 }))?.documentId || "";
    if (run !== seq) return;
    if (prefs.protectionEnabled && (!dedicated || query.get("doc") === doc) && await review())
      return;
    if (dedicated) {
      root.textContent = "This request is no longer current.";
      return;
    }
    const result = tabId === void 0 ? { availability: "unknown", message: "Open a website to run a check." } : await chrome.runtime.sendMessage({ type: "status", tabId });
    if (run === seq) render(result);
  }
  chrome.storage.onChanged.addListener((_changes, area) => {
    if (area === "local" || area === "session" && _changes.auth) void init();
  });
  void init();
})();
