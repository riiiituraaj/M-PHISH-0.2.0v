"use strict";
(() => {
  // <define:__SERVICE__>
  var define_SERVICE_default = { api: "http://localhost:18080", web: "http://localhost:18301", id: "" };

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
  function excluded(url, settings) {
    const origin = originOnly(url);
    return settings.exclusions.some(
      (x) => `${x.origin}/` === origin && x.expires > Date.now()
    );
  }
  function escapeHtml(value) {
    return String(value ?? "").replace(
      /[&<>"']/g,
      (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
    );
  }

  // src/content.ts
  var prefs = { ...defaults, protectionEnabled: false };
  var waiting;
  var epoch = 0;
  var currentUrl = location.href;
  var initialPage = location.href;
  function ownLogin(form, submitter) {
    return window === window.top && location.origin === define_SERVICE_default.web && location.pathname === "/connect" && !!location.hash && initialPage === location.href && form.action === initialPage && form.target === "" && !submitter?.hasAttribute("formaction") && !submitter?.hasAttribute("formmethod") && !submitter?.hasAttribute("formtarget") && !submitter?.hasAttribute("formenctype");
  }
  var warning = null;
  var pendingAction = false;
  var lastFingerprint = "";
  var lastObservationAt = 0;
  var bypassForms = /* @__PURE__ */ new WeakSet();
  var bypassLinks = /* @__PURE__ */ new WeakSet();
  var focused = /* @__PURE__ */ new Map();
  var enabled = () => prefs.protectionEnabled && !excluded(location.href, prefs);
  async function refresh() {
    prefs = {
      ...defaults,
      ...await chrome.storage.local.get(defaults)
    };
    epoch++;
    waiting = void 0;
    warning?.remove();
    warning = null;
    pendingAction = false;
    focused.clear();
    lastFingerprint = "";
  }
  void refresh();
  chrome.storage.onChanged.addListener((_changes, area) => {
    if (area === "local") void refresh();
  });
  chrome.runtime.onMessage.addListener((message, sender) => {
    if (sender.id !== chrome.runtime.id) return;
    if (message.type === "settings-changed" || message.type === "navigation")
      void refresh();
    if (message.type === "assessment" && enabled() && message.url === location.href) {
      document.documentElement.dataset.mPhishAvailability = message.result.availability;
    }
  });
  function category(input) {
    const type = (input.getAttribute("type") || "").toLowerCase();
    const hint = [
      input.getAttribute("name"),
      input.getAttribute("autocomplete"),
      input.getAttribute("id")
    ].filter(Boolean).join(" ").toLowerCase().slice(0, 200);
    if (type === "password") return "password";
    if (/one-time-code|\botp\b/.test(hint)) return "otp";
    if (/cc-number|cc-csc|cc-exp|card|cvv|cvc/.test(hint)) return "card";
    if (/bank|routing|\bupi\b|iban/.test(hint)) return "banking";
    if (type === "email" || /email/.test(hint)) return "email";
    if (type === "tel" || /tel|phone/.test(hint)) return "phone";
    if (/address|postal/.test(hint)) return "address";
    return null;
  }
  function snapshot() {
    const inputs = [...document.querySelectorAll("input,select,textarea")].slice(
      0,
      100
    );
    const forms = [...document.forms].slice(0, 12);
    const fields = [
      ...new Set(inputs.map(category).filter((x) => !!x))
    ];
    const form_actions = [
      ...new Set(
        forms.map((form) => originOnly(form.action || location.href)).filter((x) => !!x)
      )
    ];
    return {
      consent: true,
      fields,
      form_actions,
      password_inputs: inputs.filter(
        (x) => x.getAttribute("type")?.toLowerCase() === "password"
      ).length,
      forms: forms.length,
      frame_coverage: "top_frame_only"
    };
  }
  async function send(action, details) {
    if (!enabled())
      return { availability: "paused", message: "Protection paused." };
    try {
      return await chrome.runtime.sendMessage({
        type: "interaction-event",
        url: location.href,
        action_type: action,
        action_details: details,
        observations: prefs.cloudConsent ? snapshot() : void 0
      });
    } catch {
      return {
        availability: "unavailable",
        message: "Protection unavailable. The extension could not complete this check."
      };
    }
  }
  function dismiss() {
    epoch++;
    waiting = void 0;
    pendingAction = false;
    warning?.remove();
    warning = null;
  }
  chrome.runtime.onMessage.addListener((message, sender, reply) => {
    if (sender.id !== chrome.runtime.id || !sender.url || sender.url.split("?")[0] !== chrome.runtime.getURL("popup.html"))
      return;
    const current = waiting;
    if (!current || current.url !== location.href || !enabled() || current.info.until < Date.now()) {
      if (current) dismiss();
      reply(null);
      return;
    }
    if (message.type === "pending") {
      reply(current.info);
      return;
    }
    if (message.id !== current.info.id || !["continue", "cancel"].includes(message.type))
      return;
    dismiss();
    if (message.type === "continue") current.resume();
    reply(true);
  });
  function show(result, context, review = false) {
    warning?.remove();
    const root = document.createElement("div");
    root.id = "m-phish-shield-root";
    warning = root;
    const shadow = root.attachShadow({ mode: "open" });
    shadow.innerHTML = `<style>:host{all:initial;position:fixed;z-index:2147483647;inset:auto 16px 16px auto;color:#f6f8ff;font:15px/1.5 system-ui}section{width:min(350px,calc(100vw - 76px));background:#111827;border:2px solid #f6c480;border-radius:16px;padding:20px;box-shadow:0 12px 44px #142e3233;overflow-wrap:anywhere}h2{font-size:18px;margin:0}button{font:inherit;font-weight:600;padding:9px 12px;border:0;border-radius:8px;cursor:pointer;background:#263951;color:#eaf5ff}#review{background:#a3dfff;color:#081529;margin:6px}button:focus-visible{outline:3px solid #2563eb;outline-offset:3px}</style>
    <section role="alert" aria-labelledby="title"><h2 id="title">${pendingAction ? "Action paused" : "M-PHISH X"}</h2>
    <p>${escapeHtml(result.message)}</p>${context.destination ? `<p>Recipient \xB7 <strong>${escapeHtml(context.destination)}</strong></p>` : ""}
    <button id="cancel" type="button">${pendingAction ? "Cancel action" : "Dismiss"}</button>
    ${review ? '<button id="review" type="button">Review action</button><p>Only the extension can continue this action. You can also open it from your toolbar.</p>' : ""}</section>`;
    (document.body || document.documentElement).appendChild(root);
    shadow.getElementById("cancel").onclick = dismiss;
    shadow.getElementById("review")?.addEventListener("click", (e) => {
      if (e.isTrusted && waiting && root === warning)
        void chrome.runtime.sendMessage({ type: "review", url: location.href });
    });
    shadow.addEventListener("keydown", (e) => {
      if (e.key === "Escape") dismiss();
    });
    if (review) shadow.getElementById("cancel").focus();
  }
  async function pause(action, details, resume, checkApproval = false) {
    if (pendingAction) return;
    pendingAction = true;
    const start = ++epoch, url = location.href;
    if (checkApproval) {
      const reply = await chrome.runtime.sendMessage({ type: "approval-document" }).catch(() => void 0);
      if (start !== epoch || !pendingAction || url !== location.href) return;
      if (reply?.approval === true) {
        dismiss();
        resume();
        return;
      }
    }
    const destination = originOnly(details.form_action || details.destination);
    show(
      { availability: "pending", message: "Checking where this action leads\u2026" },
      {}
    );
    const result = await send(action, details);
    if (start !== epoch || !pendingAction) return;
    if (!enabled() || location.href !== url || ["stale", "paused", "excluded"].includes(result.availability)) {
      dismiss();
      return;
    }
    const info = {
      id: Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-"),
      origin: originOnly(url),
      destination,
      fields: details.field_categories || [],
      message: result.message,
      until: Date.now() + 6e4
    };
    waiting = { info, url, resume };
    setTimeout(() => {
      if (waiting?.info === info) dismiss();
    }, 6e4);
    show(result, { destination: destination || void 0 }, true);
  }
  window.addEventListener("pagehide", dismiss);
  document.addEventListener(
    "submit",
    (event) => {
      if (!enabled() || !(event.target instanceof HTMLFormElement)) return;
      const form = event.target;
      if (bypassForms.delete(form)) return;
      const categories = () => [
        ...new Set(
          Array.from(form.elements).map(category).filter((x) => !!x)
        )
      ].sort();
      const fields = categories();
      if (!fields.some((x) => ["password", "otp", "card", "banking"].includes(x)))
        return;
      event.preventDefault();
      event.stopImmediatePropagation();
      const submitter = event.submitter;
      const signature = () => JSON.stringify([
        submitter?.hasAttribute("formaction") ? submitter.formAction : form.action,
        submitter?.getAttribute("formmethod") ?? form.method,
        submitter?.getAttribute("formtarget") ?? form.target,
        submitter?.getAttribute("formenctype") ?? form.enctype,
        categories()
      ]);
      const before = signature();
      const destination = originOnly(JSON.parse(before)[0]);
      void pause(
        "form_submit",
        { form_action: destination, field_categories: fields },
        () => {
          if (!destination || !form.isConnected || submitter && (!submitter.isConnected || submitter.form !== form) || signature() !== before)
            return;
          bypassForms.add(form);
          try {
            form.requestSubmit(
              submitter && submitter.isConnected ? submitter : void 0
            );
          } finally {
            bypassForms.delete(form);
          }
        },
        event.isTrusted && ownLogin(form, submitter) && fields.join(",") === "email,password"
      );
    },
    true
  );
  document.addEventListener(
    "click",
    (event) => {
      if (!enabled() || !(event.target instanceof Element)) return;
      const link = event.target.closest("a");
      if (!(link instanceof HTMLAnchorElement)) return;
      if (bypassLinks.delete(link)) return;
      let executable = false;
      try {
        executable = /\.(exe|msi|bat|cmd|ps1|vbs|scr|apk|dmg|pkg)$/i.test(
          new URL(link.href).pathname
        );
      } catch {
        return;
      }
      if (!executable) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      const exact = link.href;
      void pause(
        "download_attempt",
        { destination: originOnly(exact), is_executable: true },
        () => {
          if (link.isConnected && link.href === exact) {
            bypassLinks.add(link);
            try {
              link.click();
            } finally {
              bypassLinks.delete(link);
            }
          }
        }
      );
    },
    true
  );
  document.addEventListener(
    "focusin",
    (event) => {
      if (!enabled() || !prefs.cloudConsent || prefs.protectionMode === "local" || !(event.target instanceof Element))
        return;
      const field = category(event.target);
      if (!field || !["password", "otp", "card", "banking"].includes(field))
        return;
      const form = event.target.closest("form");
      const destination = originOnly(form?.action || location.href);
      const key = `${field}:${destination}`;
      if (Date.now() - (focused.get(key) || 0) < 6e4) return;
      focused.set(key, Date.now());
      const start = epoch;
      const url = location.href;
      void send(`${field}_focused`, {
        form_action: destination,
        field_categories: [field]
      }).then((result) => {
        if (enabled() && epoch === start && url === location.href && result.requires_intervention && !pendingAction)
          show(result, {
            destination: destination || void 0,
            fields: [field]
          });
      });
    },
    true
  );
  setInterval(() => {
    if (location.href !== currentUrl) {
      currentUrl = location.href;
      epoch++;
      waiting = void 0;
      warning?.remove();
      warning = null;
      pendingAction = false;
      focused.clear();
      lastFingerprint = "";
    }
    if (!enabled() || !prefs.cloudConsent || prefs.protectionMode === "local" || Date.now() - lastObservationAt < 15e3)
      return;
    const observations = snapshot();
    const fingerprint = JSON.stringify(observations);
    if (lastFingerprint === fingerprint) return;
    lastFingerprint = fingerprint;
    lastObservationAt = Date.now();
    chrome.runtime.sendMessage({ type: "observations", url: location.href, observations }).catch(() => {
    });
  }, 2e3);
})();
