import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import WorkspaceLogin, { useWorkspaceSession } from "../src/components/WorkspaceLogin.tsx";
import StudyMarkdown from "../src/components/StudyMarkdown.tsx";

const APP_PATH = new URL("../src/App.tsx", import.meta.url);
const STUDY_MARKDOWN_PATH = new URL("../src/components/StudyMarkdown.tsx", import.meta.url);
const STUDY_RICH_CSS_PATH = new URL("../src/components/studyRich.css", import.meta.url);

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

function withBrowserSessionEnv({ authenticated = true } = {}, fn) {
  const prevWindow = Object.getOwnPropertyDescriptor(globalThis, "window");
  const prevLocalStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  const prevSessionStorage = Object.getOwnPropertyDescriptor(globalThis, "sessionStorage");
  const prevSecure = Object.getOwnPropertyDescriptor(globalThis, "isSecureContext");

  const dispatchedEvents = [];
  const localStorage = createMemoryStorage(
    authenticated
      ? {
          "careerpilot-podcast-device-account": "acct-hash-1",
          "careerpilot-podcast-device-session": "epoch-1",
        }
      : {},
  );
  const sessionStorage = createMemoryStorage(
    authenticated
      ? {
          "cp-login-workspace": "personal",
          "cp-login-token": "secret-token-1",
          "careerpilot-podcast-device-account": "acct-hash-1",
        }
      : {},
  );

  const mockWindow = {
    localStorage,
    sessionStorage,
    navigator: { language: "zh-CN", languages: ["zh-CN"] },
    dispatchEvent(event) {
      dispatchedEvents.push(event?.type ?? String(event));
      return true;
    },
    addEventListener() {},
    removeEventListener() {},
  };

  Object.defineProperty(globalThis, "window", { value: mockWindow, configurable: true, writable: true });
  Object.defineProperty(globalThis, "localStorage", { value: localStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "sessionStorage", { value: sessionStorage, configurable: true, writable: true });
  Object.defineProperty(globalThis, "isSecureContext", { value: true, configurable: true, writable: true });

  try {
    return fn({ localStorage, sessionStorage, dispatchedEvents });
  } finally {
    const restore = (key, desc) => {
      if (desc) Object.defineProperty(globalThis, key, desc);
      else delete globalThis[key];
    };
    restore("window", prevWindow);
    restore("localStorage", prevLocalStorage);
    restore("sessionStorage", prevSessionStorage);
    restore("isSecureContext", prevSecure);
  }
}

function renderElement(element) {
  let view;
  act(() => {
    view = create(element);
  });
  return view;
}

function stripCssComments(css) {
  return css.replace(/\r\n/g, "\n").replace(/\/\*[\s\S]*?\*\//g, "");
}

function parseCssRules(css) {
  const rules = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let match;
  while ((match = re.exec(css)) !== null) {
    const selectors = match[1]
      .split(",")
      .map((s) => s.replace(/\s+/g, " ").trim())
      .filter(Boolean);
    const declarations = new Map();
    for (const part of match[2].split(";")) {
      const idx = part.indexOf(":");
      if (idx === -1) continue;
      const prop = part.slice(0, idx).trim().toLowerCase();
      const val = part.slice(idx + 1).replace(/\s+/g, " ").trim();
      if (prop && val) declarations.set(prop, val);
    }
    rules.push({ selectors, declarations });
  }
  return rules;
}

function findRuleDeclaration(rules, selector, prop) {
  let found;
  for (const rule of rules) {
    if (rule.selectors.includes(selector) && rule.declarations.has(prop)) {
      found = rule.declarations.get(prop);
    }
  }
  return found;
}

function parseHexRgb(hex) {
  const clean = hex.replace("#", "");
  assert.equal(clean.length, 6, `Expected 6-digit hex color, got "${hex}"`);
  return [
    parseInt(clean.slice(0, 2), 16),
    parseInt(clean.slice(2, 4), 16),
    parseInt(clean.slice(4, 6), 16),
  ];
}

function resolveColorOver(colorStr, backdropHex) {
  const hexMatch = colorStr.trim().match(/^#([0-9a-f]{6})$/i);
  if (hexMatch) return parseHexRgb(colorStr.trim());
  const rgbaMatch = colorStr
    .trim()
    .match(/^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)$/i);
  assert.ok(rgbaMatch, `Unsupported color format "${colorStr}"`);
  const fg = [Number(rgbaMatch[1]), Number(rgbaMatch[2]), Number(rgbaMatch[3])];
  const alpha = rgbaMatch[4] !== undefined ? Number(rgbaMatch[4]) : 1;
  const bg = parseHexRgb(backdropHex);
  return fg.map((channel, i) => channel * alpha + bg[i] * (1 - alpha));
}

function relativeLuminance([r8, g8, b8]) {
  const [r, g, b] = [r8, g8, b8].map((v) => {
    const s = v / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(fgStr, bgStr, backdropHex = "#000000") {
  const l1 = relativeLuminance(resolveColorOver(fgStr, backdropHex));
  const l2 = relativeLuminance(resolveColorOver(bgStr, backdropHex));
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

function extractCssFallbackColor(value) {
  const varMatch = value.match(/^var\(\s*--[a-zA-Z0-9-]+\s*,\s*(.+)\)$/);
  return varMatch ? varMatch[1].trim() : value.trim();
}

test("useWorkspaceSession returns safe no-op default outside WorkspaceLogin", () => {
  let observed;
  function Probe() {
    observed = useWorkspaceSession();
    return h("div", null, "outside");
  }

  const view = renderElement(h(Probe));
  try {
    assert.equal(observed.canSignOut, false);
    assert.equal(typeof observed.signOut, "function");
    assert.doesNotThrow(() => observed.signOut());
  } finally {
    act(() => view.unmount());
  }
});

test("WorkspaceLogin with hideTopSignOut omits top sign-out button, exposes session context, and signs out cleanly", () => {
  withBrowserSessionEnv({ authenticated: true }, ({ localStorage, sessionStorage, dispatchedEvents }) => {
    let session;
    function WorkspaceRoot() {
      session = useWorkspaceSession();
      return h("main", { "data-testid": "workspace-root" }, "ready");
    }

    const view = renderElement(h(WorkspaceLogin, { hideTopSignOut: true }, h(WorkspaceRoot)));
    try {
      assert.equal(
        view.root.findAllByType("button").length,
        0,
        "hideTopSignOut must render zero top-level sign-out buttons outside children",
      );
      const tree = view.toJSON();
      assert.equal(Array.isArray(tree), false, "Children should render without a sibling button pushing 100dvh");
      assert.equal(tree?.type, "main");
      assert.equal(session?.canSignOut, true);
      assert.equal(typeof session?.signOut, "function");

      act(() => {
        session.signOut();
      });

      assert.equal(sessionStorage.getItem("cp-login-token"), null);
      assert.equal(sessionStorage.getItem("cp-login-workspace"), null);
      assert.equal(localStorage.getItem("careerpilot-podcast-device-account"), null);
      assert.ok(
        dispatchedEvents.includes("careerpilot-podcast-session-change"),
        "signOut must invalidate podcast device session",
      );
      assert.equal(view.root.findAllByType("form").length, 1, "signOut must return to the login form");
      assert.equal(view.root.findAllByType("input").length, 2, "login form must preserve workspace and token inputs");
    } finally {
      act(() => view.unmount());
    }
  });
});

test("WorkspaceLogin without hideTopSignOut preserves backwards-compatible top sign-out button", () => {
  withBrowserSessionEnv({ authenticated: true }, ({ sessionStorage }) => {
    let session;
    function Child() {
      session = useWorkspaceSession();
      return h("main", null, "legacy-child");
    }

    const view = renderElement(h(WorkspaceLogin, null, h(Child)));
    try {
      const buttons = view.root.findAllByType("button");
      assert.equal(buttons.length, 1, "Default WorkspaceLogin must still render the legacy sign-out button");
      assert.equal(buttons[0].props.className, "btn btn-outline");
      assert.equal(session?.canSignOut, true);

      act(() => {
        buttons[0].props.onClick();
      });

      assert.equal(sessionStorage.getItem("cp-login-token"), null);
      assert.equal(view.root.findAllByType("form").length, 1);
    } finally {
      act(() => view.unmount());
    }
  });
});

test("App.tsx passes hideTopSignOut to WorkspaceLogin so InterviewWorkspace fills 100dvh", async () => {
  const appSource = await readFile(APP_PATH, "utf8");
  assert.match(
    appSource,
    /<WorkspaceLogin\s+hideTopSignOut(?:\s*=\s*\{true\})?\s*>/,
    "App.tsx must render <WorkspaceLogin hideTopSignOut>",
  );
});

test("StudyMarkdown.tsx imports ./studyRich.css and renders study-code fenced blocks", async () => {
  const source = await readFile(STUDY_MARKDOWN_PATH, "utf8");
  assert.match(
    source,
    /import\s+['"]\.\/studyRich\.css['"]\s*;/,
    "StudyMarkdown.tsx must import ./studyRich.css",
  );

  const view = renderElement(
    h(StudyMarkdown, {
      text: "```js\nconst answer = 42;\n```",
    }),
  );
  try {
    const codeDivs = view.root.findAllByProps({ className: "study-code" });
    assert.equal(codeDivs.length, 1);
    assert.equal(codeDivs[0].findAllByType("button").length, 1);
    assert.equal(codeDivs[0].findAllByType("pre").length, 1);
  } finally {
    act(() => view.unmount());
  }
});

test("studyRich.css defines Ceramic Light & Smoked Obsidian Dark code blocks, preserves non-code rules, and passes >= 4.5:1 WCAG contrast", async () => {
  const rawCss = await readFile(STUDY_RICH_CSS_PATH, "utf8");
  const css = stripCssComments(rawCss);
  const rules = parseCssRules(css);

  // Preserve existing non-code .study-prose / .study-artifact / .study-graphic-scroll rules
  for (const selector of [
    ".study-prose",
    ".study-prose blockquote",
    ".study-prose .study-table-scroll table",
    ".study-artifact",
    ".study-artifact dialog",
    ".study-graphic-scroll svg",
    ".study-edge-label",
    ".study-simulator input[type=\"range\"]",
    ".study-chart dd",
  ]) {
    assert.ok(
      rules.some((r) => r.selectors.includes(selector)),
      `Expected preserved non-code rule for "${selector}"`,
    );
  }

  // Ceramic Light code block container, copy button, and pre
  const lightBgRaw = findRuleDeclaration(rules, ".study-code", "background");
  const lightTextRaw = findRuleDeclaration(rules, ".study-code", "color");
  const lightBorder = findRuleDeclaration(rules, ".study-code", "border");
  const lightRadius = findRuleDeclaration(rules, ".study-code", "border-radius");
  assert.ok(lightBgRaw, ".study-code must define background");
  assert.ok(lightTextRaw, ".study-code must define color");
  assert.match(lightBgRaw, /var\(--cp-bg-code,\s*#F3F1EB\)/i);
  assert.match(lightTextRaw, /var\(--cp-text-code,\s*#27272A\)/i);
  assert.match(lightBorder ?? "", /var\(--cp-border-subtle,/);
  assert.match(lightRadius ?? "", /var\(--cp-radius-md,\s*12px\)/);

  const lightBtnBgRaw = findRuleDeclaration(rules, ".study-code > button", "background");
  const lightBtnColorRaw = findRuleDeclaration(rules, ".study-code > button", "color");
  assert.match(lightBtnBgRaw ?? "", /var\(--cp-bg-surface,/);
  assert.match(lightBtnColorRaw ?? "", /var\(--cp-text-secondary,\s*#52525B\)/i);

  const preFont = findRuleDeclaration(rules, ".study-code pre", "font-family");
  const preBg = findRuleDeclaration(rules, ".study-code pre", "background");
  const preOverflowX = findRuleDeclaration(rules, ".study-code pre", "overflow-x");
  assert.match(preFont ?? "", /var\(--cp-font-mono,/);
  assert.equal(preBg, "transparent");
  assert.equal(preOverflowX, "auto");

  // Smoked Obsidian Dark code block container & copy button under BOTH theme hooks
  for (const darkPrefix of [
    '.interview-app[data-interview-theme="dark"] .study-code',
    '[data-theme="dark"] .study-code',
  ]) {
    const darkBgRaw = findRuleDeclaration(rules, darkPrefix, "background");
    const darkTextRaw = findRuleDeclaration(rules, darkPrefix, "color");
    assert.match(darkBgRaw ?? "", /var\(--cp-bg-code,\s*#0D0D12\)/i, `${darkPrefix} background`);
    assert.match(darkTextRaw ?? "", /var\(--cp-text-code,\s*#E4E4EE\)/i, `${darkPrefix} color`);

    const darkBtnBg = findRuleDeclaration(rules, `${darkPrefix} > button`, "background");
    const darkBtnColor = findRuleDeclaration(rules, `${darkPrefix} > button`, "color");
    assert.ok(darkBtnBg, `${darkPrefix} > button must define dark background`);
    assert.ok(darkBtnColor, `${darkPrefix} > button must define dark color`);
    assert.ok(
      contrastRatio(darkBtnColor, darkBtnBg, "#0D0D12") >= 4.5,
      `${darkPrefix} > button contrast must be >= 4.5:1`,
    );
  }

  // Light base text & button contrast against #F3F1EB
  const lightBg = extractCssFallbackColor(lightBgRaw);
  const lightText = extractCssFallbackColor(lightTextRaw);
  const lightBtnBg = extractCssFallbackColor(lightBtnBgRaw);
  const lightBtnColor = extractCssFallbackColor(lightBtnColorRaw);
  assert.ok(contrastRatio(lightText, lightBg) >= 4.5, `Light base code text (${lightText}) on ${lightBg} must be >= 4.5:1`);
  assert.ok(
    contrastRatio(lightBtnColor, lightBtnBg, lightBg) >= 4.5,
    `Light copy button (${lightBtnColor} on ${lightBtnBg}) must be >= 4.5:1`,
  );

  // Dark base text contrast against #0D0D12
  const darkBg = "#0D0D12";
  const darkText = "#E4E4EE";
  assert.ok(contrastRatio(darkText, darkBg) >= 4.5, `Dark base code text (${darkText}) on ${darkBg} must be >= 4.5:1`);

  // Every syntax token selector must exist in Light + both Dark scopes and meet >= 4.5:1 contrast
  const syntaxTokens = [
    ".hljs-keyword",
    ".hljs-selector-tag",
    ".hljs-operator",
    ".hljs-string",
    ".hljs-attr",
    ".hljs-attribute",
    ".hljs-title",
    ".hljs-section",
    ".hljs-number",
    ".hljs-literal",
    ".hljs-built_in",
    ".hljs-type",
    ".hljs-class .hljs-title",
    ".hljs-comment",
    ".hljs-quote",
    ".hljs-deletion",
    ".hljs-addition",
  ];

  for (const token of syntaxTokens) {
    const lightColor = findRuleDeclaration(rules, `.study-code ${token}`, "color");
    assert.ok(lightColor, `Light syntax color missing for ".study-code ${token}"`);
    const lightRatio = contrastRatio(lightColor, lightBg);
    assert.ok(
      lightRatio >= 4.5,
      `Light token ${token} (${lightColor}) on ${lightBg} contrast is ${lightRatio.toFixed(2)}:1, expected >= 4.5:1`,
    );

    for (const darkScope of ['.interview-app[data-interview-theme="dark"]', '[data-theme="dark"]']) {
      const darkColor = findRuleDeclaration(rules, `${darkScope} .study-code ${token}`, "color");
      assert.ok(darkColor, `Dark syntax color missing for "${darkScope} .study-code ${token}"`);
      const darkRatio = contrastRatio(darkColor, darkBg);
      assert.ok(
        darkRatio >= 4.5,
        `Dark token ${darkScope} ${token} (${darkColor}) on ${darkBg} contrast is ${darkRatio.toFixed(2)}:1, expected >= 4.5:1`,
      );
    }
  }

  // Comments & quotes should be italic in both light and dark themes
  for (const italicSelector of [
    ".study-code .hljs-comment",
    ".study-code .hljs-quote",
    '.interview-app[data-interview-theme="dark"] .study-code .hljs-comment',
    '[data-theme="dark"] .study-code .hljs-comment',
  ]) {
    assert.equal(
      findRuleDeclaration(rules, italicSelector, "font-style"),
      "italic",
      `Expected italic font-style for ${italicSelector}`,
    );
  }
});
