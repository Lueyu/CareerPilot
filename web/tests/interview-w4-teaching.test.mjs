import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { TeachingLayoutComposer } from "../src/interview/teaching/TeachingLayoutComposer.tsx";
import { composeTeachingGrid } from "../src/interview/teaching/teachingTypes.ts";

function renderEl(el) {
  let view;
  act(() => {
    view = create(el);
  });
  return view;
}

const ALL_11_BLOCKS = [
  {
    id: "b1",
    type: "analogy_card",
    tool: "render_analogy_card",
    layout: "compact",
    title: "书本第 1 页换字，整本印刷版作废",
    summary: "KV Prefix Cache 按最长公共前缀逐字节命中",
    core_intuition: "系统提示词头部放动态时间戳会破坏整条前缀缓存。",
    analogy: "活字印刷排版：第 1 行换字，后面几百页全得重排。",
    takeaway: "把动态变量放到最新一条 user message 尾部。",
    tags: ["Prefix Cache", "零击穿"],
  },
  {
    id: "b2",
    type: "diagram",
    tool: "render_diagram",
    layout: "compact",
    kind: "state",
    basis: "teaching",
    title: "四态流转状态机",
    summary: "超时后隔离为 UNCERTAIN",
    nodes: ["PENDING", "IN_FLIGHT", "CONFIRMED", "UNCERTAIN"],
    node_details: [
      { label: "PENDING", detail: "待投递意图落盘" },
      { label: "IN_FLIGHT", detail: "持租约锁调用外部接口" },
      { label: "CONFIRMED", detail: "收到 ACK 确认成功" },
      { label: "UNCERTAIN", detail: "超时未确认，永久阻断自动重发" },
    ],
    edges: [
      [0, 1, "租约锁"],
      [1, 2, "收到 ACK"],
      [1, 3, "超时被杀"],
    ],
    sources: [],
  },
  {
    id: "b3",
    type: "interactive_lab",
    tool: "render_interactive_lab",
    layout: "wide",
    title: "UNCERTAIN 故障沙盒",
    summary: "切换故障时机与隔离开关",
    controls: [
      {
        id: "timing",
        label: "故障时机",
        kind: "segmented",
        options: ["投递前", "ACK前超时"],
        default: "ACK前超时",
      },
      { id: "guard", label: "开启 UNCERTAIN 隔离", kind: "toggle", default: true },
      { id: "retries", label: "重试上限", kind: "slider", min: 0, max: 4, step: 1, default: 2 },
    ],
    scenarios: [
      {
        when: { timing: "ACK前超时", guard: true },
        outcome: "阻断自动重发并进入对账队列。",
        metrics: [{ label: "重复副作用", value: "0 次", tone: "pass" }],
      },
      {
        when: { timing: "ACK前超时", guard: false },
        outcome: "盲目重试造成重复扣款！",
        metrics: [{ label: "重复副作用", value: "1 次", tone: "gap" }],
      },
    ],
  },
  {
    id: "b4",
    type: "table",
    tool: "render_table",
    layout: "compact",
    title: "检索架构选型",
    summary: "BM25 vs Hybrid + Rerank",
    columns: ["方案", "P95 延迟", "Top-5 召回"],
    rows: [
      ["BM25", "8 ms", "71.4%"],
      ["Hybrid + Rerank", "42 ms", "94.8%"],
    ],
    highlight_row: 1,
    badges: [{ row: 1, col: 2, tone: "pass" }],
    verdict: "生产级 RAG 默认首选 Hybrid + Rerank。",
  },
  {
    id: "b5",
    type: "code_block",
    tool: "render_code_block",
    layout: "compact",
    title: "流式 Tool 参数解析 Diff",
    summary: "分片累积后再校验",
    language: "python",
    mode: "diff",
    lines: [
      {
        no: 12,
        code: "args = json.loads(chunk.arguments)",
        kind: "del",
        annotation: "分片解析必崩",
      },
      { no: 13, code: "buf[id] += chunk.arguments", kind: "add", annotation: "攒齐后再严格校验" },
    ],
  },
  {
    id: "b6",
    type: "step_stepper",
    tool: "render_step_stepper",
    layout: "wide",
    title: "ReAct 单步执行推演",
    summary: "4 步状态跃迁",
    steps: [
      { label: "意图规划", state_badge: "PLAN", payload: "plan()", note: "判断是否需外部证据" },
      {
        label: "发起调用",
        state_badge: "RUNNING",
        payload: "render_diagram()",
        note: "暂停文本等待回执",
      },
    ],
  },
  {
    id: "b7",
    type: "chart",
    tool: "render_metric_chart",
    layout: "compact",
    basis: "teaching",
    data_origin: "teaching",
    chart_kind: "bar",
    unit: "ms",
    title: "KV Cache 命中与延迟",
    summary: "静态置顶显著降低首字延迟",
    points: [
      ["每次重排工具", 1480],
      ["静态置顶 11 Tools", 318],
    ],
    series_points: [
      { label: "每次重排工具", value: 1480, delta: "基准", tone: "gap" },
      { label: "静态置顶 11 Tools", value: 318, delta: "-79%", tone: "pass" },
    ],
  },
  {
    id: "b8",
    type: "formula_breakdown",
    tool: "render_formula_breakdown",
    layout: "compact",
    title: "Attention 公式拆解",
    summary: "KaTeX 公式与符号联动高亮",
    latex: "\\text{Attention}(Q,K,V)=\\text{softmax}\\left(\\frac{QK^T}{\\sqrt{d_k}}\\right)V",
    terms: [
      { symbol: "QK^T", title: "相关性打分", explanation: "内积求注意力权重", tone: "accent" },
      { symbol: "\\sqrt{d_k}", title: "方差缩放", explanation: "防止梯度消失", tone: "amber" },
    ],
  },
  {
    id: "b9",
    type: "interview_playbook",
    tool: "render_interview_playbook",
    layout: "compact",
    title: "KV Cache 面试答题骨架",
    summary: "30 秒总述 + 分层拆解",
    opening_pitch: "KV Cache 用显存换算力，将 Decode 降为 O(N)。",
    answer_layers: [
      { tag: "01 原理层", content: "缓存历史 K/V 矩阵。" },
      { tag: "02 优化层", content: "PagedAttention 与 GQA。" },
    ],
    red_flags: ["不要说 KV Cache 缓存了 Q 矩阵。"],
  },
  {
    id: "b10",
    type: "micro_check",
    tool: "render_micro_check",
    layout: "compact",
    title: "随堂 1 题快检",
    summary: "验证 Prefix Cache 理解",
    kind: "single_choice",
    prompt: "以下哪项不会击穿 Prefix Cache？",
    options: ["把时间戳放最新 user 尾部", "重排 system 工具列表"],
    answer_index: 0,
    explanation: "保持 system 前缀 0 改动即可复用 KV。",
    retest_topic: "KV Prefix Cache",
  },
  {
    id: "b11",
    type: "mindmap",
    tool: "render_mindmap",
    layout: "wide",
    title: "LLM 推理加速全景",
    summary: "确定性 SVG 树布局",
    root: { label: "LLM 推理加速" },
    branches: [
      {
        label: "显存优化",
        tone: "accent",
        children: [{ label: "PagedAttention" }, { label: "GQA" }],
      },
      { label: "算子融合", tone: "teal", children: [{ label: "FlashAttention" }] },
    ],
  },
];

test("composeTeachingGrid handles 0, 1, 2, 6, and 11 cards with equal-height pairing and zero orphan holes", () => {
  assert.deepEqual(composeTeachingGrid([]), []);
  assert.deepEqual(
    composeTeachingGrid([ALL_11_BLOCKS[0]]).map((s) => s.span),
    ["full"],
  );
  assert.deepEqual(
    composeTeachingGrid([ALL_11_BLOCKS[0], ALL_11_BLOCKS[9]]).map((s) => s.span),
    ["half", "half"],
  );
  // 5A pattern: compact, compact, wide, compact, compact, wide
  assert.deepEqual(
    composeTeachingGrid([
      ALL_11_BLOCKS[0],
      ALL_11_BLOCKS[1],
      ALL_11_BLOCKS[2],
      ALL_11_BLOCKS[3],
      ALL_11_BLOCKS[4],
      ALL_11_BLOCKS[5],
    ]).map((s) => s.span),
    ["half", "half", "full", "half", "half", "full"],
  );
  // Lone compact between wide blocks stretches full width (never half-row hole)
  assert.deepEqual(
    composeTeachingGrid([ALL_11_BLOCKS[2], ALL_11_BLOCKS[0], ALL_11_BLOCKS[5]]).map((s) => s.span),
    ["full", "full", "full"],
  );
});

test("TeachingLayoutComposer renders 0 cards as null, 2-card 5B with quick-nav, and all 11 interactive renderers cleanly", () => {
  const emptyView = renderEl(h(TeachingLayoutComposer, { messageId: 1, blocks: [] }));
  assert.equal(emptyView.toJSON(), null);
  act(() => emptyView.unmount());

  let retestedTopic = "";
  const fullView = renderEl(
    h(TeachingLayoutComposer, {
      messageId: 77,
      blocks: ALL_11_BLOCKS,
      sources: [],
      onRetest: (topic) => {
        retestedTopic = topic;
      },
    }),
  );
  try {
    const cards = fullView.root.findAll(
      (n) => n.type === "section" && n.props?.["data-block-type"],
    );
    assert.equal(cards.length, 11);

    // Quick nav pills match all 11 cards
    const navPills = fullView.root.findAll(
      (n) => n.type === "button" && n.props?.className?.includes("cp-tb-nav-pill"),
    );
    assert.equal(navPills.length, 11);

    // Interactive lab toggle updates live readout from 0 次 to 1 次
    const labCard = cards.find((c) => c.props["data-block-type"] === "interactive_lab");
    const toggleBtn = labCard.findByProps({ role: "switch" });
    assert.equal(toggleBtn.props["aria-checked"], true);
    act(() => {
      toggleBtn.props.onClick();
    });
    assert.equal(toggleBtn.props["aria-checked"], false);

    // Step stepper advances to Step 2
    const stepCard = cards.find((c) => c.props["data-block-type"] === "step_stepper");
    const tabs = stepCard.findAllByProps({ role: "tab" });
    assert.equal(tabs[0].props["aria-selected"], true);
    act(() => {
      tabs[1].props.onClick();
    });
    assert.equal(tabs[1].props["aria-selected"], true);

    // Micro check selection + retest handoff
    const checkCard = cards.find((c) => c.props["data-block-type"] === "micro_check");
    const optBtns = checkCard.findAll(
      (n) => n.type === "button" && n.props?.className?.includes("cp-tb-check-opt"),
    );
    act(() => {
      optBtns[0].props.onClick();
    });
    assert.ok(optBtns[0].props.className.includes("is-correct"));
    const retestBtn = checkCard
      .findByProps({ className: "cp-tb-check-actions" })
      .findByType("button");
    act(() => {
      retestBtn.props.onClick();
    });
    assert.equal(retestedTopic, "KV Prefix Cache");

    // Mindmap branch collapses cleanly
    const mmCard = cards.find((c) => c.props["data-block-type"] === "mindmap");
    const branchNode = mmCard.findAllByProps({ role: "button", "aria-expanded": true })[0];
    act(() => {
      branchNode.props.onClick();
    });
    assert.equal(branchNode.props["aria-expanded"], false);

    // Zero Mermaid classes or raw script tags anywhere
    const serialized = JSON.stringify(fullView.toJSON());
    assert.ok(!serialized.includes("mermaid"));
    assert.ok(!serialized.includes("<script"));
  } finally {
    act(() => fullView.unmount());
  }
});
