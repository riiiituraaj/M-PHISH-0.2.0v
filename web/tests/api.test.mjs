import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import ts from "typescript";
const source = await readFile(new URL("../lib/api.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 } }).outputText;
const api = await import("data:text/javascript;base64," + Buffer.from(javascript).toString("base64"));

test("missing model outputs remain unavailable rather than 0%", () => {
  assert.equal(api.percent(null), "Unavailable");
  assert.equal(api.percent(undefined), "Unavailable");
  assert.equal(api.percent(NaN), "Unavailable");
  assert.equal(api.percent(0), "0.0%");
  assert.equal(api.percent(0.89), "89.0%");
});
test("URL normalization rejects credential URLs and non-public input", () => {
  assert.equal(api.normalizeUrl("example.com"), "https://example.com/");
  assert.equal(api.normalizeUrl("https://example.com/private?token=secret#fragment"), "https://example.com/");
  assert.throws(() => api.normalizeUrl("https://user:password@example.com/"));
  assert.throws(() => api.normalizeUrl("localhost"));
});
test("post-auth return paths stay local and avoid redirect loops", () => {
  assert.equal(api.safeReturnPath("/investigations/report-1"), "/investigations/report-1");
  assert.equal(api.safeReturnPath("/settings?tab=privacy"), "/settings?tab=privacy");
  assert.equal(api.safeReturnPath("https://attacker.example"), "/");
  assert.equal(api.safeReturnPath("//attacker.example"), "/");
  assert.equal(api.safeReturnPath("/\\attacker.example"), "/");
  assert.equal(api.safeReturnPath("/signin"), "/");
  assert.equal(api.safeReturnPath("/connect"), "/");
});
test("authenticated reads include cookies and prevent caching", async () => {
  let captured;
  const original = globalThis.fetch;
  globalThis.fetch = async (url, options) => { captured = { url, options }; return new Response(JSON.stringify({ success: true, data: { user: { id: "a", email: "a@example.com", role: "user" } } })); };
  try { const result = await api.getSession(); assert.equal(result.user.id, "a"); assert.equal(captured.options.credentials, "include"); assert.equal(captured.options.cache, "no-store"); assert.ok(captured.options.signal); } finally { globalThis.fetch = original; }
});
test("expired sessions preserve HTTP status and request correlation", async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({ success: false, error: { message: "Session expired." }, request_id: "req-test" }), { status: 401 });
  try { await assert.rejects(api.getReport("private"), error => error instanceof api.ApiError && error.status === 401 && error.requestId === "req-test"); } finally { globalThis.fetch = original; }
});
test("expired protected requests notify the session provider but login failures do not", async () => {
  const originalFetch = globalThis.fetch;
  const originalWindow = globalThis.window;
  const events = [];
  globalThis.window = {
    location: { hostname: "localhost" },
    dispatchEvent: event => events.push(event.type),
  };
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ success: false, error: "Session expired." }), {
      status: 401,
    });
  try {
    await assert.rejects(api.getReport("private"));
    assert.deepEqual(events, [api.SESSION_EXPIRED_EVENT]);
    events.length = 0;
    await assert.rejects(api.getSession());
    assert.deepEqual(events, []);
  } finally {
    globalThis.fetch = originalFetch;
    if (originalWindow === undefined) delete globalThis.window;
    else globalThis.window = originalWindow;
  }
});
test("provider outage rejects instead of returning a reassuring report", async () => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => { throw new TypeError("offline"); };
  try { await assert.rejects(api.getReport("private"), error => error instanceof api.ApiError && error.status === 0 && /unavailable/.test(error.message)); } finally { globalThis.fetch = original; }
});
test("explicit visual consent and pagination filters reach intended API routes", async () => {
  const captured = []; const original = globalThis.fetch;
  globalThis.fetch = async (url, options) => { captured.push({ url, options }); return new Response(JSON.stringify({ success: true, data: [] })); };
  try { await api.createInvestigation("https://example.com", true); assert.equal(JSON.parse(captured[0].options.body).context.visual_consent, true); await api.listInvestigations({ limit: 20, offset: 40, q: "test & space", classification: "ALL" }); assert.match(captured[1].url, /offset=40/); assert.doesNotMatch(captured[1].url, /classification/); assert.equal(new URL(captured[1].url).searchParams.get("q"), "test & space"); } finally { globalThis.fetch = original; }
});

test("account-free address checks drop private paths without contacting the API",()=>{
 const result=api.localAddress("http://example.test/private?token=secret");
 assert.equal(result.origin,"http://example.test/");
 assert.ok(result.reasons.length);
 assert.ok(!JSON.stringify(result).includes("secret"));
 assert.throws(()=>api.localAddress("file:///example.test"));
});
test("local API origin follows the dashboard loopback hostname for strict cookies", () => {
  assert.equal(
    api.apiOriginForBrowserHost("http://localhost:18080", "127.0.0.1"),
    "http://127.0.0.1:18080",
  );
  assert.equal(
    api.apiOriginForBrowserHost("http://127.0.0.1:18080", "localhost"),
    "http://localhost:18080",
  );
});
test("non-loopback API origins are not rewritten", () => {
  assert.equal(
    api.apiOriginForBrowserHost(
      "https://api.example.test",
      "dashboard.example.test",
    ),
    "https://api.example.test",
  );
});
