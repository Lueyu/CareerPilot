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

function extractCssBlock(css, selectorHeader) {
  const escaped = selectorHeader.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = css.match(new RegExp(`${escaped}\\s*\\{([\\s\\S]*?)\\n\\}`));
  assert.ok(match, `Expected CSS block for selector "${selectorHeader}"`);
  return match[1];
}

function readToken(block, tokenName) {
  const escaped = tokenName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = block.match(new RegExp(`${escaped}:\\s*([\\s\\S]*?);`));
  assert.ok(match, `Expected token "${tokenName}"`);
  return match[1].replace(/\s+/g, " ").trim();
}

test("tokens-v4.css defines Ceramic Light, Smoked Obsidian Dark, motion physics, legacy --ia-* mappings, and zero CDN URLs", async () => {
  const css = await readFile(TOKENS_CSS_PATH, "utf8");

  // Zero external font/CDN URLs
  assert.equal(/https?:\/\//i.test(css), false, "Must not contain external http/https URLs");
  assert.equal(/@import\b/i.test(css), false, "Must not contain @import external resources");

  // Strictly scoped to .interview-app (no :root / html / body leakage)
  assert.equal(/(^|[\s,}])(:root|html|body)\b/m.test(css), false, "Must be strictly scoped to .interview-app");

  const lightBlock = extractCssBlock(css, ".interview-app");
  const darkBlock = extractCssBlock(css, '.interview-app[data-interview-theme="dark"]');

  // Font stacks
  assert.match(
    readToken(lightBlock, "--cp-font-sans"),
    /^"PingFang SC", "Noto Sans SC", "Hiragino Sans GB", "Microsoft YaHei"/,
  );
  assert.match(readToken(lightBlock, "--cp-font-mono"), /^"JetBrains Mono", "Cascadia Mono"/);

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
    ["--cp-text-muted", "#71717a"],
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
    assert.equal(readToken(lightBlock, token).toLowerCase(), expected, `Ceramic Light mismatch for ${token}`);
  }

  assert.match(readToken(lightBlock, "--cp-bg-canvas-glow"), /radial-gradient\(/);

  // Status, source provenance, elevation, radii, motion tokens
  for (const prefix of ["--cp-status-pass", "--cp-status-partial", "--cp-status-gap", "--cp-status-unknown"]) {
    for (const suffix of ["-fg", "-bg", "-border"]) {
      assert.ok(readToken(lightBlock, `${prefix}${suffix}`), `Missing ${prefix}${suffix} in light`);
      assert.ok(readToken(darkBlock, `${prefix}${suffix}`), `Missing ${prefix}${suffix} in dark`);
    }
  }
  for (const prefix of ["--cp-source-repo", "--cp-source-ai"]) {
    for (const suffix of ["-fg", "-bg", "-border"]) {
      assert.ok(readToken(lightBlock, `${prefix}${suffix}`), `Missing ${prefix}${suffix} in light`);
      assert.ok(readToken(darkBlock, `${prefix}${suffix}`), `Missing ${prefix}${suffix} in dark`);
    }
  }
  for (const token of [
    "--cp-bg-rail",
    "--cp-bg-hover",
    "--cp-rim-highlight",
    "--cp-spotlight",
    "--cp-accent-hover",
    "--cp-accent-gradient",
    "--cp-accent-text",
    "--cp-accent-border",
    "--cp-glass-blur",
    "--cp-shadow-sm",
    "--cp-shadow-ceramic",
    "--cp-shadow-popover",
    "--cp-shadow-well",
    "--cp-shadow-keycap",
    "--cp-shadow-primary-btn",
    "--cp-radius-xs",
    "--cp-radius-sm",
    "--cp-radius-md",
    "--cp-radius-lg",
    "--cp-radius-xl",
    "--cp-radius-full",
    "--cp-ease-out",
  ]) {
    assert.ok(readToken(lightBlock, token), `Missing ${token} in Ceramic Light`);
  }

  // Legacy --ia-* mappings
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
    assert.match(readToken(lightBlock, legacy), /^var\(--cp-[^)]+\)$/, `Legacy ${legacy} must map to var(--cp-*)`);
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
    assert.equal(readToken(darkBlock, token).toLowerCase(), expected, `Smoked Obsidian Dark mismatch for ${token}`);
  }

  // Utility .cp-tabular
  assert.match(css, /\.interview-app\s+\.cp-tabular\s*\{[\s\S]*font-family:\s*var\(--cp-font-mono\);[\s\S]*font-variant-numeric:\s*tabular-nums;/);

  // Reduced motion scoped to .interview-app
  assert.match(
    css,
    /@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{[\s\S]*\.interview-app[\s\S]*animation[\s\S]*transition/,
  );
});

test("BrandEmblem renders continuous-corner squircle SVG with indigo gradient and star", (t) => {
  const defaultView = renderElement(h(BrandEmblem));
  t.after(() => act(() => defaultView.unmount()));

  const svg = defaultView.root.findByProps({ "data-testid": "cp-brand-emblem" });
  assert.equal(svg.type, "svg");
  assert.equal(svg.props.width, 32);
  assert.equal(svg.props.height, 32);
  assert.equal(svg.props.viewBox, "0 0 36 36");
  assert.equal(svg.props["aria-hidden"], "true");

  const stops = svg.findAllByType("stop");
  assert.ok(stops.some((s) => s.props.stopColor === "#6560F0"));
  assert.ok(stops.some((s) => s.props.stopColor === "#433DC2"));
  assert.ok(svg.findAllByType("polygon").length >= 1, "Expected navigation star polygon");
  assert.ok(svg.findAllByType("circle").length >= 1, "Expected centered indigo core dot");

  const customView = renderElement(h(BrandEmblem, { size: 48, className: "custom-brand" }));
  t.after(() => act(() => customView.unmount()));
  const customSvg = customView.root.findByProps({ "data-testid": "cp-brand-emblem" });
  assert.equal(customSvg.props.width, 48);
  assert.equal(customSvg.props.height, 48);
  assert.match(customSvg.props.className, /custom-brand/);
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

test("Icon renders all semantic names via lucide-react with uniform 1.5 strokeWidth and custom size", (t) => {
  for (const name of REQUIRED_ICON_NAMES) {
    const view = renderElement(h(Icon, { name, size: 20, className: `icon-${name}` }));
    t.after(() => act(() => view.unmount()));
    const svg = view.root.findByType("svg");
    assert.equal(svg.props["aria-hidden"], "true", `${name} must have aria-hidden="true"`);
    assert.equal(svg.props.width, 20, `${name} width must match size`);
    assert.equal(svg.props.height, 20, `${name} height must match size`);
    assert.equal(svg.props.strokeWidth, 1.5, `${name} strokeWidth must be 1.5`);
    assert.match(svg.props.className, new RegExp(`icon-${name}`));
  }

  const defaultView = renderElement(h(Icon, { name: "search" }));
  t.after(() => act(() => defaultView.unmount()));
  const defaultSvg = defaultView.root.findByType("svg");
  assert.equal(defaultSvg.props.width, 18);
  assert.equal(defaultSvg.props.height, 18);
  assert.equal(defaultSvg.props.strokeWidth, 1.5);
});

test("InterviewIcon delegates brand to BrandEmblem and legacy names to Icon", (t) => {
  const brandView = renderElement(h(InterviewIcon, { name: "brand", size: 22 }));
  t.after(() => act(() => brandView.unmount()));
  const brandSvg = brandView.root.findByProps({ "data-testid": "cp-brand-emblem" });
  assert.equal(brandSvg.props.width, 22);
  assert.equal(brandSvg.props.height, 22);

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
    t.after(() => act(() => view.unmount()));
    const svg = view.root.findByType("svg");
    assert.equal(svg.props.width, 17);
    assert.equal(svg.props.height, 17);
    assert.equal(svg.props.strokeWidth, 1.5);
    assert.equal(svg.props["aria-hidden"], "true");
  }
});
