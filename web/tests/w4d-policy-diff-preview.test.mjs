import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { MemoryRouter } from "react-router-dom";
import { api } from "../src/api/client.ts";
import { getLocale, setLocale } from "../src/i18n.ts";
import { PolicyDecisionCard } from "../src/interview/chat/PolicyDecisionCard.tsx";

function setupEnv(t, initialLocale = "zh-CN") {
  const prevLocale = getLocale();
  const prev = {
    window: globalThis.window,
    document: globalThis.document,
    localStorage: globalThis.localStorage,
    sessionStorage: globalThis.sessionStorage,
  };
  const makeStore = (seed = {}) => {
    const map = new Map(Object.entries(seed));
    return {
      getItem: (k) => (map.has(k) ? map.get(k) : null),
      setItem: (k, v) => map.set(k, String(v)),
      removeItem: (k) => map.delete(k),
      clear: () => map.clear(),
    };
  };
  const ls = makeStore({ "interviewbuddy.locale": initialLocale });
  const ss = makeStore();
  globalThis.localStorage = ls;
  globalThis.sessionStorage = ss;
  globalThis.document = { querySelector: () => null };
  globalThis.window = Object.assign(new EventTarget(), {
    localStorage: ls,
    sessionStorage: ss,
    location: { assign: () => {} },
    setTimeout,
    clearTimeout,
  });
  setLocale(initialLocale);
  t.after(() => {
    setLocale(prevLocale);
    globalThis.window = prev.window;
    globalThis.document = prev.document;
    globalThis.localStorage = prev.localStorage;
    globalThis.sessionStorage = prev.sessionStorage;
  });
}

function collectText(node) {
  if (!node) return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(collectText).join("");
  if (node.children) return node.children.map(collectText).join("");
  return "";
}

test("PolicyDecisionCard renders file_path badge, before/after file diff, and approve+undo flow for skill/pack/profile_doc (zh-CN & en)", async (t) => {
  setupEnv(t, "zh-CN");
  const postCalls = [];
  t.mock.method(api, "post", async (url, body) => {
    postCalls.push([url, body]);
    if (url.endsWith("/approve")) {
      return {
        invocation_id: 301,
        tool_name: "propose_resource_change",
        side_effect_level: "PROPOSAL_WRITE",
        idempotency_key: "skill-create-idem-1",
        status: "EXECUTED",
        title: "skill.create",
        summary: "已创建技能 skills/bytedance-agent.md",
        file_path: "skills/bytedance-agent.md",
        file_diff: {
          file_path: "skills/bytedance-agent.md",
          resource_kind: "skill",
          op: "create",
          before: null,
          after: "---\nname: bytedance-agent\ndescription: 字节拷打\n---\n\n# /bytedance-agent",
        },
        audit_id: 777,
        revision: 2,
      };
    }
    if (url.includes("/undo")) {
      return { ok: true, client_effects: [{ type: "refresh_context" }] };
    }
    return { ok: true };
  });

  // 1. zh-CN skill create card with file_path badge & before/after preview + approve + undo
  let skillTree;
  await act(async () => {
    skillTree = create(
      h(
        MemoryRouter,
        null,
        h(PolicyDecisionCard, {
          proposal: {
            invocation_id: 301,
            tool_name: "propose_resource_change",
            side_effect_level: "PROPOSAL_WRITE",
            idempotency_key: "skill-create-idem-1",
            status: "PENDING_APPROVAL",
            risk_tier: "T2",
            title: "skill.create",
            summary: "创建技能 skills/bytedance-agent.md",
            file_path: "skills/bytedance-agent.md",
            file_diff: {
              file_path: "skills/bytedance-agent.md",
              resource_kind: "skill",
              op: "create",
              before: null,
              after: "---\nname: bytedance-agent\ndescription: 字节拷打\n---\n\n# /bytedance-agent",
            },
            revision: 1,
          },
        }),
      ),
    );
  });

  const badge = skillTree.root.find((n) => String(n.props?.className || "").includes("cp-pdc-file-path-badge"));
  assert.equal(collectText(badge), "skills/bytedance-agent.md");
  const fullZh = collectText(skillTree.toJSON());
  assert.match(fullZh, /变更前/);
  assert.match(fullZh, /变更后/);
  assert.match(fullZh, /新建文件/);
  assert.match(fullZh, /# \/bytedance-agent/);

  const approveBtn = skillTree.root.find((n) => n.type === "button" && collectText(n).includes("批准执行"));
  await act(async () => {
    await approveBtn.props.onClick();
  });
  assert.equal(postCalls[0][0], "/tool-invocations/301/approve");

  const undoBtn = skillTree.root.find((n) => n.type === "button" && collectText(n).includes("撤销"));
  await act(async () => {
    await undoBtn.props.onClick();
  });
  assert.equal(postCalls[1][0], "/config-actions/audit/777/undo");

  // 2. zh-CN pack update card showing before vs after lines
  let packTree;
  await act(async () => {
    packTree = create(
      h(
        MemoryRouter,
        null,
        h(PolicyDecisionCard, {
          proposal: {
            invocation_id: 302,
            tool_name: "propose_resource_change",
            side_effect_level: "PROPOSAL_WRITE",
            idempotency_key: "pack-update-idem-2",
            status: "PENDING_APPROVAL",
            risk_tier: "T2",
            title: "pack.update",
            summary: "更新行业包 packs/bytedance-ai/pack.json",
            file_path: "packs/bytedance-ai/pack.json",
            file_diff: {
              file_path: "packs/bytedance-ai/pack.json",
              resource_kind: "pack",
              op: "update",
              before: '{\n  "id": "bytedance-ai",\n  "version": "1.0.0"\n}',
              after: '{\n  "id": "bytedance-ai",\n  "version": "1.1.0"\n}',
              before_version: 1,
              after_version: 2,
            },
            revision: 1,
          },
        }),
      ),
    );
  });
  const packBadge = packTree.root.find((n) => String(n.props?.className || "").includes("cp-pdc-file-path-badge"));
  assert.equal(collectText(packBadge), "packs/bytedance-ai/pack.json");
  const packText = collectText(packTree.toJSON());
  assert.match(packText, /1\.0\.0/);
  assert.match(packText, /1\.1\.0/);

  // 3. en profile_doc update card (including fallback derivation from arguments)
  setLocale("en");
  let docTree;
  await act(async () => {
    docTree = create(
      h(
        MemoryRouter,
        null,
        h(PolicyDecisionCard, {
          proposal: {
            invocation_id: 303,
            tool_name: "propose_resource_change",
            side_effect_level: "PROPOSAL_WRITE",
            idempotency_key: "doc-update-idem-3",
            status: "PENDING_APPROVAL",
            risk_tier: "T2",
            title: "profile_doc.update",
            summary: "Update agent.md",
            arguments: {
              kind: "profile_doc",
              op: "update",
              params: {
                file_path: "agent.md",
                content: "Probe p99 latency and rollback SLA.",
              },
            },
            diff_fields: [
              {
                label: "agent.md",
                before: "Probe p99 latency.",
                after: "Probe p99 latency and rollback SLA.",
              },
            ],
            revision: 1,
          },
        }),
      ),
    );
  });
  const docBadge = docTree.root.find((n) => String(n.props?.className || "").includes("cp-pdc-file-path-badge"));
  assert.equal(collectText(docBadge), "agent.md");
  const docText = collectText(docTree.toJSON());
  assert.match(docText, /Before/);
  assert.match(docText, /After/);
  assert.match(docText, /Probe p99 latency and rollback SLA\./);
  assert.match(docText, /Approve/);
  assert.match(docText, /Reject/);
});

test("chat.css defines light & dark contrast rules for file diff preview", () => {
  const cssPath = path.resolve("src/interview/chat/chat.css");
  const css = fs.readFileSync(cssPath, "utf-8");
  assert.match(css, /\.cp-pdc-file-diff\b/);
  assert.match(css, /\.cp-pdc-file-path-badge\b/);
  assert.match(css, /\.cp-pdc-file-diff__code--before\b/);
  assert.match(css, /\.cp-pdc-file-diff__code--after\b/);
  assert.match(css, /:root\[data-theme="dark"\]\s+\.cp-pdc-file-diff/);
});
