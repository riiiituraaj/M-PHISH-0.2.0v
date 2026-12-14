const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");
function runtime(overrides = {}) {
  const listeners = {};
  const event = (name) => ({
    addListener: (fn) => {
      listeners[name] = fn;
    },
  });
  const data = {
    protectionEnabled: true,
    protectionMode: "standard",
    cloudConsent: true,
    manual: true,
    backendUrl: "https://api.test",
    exclusions: [],
    ...overrides,
  };
  const session = {
    auth: {
      token: "test-session",
      base: "https://api.test",
      expires: Date.now() + 60000,
    },
  };
  const sent = [];
  const fetched = [];
  const storage = (values) => ({
    get: async (keys) =>
      typeof keys === "string"
        ? { [keys]: values[keys] }
        : {
            ...(typeof keys === "object" && !Array.isArray(keys) ? keys : {}),
            ...values,
          },
    set: async (x) => Object.assign(values, x),
    remove: async (keys) => {
      for (const key of typeof keys === "string" ? [keys] : keys)
        delete values[key];
    },
    setAccessLevel: async () => {},
  });
  const chrome = {
    runtime: {
      id: "a".repeat(32),
      getURL: (path) => "chrome-extension://" + "a".repeat(32) + "/" + path,
      onMessage: event("message"),
      onInstalled: event("install"),
      onStartup: event("startup"),
      openOptionsPage: () => {},
    },
    storage: {
      local: storage(data),
      session: storage(session),
      onChanged: event("settings"),
    },
    tabs: {
      get: async () => ({
        id: 1,
        url: "https://page.test/private?token=hidden",
      }),
      query: async () => [{ id: 1 }],
      sendMessage: async (...a) => sent.push(a),
      onRemoved: event("remove"),
    },
    webNavigation: {
      getFrame: async () => ({ documentId: "doc" }),
      onCommitted: event("navigate"),
      onHistoryStateUpdated: event("spa"),
      onReferenceFragmentUpdated: event("fragment"),
    },
    action: {
      setBadgeText: async () => {},
      setBadgeBackgroundColor: async () => {},
    },
    notifications: { create: () => {}, clear: () => {} },
  };
  const code = require("esbuild").buildSync({
    entryPoints: [path.join(__dirname, "../src/background.ts")],
    bundle: true,
    write: false,
    format: "iife",
    define: {
      __DEV__: "true",
      __SERVICE__: JSON.stringify({
        api: "http://localhost:8000",
        web: "http://localhost:3000",
        id: "",
      }),
    },
  }).outputFiles[0].text;
  const context = {
    chrome,
    exports: {},
    URL,
    Date,
    Set,
    Error,
    AbortController,
    setTimeout,
    clearTimeout,
    fetch: async (url, options) => {
      fetched.push({ url, options });
      if (overrides.fail) throw new Error("Network unavailable");
      return {
        ok: true,
        status: 200,
        json: async () => ({
          success: true,
          data: {
            requires_intervention: true,
            intervention_modal: { message: "Observed destination differs." },
          },
        }),
      };
    },
  };
  vm.runInNewContext(code, context);
  const sender = {
    id: chrome.runtime.id,
    tab: { id: 1 },
    url: "https://page.test/private?token=hidden",
    frameId: 0,
    documentId: "doc",
  };
  const message = {
    type: "interaction-event",
    url: sender.url,
    action_type: "password_focused",
    action_details: {
      form_action: "https://destination.test/secret?password=123",
      value: "credential-secret",
    },
    observations: {
      consent: true,
      fields: ["password"],
      form_actions: ["https://destination.test/secret?password=123"],
    },
  };
  return {
    context,
    chrome,
    code,
    fetched,
    sent,
    session,
    data,
    listeners,
    sender,
    message,
    send: (m = message, s = sender) =>
      new Promise((resolve) => listeners.message(m, s, resolve)),
  };
}
test("paused protection blocks interaction requests and outbound traffic", async () => {
  const r = runtime({ protectionEnabled: false });
  assert.equal((await r.send()).availability, "paused");
  assert.equal(r.fetched.length, 0);
});
test("local mode never contacts service and remains partial", async () => {
  const r = runtime({ protectionMode: "local" });
  assert.equal((await r.send()).availability, "partial");
  assert.equal(r.fetched.length, 0);
});
test("broker rejects wrong sender, frame, document and URL relationship", async () => {
  const r = runtime();
  for (const change of [
    { id: "b".repeat(32) },
    { frameId: 1 },
    { documentId: "old" },
    { url: "https://other.test/" },
  ]) {
    await r.send(r.message, { ...r.sender, ...change });
  }
  assert.equal(r.fetched.length, 0);
});
test("network failure explicitly reports unavailable without safety assertion", async () => {
  const r = runtime({ fail: true });
  const result = await r.send();
  assert.equal(result.availability, "unavailable");
  assert.equal(result.message, "Network unavailable");
});
test("payloads contain only allowed observations and redacted origins", async () => {
  const r = runtime();
  await r.send();
  assert.equal(r.fetched.length, 1);
  const body = r.fetched[0].options.body;
  for (const secret of [
    "hidden",
    "password=123",
    "credential-secret",
    "/private",
    "/secret",
  ])
    assert.equal(body.includes(secret), false);
  assert.equal(JSON.parse(body).url, "https://page.test/");
});
test("unknown interaction action never becomes an arbitrary network relay", async () => {
  const r = runtime();
  await r.send({
    ...r.message,
    action_type: "arbitrary-fetch",
    path: "https://evil.test",
  });
  assert.equal(r.fetched.length, 0);
});

test("a worker restart keeps session data and still checks the current document", async () => {
  const r = runtime();
  vm.runInNewContext(r.code, r.context);
  assert.equal((await r.send()).availability, "partial");
  assert.equal(r.fetched.length, 1);
});
test("expired session cannot send observations", async () => {
  const r = runtime();
  r.session.auth.expires = 1;
  const result = await r.send();
  assert.equal(result.availability, "partial");
  assert.equal(result.requires_intervention, true);
  assert.match(result.message, /different website/);
  assert.equal(r.fetched.length, 0);
});
test("late responses after a document change are stale", async () => {
  const r = runtime();
  let n = 0;
  r.chrome.webNavigation.getFrame = async () => ({
    documentId: ++n === 1 ? "doc" : "changed",
  });
  assert.equal((await r.send()).availability, "stale");
});

test("lost browser session restores local review before startup cleanup", async () => {
  const r = runtime({automaticNotifications: true});
  delete r.session.auth;
  const result = await r.send();
  assert.equal(result.requires_intervention, true);
  assert.match(result.message, /different website/);
  assert.equal(r.fetched.length, 0);
  await r.listeners.startup();
  assert.equal(r.data.cloudConsent, false);
  assert.equal(r.data.automaticNotifications, false);
  assert.equal(r.data.protectionMode, "local");
});
test("a different configured service never inherits cloud checks", async () => {
  const r = runtime({ backendUrl: "https://changed.example" });
  const result = await r.send();
  assert.equal(result.availability, "partial");
  assert.equal(result.requires_intervention, true);
  assert.equal(r.fetched.length, 0);
});
