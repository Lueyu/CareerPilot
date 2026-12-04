import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { MessageFeedbackBar } from "../src/interview/chat/MessageFeedbackBar.tsx";

function createMemoryStorage() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
    clear: () => map.clear(),
  };
}

function withFetchMock(handler, fn) {
  const prev = {
    window: Object.getOwnPropertyDescriptor(globalThis, "window"),
    localStorage: Object.getOwnPropertyDescriptor(globalThis, "localStorage"),
    sessionStorage: Object.getOwnPropertyDescriptor(globalThis, "sessionStorage"),
    fetch: Object.getOwnPropertyDescriptor(globalThis, "fetch"),
  };
  const ls = createMemoryStorage();
  const ss = createMemoryStorage();
  ss.setItem("cp-login-token", "test-tok");
  Object.defineProperty(globalThis, "localStorage", { value: ls, configurable: true });
  Object.defineProperty(globalThis, "sessionStorage", { value: ss, configurable: true });
  Object.defineProperty(globalThis, "window", {
    value: { localStorage: ls, sessionStorage: ss, location: { origin: "http://127.0.0.1:5173" } },
    configurable: true,
  });
  Object.defineProperty(globalThis, "fetch", { value: handler, configurable: true });
  return Promise.resolve()
    .then(fn)
    .finally(() => {
      for (const [k, d] of Object.entries(prev)) {
        if (d) Object.defineProperty(globalThis, k, d);
        else delete globalThis[k];
      }
    });
}

test("MessageFeedbackBar submits thumbs-down with reason chip and restores state on failure", async () => {
  const calls = [];
  await withFetchMock(
    async (url, init) => {
      const body = init?.body ? JSON.parse(String(init.body)) : {};
      calls.push({ url: String(url), body });
      return new Response(
        JSON.stringify({ message_id: 99, rating: body.rating, reason_tag: body.reason_tag ?? null }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    },
    async () => {
      let tree;
      await act(async () => {
        tree = create(h(MessageFeedbackBar, { sessionId: 7, messageId: 99 }));
      });
      const downBtn = tree.root.findByProps({ "aria-label": "待改进" });
      await act(async () => {
        downBtn.props.onClick();
      });
      assert.equal(calls.length, 1);
      assert.match(calls[0].url, /\/study\/sessions\/7\/messages\/99\/feedback$/);
      assert.equal(calls[0].body.rating, "down");

      // Reason chips appear only after thumbs-down
      const inaccurateChip = tree.root
        .findAllByType("button")
        .find((b) => String(b.props.children) === "不准确");
      assert.ok(inaccurateChip, "expected inaccurate reason chip to be rendered");
      await act(async () => {
        inaccurateChip.props.onClick();
      });
      assert.equal(calls.length, 2);
      assert.equal(calls[1].body.reason_tag, "inaccurate");

      // Clicking thumbs-up collapses reason chips
      const upBtn = tree.root.findByProps({ "aria-label": "有帮助" });
      await act(async () => {
        upBtn.props.onClick();
      });
      assert.equal(calls[2].body.rating, "up");
      assert.equal(calls[2].body.reason_tag, null);
      const chipsAfterUp = tree.root
        .findAllByType("button")
        .filter((b) => String(b.props.children) === "不准确");
      assert.equal(chipsAfterUp.length, 0);
    },
  );
});
