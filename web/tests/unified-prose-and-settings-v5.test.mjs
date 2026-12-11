import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { AppStateProvider } from "../src/components/AppState.tsx";
import { getLocale, setLocale } from "../src/i18n.ts";
import { InterviewAppearance } from "../src/interview/appearance.tsx";
import InterviewSettings from "../src/interview/InterviewSettings.tsx";
import {
  FigureCanvas,
  UnifiedProse,
  parseCalloutAlert,
  stabilizeStreamingMarkdown,
} from "../src/interview/kit/UnifiedProse.tsx";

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

  const localStorage = createMemoryStorage();
  const sessionStorage = createMemoryStorage();
  let clipboardText = "";
  const mockNavigator = {
    language: "zh-CN",
    languages: ["zh-CN"],
    clipboard: {
      writeText: async (txt) => {
        clipboardText = String(txt);
      },
    },
  };

  const viewport = Object.assign(new EventTarget(), {
    localStorage,
    sessionStorage,
    navigator: mockNavigator,
    matchMedia: () => Object.assign(new EventTarget(), { matches: false }),
    confirm: () => {
      throw new Error("window.confirm must never be called");
    },
    prompt: () => {
      throw new Error("window.prompt must never be called");
    },
  });

  Object.defineProperty(globalThis, "window", { value: viewport, configurable: true, writable: true });
  Object.defineProperty(globalThis, "localStorage", { value: localStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "sessionStorage", { value: sessionStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "navigator", { value: mockNavigator, configurable: true, writable: true });
  Object.defineProperty(globalThis, "document", {
    value: {
      activeElement: null,
      documentElement: { dataset: {} },
    },
    configurable: true,
    writable: true,
  });

  return {
    getClipboardText: () => clipboardText,
    cleanup() {
      setLocale(previousLocale);
      for (const [key, desc] of Object.entries(prevDescriptors)) {
        if (desc) Object.defineProperty(globalThis, key, desc);
        else delete globalThis[key];
      }
    },
  };
}

// ============================================================================
// 1. UnifiedProse Helpers & Rendering Tests
// ============================================================================

test("stabilizeStreamingMarkdown closes unclosed code fences and unclosed $$ math blocks safely", () => {
  const partialCode = "### 原理\n```python\ndef rrf(k):\n    return 1 / k";
  const stabilizedCode = stabilizeStreamingMarkdown(partialCode);
  assert.ok(stabilizedCode.endsWith("\n```"));

  const closedCode = "```python\nx = 1\n```";
  assert.equal(stabilizeStreamingMarkdown(closedCode), closedCode);

  const partialMath = "公式如下：\n$$\n\\sum_{i=1}^n \\frac{1}{k + r_i}";
  const stabilizedMath = stabilizeStreamingMarkdown(partialMath);
  assert.ok(stabilizedMath.endsWith("\n$$"));

  const closedMath = "$$E = mc^2$$";
  assert.equal(stabilizeStreamingMarkdown(closedMath), closedMath);

  // $$ inside a closed code block must NOT falsely append $$
  const bashCodeWithDollars = "```bash\necho $$\n```";
  assert.equal(stabilizeStreamingMarkdown(bashCodeWithDollars), bashCodeWithDollars);
});

test("parseCalloutAlert recognizes GFM TIP, IMPORTANT, WARNING, and NOTE alerts", () => {
  const imp = parseCalloutAlert("[!IMPORTANT]\n量化延迟预算 < 100ms");
  assert.equal(imp?.kind, "important");
  assert.equal(imp?.titleZh, "面试必答得分点");
  assert.equal(imp?.titleEn, "Important");
  assert.match(imp?.body ?? "", /100ms/);

  const tip = parseCalloutAlert("[!TIP] 先给一句话结论");
  assert.equal(tip?.kind, "tip");
  assert.equal(tip?.titleZh, "核心直觉");
  assert.equal(tip?.body, "先给一句话结论");

  const warn = parseCalloutAlert("[!WARNING]\n避免忽略冷启动尾延迟");
  assert.equal(warn?.kind, "warning");
  assert.equal(warn?.titleZh, "常见追问陷阱");

  const note = parseCalloutAlert("[!NOTE]\n仅限生产环境 P99 指标");
  assert.equal(note?.kind, "note");
  assert.equal(note?.titleZh, "补充说明");

  assert.equal(parseCalloutAlert("普通引用文本"), null);
});

test("UnifiedProse renders H2, semantic callouts, IDE code header with copy, tables, FigureCanvas images, Lightbox, and inline figure anchors", async () => {
  const env = setupBrowserEnv();
  setLocale("zh-CN");

  const markdown = [
    "## 混合检索架构",
    "",
    "> [!IMPORTANT]",
    "> **必答要点**：量化延迟预算 `< 100ms`，同时说明 `RRF` 融合系数。",
    "",
    "<!-- figure:arch_flow -->",
    "",
    "```python",
    "def rrf(rank, k=60):",
    "    return 1.0 / (k + rank)",
    "```",
    "",
    "| 阶段 | P99 延迟 |",
    "| --- | --- |",
    "| 向量召回 | 18ms |",
    "",
    "![图 1 · 架构示意图](https://example.com/rag-arch.png)",
    "",
    "![危险链接](javascript:alert(1))",
  ].join("\n");

  let view;
  try {
    await act(async () => {
      view = create(
        h(UnifiedProse, {
          text: markdown,
          inlineFigures: {
            arch_flow: h(
              FigureCanvas,
              { title: "RAG 流水线", caption: "图 0 · 检索重排链路", basisLabel: "实测架构" },
              h("svg", { "data-testid": "inline-arch-svg" }),
            ),
          },
        }),
      );
    });

    // H2 heading
    const h2s = view.root.findAllByType("h2");
    assert.equal(h2s.length, 1);
    assert.match(textContent(h2s[0]), /混合检索架构/);

    // Semantic callout card
    const callout = view.root.findByProps({ "data-callout-kind": "important" });
    assert.match(textContent(callout), /面试必答得分点/);
    assert.match(textContent(callout), /量化延迟预算/);

    // Inline figure anchor rendered between paragraphs
    const inlineAnchor = view.root.findByProps({ "data-figure-key": "arch_flow" });
    assert.ok(inlineAnchor.findByProps({ "data-testid": "inline-arch-svg" }));
    assert.match(textContent(inlineAnchor), /RAG 流水线/);

    // IDE code header bar + copy interaction
    const langBadge = view.root.findByProps({ "data-testid": "code-lang-badge" });
    assert.equal(textContent(langBadge).trim(), "Python");
    const copyBtn = view.root.findByProps({ "data-testid": "code-copy-btn" });
    assert.match(textContent(copyBtn), /复制代码/);
    await act(async () => {
      await copyBtn.props.onClick();
    });
    assert.match(textContent(view.root.findByProps({ "data-testid": "code-copy-btn" })), /已复制 ✓/);
    assert.match(env.getClipboardText(), /def rrf/);

    // Frameless table wrap
    const tableWrap = view.root.findByProps({ className: "cp-prose-table-wrap" });
    assert.match(textContent(tableWrap), /向量召回/);

    // Safe https:// image renders real <img> inside FigureCanvas; unsafe javascript: image is blocked
    const imgs = view.root.findAllByType("img");
    assert.equal(imgs.length, 1);
    assert.equal(imgs[0].props.src, "https://example.com/rag-arch.png");
    assert.equal(imgs[0].props.alt, "图 1 · 架构示意图");

    // Lightbox zoom opens & closes on FigureCanvas
    const zoomBtns = view.root.findAllByProps({ "data-testid": "figure-zoom-btn" });
    assert.ok(zoomBtns.length >= 2, "Expected FigureCanvas zoom button on inline figure & image");
    await act(async () => {
      zoomBtns[0].props.onClick();
    });
    const lightbox = view.root.findByProps({ "data-testid": "figure-lightbox" });
    assert.equal(lightbox.props.role, "dialog");
    assert.equal(lightbox.props["aria-modal"], "true");

    const closeBtn = lightbox.findByProps({ className: "cp-figure-lightbox-close" });
    await act(async () => {
      closeBtn.props.onClick();
    });
    assert.equal(view.root.findAllByProps({ "data-testid": "figure-lightbox" }).length, 0);
  } finally {
    if (view) await act(async () => view.unmount());
    env.cleanup();
  }
});

// ============================================================================
// 2. Settings v5 4-Tab IA, OAuth & Memory Deletion, Multi-Model Provider Pool
// ============================================================================

test("InterviewSettings v5 renders 4-tab left secondary navigation synced to ?tab=, removes OAuth and Memory Review card, and manages Multi-Model Provider Pool", async () => {
  const env = setupBrowserEnv();
  setLocale("zh-CN");
  const requests = [];

  let registryState = {
    version: 2,
    default_model_id: "gemini::gemini-2.5-pro",
    fast_model_id: "gemini::gemini-2.5-flash",
    source: "db",
    providers: [
      {
        id: "gemini",
        provider: "gemini",
        label: "Google Gemini",
        base_url: "https://generativelanguage.googleapis.com/v1beta/openai",
        api_key_set: true,
        source: "db",
        models: [
          {
            id: "gemini::gemini-2.5-pro",
            model: "gemini-2.5-pro",
            label: "Gemini 2.5 Pro",
            enabled: true,
            capabilities: { vision: true, native_pdf: true, reasoning: true },
          },
          {
            id: "gemini::gemini-2.5-flash",
            model: "gemini-2.5-flash",
            label: "Gemini 2.5 Flash",
            enabled: true,
            capabilities: { vision: true, native_pdf: true, reasoning: false },
          },
        ],
      },
      {
        id: "deepseek",
        provider: "deepseek",
        label: "DeepSeek",
        base_url: "https://api.deepseek.com",
        api_key_set: true,
        source: "db",
        models: [
          {
            id: "deepseek::deepseek-chat",
            model: "deepseek-chat",
            label: "DeepSeek Chat (V3)",
            enabled: true,
            capabilities: { vision: false, native_pdf: false, reasoning: false },
          },
        ],
      },
    ],
  };

  globalThis.fetch = async (url, options = {}) => {
    const path = new URL(String(url), "http://localhost").pathname;
    const method = options.method ?? "GET";
    const body = options.body ? JSON.parse(String(options.body)) : undefined;
    requests.push({ path, method, body });

    if (path.endsWith("/settings/models") && method === "GET") {
      return Response.json(registryState);
    }
    if (path.endsWith("/settings/models/routing") && method === "PUT") {
      registryState = {
        ...registryState,
        default_model_id: body.default_model_id,
        fast_model_id: body.fast_model_id,
      };
      return Response.json(registryState);
    }
    if (path.includes("/settings/models/providers/") && method === "PUT") {
      const pid = decodeURIComponent(path.split("/").pop());
      const updatedProvider = {
        id: pid,
        provider: body.provider,
        label: body.label,
        base_url: body.base_url,
        api_key_set: Boolean(body.api_key) || true,
        source: "db",
        models: body.models,
      };
      const exists = registryState.providers.some((p) => p.id === pid);
      registryState = {
        ...registryState,
        providers: exists
          ? registryState.providers.map((p) => (p.id === pid ? updatedProvider : p))
          : [...registryState.providers, updatedProvider],
      };
      return Response.json(registryState);
    }
    if (path.endsWith("/settings/llm-sharing") && method === "GET") {
      return Response.json({ enabled: true, per_workspace_daily_limit_cny: "5.00" });
    }
    if (path.endsWith("/settings/asr") && method === "GET") {
      return Response.json({
        active: false,
        provider: "siliconflow",
        base_url: "https://api.siliconflow.cn/v1/audio/transcriptions",
        model: "FunAudioLLM/SenseVoiceSmall",
        api_key_set: false,
        source: "none",
      });
    }
    if (path.endsWith("/settings/overview")) {
      return Response.json({
        account: { display_name: "Lueyu", email: "lueyu@example.com" },
        workspace: { id: 1, name: "Personal", slug: "personal", is_demo: false },
        counts: { memory: 3 },
      });
    }
    if (path.endsWith("/ops/health")) {
      return Response.json({
        ok: true,
        database: true,
        llm: { configured: true, model: "gemini-2.5-pro" },
        worker: { alive: true, age_seconds: 5 },
      });
    }
    if (path.endsWith("/observatory/traces")) {
      return Response.json({ items: [] });
    }
    if (path.endsWith("/auth/developer-tokens")) {
      return Response.json({ items: [] });
    }
    return Response.json({});
  };

  const router = createMemoryRouter(
    [
      {
        path: "/settings",
        element: h(AppStateProvider, null, h(InterviewAppearance, null, h(InterviewSettings))),
      },
    ],
    { initialEntries: ["/settings"] },
  );

  let view;
  try {
    await act(async () => {
      view = create(h(RouterProvider, { router }));
    });

    // 1. Verify 4-tab left secondary navigation
    const nav = view.root.findByProps({ "data-testid": "settings-secondary-nav" });
    const tabs = nav.findAllByProps({ role: "tab" });
    assert.equal(tabs.length, 4);
    assert.deepEqual(
      tabs.map((t) => t.props["data-tab"]),
      ["models", "appearance", "account", "diagnostics"],
    );
    assert.equal(tabs[0].props["aria-selected"], true);

    // 2. Verify Models tab renders Dual-Slot Routing + Multi-Provider Pool + Capability Pills + ASR + Sharing
    const modelsText = textContent(view.toJSON());
    assert.match(modelsText, /默认主对话模型/);
    assert.match(modelsText, /后台轻量模型/);
    assert.match(modelsText, /Google Gemini/);
    assert.match(modelsText, /DeepSeek/);
    assert.match(modelsText, /视觉 Vision/);
    assert.match(modelsText, /原生 PDF/);
    assert.match(modelsText, /深度思考/);
    assert.match(modelsText, /云端语音转写/);
    assert.match(modelsText, /多用户共享默认模型策略/);

    // Update dual-slot routing and submit PUT /settings/models/routing
    const fastSelect = view.root.findByProps({ "data-testid": "fast-model-select" });
    await act(async () => {
      fastSelect.props.onChange({ target: { value: "deepseek::deepseek-chat" } });
    });
    const routingForm = view.root
      .findByProps({ "data-testid": "models-routing-card" })
      .findByType("form");
    await act(async () => {
      await routingForm.props.onSubmit({ preventDefault() {} });
    });
    const routingReq = requests.find((r) => r.path.endsWith("/settings/models/routing"));
    assert.deepEqual(routingReq?.body, {
      default_model_id: "gemini::gemini-2.5-pro",
      fast_model_id: "deepseek::deepseek-chat",
    });

    // Toggle capability pill on gemini-2.5-flash and save via PUT /settings/models/providers/gemini
    const reasoningPill = view.root.findByProps({
      "data-testid": "cap-reasoning-gemini-gemini-2.5-flash",
    });
    assert.equal(reasoningPill.props["aria-pressed"], false);
    await act(async () => {
      reasoningPill.props.onClick();
    });
    assert.equal(
      view.root.findByProps({ "data-testid": "cap-reasoning-gemini-gemini-2.5-flash" }).props[
        "aria-pressed"
      ],
      true,
    );
    const geminiForm = view.root
      .findByProps({ "data-testid": "provider-pool-card-gemini" })
      .findByType("form");
    await act(async () => {
      await geminiForm.props.onSubmit({ preventDefault() {} });
    });
    const providerPut = requests.find((r) => r.path.endsWith("/settings/models/providers/gemini"));
    assert.ok(providerPut, "Expected PUT /settings/models/providers/gemini");
    const savedFlash = providerPut.body.models.find((m) => m.model === "gemini-2.5-flash");
    assert.equal(savedFlash.capabilities.reasoning, true);

    // Add Anthropic provider from catalog
    await act(async () => {
      view.root.findByProps({ "data-testid": "add-provider-anthropic" }).props.onClick();
    });
    assert.ok(view.root.findByProps({ "data-testid": "provider-pool-card-anthropic" }));

    // 3. Switch to Appearance tab -> syncs ?tab=appearance, shows theme + onboarding replay
    await act(async () => {
      view.root.findByProps({ "data-testid": "settings-tab-appearance" }).props.onClick();
    });
    assert.equal(router.state.location.search, "?tab=appearance");
    assert.ok(view.root.findByProps({ "data-testid": "cp-onboarding-replay-card" }));

    // 4. Switch to Account tab -> syncs ?tab=account, ZERO OAuth bindings, ZERO /auth/identities call
    await act(async () => {
      view.root.findByProps({ "data-testid": "settings-tab-account" }).props.onClick();
    });
    assert.equal(router.state.location.search, "?tab=account");
    const accountText = textContent(view.toJSON());
    assert.equal(/GitHub|WeChat|微信|第三方绑定/i.test(accountText), false);
    assert.equal(
      requests.some((r) => r.path.includes("/auth/identities")),
      false,
      "Settings must never fetch /auth/identities after OAuth removal",
    );

    // 5. Switch to Diagnostics tab -> syncs ?tab=diagnostics, shows Diagnostics + Owner Developer PAT
    await act(async () => {
      view.root.findByProps({ "data-testid": "settings-tab-diagnostics" }).props.onClick();
    });
    assert.equal(router.state.location.search, "?tab=diagnostics");
    assert.ok(view.root.findByProps({ "data-testid": "cp-developer-tokens-card" }));
    assert.match(textContent(view.toJSON()), /运行诊断与追踪/);

    // 6. Verify Memory Review card is completely absent in Settings
    assert.equal(view.root.findAllByProps({ "data-section": "memory" }).length, 0);
    assert.equal(/记忆与候选审核/.test(textContent(view.toJSON())), false);
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
    env.cleanup();
  }
});

test("Static hygiene invariants: tokens-v4 prose vars, OAuth & Memory removal, zero inline styles across v5 files", async () => {
  const [tokensCss, proseTsx, proseCss, settingsTsx, accountSecTsx, modelsPanelTsx] =
    await Promise.all([
      readFile(new URL("../src/interview/styles/tokens-v4.css", import.meta.url), "utf8"),
      readFile(new URL("../src/interview/kit/UnifiedProse.tsx", import.meta.url), "utf8"),
      readFile(new URL("../src/interview/kit/unifiedProse.css", import.meta.url), "utf8"),
      readFile(new URL("../src/interview/InterviewSettings.tsx", import.meta.url), "utf8"),
      readFile(new URL("../src/interview/settings/AccountSecuritySection.tsx", import.meta.url), "utf8"),
      readFile(new URL("../src/interview/settings/ModelsRegistryPanel.tsx", import.meta.url), "utf8"),
    ]);

  // Prose design tokens (Warm Xuan-Paper Day Ink & Pine-Soot Chalk)
  assert.match(tokensCss, /--cp-prose-body:\s*#1c1a17;/i);
  assert.match(tokensCss, /--cp-prose-body:\s*#e6e1d8;/i);
  assert.match(tokensCss, /--cp-prose-measure:\s*72ch;/i);
  assert.match(proseCss, /\.cp-prose\s+h2/);
  assert.match(proseCss, /\.cp-figure-canvas/);

  // Complete removal of OAuth bindings from AccountSecuritySection
  for (const forbidden of [
    "OAuthIcons",
    "WeChatQrModal",
    "identities",
    "unlinkIdentity",
    "GitHubBrandIcon",
    "GoogleBrandIcon",
    "WeChatBrandIcon",
    "workspaceLlm",
  ]) {
    assert.equal(
      accountSecTsx.includes(forbidden),
      false,
      `AccountSecuritySection.tsx must not reference removed symbol: ${forbidden}`,
    );
  }

  // Complete removal of Memory Review card from InterviewSettings
  assert.equal(settingsTsx.includes('sectionId="memory"'), false);
  assert.equal(settingsTsx.includes("记忆与候选审核"), false);
  assert.equal(settingsTsx.includes("/chat?memory=1"), false);

  // Zero inline style={{}}, zero window.confirm/prompt, zero barrel kit imports
  for (const [name, src] of [
    ["UnifiedProse.tsx", proseTsx],
    ["InterviewSettings.tsx", settingsTsx],
    ["AccountSecuritySection.tsx", accountSecTsx],
    ["ModelsRegistryPanel.tsx", modelsPanelTsx],
  ]) {
    assert.equal(/\bstyle=\{\{/.test(src), false, `${name} must not use inline style={{}}`);
    assert.equal(/window\.(confirm|prompt)\b/.test(src), false, `${name} must not call window.confirm/prompt`);
    assert.equal(/from\s+["']\.\.?\/kit["']/.test(src), false, `${name} must not barrel-import kit`);
  }
});
