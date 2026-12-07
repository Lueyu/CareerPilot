import assert from "node:assert/strict";
import { test } from "node:test";
import { normalizeJdSkillPill } from "../src/interview/library/Competency.tsx";
import { formatSourcePreviewText } from "../src/interview/chat/model.ts";
import { extractSlashSkillsFromText } from "../src/interview/chat/builtinSkills.ts";

test("normalizeJdSkillPill safely handles both strings and {skill_key, skill_name, hits} objects", () => {
  assert.equal(normalizeJdSkillPill("Agent 架构"), "Agent 架构");
  assert.equal(
    normalizeJdSkillPill({ skill_key: "agent_arch", skill_name: "Agent 系统架构", hits: 4 }),
    "Agent 系统架构",
  );
  assert.equal(
    normalizeJdSkillPill({ skill_key: "rag_eval", skill_name: "", hits: 2 }),
    "rag_eval",
  );
  assert.equal(normalizeJdSkillPill(null), "");
  assert.equal(normalizeJdSkillPill({}), "");
});

test("formatSourcePreviewText strips raw UNTRUSTED_SOURCE_V1 / provenance JSON envelopes", () => {
  const envelope = JSON.stringify({
    content: "用户名为 Lueyu，是本系统的核心开发者。",
    provenance: "user_memory",
    updated_at: "2026-12-04T09:22:49+00:00",
  });
  assert.equal(formatSourcePreviewText(envelope), "用户名为 Lueyu，是本系统的核心开发者。");

  const truncatedBare = '{"用户名为 Lueyu，是本系统已验证事实。", "provenance": "2026-12-04T09:22:49';
  assert.equal(formatSourcePreviewText(truncatedBare), "用户名为 Lueyu，是本系统已验证事实。");

  assert.equal(formatSourcePreviewText("普通文本引用摘录"), "普通文本引用摘录");
});

test("extractSlashSkillsFromText extracts single and multiple slash skills while preserving arguments", () => {
  const one = extractSlashSkillsFromText("/grill CareerPilot");
  assert.deepEqual(one.skillIds, ["grill"]);
  assert.equal(one.cleanedText, "CareerPilot");

  const multi = extractSlashSkillsFromText("/grill /star 拷打并精修 CareerPilot 架构");
  assert.deepEqual(multi.skillIds, ["grill", "star"]);
  assert.equal(multi.cleanedText, "拷打并精修 CareerPilot 架构");

  const none = extractSlashSkillsFromText("帮我看下 https://github.com/Lueyu/CareerPilot");
  assert.deepEqual(none.skillIds, []);
});
