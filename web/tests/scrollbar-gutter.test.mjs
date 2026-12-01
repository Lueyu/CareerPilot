import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { createElement as h, useRef } from "react";
import { act, create } from "react-test-renderer";
import { applyScrollbarGutter } from "../src/lib/scrollbarGutter.ts";
import { useScrollbarGutter } from "../src/lib/useScrollbarGutter.ts";

function fakeShell() {
  const values = new Map();
  let setCount = 0;
  return {
    values,
    get setCount() {
      return setCount;
    },
    style: {
      getPropertyValue: (key) => values.get(key) ?? "",
      setProperty: (key, value) => {
        setCount += 1;
        values.set(key, value);
      },
      removeProperty: (key) => values.delete(key),
    },
  };
}

test("applyScrollbarGutter measures a space-taking scrollbar and skips redundant writes", () => {
  const shell = fakeShell();
  const area = { offsetWidth: 960, clientWidth: 945 };
  assert.equal(applyScrollbarGutter(shell, area), 15);
  assert.equal(shell.values.get("--cp-scrollbar-gutter"), "15px");
  assert.equal(shell.setCount, 1);

  assert.equal(applyScrollbarGutter(shell, area), 15);
  assert.equal(shell.setCount, 1);

  assert.equal(applyScrollbarGutter(shell, { offsetWidth: 960, clientWidth: 943 }), 17);
  assert.equal(shell.values.get("--cp-scrollbar-gutter"), "17px");
  assert.equal(shell.setCount, 2);
});

test("applyScrollbarGutter publishes 0px for overlay scrollbars and clamps negative rounding", () => {
  const shell = fakeShell();
  assert.equal(applyScrollbarGutter(shell, { offsetWidth: 820, clientWidth: 820 }), 0);
  assert.equal(shell.values.get("--cp-scrollbar-gutter"), "0px");
  assert.equal(applyScrollbarGutter(shell, { offsetWidth: 819, clientWidth: 820 }), 0);
  assert.equal(shell.values.get("--cp-scrollbar-gutter"), "0px");
});

test("applyScrollbarGutter is a no-op when either ref is missing", () => {
  const shell = fakeShell();
  assert.equal(applyScrollbarGutter(null, { offsetWidth: 960, clientWidth: 945 }), 0);
  assert.equal(applyScrollbarGutter(shell, null), 0);
  assert.equal(shell.values.size, 0);
});

test("useScrollbarGutter observes scroll area + content child, updates on resize, and cleans up", (t) => {
  const prev = {
    ResizeObserver: globalThis.ResizeObserver,
    window: globalThis.window,
    requestAnimationFrame: globalThis.requestAnimationFrame,
    cancelAnimationFrame: globalThis.cancelAnimationFrame,
  };

  let observerCallback = null;
  const observed = [];
  let disconnected = false;
  globalThis.ResizeObserver = class {
    constructor(cb) {
      observerCallback = cb;
    }
    observe(target) {
      observed.push(target);
    }
    disconnect() {
      disconnected = true;
    }
  };

  const listeners = new Map();
  globalThis.window = {
    addEventListener(type, fn) {
      listeners.set(type, fn);
    },
    removeEventListener(type, fn) {
      if (listeners.get(type) === fn) listeners.delete(type);
    },
  };

  const pendingFrames = [];
  globalThis.requestAnimationFrame = (cb) => {
    pendingFrames.push(cb);
    return pendingFrames.length;
  };
  globalThis.cancelAnimationFrame = () => {};

  const shellNode = fakeShell();
  const contentNode = { id: "content" };
  const areaNode = { offsetWidth: 960, clientWidth: 960, firstElementChild: contentNode };

  function Harness() {
    const shell = useRef(null);
    const area = useRef(null);
    useScrollbarGutter(shell, area);
    return h(
      "div",
      { ref: shell, "data-role": "shell" },
      h("div", { ref: area, "data-role": "area" }),
    );
  }

  let view;
  t.after(() => {
    if (view) act(() => view.unmount());
    Object.assign(globalThis, prev);
  });

  act(() => {
    view = create(h(Harness), {
      createNodeMock: (el) => {
        if (el.props["data-role"] === "shell") return shellNode;
        if (el.props["data-role"] === "area") return areaNode;
        return null;
      },
    });
  });

  assert.equal(shellNode.values.get("--cp-scrollbar-gutter"), "0px");
  assert.deepEqual(observed, [areaNode, contentNode]);
  assert.equal(listeners.has("resize"), true);

  // Simulate content growing past the fold and creating a 15px classic scrollbar.
  areaNode.clientWidth = 945;
  observerCallback();
  assert.equal(pendingFrames.length, 1);
  pendingFrames.shift()();
  assert.equal(shellNode.values.get("--cp-scrollbar-gutter"), "15px");

  // Simulate window zoom changing scrollbar width to 12px.
  areaNode.clientWidth = 948;
  listeners.get("resize")();
  pendingFrames.shift()();
  assert.equal(shellNode.values.get("--cp-scrollbar-gutter"), "12px");

  act(() => view.unmount());
  view = null;
  assert.equal(disconnected, true);
  assert.equal(listeners.has("resize"), false);
  assert.equal(shellNode.values.has("--cp-scrollbar-gutter"), false);
});

test("chat.css aligns .ia-chat-content and .ia-chat-composer via --cp-scrollbar-gutter on .ia-chat-main", async () => {
  const css = await readFile(new URL("../src/interview/chat/chat.css", import.meta.url), "utf8");
  assert.match(
    css,
    /\.ia-chat-main\s*\{[^}]*--cp-scrollbar-gutter:\s*0px;[^}]*grid-template-columns:\s*minmax\(0,\s*1fr\);[^}]*padding-inline-end:\s*var\(--cp-scrollbar-gutter\);/s,
  );
  assert.match(
    css,
    /\.ia-chat-scroll\s*\{[^}]*margin-inline-end:\s*calc\(-1\s*\*\s*var\(--cp-scrollbar-gutter\)\);/s,
  );
});
