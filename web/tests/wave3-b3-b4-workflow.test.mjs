import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { ConditionalWorkflowBanner } from "../src/interview/chat/ConditionalWorkflowBanner.tsx";

function renderEl(el) {
  let view;
  act(() => {
    view = create(el);
  });
  return view;
}

test("ConditionalWorkflowBanner renders MockAdaptive, ProjectSubagent, and exits mode cleanly (Figma 72:171)", () => {
  // 1. Free mode renders nothing
  const freeTree = renderEl(h(ConditionalWorkflowBanner, { activeMode: "free" }));
  assert.equal(freeTree.toJSON(), null);

  // 2. MockAdaptive mode renders deterministic branch title, rev badge, and triggers onExitMode
  let exited = 0;
  const mockRun = {
    id: "mock",
    revision: 4,
    current: 2,
    status: "running",
    steps: ["面试准备", "自我介绍", "技术问答", "系统设计", "行为问题", "复盘报告"],
    skipped: [0, 1],
    conditional_state: {
      mode: "mock_adaptive",
      step: 2,
      transition: "PROBE_DEEP_FOLLOWUP",
      badge_code: "GAP -> PROBE",
      title_zh: "第 3/6 阶段 · 技术问答 (条件分支: 定向追问 1/2)",
      title_en: "Stage 3/6 · Technical (Branch: Targeted Probe 1/2)",
      reason_zh: "确定性信号检测到缺少具体机制原语，保持当前阶段定向追问",
      reason_en: "Deterministic signal detected missing mechanism primitives.",
      followup_count: 1,
      hints_given: 0,
    },
  };

  const mockTree = renderEl(
    h(ConditionalWorkflowBanner, {
      activeMode: "mock",
      workflowRun: mockRun,
      onExitMode: () => {
        exited += 1;
      },
    }),
  );
  const mockJson = JSON.stringify(mockTree.toJSON());
  assert.match(mockJson, /MOCK INTERVIEW/);
  assert.match(mockJson, /定向追问 1\/2/);
  assert.match(mockJson, /GAP -> PROBE \(rev=4\)/);

  const exitBtn = mockTree.root.findByType("button");
  act(() => {
    exitBtn.props.onClick();
  });
  assert.equal(exited, 1);

  // 3. ProjectSubagent mode renders call-chain trace & revision badge
  const projTree = renderEl(
    h(ConditionalWorkflowBanner, {
      activeMode: "project",
      projectState: {
        mode: "project_subagent",
        revision: 3,
        project_id: 9,
        transition: "TRACE_CALL_CHAIN",
        badge_code: "SPAN -> TRACE_CHAIN",
        title_zh: "项目代码深挖 · 条件分支: 只读子代理调用链追踪",
        title_en: "Project Deep-Dive · Branch: Read-Only Call-Chain Trace (2 spans)",
        reason_zh: "已定位入口片段",
        reason_en: "Entry span located; tracing caller-to-callee boundaries.",
      },
    }),
  );
  const projJson = JSON.stringify(projTree.toJSON());
  assert.match(projJson, /PROJECT SUBAGENT/);
  assert.match(projJson, /只读子代理调用链追踪/);
  assert.match(projJson, /SPAN -> TRACE_CHAIN \(rev=3\)/);
});
