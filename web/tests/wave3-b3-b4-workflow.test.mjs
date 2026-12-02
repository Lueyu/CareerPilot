import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { ConditionalWorkflowBanner } from "../src/interview/chat/ConditionalWorkflowBanner.tsx";
import { mockInterviewProgress } from "../src/interview/chat/mockInterview.ts";

function renderEl(el) {
  let view;
  act(() => {
    view = create(el);
  });
  return view;
}

test("ConditionalWorkflowBanner renders MockAdaptive, ProjectSubagent, guards stale step, and exits cleanly (Figma 72:171)", () => {
  const freeTree = renderEl(h(ConditionalWorkflowBanner, { activeMode: "free" }));
  assert.equal(freeTree.toJSON(), null);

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

  // Stale liveConditional from step 1 is ignored when workflowRun advanced to step 2
  const staleTree = renderEl(
    h(ConditionalWorkflowBanner, {
      activeMode: "mock",
      workflowRun: { ...mockRun, current: 3, conditional_state: undefined },
      liveConditional: mockRun.conditional_state,
    }),
  );
  assert.match(JSON.stringify(staleTree.toJSON()), /STAGE_4 -> INIT/);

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

test("mockInterviewProgress tracks latest follow-up answer and feedback within the same stage", () => {
  const run = {
    id: "mock",
    revision: 3,
    current: 2,
    step_revision: 3,
    run_id: "r1",
    boundary_message_id: 0,
    status: "running",
    steps: ["准备", "自我介绍", "技术问答", "系统设计", "行为", "复盘"],
    skipped: [],
  };
  const scope = (purpose) => ({ run_id: "r1", step: 2, step_revision: 3, purpose });
  const msgs = [
    { id: 1, role: "assistant", request_id: "q1", content: "请设计分布式锁。", status: "completed", attempt: 1, workflow: scope("mock_question") },
    { id: 2, role: "user", request_id: "a1", content: "用 Redis SETNX。", status: "completed", attempt: 1, workflow: scope("mock_answer") },
    { id: 3, role: "assistant", request_id: "a1", content: "请补充主从切换与 fencing token。", status: "completed", attempt: 1, workflow: scope("mock_answer") },
    { id: 4, role: "user", request_id: "a2", content: "补充单调递增 fencing token。", status: "completed", attempt: 1, workflow: scope("mock_answer") },
    { id: 5, role: "assistant", request_id: "a2", content: "", status: "generating", attempt: 1, workflow: scope("mock_answer") },
  ];

  // While round-2 feedback is still generating, phase MUST be "feedback" (not stale round-1 "ready"!)
  const inFlight = mockInterviewProgress(run, msgs);
  assert.equal(inFlight.phase, "feedback");
  assert.equal(inFlight.answer?.id, 4);

  msgs[4] = { ...msgs[4], content: "机制与权衡完整，可推进。", status: "completed" };
  const done = mockInterviewProgress(run, msgs);
  assert.equal(done.phase, "ready");
  assert.equal(done.feedback?.id, 5);
});
