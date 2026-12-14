import type { Report } from "./api";

// The body is flat. References are sorted before canonical JSON encoding.
const canonical = (body: Record<string, unknown>) =>
  JSON.stringify(body, Object.keys(body).sort());
async function sha256(body: Record<string, unknown>) {
  const bytes = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(canonical(body)),
  );
  return Array.from(new Uint8Array(bytes), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}
export async function receipt(report: Report, index: number) {
  const item = report.aegis?.assessments[index];
  if (
    !item ||
    report.status !== "COMPLETED" ||
    report.demo ||
    report.aegis?.policy_version !== "action-1" ||
    !report.created_at ||
    !report.expires_at ||
    !(Date.parse(report.expires_at) > Date.now()) ||
    ![
      "view",
      "sign_in",
      "payment",
      "provide_otp",
      "personal_details",
      "submit_form",
      "download",
    ].includes(item.action) ||
    ![
      "review",
      "insufficient",
      "strong_warning",
      "no_specific_concern",
    ].includes(item.outcome) ||
    !["limited", "partial", "observed"].includes(item.coverage) ||
    !item.refs.length ||
    item.refs.some(
      (id) =>
        !/^([a-z0-9_-]{1,64})$/.test(id) ||
        !report.aegis?.graph.nodes.some((n) => n.id === id),
    )
  )
    throw Error("A current assessment is required.");
  let origin = null;
  if (item.destination) {
    const url = new URL(item.destination);
    if (
      !["https:", "http:"].includes(url.protocol) ||
      url.username ||
      url.password
    )
      throw Error("Invalid recipient.");
    origin = url.origin;
  }
  const body = {
    version: "receipt-1",
    policy: "action-1",
    at: new Date(report.created_at).toISOString(),
    expires: new Date(report.expires_at).toISOString(),
    action: item.action,
    origin,
    evidence: Array.from(new Set(item.refs)).sort(),
    coverage: item.coverage,
    outcome: item.outcome,
    limitation:
      "Assessment snapshot only. Unsigned SHA-256 checksum. No proof of identity or safety.",
  };
  return JSON.stringify({
    body: JSON.parse(canonical(body)),
    sha256: await sha256(body),
  });
}

export async function verifyChecksum(value: string) {
  const record = JSON.parse(value);
  return (
    !!record?.body &&
    typeof record.sha256 === "string" &&
    (await sha256(record.body)) === record.sha256
  );
}
