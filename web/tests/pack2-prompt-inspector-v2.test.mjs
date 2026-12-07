import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { MemoryRouter } from "react-router-dom";
import { getLocale, setLocale } from "../src/i18n.ts";
import { WorkspaceSessionProviderForTest } from "../src/interview/auth/AuthGate.tsx";
import { ContextInspector } from "../src/interview/chat/ContextInspector.tsx";

function collectText(node) {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(collectText).join(" ").replace(/\s+/g, " ");
  if (typeof node === "object" && "children" in node) return collectText(node.children);
  return "";
}

const SAMPLE_MSG = {
  id: 64,
  role: "assistant",
  request_id: "req-64",
  content: "已从附件提取 8 道题。",
  status: "completed",
  attempt: 1,
  model: "deepseek-chat",
  active_skill: "grill",
  trace: {
    stage: "completed",
    duration_ms: 2210,
    prompt_debug: {
      version: "prompt_debug_v2",
      payload_bytes: 39321,
      budget_bytes: 122880,
      truncated: false,
      call_summary: {
        provider: "deepseek",
        requested_model: "deepseek-chat",
        tier: "flash",
        thinking_mode: "disabled",
        context_window: 64000,
        output_limit: 6000,
        prompt_tokens_est: 13498,
        prompt_tokens_actual: 13498,
        completion_tokens_actual: 305,
        cached_tokens: 512,
        cache_hit_rate: 0.456,
        elapsed_ms: 2210,
        ttft_ms: 780,
        finish_reason: "stop",
        outcome: "completed",
        headroom_guard_triggered: true,
        tools_pruned_reason: "headroom_below_1024_dropped_tools",
      },
      token_breakdown: {
        total_tokens: 13498,
        context_window: 64000,
        utilization_pct: 21.1,
        segments: [
          { key: "system", label_zh: "System 指令", label_en: "System", tokens: 1420, pct: 10.5 },
          { key: "memory", label_zh: "记忆注入", label_en: "Memory", tokens: 312, pct: 2.3 },
          { key: "history", label_zh: "历史对话", label_en: "History", tokens: 2180, pct: 16.2 },
          { key: "tools", label_zh: "工具 Schemas", label_en: "Tools", tokens: 8960, pct: 66.4 },
          { key: "attachments", label_zh: "资料与附件", label_en: "Attachments", tokens: 626, pct: 4.6 },
        ],
      },
      system_prompt: {
        text: "[System] Real prompt sent to model",
        tokens: 1420,
        full_chars: 35,
        truncated: false,
      },
      memories: {
        injected_count: 1,
        injected: [
          {
            memory_id: 101,
            mtype: "Identity",
            tier: "core",
            score: 0.91,
            content: "AI Agent experienced hire target",
          },
        ],
        filtered_out_count: 4,
        filtered_threshold: 0.55,
        filtered_samples: [{ memory_id: 9, mtype: "TaskCompletion", score: 0.21, content: "old log" }],
      },
      history: {
        turn_count: 3,
        collapsed_earlier_count: 1,
        turns: [{ role: "user", chars: 20, preview: "turn 1" }],
      },
      tools: {
        active_count: 2,
        total_available_count: 18,
        active_names: ["read_project_file", "render_diagram"],
        skipped_count: 16,
        saved_tokens_est: 7120,
        tokens: 1840,
      },
      react_steps: [
        { step: 1, tool_name: "read_project_file", status: "ok", duration_ms: 180, result_preview: "orchestrator.py" },
      ],
    },
  },
};

test("Prompt Inspector 2.0 renders real KPI grid, token breakdown, headroom guard, sections, and Copy Debug JSON for Owner", async () => {
  let tree;
  await act(async () => {
    tree = create(
      h(
        MemoryRouter,
        null,
        h(
          WorkspaceSessionProviderForTest,
          { isOwner: true, isDeveloper: false, accountTier: "standard", activeWorkspace: "personal" },
          h(ContextInspector, {
            open: true,
            tab: "prompt",
            onTabChange: () => {},
            onClose: () => {},
            inspectedMessage: SAMPLE_MSG,
          }),
        ),
      ),
    );
  });
  const text = collectText(tree.toJSON());
  assert.match(text, /Owner \/ Dev/);
  assert.match(text, /复制 Debug JSON/);
  assert.match(text, /deepseek-chat/);
  assert.match(text, /13,498→305/);
  assert.match(text, /66\.4%/);
  assert.match(text, /余量保护已触发/);
  assert.match(text, /read_project_file/);
  assert.match(text, /滤除 4 条/);
  assert.equal(tree.root.findAllByProps({ role: "radio" }).length, 2);
  await act(async () => tree.unmount());
});

test("Prompt Inspector 2.0 English locale renders zero CJK characters and hides completely for standard user", async () => {
  const prevLocale = getLocale();
  setLocale("en");
  let enTree;
  try {
    await act(async () => {
      enTree = create(
        h(
          MemoryRouter,
          null,
          h(
            WorkspaceSessionProviderForTest,
            { isOwner: false, isDeveloper: true, accountTier: "developer", activeWorkspace: "personal" },
            h(ContextInspector, {
              open: true,
              tab: "prompt",
              onTabChange: () => {},
              onClose: () => {},
              inspectedMessage: SAMPLE_MSG,
            }),
          ),
        ),
      );
    });
    const enText = collectText(enTree.toJSON());
    assert.equal(/[\u4e00-\u9fff]/.test(enText), false, `Found leaked CJK in English Prompt Inspector 2.0: ${enText}`);
    assert.match(enText, /Copy Debug JSON/);
    assert.match(enText, /Real Input Token Breakdown/);
    await act(async () => enTree.unmount());
  } finally {
    setLocale(prevLocale);
  }

  let stdTree;
  await act(async () => {
    stdTree = create(
      h(
        MemoryRouter,
        null,
        h(
          WorkspaceSessionProviderForTest,
          { isOwner: false, isDeveloper: false, accountTier: "standard", activeWorkspace: "personal" },
          h(ContextInspector, {
            open: true,
            tab: "prompt",
            onTabChange: () => {},
            onClose: () => {},
            inspectedMessage: SAMPLE_MSG,
          }),
        ),
      ),
    );
  });
  assert.equal(stdTree.toJSON(), null, "Standard user must never render Prompt Inspector 2.0");
  await act(async () => stdTree.unmount());
});
