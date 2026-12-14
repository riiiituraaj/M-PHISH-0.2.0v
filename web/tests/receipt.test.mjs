import { readFile } from "node:fs/promises";
import ts from "typescript";
import test from "node:test";
import assert from "node:assert/strict";
const source = await readFile(
  new URL("../lib/receipt.ts", import.meta.url),
  "utf8",
);
const js = ts.transpileModule(source, {
  compilerOptions: {
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.ES2022,
  },
}).outputText;
const { receipt, verifyChecksum } = await import(
  "data:text/javascript;base64," + Buffer.from(js).toString("base64")
);
const example = {
  status: "COMPLETED",
  created_at: new Date().toISOString(),
  expires_at: new Date(Date.now() + 60000).toISOString(),
  private: "sentinel",
  aegis: {
    policy_version: "action-1",
    graph: { nodes: [{ id: "form-0" }, { id: "origin" }] },
    assessments: [
      {
        action: "sign_in",
        refs: ["origin", "form-0"],
        coverage: "partial",
        outcome: "review",
        destination: "https://example.test/private?token=sentinel",
      },
    ],
  },
};
test("opt-in receipt contains only approved fields and deterministic unsigned checksum", async () => {
  const out = await receipt(example, 0);
  assert.equal(out, await receipt(example, 0));
  assert.equal(out.includes("sentinel"), false);
  assert.equal(out.includes("/private"), false);
  assert.equal(await verifyChecksum(out), true);
  assert.equal(
    await verifyChecksum(out.replace("review", "insufficient")),
    false,
  );
});
test("expired reports, demo and absent references cannot generate receipts", async () => {
  for (const extra of [
    { demo: true },
    { expires_at: new Date(0).toISOString() },
    { status: "FAILED" },
  ])
    await assert.rejects(receipt({ ...example, ...extra }, 0));
  await assert.rejects(receipt(example, 4));
});
