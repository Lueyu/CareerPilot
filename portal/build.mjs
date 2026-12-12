#!/usr/bin/env node
// portal/build.mjs —— agent-interview.icu 公共知识门户 · 零依赖静态构建 (v3 Editorial Paper & Ink)
// 用法: node portal/build.mjs
// 输入: portal/content/**/*.md (frontmatter + markdown)
//       web/src/data/bank.json (公开面试题子集 64 题)
// 输出: portal/dist/ (简体中文 / 英文静态页面、搜索索引、网站地图)
import { readFileSync, writeFileSync, mkdirSync, readdirSync, statSync, existsSync } from 'node:fs';
import { join, relative, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = join(__dirname, '..');
const CONTENT = join(__dirname, 'content');
const DIST = process.env.PORTAL_DIST || join(__dirname, 'dist');
const BANK = join(ROOT, 'web', 'src', 'data', 'bank.json');
const SITE = 'https://agent-interview.icu';
const FUNNEL_ORIGIN = 'https://interview-buddy.com';
const PUBLIC_QUESTION_LIMIT = 64;
const LANGUAGES = ['zh-CN', 'en'];
const localePath = (language, page) => language === 'en' ? '/en' + page : page;
const fill = (message, values) => String(message || '').replace(/\{(\w+)\}/g, (token, key) => values[key] ?? token);

function loadLocale(language) {
  const copy = JSON.parse(readFileSync(join(__dirname, 'locales', language + '.json'), 'utf8'));
  const formatter = new Intl.DateTimeFormat(language, { dateStyle: 'medium', timeZone: 'UTC' });
  const number = new Intl.NumberFormat(language);
  const date = value => {
    if (language === 'zh-CN') return value;
    const timestamp = Date.parse(value + 'T00:00:00Z');
    return Number.isNaN(timestamp) ? value : formatter.format(timestamp);
  };
  return {
    language,
    copy,
    url: page => localePath(language, page),
    number: value => number.format(value),
    date,
  };
}

/* ---------- frontmatter + markdown ---------- */
function parseFrontmatter(raw) {
  if (!raw.startsWith('---')) return { meta: {}, body: raw };
  const end = raw.indexOf('\n---', 3);
  if (end < 0) return { meta: {}, body: raw };
  const head = raw.slice(3, end).trim();
  const body = raw.slice(raw.indexOf('\n', end + 1) + 1);
  const meta = {};
  for (const line of head.split(/\r?\n/)) {
    const m = line.match(/^(\w[\w_]*):\s*(.*)$/);
    if (!m) continue;
    let v = m[2].trim();
    if (v.startsWith('[') && v.endsWith(']')) v = v.slice(1, -1).split(',').map((s) => s.trim().replace(/^['"]|['"]$/g, ''));
    meta[m[1]] = v;
  }
  return { meta, body };
}

const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function inline(s, href) {
  return esc(s)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/\*([^*]+)\*/g, '<i>$1</i>')
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_match, text, link) => '<a href="' + href(link) + '">' + text + '</a>');
}

function renderMd(md, href) {
  const renderInline = text => inline(text, href);
  const lines = md.replace(/\r\n/g, '\n').split('\n');
  const out = [];
  let i = 0;
  let inUl = false, inOl = false;
  const closeLists = () => { if (inUl) { out.push('</ul>'); inUl = false; } if (inOl) { out.push('</ol>'); inOl = false; } };
  while (i < lines.length) {
    const line = lines[i];
    if (line.startsWith('```')) {
      closeLists();
      const lang = line.slice(3).trim();
      const buf = [];
      i += 1;
      while (i < lines.length && !lines[i].startsWith('```')) { buf.push(lines[i]); i += 1; }
      i += 1;
      out.push(`<pre data-lang="${esc(lang)}"><code>${esc(buf.join('\n'))}</code></pre>`);
      continue;
    }
    if (line.trim().startsWith('|') && line.trim().endsWith('|')) {
      closeLists();
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        rows.push(lines[i].trim().slice(1, -1).split('|').map(c => c.trim()));
        i += 1;
      }
      if (rows.length >= 2) {
        const headRow = rows[0];
        const bodyRows = rows.slice(2);
        out.push('<table class="md-table"><thead><tr>' + headRow.map(c => `<th>${renderInline(c)}</th>`).join('') + '</tr></thead><tbody>' +
          bodyRows.map(r => '<tr>' + r.map(c => `<td>${renderInline(c)}</td>`).join('') + '</tr>').join('') + '</tbody></table>');
        continue;
      }
    }
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) { closeLists(); out.push(`<h${h[1].length}>${renderInline(h[2])}</h${h[1].length}>`); i += 1; continue; }
    if (/^(-{3,}|\*{3,})$/.test(line.trim())) { closeLists(); out.push('<hr>'); i += 1; continue; }
    const ul = line.match(/^\s*[-*]\s+(.*)$/);
    if (ul) { if (!inUl) { closeLists(); out.push('<ul>'); inUl = true; } out.push(`<li>${renderInline(ul[1])}</li>`); i += 1; continue; }
    const ol = line.match(/^\s*\d+\.\s+(.*)$/);
    if (ol) { if (!inOl) { closeLists(); out.push('<ol>'); inOl = true; } out.push(`<li>${renderInline(ol[1])}</li>`); i += 1; continue; }
    if (line.startsWith('>')) { closeLists(); out.push(`<blockquote>${renderInline(line.replace(/^>\s?/, ''))}</blockquote>`); i += 1; continue; }
    if (!line.trim()) { closeLists(); i += 1; continue; }
    const buf = [line];
    i += 1;
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|\s*[-*]\s|\s*\d+\.\s|>|\|)/.test(lines[i])) { buf.push(lines[i]); i += 1; }
    out.push(`<p>${renderInline(buf.join(' '))}</p>`);
  }
  closeLists();
  return out.join('\n');
}

/* ---------- Bespoke Vector Art & Option A Fountain-Pen Doodles (Zero Emojis) ---------- */
const SVG_BRAND_PORTAL = `<svg class="brand-emblem" width="26" height="26" viewBox="0 0 26 26" fill="none" aria-hidden="true">
  <rect x="2.5" y="2.5" width="21" height="21" rx="5.5" stroke="currentColor" stroke-width="1.45"/>
  <path d="M7.5 18C9.6 12.6 12.2 9.2 18.5 8" stroke="currentColor" stroke-width="1.45" stroke-linecap="round"/>
  <circle cx="18.5" cy="8" r="2.2" fill="var(--text-seal)"/>
  <circle cx="7.5" cy="18" r="1.9" stroke="var(--text-accent)" stroke-width="1.3"/>
</svg>`;

const SVG_CARVED_SEAL = (topText = '代码', botText = '实证') => `<svg class="carved-seal" width="52" height="52" viewBox="0 0 56 56" fill="none" aria-hidden="true">
  <rect x="3" y="3" width="50" height="50" rx="3" stroke="var(--text-seal)" stroke-width="2.3" stroke-dasharray="18 2 32 1.8"/>
  <rect x="7.5" y="7.5" width="41" height="41" rx="1.5" stroke="var(--text-seal)" stroke-width="1"/>
  <text x="28" y="24" text-anchor="middle" fill="var(--text-seal)" font-family="var(--font-serif)" font-size="13" font-weight="700">${esc(topText)}</text>
  <text x="28" y="42" text-anchor="middle" fill="var(--text-seal)" font-family="var(--font-serif)" font-size="13" font-weight="700">${esc(botText)}</text>
</svg>`;

const SVG_DOODLE_NOTEBOOK = `<svg class="spot-doodle" width="56" height="56" viewBox="0 0 76 76" fill="none" aria-hidden="true">
  <path d="M12 22 C22 19, 32 21, 38 25 C44 21, 54 19, 64 22 V56 C54 53, 44 55, 38 59 C32 55, 22 53, 12 56 Z" stroke="var(--text-primary)" stroke-width="1.65" stroke-linejoin="round"/>
  <path d="M38 25 V59" stroke="var(--text-primary)" stroke-width="1.35"/>
  <path d="M18 31 H32 M18 38 H30 M18 45 H33 M44 32 H56 M44 39 H53" stroke="var(--text-muted)" stroke-width="1.2" stroke-linecap="round"/>
  <path d="M46 52 L63 14 L67 17 L52 54 L45 58 Z" fill="var(--bg-paper)" stroke="var(--text-seal)" stroke-width="1.55" stroke-linejoin="round"/>
</svg>`;

const SVG_DOODLE_KEY = `<svg class="spot-doodle" width="56" height="56" viewBox="0 0 76 76" fill="none" aria-hidden="true">
  <circle cx="24" cy="28" r="11" stroke="var(--text-primary)" stroke-width="1.7"/>
  <circle cx="24" cy="28" r="4.5" stroke="var(--text-accent)" stroke-width="1.25"/>
  <path d="M34 33 L62 49 M54 44 L50 51 M60 48 L55 56" stroke="var(--text-primary)" stroke-width="1.75" stroke-linecap="round"/>
  <path d="M16 44 L22 38 M21 48 L27 42" stroke="var(--text-muted)" stroke-width="1.05" stroke-linecap="round"/>
  <circle cx="53" cy="22" r="7.5" stroke="var(--text-seal)" stroke-width="1.5" stroke-dasharray="8 2"/>
</svg>`;

const SVG_DOODLE_FORK = `<svg class="spot-doodle" width="56" height="56" viewBox="0 0 76 76" fill="none" aria-hidden="true">
  <path d="M16 20 C 10 29, 10 41, 16 50 M10 15 C 2 27, 2 43, 10 55 M60 20 C 66 29, 66 41, 60 50" stroke="var(--text-accent)" stroke-width="1.35" stroke-linecap="round" stroke-dasharray="4 3"/>
  <path d="M29 14 V34 C29 41, 47 41, 47 34 V14 M38 40 V64 M33 64 H43" stroke="var(--text-primary)" stroke-width="1.75" stroke-linecap="round"/>
  <path d="M31 20 L34 17 M45 24 L48 21 M36 52 L40 48" stroke="var(--text-muted)" stroke-width="1.05" stroke-linecap="round"/>
  <circle cx="38" cy="14" r="2.6" fill="var(--text-seal)"/>
</svg>`;

/* ---------- 导航与布局 ---------- */
const SECTIONS = ['paths', 'guides', 'labs'];
const NAV = [
  ['questions', '/questions/'],
  ['paths', '/paths/'],
  ['guides', '/guides/'],
  ['labs', '/labs/'],
  ['about', '/about/'],
  ['search', '/search/'],
];

function transformAnswer(html) {
  return html.replace(/<p><b>(\d+)\. ?([^<]+)<\/b><\/p>/g, '<div class="qa-h"><span class="qa-no">$1</span><span class="qa-t">$2</span></div>');
}

const SD_MARKER_DEFS = '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs><marker id="sd-arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="var(--text-accent)"/></marker></defs></svg>';

const PORTAL_CSS = `
:root, html[data-theme="day"] {
  color-scheme: light;
  --bg-paper: #F6F3EC;
  --bg-canvas: #FAF8F3;
  --bg-surface: #FFFEFA;
  --bg-sidebar: #EFECE3;
  --bg-subtle: #E6E0D3;
  --bg-code: #191815;
  --bg-cta-primary: #1C1A17;
  --stage-sand: #ECE4D3;
  --stage-celadon: #DCE5DF;
  --stage-amber: #EFE1C4;
  --badge-accent-bg: #E6EFF2;
  --badge-seal-bg: #F7EAE7;
  --badge-online-bg: #E6F2EC;
  --text-primary: #1C1A17;
  --text-secondary: #57524A;
  --text-muted: #787166;
  --text-on-primary: #FFFEFA;
  --text-on-dark: #F2EFE9;
  --text-accent: #2A5568;
  --text-seal: #A8382B;
  --text-online: #216E4E;
  --border-hairline: #DDD7C8;
  --border-subtle: #E7E1D3;
  --border-strong: #1C1A17;
  --lens-bg: #FAF7EE;
  --lens-grid: rgba(42, 85, 104, 0.13);
  --shadow-float: 0 24px 56px -14px rgba(28, 24, 18, 0.16), 0 4px 12px rgba(28, 24, 18, 0.06);
  --shadow-sheet: 0 16px 36px -12px rgba(28, 24, 18, 0.13), 0 2px 6px rgba(28, 24, 18, 0.05);
  --grain-opacity: 0.034;
}
html[data-theme="night"], html[data-theme="dark"] {
  color-scheme: dark;
  --bg-paper: #141311;
  --bg-canvas: #181714;
  --bg-surface: #201E1A;
  --bg-sidebar: #141311;
  --bg-subtle: #292620;
  --bg-code: #100F0D;
  --bg-cta-primary: #F2EFE9;
  --stage-sand: #26221B;
  --stage-celadon: #1C2623;
  --stage-amber: #2B2419;
  --badge-accent-bg: #1C2B33;
  --badge-seal-bg: #361F1C;
  --badge-online-bg: #172E24;
  --text-primary: #F2EFE9;
  --text-secondary: #BAB3A7;
  --text-muted: #878074;
  --text-on-primary: #141311;
  --text-on-dark: #F2EFE9;
  --text-accent: #7AB0C7;
  --text-seal: #E47C70;
  --text-online: #5EC295;
  --border-hairline: #35312A;
  --border-subtle: #292620;
  --border-strong: #BAB3A7;
  --lens-bg: #1B252A;
  --lens-grid: rgba(122, 176, 199, 0.17);
  --shadow-float: 0 26px 60px -14px rgba(0, 0, 0, 0.58), 0 4px 14px rgba(0, 0, 0, 0.36);
  --shadow-sheet: 0 18px 40px -12px rgba(0, 0, 0, 0.48);
  --grain-opacity: 0.05;
}
:root {
  --font-serif: "Noto Serif SC", "Source Han Serif SC", "Songti SC", "STSong", Georgia, serif;
  --font-editorial: "Newsreader", "Noto Serif SC", Georgia, serif;
  --font-sans: "Noto Sans SC", "IBM Plex Sans SC", "PingFang SC", "Microsoft YaHei", -apple-system, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --radius-xs: 4px;
  --radius-sm: 6px;
  --radius-md: 8px;
  --radius-lg: 12px;
  --radius-xl: 16px;
  --ease-exit: cubic-bezier(0.2, 0, 1, 0.9);
  --ease-enter: cubic-bezier(0.2, 0, 0.38, 0.9);
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg-paper);
  color: var(--text-primary);
  font: 15.5px/1.75 var(--font-sans);
  -webkit-font-smoothing: antialiased;
  transition: background-color 220ms var(--ease-enter), color 200ms linear;
}
.paper-grain {
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 80;
  opacity: var(--grain-opacity);
  background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 180 180' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='g'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.82' numOctaves='3' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23g)'/%3E%3C/svg%3E");
}
.reading-progress {
  position: fixed;
  top: 0;
  left: 0;
  height: 2px;
  width: 100%;
  transform-origin: 0 50%;
  transform: scaleX(0);
  background: linear-gradient(90deg, var(--text-accent), var(--text-seal));
  z-index: 95;
  pointer-events: none;
}
a { color: var(--text-accent); text-decoration: none; }
a:hover { text-decoration: underline; text-underline-offset: 3px; }
.wrap { max-width: 1280px; margin: 0 auto; padding: 0 40px; }

/* Sticky Asymmetric Hysteresis Navbar (100% Opaque Surface — Zero Text Bleed) */
header.site {
  position: sticky;
  top: 0;
  z-index: 60;
  background: var(--bg-paper);
  transform: translateY(0);
  transition: transform 220ms var(--ease-enter), background-color 200ms linear;
}
header.site::after {
  content: "";
  position: absolute;
  inset: auto 0 0;
  height: 1px;
  background: var(--border-hairline);
  opacity: 0.65;
  transition: opacity 200ms linear;
}
header.site[data-past-cover="true"]::after { opacity: 1; }
header.site[data-scroll-hidden="true"] {
  transform: translateY(-100%);
  pointer-events: none;
  transition: transform 170ms var(--ease-exit);
}
header.site .wrap {
  max-width: 1360px;
  padding-inline: 28px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  min-height: 70px;
  padding-block: 10px;
  flex-wrap: nowrap;
}
.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  color: var(--text-primary);
  font-weight: 600;
  font-size: 15px;
  white-space: nowrap;
  flex-shrink: 0;
  text-decoration: none !important;
}
.brand small {
  display: block;
  font: 500 10.5px/1.25 var(--font-mono);
  color: var(--text-muted);
  letter-spacing: 0.02em;
}
nav.main {
  display: flex;
  align-items: center;
  gap: 2px;
  flex-wrap: nowrap;
  white-space: nowrap;
}
nav.main a {
  color: var(--text-secondary);
  padding: 6px 8px;
  border-radius: var(--radius-sm);
  font-size: 12.8px;
  font-weight: 500;
  white-space: nowrap;
  text-decoration: none;
  transition: color 160ms ease, background-color 160ms ease;
}
nav.main a:hover { color: var(--text-primary); background: var(--bg-subtle); }
nav.main a.on { color: var(--text-primary); background: var(--bg-surface); box-shadow: inset 0 0 0 1px var(--border-hairline); }

.nav-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: nowrap;
  white-space: nowrap;
  flex-shrink: 0;
}
.progress-readout {
  font: 500 11.5px/1 var(--font-mono);
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.theme-toggle {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  border-radius: 999px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-hairline);
}
.theme-toggle button {
  border: 0;
  background: transparent;
  color: var(--text-muted);
  font: 500 11.5px/1 var(--font-mono);
  padding: 5px 10px;
  border-radius: 999px;
  cursor: pointer;
  transition: background-color 160ms ease, color 160ms ease;
}
.theme-toggle button[aria-pressed="true"] {
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: inset 0 0 0 1px var(--border-hairline);
}
.language-switch {
  border: 1px solid var(--border-hairline);
  background: var(--bg-surface);
  color: var(--text-secondary);
  border-radius: var(--radius-sm);
  padding: 6px 10px;
  font: 500 12px/1.2 var(--font-mono);
  text-decoration: none !important;
}
.language-switch:hover { color: var(--text-primary); border-color: var(--border-strong); }

.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 42px;
  padding: 10px 18px;
  border-radius: var(--radius-sm);
  font: 500 13.5px/1.2 var(--font-sans);
  cursor: pointer;
  text-decoration: none !important;
  transition: transform 160ms var(--ease-enter), background-color 160ms ease, border-color 160ms ease;
}
.btn.sm { min-height: 34px; padding: 6px 13px; font-size: 12.5px; }
.btn.primary {
  background: var(--bg-cta-primary);
  color: var(--text-on-primary);
  border: 1px solid var(--bg-cta-primary);
}
.btn.secondary, .btn.ghost {
  background: var(--bg-surface);
  color: var(--text-primary);
  border: 1px solid var(--border-hairline);
}
.btn.subtle {
  background: var(--bg-subtle);
  color: var(--text-primary);
  border: 1px solid transparent;
}
.btn[data-mark-state="mastered"][aria-pressed="true"] {
  background: var(--badge-online-bg);
  color: var(--text-online);
  border-color: var(--text-online);
}
.btn[data-mark-state="retry"][aria-pressed="true"] {
  background: var(--badge-seal-bg);
  color: var(--text-seal);
  border-color: var(--text-seal);
}
.btn:hover { transform: translateY(-1px); }
.btn .arr { display: inline-block; transition: transform 160ms var(--ease-enter); }
.btn:hover .arr { transform: translateX(3px); }

/* Asymmetric 7:5 Editorial Hero + Option A Fountain-Pen Sketch & -4deg Lens */
.hero-editorial {
  padding: 56px 0 48px;
  border-bottom: 1px solid var(--border-hairline);
  overflow-x: clip;
}
.hero-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.38fr) minmax(320px, 1fr);
  gap: 48px;
  align-items: center;
}
.kicker {
  font: italic 500 15.5px/1.4 var(--font-editorial);
  color: var(--text-accent);
  margin: 0 0 12px;
}
.hero-editorial h1 {
  font: 500 clamp(29px, 2.95vw, 42px)/1.28 var(--font-serif);
  letter-spacing: -0.015em;
  margin: 0 0 18px;
  text-wrap: balance;
}
.red-loop-word {
  position: relative;
  display: inline-block;
  padding: 0 4px;
  white-space: nowrap;
}
.red-loop-svg {
  position: absolute;
  inset: -6px -8px;
  width: calc(100% + 16px);
  height: calc(100% + 12px);
  pointer-events: none;
  overflow: visible;
}
.mentor-note-row {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 0 0 18px;
}
.carved-seal { flex-shrink: 0; transform: rotate(-3.8deg); }
.mentor-note-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.mentor-note-copy span {
  font: italic 500 14.5px/1.45 var(--font-editorial);
  color: var(--text-seal);
}
.hero-lead {
  color: var(--text-secondary);
  font-size: 15.5px;
  line-height: 1.75;
  margin: 0 0 22px;
  max-width: 680px;
}
.cta-row { display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 20px; }
.hero-stats {
  display: flex;
  gap: 10px 22px;
  flex-wrap: wrap;
  font: 500 11.5px/1.4 var(--font-mono);
  color: var(--text-muted);
}
.hero-stats .seal-stat { color: var(--text-seal); }

/* Fountain-Pen Animation & Lens Stage */
.art-stage {
  position: relative;
  user-select: none;
  cursor: crosshair;
}
.art-stage svg.hero-sketch-svg {
  display: block;
  width: 100%;
  height: auto;
  overflow: hidden;
}
.pen-sketch-path {
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  animation: variablePenDraw 2.5s linear(
    0 0%,
    0.18 20%, 0.22 20.6%,
    0.39 38%, 0.44 38.7%,
    0.63 59%, 0.68 59.6%,
    0.84 81%, 0.88 81.5%,
    1 100%
  ) forwards;
}
.red-pen-stroke {
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  animation: variablePenDraw 480ms cubic-bezier(0.22, 0.72, 0.24, 1) 140ms forwards;
}
@keyframes variablePenDraw { to { stroke-dashoffset: 0; } }

.tape-collage-note {
  position: relative;
  margin: -6px 0 0 auto;
  max-width: 320px;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-xs);
  padding: 8px 13px;
  font: 500 11px/1.4 var(--font-mono);
  color: var(--text-primary);
  box-shadow: var(--shadow-sheet);
  transform: rotate(-1.6deg);
}
.tape-strip {
  width: 54px;
  height: 10px;
  margin: -13px auto 5px;
  background: color-mix(in srgb, var(--stage-amber) 80%, transparent);
  border: 1px solid var(--border-hairline);
  transform: rotate(-2deg);
}

/* Sections & 0->1 Roadmap Strip */
section.block { padding: 52px 0; border-bottom: 1px solid var(--border-hairline); }
section.block:last-child { border-bottom: 0; }
.sec-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px 24px;
  flex-wrap: wrap;
  margin-bottom: 26px;
}
.sec-head h2 {
  font: 500 clamp(24px, 2.4vw, 32px)/1.28 var(--font-serif);
  letter-spacing: -0.01em;
  margin: 0;
}
.sec-sub {
  font: 500 11.5px/1.4 var(--font-mono);
  color: var(--text-muted);
}
.roadmap-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 24px;
}
.stage-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 14px;
  padding: 24px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-hairline);
  color: var(--text-primary);
  text-decoration: none !important;
  transition: transform 220ms var(--ease-enter), box-shadow 220ms ease;
}
.stage-card:hover { transform: translateY(-3px); box-shadow: var(--shadow-sheet); }
.stage-card.s1 { background: var(--stage-sand); }
.stage-card.s2 { background: var(--stage-celadon); }
.stage-card.s3 { background: var(--stage-amber); }
.stage-top { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.stage-tag { font: 500 11.5px/1 var(--font-mono); color: var(--text-primary); letter-spacing: 0.05em; }
.stage-card h3 { font: 500 21px/1.38 var(--font-serif); margin: 0 0 8px; }
.stage-card p { margin: 0; color: var(--text-secondary); font-size: 13.8px; line-height: 1.65; }
.stage-foot { font: 500 11.5px/1.3 var(--font-mono); color: var(--text-accent); }

/* Swiss De-Boxed Hairline Self-Test Question & Blog Directory */
.filter-pills {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.filter-pill {
  border: 1px solid var(--border-hairline);
  background: var(--bg-surface);
  color: var(--text-secondary);
  padding: 6px 15px;
  border-radius: 999px;
  font: 500 13px/1.3 var(--font-sans);
  cursor: pointer;
  transition: background-color 160ms ease, color 160ms ease, border-color 160ms ease;
}
.filter-pill:hover { color: var(--text-primary); border-color: var(--border-strong); }
.filter-pill[aria-pressed="true"] {
  background: var(--bg-cta-primary);
  color: var(--text-on-primary);
  border-color: var(--bg-cta-primary);
}
.ghost-list-wrap {
  overflow-anchor: none;
  transition: height 240ms var(--ease-enter);
}
.swiss-table {
  border-top: 1px solid var(--border-hairline);
}
.swiss-row {
  display: grid;
  grid-template-columns: 124px minmax(0, 1fr) auto;
  gap: 20px 28px;
  padding: 22px 0;
  border-bottom: 1px solid var(--border-hairline);
  align-items: start;
}
.swiss-row[hidden] { display: none !important; }
.swiss-empty-hint {
  padding: 28px 18px;
  border-bottom: 1px solid var(--border-hairline);
  color: var(--text-muted);
  font-size: 14px;
  text-align: center;
}
.swiss-empty-hint[hidden] { display: none !important; }
.swiss-idx {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.swiss-no {
  font: 400 24px/1.15 var(--font-editorial);
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
}
.swiss-kicker {
  font: italic 500 15px/1.2 var(--font-editorial);
  color: var(--text-seal);
}
.badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  width: fit-content;
  padding: 3px 8px;
  border-radius: var(--radius-xs);
  font: 500 11px/1.35 var(--font-mono);
}
.badge.seal { background: var(--badge-seal-bg); color: var(--text-seal); }
.badge.online { background: var(--badge-online-bg); color: var(--text-online); }
.badge.accent { background: var(--badge-accent-bg); color: var(--text-accent); }
.badge.muted { background: var(--bg-subtle); color: var(--text-secondary); }

.swiss-main h3 {
  font: 500 20px/1.4 var(--font-serif);
  margin: 0 0 8px;
}
.swiss-main h3 a {
  color: var(--text-primary);
  text-decoration: none;
  background-image: linear-gradient(currentColor, currentColor);
  background-position: 50% 100%;
  background-repeat: no-repeat;
  background-size: 0% 1px;
  transition: background-size 200ms ease;
}
.swiss-main h3 a:hover { background-size: 100% 1px; }
.swiss-desc {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13.5px;
  line-height: 1.65;
}

/* Frosted Xuan-Paper Self-Test Answer Mask */
.mask-preview-hint {
  margin-top: 8px;
  font-size: 13px;
  color: var(--text-muted);
}
.rubric-sheet {
  margin-top: 14px;
  padding: 16px 20px;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-md);
  animation: sheetReveal 230ms var(--ease-enter);
}
@keyframes sheetReveal {
  from { opacity: 0; transform: translateY(4px); filter: blur(5px); }
  to { opacity: 1; transform: translateY(0); filter: blur(0); }
}
.rubric-sheet .rh {
  font: 500 11.5px/1.4 var(--font-mono);
  color: var(--text-accent);
  margin-bottom: 8px;
}
.rubric-sheet ol {
  margin: 0 0 14px;
  padding-left: 18px;
  color: var(--text-primary);
  font-size: 13.8px;
  line-height: 1.65;
}
.rubric-sheet li { margin-bottom: 5px; }
.rubric-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-top: 12px;
  border-top: 1px solid var(--border-subtle);
}
.mastery-btns { display: flex; gap: 8px; flex-wrap: wrap; }
.funnel-inline {
  margin-top: 12px;
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  background: var(--stage-celadon);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 13px;
  color: var(--text-primary);
}
.swiss-side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 8px;
}

/* Section Cards & Funnel Banner */
.grid3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 20px; }
.card {
  display: block;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-lg);
  padding: 22px 24px;
  color: var(--text-primary);
  text-decoration: none !important;
  transition: transform 200ms var(--ease-enter), border-color 180ms ease, box-shadow 200ms ease;
}
.card:hover { border-color: var(--border-strong); transform: translateY(-2px); box-shadow: var(--shadow-sheet); }
.card h3 { font: 500 18.5px/1.4 var(--font-serif); margin: 0 0 8px; color: var(--text-primary); }
.card p { margin: 0; color: var(--text-secondary); font-size: 13.8px; line-height: 1.65; }
.meta { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; }
.tag {
  font: 500 11.5px/1.3 var(--font-mono);
  color: var(--text-muted);
  background: var(--bg-paper);
  border: 1px solid var(--border-hairline);
  border-radius: 999px;
  padding: 3px 10px;
}
.tag.lv { color: var(--text-online); background: var(--badge-online-bg); }

.cp-cta {
  background: var(--stage-celadon);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-xl);
  padding: 36px 40px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 28px;
  flex-wrap: wrap;
}
.cp-cta-copy { max-width: 720px; }
.cp-cta h2 { font: 500 26px/1.32 var(--font-serif); margin: 0 0 10px; }
.cp-cta p { margin: 0; color: var(--text-secondary); font-size: 14.5px; }

footer.site {
  border-top: 1px solid var(--border-hairline);
  padding: 32px 0 40px;
  color: var(--text-muted);
  font-size: 13px;
}
footer.site .wrap { display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; }

/* Long-Form Editorial Article & Question Breakdown */
.list-head { padding: 44px 0 12px; }
.list-head h1 { font: 500 34px/1.28 var(--font-serif); margin: 0 0 8px; }
.list-head p { color: var(--text-secondary); margin: 0; }

article.page {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 48px;
  padding: 44px 0 68px;
  align-items: start;
}
article.page.with-toc {
  grid-template-columns: minmax(0, 1fr) 280px;
}
aside.toc {
  position: sticky;
  top: 92px;
  order: 2;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-lg);
  padding: 20px;
  font-size: 13px;
}
article.page.with-toc .doc { order: 1; }
aside.toc .t {
  font: 500 11.5px/1.3 var(--font-mono);
  color: var(--text-muted);
  letter-spacing: 0.06em;
  text-transform: uppercase;
  margin-bottom: 10px;
}
aside.toc a {
  display: block;
  color: var(--text-secondary);
  padding: 5px 0 5px 10px;
  border-left: 2px solid var(--border-subtle);
  text-decoration: none;
}
aside.toc a:hover { color: var(--text-accent); border-left-color: var(--text-accent); }
aside.toc .toc-rel {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--border-hairline);
}
aside.toc .toc-rel a {
  border-left-color: var(--text-seal);
  font-size: 12.5px;
  line-height: 1.45;
  margin-top: 4px;
}

article .doc h1 { font: 500 clamp(28px, 3vw, 38px)/1.28 var(--font-serif); margin: 0 0 12px; }
article .doc .pmeta {
  font: 500 12px/1.5 var(--font-mono);
  color: var(--text-muted);
  margin-bottom: 28px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--border-hairline);
}
article .doc h2 { font: 500 23px/1.35 var(--font-serif); margin-top: 38px; padding-bottom: 6px; border-bottom: 1px solid var(--border-subtle); }
article .doc h3 { font: 600 17px/1.45 var(--font-sans); margin-top: 26px; }
article .doc code, .bank-answer code {
  font-family: var(--font-mono);
  background: var(--bg-subtle);
  border-radius: 4px;
  padding: 1.5px 6px;
  font-size: 0.88em;
}
article .doc pre, .bank-answer pre {
  background: var(--bg-code);
  color: var(--text-on-dark);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-md);
  padding: 16px 18px;
  overflow-x: auto;
  font: 13px/1.65 var(--font-mono);
}
article .doc pre code, .bank-answer pre code { background: none; padding: 0; color: inherit; }
article .doc blockquote, .bank-answer blockquote {
  border-left: 3px solid var(--text-seal);
  margin: 16px 0;
  padding: 10px 18px;
  color: var(--text-secondary);
  background: var(--stage-sand);
  border-radius: 0 var(--radius-md) var(--radius-md) 0;
}
.md-table, .bank-answer table {
  border-collapse: collapse;
  width: 100%;
  margin: 16px 0;
  font-size: 13.8px;
}
.md-table th, .bank-answer th {
  background: var(--bg-sidebar);
  color: var(--text-primary);
  text-align: left;
  font-weight: 600;
}
.md-table th, .md-table td, .bank-answer th, .bank-answer td {
  border: 1px solid var(--border-hairline);
  padding: 9px 12px;
}

/* Interactive Counterfactual Sandbox inside Blog Reader */
.interactive-fig {
  margin: 28px 0;
  padding: 22px 24px;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-xl);
}
.interactive-fig-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.interactive-fig pre { margin: 0; }

/* Theme-Adapted Architecture SVG Diagrams inside bank-answer (Zero Raw White Glare in Night Mode!) */
.bank-answer .sdiagram {
  display: block;
  width: 100%;
  height: auto;
  max-width: 880px;
  margin: 18px auto;
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-lg);
  padding: 12px 10px;
}
.bank-answer .sd-layer { fill: var(--bg-paper); stroke: var(--border-hairline); stroke-width: 1.2; }
.bank-answer .sd-l { fill: var(--text-accent); font-size: 15px; font-weight: 700; }
.bank-answer .sd-box, .bank-answer .sd-box2 { fill: var(--bg-surface); stroke: var(--border-strong); stroke-width: 1.2; }
.bank-answer .sd-box-amber { fill: var(--stage-amber); stroke: var(--border-hairline); stroke-width: 1.2; }
.bank-answer .sd-box-rose { fill: var(--badge-seal-bg); stroke: var(--text-seal); stroke-width: 1.2; }
.bank-answer .sd-box-teal { fill: var(--stage-celadon); stroke: var(--text-online); stroke-width: 1.2; }
.bank-answer .sd-t { fill: var(--text-primary); font-size: 13px; font-weight: 600; }
.bank-answer .sd-ts { fill: var(--text-muted); font-size: 10.5px; }
.bank-answer .sd-a { fill: none; stroke: var(--text-accent); stroke-width: 1.6; }
.bank-answer .sd-an { fill: none; stroke: var(--text-muted); stroke-width: 1.2; stroke-dasharray: 4 3; }
.bank-answer .q-no { font: 500 12px/1.4 var(--font-mono); color: var(--text-muted); margin-bottom: 10px; }
.bank-answer .q-meta { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 10px 0 18px; font-size: 12.5px; color: var(--text-muted); }
.bank-answer .tag { display: inline-block; background: var(--bg-paper); border: 1px solid var(--border-hairline); border-radius: 20px; padding: 2px 10px; font-size: 12px; color: var(--text-secondary); }
.bank-answer .company { color: var(--text-seal); font-weight: 600; }
.bank-answer .note { background: var(--stage-sand); border: 1px solid var(--border-hairline); border-left: 3px solid var(--text-seal); border-radius: 0 10px 10px 0; padding: 12px 16px; margin: 14px 0; color: var(--text-primary); }
.bank-answer .block { border: 1px solid var(--border-hairline); border-radius: 12px; padding: 16px 18px; margin: 16px 0; background: var(--bg-surface); }
.bank-answer .badge { display: inline-block; font-size: 12px; font-weight: 700; border-radius: 6px; padding: 3px 10px; margin-bottom: 10px; background: var(--badge-accent-bg); color: var(--text-accent); }
.bank-answer details.qa { position: relative; border: 1px solid var(--border-hairline); border-radius: 10px; margin: 10px 0; background: var(--bg-surface); }
.bank-answer details.qa summary.qu { cursor: pointer; padding: 11px 14px 11px 34px; font-weight: 600; color: var(--text-primary); list-style: none; }
.bank-answer details.qa summary.qu::-webkit-details-marker { display: none; }
.bank-answer details.qa summary.qu::before { content: '▸'; position: absolute; left: 14px; color: var(--text-accent); transition: transform 0.16s ease; }
.bank-answer details.qa[open] summary.qu { border-bottom: 1px solid var(--border-hairline); }
.bank-answer details.qa[open] summary.qu::before { transform: rotate(90deg); }
.bank-answer details.qa .an { padding: 12px 14px; color: var(--text-secondary); }
.bank-answer .terms-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 10px; }
.bank-answer .term-item { background: var(--bg-surface); border: 1px solid var(--border-hairline); border-radius: 10px; padding: 10px 12px; font-size: 13.5px; color: var(--text-secondary); }
.bank-answer .term-item b { display: block; color: var(--text-primary); margin-bottom: 3px; }
.bank-answer .qa-h { display: flex; align-items: baseline; gap: 10px; margin: 26px 0 12px; padding: 10px 14px; background: var(--bg-sidebar); border-left: 3px solid var(--text-accent); border-radius: 0 10px 10px 0; font-size: 15.5px; font-weight: 600; color: var(--text-primary); }
.bank-answer .qa-no { flex-shrink: 0; font: 600 12px/1.4 var(--font-mono); color: var(--text-on-primary); background: var(--bg-cta-primary); border-radius: 5px; padding: 2px 8px; }

.search-form { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 18px; }
.search-form input {
  flex: 1;
  min-width: min(240px, 100%);
  background: var(--bg-surface);
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-sm);
  padding: 10px 14px;
  color: var(--text-primary);
  font: inherit;
}
.search-results { list-style: none; padding: 0; margin: 0; border-top: 1px solid var(--border-hairline); }
.search-results li { padding: 16px 0; border-bottom: 1px solid var(--border-hairline); }
.source-title, .source-language { color: var(--text-muted); font-size: 13px; }

@media (max-width: 1320px) {
  .progress-readout { display: none; }
}
@media (max-width: 1180px) {
  header.site .wrap { flex-wrap: wrap; }
  nav.main { order: 3; flex-basis: 100%; overflow-x: auto; scrollbar-width: none; -ms-overflow-style: none; }
  nav.main::-webkit-scrollbar { display: none; }
}
@media (max-width: 980px) {
  .hero-grid, .roadmap-grid, .grid3 { grid-template-columns: minmax(0, 1fr); }
  article.page.with-toc { grid-template-columns: minmax(0, 1fr); }
  aside.toc { position: static; order: 0; }
  .swiss-row { grid-template-columns: 84px minmax(0, 1fr); }
  .swiss-side { grid-column: 2; align-items: flex-start; flex-direction: row; flex-wrap: wrap; }
}
@media (max-width: 760px) {
  .md-table, .bank-answer table {
    display: block;
    width: 100%;
    max-width: 100%;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: thin;
  }
}
@media (max-width: 640px) {
  .wrap, header.site .wrap { padding-inline: 16px; }
  header.site .wrap { gap: 8px; }
  .nav-actions { flex-wrap: wrap; flex-shrink: 1; min-width: 0; width: 100%; gap: 6px; }
  .nav-actions .btn.sm { padding: 5px 10px; font-size: 11.8px; min-height: 30px; }
  .theme-toggle button { padding: 4px 8px; font-size: 11px; }
  .language-switch { padding: 4px 8px; font-size: 11px; }
  nav.main { order: 3; flex-basis: 100%; min-width: 0; overflow-x: auto; flex-wrap: nowrap; padding-bottom: 2px; scrollbar-width: none; -ms-overflow-style: none; }
  nav.main::-webkit-scrollbar { display: none; }
  nav.main a { white-space: nowrap; }
  .swiss-row { grid-template-columns: minmax(0, 1fr); gap: 10px; }
  .swiss-idx { flex-direction: row; align-items: center; justify-content: space-between; }
  .swiss-side { grid-column: 1; }
  .cp-cta { padding: 24px 20px; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
`;

const PORTAL_RUNTIME_JS = `
(function() {
  const THEME_KEY = 'ib-portal-theme-v3';
  const MASTERY_KEY = 'ib-portal-mastery-v3';
  const root = document.documentElement;

  function applyTheme(mode) {
    const clean = mode === 'night' ? 'night' : 'day';
    root.setAttribute('data-theme', clean);
    document.querySelectorAll('[data-set-theme]').forEach(btn => {
      btn.setAttribute('aria-pressed', String(btn.getAttribute('data-set-theme') === clean));
    });
  }
  applyTheme(root.getAttribute('data-theme') || 'day');

  document.addEventListener('click', (e) => {
    const tBtn = e.target.closest('[data-set-theme]');
    if (tBtn) {
      const next = tBtn.getAttribute('data-set-theme');
      try { localStorage.setItem(THEME_KEY, next); } catch {}
      applyTheme(next);
      return;
    }

    const unveilBtn = e.target.closest('[data-toggle-mask]');
    if (unveilBtn) {
      const qid = unveilBtn.getAttribute('data-toggle-mask');
      const sheet = document.getElementById('rubric-' + qid);
      const hint = document.getElementById('hint-' + qid);
      if (sheet) {
        const opening = sheet.hasAttribute('hidden');
        if (opening) {
          sheet.removeAttribute('hidden');
          if (hint) hint.setAttribute('hidden', '');
          unveilBtn.textContent = unveilBtn.getAttribute('data-hide-label');
        } else {
          sheet.setAttribute('hidden', '');
          if (hint) hint.removeAttribute('hidden');
          unveilBtn.textContent = unveilBtn.getAttribute('data-show-label');
        }
      }
      return;
    }

    const mBtn = e.target.closest('[data-mark-q]');
    if (mBtn) {
      const qid = mBtn.getAttribute('data-mark-q');
      const status = mBtn.getAttribute('data-mark-state');
      const store = readMastery();
      if (store[qid] === status) delete store[qid];
      else store[qid] = status;
      writeMastery(store);
      syncMasteryUI();
      return;
    }

    const fBtn = e.target.closest('[data-filter-cat]');
    if (fBtn) {
      const cat = fBtn.getAttribute('data-filter-cat');
      filterSwissTable(cat);
      return;
    }

    const cfBtn = e.target.closest('[data-cf-tab]');
    if (cfBtn) {
      const mode = cfBtn.getAttribute('data-cf-tab');
      document.querySelectorAll('[data-cf-tab]').forEach(b => b.setAttribute('aria-pressed', String(b === cfBtn)));
      document.querySelectorAll('[data-cf-pane]').forEach(p => {
        if (p.getAttribute('data-cf-pane') === mode) p.removeAttribute('hidden');
        else p.setAttribute('hidden', '');
      });
    }
  });

  function readMastery() {
    try { return JSON.parse(localStorage.getItem(MASTERY_KEY) || '{}') || {}; }
    catch { return {}; }
  }
  function writeMastery(obj) {
    try { localStorage.setItem(MASTERY_KEY, JSON.stringify(obj)); } catch {}
  }

  function syncMasteryUI() {
    const store = readMastery();
    const stageMap = window.__IB_Q_STAGES__ || {};
    const allIds = Object.keys(stageMap);
    const rows = document.querySelectorAll('.swiss-row[data-qid]');
    const stageCounts = { s1: [0, 0], s2: [0, 0], s3: [0, 0] };
    let masteredTotal = 0;

    if (allIds.length > 0) {
      allIds.forEach(qid => {
        const stg = stageMap[qid] || 's1';
        const st = store[qid] || 'none';
        if (stageCounts[stg]) {
          stageCounts[stg][1] += 1;
          if (st === 'mastered') stageCounts[stg][0] += 1;
        }
        if (st === 'mastered') masteredTotal += 1;
      });
    }

    rows.forEach(row => {
      const qid = row.getAttribute('data-qid');
      const st = store[qid] || 'none';
      row.setAttribute('data-mastery', st);

      const pill = row.querySelector('[data-status-badge]');
      if (pill) {
        if (st === 'mastered') {
          pill.hidden = false;
          pill.className = 'badge online';
          pill.textContent = pill.getAttribute('data-lbl-mastered');
        } else if (st === 'retry') {
          pill.hidden = false;
          pill.className = 'badge seal';
          pill.textContent = pill.getAttribute('data-lbl-retry');
        } else {
          pill.hidden = true;
        }
      }
    });

    document.querySelectorAll('[data-mark-q]').forEach(btn => {
      const qid = btn.getAttribute('data-mark-q');
      const targetState = btn.getAttribute('data-mark-state');
      btn.setAttribute('aria-pressed', String((store[qid] || 'none') === targetState));
    });

    const countToDisplay = allIds.length > 0
      ? masteredTotal
      : Object.values(store).filter(v => v === 'mastered').length;
    document.querySelectorAll('[data-mastery-readout]').forEach(el => {
      const tpl = el.getAttribute('data-tpl') || '{done}/64';
      el.textContent = tpl.replace('{done}', String(countToDisplay));
    });

    Object.entries(stageCounts).forEach(([k, [done, tot]]) => {
      const el = document.querySelector('[data-stage-stat="' + k + '"]');
      if (el && tot > 0) {
        el.textContent = (el.getAttribute('data-prefix') || '') + done + ' / ' + tot;
      }
    });

    const activeRetry = document.querySelector('[data-filter-cat="retry"][aria-pressed="true"]');
    if (activeRetry) filterSwissTable('retry');
  }

  function filterSwissTable(cat) {
    document.querySelectorAll('[data-filter-cat]').forEach(b => {
      b.setAttribute('aria-pressed', String(b.getAttribute('data-filter-cat') === cat));
    });
    const wrap = document.querySelector('.ghost-list-wrap');
    const table = wrap?.querySelector('.swiss-table');
    if (!wrap || !table) return;
    const startH = wrap.offsetHeight;
    const store = readMastery();
    let visibleCount = 0;

    table.querySelectorAll('.swiss-row').forEach(row => {
      const rCat = row.getAttribute('data-cat');
      const qid = row.getAttribute('data-qid');
      let show = false;
      if (cat === 'all') show = true;
      else if (cat === 'retry') show = Boolean(qid && store[qid] === 'retry');
      else show = rCat === cat;
      if (show) {
        row.removeAttribute('hidden');
        visibleCount += 1;
      } else {
        row.setAttribute('hidden', '');
      }
    });

    const emptyHint = table.querySelector('.swiss-empty-hint');
    if (emptyHint) {
      if (visibleCount === 0) emptyHint.removeAttribute('hidden');
      else emptyHint.setAttribute('hidden', '');
    }

    const endH = table.offsetHeight;
    if (startH > 0 && Math.abs(startH - endH) > 4 && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      wrap.style.height = startH + 'px';
      void wrap.offsetHeight;
      wrap.style.height = endH + 'px';
      setTimeout(() => { wrap.style.height = ''; }, 250);
    }
  }

  // Sticky hysteresis navbar + reading progress bar
  const header = document.querySelector('header.site');
  const progress = document.querySelector('.reading-progress');
  let lastY = window.scrollY;
  window.addEventListener('scroll', () => {
    const y = window.scrollY;
    if (header) {
      header.setAttribute('data-past-cover', String(y > 56));
      if (y > 220 && y - lastY > 14) header.setAttribute('data-scroll-hidden', 'true');
      else if (lastY - y > 14 || y <= 120) header.setAttribute('data-scroll-hidden', 'false');
    }
    if (progress) {
      const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      progress.style.transform = 'scaleX(' + Math.min(1, Math.max(0, y / max)).toFixed(4) + ')';
    }
    lastY = y;
  }, { passive: true });

  // Interactive Mouse-Tracking -4deg Calibration Magnifier Lens (Atomic Single-Transform Sync)
  const svg = document.getElementById('heroSketchSvg');
  if (svg && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    const clip = document.getElementById('lensClipRect');
    const group = document.getElementById('lensFrameGroup');
    let tx = 156, ty = 64, cx = 156, cy = 64;
    const W = 232, H = 192;

    svg.addEventListener('pointermove', (e) => {
      const ctm = svg.getScreenCTM();
      if (!ctm) return;
      const pt = svg.createSVGPoint();
      pt.x = e.clientX; pt.y = e.clientY;
      const loc = pt.matrixTransform(ctm.inverse());
      tx = Math.max(18, Math.min(522 - W, loc.x - W / 2));
      ty = Math.max(18, Math.min(318 - H, loc.y - H / 2));
    });

    function step() {
      cx += (tx - cx) * 0.22;
      cy += (ty - cy) * 0.22;
      if (Math.abs(tx - cx) > 0.05 || Math.abs(ty - cy) > 0.05) {
        const xf = 'translate(' + cx.toFixed(2) + ' ' + cy.toFixed(2) + ') rotate(-4 116 96)';
        clip?.setAttribute('transform', xf);
        group?.setAttribute('transform', xf);
      }
      requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  syncMasteryUI();
})();
`;

function layout(locale, { page, title, desc, body, activeNav = '', extraHead = '', showReadingBar = false }) {
  const { copy, language, url } = locale;
  const other = language === 'en' ? 'zh-CN' : 'en';
  return `<!doctype html>
<html lang="${language}" data-theme="day">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)} · agent-interview.icu</title>
<meta name="description" content="${esc(desc || copy.defaultDescription)}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="canonical" href="${SITE}${url(page)}">
${LANGUAGES.map(code => `<link rel="alternate" hreflang="${code}" href="${SITE}${localePath(code, page)}">`).join('\n')}
<link rel="alternate" hreflang="x-default" href="${SITE}${localePath('zh-CN', page)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&family=Newsreader:ital,wght@0,400;0,500;1,500&family=Noto+Sans+SC:wght@400;500;700&family=Noto+Serif+SC:wght@400;500;600;700&display=swap" rel="stylesheet">
<script>(function(){try{var s=localStorage.getItem('ib-portal-theme-v3');if(s==='night'||s==='day'){document.documentElement.setAttribute('data-theme',s);}}catch(e){}})();</script>
${extraHead}
<style>${PORTAL_CSS}</style>
</head>
<body>
<div class="paper-grain" aria-hidden="true"></div>
${showReadingBar ? '<div class="reading-progress" aria-hidden="true"></div>' : ''}
<header class="site"><div class="wrap">
  <a class="brand" href="${url('/')}">${SVG_BRAND_PORTAL}<span>${esc(copy.brandName)}<small>${esc(copy.brandTagline)}</small></span></a>
  <nav class="main" aria-label="${esc(copy.navLabel)}">${NAV.map(([name, href]) => `<a href="${url(href)}"${activeNav === href ? ' class="on" aria-current="' + (page === href ? 'page' : 'location') + '"' : ''}>${esc(copy.sections[name])}</a>`).join('')}</nav>
  <div class="nav-actions">
    <span class="progress-readout" data-mastery-readout data-tpl="${esc(copy.localProgressTemplate)}">${esc(fill(copy.localProgressTemplate, { done: '0' }))}</span>
    <div class="theme-toggle" role="group" aria-label="${esc(copy.themeSwitchLabel)}">
      <button type="button" data-set-theme="day" aria-pressed="true">☀ ${esc(copy.themeDayLabel)}</button>
      <button type="button" data-set-theme="night" aria-pressed="false">☾ ${esc(copy.themeNightLabel)}</button>
    </div>
    <a class="language-switch" href="${localePath(other, page)}" lang="${other}" hreflang="${other}" aria-label="${esc(copy.languageSwitch)}">${esc(copy.otherLanguageName)}</a>
    <a class="btn primary sm" href="${copy.funnelUrl}?from=portal_nav" target="_blank" rel="noopener">${esc(copy.funnelCtaShort)}</a>
  </div>
</div></header>
<main>${body}</main>
<footer class="site"><div class="wrap">
  <span>${esc(copy.footerName)}</span>
  <span>${esc(copy.footerLicense)} · <a href="${url('/about/')}">${esc(copy.footerAbout)}</a> · <a href="${FUNNEL_ORIGIN}/" target="_blank" rel="noopener">${esc(copy.footerCredit)}</a></span>
</div></footer>
<script>window.__IB_Q_STAGES__=${JSON.stringify(Object.fromEntries(questions.map(q => [q.id, q.stageKey])))};</script>
<script>${PORTAL_RUNTIME_JS}</script>
</body>
</html>`;
}

const slug = text => esc(text).toLowerCase().replace(/[^\w\u4e00-\u9fa5]+/g, '-');
const stripHtml = text => String(text ?? '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();

function write(filename, content) {
  const path = join(DIST, filename);
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, content, 'utf8');
}

function writePage(locale, page, options) {
  write(locale.url(page).slice(1) + 'index.html', layout(locale, { page, ...options }));
}

function walk(dir) {
  const files = [];
  for (const name of readdirSync(dir).sort()) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) files.push(...walk(path));
    else if (name.endsWith('.md')) files.push(path);
  }
  return files;
}

const docs = walk(CONTENT).map(path => {
  const { meta, body } = parseFrontmatter(readFileSync(path, 'utf8'));
  const rel = relative(CONTENT, path).replace(/\\/g, '/').replace(/\.md$/, '');
  const legacyUrl = '/' + rel + '/';
  const url = legacyUrl.replace(/\/index\/$/, '/');
  const title = meta.title || body.match(/^# (.+)$/m)?.[1]?.trim() || rel;
  const category = meta.category || (rel.includes('/') ? rel.split('/')[0] : 'articles');
  return { meta, body, url, legacyUrl, title, category };
});

/* ---------- Extract 64 Public Questions & Authentic Rubric Checkpoints ---------- */
function extractCheckpoints(question) {
  const pts = [];
  const noteMatch = question.html.match(/<div class="note">([\s\S]*?)<\/div>/);
  if (noteMatch) {
    const cleanNote = stripHtml(noteMatch[1]).replace(/^先说人话[:：]\s*/, '').trim();
    if (cleanNote) pts.push(cleanNote.slice(0, 140) + (cleanNote.length > 140 ? '…' : ''));
  }
  const summaries = [...question.html.matchAll(/<summary[^>]*>([\s\S]*?)<\/summary>/g)]
    .map(m => stripHtml(m[1]).replace(/^Q[:：]\s*/, '').trim())
    .filter(Boolean);
  for (const s of summaries) {
    if (pts.length >= 4) break;
    pts.push('追问得分点：' + s);
  }
  if (pts.length < 3) {
    const bolds = [...question.html.matchAll(/<b>(\d+\.\s*[^<]{4,68})<\/b>/g)].map(m => stripHtml(m[1]));
    for (const b of bolds) {
      if (pts.length >= 4) break;
      pts.push(b);
    }
  }
  if (pts.length === 0 && question.kw) {
    pts.push('关键考察词：' + question.kw);
  }
  return pts.slice(0, 4);
}

function mapFilterBucket(topic) {
  if (['harness', 'infer', 'algo'].includes(topic)) return { cat: 'harness', stage: 's1' };
  if (['rag', 'ctx'].includes(topic)) return { cat: 'rag', stage: 's2' };
  return { cat: 'eval', stage: 's3' };
}

const bank = existsSync(BANK) ? JSON.parse(readFileSync(BANK, 'utf8')).questions : [];
const questions = [];
const seen = new Set();
for (const question of bank) {
  if (questions.length >= PUBLIC_QUESTION_LIMIT) break;
  const key = question.title.slice(0, 18);
  if (seen.has(key)) continue;
  seen.add(key);
  const { cat, stage } = mapFilterBucket(question.topic);
  questions.push({
    ...question,
    num: questions.length + 1,
    url: '/questions/q-' + (questions.length + 1) + '/',
    excerpt: stripHtml(question.html),
    checkpoints: extractCheckpoints(question),
    filterCat: cat,
    stageKey: stage,
  });
}

const pages = [...NAV.map(([, url]) => url), '/', ...docs.map(doc => doc.url), ...questions.map(question => question.url)];
const urls = [...new Set(pages)];
const aliases = new Map(docs.filter(doc => doc.url !== doc.legacyUrl).map(doc => [doc.legacyUrl, doc.url]));

function localLink(href, locale) {
  const match = href.match(/^(\/(?!\/)[^?#]*)(.*)$/);
  if (!match) return href;
  const [, path, rest] = match;
  const canonical = aliases.get(path) || path;
  return urls.includes(canonical) ? locale.url(canonical) + rest : href;
}

const latest = [...docs].sort((a, b) => (b.meta.published_at || '').localeCompare(a.meta.published_at || ''));
const essays = latest.filter(doc => doc.category === 'guides');

function documentView(doc, locale) {
  const translated = locale.copy.articles[doc.url] ?? {};
  return {
    title: translated.title || doc.title,
    description: translated.description || doc.meta.description || '',
  };
}

function articleTags(doc, locale) {
  const tags = Array.isArray(doc.meta.tags) ? doc.meta.tags : [];
  return tags.map(tag => locale.copy.articleTags[tag] || tag);
}

function documentCard(doc, locale, showTags = false) {
  const { copy, url, number } = locale;
  const view = documentView(doc, locale);
  const level = copy.levels[doc.meta.level];
  const tags = showTags ? articleTags(doc, locale) : [];
  const minutes = fill(copy.readingTime, { minutes: number(doc.meta.estimated_reading_minutes || 10) });
  return `<a class="card"${showTags ? ' style="margin-bottom:14px"' : ''} href="${url(doc.url)}">
    <h3>${esc(view.title)}</h3><p>${esc(view.description)}</p>
    <div class="meta">${level ? `<span class="tag lv">${esc(level)}</span>` : ''}<span class="tag">${esc(minutes)}</span>${tags.map(tag => `<span class="tag">#${esc(tag)}</span>`).join('')}</div>
  </a>`;
}

function timeMarkup(value, locale) {
  return `<time datetime="${esc(value)}">${esc(locale.date(value))}</time>`;
}

function sourceLanguageNotice(locale) {
  return locale.language === 'en' ? `<p class="source-language">${esc(locale.copy.sourceLanguage)}</p>` : '';
}

function renderSwissQuestionRow(question, locale, defaultOpen = false) {
  const { copy, url } = locale;
  const topic = copy.questionTopics[question.topic] || question.topic;
  const idxStr = String(question.num).padStart(2, '0');
  const qid = esc(question.id);
  const openAttr = defaultOpen ? '' : ' hidden';
  const hintAttr = defaultOpen ? ' hidden' : '';
  const btnText = defaultOpen ? copy.hideMaskBtn : copy.unveilBtn;

  return `<div class="swiss-row" data-qid="${qid}" data-cat="${question.filterCat}" data-stage="${question.stageKey}">
    <div class="swiss-idx">
      <span class="swiss-no">${idxStr}</span>
      ${question.difficulty >= 4 ? `<span class="badge seal">P0 · ${'★'.repeat(Math.min(5, question.difficulty))}</span>` : `<span class="badge muted">${esc(topic)}</span>`}
      <span class="badge online" data-status-badge data-lbl-mastered="${esc(copy.masteredBadge)}" data-lbl-retry="${esc(copy.retryBadge)}" hidden></span>
    </div>
    <div class="swiss-main">
      <h3><a href="${url(question.url)}" lang="zh-CN">${esc(question.title)}</a></h3>
      <p id="hint-${qid}" class="mask-preview-hint"${hintAttr}>${esc(topic)}${question.company ? ' · ' + esc(question.company) : ''} · ${locale.language === 'en' ? `${question.checkpoints.length} rubric checkpoints masked — formulate a 60s spoken answer before unveiling.` : `${question.checkpoints.length} 个必答得分点已遮罩隐藏，先自己组织 60 秒思路再点击揭开。`}</p>
      <div id="rubric-${qid}" class="rubric-sheet"${openAttr}>
        <div class="rh">${esc(copy.rubricHeading)}</div>
        <ol lang="zh-CN">${question.checkpoints.map(pt => `<li>${esc(pt)}</li>`).join('')}</ol>
        <div class="rubric-toolbar">
          <div class="mastery-btns">
            <button type="button" class="btn sm secondary" data-mark-q="${qid}" data-mark-state="mastered">${esc(copy.markMastered)}</button>
            <button type="button" class="btn sm subtle" data-mark-q="${qid}" data-mark-state="retry">${esc(copy.markRetry)}</button>
          </div>
          <a class="btn sm ghost" href="${url(question.url)}">${esc(copy.readFullBreakdown)}</a>
        </div>
        <div class="funnel-inline">
          <span>${esc(copy.inlineFunnelPrompt)}</span>
          <a class="btn sm primary" href="${FUNNEL_ORIGIN}/?from=portal_q&amp;q=${encodeURIComponent(question.id)}" target="_blank" rel="noopener">${esc(copy.inlineFunnelBtn)}</a>
        </div>
      </div>
    </div>
    <div class="swiss-side">
      <button type="button" class="btn sm secondary" data-toggle-mask="${qid}" data-show-label="${esc(copy.unveilBtn)}" data-hide-label="${esc(copy.hideMaskBtn)}">${esc(btnText)}</button>
    </div>
  </div>`;
}

function renderSwissEssayRow(doc, idx, locale) {
  const { copy, url, number } = locale;
  const view = documentView(doc, locale);
  const minutes = fill(copy.readingTime, { minutes: number(doc.meta.estimated_reading_minutes || 10) });
  return `<div class="swiss-row" data-cat="essays">
    <div class="swiss-idx">
      <span class="swiss-kicker">Essay ${String(idx + 1).padStart(2, '0')}</span>
      <span class="badge muted">${esc(minutes)}</span>
    </div>
    <div class="swiss-main">
      <h3><a href="${url(doc.url)}">${esc(view.title)}</a></h3>
      <p class="swiss-desc">${esc(view.description)}</p>
    </div>
    <div class="swiss-side">
      <a class="btn sm ghost" href="${url(doc.url)}">${esc(copy.readEssay)}</a>
    </div>
  </div>`;
}

function interactiveEvalSandbox(locale) {
  const isEn = locale.language === 'en';
  return `<div class="interactive-fig">
    <div class="interactive-fig-head">
      <span class="badge accent">${isEn ? 'INTERACTIVE FIGURE · COUNTERFACTUAL GATE' : '交互图解 · 点击对比『伪 AI 填空模板』与『反事实真调用门禁』'}</span>
      <div class="filter-pills">
        <button type="button" class="filter-pill" data-cf-tab="gate" aria-pressed="true">${isEn ? '✓ Counterfactual Gate' : '✓ 反事实真调用门禁'}</button>
        <button type="button" class="filter-pill" data-cf-tab="trap" aria-pressed="false">${isEn ? '✕ Fake-AI Template Trap' : '✕ 壳通脑假填空陷阱'}</button>
      </div>
    </div>
    <div data-cf-pane="gate">
      <pre><code># 真调用硬证据 + 跨输入语义差异度 (剥离项目名后重合率必须 < 0.25)
assert res_edge.generation_mode == "llm" and res_edge.tokens_used > 0
assert jaccard_overlap(strip_names(res_edge.questions), strip_names(res_rag.questions)) &lt; 0.25</code></pre>
    </div>
    <div data-cf-pane="trap" hidden>
      <pre><code># 典型伪 AI 反模式：吞掉 llm_adapter，不管什么架构永远返回同一套固定模板 (0 Token 消耗)
def generate_followups(project_name: str, **_kwargs):
    return {"tokens_used": 0, "questions": [f"你在 {project_name} 中遇到的最大挑战是什么？"]}</code></pre>
    </div>
  </div>`;
}

function docPage(doc, locale) {
  const { copy, url, number } = locale;
  const { title, description } = documentView(doc, locale);
  const category = copy.sections[doc.category] || copy.sections.articles;
  const categoryPage = SECTIONS.includes(doc.category) ? '/' + doc.category + '/' : null;
  const heading = doc.meta.title
    ? `<h1>${esc(title)}</h1>${title !== doc.title ? `<p class="source-title" lang="zh-CN">${esc(doc.title)}</p>` : ''}`
    : '';
  const html = renderMd(doc.body, href => localLink(href, locale)).replace(/<h2>(.*?)<\/h2>/g, (_match, text) =>
    `<h2 id="${slug(text.replace(/<[^>]+>/g, ''))}">${text}</h2>`);
  const toc = [...html.matchAll(/<h2 id="([^"]+)">(.*?)<\/h2>/g)]
    .map(([, id, text]) => `<a href="#${id}" lang="zh-CN">${text}</a>`).join('');
  const updated = doc.meta.updated_at || doc.meta.published_at;
  const metadata = [
    esc(category),
    copy.levels[doc.meta.level] && esc(copy.levels[doc.meta.level]),
    esc(fill(copy.estimatedReadingTime, { minutes: number(doc.meta.estimated_reading_minutes || 10) })),
    updated && fill(esc(copy.updated), { date: timeMarkup(updated, locale) }),
    articleTags(doc, locale).map(esc).join(' / '),
  ].filter(Boolean).join(' · ');

  const extraSandbox = (doc.url.includes('eval') || doc.url.includes('hallucination')) ? interactiveEvalSandbox(locale) : '';
  const isEn = locale.language === 'en';
  const targetBucket = (doc.url.includes('eval') || doc.url.includes('hallucination'))
    ? 'eval'
    : (doc.url.includes('rag') || doc.url.includes('memory')) ? 'rag' : 'harness';
  const relatedQs = questions.filter(q => q.filterCat === targetBucket).slice(0, 2);
  const tocRelatedHtml = relatedQs.length > 0
    ? `<div class="toc-rel"><div class="t">${isEn ? 'Masked Self-Test Qs' : '关联遮罩自测题'}</div>${relatedQs.map(q => `<a href="${url(q.url)}" lang="zh-CN">Q${String(q.num).padStart(2, '0')} · ${esc(q.title)}</a>`).join('')}</div>`
    : '';

  const body = `<div class="wrap"><article class="page${toc ? ' with-toc' : ''}">
    ${toc ? `<aside class="toc" aria-label="${esc(copy.toc)}"><div class="t">${esc(copy.toc)}</div>${toc}${tocRelatedHtml}</aside>` : ''}
    <div class="doc">
      ${heading}
      <div class="pmeta">${metadata}</div>
      ${sourceLanguageNotice(locale)}
      <div lang="zh-CN">${html}</div>
      ${extraSandbox}
      <div class="cp-cta" style="margin-top:36px">
        <div class="cp-cta-copy">
          <h2>${esc(copy.careerTitle)}</h2>
          <p>${esc(copy.careerDescription)}</p>
        </div>
        <a class="btn primary" href="${FUNNEL_ORIGIN}/?from=portal_doc" target="_blank" rel="noopener">${esc(copy.aboutInterviewBuddy)}</a>
      </div>
      ${categoryPage ? `<p style="margin-top:24px"><a href="${url(categoryPage)}">${esc(fill(copy.backToSection, { section: category }))}</a></p>` : ''}
    </div>
  </article></div>`;
  writePage(locale, doc.url, {
    title,
    desc: description,
    body,
    activeNav: categoryPage ?? (doc.category === 'about' ? '/about/' : ''),
    showReadingBar: true,
  });
}

function renderHeroArtwork(locale) {
  const { copy } = locale;
  const isEn = locale.language === 'en';
  const rawCaption = isEn
    ? 'raw spoken draft (uncalibrated thought sketch...)'
    : 'raw spoken draft (未经校准的口述草稿线...)';
  const leftSub = isEn ? 'Idempotent Retry ✓' : 'Schema 幂等重试 ✓';
  const midSub = isEn ? 'KV Cache 94% Calibrated' : 'KV Cache 94% 校准';
  const rightSub = isEn ? 'Dual-Judge κ=0.84' : '反事实敏感度 κ=0.84';

  return `<div class="art-stage">
    <svg id="heroSketchSvg" class="hero-sketch-svg" viewBox="0 0 540 340" fill="none" role="img" aria-label="Fountain-pen thought sketch calibrated by an engineering magnifier lens">
      <defs>
        <clipPath id="heroCalibrationClip">
          <rect id="lensClipRect" x="0" y="0" width="232" height="192" rx="14" transform="translate(156 64) rotate(-4 116 96)"/>
        </clipPath>
        <pattern id="heroMmGrid" width="18" height="18" patternUnits="userSpaceOnUse">
          <path d="M 18 0 L 0 0 0 18" fill="none" stroke="var(--lens-grid)" stroke-width="0.9"/>
        </pattern>
      </defs>
      <g opacity="0.9">
        <path d="M58 242 L84 216 M68 248 L96 220 M78 252 L106 224 M90 254 L114 230 M402 98 L428 72 M414 102 L440 76 M426 104 L448 82" stroke="var(--text-muted)" stroke-width="1.1" stroke-linecap="round"/>
        <path class="pen-sketch-path" pathLength="1" d="M 24 232 C 52 174, 36 112, 86 98 C 134 85, 148 158, 114 184 C 80 210, 70 142, 130 124 C 192 106, 174 52, 228 66 C 280 80, 220 178, 184 162 C 150 146, 208 94, 270 116 C 330 138, 300 226, 254 214 C 208 202, 264 142, 334 146 C 402 150, 384 84, 440 96 C 490 106, 468 188, 424 204 C 384 218, 430 258, 514 232" stroke="var(--text-primary)" stroke-width="1.75" stroke-linecap="round"/>
        <path d="M 38 240 C 66 200, 92 230, 134 204 M 368 242 C 398 230, 424 252, 462 232" stroke="var(--text-muted)" stroke-width="1.15" stroke-dasharray="3 4" stroke-linecap="round"/>
        <path d="M 52 58 L 108 42 L 78 80 L 72 65 Z M 72 65 L 108 42" stroke="var(--text-primary)" stroke-width="1.45" stroke-linejoin="round"/>
        <path d="M 24 74 Q 36 68 46 64" stroke="var(--text-muted)" stroke-width="1.2" stroke-dasharray="3 4" stroke-linecap="round"/>
        <text x="26" y="294" fill="var(--text-muted)" font-family="var(--font-editorial)" font-style="italic" font-size="13.5">${esc(rawCaption)}</text>
      </g>
      <g clip-path="url(#heroCalibrationClip)">
        <rect x="-80" y="-80" width="700" height="500" fill="var(--lens-bg)"/>
        <rect x="-80" y="-80" width="700" height="500" fill="url(#heroMmGrid)"/>
        <path d="M 18 160 L 166 160 L 204 110 L 340 110 L 378 160 L 522 160" stroke="var(--text-accent)" stroke-width="2.2" stroke-linejoin="round"/>
        <path d="M 26 160 L 56 206 L 154 206 L 166 160 M 166 160 L 204 206 L 340 206 L 378 160 M 378 160 L 402 110 L 508 110 L 522 160" stroke="var(--text-seal)" stroke-width="1.75" stroke-dasharray="5 3" stroke-linejoin="round"/>
        <rect x="28" y="92" width="136" height="30" rx="6" fill="var(--bg-surface)" stroke="var(--text-accent)" stroke-width="1.35"/>
        <text x="38" y="111" fill="var(--text-primary)" font-family="var(--font-mono)" font-size="10.8" font-weight="600">agent_loop.py:L42</text>
        <rect x="28" y="191" width="136" height="28" rx="6" fill="var(--badge-online-bg)" stroke="var(--text-online)" stroke-width="1.25"/>
        <text x="38" y="209" fill="var(--text-online)" font-family="var(--font-mono)" font-size="10.5" font-weight="600">${esc(leftSub)}</text>
        <rect x="196" y="92" width="144" height="30" rx="6" fill="var(--bg-surface)" stroke="var(--text-accent)" stroke-width="1.4"/>
        <text x="208" y="111" fill="var(--text-primary)" font-family="var(--font-mono)" font-size="11.2" font-weight="600">gateway.py:L88 ✓</text>
        <rect x="196" y="191" width="150" height="28" rx="6" fill="var(--badge-seal-bg)" stroke="var(--text-seal)" stroke-width="1.3"/>
        <text x="206" y="209" fill="var(--text-seal)" font-family="var(--font-mono)" font-size="10.8" font-weight="600">${esc(midSub)}</text>
        <rect x="374" y="92" width="136" height="30" rx="6" fill="var(--bg-surface)" stroke="var(--text-accent)" stroke-width="1.35"/>
        <text x="384" y="111" fill="var(--text-primary)" font-family="var(--font-mono)" font-size="10.8" font-weight="600">eval_gate.py:L119</text>
        <rect x="374" y="191" width="138" height="28" rx="6" fill="var(--badge-seal-bg)" stroke="var(--text-seal)" stroke-width="1.25"/>
        <text x="384" y="209" fill="var(--text-seal)" font-family="var(--font-mono)" font-size="10.5" font-weight="600">${esc(rightSub)}</text>
        <circle cx="166" cy="160" r="4.6" fill="var(--text-online)"/>
        <circle cx="378" cy="160" r="4.6" fill="var(--text-accent)"/>
      </g>
      <g id="lensFrameGroup" transform="translate(156 64) rotate(-4 116 96)">
        <rect id="lensOuterRect" x="0" y="0" width="232" height="192" rx="14" stroke="var(--text-primary)" stroke-width="1.7"/>
        <path id="lensVernierTicks" d="M20 0 V-6 M40 0 V-4 M60 0 V-6 M80 0 V-4 M100 0 V-8 M120 0 V-4 M140 0 V-6 M160 0 V-4 M180 0 V-6 M200 0 V-4" stroke="var(--text-accent)" stroke-width="1.3" stroke-linecap="round"/>
        <text id="lensFollowLabel" x="12" y="179" fill="var(--text-accent)" font-family="var(--font-mono)" font-size="10.8">${esc(copy.lensHint)}</text>
      </g>
    </svg>
    <div class="tape-collage-note">
      <div class="tape-strip" aria-hidden="true"></div>
      <span style="color:var(--text-seal)">●</span> ${esc(copy.tapeNote)}
    </div>
  </div>`;
}

function homePage(locale) {
  const { copy, url, number } = locale;
  const s1Count = questions.filter(q => q.stageKey === 's1').length;
  const s2Count = questions.filter(q => q.stageKey === 's2').length;
  const s3Count = questions.filter(q => q.stageKey === 's3').length;
  const isEn = locale.language === 'en';
  const homeEssays = essays.slice(0, 4);
  const homeHarnessQs = questions.filter(q => q.filterCat === 'harness').slice(0, 5);
  const homeRagQs = questions.filter(q => q.filterCat === 'rag').slice(0, 5);
  const homeEvalQs = questions.filter(q => q.filterCat === 'eval').slice(0, 4);
  const homeQuestions = [...homeRagQs.slice(0, 2), ...homeHarnessQs, ...homeRagQs.slice(2), ...homeEvalQs];
  const emptyRetryText = isEn
    ? 'No questions marked "Needs Retry" yet — unveil any question mask and click "↻ Needs Retry" to queue it here.'
    : '当前暂无标记为「需重练」的题目 — 先揭开任意题目遮罩自测并点击「↻ 加入需重练」即可在此聚焦复盘。';

  const body = `<section class="hero-editorial"><div class="wrap hero-grid">
  <div>
    <p class="kicker">${esc(copy.heroKicker)}</p>
    <h1>${esc(copy.heroLead)}<span class="red-loop-word">${esc(copy.heroAccent)}<svg class="red-loop-svg" viewBox="0 0 210 64" preserveAspectRatio="none" fill="none" aria-hidden="true"><path class="red-pen-stroke" pathLength="1" d="M12 34 C 8 12, 60 5, 112 7 C 166 9, 200 18, 196 35 C 192 52, 138 59, 86 57 C 34 55, 6 44, 15 27 C 23 14, 84 10, 145 13" stroke="var(--text-seal)" stroke-width="1.9" vector-effect="non-scaling-stroke" stroke-linecap="round"/></svg></span>${esc(copy.heroTail)}</h1>
    <div class="mentor-note-row">
      ${SVG_CARVED_SEAL(isEn ? 'CODE' : '代码', isEn ? 'PROOF' : '实证')}
      <div class="mentor-note-copy">
        <svg width="210" height="12" viewBox="0 0 220 14" fill="none" aria-hidden="true"><path class="red-pen-stroke" pathLength="1" d="M3 9 C 42 3, 98 11, 152 5 C 182 2, 204 8, 217 6 M 18 12 C 74 7, 148 12, 206 9" stroke="var(--text-seal)" stroke-width="1.65" stroke-linecap="round"/></svg>
        <span>✒ ${esc(copy.heroRedNote)}</span>
      </div>
    </div>
    <p class="hero-lead">${esc(copy.heroDescription)}</p>
    <div class="cta-row">
      <a class="btn primary" href="#self-test-directory">${esc(copy.startPath)} <span class="arr">↓</span></a>
      <a class="btn secondary" href="${url('/paths/ai-agent-engineer-0-1/')}">${esc(copy.browseGuides)}</a>
    </div>
    <div class="hero-stats">
      <span>${esc(copy.heroStat1)}</span>
      <span>${esc(copy.heroStat2)}</span>
      <span class="seal-stat">${esc(copy.heroStat3)}</span>
    </div>
  </div>
  ${renderHeroArtwork(locale)}
</div></section>

<div class="wrap">
  <section class="block" id="roadmap-strip">
    <div class="sec-head">
      <h2>${esc(copy.roadmapTitle)}</h2>
      <span class="sec-sub">${esc(copy.roadmapSub)}</span>
    </div>
    <div class="roadmap-grid">
      <a class="stage-card s1" href="${url('/paths/ai-agent-engineer-0-1/')}">
        <div>
          <div class="stage-top"><span class="stage-tag">STAGE 01</span>${SVG_DOODLE_NOTEBOOK}</div>
          <h3>${esc(copy.stage1Title)}</h3>
          <p>${esc(copy.stage1Body)}</p>
        </div>
        <span class="stage-foot" data-stage-stat="s1" data-prefix="${isEn ? s1Count + ' Qs · Mastered ' : s1Count + ' 道核心题 · 本地已掌握 '}">${isEn ? `${s1Count} Qs · Mastered 0 / ${s1Count}` : `${s1Count} 道核心题 · 本地已掌握 0 / ${s1Count}`}</span>
      </a>
      <a class="stage-card s2" href="${url('/guides/rag-recall-debug/')}">
        <div>
          <div class="stage-top"><span class="stage-tag">STAGE 02</span>${SVG_DOODLE_KEY}</div>
          <h3>${esc(copy.stage2Title)}</h3>
          <p>${esc(copy.stage2Body)}</p>
        </div>
        <span class="stage-foot" data-stage-stat="s2" data-prefix="${isEn ? s2Count + ' Qs · Mastered ' : s2Count + ' 道核心题 · 本地已掌握 '}">${isEn ? `${s2Count} Qs · Mastered 0 / ${s2Count}` : `${s2Count} 道核心题 · 本地已掌握 0 / ${s2Count}`}</span>
      </a>
      <a class="stage-card s3" href="${url('/guides/anti-fake-ai-eval/')}">
        <div>
          <div class="stage-top"><span class="stage-tag">STAGE 03</span>${SVG_DOODLE_FORK}</div>
          <h3>${esc(copy.stage3Title)}</h3>
          <p>${esc(copy.stage3Body)}</p>
        </div>
        <span class="stage-foot" data-stage-stat="s3" data-prefix="${isEn ? s3Count + ' Qs · Mastered ' : s3Count + ' 道核心题 · 本地已掌握 '}">${isEn ? `${s3Count} Qs · Mastered 0 / ${s3Count}` : `${s3Count} 道核心题 · 本地已掌握 0 / ${s3Count}`}</span>
      </a>
    </div>
  </section>

  <section class="block" id="self-test-directory">
    <div class="sec-head">
      <h2>${esc(copy.directoryTitle)}</h2>
      <div class="filter-pills" role="toolbar" aria-label="Category filter">
        <button type="button" class="filter-pill" data-filter-cat="all" aria-pressed="true">${esc(copy.filterAll)} (${number(homeQuestions.length + homeEssays.length)})</button>
        <button type="button" class="filter-pill" data-filter-cat="harness" aria-pressed="false">${esc(copy.filterHarness)} (${number(homeHarnessQs.length)})</button>
        <button type="button" class="filter-pill" data-filter-cat="rag" aria-pressed="false">${esc(copy.filterRag)} (${number(homeRagQs.length)})</button>
        <button type="button" class="filter-pill" data-filter-cat="eval" aria-pressed="false">${esc(copy.filterEval)} (${number(homeEvalQs.length)})</button>
        <button type="button" class="filter-pill" data-filter-cat="essays" aria-pressed="false">${esc(copy.filterEssays)} (${number(homeEssays.length)})</button>
        <button type="button" class="filter-pill" data-filter-cat="retry" aria-pressed="false">${esc(copy.filterRetry)}</button>
      </div>
    </div>
    <div class="ghost-list-wrap">
      <div class="swiss-table">
        ${homeEssays.map((doc, idx) => renderSwissEssayRow(doc, idx, locale)).join('\n')}
        ${homeQuestions.map((q, idx) => renderSwissQuestionRow(q, locale, idx === 0)).join('\n')}
        <div class="swiss-empty-hint" hidden>${esc(emptyRetryText)}</div>
      </div>
    </div>
    <p style="margin-top:22px"><a class="btn secondary" href="${url('/questions/')}">${isEn ? `Browse All ${questions.length} Self-Test Questions →` : `进入完整 64 题遮罩自测题库 →`}</a></p>
  </section>

  <section class="block">
    <div class="sec-head">
      <h2>${esc(copy.featured)}</h2>
      <a class="btn sm ghost" href="${url('/guides/')}">${esc(copy.readEssay)}</a>
    </div>
    <div class="grid3">${essays.slice(0, 6).map(doc => documentCard(doc, locale)).join('')}</div>
  </section>

  <section class="block">
    <div class="cp-cta">
      <div class="cp-cta-copy">
        <h2>${esc(copy.careerTitle)}</h2>
        <p>${esc(copy.careerDescription)}</p>
      </div>
      <a class="btn primary" href="${FUNNEL_ORIGIN}/?from=portal_footer" target="_blank" rel="noopener">${esc(copy.aboutInterviewBuddy)}</a>
    </div>
  </section>
</div>`;
  writePage(locale, '/', { title: copy.sections.home, desc: copy.homeDescription, body, activeNav: '/' });
}

function sectionPage(category, locale) {
  const { copy } = locale;
  const page = '/' + category + '/';
  const title = copy.sections[category];
  const desc = copy.sectionDescriptions[category];
  const items = docs.filter(doc => doc.category === category);
  const body = `<div class="wrap"><div class="list-head"><p class="kicker">agent-interview.icu · ${esc(category.toUpperCase())}</p><h1>${esc(title)}</h1><p>${esc(desc)}</p></div>
  <section class="block"><div class="swiss-table">${items.map((doc, idx) => renderSwissEssayRow(doc, idx, locale)).join('\n')}</div></section></div>`;
  writePage(locale, page, { title, desc, body, activeNav: page });
}

function questionDifficulty(question, locale) {
  const count = Math.min(5, question.difficulty || 3);
  return `<span aria-label="${esc(fill(locale.copy.difficulty, { count: locale.number(count) }))}">${'★'.repeat(count)}</span>`;
}

function questionPages(locale) {
  const { copy, url, number } = locale;
  const topicName = question => copy.questionTopics[question.topic] || question.topic;
  const s1Count = questions.filter(q => q.stageKey === 's1').length;
  const s2Count = questions.filter(q => q.stageKey === 's2').length;
  const s3Count = questions.filter(q => q.stageKey === 's3').length;

  const title = copy.sections.questions;
  const count = fill(copy.publicQuestionCount, { count: number(questions.length), total: number(bank.length) });
  const body = `<div class="wrap">
    <div class="list-head">
      <p class="kicker">Frosted Xuan-Paper Self-Test Bank · localStorage Mastery</p>
      <h1>${esc(title)}</h1>
      <p>${esc(count)}</p>
    </div>
    <section class="block">
      <div class="sec-head" style="margin-bottom:18px">
        <div class="filter-pills" role="toolbar" aria-label="Question category filter">
          <button type="button" class="filter-pill" data-filter-cat="all" aria-pressed="true">${esc(copy.filterAll)} (${number(questions.length)})</button>
          <button type="button" class="filter-pill" data-filter-cat="harness" aria-pressed="false">${esc(copy.filterHarness)} (${number(s1Count)})</button>
          <button type="button" class="filter-pill" data-filter-cat="rag" aria-pressed="false">${esc(copy.filterRag)} (${number(s2Count)})</button>
          <button type="button" class="filter-pill" data-filter-cat="eval" aria-pressed="false">${esc(copy.filterEval)} (${number(s3Count)})</button>
          <button type="button" class="filter-pill" data-filter-cat="retry" aria-pressed="false">${esc(copy.filterRetry)}</button>
        </div>
      </div>
      <div class="ghost-list-wrap">
        <div class="swiss-table">
          ${questions.map((q, idx) => renderSwissQuestionRow(q, locale, idx === 0)).join('\n')}
          <div class="swiss-empty-hint" hidden>${esc(locale.language === 'en' ? 'No questions marked "Needs Retry" yet — unveil any question mask and click "↻ Needs Retry" to queue it here.' : '当前暂无标记为「需重练」的题目 — 先揭开任意题目遮罩自测并点击「↻ 加入需重练」即可在此聚焦复盘。')}</div>
        </div>
      </div>
    </section>
  </div>`;
  writePage(locale, '/questions/', { title, desc: copy.questionListDescription, body, activeNav: '/questions/' });

  questions.forEach((question, i) => {
    const topic = topicName(question);
    const qid = esc(question.id);
    const body = `<div class="wrap"><article class="page"><div class="doc">
      <h1 lang="zh-CN">${esc(question.title)}</h1>
      <div class="pmeta">${esc(copy.sections.questions)} · ${esc(topic)} · ${questionDifficulty(question, locale)}${question.company ? ' · ' + esc(question.company) : ''}</div>
      ${sourceLanguageNotice(locale)}
      <div class="funnel-inline" style="margin-bottom:22px">
        <div class="mastery-btns">
          <button type="button" class="btn sm secondary" data-mark-q="${qid}" data-mark-state="mastered">${esc(copy.markMastered)}</button>
          <button type="button" class="btn sm subtle" data-mark-q="${qid}" data-mark-state="retry">${esc(copy.markRetry)}</button>
        </div>
        <a class="btn sm primary" href="${FUNNEL_ORIGIN}/?from=portal_q_detail&amp;q=${encodeURIComponent(question.id)}" target="_blank" rel="noopener">${esc(copy.inlineFunnelBtn)}</a>
      </div>
      <div class="bank-answer" lang="zh-CN">${SD_MARKER_DEFS}${transformAnswer(question.html)}</div>
      <p style="margin-top:26px"><a href="${url('/questions/')}">${esc(copy.backToQuestions)}</a></p>
    </div></article></div>`;
    writePage(locale, question.url, {
      title: fill(copy.questionTitle, { number: number(i + 1), title: question.title }),
      desc: fill(copy.questionDescription, { number: number(i + 1), topic }),
      body,
      activeNav: '/questions/',
      showReadingBar: true,
    });
  });
}

function searchIndex(locale) {
  const { copy, url, language } = locale;
  return [
    ...docs.map(doc => {
      const view = documentView(doc, locale);
      const tags = Array.isArray(doc.meta.tags) ? doc.meta.tags : [];
      return {
        t: view.title, d: view.description, u: url(doc.url), c: doc.category,
        k: [doc.title, doc.meta.description, ...tags, ...articleTags(doc, locale), stripHtml(renderMd(doc.body, href => href))].filter(Boolean).join(' '),
        l: view.title === doc.title ? 'zh-CN' : language,
      };
    }),
    ...questions.map(question => ({
      t: question.title, d: question.excerpt.slice(0, 80), u: url(question.url), c: 'questions',
      k: [question.excerpt, question.company, copy.questionTopics[question.topic], question.topic].filter(Boolean).join(' '),
      l: 'zh-CN',
    })),
  ];
}

function searchPage(locale) {
  const { copy, url, language } = locale;
  const config = JSON.stringify({
    language, index: url('/search.json'), categories: copy.sections, loading: copy.searchLoading,
    empty: copy.searchNoResults, one: copy.searchOneResult, many: copy.searchManyResults, unavailable: copy.searchUnavailable,
  }).replace(/</g, '\\u003c');
  const body = `<div class="wrap"><div class="list-head"><p class="kicker">Instant Local Full-Text Index</p><h1>${esc(copy.sections.search)}</h1>
    <p>${esc(copy.searchDescription)}</p>
    <form class="search-form" action="${url('/search/')}" role="search">
      <input name="q" type="search" required aria-label="${esc(copy.searchLabel)}" placeholder="${esc(copy.searchPlaceholder)}">
      <button class="btn primary">${esc(copy.searchAction)}</button>
    </form>
  </div>
  <section class="block">
    <p id="search-status" role="status">${esc(copy.searchPrompt)}</p>
    <ul id="search-results" class="search-results"></ul>
  </section>
</div>
<script type="module">
const settings = ${config};
const search = new URLSearchParams(location.search);
const query = search.get('q')?.trim() || '';
const status = document.querySelector('#search-status');
if (query) {
  document.querySelector('input[name="q"]').value = query;
  document.querySelector('.language-switch').search = '?' + new URLSearchParams({ q: query });
  status.textContent = settings.loading;
  try {
    const response = await fetch(settings.index);
    if (!response.ok) throw new Error('Search index unavailable');
    const terms = query.toLocaleLowerCase(settings.language).split(/\\s+/);
    const rows = (await response.json()).filter(row => {
      const text = [row.t, row.d, settings.categories[row.c], row.k].join(' ').toLocaleLowerCase(settings.language);
      return terms.every(term => text.includes(term));
    });
    if (rows.length) {
      const label = rows.length === 1 ? settings.one : settings.many;
      status.textContent = label.replace('{count}', new Intl.NumberFormat(settings.language).format(rows.length));
    } else {
      status.textContent = settings.empty.replace('{query}', () => query);
    }
    const fragment = document.createDocumentFragment();
    for (const row of rows) {
      const item = document.createElement('li');
      const link = document.createElement('a');
      link.href = row.u;
      link.lang = row.l;
      link.style.fontFamily = 'var(--font-serif)';
      link.style.fontSize = '18px';
      link.textContent = row.t;
      const category = document.createElement('small');
      category.style.fontFamily = 'var(--font-mono)';
      category.style.color = 'var(--text-muted)';
      category.textContent = ' · ' + (settings.categories[row.c] || settings.categories.articles);
      const description = document.createElement('div');
      if (row.c === 'questions') description.lang = 'zh-CN';
      description.style.color = 'var(--text-secondary)';
      description.style.fontSize = '13.5px';
      description.style.marginTop = '4px';
      description.textContent = row.d;
      item.append(link, category, description);
      fragment.append(item);
    }
    document.querySelector('#search-results').replaceChildren(fragment);
  } catch {
    status.textContent = settings.unavailable;
  }
}
</script>`;
  writePage(locale, '/search/', { title: copy.sections.search, desc: copy.searchDescription, body, activeNav: '/search/' });
  write(url('/search.json').slice(1), JSON.stringify(searchIndex(locale)));
}

for (const language of LANGUAGES) {
  const locale = loadLocale(language);
  homePage(locale);
  for (const category of SECTIONS) sectionPage(category, locale);
  for (const doc of docs) docPage(doc, locale);
  questionPages(locale);
  searchPage(locale);
  for (const [legacy, canonical] of aliases) {
    const title = documentView(docs.find(doc => doc.url === canonical), locale).title;
    const target = locale.url(canonical);
    write(locale.url(legacy).slice(1) + 'index.html', layout(locale, {
      page: canonical, title, extraHead: `<meta http-equiv="refresh" content="0; url=${target}">`,
      body: `<div class="wrap"><a href="${target}">${esc(title)}</a></div>`,
    }));
  }
}

write('sitemap.xml', `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">
${urls.flatMap(page => LANGUAGES.map(language => `  <url>
    <loc>${esc(SITE + localePath(language, page))}</loc>
    ${LANGUAGES.map(code => `<xhtml:link rel="alternate" hreflang="${code}" href="${esc(SITE + localePath(code, page))}"/>`).join('\n    ')}
  </url>`)).join('\n')}
</urlset>
`);
write('robots.txt', `User-agent: *\nAllow: /\nSitemap: ${SITE}/sitemap.xml\n`);
write('favicon.svg', `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32" fill="none">
  <rect width="32" height="32" rx="7" fill="#F6F3EC"/>
  <rect x="3" y="3" width="26" height="26" rx="6" stroke="#1C1A17" stroke-width="1.8"/>
  <path d="M9 22.5C11.8 15.5 15.2 11 23 9.5" stroke="#1C1A17" stroke-width="1.8" stroke-linecap="round"/>
  <circle cx="23" cy="9.5" r="2.8" fill="#A8382B"/>
  <circle cx="9" cy="22.5" r="2.2" stroke="#2A5568" stroke-width="1.6"/>
</svg>`);

console.log(`[portal] ${urls.length} pages per language, ${docs.length} articles and ${questions.length} public questions → ${DIST}`);
