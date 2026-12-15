import test from "node:test";
import assert from "node:assert/strict";
import { readTrust, tone, changes } from "../lib/trust.ts";

const stamp = "2099-01-01T00:00:00+00:00";

function report(overrides = {}) {
  const trust = {
    contract_version: "trust-1",
    methodology: "trust-policy-1",
    input_type: "website",
    assessment_id: "assessment-123",
    target: "https://example.com/",
    scope: "quick",
    state: "assessed",
    score: 62,
    classification: "Caution Advised",
    confidence: "Moderate",
    coverage: 60,
    modalities: {},
    principal_findings: [],
    critical_actions: [],
    findings: [],
    model_versions: {},
    observed_at: stamp,
    expires_at: stamp,
    rationale: "Test contract",
    recommendation: "Review independently.",
    ...overrides,
  };
  return { id: "assessment-123", url: "https://example.com/", trust };
}

test("the shared parser accepts the authoritative assessment unchanged", () => {
  const data = report();
  const trust = readTrust(data, Date.parse("2098-12-31T00:00:00Z"));
  assert.equal(trust?.score, 62);
  assert.equal(trust?.classification, "Caution Advised");
  assert.equal(tone(trust), "caution");
});

test("cross-target and mismatched assessment data are rejected", () => {
  assert.equal(readTrust({ ...report(), url: "https://other.example/" }), undefined);
  assert.equal(readTrust({ ...report(), id: "other-assessment" }), undefined);
});

test("insufficient assessments never expose invented scores", () => {
  const trust = readTrust(
    report({ state: "insufficient", score: null, classification: "Insufficient Evidence" }),
  );
  assert.equal(trust?.score, null);
  assert.equal(trust?.state, "insufficient");
  assert.equal(tone(trust), "neutral");
  assert.equal(changes(trust, { ...trust, score: 70 }), undefined);
});
