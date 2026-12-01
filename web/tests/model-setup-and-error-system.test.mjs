import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { ApiError, normalizeError } from "../src/api/client.ts";
import { AppStateProvider } from "../src/components/AppState.tsx";
import { getLocale, setLocale } from "../src/i18n.ts";
import { InterviewAppearance } from "../src/interview/appearance.tsx";
import InterviewSettings from "../src/interview/InterviewSettings.tsx";
import { ErrorNotice } from "../src/interview/kit/ErrorNotice.tsx";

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
  };
}

function setupBrowserEnv() {
  const previousLocale = getLocale();
  const prevDescriptors = {
    window: Object.getOwnPropertyDescriptor(globalThis, "window"),
    document: Object.getOwnPropertyDescriptor(globalThis, "document"),
    localStorage: Object.getOwnPropertyDescriptor(globalThis, "localStorage"),
    sessionStorage: Object.getOwnPropertyDescriptor(globalThis, "sessionStorage"),
    fetch: Object.getOwnPropertyDescriptor(globalThis, "fetch"),
    navigator: Object.getOwnPropertyDescriptor(globalThis, "navigator"),
  };
  const listeners = new Map();
  const clipboardWrites = [];
  const win = {
    location: { origin: "http://127.0.0.1:5173", pathname: "/settings", search: "" },
    localStorage: createMemoryStorage(),
    sessionStorage: createMemoryStorage(),
    matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn);
    },
    dispatchEvent(event) {
      for (const fn of listeners.get(event.type) ?? []) fn(event);
      return true;
    },
  };
  const doc = {
    documentElement: { lang: "zh-CN", dataset: {}, setAttribute() {} },
    activeElement: null,
    body: { appendChild() {}, removeChild() {} },
  };
  Object.defineProperty(globalThis, "window", { value: win, configurable: true, writable: true });
  Object.defineProperty(globalThis, "document", { value: doc, configurable: true, writable: true });
  Object.defineProperty(globalThis, "localStorage", { value: win.localStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "sessionStorage", { value: win.sessionStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "navigator", {
    value: {
      clipboard: {
        async writeText(text) {
          clipboardWrites.push(text);
        },
      },
    },
    configurable: true,
    writable: true,
  });

  return {
    clipboardWrites,
    cleanup() {
      setLocale(previousLocale);
      for (const [k, desc] of Object.entries(prevDescriptors)) {
        if (desc) Object.defineProperty(globalThis, k, desc);
        else delete globalThis[k];
      }
    },
  };
}

test("normalizeError preserves ApiError structured code, action, details, and handles network failures", () => {
  const err = new ApiError(503, "模型 deepseek-v4.1-flash 尚未配置单价", {
    code: "MODEL_PRICE_REQUIRED",
    category: "billing",
    title: "缺少模型单价配置",
    message: "模型 deepseek-v4.1-flash 尚未配置单价，无法启动计费调用。",
    hint: "请在高级设置填写单价或勾选仅统计 token。",
    action: { type: "open_billing_config", label: "配置单价 / 开启仅统计 Token" },
    retryable: false,
    retry_after: null,
    status: 503,
    details: { provider: "deepseek", model: "deepseek-v4.1-flash", base_url: "https://api.deepseek.com" },
    request_id: "0123456789abcdef0123456789abcdef",
  });
  const norm = normalizeError(err);
  assert.equal(norm.code, "MODEL_PRICE_REQUIRED");
  assert.equal(norm.request_id, "0123456789abcdef0123456789abcdef");
  assert.equal(norm.action?.type, "open_billing_config");
  assert.equal(norm.details.model, "deepseek-v4.1-flash");

  const net = normalizeError(new TypeError("Failed to fetch"));
  assert.equal(net.code, "NETWORK_UNREACHABLE");
  assert.equal(net.retryable, true);
});

test("ErrorNotice renders minimalist alert and opens ErrorDetailModal with copyable diagnostics", async () => {
  const env = setupBrowserEnv();
  setLocale("zh-CN");
  let actionTriggered = null;
  const structured = {
    code: "MODEL_PRICE_REQUIRED",
    category: "billing",
    title: "缺少模型单价配置",
    message: "模型 deepseek-v4.1-flash 尚未配置单价，无法启动计费调用。",
    hint: "请在模型高级设置中填写输入/输出单价，或勾选“仅统计 token，不设金额上限”后再试。",
    action: { type: "open_billing_config", label: "配置单价 / 开启仅统计 Token" },
    retryable: false,
    retry_after: null,
    status: 503,
    details: { provider: "deepseek", model: "deepseek-v4.1-flash", base_url: "https://api.deepseek.com" },
    request_id: "abcdef0123456789abcdef0123456789",
  };
  let view;
  try {
    await act(async () => {
      view = create(
        h(ErrorNotice, {
          error: structured,
          onAction: (action) => {
            actionTriggered = action;
          },
        }),
      );
    });
    // Minimal inline view shows crisp message + action + Details trigger, modal is initially closed
    const inlineText = textContent(view.toJSON());
    assert.match(inlineText, /deepseek-v4\.1-flash/);
    assert.match(inlineText, /查看详情/);
    assert.equal(view.root.findAllByProps({ "data-testid": "error-detail-modal" }).length, 0);

    // Open details modal
    await act(async () => {
      view.root.findByProps({ "data-testid": "error-details-trigger" }).props.onClick();
    });
    const modal = view.root.findByProps({ "data-testid": "error-detail-modal" });
    const modalText = textContent(modal);
    assert.match(modalText, /MODEL_PRICE_REQUIRED/);
    assert.match(modalText, /HTTP 503/);
    assert.match(modalText, /abcdef0123456789abcdef0123456789/);
    assert.match(modalText, /https:\/\/api\.deepseek\.com/);

    // Copy diagnostics
    await act(async () => {
      await view.root.findByProps({ "data-testid": "error-copy-btn" }).props.onClick();
    });
    assert.equal(env.clipboardWrites.length, 1);
    assert.match(env.clipboardWrites[0], /"code": "MODEL_PRICE_REQUIRED"/);

    // Trigger inline primary action
    await act(async () => {
      view.root.findByProps({ "data-testid": "error-action-open_billing_config" }).props.onClick();
    });
    assert.equal(actionTriggered?.type, "open_billing_config");
  } finally {
    if (view) await act(async () => view.unmount());
    env.cleanup();
  }
});

test("InterviewSettings 7 provider cards (including Anthropic), paste-key connect, and MODEL_PRICE_REQUIRED billing jump", async () => {
  const env = setupBrowserEnv();
  setLocale("zh-CN");
  const requests = [];
  let testScenario = "anthropic_ok";

  globalThis.fetch = async (url, options = {}) => {
    const path = new URL(String(url), "http://127.0.0.1:5173").pathname;
    const method = options.method ?? "GET";
    const body = options.body ? JSON.parse(String(options.body)) : undefined;
    requests.push({ path, method, body });

    if (path.endsWith("/settings/llm") && method === "GET") {
      return Response.json({
        active: false,
        provider: null,
        base_url: null,
        model: null,
        api_key_set: false,
        source: "none",
        preset_id: "deepseek",
        billing: {
          daily_budget_cny: "10",
          spent_today_cny: 0,
          billing_mode: "metered",
          price_source: "preset",
          input_cny_per_million: "2",
          output_cny_per_million: "8",
        },
      });
    }
    if (path.endsWith("/settings/llm/test") && method === "POST") {
      if (testScenario === "anthropic_ok") {
        return Response.json({
          ok: true,
          saved: true,
          latency_ms: 88,
          model: body.model,
          config: {
            active: true,
            provider: body.provider,
            base_url: body.base_url,
            model: body.model,
            api_key_set: true,
            source: "db",
            preset_id: "anthropic",
          },
        });
      }
      if (testScenario === "price_required") {
        return new Response(
          JSON.stringify({
            detail: { code: "MODEL_PRICE_REQUIRED", message: "模型 deepseek-v4.1-flash 尚未配置单价，无法启动计费调用。" },
            code: "MODEL_PRICE_REQUIRED",
            message: "模型 deepseek-v4.1-flash 尚未配置单价，无法启动计费调用。",
            request_id: "feedface0123456789abcdef01234567",
            error: {
              code: "MODEL_PRICE_REQUIRED",
              category: "billing",
              title: "缺少模型单价配置",
              message: "模型 deepseek-v4.1-flash 尚未配置单价，无法启动计费调用。",
              hint: "请在模型高级设置中填写输入/输出单价，或勾选“仅统计 token，不设金额上限”后再试。",
              action: { type: "open_billing_config", label: "配置单价 / 开启仅统计 Token" },
              retryable: false,
              retry_after: null,
              status: 503,
              details: { provider: "deepseek", model: "deepseek-v4.1-flash", base_url: "https://api.deepseek.com" },
              request_id: "feedface0123456789abcdef01234567",
            },
          }),
          { status: 503, headers: { "Content-Type": "application/json" } },
        );
      }
      return Response.json({ ok: true, saved: true, latency_ms: 95, model: body.model });
    }
    if (path.endsWith("/settings/overview")) {
      return Response.json({ account: { display_name: "Lueyu", email: "lueyu@example.com" }, counts: { memory: 0 } });
    }
    if (path.endsWith("/ops/health")) {
      return Response.json({ ok: true, database: true, llm: { configured: false }, worker: { alive: true } });
    }
    return Response.json({ items: [] });
  };

  const router = createMemoryRouter(
    [
      {
        element: h(AppStateProvider, null, h(InterviewAppearance, null, h(InterviewSettings))),
        path: "/settings",
      },
    ],
    { initialEntries: ["/settings"] },
  );

  let view;
  try {
    await act(async () => {
      view = create(h(RouterProvider, { router }));
    });

    // Verify all 7 provider cards render including Anthropic
    for (const id of ["deepseek", "openai", "anthropic", "qwen", "zhipu", "gemini", "custom"]) {
      assert.ok(view.root.findByProps({ "data-testid": `provider-card-${id}` }), `Missing card ${id}`);
    }
    // Advanced panel is folded by default
    assert.equal(view.root.findAllByProps({ "data-testid": "llm-advanced-panel" }).length, 0);

    // Click Anthropic card -> only paste API Key -> Test & Connect
    await act(async () => {
      view.root.findByProps({ "data-testid": "provider-card-anthropic" }).props.onClick();
    });
    const keyInput = view.root.findByProps({ type: "password" });
    await act(async () => {
      keyInput.props.onChange({ target: { value: "sk-ant-demo-key" } });
    });
    await act(async () => {
      view.root.findByProps({ "data-testid": "llm-test-btn" }).props.onClick();
    });

    const firstTest = requests.find((r) => r.path.endsWith("/settings/llm/test"));
    assert.deepEqual(firstTest.body, {
      provider: "anthropic",
      base_url: "https://api.anthropic.com/v1",
      model: "claude-sonnet-4-6",
      api_key: "sk-ant-demo-key",
      save_on_success: true,
    });
    assert.match(textContent(view.toJSON()), /已连接并保存/);
    assert.match(textContent(view.toJSON()), /88 ms/);

    // Trigger MODEL_PRICE_REQUIRED -> click action button -> auto-expands Advanced & billing section
    testScenario = "price_required";
    await act(async () => {
      view.root.findByProps({ "data-testid": "llm-test-btn" }).props.onClick();
    });
    assert.match(textContent(view.toJSON()), /deepseek-v4\.1-flash/);
    const billingActionBtn = view.root.findByProps({ "data-testid": "error-action-open_billing_config" });
    await act(async () => {
      billingActionBtn.props.onClick();
    });
    assert.equal(view.root.findAllByProps({ "data-testid": "llm-advanced-panel" }).length, 1);
    assert.equal(view.root.findAllByProps({ "data-testid": "llm-billing-section" }).length, 1);

    // Toggle token-only mode and retry -> sends billing_mode: "token_only"
    testScenario = "token_only_ok";
    const toggle = view.root.findByProps({ role: "switch", id: "ia-llm-token-only" });
    await act(async () => {
      toggle.props.onClick();
    });
    await act(async () => {
      view.root.findByProps({ "data-testid": "llm-test-btn" }).props.onClick();
    });
    const lastTest = requests.filter((r) => r.path.endsWith("/settings/llm/test")).at(-1);
    assert.equal(lastTest.body.billing?.billing_mode, "token_only");
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
    env.cleanup();
  }
});
