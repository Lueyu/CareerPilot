import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { createElement as h } from "react";
import { act, create } from "react-test-renderer";
import { BrandEmblem } from "../src/interview/kit/BrandEmblem.tsx";
import { Icon } from "../src/interview/kit/Icon.tsx";
import { InterviewIcon } from "../src/interview/InterviewIcon.tsx";

const TOKENS_CSS_PATH = new URL("../src/interview/styles/tokens-v4.css", import.meta.url);

function renderElement(element) {
  let view;
  act(() => {
    view = create(element);
  });
  return view;
}

function stripCssComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, "");
}

function extractCssBlock(css, selectorHeader) {
  const escaped = selectorHeader.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = css.match(new RegExp(`(?:^|\\n)${escaped}\\s*\\{([\\s\\S]*?)\\n\\}`));
  assert.ok(match, `Expected CSS block for selector "${selectorHeader}"`);
  return match[1];
}

function parseCustomProperties(block) {
  const props = new Map();
  const re = /(--[a-zA-Z0-9-]+)\s*:\s*([\s\S]*?);/g;
  let m;
  while ((m = re.exec(block)) !== null) {
    props.set(m[1], m[2].replace(/\s+/g, " ").trim());
  }
  return props;
}

function isThemeToken(name) {
  return !name.startsWith("--cp-font-") &&
    !name.startsWith("--cp-radius-") &&
    !name.startsWith("--cp-dur-") &&
    name !== "--cp-spring" &&
    name !== "--cp-ease-out";
}

test("tokens-v4.css defines Ceramic Light, Smoked Obsidian Dark parity, legacy --ia-* overrides, reduced motion, and zero CDN URLs", async () => {
  const rawCss = await readFile(TOKENS_CSS_PATH, "utf8");
  const css = stripCssComments(rawCss);

  // Zero external font/CDN URLs
  assert.equal(/https?:\/\//i.test(css), false, "Must not contain external http/https URLs");
  assert.equal(/@import\b/i.test(css), false, "Must not contain @import external resources");

  // Strictly scoped to .interview-app (no :root / html / body leakage)
  assert.equal(/(^|[\s,}])(:root|html|body)\b/m.test(css), false, "Must be strictly scoped to .interview-app");

  const lightBlock = extractCssBlock(css, ".interview-app");
  const darkBlock = extractCssBlock(css, '.interview-app[data-interview-theme="dark"]');
  const legacyBlock = extractCssBlock(css, '.interview-app,\n.interview-app[data-interview-theme="dark"]');

  const lightProps = parseCustomProperties(lightBlock);
  const darkProps = parseCustomProperties(darkBlock);
  const legacyProps = parseCustomProperties(legacyBlock);

  // Font stacks
  assert.match(
    lightProps.get("--cp-font-sans") ?? "",
    /^"PingFang SC", "Noto Sans SC", "Hiragino Sans GB", "Microsoft YaHei"/,
  );
  assert.match(lightProps.get("--cp-font-mono") ?? "", /^"JetBrains Mono", "Cascadia Mono"/);

  // Ceramic Light key optical tokens
  for (const [token, expected] of [
    ["--cp-bg-canvas", "#f6f5f0"],
    ["--cp-bg-glass", "rgba(255, 255, 255, 0.74)"],
    ["--cp-bg-surface", "rgba(255, 255, 255, 0.92)"],
    ["--cp-bg-elevated", "#ffffff"],
    ["--cp-bg-subtle", "#efece4"],
    ["--cp-bg-well", "#f3f1eb"],
    ["--cp-bg-code", "#f3f1eb"],
    ["--cp-text-primary", "#18181b"],
    ["--cp-text-secondary", "#52525b"],
    ["--cp-text-muted", "#63636d"],
    ["--cp-text-on-accent", "#ffffff"],
    ["--cp-text-code", "#27272a"],
    ["--cp-border-subtle", "rgba(24, 24, 27, 0.06)"],
    ["--cp-border-default", "rgba(24, 24, 27, 0.1)"],
    ["--cp-border-strong", "rgba(24, 24, 27, 0.18)"],
    ["--cp-accent-solid", "#4b46c8"],
    ["--cp-accent-tint", "#eef0ff"],
    ["--cp-spring", "cubic-bezier(0.22, 1, 0.36, 1)"],
    ["--cp-dur-fast", "140ms"],
    ["--cp-dur-base", "220ms"],
    ["--cp-dur-slow", "380ms"],
  ]) {
    assert.equal((lightProps.get(token) ?? "").toLowerCase(), expected, `Ceramic Light mismatch for ${token}`);
  }

  assert.match(lightProps.get("--cp-bg-canvas-glow") ?? "", /radial-gradient\(/);

  // Dynamic dual-theme parity for every Light theme token
  const lightThemeTokens = [...lightProps.keys()].filter((k) => k.startsWith("--cp-") && isThemeToken(k));
  const darkThemeTokens = [...darkProps.keys()].filter((k) => k.startsWith("--cp-") && isThemeToken(k));
  assert.ok(lightThemeTokens.length > 30, "Expected full set of theme tokens");
  for (const token of lightThemeTokens) {
    assert.ok(darkProps.has(token), `Smoked Obsidian Dark missing parity token ${token}`);
  }
  for (const token of darkThemeTokens) {
    assert.ok(lightProps.has(token), `Ceramic Light missing parity token ${token}`);
  }

  // Smoked Obsidian Dark key tokens
  assert.match(darkBlock, /color-scheme:\s*dark;/);
  for (const [token, expected] of [
    ["--cp-bg-canvas", "#101016"],
    ["--cp-bg-glass", "rgba(22, 22, 30, 0.68)"],
    ["--cp-bg-surface", "rgba(22, 22, 31, 0.72)"],
    ["--cp-bg-elevated", "#1a1a25"],
    ["--cp-bg-well", "rgba(10, 10, 15, 0.62)"],
    ["--cp-bg-code", "#0d0d12"],
    ["--cp-border-subtle", "rgba(255, 255, 255, 0.05)"],
    ["--cp-rim-highlight", "inset 0 1px 0 rgba(255, 255, 255, 0.06)"],
    ["--cp-accent-solid", "#5c56dc"],
    ["--cp-accent-text", "#9e9af9"],
    ["--cp-glass-blur", "blur(32px) saturate(160%)"],
  ]) {
    assert.equal((darkProps.get(token) ?? "").toLowerCase(), expected, `Smoked Obsidian Dark mismatch for ${token}`);
  }

  // Legacy --ia-* compatibility block applies to BOTH light and dark (specificity 0,2,0 in dark)
  assert.equal(legacyProps.get("--ia-surface"), "var(--cp-bg-elevated)");
  for (const legacy of [
    "--ia-bg",
    "--ia-surface",
    "--ia-ink",
    "--ia-muted",
    "--ia-line",
    "--ia-accent",
    "--ia-tint",
    "--ia-green",
    "--ia-mint",
    "--ia-amber",
    "--ia-sand",
  ]) {
    assert.match(legacyProps.get(legacy) ?? "", /^var\(--cp-[^)]+\)$/, `Legacy ${legacy} must map to var(--cp-*)`);
  }

  // Brand emblem legacy container reset + tabular utility
  assert.match(css, /\.interview-app\s+\.ia-brand\s*>\s*span\s*\{[\s\S]*background:\s*transparent;/);
  assert.match(
    css,
    /\.interview-app\s+\.cp-tabular\s*\{[\s\S]*font-family:\s*var\(--cp-font-mono\);[\s\S]*font-variant-numeric:\s*tabular-nums;/,
  );

  // Reduced motion scoped strictly to .interview-app with durations & delays zeroed
  const reducedMatch = css.match(/@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{([\s\S]*)\}\s*$/);
  assert.ok(reducedMatch, "Expected @media (prefers-reduced-motion: reduce) block");
  const reducedInner = reducedMatch[1];
  const reducedSelectorMatch = reducedInner.match(/([^{]+)\{([\s\S]*?)\}/);
  assert.ok(reducedSelectorMatch, "Expected inner rule inside reduced motion media query");
  const selectors = reducedSelectorMatch[1]
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  assert.ok(selectors.length > 0 && selectors.every((s) => s.startsWith(".interview-app")));
  const reducedBody = reducedSelectorMatch[2];
  assert.match(reducedBody, /animation-duration:\s*0\.01ms\s*!important;/);
  assert.match(reducedBody, /animation-delay:\s*0ms\s*!important;/);
  assert.match(reducedBody, /transition-duration:\s*0\.01ms\s*!important;/);
  assert.match(reducedBody, /transition-delay:\s*0ms\s*!important;/);
});

test("BrandEmblem renders continuous-corner squircle SVG with sanitized unique gradient IDs", () => {
  const view = renderElement(
    h("div", null, h(BrandEmblem), h(BrandEmblem, { size: 48, className: "custom-brand" })),
  );
  try {
    const svgs = view.root.findAllByProps({ "data-testid": "cp-brand-emblem" });
    assert.equal(svgs.length, 2);

    const [defaultSvg, customSvg] = svgs;
    assert.equal(defaultSvg.type, "svg");
    assert.equal(defaultSvg.props.width, 32);
    assert.equal(defaultSvg.props.height, 32);
    assert.equal(defaultSvg.props.viewBox, "0 0 36 36");
    assert.equal(defaultSvg.props["aria-hidden"], "true");

    assert.equal(customSvg.props.width, 48);
    assert.equal(customSvg.props.height, 48);
    assert.match(customSvg.props.className, /custom-brand/);

    const gradIds = svgs.map((svg) => {
      const grad = svg.findByType("linearGradient");
      const id = grad.props.id;
      assert.match(id, /^[a-zA-Z0-9_-]+$/, `Gradient ID "${id}" must be sanitized without colons`);
      const stops = grad.findAllByType("stop");
      assert.ok(stops.some((s) => s.props.stopColor === "#6560F0"));
      assert.ok(stops.some((s) => s.props.stopColor === "#433DC2"));

      const squircle = svg.findAllByType("path").find((p) => p.props.fill);
      assert.ok(squircle, "Expected filled squircle path");
      assert.equal(squircle.props.fill, `url(#${id})`);
      assert.ok(svg.findAllByType("polygon").length >= 1, "Expected navigation star polygon");
      assert.ok(svg.findAllByType("circle").length >= 1, "Expected centered indigo core dot");
      return id;
    });

    assert.notEqual(gradIds[0], gradIds[1], "Separate BrandEmblem instances must get distinct gradient IDs");
  } finally {
    act(() => view.unmount());
  }
});

const REQUIRED_ICON_NAMES = [
  "alert",
  "arrow-left",
  "arrow-right",
  "arrow-up",
  "audio",
  "bookmark",
  "book",
  "brain",
  "check",
  "chevron",
  "chevron-left",
  "chevron-right",
  "clipboard",
  "clock",
  "code",
  "model",
  "file",
  "filter",
  "folder",
  "git-branch",
  "headphones",
  "history",
  "grid",
  "menu",
  "chat",
  "moon",
  "panel",
  "panel-right",
  "paperclip",
  "pause",
  "play",
  "plus",
  "search",
  "send",
  "settings",
  "sliders",
  "sparkles",
  "sun",
  "table",
  "target",
  "user",
  "close",
  "chart",
  "memory",
];

test("Icon renders all semantic names via lucide-react with uniform 1.5 strokeWidth, geometry children, and custom size", () => {
  for (const name of REQUIRED_ICON_NAMES) {
    const view = renderElement(h(Icon, { name, size: 20, className: `icon-${name}` }));
    try {
      const svg = view.root.findByType("svg");
      assert.equal(svg.props["aria-hidden"], "true", `${name} must have aria-hidden="true"`);
      assert.equal(svg.props.width, 20, `${name} width must match size`);
      assert.equal(svg.props.height, 20, `${name} height must match size`);
      assert.equal(svg.props.strokeWidth, 1.5, `${name} strokeWidth must be 1.5`);
      assert.match(svg.props.className, new RegExp(`icon-${name}`));
      assert.ok(svg.children.length > 0, `${name} must render SVG geometry children`);
    } finally {
      act(() => view.unmount());
    }
  }

  const defaultView = renderElement(h(Icon, { name: "search" }));
  try {
    const defaultSvg = defaultView.root.findByType("svg");
    assert.equal(defaultSvg.props.width, 18);
    assert.equal(defaultSvg.props.height, 18);
    assert.equal(defaultSvg.props.strokeWidth, 1.5);
    assert.ok(defaultSvg.children.length > 0);
  } finally {
    act(() => defaultView.unmount());
  }
});

test("InterviewIcon delegates brand to BrandEmblem and legacy names to Icon with default size 18", () => {
  const brandView = renderElement(h(InterviewIcon, { name: "brand", size: 22 }));
  try {
    const brandSvg = brandView.root.findByProps({ "data-testid": "cp-brand-emblem" });
    assert.equal(brandSvg.props.width, 22);
    assert.equal(brandSvg.props.height, 22);
  } finally {
    act(() => brandView.unmount());
  }

  const defaultLegacyView = renderElement(h(InterviewIcon, { name: "chat" }));
  try {
    const svg = defaultLegacyView.root.findByType("svg");
    assert.equal(svg.props.width, 18);
    assert.equal(svg.props.height, 18);
  } finally {
    act(() => defaultLegacyView.unmount());
  }

  const legacyNames = [
    "chat",
    "folder",
    "target",
    "settings",
    "plus",
    "panel",
    "chart",
    "moon",
    "sun",
    "chevron",
    "model",
    "user",
    "memory",
  ];
  for (const name of legacyNames) {
    const view = renderElement(h(InterviewIcon, { name, size: 17 }));
    try {
      const svg = view.root.findByType("svg");
      assert.equal(svg.props.width, 17);
      assert.equal(svg.props.height, 17);
      assert.equal(svg.props.strokeWidth, 1.5);
      assert.equal(svg.props["aria-hidden"], "true");
      assert.ok(svg.children.length > 0, `${name} must render SVG geometry children`);
    } finally {
      act(() => view.unmount());
    }
  }
});
