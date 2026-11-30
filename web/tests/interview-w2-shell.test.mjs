import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { createMemoryRouter, RouterProvider, useLocation } from "react-router-dom";
import { AppStateProvider, useAppState } from "../src/components/AppState.tsx";
import WorkspaceLogin from "../src/components/WorkspaceLogin.tsx";
import { getLocale, setLocale } from "../src/i18n.ts";
import { InterviewAppearance } from "../src/interview/appearance.tsx";
import InterviewShell from "../src/interview/InterviewShell.tsx";
import Questions from "../src/interview/library/Questions.tsx";

const INTERVIEW_CSS_PATH = new URL("../src/interview/interview.css", import.meta.url);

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
  focus() {
    globalThis.document.activeElement = this;
  }
}

function setupShellEnv({
  initialStorage = {},
  initialSessionStorage = {},
  isDemo = false,
  memoryCount = 3,
  recentSessions = [
    { id: 101, title: "RAG 架构追问复盘" },
    { id: 102, title: "Agent 工具调用稳定性" },
  ],
  bankItems = [
    { id: 201, short_code: "Q-201", title: "Transformer KV Cache 优化", topic: "llm", difficulty: 4, qtype: "open", source_type: "curated" },
    { id: 202, short_code: "Q-202", title: "RAG 召回重排评测指标", topic: "rag", difficulty: 3, qtype: "open", source_type: "curated" },
  ],
  pendingImports = [
    {
      id: 77,
      short_code: "IMP-77",
      status: "REVIEW",
      meta: { company: "ByteDance", level: "L6" },
      items: [
        { id: 1, title: "多 Agent 编排死循环如何熔断", status: "DRAFT", extract_confidence: 0.9, suggested_skill_key: "agent" },
      ],
    },
  ],
  failBank = false,
  authenticated = false,
  initialEntries = ["/chat"],
  routeExtra = [],
} = {}) {
  const previousLocale = getLocale();
  const prevDescriptors = {
    window: Object.getOwnPropertyDescriptor(globalThis, "window"),
    document: Object.getOwnPropertyDescriptor(globalThis, "document"),
    localStorage: Object.getOwnPropertyDescriptor(globalThis, "localStorage"),
    sessionStorage: Object.getOwnPropertyDescriptor(globalThis, "sessionStorage"),
    fetch: Object.getOwnPropertyDescriptor(globalThis, "fetch"),
    HTMLElement: Object.getOwnPropertyDescriptor(globalThis, "HTMLElement"),
    isSecureContext: Object.getOwnPropertyDescriptor(globalThis, "isSecureContext"),
  };

  const localStorage = createMemoryStorage(
    authenticated
      ? {
          "careerpilot-podcast-device-account": "acct-hash-1",
          "careerpilot-podcast-device-session": "epoch-1",
          ...initialStorage,
        }
      : initialStorage,
  );
  const sessionStorage = createMemoryStorage(
    authenticated
      ? {
          "cp-login-workspace": "personal",
          "cp-login-token": "secret-token-1",
          "careerpilot-podcast-device-account": "acct-hash-1",
          ...initialSessionStorage,
        }
      : initialSessionStorage,
  );

  const trigger = new FocusableElement();
  const input = new FocusableElement();
  const viewport = Object.assign(new EventTarget(), {
    localStorage,
    sessionStorage,
    navigator: { language: "zh-CN", languages: ["zh-CN"] },
    matchMedia: () => Object.assign(new EventTarget(), { matches: false }),
  });

  Object.defineProperty(globalThis, "window", { value: viewport, configurable: true, writable: true });
  Object.defineProperty(globalThis, "localStorage", { value: localStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "sessionStorage", { value: sessionStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "HTMLElement", { value: FocusableElement, configurable: true, writable: true });
  Object.defineProperty(globalThis, "isSecureContext", { value: true, configurable: true, writable: true });
  Object.defineProperty(globalThis, "document", {
    value: {
      activeElement: trigger,
      documentElement: { dataset: {} },
    },
    configurable: true,
    writable: true,
  });

  const requests = [];
  globalThis.fetch = async (url, options = {}) => {
    const parsed = new URL(String(url), "http://localhost");
    const path = parsed.pathname;
    const query = parsed.search;
    requests.push({ path, query, searchParams: parsed.searchParams, method: options.method ?? "GET" });

    if (path.endsWith("/settings/overview")) {
      return Response.json({
        account: { display_name: "Alice", email: "alice@example.com" },
        workspace: { id: 1, name: "Personal", slug: "personal", is_demo: isDemo },
        counts: { memory: memoryCount },
      });
    }
    if (path.endsWith("/study/sessions")) {
      const q = (parsed.searchParams.get("q") ?? "").trim().toLowerCase();
      const filtered = q
        ? recentSessions.filter((s) => s.title.toLowerCase().includes(q))
        : recentSessions;
      return Response.json({ items: filtered });
    }
    if (path.endsWith("/bank/imports/pending")) {
      return Response.json({ imports: pendingImports });
    }
    if (path.endsWith("/bank")) {
      if (failBank) {
        return new Response(JSON.stringify({ detail: "Bank unavailable" }), {
          status: 500,
          headers: { "Content-Type": "application/json" },
        });
      }
      const q = (parsed.searchParams.get("q") ?? "").trim().toLowerCase();
      const filtered = q
        ? bankItems.filter((item) => item.title.toLowerCase().includes(q))
        : bankItems;
      return Response.json({
        total: filtered.length,
        items: filtered,
        facets: { topics: [] },
      });
    }
    return Response.json({ items: [] });
  };

  let currentLocation = { pathname: "", search: "" };
  let latestAppState = null;

  function Observer() {
    const loc = useLocation();
    currentLocation = { pathname: loc.pathname, search: loc.search };
    latestAppState = useAppState();
    return h("div", { "data-testid": "route-outlet" }, `${loc.pathname}${loc.search}`);
  }

  const childrenRoutes = [
    { path: "/chat", element: h(Observer) },
    { path: "/chat/:sessionId", element: h(Observer) },
    { path: "/library", element: h(Observer) },
    { path: "/library/:section", element: h(Observer) },
    { path: "/competency", element: h(Observer) },
    { path: "/settings", element: h(Observer) },
    ...routeExtra,
  ];

  const shellTree = h(
    AppStateProvider,
    null,
    h(InterviewAppearance, null, h(InterviewShell)),
  );
  const rootElement = authenticated
    ? h(WorkspaceLogin, { hideTopSignOut: true }, shellTree)
    : shellTree;

  const router = createMemoryRouter(
    [{ element: rootElement, children: childrenRoutes }],
    { initialEntries },
  );

  let view;
  const mount = async () => {
    await act(async () => {
      view = create(h(RouterProvider, { router }), {
        createNodeMock: (node) => (node.type === "input" ? input : null),
      });
    });
    // Flush microtasks for initial effects
    await act(async () => {
      await Promise.resolve();
    });
    return view;
  };

  const cleanup = async () => {
    if (view) {
      await act(async () => {
        view.unmount();
      });
      view = undefined;
    }
    router.dispose();
    setLocale(previousLocale);
    for (const [key, desc] of Object.entries(prevDescriptors)) {
      if (desc) Object.defineProperty(globalThis, key, desc);
      else delete globalThis[key];
    }
  };

  return {
    mount,
    cleanup,
    router,
    viewport,
    localStorage,
    sessionStorage,
    requests,
    trigger,
    input,
    getView: () => view,
    getLocation: () => `${currentLocation.pathname}${currentLocation.search}`,
    getAppState: () => latestAppState,
  };
}

test("desktop rail collapse toggles data-rail-collapsed, persists to localStorage, and restores on remount", async () => {
  setLocale("zh-CN");
  const env1 = setupShellEnv();
  try {
    const view = await env1.mount();
    const shell = () => view.root.findByProps({ className: "ia-shell" });
    const toggle = () => view.root.findByProps({ className: "ia-rail-toggle" });

    assert.equal(shell().props["data-rail-collapsed"], "false");
    assert.equal(toggle().props["aria-expanded"], true);
    assert.ok(view.root.findAllByProps({ "data-testid": "cp-brand-emblem" }).length >= 1);
    assert.equal(view.root.findAllByProps({ className: "ia-recent" }).length, 1);
    assert.ok(
      env1.requests.some((r) => r.path.endsWith("/study/sessions") && r.searchParams.get("limit") === "6"),
      "Expected rail recent chats request with limit=6",
    );

    // Collapse rail
    await act(async () => {
      toggle().props.onClick();
    });

    assert.equal(shell().props["data-rail-collapsed"], "true");
    assert.equal(toggle().props["aria-expanded"], false);
    assert.equal(env1.localStorage.getItem("cp-rail-collapsed"), "true");
    assert.equal(
      view.root.findAllByProps({ className: "ia-recent" }).length,
      0,
      "Collapsed rail should hide recent chats section",
    );
    // Keep BrandEmblem and 4 primary nav links accessible in collapsed rail
    assert.ok(view.root.findAllByProps({ "data-testid": "cp-brand-emblem" }).length >= 1);
    const railNavLinks = view.root.findByProps({ className: "ia-nav" }).findAllByType("a");
    assert.equal(railNavLinks.length, 4);
    for (const link of railNavLinks) {
      assert.ok(link.props.title, "Collapsed nav link must retain tooltip title");
      assert.ok(link.props["aria-label"], "Collapsed nav link must retain aria-label");
    }
  } finally {
    await env1.cleanup();
  }

  // Remount with persisted collapsed state
  const env2 = setupShellEnv({ initialStorage: { "cp-rail-collapsed": "true" } });
  try {
    const view = await env2.mount();
    const shell = () => view.root.findByProps({ className: "ia-shell" });
    const toggle = () => view.root.findByProps({ className: "ia-rail-toggle" });

    assert.equal(shell().props["data-rail-collapsed"], "true");
    assert.equal(toggle().props["aria-expanded"], false);

    // Expand rail again
    await act(async () => {
      toggle().props.onClick();
    });
    assert.equal(shell().props["data-rail-collapsed"], "false");
    assert.equal(toggle().props["aria-expanded"], true);
    assert.equal(env2.localStorage.getItem("cp-rail-collapsed"), "false");
  } finally {
    await env2.cleanup();
  }
});

test("Cmd+K CommandPalette opens via topbar button and keyboard shortcut, searches all 4 groups, executes via keyboard, and restores focus on Escape", async () => {
  setLocale("zh-CN");
  const env = setupShellEnv();
  try {
    const view = await env.mount();
    const pressWindowKey = async (key, mods = {}) => {
      const ev = Object.assign(new Event("keydown", { cancelable: true }), { key, ...mods });
      await act(async () => {
        env.viewport.dispatchEvent(ev);
        await Promise.resolve();
      });
      return ev;
    };

    // Initially closed
    assert.equal(view.root.findAllByProps({ role: "dialog" }).length, 0);

    // Open via topbar button
    const cmdkTrigger = view.root.findByProps({ className: "ia-cmdk-trigger" });
    await act(async () => {
      cmdkTrigger.props.onClick();
      await Promise.resolve();
    });

    const dialog = view.root.findByProps({ role: "dialog" });
    assert.equal(dialog.props["aria-modal"], "true");
    const combobox = dialog.findByProps({ role: "combobox" });
    assert.equal(globalThis.document.activeElement, env.input);

    // Verify all 3 backend endpoints queried on open
    assert.ok(env.requests.some((r) => r.path.endsWith("/study/sessions") && r.searchParams.get("limit") === "6"));
    assert.ok(env.requests.some((r) => r.path.endsWith("/bank") && r.searchParams.get("limit") === "6"));
    assert.ok(env.requests.some((r) => r.path.endsWith("/bank/imports/pending")));

    // Verify all 4 groups rendered
    const groups = dialog.findAllByProps({ role: "group" });
    assert.equal(groups.length, 4);

    // Escape closes and restores focus to previous active element
    const escEv = await pressWindowKey("Escape");
    assert.equal(escEv.defaultPrevented, true);
    assert.equal(view.root.findAllByProps({ role: "dialog" }).length, 0);
    assert.equal(globalThis.document.activeElement, env.trigger);

    // Open via Ctrl+K shortcut
    const ctrlK = await pressWindowKey("k", { ctrlKey: true });
    assert.equal(ctrlK.defaultPrevented, true);
    assert.equal(view.root.findAllByProps({ role: "dialog" }).length, 1);
    assert.equal(globalThis.document.activeElement, env.input);

    // Search for "ByteDance" -> filters pending notes client-side
    const searchInput = () => view.root.findByProps({ role: "combobox" });
    const options = () => view.root.findAllByProps({ role: "option" });

    await act(async () => {
      searchInput().props.onChange({ target: { value: "ByteDance" } });
      await Promise.resolve();
    });
    assert.ok(
      env.requests.some((r) => r.path.endsWith("/study/sessions") && r.searchParams.get("q") === "ByteDance"),
      "Expected live query param on /study/sessions",
    );
    assert.ok(
      env.requests.some((r) => r.path.endsWith("/bank") && r.searchParams.get("q") === "ByteDance"),
      "Expected live query param on /bank",
    );
    assert.equal(options().length, 1);
    assert.equal(options()[0].props["aria-selected"], true);

    // Execute via Enter -> navigates to /library/notes?batch=77
    await act(async () => {
      searchInput().props.onKeyDown({ key: "Enter", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(env.getLocation(), "/library/notes?batch=77");
    assert.equal(view.root.findAllByProps({ role: "dialog" }).length, 0);

    // Reopen via Meta+K, search "RAG" -> matches recent chat 101 AND bank question 202
    const metaK = await pressWindowKey("k", { metaKey: true });
    assert.equal(metaK.defaultPrevented, true);
    await act(async () => {
      searchInput().props.onChange({ target: { value: "RAG" } });
      await Promise.resolve();
    });
    assert.equal(options().length, 2);
    assert.equal(options()[0].props["aria-selected"], true);

    // ArrowDown moves selection to second item (Bank Question -> /library/questions?q=...)
    await act(async () => {
      searchInput().props.onKeyDown({ key: "ArrowDown", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(options()[1].props["aria-selected"], true);
    assert.equal(searchInput().props["aria-activedescendant"], options()[1].props.id);

    await act(async () => {
      searchInput().props.onKeyDown({ key: "Enter", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(
      env.getLocation(),
      `/library/questions?q=${encodeURIComponent("RAG 召回重排评测指标")}`,
    );

    // Reopen and test quick commands (LLM test, theme toggle, language switch, memory review, mock interview)
    await pressWindowKey("k", { ctrlKey: true });
    await act(async () => {
      searchInput().props.onChange({ target: { value: "LLM" } });
      await Promise.resolve();
    });
    await act(async () => {
      searchInput().props.onKeyDown({ key: "Enter", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(env.getLocation(), "/settings?testLlm=1");

    // Empty result ignores Enter and stays open
    await pressWindowKey("k", { ctrlKey: true });
    await act(async () => {
      searchInput().props.onChange({ target: { value: "zzz-no-such-match-999" } });
      await Promise.resolve();
    });
    assert.equal(options().length, 0);
    assert.equal(searchInput().props["aria-activedescendant"], undefined);
    await act(async () => {
      searchInput().props.onKeyDown({ key: "Enter", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(view.root.findAllByProps({ role: "dialog" }).length, 1);
    assert.equal(env.getLocation(), "/settings?testLlm=1");

    // Quick command: toggle theme
    const appDiv = () => view.root.findByProps({ className: "interview-app" });
    assert.equal(appDiv().props["data-interview-theme"], "light");
    await act(async () => {
      searchInput().props.onChange({ target: { value: "theme" } });
      await Promise.resolve();
    });
    await act(async () => {
      searchInput().props.onKeyDown({ key: "Enter", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(appDiv().props["data-interview-theme"], "dark");

    // Quick command: switch language
    await pressWindowKey("k", { ctrlKey: true });
    await act(async () => {
      searchInput().props.onChange({ target: { value: "language" } });
      await Promise.resolve();
    });
    await act(async () => {
      searchInput().props.onKeyDown({ key: "Enter", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(getLocale(), "en");
  } finally {
    await env.cleanup();
  }
});

test("CommandPalette gracefully degrades when one search API fails", async () => {
  setLocale("en");
  const env = setupShellEnv({ failBank: true });
  try {
    const view = await env.mount();
    await act(async () => {
      view.root.findByProps({ className: "ia-cmdk-trigger" }).props.onClick();
      await Promise.resolve();
    });

    const dialog = view.root.findByProps({ role: "dialog" });
    const text = textContent(dialog);
    assert.ok(text.includes("New chat"), "Quick commands should still render when /bank fails");
    assert.ok(text.includes("RAG 架构追问复盘"), "Recent chats should still render when /bank fails");
    assert.ok(text.includes("ByteDance"), "Pending notes should still render when /bank fails");
  } finally {
    await env.cleanup();
  }
});

test("CommandPalette supports ArrowUp wraparound, quick commands (new chat, mock interview, memory review), and discards stale async search responses", async () => {
  setLocale("zh-CN");
  let resolveSlowSessions;
  let slowSessionsCalls = 0;
  const env = setupShellEnv();
  const baseFetch = globalThis.fetch;
  globalThis.fetch = async (url, options = {}) => {
    const parsed = new URL(String(url), "http://localhost");
    if (parsed.pathname.endsWith("/study/sessions") && parsed.searchParams.get("q") === "slow") {
      slowSessionsCalls += 1;
      return new Promise((resolve) => {
        resolveSlowSessions = () =>
          resolve(Response.json({ items: [{ id: 999, title: "STALE SLOW SESSION" }] }));
      });
    }
    return baseFetch(url, options);
  };

  try {
    const view = await env.mount();
    const memoryEvents = [];
    env.viewport.addEventListener("interview-memory-open", () => memoryEvents.push(true));

    // Open palette, test ArrowUp wraps from first to last option
    await act(async () => {
      view.root.findByProps({ className: "ia-cmdk-trigger" }).props.onClick();
      await Promise.resolve();
    });
    const searchInput = () => view.root.findByProps({ role: "combobox" });
    const options = () => view.root.findAllByProps({ role: "option" });
    assert.ok(options().length > 2);
    assert.equal(options()[0].props["aria-selected"], true);

    await act(async () => {
      searchInput().props.onKeyDown({ key: "ArrowUp", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(options().at(-1).props["aria-selected"], true);

    // Quick command: Open memory review dispatches event on /chat
    await act(async () => {
      searchInput().props.onChange({ target: { value: "记忆审核" } });
      await Promise.resolve();
    });
    await act(async () => {
      searchInput().props.onKeyDown({ key: "Enter", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(memoryEvents.length, 1);

    // Quick command: Start mock interview -> /chat?skill=mock
    await act(async () => {
      view.root.findByProps({ className: "ia-cmdk-trigger" }).props.onClick();
      await Promise.resolve();
    });
    await act(async () => {
      searchInput().props.onChange({ target: { value: "mock" } });
      await Promise.resolve();
    });
    await act(async () => {
      searchInput().props.onKeyDown({ key: "Enter", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(env.getLocation(), "/chat?skill=mock");

    // Quick command: New chat -> /chat?new=1
    await act(async () => {
      view.root.findByProps({ className: "ia-cmdk-trigger" }).props.onClick();
      await Promise.resolve();
    });
    await act(async () => {
      searchInput().props.onChange({ target: { value: "新建对话" } });
      await Promise.resolve();
    });
    await act(async () => {
      searchInput().props.onKeyDown({ key: "Enter", nativeEvent: {}, preventDefault() {} });
    });
    assert.equal(env.getLocation(), "/chat?new=1");

    // Stale async response guard: start slow query, supersede with "RAG", then resolve slow query
    await act(async () => {
      view.root.findByProps({ className: "ia-cmdk-trigger" }).props.onClick();
      await Promise.resolve();
    });
    await act(async () => {
      searchInput().props.onChange({ target: { value: "slow" } });
      await Promise.resolve();
    });
    assert.equal(slowSessionsCalls, 1);
    await act(async () => {
      searchInput().props.onChange({ target: { value: "RAG" } });
      await Promise.resolve();
    });
    await act(async () => {
      resolveSlowSessions?.();
      await Promise.resolve();
    });
    const dialogText = textContent(view.root.findByProps({ role: "dialog" }));
    assert.equal(dialogText.includes("STALE SLOW SESSION"), false, "Stale response must be ignored");
    assert.ok(dialogText.includes("RAG 架构追问复盘"), "Latest response must stay rendered");
  } finally {
    await env.cleanup();
  }
});

test("mobile slide-out drawer exposes New Chat, recent chats, Demo badge, Workspace Switcher, Sign Out, and closes on Escape", async () => {
  setLocale("zh-CN");
  const env = setupShellEnv({ isDemo: true, authenticated: true });
  try {
    const view = await env.mount();
    const menuBtn = () => view.root.findByProps({ className: "ia-mobile-menu-btn" });
    assert.equal(menuBtn().props["aria-expanded"], false);

    // Open mobile drawer
    await act(async () => {
      menuBtn().props.onClick();
    });
    assert.equal(menuBtn().props["aria-expanded"], true);

    const drawer = view.root.findByProps({ className: "ia-drawer" });
    assert.equal(drawer.props.role, "dialog");
    assert.equal(drawer.props["aria-modal"], "true");

    const drawerJson = textContent(drawer);
    assert.ok(drawerJson.includes("新对话"), "Drawer must include New Chat");
    assert.ok(drawerJson.includes("RAG 架构追问复盘"), "Drawer must include recent chat history");
    assert.ok(drawerJson.includes("演示数据"), "Drawer must include Demo badge when workspace is demo");
    assert.ok(drawerJson.includes("退出当前工作空间"), "Drawer must include Sign Out when authenticated");

    // Trigger Workspace Switcher from drawer footer
    const wsBtn = drawer.findByProps({ className: "ia-account-switch" });
    await act(async () => {
      wsBtn.props.onClick();
    });
    assert.equal(env.getAppState().wsOpen, true);
    assert.equal(view.root.findAllByProps({ className: "ia-drawer" }).length, 0);

    // Reopen drawer and close with Escape
    await act(async () => {
      menuBtn().props.onClick();
    });
    assert.equal(view.root.findAllByProps({ className: "ia-drawer" }).length, 1);
    const esc = Object.assign(new Event("keydown", { cancelable: true }), { key: "Escape" });
    await act(async () => {
      env.viewport.dispatchEvent(esc);
    });
    assert.equal(view.root.findAllByProps({ className: "ia-drawer" }).length, 0);

    // Reopen drawer and close via close button
    await act(async () => {
      menuBtn().props.onClick();
    });
    const closeBtn = view.root.findByProps({ className: "ia-drawer-close" });
    await act(async () => {
      closeBtn.props.onClick();
    });
    assert.equal(view.root.findAllByProps({ className: "ia-drawer" }).length, 0);

    // Reopen drawer and close via backdrop click
    await act(async () => {
      menuBtn().props.onClick();
    });
    const backdrop = view.root.findByProps({ className: "ia-drawer-backdrop" });
    await act(async () => {
      backdrop.props.onClick();
    });
    assert.equal(view.root.findAllByProps({ className: "ia-drawer" }).length, 0);

    // Reopen drawer and close on pathname navigation
    await act(async () => {
      menuBtn().props.onClick();
    });
    assert.equal(view.root.findAllByProps({ className: "ia-drawer" }).length, 1);
    await act(async () => {
      await env.router.navigate("/library");
    });
    assert.equal(view.root.findAllByProps({ className: "ia-drawer" }).length, 0);

    // Reopen drawer and close on query-param navigation within the same pathname
    await act(async () => {
      menuBtn().props.onClick();
    });
    assert.equal(view.root.findAllByProps({ className: "ia-drawer" }).length, 1);
    await act(async () => {
      await env.router.navigate("/library?view=recent");
    });
    assert.equal(
      view.root.findAllByProps({ className: "ia-drawer" }).length,
      0,
      "Mobile drawer must auto-close on query-param navigation",
    );

    // Reopen drawer and click Sign Out -> clears local session and returns to login form
    await act(async () => {
      menuBtn().props.onClick();
    });
    const drawerSignOut = view.root.findByProps({ className: "ia-drawer" }).findByProps({ className: "ia-signout" });
    await act(async () => {
      drawerSignOut.props.onClick();
    });
    assert.equal(env.sessionStorage.getItem("cp-login-token"), null);
    assert.ok(
      view.root.findAllByType("form").length >= 1,
      "Signing out from drawer must return WorkspaceLogin to login form",
    );
  } finally {
    await env.cleanup();
  }
});

test("Sign Out buttons are omitted when WorkspaceSession.canSignOut is false", async () => {
  setLocale("zh-CN");
  const env = setupShellEnv({ authenticated: false });
  try {
    const view = await env.mount();
    assert.equal(view.root.findAllByProps({ className: "ia-signout" }).length, 0);
    assert.equal(view.root.findAllByProps({ className: "ia-top-signout" }).length, 0);
  } finally {
    await env.cleanup();
  }
});

test("Questions initializes filter query from ?q= URL search param and reacts to URL changes without clobbering typing", async () => {
  setLocale("zh-CN");
  const env = setupShellEnv({
    initialEntries: ["/library/questions?q=Transformer"],
    routeExtra: [{ path: "/library/questions", element: h(Questions) }],
  });
  // Override router specifically to mount Questions directly inside MemoryRouter
  await env.cleanup();

  const previousLocale = getLocale();
  const prevFetch = globalThis.fetch;
  const prevStorage = globalThis.localStorage;
  const storage = createMemoryStorage();
  globalThis.localStorage = storage;
  const requestedUrls = [];
  globalThis.fetch = async (url) => {
    const parsed = new URL(String(url), "http://localhost");
    requestedUrls.push(parsed.pathname + parsed.search);
    return Response.json({
      total: 1,
      items: [
        {
          id: 201,
          short_code: "Q-201",
          title: "Transformer KV Cache 优化",
          topic: "llm",
          difficulty: 4,
          qtype: "open",
          source_type: "curated",
          tags: [],
        },
      ],
      facets: { topics: [{ name: "llm", count: 1 }] },
    });
  };

  const router = createMemoryRouter(
    [{ path: "/library/questions", element: h(Questions) }],
    { initialEntries: ["/library/questions?q=Transformer"] },
  );
  let view;
  try {
    await act(async () => {
      view = create(h(RouterProvider, { router }));
      await Promise.resolve();
    });
    const searchInput = () => view.root.findByProps({ type: "search" });
    assert.equal(searchInput().props.value, "Transformer");
    assert.ok(
      requestedUrls.some((u) => u.includes("/bank?") && u.includes("q=Transformer")),
      `Expected /bank request pre-filtered with q=Transformer, got: ${JSON.stringify(requestedUrls)}`,
    );

    // Manual typing preserves user input
    await act(async () => {
      searchInput().props.onChange({ target: { value: "KV Cache" } });
      await Promise.resolve();
    });
    assert.equal(searchInput().props.value, "KV Cache");

    // Navigating to a new ?q= updates the search input
    await act(async () => {
      await router.navigate("/library/questions?q=Agent");
      await Promise.resolve();
    });
    assert.equal(searchInput().props.value, "Agent");
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
    globalThis.fetch = prevFetch;
    globalThis.localStorage = prevStorage;
    setLocale(previousLocale);
  }
});

test("shell rail, topbar, drawer, and command palette support full zh-CN / en bilingual rendering and preserve LanguageSelector in .ia-top-tools", async () => {
  setLocale("zh-CN");
  const env = setupShellEnv({ isDemo: true });
  try {
    const view = await env.mount();

    // Preserve LanguageSelector contract in .ia-top-tools
    const topSelect = () => view.root.findByProps({ className: "ia-top-tools" }).findByType("select");
    assert.equal(topSelect().props.value, "zh-CN");

    let out = JSON.stringify(view.toJSON());
    assert.ok(out.includes("聊天工作台"));
    assert.ok(out.includes("新对话"));
    assert.ok(out.includes("最近对话"));

    // Switch to English
    await act(async () => {
      topSelect().props.onChange({ target: { value: "en" } });
    });
    out = JSON.stringify(view.toJSON());
    assert.ok(out.includes("Chat workspace"));
    assert.ok(out.includes("New conversation"));
    assert.ok(out.includes("Recent conversations"));

    // Open mobile drawer in EN
    await act(async () => {
      view.root.findByProps({ className: "ia-mobile-menu-btn" }).props.onClick();
    });
    const drawerEn = textContent(view.root.findByProps({ className: "ia-drawer" }));
    assert.ok(drawerEn.includes("New conversation"));
    assert.ok(drawerEn.includes("Demo workspace"));

    // Open CommandPalette in EN
    await act(async () => {
      view.root.findByProps({ className: "ia-cmdk-trigger" }).props.onClick();
      await Promise.resolve();
    });
    const cmdkEn = textContent(view.root.findByProps({ role: "dialog" }));
    assert.ok(cmdkEn.includes("Quick commands"));
    assert.ok(cmdkEn.includes("Start mock interview"));
    assert.ok(cmdkEn.includes("Test LLM connection"));
  } finally {
    await env.cleanup();
  }
});

test("interview.css uses strictly 3-tier breakpoints (1120px & 768px only), consumes --cp-* glass tokens, respects reduced motion, and has zero global leaks", async () => {
  const raw = await readFile(INTERVIEW_CSS_PATH, "utf8");
  const css = raw.replace(/\r\n/g, "\n").replace(/\/\*[\s\S]*?\*\//g, "");

  // Zero external CDN URLs or @import
  assert.equal(/https?:\/\//i.test(css), false, "interview.css must not contain external URLs");
  assert.equal(/@import\b/i.test(css), false, "interview.css must not use @import");

  // Zero global :root / html / body selectors
  assert.equal(/(^|[\s,}])(:root|html|body)\b/m.test(css), false, "interview.css must not leak global selectors");

  // Strictly 3 tiers: only max-width: 1120px and max-width: 768px (zero 780px or 365px)
  const maxWidths = [...css.matchAll(/@media[^{]*max-width\s*:\s*([^)\s]+)/gi)].map((m) => m[1]);
  assert.ok(maxWidths.includes("1120px"), "interview.css must include tablet breakpoint @media (max-width: 1120px)");
  assert.ok(maxWidths.includes("768px"), "interview.css must include mobile breakpoint @media (max-width: 768px)");
  assert.equal(maxWidths.includes("780px"), false, "Legacy 780px breakpoint must be removed");
  assert.equal(maxWidths.includes("365px"), false, "Legacy 365px breakpoint must be removed");
  assert.deepEqual(
    [...new Set(maxWidths)].sort(),
    ["1120px", "768px"],
    `Expected ONLY 1120px and 768px max-width breakpoints, found: ${JSON.stringify(maxWidths)}`,
  );

  // Consumes v4.6 --cp-* optical tokens
  for (const token of [
    "--cp-bg-rail",
    "--cp-bg-glass",
    "--cp-bg-surface",
    "--cp-glass-blur",
    "--cp-border-subtle",
    "--cp-border-default",
    "--cp-spring",
    "--cp-accent-tint",
    "--cp-text-primary",
  ]) {
    assert.ok(css.includes(`var(${token})`), `interview.css must consume ${token}`);
  }

  // Required shell, drawer, and command palette selectors
  for (const selector of [
    ".ia-shell",
    '[data-rail-collapsed="true"]',
    ".ia-rail",
    ".ia-topbar",
    ".ia-drawer",
    ".ia-drawer-backdrop",
    ".cp-cmdk-backdrop",
    ".cp-cmdk-dialog",
    ".ia-mobile-nav",
  ]) {
    assert.ok(css.includes(selector), `interview.css missing styles for ${selector}`);
  }

  // Collapsed-rail descendant rules must stay strictly scoped under .ia-rail so .ia-drawer stays full-width
  for (const descendant of [".ia-new", ".ia-nav a", ".ia-account-switch", ".ia-signout"]) {
    const scopedSelector = `.ia-shell[data-rail-collapsed="true"] .ia-rail ${descendant}`;
    assert.ok(
      css.includes(scopedSelector),
      `Expected collapsed-rail style to be scoped strictly under .ia-rail: ${scopedSelector}`,
    );
  }
  const collapsedDescendantSelectors = [
    ...css.matchAll(/\.ia-shell\[data-rail-collapsed="true"\]\s+([^{,]+)/g),
  ].map((m) => m[1].trim());
  assert.ok(collapsedDescendantSelectors.length >= 5, "Expected collapsed-rail descendant rules");
  for (const tail of collapsedDescendantSelectors) {
    assert.ok(
      tail === ".ia-rail" || tail.startsWith(".ia-rail ") || tail.startsWith(".ia-rail>") || tail.startsWith(".ia-rail:"),
      `Collapsed-rail descendant selector must be scoped to .ia-rail, found: ".ia-shell[data-rail-collapsed=\\"true\\"] ${tail}"`,
    );
  }

  // Respects prefers-reduced-motion
  assert.match(css, /@media\s*\(prefers-reduced-motion:\s*reduce\)/);
});
