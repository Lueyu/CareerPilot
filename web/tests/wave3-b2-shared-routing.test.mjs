import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { parsePrompt } from "../src/interview/chat/model.ts";

const SPEC_URL = new URL("../src/interview/chat/intent_routing_v1.json", import.meta.url);

test("Frontend parsePrompt matches shared intent_routing_v1.json contract cases 100% including CJK+ASCII lookarounds and technical negative cases (Wave 3 B2)", async () => {
  const raw = await readFile(SPEC_URL, "utf8");
  const spec = JSON.parse(raw);
  assert.ok(Array.isArray(spec.contract_cases) && spec.contract_cases.length >= 21);

  for (const c of spec.contract_cases) {
    const res = parsePrompt(c.input, null);
    assert.equal(res.kind, "message", `${c.id} kind`);
    assert.equal(res.role, c.expected_role, `${c.id} role mismatch for "${c.input}"`);
    assert.equal(res.intent, c.expected_intent, `${c.id} intent mismatch for "${c.input}"`);
  }
});
