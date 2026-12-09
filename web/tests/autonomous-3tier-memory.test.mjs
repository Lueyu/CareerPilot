import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { beginLocalSession } from "../src/api/localTransport.ts";
import { MemoryWritePill } from "../src/interview/chat/MemoryWritePill.tsx";

function createMemoryStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
    clear: () => map.clear(),
  };
}

function textContent(node) {
  if (node == null) return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textContent).join("");
  if (node.children) return node.children.map(textContent).join("");
  return "";
}

test("MemoryWritePill renders autonomous writes, expands details, and calls POST /memory/:id/rollback on undo", async () => {
  const origFetch = globalThis.fetch;
  const origWindow = globalThis.window;
  const origSession = globalThis.sessionStorage;
  const origLocal = globalThis.localStorage;
  const dispatched = [];
  const calls = [];

  globalThis.sessionStorage = createMemoryStorage();
  globalThis.localStorage = createMemoryStorage({ "interviewbuddy.locale": "zh-CN" });
  globalThis.window = {
    location: { origin: "http://127.0.0.1:5173", pathname: "/chat/13", search: "" },
    dispatchEvent: (ev) => {
      dispatched.push(ev?.type || "event");
      return true;
    },
    addEventListener: () => {},
    removeEventListener: () => {},
  };
  beginLocalSession("personal", "tok-test");

  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method || "GET" });
    return new Response(JSON.stringify({ id: 701, status: "DISMISSED", restored_id: 500 }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  };

  try {
    let mutated = 0;
    let opened = 0;
    const events = [
      {
        memory_id: 701,
        action: "updated",
        mtype: "Identity",
        tier: "core",
        slot_key: "user_identity",
        content: "用户名为王猎宇，是 InterviewBuddy 系统的开发者",
        superseded_id: 500,
        superseded_preview: "旧身份描述",
      },
      {
        memory_id: 702,
        action: "created",
        mtype: "WorkingFocus",
        tier: "short_term",
        content: "近两周重点打磨自主记忆库",
      },
    ];

    let view;
    act(() => {
      view = create(
        h(MemoryWritePill, {
          events,
          onOpenMemory: () => {
            opened += 1;
          },
          onMutated: () => {
            mutated += 1;
          },
        }),
      );
    });

    const pillEl = view.root.findByProps({ "data-memory-pill": "conflict" });
    assert.ok(pillEl);
    assert.match(textContent(view.toJSON()), /已自主更新 2 条记忆/);

    // Expand pill details
    const toggleBtn = view.root.findByProps({ className: "cp-mem-pill-toggle" });
    act(() => {
      toggleBtn.props.onClick();
    });
    const listItems = view.root.findAllByType("li");
    assert.equal(listItems.length, 2);
    assert.match(textContent(view.toJSON()), /王猎宇/);

    // Click open memory drawer button
    const openBtn = view.root.findByProps({ className: "cp-mem-pill-link" });
    act(() => {
      openBtn.props.onClick();
    });
    assert.equal(opened, 1);

    // Click rollback on first item
    const itemRollbackBtns = listItems[0].findAllByType("button");
    await act(async () => {
      await itemRollbackBtns[0].props.onClick();
    });
    assert.ok(calls.some((c) => c.method === "POST" && c.url.includes("/memory/701/rollback")));
    assert.equal(mutated, 1);
    assert.ok(dispatched.includes("interview-context-changed"));
  } finally {
    globalThis.fetch = origFetch;
    globalThis.window = origWindow;
    globalThis.sessionStorage = origSession;
    globalThis.localStorage = origLocal;
  }
});
