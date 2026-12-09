import assert from "node:assert/strict";
import test from "node:test";
import React from "react";
import { act, create } from "react-test-renderer";
import { MemoryRouter } from "react-router-dom";
import GenAISpanTree, {
  buildClientOtlpBundle,
  formatCnyCost,
} from "../src/components/observability/GenAISpanTree.tsx";
import ContextInspector from "../src/interview/chat/ContextInspector.tsx";
import Sidebar from "../src/components/Sidebar.tsx";
import { WorkspaceSessionProviderForTest } from "../src/interview/auth/AuthGate.tsx";
import Observatory from "../src/pages/Observatory.tsx";
import { getLocale, setLocale } from "../src/i18n.ts";

const flush = () => new Promise((resolve) => setImmediate(resolve));

function textOf(node) {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textOf).join(" ");
  if (typeof node === "object" && "children" in node) return textOf(node.children);
  return "";
}

const SAMPLE_SPANS = [
  {
    id: 1,
    otel_trace_id: "a".repeat(32),
    otel_span_id: "1111111111111111",
    parent_span_id: null,
    span_kind: "INTERNAL",
    name: "turn.study_chat",
    status: "OK",
    duration_ms: 1120,
    offset_ms: 0,
    depth: 0,
    cost_cny: 0.0024,
    attributes: { "gen_ai.operation.name": "agent_turn" },
  },
  {
    id: 2,
    otel_trace_id: "a".repeat(32),
    otel_span_id: "2222222222222222",
    parent_span_id: "1111111111111111",
    span_kind: "LLM",
    name: "gen_ai.chat · Round 2",
    status: "OK",
    duration_ms: 290,
    offset_ms: 420,
    depth: 1,
    cost_cny: 0.0006,
    attributes: {
      "gen_ai.system": "deepseek",
      "gen_ai.request.model": "deepseek-chat",
      "gen_ai.usage.input_tokens": 2480,
      "gen_ai.usage.cached_tokens": 1786,
      cache_savings_cny: 0.0042,
      "retrieval.chunk_ids": ["chk_a1_04", "chk_a1_19"],
      "interviewbuddy.io_summary": "prefix cached 1,786 tok -> tool_calls=[search_code]",
    },
  },
  {
    id: 3,
    otel_trace_id: "a".repeat(32),
    otel_span_id: "3333333333333333",
    parent_span_id: "1111111111111111",
    span_kind: "LLM",
    name: "gen_ai.chat · Retry",
    status: "HEALED",
    duration_ms: 185,
    offset_ms: 730,
    depth: 1,
    cost_cny: 0.0,
    attributes: {
      "gen_ai.system": "deepseek",
      "gen_ai.request.model": "deepseek-chat",
      "error.type": "context_length_exceeded",
      "interviewbuddy.self_healed": true,
    },
  },
  {
    id: 4,
    otel_trace_id: "a".repeat(32),
    otel_span_id: "4444444444444444",
    parent_span_id: "3333333333333333",
    span_kind: "TOOL",
    name: "tool.read_file",
    status: "ERROR",
    duration_ms: 120,
    offset_ms: 760,
    depth: 2,
    cost_cny: null,
    attributes: {
      "tool.name": "read_file",
      "error.type": "timeout",
    },
  },
];

test("K3 GenAISpanTree renders hierarchy, status tones, switches Inspector Card on click, and exports valid OTLP JSON", async () => {
  let exported = false;
  let tree;
  await act(async () => {
    tree = create(
      React.createElement(GenAISpanTree, {
        shortCode: "TR-8F2A1C",
        otelTraceId: "a".repeat(32),
        spans: SAMPLE_SPANS,
        totalDurationMs: 1120,
        totalCostCny: 0.0024,
        cacheHitRate: 0.72,
        cacheSavingsCny: 0.0042,
        locale: "zh-CN",
        onExportOtlp: () => {
          exported = true;
        },
      }),
    );
  });
  try {
    const jsonText = textOf(tree.toJSON());
    assert.match(jsonText, /TR-8F2A1C/);
    assert.match(jsonText, /72%/);
    assert.match(jsonText, /deepseek-chat/);
    assert.match(jsonText, /chk_a1_04/);

    const options = tree.root.findAllByProps({ role: "option" });
    assert.equal(options.length, 4);
    assert.equal(options[0].props.style.paddingLeft, "12px");
    assert.equal(options[3].props.style.paddingLeft, "44px"); // depth=2 -> 12 + 32

    // Click the ERROR tool span row -> inspector switches to tool.read_file & parent 33333333 & unknown cost
    await act(async () => {
      options[3].props.onClick();
    });
    const inspectorText = textOf(
      tree.root.findByProps({ "data-testid": "span-inspector-card" }),
    );
    assert.match(inspectorText, /tool\.read_file/);
    assert.match(inspectorText, /parent: 33333333/);
    assert.match(inspectorText, /error\.type=timeout/);

    // Export OTLP button triggers handler
    const exportBtn = tree.root.findByProps({ className: "cp-otel-export-btn" });
    await act(async () => {
      exportBtn.props.onClick();
    });
    assert.equal(exported, true);

    const bundle = buildClientOtlpBundle("TR-8F2A1C", "a".repeat(32), SAMPLE_SPANS);
    assert.equal(bundle.resourceSpans[0].scopeSpans[0].spans.length, 4);
    assert.equal(bundle.resourceSpans[0].scopeSpans[0].spans[3].parentSpanId, "3333333333333333");
    assert.equal(formatCnyCost(null, "Unknown"), "Unknown");
  } finally {
    await act(async () => tree.unmount());
  }
});

test("K3 ContextInspector renders OTel GenAI Span Tree in trace tab with English localization free of leaked CJK", async () => {
  const prevLocale = getLocale();
  setLocale("en");
  let tree;
  try {
    await act(async () => {
      tree = create(
        React.createElement(
          MemoryRouter,
          { future: { v7_startTransition: true, v7_relativeSplatPath: true } },
          React.createElement(ContextInspector, {
            open: true,
            tab: "trace",
            onTabChange: () => {},
            onClose: () => {},
            sources: [],
            memoryRefreshKey: 0,
            pendingMemoryCount: 0,
            onPendingCountChange: () => {},
            pressure: "realistic",
            onPressureChange: () => {},
            interruptEnabled: false,
            onInterruptEnabledChange: () => {},
            inspectedMessage: {
              id: 88,
              role: "assistant",
              request_id: "req-88",
              content: "Verified answer.",
              status: "completed",
              attempt: 1,
              model: "deepseek-chat",
              trace: {
                stage: "completed",
                model: "deepseek-chat",
                duration_ms: 1120,
                trace_short_code: "TR-8F2A1C",
                latency: { first_visible_body_ms: 202 },
                prefix_cache: {
                  prompt_tokens: 2480,
                  cached_tokens: 1786,
                  cache_hit_rate: 0.72,
                  cache_savings_cny: 0.0042,
                },
                spans: SAMPLE_SPANS,
              },
            },
          }),
        ),
      );
    });
    const rendered = textOf(tree.toJSON());
    assert.match(rendered, /OTel GenAI Span Tree/);
    assert.match(rendered, /TR-8F2A1C/);
    assert.match(rendered, /72%/);
    assert.match(rendered, /202ms/);
    assert.doesNotMatch(rendered, /[\u4e00-\u9fff]/, "English trace drawer must not leak CJK text");
  } finally {
    if (tree) await act(async () => tree.unmount());
    setLocale(prevLocale);
  }
});

test("K3 Observatory expands a trace into interactive GenAISpanTree and hits /otlp endpoint on export", async () => {
  const prevFetch = globalThis.fetch;
  const requestedUrls = [];
  globalThis.fetch = async (url) => {
    const pathname = new URL(String(url), "http://localhost").pathname;
    requestedUrls.push(pathname);
    if (pathname.endsWith("/observatory")) {
      return Response.json({
        stats: { total_runs: 1, success_rate: 100, avg_latency_ms: 1120, cost_cny: 0.0024, failures: 0 },
        cache_summary: { cache_hit_rate: 0.72, cached_tokens: 1786, cache_savings_cny: 0.0042, healed_count: 1 },
        engines: [],
        recent_failures: [],
      });
    }
    if (pathname.endsWith("/observatory/traces")) {
      return Response.json({
        items: [
          {
            id: 7,
            short_code: "TR-LIVE07",
            otel_trace_id: "b".repeat(32),
            kind: "study_chat",
            title: "Study Chat Turn",
            status: "SUCCESS",
            duration_ms: 1120,
            cost_cny: 0.0024,
            span_count: 4,
            cache_hit_rate: 0.72,
          },
        ],
      });
    }
    if (pathname.endsWith("/observatory/traces/7")) {
      return Response.json({
        id: 7,
        short_code: "TR-LIVE07",
        otel_trace_id: "b".repeat(32),
        kind: "study_chat",
        title: "Study Chat Turn",
        status: "SUCCESS",
        duration_ms: 1120,
        cost_cny: 0.0024,
        spans: SAMPLE_SPANS,
      });
    }
    if (pathname.endsWith("/observatory/traces/7/otlp")) {
      return Response.json({ resourceSpans: [{ scopeSpans: [{ spans: [] }] }] });
    }
    if (pathname.endsWith("/observatory/decisions")) {
      return Response.json({ items: [] });
    }
    return Response.json({
      users: { total: 1, active_1d: 1, active_7d: 1, active_30d: 1 },
      events_total: 0,
      top_events: [],
      top_pages: [],
      devices: [],
      regions: [],
      locales: [],
      trend: [],
    });
  };
  let tree;
  try {
    await act(async () => {
      tree = create(
        React.createElement(
          MemoryRouter,
          { future: { v7_startTransition: true, v7_relativeSplatPath: true } },
          React.createElement(Observatory),
        ),
      );
      await flush();
    });
    const traceRow = tree.root.findAllByProps({ className: "list-row" }).find((el) =>
      textOf(el).includes("TR-LIVE07"),
    );
    assert.ok(traceRow, "Expected TR-LIVE07 row in Observatory");
    await act(async () => {
      traceRow.props.onClick();
      await flush();
    });
    const treeNode = tree.root.findByProps({ "data-testid": "genai-span-tree" });
    assert.match(textOf(treeNode), /TR-LIVE07/);

    const exportBtn = tree.root.findByProps({ className: "cp-otel-export-btn" });
    await act(async () => {
      exportBtn.props.onClick();
      await flush();
    });
    assert.ok(requestedUrls.includes("/api/v1/observatory/traces/7/otlp"));
  } finally {
    if (tree) await act(async () => tree.unmount());
    globalThis.fetch = prevFetch;
  }
});

test("K5 dual-role gating hides trace inspector tab and /observatory nav link from standard accounts while showing them to developers", async () => {
  const prevLocale = getLocale();
  const prevFetch = globalThis.fetch;
  const fetchedUrls = [];
  globalThis.fetch = async (url) => {
    fetchedUrls.push(new URL(String(url), "http://localhost").pathname);
    return Response.json({ items: [] });
  };
  setLocale("en");
  let stdTree;
  let devTree;
  let stdSide;
  let devSide;
  try {
    // 1. Standard user: ContextInspector hides "Trace" tab and never fetches /observatory/traces/* even if tab="trace"
    await act(async () => {
      stdTree = create(
        React.createElement(
          MemoryRouter,
          { future: { v7_startTransition: true, v7_relativeSplatPath: true } },
          React.createElement(
            WorkspaceSessionProviderForTest,
            { isOwner: false, isDeveloper: false, accountTier: "standard" },
            React.createElement(ContextInspector, {
              open: true,
              tab: "trace",
              onTabChange: () => {},
              onClose: () => {},
              sources: [],
              memoryRefreshKey: 0,
              pendingMemoryCount: 0,
              onPendingCountChange: () => {},
              pressure: "realistic",
              onPressureChange: () => {},
              interruptEnabled: false,
              onInterruptEnabledChange: () => {},
              inspectedMessage: {
                id: 91,
                role: "assistant",
                request_id: "req-91",
                content: "Clean coaching answer.",
                status: "completed",
                attempt: 1,
                trace: { stage: "completed", trace_db_id: 99, trace_short_code: "TR-HIDDEN91", spans: [] },
              },
            }),
          ),
        ),
      );
      await flush();
    });
    const stdRadios = stdTree.root.findAllByProps({ role: "radio" }).map((el) => textOf(el));
    assert.ok(!stdRadios.some((lbl) => /Trace|轨迹/.test(lbl)), "Standard account must NOT see Trace tab");
    assert.equal(stdTree.root.findAllByProps({ "data-testid": "genai-span-tree" }).length, 0);
    assert.equal(
      fetchedUrls.some((u) => u.includes("/observatory")),
      false,
      "Standard account must NEVER fetch /observatory endpoints",
    );

    // 2. Developer user: ContextInspector shows "Trace" tab and renders GenAISpanTree
    await act(async () => {
      devTree = create(
        React.createElement(
          MemoryRouter,
          { future: { v7_startTransition: true, v7_relativeSplatPath: true } },
          React.createElement(
            WorkspaceSessionProviderForTest,
            { isOwner: false, isDeveloper: true, accountTier: "developer" },
            React.createElement(ContextInspector, {
              open: true,
              tab: "trace",
              onTabChange: () => {},
              onClose: () => {},
              sources: [],
              memoryRefreshKey: 0,
              pendingMemoryCount: 0,
              onPendingCountChange: () => {},
              pressure: "realistic",
              onPressureChange: () => {},
              interruptEnabled: false,
              onInterruptEnabledChange: () => {},
              inspectedMessage: {
                id: 92,
                role: "assistant",
                request_id: "req-92",
                content: "Developer view.",
                status: "completed",
                attempt: 1,
                trace: { stage: "completed", trace_short_code: "TR-DEV92", spans: SAMPLE_SPANS },
              },
            }),
          ),
        ),
      );
      await flush();
    });
    const devRadios = devTree.root.findAllByProps({ role: "radio" }).map((el) => textOf(el));
    assert.ok(devRadios.some((lbl) => /Trace|轨迹/.test(lbl)), "Developer account must see Trace tab");
    assert.equal(devTree.root.findAllByProps({ "data-testid": "genai-span-tree" }).length, 1);

    // 3. Sidebar hides /observatory for standard accounts and shows /observatory for developers
    const personalWs = { kind: "personal", label: "Workspace", name: "demo", openSwitcher: () => {} };
    await act(async () => {
      stdSide = create(
        React.createElement(
          MemoryRouter,
          { future: { v7_startTransition: true, v7_relativeSplatPath: true } },
          React.createElement(
            WorkspaceSessionProviderForTest,
            { isOwner: false, isDeveloper: false, accountTier: "standard" },
            React.createElement(Sidebar, { workspace: personalWs }),
          ),
        ),
      );
      devSide = create(
        React.createElement(
          MemoryRouter,
          { future: { v7_startTransition: true, v7_relativeSplatPath: true } },
          React.createElement(
            WorkspaceSessionProviderForTest,
            { isOwner: false, isDeveloper: true, accountTier: "developer" },
            React.createElement(Sidebar, { workspace: personalWs }),
          ),
        ),
      );
    });
    const stdLinks = stdSide.root.findAllByType("a").map((a) => a.props.href);
    const devLinks = devSide.root.findAllByType("a").map((a) => a.props.href);
    assert.equal(stdLinks.includes("/observatory"), false, "Standard account must NOT see /observatory nav link");
    assert.equal(devLinks.includes("/observatory"), true, "Developer account must see /observatory nav link");
  } finally {
    if (stdTree) await act(async () => stdTree.unmount());
    if (devTree) await act(async () => devTree.unmount());
    if (stdSide) await act(async () => stdSide.unmount());
    if (devSide) await act(async () => devSide.unmount());
    globalThis.fetch = prevFetch;
    setLocale(prevLocale);
  }
});
