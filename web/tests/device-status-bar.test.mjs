import assert from "node:assert/strict";
import { test } from "node:test";
import { readFile } from "node:fs/promises";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { createMemoryRouter, MemoryRouter, RouterProvider } from "react-router-dom";

import { devicesApi } from "../src/api/devices.ts";
import { DeviceStatusBar } from "../src/interview/layout/DeviceStatusBar.tsx";
import { DevicesPanel } from "../src/interview/settings/DevicesPanel.tsx";
import InterviewSettings from "../src/interview/InterviewSettings.tsx";
import { AppStateProvider } from "../src/components/AppState.tsx";
import { WorkspaceSessionContext } from "../src/interview/auth/AuthGate.tsx";
import { InterviewAppearance } from "../src/interview/appearance.tsx";
import { getLocale, setLocale } from "../src/i18n.ts";

function textContent(node) {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textContent).join(" ");
  if (typeof node === "object" && "children" in node) return textContent(node.children);
  return "";
}

function createMemoryStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
    clear: () => map.clear(),
  };
}

function setupBrowserEnv(t, pathname = "/settings") {
  const prevLocale = getLocale();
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
  const win = Object.assign(new EventTarget(), {
    localStorage,
    sessionStorage,
    innerWidth: 1280,
    location: { origin: "http://localhost:5173", pathname, search: "" },
    matchMedia: () => ({
      matches: false,
      media: "",
      addEventListener() {},
      removeEventListener() {},
      addListener() {},
      removeListener() {},
    }),
    setTimeout,
    clearTimeout,
  });
  const doc = {
    documentElement: { dataset: {}, style: {}, lang: "zh-CN" },
    body: { style: {}, dataset: {} },
    title: "",
    addEventListener() {},
    removeEventListener() {},
    querySelector: () => null,
    getElementById: () => null,
  };
  Object.defineProperty(globalThis, "window", { value: win, configurable: true, writable: true });
  Object.defineProperty(globalThis, "document", { value: doc, configurable: true, writable: true });
  Object.defineProperty(globalThis, "localStorage", { value: localStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "sessionStorage", { value: sessionStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "navigator", {
    value: { clipboard: { writeText: async () => {} } },
    configurable: true,
    writable: true,
  });
  t.after(() => {
    setLocale(prevLocale);
    for (const [k, desc] of Object.entries(prevDescriptors)) {
      if (desc) Object.defineProperty(globalThis, k, desc);
      else delete globalThis[k];
    }
  });
}

async function flushMicrotasks() {
  await Promise.resolve();
  await Promise.resolve();
  await new Promise((r) => setTimeout(r, 0));
}

test("DeviceStatusBar hides with 0 devices, renders offline banner & online indicator", async (t) => {
  setupBrowserEnv(t, "/chat");
  setLocale("zh-CN");

  let mode = "none";
  globalThis.fetch = async (url) => {
    if (String(url).includes("/devices")) {
      if (mode === "none") {
        return Response.json({ items: [], total_count: 0, online_count: 0, queued_tasks_count: 0 });
      }
      if (mode === "offline") {
        return Response.json({
          items: [
            {
              id: 1,
              name: "MacBook",
              online: false,
              last_seen_at: "2026-12-10T14:02:00Z",
              capabilities: ["codekit"],
              repos: [],
              scopes: ["tasks:pull"],
              byok_sync_consented: true,
              revoked_at: null,
              queued_tasks_count: 2,
            },
          ],
          total_count: 1,
          online_count: 0,
          queued_tasks_count: 2,
        });
      }
      return Response.json({
        items: [
          {
            id: 1,
            name: "MacBook",
            online: true,
            last_seen_at: "2026-12-10T14:10:00Z",
            capabilities: ["codekit", "docker"],
            repos: [],
            scopes: ["tasks:pull"],
            byok_sync_consented: true,
            revoked_at: null,
            queued_tasks_count: 0,
          },
        ],
        total_count: 1,
        online_count: 1,
        queued_tasks_count: 0,
      });
    }
    return Response.json({});
  };

  // 0 paired devices -> renders null
  let view;
  await act(async () => {
    view = create(h(MemoryRouter, null, h(DeviceStatusBar)));
    await flushMicrotasks();
  });
  assert.equal(view.toJSON(), null);

  // Offline paired device -> renders global degradation banner + queued count + /settings?tab=devices link
  mode = "offline";
  await act(async () => {
    globalThis.window.dispatchEvent(new Event("interview-devices-changed"));
    await flushMicrotasks();
  });
  const offText = textContent(view.toJSON());
  assert.match(offText, /MacBook/);
  assert.match(offText, /离线/);
  assert.match(offText, /2/);
  const link = view.root.findByProps({ "data-testid": "device-status-settings-link" });
  assert.equal(link.props.to, "/settings?tab=devices");

  // Online paired device -> renders online status bar
  mode = "online";
  await act(async () => {
    globalThis.window.dispatchEvent(new Event("interview-devices-changed"));
    await flushMicrotasks();
  });
  const onText = textContent(view.toJSON());
  assert.match(onText, /在线/);
  await act(async () => view.unmount());
});

test("DevicesPanel generates 6-digit pairing code, revokes device, and integrates into InterviewSettings ?tab=devices", async (t) => {
  setupBrowserEnv(t, "/settings");
  setLocale("zh-CN");
  const calls = [];
  let devicesState = [
    {
      id: 4,
      name: "Workstation",
      online: true,
      last_seen_at: "2026-12-10T14:10:00Z",
      capabilities: ["codekit", "docker"],
      repos: [{ alias: "rag-demo" }],
      scopes: ["tasks:pull", "byok:read"],
      byok_sync_consented: true,
      revoked_at: null,
      queued_tasks_count: 1,
    },
  ];
  globalThis.fetch = async (url, init = {}) => {
    const raw = String(url);
    const method = (init.method || "GET").toUpperCase();
    calls.push({ raw, method });
    if (raw.includes("/devices/pair/start") && method === "POST") {
      return Response.json({
        pairing_code: "482910",
        expires_in_seconds: 600,
        byok_sync_consented: true,
        cli_command: "interviewbuddy pair --code 482910",
      });
    }
    if (raw.includes("/devices/4/revoke") && method === "POST") {
      devicesState = [{ ...devicesState[0], revoked_at: "2026-12-10T14:12:00Z", online: false, byok_sync_consented: false }];
      return Response.json(devicesState[0]);
    }
    if (raw.includes("/devices/tasks")) {
      return Response.json({ items: [{ id: "dt_99", kind: "project.scan", status: "queued", device_id: 4, params: { repo: "rag-demo" } }] });
    }
    if (raw.includes("/devices")) {
      return Response.json({ items: devicesState, total_count: 1, online_count: 1, queued_tasks_count: 1 });
    }
    return Response.json({});
  };

  const router = createMemoryRouter(
    [{ path: "/settings", element: h(InterviewSettings) }],
    { initialEntries: ["/settings?tab=devices"] },
  );
  const sessionVal = {
    canSignOut: true,
    signOut: () => {},
    account: { id: 1, display_name: "Test", is_owner: false, account_tier: "standard" },
    isOwner: false,
    accountTier: "standard",
    isDeveloper: false,
    authMethod: "password",
    identities: [],
    activeWorkspace: "personal",
    sessionNamespaceKey: "acct:1:personal",
    switchWorkspace: () => {},
    refreshSession: async () => {},
  };

  let view;
  try {
    await act(async () => {
      view = create(
        h(
          WorkspaceSessionContext.Provider,
          { value: sessionVal },
          h(AppStateProvider, null, h(InterviewAppearance, null, h(RouterProvider, { router }))),
        ),
      );
      await flushMicrotasks();
    });

    assert.ok(view.root.findByProps({ "data-testid": "devices-panel" }));
    const pairBtn = view.root.findByProps({ "data-testid": "devices-generate-pair-btn" });
    await act(async () => {
      pairBtn.props.onClick();
      await flushMicrotasks();
    });
    assert.match(textContent(view.toJSON()), /482910/);

    // Inline two-step revoke (zero window.confirm)
    const revBtn = view.root.findByProps({ "data-testid": "device-revoke-btn-4" });
    await act(async () => {
      revBtn.props.onClick();
      await flushMicrotasks();
    });
    const confirmRevBtn = view.root.findByProps({ "data-testid": "device-revoke-confirm-4" });
    await act(async () => {
      confirmRevBtn.props.onClick();
      await flushMicrotasks();
    });
    assert.ok(calls.some((c) => c.raw.includes("/devices/4/revoke") && c.method === "POST"));
    assert.ok(await devicesApi.list());
  } finally {
    if (view) await act(async () => view.unmount());
    router.dispose();
  }
});

test("Static hygiene: zero inline style={{}}, zero window.confirm, and CSS breakpoint rules intact", async () => {
  const [barTsx, panelTsx, css] = await Promise.all([
    readFile(new URL("../src/interview/layout/DeviceStatusBar.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/interview/settings/DevicesPanel.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/interview/interview.css", import.meta.url), "utf8"),
  ]);
  for (const [name, src] of [["DeviceStatusBar.tsx", barTsx], ["DevicesPanel.tsx", panelTsx]]) {
    assert.equal(/\bstyle=\{\{/.test(src), false, `${name} must not use inline style={{}}`);
    assert.equal(/window\.(confirm|prompt)\b/.test(src), false, `${name} must not call window.confirm/prompt`);
    assert.equal(/from\s+["']\.\.?\/kit["']/.test(src), false, `${name} must not barrel-import kit`);
  }
  const maxWidths = [...css.matchAll(/@media\s*\([^)]*max-width\s*:\s*(\d+px)/g)].map((m) => m[1]);
  assert.deepEqual(new Set(maxWidths), new Set(["1120px", "768px"]));
});
