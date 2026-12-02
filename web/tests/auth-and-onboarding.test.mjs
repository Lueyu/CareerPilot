import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { MemoryRouter } from "react-router-dom";
import { act, create } from "react-test-renderer";
import AccountForm from "../src/interview/auth/AccountForm.tsx";
import DeveloperPatView from "../src/interview/auth/DeveloperPatView.tsx";
import RecoveryCeremony from "../src/interview/auth/RecoveryCeremony.tsx";
import FirstActionStarters from "../src/interview/onboarding/FirstActionStarters.tsx";
import GettingStartedChecklist from "../src/interview/onboarding/GettingStartedChecklist.tsx";
import { OnboardingProvider } from "../src/interview/onboarding/OnboardingContext.tsx";
import OnboardingWizard from "../src/interview/onboarding/OnboardingWizard.tsx";
import SpotlightTour from "../src/interview/onboarding/SpotlightTour.tsx";

function createMemoryStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem(k) {
      return map.has(k) ? map.get(k) : null;
    },
    setItem(k, v) {
      map.set(k, String(v));
    },
    removeItem(k) {
      map.delete(k);
    },
    clear() {
      map.clear();
    },
  };
}

function collectText(node) {
  if (node == null) return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(collectText).join(" ");
  if (typeof node === "object" && "children" in node) return collectText(node.children);
  return "";
}

async function flush() {
  for (let i = 0; i < 6; i++) {
    await act(async () => {
      await Promise.resolve();
    });
  }
}

async function withMockBrowser(fetchImpl, fn) {
  const prevWindow = Object.getOwnPropertyDescriptor(globalThis, "window");
  const prevDocument = Object.getOwnPropertyDescriptor(globalThis, "document");
  const prevLocalStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  const prevSessionStorage = Object.getOwnPropertyDescriptor(globalThis, "sessionStorage");
  const prevFetch = Object.getOwnPropertyDescriptor(globalThis, "fetch");

  const listeners = new Map();
  const localStorage = createMemoryStorage();
  const sessionStorage = createMemoryStorage();

  const mockWindow = {
    innerWidth: 1440,
    innerHeight: 900,
    localStorage,
    sessionStorage,
    location: { pathname: "/chat", search: "", assign() {} },
    navigator: { language: "zh-CN", languages: ["zh-CN"] },
    matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
    setTimeout: globalThis.setTimeout.bind(globalThis),
    clearTimeout: globalThis.clearTimeout.bind(globalThis),
    setInterval: globalThis.setInterval.bind(globalThis),
    clearInterval: globalThis.clearInterval.bind(globalThis),
    dispatchEvent() {
      return true;
    },
    addEventListener(type, cb) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(cb);
    },
    removeEventListener(type, cb) {
      listeners.get(type)?.delete(cb);
    },
    dispatchWindowEvent(type, event) {
      for (const cb of listeners.get(type) ?? []) cb(event);
    },
  };

  const mockRect = { left: 200, top: 640, width: 640, height: 96, right: 840, bottom: 736 };
  const mockDocument = {
    documentElement: { dataset: {} },
    querySelector: () => ({
      getBoundingClientRect: () => mockRect,
      scrollIntoView() {},
    }),
  };

  Object.defineProperty(globalThis, "window", { value: mockWindow, configurable: true, writable: true });
  Object.defineProperty(globalThis, "document", { value: mockDocument, configurable: true, writable: true });
  Object.defineProperty(globalThis, "localStorage", { value: localStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "sessionStorage", { value: sessionStorage, configurable: true, writable: true });
  if (fetchImpl) {
    Object.defineProperty(globalThis, "fetch", { value: fetchImpl, configurable: true, writable: true });
  }

  try {
    return await fn({ mockWindow, localStorage, sessionStorage });
  } finally {
    const restore = (k, d) => {
      if (d) Object.defineProperty(globalThis, k, d);
      else delete globalThis[k];
    };
    restore("window", prevWindow);
    restore("document", prevDocument);
    restore("localStorage", prevLocalStorage);
    restore("sessionStorage", prevSessionStorage);
    restore("fetch", prevFetch);
  }
}

test("AccountForm switches to register mode, renders first-owner banner, NIST soft meter, and dynamic OAuth visibility", async () => {
  await withMockBrowser(async () => Response.json({}), async () => {
    const providersWithOAuth = {
      registration_enabled: true,
      has_any_account: false,
      oauth: [
        { id: "google", name: "Google", flow: "redirect", enabled: true },
        { id: "wechat", name: "微信", flow: "qr", enabled: true },
      ],
      password_rules: { min_length: 8, max_length: 128, require_mixed_classes: false },
    };

    let tree;
    act(() => {
      tree = create(
        h(AccountForm, {
          providers: providersWithOAuth,
          onAuthenticated() {},
          onOpenReset() {},
          onOpenPat() {},
          onOpenWeChatQr() {},
        }),
      );
    });

    const initialText = collectText(tree.toJSON());
    assert.match(initialText, /Google/);
    assert.match(initialText, /微信/);

    // Switch to register tab
    const registerTab = tree.root
      .findAllByType("button")
      .find((b) => b.props.role === "tab" && b.props["aria-selected"] === false);
    assert.ok(registerTab, "register tab must exist when registration_enabled is true");
    act(() => registerTab.props.onClick());

    const regText = collectText(tree.toJSON());
    assert.match(regText, /首个注册将自动成为管理员|automatically claim Owner/);

    // Type 12+ char passphrase and confirm strong NIST tier without symbol torture
    const pwInput = tree.root.findByProps({ id: "cp-auth-password" });
    act(() => pwInput.props.onChange({ target: { value: "my-career-2026" } }));
    const meterText = collectText(tree.toJSON());
    assert.match(meterText, /优秀|Strong/);

    // When no OAuth providers configured, hide OAuth buttons
    act(() => {
      tree.update(
        h(AccountForm, {
          providers: {
            registration_enabled: true,
            has_any_account: true,
            oauth: [],
            password_rules: { min_length: 8, max_length: 128, require_mixed_classes: false },
          },
          onAuthenticated() {},
          onOpenReset() {},
          onOpenPat() {},
          onOpenWeChatQr() {},
        }),
      );
    });
    const noOAuthText = collectText(tree.toJSON());
    assert.doesNotMatch(noOAuthText, /Google/);

    act(() => tree.unmount());
  });
});

test("AccountForm shows 429 rate-limit countdown banner when server throttles login", async () => {
  await withMockBrowser(
    async () =>
      new Response(JSON.stringify({ detail: "尝试次数过多，请稍后再试。" }), {
        status: 429,
        headers: { "Content-Type": "application/json", "Retry-After": "45" },
      }),
    async () => {
      let tree;
      act(() => {
        tree = create(
          h(AccountForm, {
            providers: {
              registration_enabled: true,
              has_any_account: true,
              oauth: [],
              password_rules: { min_length: 8, max_length: 128, require_mixed_classes: false },
            },
            onAuthenticated() {},
            onOpenReset() {},
            onOpenPat() {},
            onOpenWeChatQr() {},
          }),
        );
      });

      act(() => {
        tree.root.findByProps({ id: "cp-auth-username" }).props.onChange({ target: { value: "lueyu" } });
        tree.root.findByProps({ id: "cp-auth-password" }).props.onChange({ target: { value: "wrongpass" } });
      });

      await act(async () => {
        await tree.root.findByType("form").props.onSubmit({ preventDefault() {} });
      });

      const errText = collectText(tree.toJSON());
      assert.match(errText, /45/);
      act(() => tree.unmount());
    },
  );
});

test("RecoveryCeremony chunks 32-char recovery code and gates continuation on confirmation", async () => {
  await withMockBrowser(async () => Response.json({}), async () => {
    let continued = false;
    let tree;
    act(() => {
      tree = create(
        h(RecoveryCeremony, {
          username: "lueyu",
          recoveryCode: "ABCD1234EFGH5678IJKL9012MNOP3456",
          onContinue: () => {
            continued = true;
          },
        }),
      );
    });

    const rendered = collectText(tree.toJSON());
    assert.match(rendered, /ABCD-1234/);
    assert.match(rendered, /MNOP-3456/);

    const continueBtn = tree.root
      .findAllByType("button")
      .find((b) => String(b.props.className || "").includes("cp-auth-primary-btn"));
    assert.ok(continueBtn, "continue button must exist");
    assert.equal(continueBtn.props.disabled, true, "continue must stay disabled before confirmation");

    const checkbox = tree.root.findByType("input");
    act(() => checkbox.props.onChange({ target: { checked: true } }));

    const enabledBtn = tree.root
      .findAllByType("button")
      .find((b) => String(b.props.className || "").includes("cp-auth-primary-btn"));
    assert.equal(enabledBtn.props.disabled, false);
    act(() => enabledBtn.props.onClick());
    assert.equal(continued, true);

    act(() => tree.unmount());
  });
});

test("DeveloperPatView trims pasted token whitespace and submits to /auth/pat", async () => {
  const calls = [];
  await withMockBrowser(
    async (url, init) => {
      calls.push({ url, body: JSON.parse(init.body) });
      return Response.json({
        authenticated: true,
        auth_method: "pat",
        is_owner: true,
        account: null,
        workspace: { id: 1, slug: "personal", name: "Personal", is_demo: false },
        identities: [],
        requires_onboarding: false,
      });
    },
    async () => {
      let authedToken = null;
      let tree;
      act(() => {
        tree = create(
          h(DeveloperPatView, {
            onAuthenticated: (_resp, token) => {
              authedToken = token;
            },
            onBack() {},
          }),
        );
      });

      act(() => {
        tree.root.findByProps({ id: "cp-pat-token" }).props.onChange({ target: { value: "  pat-secret\r\n123  " } });
      });
      await act(async () => {
        await tree.root.findByType("form").props.onSubmit({ preventDefault() {} });
      });

      assert.equal(calls.length, 1);
      assert.equal(calls[0].body.workspace, "personal");
      assert.equal(calls[0].body.token, "pat-secret123");
      assert.equal(authedToken, "pat-secret123");
      act(() => tree.unmount());
    },
  );
});

test("OnboardingWizard steps through 1->2->3 with shared-LLM green-light and persists profile", async () => {
  const actions = [];
  const statePayload = {
    workspace: {
      slug: "u-alice",
      name: "Alice",
      target_role: "AI Agent 应用开发工程师",
      target_level: "P6",
      focus_domains: ["rag", "harness"],
    },
    onboarding: {
      version: 1,
      wizard_completed_at: null,
      wizard_skipped_at: null,
      tour_completed_at: null,
      tour_skipped_at: null,
      checklist_dismissed: false,
      focus_domains: ["rag", "harness"],
      should_show_wizard: true,
      should_show_tour: false,
      show_checklist: true,
    },
    llm: {
      configured: true,
      source: "shared",
      model: "deepseek-chat",
      provider: "deepseek",
      preset_id: "deepseek",
      base_url: "https://api.deepseek.com/v1",
      daily_limit_cny: "10.00",
    },
    checklist: {
      role_configured: true,
      model_ready: true,
      first_practice_done: false,
      material_or_competency_checked: false,
      completed_count: 2,
      total_count: 4,
    },
  };

  await withMockBrowser(
    async (url, init = {}) => {
      const path = String(url);
      if (path.endsWith("/onboarding/state") && (init.method || "GET") === "GET") {
        return Response.json(statePayload);
      }
      if (path.endsWith("/onboarding/state") && init.method === "PATCH") {
        const body = JSON.parse(init.body);
        actions.push(body.action);
        if (body.action === "complete_wizard") {
          return Response.json({
            ...statePayload,
            onboarding: {
              ...statePayload.onboarding,
              wizard_completed_at: "2026-12-02T00:00:00Z",
              should_show_wizard: false,
              should_show_tour: true,
            },
          });
        }
        return Response.json(statePayload);
      }
      if (path.endsWith("/settings/llm/presets")) {
        return Response.json({
          presets: [
            { id: "deepseek", name: "DeepSeek", name_en: "DeepSeek", provider: "deepseek", base_url: "https://api.deepseek.com", default_model: "deepseek-chat", models: [] },
            { id: "openai", name: "OpenAI", name_en: "OpenAI", provider: "openai", base_url: "https://api.openai.com/v1", default_model: "gpt-4.1-mini", models: [] },
          ],
        });
      }
      return Response.json({});
    },
    async () => {
      let tree;
      act(() => {
        tree = create(
          h(MemoryRouter, { initialEntries: ["/onboarding"] },
            h(OnboardingProvider, null, h(OnboardingWizard)),
          ),
        );
      });
      await flush();

      // Step 1 highlights honest UNKNOWN boundary
      assert.match(collectText(tree.toJSON()), /UNKNOWN/);

      // Advance Step 1 -> Step 2
      const next1 = tree.root
        .findAllByType("button")
        .find((b) => String(b.props.className || "").includes("cp-ob-cta-btn"));
      act(() => next1.props.onClick());
      assert.match(collectText(tree.toJSON()), /目标岗位|Target role/);

      // Save Step 2 -> Step 3
      const next2 = tree.root
        .findAllByType("button")
        .find((b) => String(b.props.className || "").includes("cp-ob-cta-btn"));
      await act(async () => {
        await next2.props.onClick();
      });
      assert.ok(actions.includes("save_profile"), "Step 2 must persist profile via PATCH /onboarding/state");

      // Step 3 shows green-light shared model status
      const step3Text = collectText(tree.toJSON());
      assert.match(step3Text, /deepseek-chat/);
      assert.match(step3Text, /实例共享默认模型|Shared default/);

      // Complete wizard
      const finishBtn = tree.root
        .findAllByType("button")
        .find((b) => String(b.props.className || "").includes("cp-ob-cta-btn"));
      await act(async () => {
        await finishBtn.props.onClick();
      });
      assert.ok(actions.includes("complete_wizard"), "Finish must report complete_wizard");
      act(() => tree.unmount());
    },
  );
});

test("SpotlightTour advances through all 5 stops via keyboard and finishes cleanly", async () => {
  const progressActions = [];
  const tourState = {
    workspace: { slug: "personal", name: "Personal", target_role: "AI Engineer", target_level: "P6", focus_domains: [] },
    onboarding: {
      version: 1,
      wizard_completed_at: "2026-12-02T00:00:00Z",
      wizard_skipped_at: null,
      tour_completed_at: null,
      tour_skipped_at: null,
      checklist_dismissed: false,
      focus_domains: [],
      should_show_wizard: false,
      should_show_tour: true,
      show_checklist: true,
    },
    llm: {
      ready: true,
      source: "global_owner",
      model: "deepseek-chat",
      provider: "deepseek",
      has_workspace_key: false,
      shared_available: true,
      shared_remaining_calls: null,
      shared_daily_limit: 20,
    },
    checklist: {
      role_configured: true,
      model_ready: true,
      first_practice_done: false,
      material_or_competency_checked: false,
      completed_count: 2,
      total_count: 4,
    },
  };

  await withMockBrowser(
    async (url, init = {}) => {
      const path = String(url);
      if (path.endsWith("/onboarding/state") && (init.method || "GET") === "GET") {
        return Response.json(tourState);
      }
      if (path.endsWith("/onboarding/state") && init.method === "PATCH") {
        const body = JSON.parse(init.body);
        progressActions.push(body.action);
        return Response.json({
          ...tourState,
          onboarding: {
            ...tourState.onboarding,
            tour_completed_at: "2026-12-02T00:01:00Z",
            should_show_tour: false,
          },
        });
      }
      return Response.json({});
    },
    async ({ mockWindow }) => {
      let tree;
      act(() => {
        tree = create(
          h(MemoryRouter, { initialEntries: ["/chat"] },
            h(OnboardingProvider, null, h(SpotlightTour)),
          ),
        );
      });
      await flush();

      assert.match(collectText(tree.toJSON()), /1 \/ 5/);

      for (let step = 2; step <= 5; step++) {
        act(() => mockWindow.dispatchWindowEvent("keydown", { key: "ArrowRight", preventDefault() {} }));
        assert.match(collectText(tree.toJSON()), new RegExp(`${step} / 5`));
      }

      // ArrowRight on step 5 completes tour
      await act(async () => {
        mockWindow.dispatchWindowEvent("keydown", { key: "ArrowRight", preventDefault() {} });
        await Promise.resolve();
      });
      await flush();
      assert.deepEqual(progressActions, ["complete_tour"]);
      act(() => tree.unmount());
    },
  );
});

test("GettingStartedChecklist renders progress and dismisses; FirstActionStarters triggers callbacks", async () => {
  const actions = [];
  const state = {
    workspace: { slug: "personal", name: "Personal", target_role: "AI Engineer", target_level: "P6", focus_domains: [] },
    onboarding: {
      version: 1,
      wizard_completed_at: "2026-12-02T00:00:00Z",
      wizard_skipped_at: null,
      tour_completed_at: "2026-12-02T00:01:00Z",
      tour_skipped_at: null,
      checklist_dismissed: false,
      focus_domains: [],
      should_show_wizard: false,
      should_show_tour: false,
      show_checklist: true,
    },
    llm: {
      ready: true,
      source: "global_owner",
      model: "deepseek-chat",
      provider: "deepseek",
      has_workspace_key: false,
      shared_available: true,
      shared_remaining_calls: null,
      shared_daily_limit: 20,
    },
    checklist: {
      role_configured: true,
      model_ready: true,
      first_practice_done: false,
      material_or_competency_checked: false,
      completed_count: 2,
      total_count: 4,
    },
  };

  await withMockBrowser(
    async (url, init = {}) => {
      const path = String(url);
      if (path.endsWith("/onboarding/state") && (init.method || "GET") === "GET") {
        return Response.json(state);
      }
      if (path.endsWith("/onboarding/state") && init.method === "PATCH") {
        const body = JSON.parse(init.body);
        actions.push(body.action);
        return Response.json({
          ...state,
          onboarding: { ...state.onboarding, checklist_dismissed: true, show_checklist: false },
        });
      }
      return Response.json({});
    },
    async () => {
      let liveExamClicked = false;
      let mockClicked = false;
      let tree;
      act(() => {
        tree = create(
          h(MemoryRouter, { initialEntries: ["/chat"] },
            h(OnboardingProvider, null,
              h("div", null,
                h(GettingStartedChecklist),
                h(FirstActionStarters, {
                  onStartLiveExam: () => { liveExamClicked = true; },
                  onStartMock: () => { mockClicked = true; },
                }),
              ),
            ),
          ),
        );
      });
      await flush();

      const text = collectText(tree.toJSON());
      assert.match(text, /2 \/ 4/);
      assert.match(text, /1 题快速摸底诊断/);
      assert.match(text, /定制一场 AI 模拟面试/);

      const starterButtons = tree.root
        .findAllByType("button")
        .filter((b) => String(b.props.className || "").includes("cp-starter-card"));
      assert.equal(starterButtons.length, 3);
      act(() => starterButtons[0].props.onClick());
      act(() => starterButtons[1].props.onClick());
      assert.equal(liveExamClicked, true);
      assert.equal(mockClicked, true);

      const dismissBtn = tree.root
        .findAllByType("button")
        .find((b) => String(b.props.className || "").includes("cp-checklist-dismiss"));
      await act(async () => {
        await dismissBtn.props.onClick();
      });
      assert.deepEqual(actions, ["dismiss_checklist"]);
      act(() => tree.unmount());
    },
  );
});
