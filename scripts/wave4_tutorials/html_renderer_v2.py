#!/usr/bin/env python3
"""Reusable offline HTML tutorial + Markdown study-guide renderer & validator for `tech-tutor` v2.

Features:
- 5-step human cognitive progression:
  1) Pain Scene (concrete failure + system position + dark/light adaptive inline SVG + plain glossary)
  2) Design & Trade-offs (1 crisp analogy + numbered mechanism + alternatives trade-off table)
  3) Side-by-Side Real Code Walkthrough (optional old-vs-new bug diff + 2-column code & line annotations)
  4) Multi-Turn Interview Combat (natural project hook + 2-round interviewer Q1->A1->Q2->A2 chains + 1-click self-test mask)
  5) Honest Boundaries (anti-overclaiming checklist)
- Dark-mode by default (`data-theme="dark"`), instant light/dark toggle persisted across `file://` via
  `localStorage` + `window.name` fallback.
- 100% offline zero external dependencies.
"""
from __future__ import annotations

from collections import OrderedDict
from html import escape
from pathlib import Path
import re

THEME_BOOT_SCRIPT = """<script>
(function () {
  var KEY = 'cp-docs-theme';
  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) {}
  if (saved !== 'dark' && saved !== 'light' && typeof window.name === 'string') {
    var m = window.name.match(/(?:^|;)cp-docs-theme=(dark|light)/);
    if (m) saved = m[1];
  }
  var theme = (saved === 'light' || saved === 'dark') ? saved : 'dark';
  document.documentElement.setAttribute('data-theme', theme);
})();
</script>"""

PAGE_INTERACTION_SCRIPT = """<script>
(function () {
  var KEY = 'cp-docs-theme';
  var QUIZ_KEY = 'cp-docs-quiz';
  var root = document.documentElement;
  var themeBtn = document.getElementById('themeToggle');
  var quizBtn = document.getElementById('quizToggle');

  function persistWindowName(k, v) {
    try {
      var parts = (window.name || '').split(';').filter(Boolean).filter(function (p) {
        return p.indexOf(k + '=') !== 0;
      });
      parts.push(k + '=' + v);
      window.name = parts.join(';');
    } catch (e) {}
  }

  function readWindowName(k) {
    try {
      var m = (window.name || '').match(new RegExp('(?:^|;)' + k + '=([^;]+)'));
      return m ? m[1] : null;
    } catch (e) { return null; }
  }

  function syncThemeBtn(theme) {
    if (!themeBtn) return;
    var isDark = theme === 'dark';
    themeBtn.textContent = isDark ? '☀️ 日间模式' : '🌙 夜间模式';
    themeBtn.setAttribute('aria-pressed', String(isDark));
  }

  function applyTheme(theme, save) {
    root.setAttribute('data-theme', theme);
    syncThemeBtn(theme);
    if (save) {
      try { localStorage.setItem(KEY, theme); } catch (e) {}
      persistWindowName(KEY, theme);
    }
  }

  syncThemeBtn(root.getAttribute('data-theme') || 'dark');
  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      applyTheme(next, true);
    });
  }

  function applyQuiz(enabled, save) {
    if (enabled) {
      document.body.classList.add('quiz-mode');
      document.querySelectorAll('.combat-ans').forEach(function (el) {
        el.classList.remove('revealed');
      });
    } else {
      document.body.classList.remove('quiz-mode');
    }
    if (quizBtn) {
      quizBtn.textContent = enabled ? '👁️ 退出自测（显示答案）' : '🎯 面试自测模式';
      quizBtn.setAttribute('aria-pressed', String(enabled));
      quizBtn.classList.toggle('active-pill', enabled);
    }
    if (save) {
      var val = enabled ? '1' : '0';
      try { localStorage.setItem(QUIZ_KEY, val); } catch (e) {}
      persistWindowName(QUIZ_KEY, val);
    }
  }

  if (quizBtn) {
    var savedQuiz = null;
    try { savedQuiz = localStorage.getItem(QUIZ_KEY); } catch (e) {}
    if (savedQuiz !== '1' && savedQuiz !== '0') savedQuiz = readWindowName(QUIZ_KEY);
    applyQuiz(savedQuiz === '1', false);
    quizBtn.addEventListener('click', function () {
      applyQuiz(!document.body.classList.contains('quiz-mode'), true);
    });
  }

  document.querySelectorAll('.combat-ans').forEach(function (el) {
    el.addEventListener('click', function () {
      if (document.body.classList.contains('quiz-mode')) {
        el.classList.toggle('revealed');
      }
    });
  });
})();
</script>"""

STYLE = """
:root {
  color-scheme: light;
  --bg: #f4f6fb;
  --paper: #ffffff;
  --surface: #f8fafd;
  --surface-2: #eef3fa;
  --ink: #152238;
  --ink-soft: #334155;
  --muted: #5b6b82;
  --line: #d8e2f0;
  --brand: #0d7a5f;
  --brand-soft: #e6f6f1;
  --accent: #1d4ed8;
  --accent-soft: #eaf1ff;
  --warm: #b45309;
  --warm-soft: #fff7e6;
  --rose: #be123c;
  --rose-soft: #fff1f3;
  --purple: #6d28d9;
  --purple-soft: #f3effe;
  --code-bg: #0f172a;
  --code-ink: #e2e8f0;
  --inline-code-bg: #e8eef6;
  --inline-code-ink: #0f172a;
  --hero-bg: linear-gradient(135deg, #103a37 0%, #134e4a 48%, #1e3a5f 100%);
  --shadow: 0 4px 14px rgba(15, 23, 42, 0.05);
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg: #0b1120;
  --paper: #121a2b;
  --surface: #172236;
  --surface-2: #1e2c45;
  --ink: #e5edf8;
  --ink-soft: #cbd5e1;
  --muted: #93a4bd;
  --line: #263550;
  --brand: #34d399;
  --brand-soft: #0f2e28;
  --accent: #60a5fa;
  --accent-soft: #17284a;
  --warm: #fbbf24;
  --warm-soft: #2c200b;
  --rose: #fb7185;
  --rose-soft: #311320;
  --purple: #a78bfa;
  --purple-soft: #22183f;
  --code-bg: #070d19;
  --code-ink: #e2e8f0;
  --inline-code-bg: #1e2c45;
  --inline-code-ink: #93c5fd;
  --hero-bg: linear-gradient(135deg, #0d2e2b 0%, #123842 50%, #172544 100%);
  --shadow: 0 8px 24px rgba(2, 6, 23, 0.35);
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 16.5px/1.78 -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", "Segoe UI", sans-serif;
}
main { max-width: 1120px; margin: 0 auto; padding: 20px 20px 88px; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.topnav {
  position: sticky; top: 0; z-index: 20;
  display: flex; flex-wrap: wrap; gap: 8px; align-items: center;
  padding: 10px 0; margin-bottom: 16px;
  background: color-mix(in srgb, var(--bg) 90%, transparent);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--line);
  font-size: 14px;
}
.topnav .spacer { flex: 1; }
.pill {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 6px 13px; border-radius: 999px;
  background: var(--paper); border: 1px solid var(--line);
  color: var(--ink); font-weight: 600; cursor: pointer; font-size: 13.5px;
  font-family: inherit;
}
.pill:hover { border-color: var(--brand); color: var(--brand); text-decoration: none; }
.pill.active-pill { border-color: var(--warm); background: var(--warm-soft); color: var(--warm); }
header.hero {
  background: var(--hero-bg);
  color: #f8fafc; padding: 30px 32px 28px; border-radius: 18px;
  box-shadow: var(--shadow); border: 1px solid rgba(255,255,255,0.1);
}
header.hero .eyebrow {
  display: inline-flex; flex-wrap: wrap; gap: 8px; align-items: center;
  background: rgba(255,255,255,0.14);
  padding: 4px 12px; border-radius: 999px; font-size: 13px; font-weight: 600;
}
header.hero h1 {
  font-size: clamp(23px, 3vw, 31px); line-height: 1.35; margin: 12px 0 10px;
}
.summary-box {
  background: rgba(15, 23, 42, 0.28); border: 1px solid rgba(255,255,255,0.22);
  border-radius: 12px; padding: 13px 16px; margin-top: 10px; font-size: 15.5px; line-height: 1.68;
}
.summary-box b { color: #fde68a; }
section.block {
  background: var(--paper); border: 1px solid var(--line);
  border-radius: 16px; padding: 24px 26px; margin: 18px 0;
  box-shadow: var(--shadow);
}
section.block h2 {
  display: flex; align-items: center; gap: 10px;
  font-size: 20px; margin: 0 0 14px; padding-bottom: 10px;
  border-bottom: 1px solid var(--line); color: var(--ink);
}
.step-num {
  display: inline-flex; align-items: center; justify-content: center;
  width: 28px; height: 28px; border-radius: 8px;
  background: var(--brand-soft); color: var(--brand); font-size: 14px; font-weight: 800;
}
section.block h3 { font-size: 16.5px; margin: 18px 0 8px; color: var(--brand); }
p { margin: 9px 0; color: var(--ink-soft); }
code {
  font: 13.5px/1.55 Consolas, "SFMono-Regular", Menlo, monospace;
  background: var(--inline-code-bg); color: var(--inline-code-ink);
  padding: 1px 6px; border-radius: 5px;
}
pre {
  background: var(--code-bg); color: var(--code-ink); padding: 14px 16px;
  border-radius: 10px; overflow-x: auto; font: 13.2px/1.6 Consolas, "SFMono-Regular", Menlo, monospace;
  margin: 0; border: 1px solid var(--line); white-space: pre;
}
pre code { background: none; color: inherit; padding: 0; font-size: inherit; }
.pain-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 12px; margin-bottom: 14px;
}
.pain-card {
  background: var(--surface); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px;
}
.pain-card.bad { border-left: 4px solid var(--rose); }
.pain-card.pos { border-left: 4px solid var(--accent); }
.pain-card .label { font-size: 13px; font-weight: 700; margin-bottom: 4px; color: var(--ink); }
.diagram-box {
  background: var(--surface); border: 1px solid var(--line); border-radius: 12px;
  padding: 16px; margin: 14px 0; overflow-x: auto; text-align: center;
}
.diagram-box svg { max-width: 100%; height: auto; }
.diagram-caption { font-size: 13.5px; color: var(--muted); margin-top: 8px; }
.jargon-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; margin-top: 10px;
}
.jargon-card {
  background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 11px 14px; font-size: 14.5px;
}
.jargon-card b { display: block; color: var(--accent); font-size: 14.5px; margin-bottom: 3px; }
.analogy-box {
  background: var(--warm-soft); border: 1px solid color-mix(in srgb, var(--warm) 35%, var(--line));
  border-radius: 12px; padding: 13px 16px; margin-bottom: 14px; color: var(--ink);
}
.mech-list { margin: 8px 0 16px; padding-left: 20px; color: var(--ink-soft); }
.mech-list li { margin-bottom: 6px; }
.table-wrap { overflow-x: auto; margin-top: 10px; }
table.tradeoff { width: 100%; border-collapse: collapse; font-size: 14.5px; min-width: 540px; }
table.tradeoff th, table.tradeoff td {
  border: 1px solid var(--line); padding: 10px 13px; text-align: left; vertical-align: top;
}
table.tradeoff th { background: var(--surface-2); color: var(--ink); font-weight: 700; }
table.tradeoff td { background: var(--surface); color: var(--ink-soft); }
.diff-pair {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; margin: 12px 0 18px;
}
.diff-box { border-radius: 12px; padding: 12px 14px; border: 1px solid var(--line); background: var(--surface); }
.diff-box.bad { border-top: 3px solid var(--rose); }
.diff-box.good { border-top: 3px solid var(--brand); }
.diff-box .diff-tag { font-size: 13px; font-weight: 700; margin-bottom: 8px; display: block; }
.diff-box.bad .diff-tag { color: var(--rose); }
.diff-box.good .diff-tag { color: var(--brand); }
.walk-step {
  border: 1px solid var(--line); border-radius: 13px; background: var(--surface);
  padding: 16px 18px; margin: 14px 0;
}
.walk-head {
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 8px;
  margin-bottom: 8px;
}
.walk-head h3 { margin: 0; font-size: 16px; color: var(--ink); }
.file-loc {
  font: 12.5px/1.4 Consolas, monospace; color: var(--accent);
  background: var(--accent-soft); padding: 3px 9px; border-radius: 6px;
}
.walk-grid {
  display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 14px; align-items: start; margin-top: 10px;
}
.annot-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.annot-list li {
  background: var(--paper); border: 1px solid var(--line); border-left: 3px solid var(--brand);
  border-radius: 8px; padding: 9px 12px; font-size: 14.2px; line-height: 1.62; color: var(--ink-soft);
}
.annot-list li .line-ref {
  display: block; font: 700 12.5px/1.4 Consolas, monospace; color: var(--brand); margin-bottom: 3px;
}
.hook-box {
  background: linear-gradient(135deg, var(--brand-soft) 0%, var(--accent-soft) 100%);
  border: 1px solid color-mix(in srgb, var(--brand) 40%, var(--line));
  border-radius: 13px; padding: 15px 18px; margin-bottom: 16px; color: var(--ink);
}
.hook-box .hook-label { font-size: 13px; font-weight: 800; color: var(--brand); margin-bottom: 6px; display: block; }
.chain-card {
  border: 1px solid var(--line); border-radius: 13px; background: var(--surface);
  padding: 16px 18px; margin: 14px 0;
}
.chain-title {
  font-size: 14px; font-weight: 800; color: var(--purple);
  background: var(--purple-soft); display: inline-block; padding: 3px 10px; border-radius: 999px; margin-bottom: 10px;
}
.turn-q {
  font-weight: 700; color: var(--ink); margin: 10px 0 4px; font-size: 15.5px;
}
.turn-intent { font-size: 13px; color: var(--muted); margin: 0 0 8px; }
.combat-ans {
  background: var(--paper); border: 1px solid var(--line); border-left: 3px solid var(--accent);
  border-radius: 9px; padding: 11px 14px; margin-bottom: 12px; font-size: 15px; color: var(--ink-soft);
  position: relative; transition: filter 0.15s;
}
.combat-ans.followup-ans { border-left-color: var(--purple); margin-bottom: 0; }
body.quiz-mode .combat-ans:not(.revealed) {
  cursor: pointer; user-select: none;
}
body.quiz-mode .combat-ans:not(.revealed) > .ans-body {
  filter: blur(7px); opacity: 0.35; pointer-events: none;
}
body.quiz-mode .combat-ans:not(.revealed)::after {
  content: "🎯 自测遮罩中 · 先自己开口答，再点击此处核对参考接招";
  position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
  font-size: 13.5px; font-weight: 700; color: var(--warm);
  background: color-mix(in srgb, var(--paper) 55%, transparent); border-radius: 9px;
}
.boundary-list {
  background: var(--rose-soft); border-left: 4px solid var(--rose);
  border-radius: 0 12px 12px 0; padding: 13px 18px 13px 34px; margin: 0; color: var(--ink); font-size: 14.8px;
}
.boundary-list li { margin-bottom: 6px; }
.boundary-list li:last-child { margin-bottom: 0; }
.pager { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-top: 24px; }
footer { margin-top: 38px; text-align: center; color: var(--muted); font-size: 13px; }

/* Adaptive SVG light/dark mapping for common diagram colors */
:root[data-theme="dark"] svg rect[fill="#f8fafc"],
:root[data-theme="dark"] svg rect[fill="#f1f5f9"] { fill: #0f172a; }
:root[data-theme="dark"] svg rect[fill="#ffffff"] { fill: #172236; }
:root[data-theme="dark"] svg rect[fill="#eef4ff"],
:root[data-theme="dark"] svg rect[fill="#eaf1ff"],
:root[data-theme="dark"] svg rect[fill="#dbeafe"] { fill: #17284a; }
:root[data-theme="dark"] svg rect[fill="#e8f6f2"],
:root[data-theme="dark"] svg rect[fill="#ecfdf5"],
:root[data-theme="dark"] svg rect[fill="#e6f6f1"] { fill: #0f2e28; }
:root[data-theme="dark"] svg rect[fill="#fff8eb"],
:root[data-theme="dark"] svg rect[fill="#fff7e6"],
:root[data-theme="dark"] svg rect[fill="#fef3c7"] { fill: #2c200b; }
:root[data-theme="dark"] svg rect[fill="#fff1f2"],
:root[data-theme="dark"] svg rect[fill="#fff1f3"] { fill: #311320; }
:root[data-theme="dark"] svg rect[fill="#f5f3ff"],
:root[data-theme="dark"] svg rect[fill="#f3effe"] { fill: #22183f; }
:root[data-theme="dark"] svg text[fill="#152238"],
:root[data-theme="dark"] svg text[fill="#0f172a"],
:root[data-theme="dark"] svg text[fill="#1e293b"],
:root[data-theme="dark"] svg text[fill="#334155"] { fill: #e2e8f0; }
:root[data-theme="dark"] svg text[fill="#475569"],
:root[data-theme="dark"] svg text[fill="#64748b"] { fill: #94a3b8; }
:root[data-theme="dark"] svg text[fill="#1e3a8a"],
:root[data-theme="dark"] svg text[fill="#1d4ed8"] { fill: #93c5fd; }
:root[data-theme="dark"] svg text[fill="#065f46"],
:root[data-theme="dark"] svg text[fill="#047857"],
:root[data-theme="dark"] svg text[fill="#0d7a5f"],
:root[data-theme="dark"] svg text[fill="#0f6251"] { fill: #6ee7b7; }
:root[data-theme="dark"] svg text[fill="#92400e"],
:root[data-theme="dark"] svg text[fill="#78350f"],
:root[data-theme="dark"] svg text[fill="#b45309"] { fill: #fcd34d; }
:root[data-theme="dark"] svg text[fill="#881337"],
:root[data-theme="dark"] svg text[fill="#be123c"] { fill: #fda4af; }
:root[data-theme="dark"] svg text[fill="#5b21b6"],
:root[data-theme="dark"] svg text[fill="#6d28d9"] { fill: #c4b5fd; }
:root[data-theme="dark"] svg [stroke="#cbd5e1"],
:root[data-theme="dark"] svg [stroke="#d8e2f0"] { stroke: #334155; }

@media (max-width: 860px) {
  .walk-grid { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  body { font-size: 15.8px; }
  main { padding: 12px 12px 64px; }
  header.hero, section.block { padding: 18px 16px; }
}
"""

BANNED_FLUFF_WORDS = ("全场最靓", "王炸", "丝滑得像德芙", "德芙巧克力", "深呼吸", "吃颗定心丸", "专属老师定心丸", "赋能闭环")


def esc(val: object) -> str:
    return escape(str(val), quote=True)


def rich(text: str) -> str:
    """Escape HTML, then render `inline code`, **bold**, and newlines cleanly."""
    s = esc(text)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = s.replace("\n", "<br>")
    return s


def render_tutorial_v2(
    spec: dict,
    *,
    hub_href: str = "index.html",
    hub_label: str = "🏠 返回学习总控台",
    extra_nav_links: list[tuple[str, str]] | None = None,
    prev_spec: dict | None = None,
    next_spec: dict | None = None,
) -> str:
    chapter = spec.get("chapter") or spec.get("group") or "核心精讲"
    tier_label = "深度主讲" if spec.get("tier", "deep") == "deep" else "精悍速通"
    prio = spec.get("priority") or "核心"
    meta_note = spec.get("meta_note") or ""

    nav_left = [f'<a class="pill" href="{esc(hub_href)}">{esc(hub_label)}</a>']
    for label, href in extra_nav_links or []:
        nav_left.append(f'<a class="pill" href="{esc(href)}">{esc(label)}</a>')
    nav = (
        f'<nav class="topnav">{"".join(nav_left)}<span class="spacer"></span>'
        '<button type="button" class="pill" id="quizToggle" aria-pressed="false">🎯 面试自测模式</button>'
        '<button type="button" class="pill" id="themeToggle" aria-pressed="true">☀️ 日间模式</button></nav>'
    )

    eyebrow_parts = [chapter, f"{spec['id']} · {prio}", tier_label]
    if meta_note:
        eyebrow_parts.append(meta_note)
    hero = f"""
    <header class="hero">
      <span class="eyebrow">{esc(" ｜ ".join(eyebrow_parts))}</span>
      <h1>{esc(spec['id'])}：{esc(spec['title'])}</h1>
      <div class="summary-box"><b>核心摘要：</b>{rich(spec['summary'])}</div>
    </header>
    """

    # Step 1: Pain Scene
    ps = spec["pain_scene"]
    jargon_html = "".join(
        f'<div class="jargon-card"><b>{esc(term)}</b><div>{rich(meaning)}</div></div>'
        for term, meaning in ps["jargon"]
    )
    sec1 = f"""
    <section class="block">
      <h2><span class="step-num">1</span>痛点现场：原来卡在哪？</h2>
      <div class="pain-grid">
        <div class="pain-card bad">
          <div class="label">❌ 真实故障 / 卡点场景</div>
          <p>{rich(ps['scenario'])}</p>
        </div>
        <div class="pain-card bad">
          <div class="label">🔍 根因剖析</div>
          <p>{rich(ps['root_cause'])}</p>
        </div>
      </div>
      <div class="pain-card pos">
        <div class="label">📍 系统上下游位置</div>
        <p>{rich(ps['map_position'])}</p>
      </div>
      <div class="diagram-box">
        {ps['svg_diagram']}
        <div class="diagram-caption">{esc(ps['diagram_caption'])}</div>
      </div>
      <h3>术语一句话直译</h3>
      <div class="jargon-grid">{jargon_html}</div>
    </section>
    """

    # Step 2: Design & Trade-offs
    dt = spec["design_tradeoffs"]
    mech_items = "".join(f"<li>{rich(m)}</li>" for m in dt["core_mechanism"])
    alt_rows = "".join(
        f"<tr><td><strong>{rich(opt)}</strong></td><td>{rich(why_not)}</td><td>{rich(chosen)}</td></tr>"
        for opt, why_not, chosen in dt["alternatives"]
    )
    sec2 = f"""
    <section class="block">
      <h2><span class="step-num">2</span>方案与权衡：为什么这么设计？</h2>
      <div class="analogy-box"><b>💡 直白心智模型：</b>{rich(dt['analogy'])}</div>
      <h3>核心运转机制</h3>
      <ol class="mech-list">{mech_items}</ol>
      <h3>方案权衡（面试高频选型追问点）</h3>
      <div class="table-wrap">
        <table class="tradeoff">
          <thead><tr><th>备选方案</th><th>痛点或代价</th><th>本项目实际选择与收益</th></tr></thead>
          <tbody>{alt_rows}</tbody>
        </table>
      </div>
    </section>
    """

    # Step 3: Code Walkthrough
    diff_html = ""
    if spec.get("bug_diff"):
        bd = spec["bug_diff"]
        diff_html = f"""
        <h3>关键改动前/后直白对比：{esc(bd['title'])}</h3>
        <div class="diff-pair">
          <div class="diff-box bad">
            <span class="diff-tag">❌ 旧写法 / 脆弱做法</span>
            <pre><code>{esc(bd['bad_code'])}</code></pre>
          </div>
          <div class="diff-box good">
            <span class="diff-tag">✅ 现行实现</span>
            <pre><code>{esc(bd['good_code'])}</code></pre>
          </div>
        </div>
        <p style="font-size:14.5px;color:var(--muted);margin-top:-6px;margin-bottom:14px">👉 <b>对比要点：</b>{rich(bd['why_it_matters'])}</p>
        """

    walks_html = ""
    for w in spec["code_walkthroughs"]:
        annots = "".join(
            f'<li><span class="line-ref">{esc(lref)}</span>{rich(note)}</li>'
            for lref, note in w["annotations"]
        )
        ctx = f'<p style="margin:0 0 8px;font-size:14.5px">{rich(w["context_note"])}</p>' if w.get("context_note") else ""
        walks_html += f"""
        <div class="walk-step">
          <div class="walk-head">
            <h3>{esc(w['step_title'])}</h3>
            <span class="file-loc">📂 {esc(w['file_path'])} ({esc(w['line_range'])})</span>
          </div>
          {ctx}
          <div class="walk-grid">
            <pre><code>{esc(w['code'])}</code></pre>
            <ul class="annot-list">{annots}</ul>
          </div>
        </div>
        """

    sec3 = f"""
    <section class="block">
      <h2><span class="step-num">3</span>源码对照走读：对着真实代码看懂实现</h2>
      {diff_html}
      {walks_html}
    </section>
    """

    # Step 4: Interview Combat
    ic = spec["interview_combat"]
    chains_html = ""
    for idx, ch in enumerate(ic["chains"], start=1):
        chains_html += f"""
        <div class="chain-card">
          <span class="chain-title">攻防链 {idx} · {esc(ch['topic'])}</span>
          <div class="turn-q">👔 面试官首问：{esc(ch['q1'])}</div>
          <div class="turn-intent">考察意图：{rich(ch['intent1'])}</div>
          <div class="combat-ans"><div class="ans-body"><b>🗣️ 我的正面接招：</b><br>{rich(ch['a1'])}</div></div>
          <div class="turn-q">🔥 面试官顺势追问：{esc(ch['q2'])}</div>
          <div class="turn-intent">深挖方向：{rich(ch['intent2'])}</div>
          <div class="combat-ans followup-ans"><div class="ans-body"><b>🛡️ 追问接招：</b><br>{rich(ch['a2'])}</div></div>
        </div>
        """

    sec4 = f"""
    <section class="block">
      <h2><span class="step-num">4</span>面试攻防演练：怎么引出、怎么接招、追问怎么答</h2>
      <div class="hook-box">
        <span class="hook-label">🎤 项目介绍切入话术（怎么自然引到这块亮点）</span>
        <div>{rich(ic['project_hook'])}</div>
      </div>
      {chains_html}
    </section>
    """

    # Step 5: Honest Boundaries
    b_items = "".join(f"<li>{rich(b)}</li>" for b in spec["honest_boundaries"])
    sec5 = f"""
    <section class="block">
      <h2><span class="step-num">5</span>诚实工程边界（守住底线不吹破）</h2>
      <ul class="boundary-list">{b_items}</ul>
    </section>
    """

    pager_left = (
        f'<a class="pill" href="{esc(prev_spec["id"])}.html">← 上一讲：{esc(prev_spec["id"])} {esc(prev_spec["title"][:18])}</a>'
        if prev_spec
        else f'<a class="pill" href="{esc(hub_href)}">← 返回学习总控台</a>'
    )
    pager_right = (
        f'<a class="pill" href="{esc(next_spec["id"])}.html">下一讲：{esc(next_spec["id"])} {esc(next_spec["title"][:18])} →</a>'
        if next_spec
        else f'<a class="pill" href="{esc(hub_href)}">🎉 全册通关 · 返回总控台 →</a>'
    )
    pager = f'<div class="pager">{pager_left}{pager_right}</div>'
    footer = "<footer>InterviewBuddy 技术精讲讲义 (tech-tutor v2) · 100% 离线零外链 · 代码路径与指标严格锚定仓库真实源码</footer>"

    return (
        '<!doctype html><html lang="zh-CN" data-theme="dark"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{esc(spec['id'])} · {esc(spec['title'])} | InterviewBuddy 精讲</title>"
        f"{THEME_BOOT_SCRIPT}<style>{STYLE}</style></head><body><main>"
        f"{nav}{hero}{sec1}{sec2}{sec3}{sec4}{sec5}{pager}{footer}"
        f"</main>{PAGE_INTERACTION_SCRIPT}</body></html>\n"
    )


def render_markdown_guide_v2(specs: list[dict], *, project_title: str, pack_summary: str) -> str:
    lines: list[str] = [
        f"# {project_title}",
        "",
        f"> {pack_summary}",
        "",
        "---",
        "",
    ]
    current_chapter = None
    for idx, s in enumerate(specs, start=1):
        chap = s.get("chapter", "")
        if chap and chap != current_chapter:
            current_chapter = chap
            lines.append(f"## {chap}")
            lines.append("")
        lines.append(f"### 第 {idx} 讲 · `{s['id']}` {s['title']}（{s.get('priority', '')}）")
        lines.append("")
        lines.append(f"**核心摘要**：{s['summary']}")
        lines.append("")
        ps = s["pain_scene"]
        lines.append(f"#### 1. 痛点现场")
        lines.append(f"- **故障场景**：{ps['scenario']}")
        lines.append(f"- **根因剖析**：{ps['root_cause']}")
        lines.append(f"- **系统位置**：{ps['map_position']}")
        for term, m in ps["jargon"]:
            lines.append(f"  - `{term}`：{m}")
        lines.append("")
        dt = s["design_tradeoffs"]
        lines.append(f"#### 2. 方案与权衡")
        lines.append(f"- **心智模型**：{dt['analogy']}")
        for m in dt["core_mechanism"]:
            lines.append(f"  1. {m}")
        lines.append("")
        lines.append(f"#### 3. 源码对照走读")
        for w in s["code_walkthroughs"]:
            lines.append(f"**{w['step_title']}**（`{w['file_path']}` `{w['line_range']}`）")
            lines.append("```python")
            lines.append(w["code"])
            lines.append("```")
            for lref, note in w["annotations"]:
                lines.append(f"- `{lref}`：{note}")
            lines.append("")
        ic = s["interview_combat"]
        lines.append(f"#### 4. 面试攻防演练")
        lines.append(f"- **项目自然切入**：{ic['project_hook']}")
        lines.append("")
        for c_idx, ch in enumerate(ic["chains"], start=1):
            lines.append(f"- **攻防链 {c_idx}（{ch['topic']}）**")
            lines.append(f"  - 首问：{ch['q1']}（*{ch['intent1']}*）")
            lines.append(f"  - 接招：{ch['a1']}")
            lines.append(f"  - 追问：{ch['q2']}（*{ch['intent2']}*）")
            lines.append(f"  - 再接招：{ch['a2']}")
        lines.append("")
        lines.append("#### 5. 诚实边界")
        for b in s["honest_boundaries"]:
            lines.append(f"- {b}")
        lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines)


def build_tutorial_pack(
    *,
    specs: list[dict],
    output_dir: Path,
    project_title: str,
    pack_soul: str,
    pack_reassurance: str = "",
    md_path: Path | None = None,
    hub_href: str = "index.html",
    extra_nav_links: list[tuple[str, str]] | None = None,
) -> list[Path]:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for i, spec in enumerate(specs):
        prev_s = specs[i - 1] if i > 0 else None
        next_s = specs[i + 1] if i + 1 < len(specs) else None
        p = output_dir / f"{spec['id']}.html"
        p.write_text(
            render_tutorial_v2(
                spec,
                hub_href=hub_href,
                extra_nav_links=extra_nav_links,
                prev_spec=prev_s,
                next_spec=next_s,
            ),
            encoding="utf-8",
        )
        written.append(p)
    if md_path is not None:
        md_target = md_path.resolve()
        md_target.parent.mkdir(parents=True, exist_ok=True)
        md_target.write_text(
            render_markdown_guide_v2(specs, project_title=project_title, pack_summary=pack_soul),
            encoding="utf-8",
        )
        written.append(md_target)
    return written


def verify_html_pack(output_dir: Path) -> int:
    """Validate zero external static assets, zero broken relative links, dark mode & v2 sections."""
    output_dir = output_dir.resolve()
    pages = sorted(output_dir.glob("*.html"))
    if not pages:
        raise AssertionError(f"No HTML files found in {output_dir}")
    required_markers = ("痛点现场", "方案与权衡", "源码对照走读", "面试攻防演练", "诚实工程边界", "themeToggle", "quizToggle")
    for p in pages:
        html = p.read_text(encoding="utf-8")
        ext_src = re.findall(r'src="https?://[^"]+"', html)
        ext_css = re.findall(r'<link[^>]+href="https?://[^"]+"', html)
        if ext_src or ext_css:
            raise AssertionError(f"Forbidden external static resource in {p.name}: {ext_src or ext_css}")
        for href in re.findall(r'href="([^"#]+)"', html):
            if href.startswith(("http://", "https://", "mailto:", "javascript:", "data:")):
                continue
            target = (p.parent / href).resolve()
            if not target.is_file():
                raise AssertionError(f"Broken relative link {href!r} in {p.name} -> {target}")
        if p.name != "index.html":
            for marker in required_markers:
                if marker not in html:
                    raise AssertionError(f"Missing required v2 marker {marker!r} in {p.name}")
            for bad in BANNED_FLUFF_WORDS:
                if bad in html:
                    raise AssertionError(f"Banned fluff phrase {bad!r} found in {p.name}")
    return len(pages)


def render_wave4_hub_index(
    specs: list[dict],
    *,
    project_title: str,
    pack_soul: str,
    pack_reassurance: str,
    roadmap_svg: str,
    roadmap_caption: str = "",
    extra_nav_links: list[tuple[str, str]] | None = None,
) -> str:
    """Render Wave 4 hub index.html with the same v2 dark/light theme & cards."""
    nav_left = []
    for label, href in extra_nav_links or []:
        nav_left.append(f'<a class="pill" href="{esc(href)}">{esc(label)}</a>')
    nav = (
        f'<nav class="topnav">{"".join(nav_left)}<span class="spacer"></span>'
        '<button type="button" class="pill" id="themeToggle" aria-pressed="true">☀️ 日间模式</button></nav>'
    )
    groups: OrderedDict[str, list[dict]] = OrderedDict()
    for s in specs:
        groups.setdefault(s.get("chapter") or "第 4 波核心", []).append(s)

    chapters_html = ""
    for gname, items in groups.items():
        cards = ""
        for s in items:
            tier_badge = "深度主讲" if s.get("tier", "deep") == "deep" else "精悍速通"
            cards += (
                f'<a class="pain-card pos" href="{esc(s["id"])}.html" style="text-decoration:none;display:block;color:inherit">'
                f'<div class="label">{esc(s["id"])} · {esc(s.get("priority", "P1"))} · {esc(tier_badge)} · {esc(s.get("meta_note", ""))}</div>'
                f'<p style="margin:6px 0 4px;font-weight:750;font-size:16.5px;color:var(--ink)">{esc(s["title"])}</p>'
                f'<p style="margin:0;font-size:14px;color:var(--muted)">{rich(s["summary"])}</p>'
                '</a>'
            )
        chapters_html += (
            f'<section class="block">'
            f'<h2><span class="step-num">★</span>{esc(gname)}</h2>'
            f'<div class="pain-grid">{cards}</div>'
            '</section>'
        )

    return (
        '<!doctype html><html lang="zh-CN" data-theme="dark"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{esc(project_title)}</title>'
        f'{THEME_BOOT_SCRIPT}<style>{STYLE}</style></head><body><main>'
        f'{nav}'
        f'<header class="hero"><span class="eyebrow">InterviewBuddy 第 4 波（工程化纵深与可观测进阶）· 9 堂图文精讲</span>'
        f'<h1>{esc(project_title)}</h1>'
        f'<div class="summary-box"><b>核心总纲：</b>{rich(pack_soul)}</div></header>'
        f'<section class="block"><h2><span class="step-num">🗺️</span>全波次架构全景图</h2>'
        f'<div class="analogy-box"><b>📌 学习节奏建议：</b>{rich(pack_reassurance)}</div>'
        f'<div class="diagram-box">{roadmap_svg}'
        f'<div class="diagram-caption">{esc(roadmap_caption)}</div></div></section>'
        f'{chapters_html}'
        '<footer>InterviewBuddy 技术精讲讲义 (tech-tutor v2) · 100% 离线零外链 · 代码与实验数据严格来自仓库真实资产</footer>'
        f'</main>{PAGE_INTERACTION_SCRIPT}</body></html>\n'
    )
