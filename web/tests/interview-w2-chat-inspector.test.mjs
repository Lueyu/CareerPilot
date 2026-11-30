import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { createMemoryRouter, MemoryRouter, RouterProvider } from "react-router-dom";
import { workspaceStorageKey } from "../src/api/client.ts";
import { getLocale, setLocale } from "../src/i18n.ts";
import InterviewBrief from "../src/interview/InterviewBrief.tsx";
import ChatWorkspace from "../src/interview/chat/ChatWorkspace.tsx";
import { ContextInspector } from "../src/interview/chat/ContextInspector.tsx";
import MockInterviewGuide from "../src/interview/chat/MockInterviewGuide.tsx";

const CHAT_CSS_PATH = new URL("../src/interview/chat/chat.css", import.meta.url);
const BRIEF_PATH = new URL("../src/interview/InterviewBrief.tsx", import.meta.url);
const INSPECTOR_PATH = new URL("../src/interview/chat/ContextInspector.tsx", import.meta.url);
const COMPOSER_PATH = new URL("../src/interview/chat/Composer.tsx", import.meta.url);
const MOCK_GUIDE_PATH = new URL("../src/interview/chat/MockInterviewGuide.tsx", import.meta.url);
const WORKSPACE_PATH = new URL("../src/interview/chat/ChatWorkspace.tsx", import.meta.url);

function textContent(node) {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textContent).join(" ");
  if (typeof node === "object" && "children" in node) return textContent(node.children);
  return "";
}

function createMemoryStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem(key) {
      return map.has(key) ? map.get(key) : null;
    },
    setItem(key, value) {
      map.set(key, String(value));
    },
    removeItem(key) {
      map.delete(key);
    },
    clear() {
      map.clear();
    },
    _map: map,
  };
}

class FocusableElement {
  isConnected = true;
  focused = false;
  focus() {
    this.focused = true;
    globalThis.document.activeElement = this;
  }
}

function setupEnv({ initialStorage = {}, mobileOverlay = false } = {}) {
  const previousLocale = getLocale();
  const prevDescriptors = {
    window: Object.getOwnPropertyDescriptor(globalThis, "window"),
    document: Object.getOwnPropertyDescriptor(globalThis, "document"),
    localStorage: Object.getOwnPropertyDescriptor(globalThis, "localStorage"),
    fetch: Object.getOwnPropertyDescriptor(globalThis, "fetch"),
    HTMLElement: Object.getOwnPropertyDescriptor(globalThis, "HTMLElement"),
  };

  const localStorage = createMemoryStorage(initialStorage);
  const viewport = Object.assign(new EventTarget(), {
    localStorage,
    navigator: { language: "zh-CN", languages: ["zh-CN"] },
    matchMedia: (query) =>
      Object.assign(new EventTarget(), {
        matches: mobileOverlay && /max-width:\s*(1120|768)px/.test(String(query)),
      }),
    getComputedStyle: () => ({ lineHeight: "22px" }),
  });

  Object.defineProperty(globalThis, "window", { value: viewport, configurable: true, writable: true });
  Object.defineProperty(globalThis, "localStorage", { value: localStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "HTMLElement", { value: FocusableElement, configurable: true, writable: true });
  Object.defineProperty(globalThis, "document", {
    value: {
      activeElement: null,
      documentElement: { dataset: {} },
    },
    configurable: true,
    writable: true,
  });

  const cleanup = () => {
    setLocale(previousLocale);
    for (const [key, desc] of Object.entries(prevDescriptors)) {
      if (desc) Object.defineProperty(globalThis, key, desc);
      else delete globalThis[key];
    }
  };

  return { viewport, localStorage, cleanup };
}

function findButtonByText(root, pattern) {
  const regex = pattern instanceof RegExp ? pattern : new RegExp(pattern);
  return root.findAllByType("button").find((btn) => regex.test(textContent(btn)));
}

function findAllByClass(root, className) {
  return root.findAll((node) => {
    const cls = String(node.props?.className ?? "");
    return cls.split(/\s+/).includes(className);
  });
}

function makeDashboardFixture() {
  return {
    workspace: { id: 1, slug: "personal", name: "Personal", target_role: "AI Agent Engineer", target_level: "L5", is_demo: false },
    stats: { evidence_total: 6, pending_skills: 2, today_tasks: 2, pending_imports: 0 },
    gap: 1.2,
    domains: [
      { key: "rag", name: "RAG Architecture", weight_pct: 30, target_level: 4, level: 2, status: "BELOW_TARGET", confidence: 0.7, evidence_coverage: 0.6 },
    ],
    today_tasks: [
      { id: 101, title: "Review RAG chunking tradeoffs", kind: "practice", est_minutes: 15, status: "TODO" },
      { id: 102, title: "System design cache invalidation", kind: "practice", est_minutes: 20, status: "TODO" },
    ],
    pending_imports: [],
    recent_activity: [
      { id: 11, title: "Agent Tool Calling Drill", kind: "exam", score: 86 },
    ],
  };
}

// ============================================================================
// 1. InterviewBrief: collapsible single-line strip, dismiss, bilingual
// ============================================================================

test("InterviewBrief starts collapsed as single-line strip, expands actions/evidence, dismisses for today, and is 100% bilingual", async () => {
  const env = setupEnv();
  const memoryEvents = [];
  env.viewport.addEventListener("interview-memory-open", () => memoryEvents.push(true));

  globalThis.fetch = async (url) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if (path.endsWith("/dashboard")) return Response.json(makeDashboardFixture());
    return Response.json({ items: [] });
  };

  let view;
  try {
    setLocale("zh-CN");
    await act(async () => {
      view = create(h(MemoryRouter, null, h(InterviewBrief)));
    });

    // Collapsed by default: single-line summary visible, expanded drawer hidden
    const toggleBtn = () => view.root.findAllByType("button").find((b) => b.props["aria-expanded"] !== undefined);
    assert.ok(toggleBtn(), "Expected expand toggle button with aria-expanded");
    assert.equal(toggleBtn().props["aria-expanded"], false);

    const collapsedZh = textContent(view.toJSON());
    assert.match(collapsedZh, /今天还有 2 项任务/);
    assert.match(collapsedZh, /Review RAG chunking tradeoffs/);
    assert.equal(collapsedZh.includes("查看备战计划"), false, "Expanded quick links must stay hidden while collapsed");
    assert.equal(collapsedZh.includes("Agent Tool Calling Drill"), false, "Evidence list must stay hidden while collapsed");

    // Expand drawer
    await act(async () => {
      toggleBtn().props.onClick();
    });
    assert.equal(toggleBtn().props["aria-expanded"], true);
    const expandedZh = textContent(view.toJSON());
    assert.match(expandedZh, /查看备战计划/);
    assert.match(expandedZh, /打开记忆审核/);
    assert.match(expandedZh, /RAG Architecture/);
    assert.match(expandedZh, /Agent Tool Calling Drill/);
    assert.match(expandedZh, /86 分/);

    // Verify prep plan link & memory event dispatch
    const prepLink = view.root.findAllByType("a").find((a) => String(a.props.href ?? "").includes("/chat?topic="));
    assert.ok(prepLink, "Expected prep plan link to /chat?topic=...");
    const memBtn = findButtonByText(view.root, /打开记忆审核/);
    assert.ok(memBtn, "Expected Open memory review button");
    await act(async () => {
      memBtn.props.onClick();
    });
    assert.equal(memoryEvents.length, 1);

    // Switch to English: zero hardcoded Chinese characters
    await act(async () => {
      setLocale("en");
    });
    const expandedEn = textContent(view.toJSON());
    assert.match(expandedEn, /2 tasks remaining today/);
    assert.match(expandedEn, /View prep plan/);
    assert.match(expandedEn, /Open memory review/);
    assert.match(expandedEn, /Agent Tool Calling Drill/);
    assert.equal(/[\u4e00-\u9fff]/.test(expandedEn), false, `Found leaked CJK in English InterviewBrief: ${expandedEn}`);

    // Dismiss for today persists key and hides brief
    const dismissBtn = view.root
      .findAllByType("button")
      .find((b) => /Dismiss|不再显示/i.test(`${b.props["aria-label"] ?? ""} ${textContent(b)}`));
    assert.ok(dismissBtn, "Expected dismiss-for-today button");
    await act(async () => {
      dismissBtn.props.onClick();
    });
    assert.equal(view.toJSON(), null, "InterviewBrief must hide after dismiss");
    const savedKey = [...env.localStorage._map.keys()].find((k) => k.includes("interview-brief-dismissed-"));
    assert.ok(savedKey, "Dismissal must persist under workspaceStorageKey('interview-brief-dismissed-' + day)");
    assert.equal(env.localStorage.getItem(savedKey), "1");
  } finally {
    if (view) await act(async () => view.unmount());
    env.cleanup();
  }
});

// ============================================================================
// 2. Clean 80% default Chat canvas & on-demand MockInterviewGuide reveal
// ============================================================================

test("Blank /chat hides MockInterviewGuide by default and reveals it via Composer mock tab or ?skill=mock", async () => {
  const env = setupEnv();
  globalThis.fetch = async (url) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if (path.endsWith("/dashboard")) return Response.json(makeDashboardFixture());
    return Response.json({ items: [] });
  };

  const router = createMemoryRouter(
    [{ path: "/chat", element: h(ChatWorkspace) }],
    { initialEntries: ["/chat"] },
  );

  let view;
  try {
    setLocale("zh-CN");
    await act(async () => {
      view = create(h(RouterProvider, { router }));
    });

    // Blank /chat must NOT dump MockInterviewGuide intro card
    assert.equal(view.root.findAllByType(MockInterviewGuide).length, 0, "Blank /chat must not mount MockInterviewGuide by default");
    assert.ok(findAllByClass(view.root, "ia-chat-starters").length === 1, "Blank /chat should render clean starters");
    assert.equal(view.root.findAllByType("textarea").length, 1, "Blank /chat should render exactly one textarea");

    // Click Composer LiquidSegmented "模拟面试" mode -> reveals MockInterviewGuide
    const modeGroup = view.root.findAllByProps({ role: "radiogroup" }).find((g) => /模式|Mode/i.test(String(g.props["aria-label"] ?? "")));
    assert.ok(modeGroup, "Expected Composer LiquidSegmented mode switcher");
    const mockRadio = modeGroup.findAllByProps({ role: "radio" }).find((r) => /模拟面试/.test(textContent(r)));
    assert.ok(mockRadio, "Expected Mock interview mode radio option");
    await act(async () => {
      mockRadio.props.onClick();
    });
    assert.equal(view.root.findAllByType(MockInterviewGuide).length, 1, "Selecting Mock mode must display MockInterviewGuide");
    assert.equal(view.root.findAllByType("textarea").length, 1, "Mock intro must still keep only one textarea");
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
    env.cleanup();
  }

  // Deep link /chat?skill=mock displays MockInterviewGuide immediately
  const skillEnv = setupEnv();
  globalThis.fetch = async (url) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if (path.endsWith("/dashboard")) return Response.json(makeDashboardFixture());
    return Response.json({ items: [] });
  };
  const skillRouter = createMemoryRouter(
    [{ path: "/chat", element: h(ChatWorkspace) }],
    { initialEntries: ["/chat?skill=mock"] },
  );
  let skillView;
  try {
    setLocale("zh-CN");
    await act(async () => {
      skillView = create(h(RouterProvider, { router: skillRouter }));
    });
    assert.equal(skillView.root.findAllByType(MockInterviewGuide).length, 1, "?skill=mock must display MockInterviewGuide");
  } finally {
    if (skillView) await act(async () => skillView.unmount());
    skillRouter.dispose();
    skillEnv.cleanup();
  }
});

// ============================================================================
// 3. On-demand Summon Pills: Pressure, Exam Builder, Podcast Popover
// ============================================================================

test("Composer Summon Pills toggle Pressure inspector with live RotaryKnob sync, inline Exam config, and Podcast popover", async () => {
  const env = setupEnv();
  globalThis.fetch = async (url) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if (path.endsWith("/dashboard")) return Response.json(makeDashboardFixture());
    return Response.json({ items: [] });
  };

  const router = createMemoryRouter(
    [
      {
        path: "/chat",
        element: h(ChatWorkspace, {
          renderExamConfig: () => h("div", { "data-testid": "inline-exam-capsule" }, "Mock Exam Builder"),
        }),
      },
      { path: "/library/podcasts", element: h("div", null, "Podcasts") },
    ],
    { initialEntries: ["/chat"] },
  );

  let view;
  try {
    setLocale("zh-CN");
    await act(async () => {
      view = create(h(RouterProvider, { router }));
    });

    const pressurePill = () => view.root.findByProps({ "data-summon": "pressure" });
    const examPill = () => view.root.findByProps({ "data-summon": "exam" });
    const podcastPill = () => view.root.findByProps({ "data-summon": "podcast" });

    // Default pressure is realistic
    assert.match(textContent(pressurePill()), /压力\s*·\s*真实/);
    assert.equal(
      view.root.findByProps({ className: "ia-chat-workspace" }).props["data-inspector-open"],
      "false",
    );

    // Click Pressure pill -> opens ContextInspector on "pressure" tab with RotaryKnob & HardwareToggle
    await act(async () => {
      pressurePill().props.onClick();
    });
    assert.equal(
      view.root.findByProps({ className: "ia-chat-workspace" }).props["data-inspector-open"],
      "true",
    );
    const inspector = view.root.findByProps({ className: "ia-inspector" });
    assert.equal(inspector.props["data-inspector-tab"], "pressure");

    // Rotate knob to "stress" via detent button -> updates pill label live & persists
    const stressDetent = inspector
      .findAllByType("button")
      .find((b) => String(b.props.className ?? "").includes("cp-knob-detent-btn") && /压力/.test(textContent(b)));
    assert.ok(stressDetent, "Expected Stress detent button inside RotaryKnob");
    await act(async () => {
      stressDetent.props.onClick();
    });
    assert.match(textContent(pressurePill()), /压力\s*·\s*压力/);
    assert.equal(env.localStorage.getItem(workspaceStorageKey("cp-interviewer-pressure")), "stress");

    // Toggle HardwareToggle for follow-up interruptions -> persists
    const hwToggle = inspector.findByProps({ role: "switch" });
    assert.equal(hwToggle.props["aria-checked"], false);
    await act(async () => {
      hwToggle.props.onClick();
    });
    assert.equal(inspector.findByProps({ role: "switch" }).props["aria-checked"], true);
    assert.equal(env.localStorage.getItem(workspaceStorageKey("cp-interviewer-interrupt")), "1");

    // Clicking Pressure pill again closes inspector
    await act(async () => {
      pressurePill().props.onClick();
    });
    assert.equal(view.root.findAllByProps({ className: "ia-inspector" }).length, 0);

    // Exam Builder pill summons & toggles off inline Exam Config
    assert.equal(view.root.findAllByProps({ "data-testid": "inline-exam-capsule" }).length, 0);
    await act(async () => {
      examPill().props.onClick();
    });
    assert.equal(view.root.findAllByProps({ "data-testid": "inline-exam-capsule" }).length, 1);
    await act(async () => {
      examPill().props.onClick();
    });
    assert.equal(view.root.findAllByProps({ "data-testid": "inline-exam-capsule" }).length, 0);

    // Podcast pill toggles lightweight commute podcast popover & dismisses on Escape
    assert.equal(findAllByClass(view.root, "ia-podcast-popover").length, 0);
    await act(async () => {
      podcastPill().props.onClick();
    });
    const popover = view.root.findByProps({ className: "ia-podcast-popover" });
    const podcastLink = popover.findAllByType("a").find((a) => String(a.props.href ?? "").includes("/library/podcasts"));
    assert.ok(podcastLink, "Podcast popover must link to /library/podcasts");
    await act(async () => {
      env.viewport.dispatchEvent(Object.assign(new Event("keydown", { cancelable: true }), { key: "Escape" }));
    });
    assert.equal(findAllByClass(view.root, "ia-podcast-popover").length, 0, "Escape must close podcast popover");
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
    env.cleanup();
  }
});

// ============================================================================
// 4. ContextInspector: 4 tabs, live badge, backdrop drag-out, Escape, focus restore
// ============================================================================

test("ContextInspector switches all 4 tabs, shows pending memory badge, guards drag-out backdrop, handles Escape, and restores overlay focus", async () => {
  const env = setupEnv({ mobileOverlay: true });
  const triggerBtn = new FocusableElement();
  globalThis.document.activeElement = triggerBtn;

  globalThis.fetch = async (url) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if (path.endsWith("/memory")) {
      return Response.json({
        items: [
          { id: 10, mtype: "UserFact", content: "Targeting Staff AI Engineer", status: "CANDIDATE", source: "user_statement" },
          { id: 11, mtype: "UserFact", content: "Prefers concise feedback", status: "ACTIVE", source: "user_statement" },
        ],
      });
    }
    if (path.endsWith("/memory-candidates")) return Response.json({ items: [] });
    return Response.json({ items: [] });
  };

  let currentTab = "memory";
  let isOpen = true;
  let pendingCount = 0;
  let currentPressure = "realistic";
  let currentInterrupt = false;
  let closeCalls = 0;

  const sampleMessage = {
    id: 42,
    role: "assistant",
    agent_role: "interviewer",
    request_id: "req-42",
    content: "## Retrieval Tradeoffs\n\nHybrid search improves recall.\n```study-blocks\n[]\n```",
    status: "completed",
    attempt: 1,
    action: "interview",
    model: "gpt-4.1-mini",
    sources: [{ kind: "repo", id: 1, label: "retriever.py", text: "BM25 + dense vector fusion" }],
    trace: {
      stage: "completed",
      model: "gpt-4.1-mini",
      totalMs: 1420,
      steps: [
        { label: "Retrieve context", stage: "retrieving", durationMs: 320 },
        { label: "Draft answer", stage: "generating", durationMs: 1100 },
      ],
    },
  };

  const renderInspector = () =>
    h(
      MemoryRouter,
      null,
      h(ContextInspector, {
        open: isOpen,
        tab: currentTab,
        onTabChange: (next) => {
          currentTab = next;
          view.update(renderInspector());
        },
        onClose: () => {
          closeCalls += 1;
          isOpen = false;
          view.update(renderInspector());
        },
        sources: sampleMessage.sources,
        memoryRefreshKey: 0,
        pendingMemoryCount: pendingCount,
        onPendingCountChange: (count) => {
          pendingCount = count;
          view.update(renderInspector());
        },
        inspectedMessage: sampleMessage,
        pressure: currentPressure,
        onPressureChange: (next) => {
          currentPressure = next;
          view.update(renderInspector());
        },
        interruptEnabled: currentInterrupt,
        onInterruptEnabledChange: (next) => {
          currentInterrupt = next;
          view.update(renderInspector());
        },
      }),
    );

  let view;
  try {
    setLocale("zh-CN");
    await act(async () => {
      view = create(renderInspector());
    });

    // Memory tab embeds MemoryPanel and surfaces pending badge "1"
    const memoryTabRadio = view.root
      .findAllByProps({ role: "radio" })
      .find((r) => /记忆/.test(textContent(r)));
    assert.ok(memoryTabRadio, "Expected Memory radio tab");
    assert.match(textContent(memoryTabRadio), /1/, "Memory tab must show live pending badge");
    assert.match(textContent(view.toJSON()), /Targeting Staff AI Engineer/);

    // Switch to Reference tab
    const refRadio = view.root.findAllByProps({ role: "radio" }).find((r) => /解析/.test(textContent(r)));
    await act(async () => {
      refRadio.props.onClick();
    });
    const refText = textContent(view.toJSON());
    assert.match(refText, /Hybrid search improves recall/);
    assert.match(refText, /retriever\.py/);
    assert.equal(refText.includes("study-blocks"), false, "Reference tab must strip raw study-blocks fence");

    // Switch to Trace tab
    const traceRadio = view.root.findAllByProps({ role: "radio" }).find((r) => /轨迹/.test(textContent(r)));
    await act(async () => {
      traceRadio.props.onClick();
    });
    const traceText = textContent(view.toJSON());
    assert.match(traceText, /#42/);
    assert.match(traceText, /gpt-4\.1-mini/);
    assert.match(traceText, /Retrieve context/);
    assert.match(traceText, /1\.42s|1420/);
    const settingsLink = view.root.findAllByType("a").find((a) => String(a.props.href ?? "") === "/settings");
    assert.ok(settingsLink, "Trace tab must link to /settings Runtime Diagnostics & OTel Trace");

    // Switch to Pressure tab and verify bilingual en mode has zero CJK
    const pressureRadio = view.root.findAllByProps({ role: "radio" }).find((r) => /压力/.test(textContent(r)));
    await act(async () => {
      pressureRadio.props.onClick();
    });
    await act(async () => {
      setLocale("en");
    });
    const enInspector = textContent(view.toJSON());
    assert.match(enInspector, /INTERVIEWER PRESSURE/i);
    assert.match(enInspector, /Allow follow-up interruptions/);
    assert.equal(/[\u4e00-\u9fff]/.test(enInspector), false, `Found CJK in English ContextInspector: ${enInspector}`);

    // Drag-out on backdrop must NOT close
    const backdrop = view.root.findByProps({ className: "ia-inspector-backdrop" });
    const fakeBackdrop = {};
    const fakeInner = {};
    await act(async () => {
      backdrop.props.onMouseDown({ target: fakeInner, currentTarget: fakeBackdrop });
      backdrop.props.onClick({ target: fakeBackdrop, currentTarget: fakeBackdrop });
    });
    assert.equal(closeCalls, 0, "Drag-out onto backdrop must not close ContextInspector");

    // Ignored Escape (isComposing / defaultPrevented) must NOT close
    await act(async () => {
      env.viewport.dispatchEvent(Object.assign(new Event("keydown", { cancelable: true }), { key: "Escape", isComposing: true }));
    });
    assert.equal(closeCalls, 0);

    // Real Escape closes ContextInspector and restores focus to triggerBtn in mobile overlay
    await act(async () => {
      env.viewport.dispatchEvent(Object.assign(new Event("keydown", { cancelable: true }), { key: "Escape" }));
    });
    assert.equal(closeCalls, 1);
    assert.equal(view.toJSON(), null);
    assert.equal(triggerBtn.focused, true, "Closing mobile/tablet overlay inspector must restore previous focus");
  } finally {
    if (view) await act(async () => view.unmount());
    env.cleanup();
  }
});

// ============================================================================
// 5. Assistant trust layer & AIThinkingOrb + SSE trace accumulation
// ============================================================================

test("Assistant reply renders collapsed trust bar opening inspector tabs and AIThinkingOrb while generating", async () => {
  const env = setupEnv();
  const sseChunks = [
    'data: {"id":52,"status":"generating","content":"Thinking...","model":"gpt-4.1","attempt":1,"error":null,"stage":"检索知识库","reasoning":"Inspecting RAG notes"}\n\n',
  ];

  globalThis.fetch = async (url) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if (path.endsWith("/study/sessions/9/messages/52/stream")) {
      let sent = false;
      const stream = new ReadableStream({
        pull(controller) {
          if (!sent) {
            sent = true;
            controller.enqueue(new TextEncoder().encode(sseChunks[0]));
          }
          // keep open until aborted
        },
      });
      return new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } });
    }
    if (path.endsWith("/study/sessions/9")) {
      return Response.json({
        id: 9,
        title: "RAG Discussion",
        status: "active",
        context: {},
        messages: [
          { id: 50, request_id: "r1", role: "user", content: "Explain hybrid search", status: "completed", attempt: 1 },
          {
            id: 51,
            request_id: "r1",
            role: "assistant",
            agent_role: "coach",
            content: "Hybrid search blends BM25 and vector retrieval.",
            status: "completed",
            attempt: 1,
            model: "gpt-4.1-mini",
            sources: [{ kind: "note", id: 3, label: "RAG Notes", text: "RRF fusion" }],
            trace: {
              duration_ms: 850,
              steps: [{ label: "Retrieve notes", durationMs: 250 }],
            },
          },
          {
            id: 52,
            request_id: "r2",
            role: "assistant",
            agent_role: "coach",
            content: "",
            status: "generating",
            attempt: 1,
          },
        ],
      });
    }
    return Response.json({ items: [] });
  };

  const router = createMemoryRouter(
    [{ path: "/chat/:sessionId", element: h(ChatWorkspace) }],
    { initialEntries: ["/chat/9"] },
  );

  let view;
  try {
    setLocale("zh-CN");
    await act(async () => {
      view = create(h(RouterProvider, { router }));
      await new Promise((r) => setTimeout(r, 30));
    });

    // AIThinkingOrb displays with live streaming stage from SSE
    const orbWraps = findAllByClass(view.root, "cp-ai-orb-wrap");
    assert.equal(orbWraps.length, 1, "Generating message must render AIThinkingOrb");
    assert.match(textContent(orbWraps[0]), /检索知识库/);

    // Completed message #51 renders collapsed trust bar by default
    const trustToggle = view.root.findByProps({ className: "ia-trust-toggle" });
    assert.equal(trustToggle.props["aria-expanded"], false, "Assistant trust bar must be collapsed by default");
    assert.equal(findAllByClass(view.root, "ia-trust-details").length, 0);

    // Expanding trust bar shows inline trace details
    await act(async () => {
      trustToggle.props.onClick();
    });
    assert.equal(trustToggle.props["aria-expanded"], true);
    const details = view.root.findByProps({ className: "ia-trust-details" });
    assert.match(textContent(details), /gpt-4\.1-mini/);
    assert.match(textContent(details), /Retrieve notes/);

    // Clicking "完整解析" opens ContextInspector on reference tab for message #51
    const openRefBtn = findButtonByText(view.root, /完整解析/);
    assert.ok(openRefBtn, "Expected Full reference button on assistant message");
    await act(async () => {
      openRefBtn.props.onClick();
    });
    assert.equal(view.root.findByProps({ className: "ia-inspector" }).props["data-inspector-tab"], "reference");
    assert.match(textContent(view.root.findByProps({ className: "ia-inspector" })), /Hybrid search blends BM25/);

    // Clicking "执行轨迹" / "轨迹" opens ContextInspector on trace tab for message #51
    const openTraceBtn = findButtonByText(view.root, /轨迹/);
    assert.ok(openTraceBtn, "Expected Execution trace button on assistant message");
    await act(async () => {
      openTraceBtn.props.onClick();
    });
    assert.equal(view.root.findByProps({ className: "ia-inspector" }).props["data-inspector-tab"], "trace");
    assert.match(textContent(view.root.findByProps({ className: "ia-inspector" })), /#51/);
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
    env.cleanup();
  }
});

// ============================================================================
// 6. Unified Composer `/` keyboard nav + single-input Mock Interview answer mode
// ============================================================================

test("Composer slash menu supports ArrowDown/ArrowUp/Enter/Escape keyboard navigation", async () => {
  const env = setupEnv();
  globalThis.fetch = async (url) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if (path.endsWith("/dashboard")) return Response.json(makeDashboardFixture());
    return Response.json({ items: [] });
  };

  const router = createMemoryRouter(
    [{ path: "/chat", element: h(ChatWorkspace) }],
    { initialEntries: ["/chat"] },
  );

  let view;
  try {
    setLocale("zh-CN");
    await act(async () => {
      view = create(h(RouterProvider, { router }));
    });

    const inputEl = () => view.root.findByProps({ "aria-label": "聊天输入" });

    // Type "/" to open slash menu
    await act(async () => {
      inputEl().props.onChange({ target: { value: "/" } });
    });
    const entries = () => view.root.findAll((n) => n.type === "button" && n.props["aria-selected"] !== undefined);
    assert.ok(entries().length >= 6, "Slash palette should render keyboard-navigable entries with aria-selected");
    assert.equal(entries()[0].props["aria-selected"], true);

    // ArrowDown moves selection to second role ("exam")
    await act(async () => {
      inputEl().props.onKeyDown({ key: "ArrowDown", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(entries()[0].props["aria-selected"], false);
    assert.equal(entries()[1].props["aria-selected"], true);

    // ArrowUp moves selection back to first role ("interviewer")
    await act(async () => {
      inputEl().props.onKeyDown({ key: "ArrowUp", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(entries()[0].props["aria-selected"], true);

    // Enter executes highlighted item ("interviewer") and clears slash text
    await act(async () => {
      inputEl().props.onKeyDown({ key: "Enter", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(inputEl().props.value, "");
    assert.equal(findAllByClass(view.root, "ia-chat-palette").length, 0);
    assert.match(textContent(view.root.findByProps({ className: "ia-chat-selected" })), /面试官/);

    // Reopen with "/" and close with Escape
    await act(async () => {
      inputEl().props.onChange({ target: { value: "/" } });
    });
    assert.equal(findAllByClass(view.root, "ia-chat-palette").length, 1);
    await act(async () => {
      inputEl().props.onKeyDown({ key: "Escape", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(findAllByClass(view.root, "ia-chat-palette").length, 0);
    assert.equal(inputEl().props.value, "");
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
    env.cleanup();
  }
});

test("Mock Interview answer phase renders EXACTLY ONE textarea across ChatWorkspace, persists step draft, and submits strict mock_answer JSON", async () => {
  const env = setupEnv({
    initialStorage: {
      [workspaceStorageKey("cp-interviewer-pressure")]: "stress",
      [workspaceStorageKey("cp-interviewer-interrupt")]: "1",
    },
  });

  const postedPayloads = [];
  let shouldFailOnce = true;

  const mockRun = {
    id: "mock",
    run_id: "run-99",
    revision: 2,
    step_revision: 1,
    current: 0,
    status: "running",
    steps: ["准备", "自我介绍", "技术", "系统设计", "行为", "复盘"],
    skipped: [],
    completed_steps: [],
    boundary_message_id: 10,
  };
  const sessionFixture = {
    id: 15,
    title: "完整模拟面试",
    status: "active",
    context: { interview_workflow: mockRun },
    messages: [
      {
        id: 12,
        role: "assistant",
        agent_role: "interviewer",
        request_id: "q-1",
        content: "请介绍你的目标岗位和练习方向。",
        status: "completed",
        attempt: 1,
        workflow: { run_id: "run-99", step: 0, step_revision: 1, purpose: "mock_question" },
      },
    ],
  };

  globalThis.fetch = async (url, options = {}) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if (path.endsWith("/study/sessions/15/messages") && options.method === "POST") {
      postedPayloads.push(JSON.parse(String(options.body)));
      if (shouldFailOnce) {
        shouldFailOnce = false;
        return Response.json({ detail: "Temporary error" }, { status: 500 });
      }
      return Response.json({ status: "completed", assistant_message_id: 14 });
    }
    if (path.endsWith("/study/sessions/15")) {
      return Response.json(sessionFixture);
    }
    return Response.json({ items: [] });
  };

  const router = createMemoryRouter(
    [{ path: "/chat/:sessionId", element: h(ChatWorkspace) }],
    { initialEntries: ["/chat/15"] },
  );

  let view;
  const expectedDraftKey = workspaceStorageKey("mock-draft:15:run-99:0:1");
  const ALLOWED_MESSAGE_KEYS = new Set([
    "content",
    "agent_role",
    "action",
    "mode",
    "project_id",
    "agent_question_id",
    "purpose",
    "workflow_run_id",
    "workflow_step",
    "workflow_revision",
    "request_id",
  ]);

  try {
    setLocale("zh-CN");
    await act(async () => {
      view = create(h(RouterProvider, { router }));
    });

    // ZERO competing textareas: EXACTLY ONE textarea in entire ChatWorkspace!
    const allTextareas = view.root.findAllByType("textarea");
    assert.equal(allTextareas.length, 1, "Mock Interview answer phase must have EXACTLY ONE textarea in the entire DOM");
    const mockGuide = view.root.findByType(MockInterviewGuide);
    assert.equal(mockGuide.findAllByType("textarea").length, 0, "MockInterviewGuide must render ZERO textareas");

    // Composer displays unified mock stage banner and "提交回答" button
    const composerBox = view.root.findByProps({ className: "ia-chat-composer-box is-mock-answer" });
    assert.match(textContent(composerBox), /模拟面试作答/);
    assert.match(textContent(composerBox), /提交回答/);

    // Typing persists to per-step mock-draft key
    const answerText = "目标岗位是 AI Agent 工程师，重点练习系统设计。";
    await act(async () => {
      allTextareas[0].props.onChange({ target: { value: answerText } });
    });
    assert.equal(env.localStorage.getItem(expectedDraftKey), answerText);

    // Failed submit preserves step draft
    await act(async () => {
      await composerBox.props.onSubmit({ preventDefault() {} });
    });
    assert.equal(postedPayloads.length, 1);
    assert.equal(env.localStorage.getItem(expectedDraftKey), answerText, "Failed submit must preserve step draft");

    // Retry submit succeeds, clears step draft, and sends strict schema keys only
    await act(async () => {
      await composerBox.props.onSubmit({ preventDefault() {} });
    });
    assert.equal(postedPayloads.length, 2);
    assert.equal(env.localStorage.getItem(expectedDraftKey), null, "Successful submit must clear step draft");

    const payload = postedPayloads[1];
    assert.equal(payload.purpose, "mock_answer");
    assert.equal(payload.content, answerText, "User mock_answer text must never be mutated with pressure directive");
    assert.equal(payload.workflow_run_id, "run-99");
    assert.equal(payload.workflow_step, 0);
    assert.equal(payload.workflow_revision, 2);
    assert.equal(payload.request_id, postedPayloads[0].request_id, "Retry must reuse request_id");
    for (const key of Object.keys(payload)) {
      assert.ok(ALLOWED_MESSAGE_KEYS.has(key), `Unexpected extra JSON field in POST /messages: ${key}`);
    }

    // Dispatching topbar "interview-memory-open" opens ContextInspector on memory tab
    await act(async () => {
      env.viewport.dispatchEvent(new CustomEvent("interview-memory-open"));
    });
    assert.equal(view.root.findByProps({ className: "ia-inspector" }).props["data-inspector-tab"], "memory");
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
    env.cleanup();
  }
});

test("System-generated mock_question includes persisted pressure & interrupt directive with strict message schema", async () => {
  const env = setupEnv({
    initialStorage: {
      [workspaceStorageKey("cp-interviewer-pressure")]: "stress",
      [workspaceStorageKey("cp-interviewer-interrupt")]: "1",
    },
  });
  const posted = [];
  const ALLOWED_KEYS = new Set([
    "content",
    "agent_role",
    "action",
    "mode",
    "project_id",
    "agent_question_id",
    "purpose",
    "workflow_run_id",
    "workflow_step",
    "workflow_revision",
    "request_id",
  ]);
  const run = {
    id: "mock",
    run_id: "run-100",
    revision: 1,
    step_revision: 1,
    current: 0,
    status: "running",
    steps: ["准备", "自我介绍", "技术", "系统设计", "行为", "复盘"],
    skipped: [],
    completed_steps: [],
    boundary_message_id: 1,
  };
  globalThis.fetch = async (url, options = {}) => {
    const path = new URL(String(url), "http://localhost").pathname;
    if (path.endsWith("/study/sessions") && options.method === "POST") {
      return Response.json({ id: 20, title: "完整模拟面试", status: "active", context: {}, messages: [] });
    }
    if (path.endsWith("/study/sessions/20/interview-workflow") && options.method === "PATCH") {
      return Response.json(run);
    }
    if (path.endsWith("/study/sessions/20/messages") && options.method === "POST") {
      posted.push(JSON.parse(String(options.body)));
      return Response.json({ status: "completed", assistant_message_id: 2 });
    }
    if (path.endsWith("/study/sessions/20")) {
      return Response.json({ id: 20, title: "完整模拟面试", status: "active", context: { interview_workflow: run }, messages: [] });
    }
    if (path.endsWith("/dashboard")) return Response.json(makeDashboardFixture());
    return Response.json({ items: [] });
  };

  const router = createMemoryRouter(
    [
      { path: "/chat", element: h(ChatWorkspace) },
      { path: "/chat/:sessionId", element: h(ChatWorkspace) },
    ],
    { initialEntries: ["/chat?skill=mock"] },
  );

  let view;
  try {
    setLocale("zh-CN");
    await act(async () => {
      view = create(h(RouterProvider, { router }));
    });
    const startBtn = findButtonByText(view.root, /开始面试准备/);
    assert.ok(startBtn, "Expected Start interview preparation button");
    await act(async () => {
      startBtn.props.onClick();
    });
    assert.equal(posted.length, 1);
    assert.equal(posted[0].purpose, "mock_question");
    assert.match(posted[0].content, /压力追问/);
    assert.match(posted[0].content, /允许打断追问/);
    for (const key of Object.keys(posted[0])) {
      assert.ok(ALLOWED_KEYS.has(key), `Unexpected extra JSON field in mock_question POST: ${key}`);
    }
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
    env.cleanup();
  }
});

// ============================================================================
// 7. chat.css & v4.6 hygiene audit
// ============================================================================

test("chat.css enforces 3-tier breakpoints (1120px/768px only), --cp-* tokens, zero legacy hex, and .study-code pre isolation", async () => {
  const [rawCss, briefSrc, inspectorSrc, composerSrc, mockGuideSrc, workspaceSrc] = await Promise.all([
    readFile(CHAT_CSS_PATH, "utf8"),
    readFile(BRIEF_PATH, "utf8"),
    readFile(INSPECTOR_PATH, "utf8"),
    readFile(COMPOSER_PATH, "utf8"),
    readFile(MOCK_GUIDE_PATH, "utf8"),
    readFile(WORKSPACE_PATH, "utf8"),
  ]);

  const css = rawCss.replace(/\r\n/g, "\n").replace(/\/\*[\s\S]*?\*\//g, "");

  // Strictly ONLY 1120px and 768px max-width breakpoints
  const maxWidths = [...css.matchAll(/@media[^{]*max-width\s*:\s*([^)\s]+)/gi)].map((m) => m[1]);
  assert.deepEqual(
    [...new Set(maxWidths)].sort(),
    ["1120px", "768px"],
    `Expected ONLY 1120px and 768px max-width breakpoints in chat.css, found: ${JSON.stringify(maxWidths)}`,
  );
  for (const legacyBp of ["980px", "780px", "700px", "600px"]) {
    assert.equal(maxWidths.includes(legacyBp), false, `Legacy ${legacyBp} breakpoint must be removed from chat.css`);
  }

  // Zero hardcoded legacy hex colors
  for (const hex of ["#5545b6", "#795bea", "#27877b", "#4737a1"]) {
    assert.equal(css.toLowerCase().includes(hex), false, `chat.css must not contain legacy hex ${hex}`);
  }

  // Preserves .study-code pre isolation
  assert.match(css, /\.ia-chat-prose\s+pre:not\(\.study-code\s+pre\)/, "chat.css must exclude .study-code pre from .ia-chat-prose pre overrides");
  assert.equal(/^\.ia-chat-prose\s+pre\s*\{/m.test(css), false, "Bare .ia-chat-prose pre rule must not override .study-code pre");

  // Preserves split-canvas & inspector mobile bottom-sheet CSS hooks + z-index hierarchy (62/63)
  for (const hook of [
    '.ia-chat-workspace[data-inspector-open="true"]',
    "432px",
    ".ia-inspector-backdrop",
    ".ia-inspector",
    "22px 22px 0 0",
    "82dvh",
    "--cp-bg-surface",
    "--cp-bg-glass",
    "--cp-glass-blur",
    "--cp-accent-solid",
    "--cp-border-default",
  ]) {
    assert.ok(css.includes(hook), `chat.css missing expected v4.6 hook: ${hook}`);
  }

  // Zero barrel kit imports across all W2 Task 4 TSX files
  for (const [name, src] of [
    ["InterviewBrief.tsx", briefSrc],
    ["ContextInspector.tsx", inspectorSrc],
    ["Composer.tsx", composerSrc],
    ["MockInterviewGuide.tsx", mockGuideSrc],
    ["ChatWorkspace.tsx", workspaceSrc],
  ]) {
    assert.equal(
      /from\s+["']\.\.?\/kit["']/.test(src),
      false,
      `${name} must import kit primitives explicitly, never from directory barrel`,
    );
  }
});
