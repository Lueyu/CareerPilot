import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

import { detectProviderHint, extractPageWithAdapter } from "../src/adapters/index";
import { clearPairingState, completeExtensionPairing, loadPairingState } from "../src/pairing";
import { captureActiveTab, handleExternalMessage, isAllowedExternalOrigin } from "../src/capture";
import { registerExtensionListeners } from "../src/background";

const EXT_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");

function createMockChrome({
  initialStorage = {},
  permissionGranted = true,
  scriptResult = null,
  scriptError = null,
  tabStatusSequence = ["loading", "complete"],
} = {}) {
  const storageData = { ...initialStorage };
  const calls = {
    permissionRequests: [],
    tabsCreated: [],
    tabsRemoved: [],
    executedScripts: [],
  };
  let nextTabId = 400;
  const externalListeners = [];
  const internalListeners = [];

  const chromeMock = {
    runtime: {
      id: "ib-ext-test-id",
      lastError: null,
      onMessageExternal: {
        addListener(fn) {
          externalListeners.push(fn);
        },
      },
      onMessage: {
        addListener(fn) {
          internalListeners.push(fn);
        },
      },
    },
    storage: {
      local: {
        async get(keys) {
          if (Array.isArray(keys)) {
            const out = {};
            for (const k of keys) {
              if (k in storageData) out[k] = storageData[k];
            }
            return out;
          }
          if (typeof keys === "string") {
            return keys in storageData ? { [keys]: storageData[keys] } : {};
          }
          return { ...storageData };
        },
        async set(obj) {
          Object.assign(storageData, obj);
        },
        async remove(keys) {
          for (const k of Array.isArray(keys) ? keys : [keys]) {
            delete storageData[k];
          }
        },
      },
    },
    permissions: {
      async request(req) {
        calls.permissionRequests.push(req);
        return permissionGranted;
      },
    },
    tabs: {
      async create(opts) {
        const id = ++nextTabId;
        const tab = { id, url: opts.url, active: Boolean(opts.active), status: tabStatusSequence[0] || "complete" };
        calls.tabsCreated.push(tab);
        return tab;
      },
      async get(tabId) {
        const found = calls.tabsCreated.find((t) => t.id === tabId);
        return { id: tabId, url: found?.url || "", status: "complete" };
      },
      async remove(tabId) {
        calls.tabsRemoved.push(tabId);
      },
      async query() {
        return [{ id: 99, url: "https://www.linkedin.com/in/alice/", active: true, title: "Alice | LinkedIn" }];
      },
    },
    scripting: {
      async executeScript(injection) {
        calls.executedScripts.push(injection);
        if (scriptError) throw scriptError;
        return [{ result: scriptResult }];
      },
    },
  };

  return { chromeMock, storageData, calls, externalListeners, internalListeners };
}

test("manifest.json follows MV3 least-privilege contract", () => {
  const manifest = JSON.parse(readFileSync(resolve(EXT_ROOT, "manifest.json"), "utf8"));
  assert.equal(manifest.manifest_version, 3);
  assert.ok(Array.isArray(manifest.permissions));
  for (const perm of ["activeTab", "tabs", "storage"]) {
    assert.ok(manifest.permissions.includes(perm), `missing permission: ${perm}`);
  }
  assert.equal(manifest.host_permissions, undefined);
  assert.deepEqual(manifest.optional_host_permissions, ["https://*/*", "http://*/*"]);
  assert.ok(manifest.externally_connectable?.matches?.includes("http://localhost/*"));
  assert.ok(manifest.externally_connectable?.matches?.some((m) => m.includes("interview-buddy.com")));
  assert.equal(manifest.action?.default_popup, "src/popup.html");
  assert.equal(manifest.background?.service_worker, "dist/background.js");
});

test("rejects external messages missing capture_id or from non-allowlisted origins", async () => {
  const { chromeMock, calls } = createMockChrome({
    initialStorage: {
      ib_capture_token: "ib_dev_testtoken123",
      ib_api_origin: "http://localhost:8000",
    },
  });
  let fetchCalled = false;
  const fetchFn = async () => {
    fetchCalled = true;
    return { ok: true, status: 200, async json() { return {}; } };
  };

  // 1. Missing capture_id
  const missingId = await handleExternalMessage(
    { type: "IB_CAPTURE_URL", url: "https://www.zhipin.com/web/geek/resume" },
    { origin: "http://localhost:5173" },
    { chromeApi: chromeMock, fetchFn },
  );
  assert.equal(missingId.ok, false);
  assert.equal(missingId.error_code, "MISSING_CAPTURE_ID");

  // 2. Empty whitespace capture_id
  const blankId = await handleExternalMessage(
    { type: "IB_CAPTURE_URL", url: "https://www.zhipin.com/web/geek/resume", capture_id: "   " },
    { origin: "http://localhost:5173" },
    { chromeApi: chromeMock, fetchFn },
  );
  assert.equal(blankId.ok, false);
  assert.equal(blankId.error_code, "MISSING_CAPTURE_ID");

  // 3. Non-allowlisted origin
  assert.equal(isAllowedExternalOrigin("https://evil.example.com"), false);
  assert.equal(isAllowedExternalOrigin("http://localhost:5173"), true);
  assert.equal(isAllowedExternalOrigin("https://app.interview-buddy.com"), true);

  const badOrigin = await handleExternalMessage(
    { type: "IB_CAPTURE_URL", url: "https://www.zhipin.com/web/geek/resume", capture_id: "cap_1" },
    { origin: "https://evil.example.com" },
    { chromeApi: chromeMock, fetchFn },
  );
  assert.equal(badOrigin.ok, false);
  assert.equal(badOrigin.error_code, "ORIGIN_NOT_ALLOWED");

  // 4. Unsafe URL scheme rejected before touching tabs
  const badUrl = await handleExternalMessage(
    { type: "IB_CAPTURE_URL", url: "file:///etc/passwd", capture_id: "cap_2" },
    { origin: "http://localhost:5173" },
    { chromeApi: chromeMock, fetchFn },
  );
  assert.equal(badUrl.ok, false);
  assert.equal(badUrl.error_code, "UNSAFE_URL");

  assert.equal(calls.permissionRequests.length, 0);
  assert.equal(calls.tabsCreated.length, 0);
  assert.equal(fetchCalled, false);
});

test("pairing flow exchanges 6-digit code with client_type='extension' and stores capture:write token", async () => {
  const { chromeMock } = createMockChrome();
  const requests = [];
  const fetchFn = async (url, init) => {
    requests.push({ url, init: { ...init, body: JSON.parse(init.body) } });
    return {
      ok: true,
      status: 200,
      async json() {
        return {
          device_id: 77,
          workspace_id: 12,
          name: "Chrome MV3",
          device_token: "ib_dev_ext_secret_999",
          scopes: ["capture:write"],
          byok_sync_consented: false,
        };
      },
    };
  };

  const paired = await completeExtensionPairing({
    code: "123 456",
    apiOrigin: "http://localhost:8000/",
    deviceName: "Chrome MV3",
    storage: chromeMock.storage.local,
    fetchFn,
  });

  assert.equal(requests.length, 1);
  assert.equal(requests[0].url, "http://localhost:8000/api/v1/devices/pair/complete");
  assert.equal(requests[0].init.body.client_type, "extension");
  assert.equal(requests[0].init.body.code, "123456");
  assert.equal(paired.deviceId, 77);
  assert.deepEqual(paired.scopes, ["capture:write"]);

  const loaded = await loadPairingState(chromeMock.storage.local);
  assert.equal(loaded.paired, true);
  assert.equal(loaded.captureToken, "ib_dev_ext_secret_999");
  assert.equal(loaded.apiOrigin, "http://localhost:8000");

  await clearPairingState(chromeMock.storage.local);
  const afterClear = await loadPairingState(chromeMock.storage.local);
  assert.equal(afterClear.paired, false);
});

test("site adapters extract structured sections and provider hints across LinkedIn, Zhipin, Liepin, Maimai", () => {
  assert.equal(detectProviderHint("https://www.linkedin.com/in/alice/"), "linkedin");
  assert.equal(detectProviderHint("https://www.zhipin.com/job_detail/123.html"), "zhipin");
  assert.equal(detectProviderHint("https://www.liepin.com/resume/abc"), "liepin");
  assert.equal(detectProviderHint("https://maimai.cn/contact/share/card?u=1"), "maimai");
  assert.equal(detectProviderHint("https://example.org/about"), "generic");

  const fakeDoc = {
    title: "Alice · Senior AI Engineer | LinkedIn",
    body: {
      innerText: "Alice\nSenior AI Engineer at Acme\nBuilt multi-agent harness and evaluation suite.",
    },
    querySelectorAll(selector) {
      if (selector.includes("experience")) {
        return [
          {
            innerText: "Experience\nAcme AI · Senior AI Engineer · 2023 - 2026\nBuilt ReAct tool router",
            querySelector: () => ({ innerText: "Experience" }),
          },
        ];
      }
      return [];
    },
  };

  const extracted = extractPageWithAdapter(fakeDoc, "https://www.linkedin.com/in/alice/");
  assert.equal(extracted.provider_hint, "linkedin");
  assert.equal(extracted.title, "Alice · Senior AI Engineer | LinkedIn");
  assert.match(extracted.text, /Built multi-agent harness/);
  assert.equal(extracted.sections.length, 1);
  assert.equal(extracted.sections[0].heading, "Experience");
});

test("capture flow requests host permission, uploads payload, and always closes background tab even on failure", async () => {
  const extractedPayload = {
    url: "https://www.zhipin.com/web/geek/resume",
    title: "张三的Boss简历",
    text: "字节跳动 · 高级后端工程师\n负责高并发网关优化",
    sections: [{ heading: "工作经历", content: "字节跳动 · 高级后端工程师", kind: "experience" }],
    provider_hint: "zhipin",
  };

  const { chromeMock, calls } = createMockChrome({
    initialStorage: {
      ib_capture_token: "ib_dev_ext_live_abc",
      ib_api_origin: "http://localhost:8000",
    },
    permissionGranted: true,
    scriptResult: extractedPayload,
  });

  const posted = [];
  const okFetch = async (url, init) => {
    posted.push({ url, headers: init.headers, body: JSON.parse(init.body) });
    return {
      ok: true,
      status: 200,
      async json() {
        return {
          ok: true,
          status: "preview_ready",
          capture_id: "cap_zhipin_01",
          preview: { target_kind: "profile_experience", title: "张三的Boss简历", highlights: ["负责高并发网关优化"] },
        };
      },
    };
  };

  const res = await handleExternalMessage(
    { type: "IB_CAPTURE_URL", url: "https://www.zhipin.com/web/geek/resume", capture_id: "cap_zhipin_01" },
    { origin: "http://localhost:5173" },
    { chromeApi: chromeMock, fetchFn: okFetch },
  );
  assert.equal(res.ok, true);
  assert.equal(res.capture_id, "cap_zhipin_01");
  assert.deepEqual(calls.permissionRequests[0], { origins: ["https://www.zhipin.com/*"] });
  assert.equal(calls.tabsCreated.length, 1);
  assert.equal(calls.tabsCreated[0].active, false);
  assert.deepEqual(calls.tabsRemoved, [calls.tabsCreated[0].id]);
  assert.equal(posted[0].url, "http://localhost:8000/api/v1/captures");
  assert.equal(posted[0].headers.Authorization, "Bearer ib_dev_ext_live_abc");
  assert.equal(posted[0].body.capture_id, "cap_zhipin_01");
  assert.equal(posted[0].body.provider_hint, "zhipin");

  // Failure path MUST still close the temporary background tab!
  const failChrome = createMockChrome({
    initialStorage: {
      ib_capture_token: "ib_dev_ext_live_abc",
      ib_api_origin: "http://localhost:8000",
    },
    permissionGranted: true,
    scriptError: new Error("Script injection failed"),
  });
  const failRes = await handleExternalMessage(
    { type: "IB_CAPTURE_URL", url: "https://www.liepin.com/resume/123", capture_id: "cap_fail_01" },
    { origin: "http://localhost:5173" },
    { chromeApi: failChrome.chromeMock, fetchFn: okFetch },
  );
  assert.equal(failRes.ok, false);
  assert.equal(failChrome.calls.tabsCreated.length, 1);
  assert.deepEqual(failChrome.calls.tabsRemoved, [failChrome.calls.tabsCreated[0].id]);

  // Permission denial aborts before opening tab
  const deniedChrome = createMockChrome({
    initialStorage: {
      ib_capture_token: "ib_dev_ext_live_abc",
      ib_api_origin: "http://localhost:8000",
    },
    permissionGranted: false,
  });
  const deniedRes = await handleExternalMessage(
    { type: "IB_CAPTURE_URL", url: "https://maimai.cn/contact/share/card?u=1", capture_id: "cap_deny_01" },
    { origin: "http://localhost:5173" },
    { chromeApi: deniedChrome.chromeMock, fetchFn: okFetch },
  );
  assert.equal(deniedRes.ok, false);
  assert.equal(deniedRes.error_code, "HOST_PERMISSION_DENIED");
  assert.equal(deniedChrome.calls.tabsCreated.length, 0);

  // Explicit popup click captures active tab without closing user's active tab
  const popupRes = await captureActiveTab({
    chromeApi: chromeMock,
    fetchFn: okFetch,
  });
  assert.equal(popupRes.ok, true);
  assert.equal(calls.tabsRemoved.length, 1); // Active tab 99 was NOT closed

  // Background listener registration wires external listener
  const bg = registerExtensionListeners(chromeMock, okFetch);
  assert.equal(typeof bg.onExternal, "function");
  assert.equal(chromeMock.runtime.onMessageExternal ? true : false, true);

  // Built MV3 ESM bundles referenced by manifest.json & popup.html exist cleanly
  const manifest = JSON.parse(readFileSync(resolve(EXT_ROOT, "manifest.json"), "utf8"));
  const popupHtml = readFileSync(resolve(EXT_ROOT, manifest.action.default_popup), "utf8");
  const swBundle = readFileSync(resolve(EXT_ROOT, manifest.background.service_worker), "utf8");
  const popupMatch = popupHtml.match(/<script\s+type="module"\s+src="([^"]+)"/);
  assert.ok(popupMatch, "popup.html must declare module script");
  const popupBundle = readFileSync(resolve(EXT_ROOT, "src", popupMatch[1]), "utf8");
  assert.ok(swBundle.length > 200 && popupBundle.length > 200);
  assert.equal(/(?:from|import)\s+["']\.\/[^"']*(?<!\.js|\.mjs|\.json)["']/.test(swBundle), false);
});
