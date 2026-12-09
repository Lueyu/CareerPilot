"""Conversational, ear-friendly, senior-interview-ready HTML tutorial renderer.

Enforces the 6 core teaching rules on every page:
1. Plain-language grounding (every technical term translated into everyday speech immediately)
2. 3x core concept repetition (life metaphor + vivid mishap story + crisp engineering summary)
3. Map before details (reassurance pill + one-line soul + system map position + plain SVG)
4. Consistent metaphor woven throughout
5. Slow-motion deep dives on counter-intuitive pitfalls + golden interview quotes + tiny code translator
6. Fixed two-part closing: 30-second spoken interview script + 4 high-probability follow-up Q&As
"""
from __future__ import annotations

from html import escape
import re

STYLE = """
:root {
  color-scheme: light;
  --bg: #f5f7fb;
  --paper: #ffffff;
  --ink: #17253a;
  --muted: #55667d;
  --line: #dce5f2;
  --brand: #0f6251;
  --brand-soft: #e8f6f2;
  --accent: #1d4ed8;
  --accent-soft: #eef4ff;
  --warm: #b45309;
  --warm-soft: #fff8eb;
  --rose: #be123c;
  --rose-soft: #fff1f2;
  --purple: #6d28d9;
  --purple-soft: #f5f3ff;
  --code-bg: #0f172a;
  --code-ink: #e2e8f0;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 17.5px/1.9 -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", "Segoe UI", sans-serif;
}
main { max-width: 980px; margin: 0 auto; padding: 26px 22px 96px; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.topnav {
  display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
  margin-bottom: 20px; font-size: 14.5px;
}
.pill {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 6px 14px; border-radius: 999px;
  background: var(--paper); border: 1px solid var(--line);
  color: var(--ink); font-weight: 600;
}
.pill:hover { border-color: var(--brand); color: var(--brand); text-decoration: none; }
header.hero {
  background: linear-gradient(135deg, #0d443a 0%, #115e59 52%, #1e3a5f 100%);
  color: #fff; padding: 36px 36px 32px; border-radius: 22px;
  box-shadow: 0 14px 32px rgba(15, 23, 42, 0.11);
}
header.hero .eyebrow {
  display: inline-block; background: rgba(255,255,255,0.16);
  padding: 4px 14px; border-radius: 999px; font-size: 13.5px; font-weight: 600;
}
header.hero h1 {
  font-size: clamp(25px, 3.5vw, 35px); line-height: 1.35; margin: 14px 0 14px;
}
.soul-box {
  background: rgba(255,255,255,0.13); border: 1px solid rgba(255,255,255,0.26);
  border-radius: 14px; padding: 16px 20px; margin-top: 14px; font-size: 17px; line-height: 1.75;
}
.soul-box b { color: #fde68a; }
.reassure-bar {
  background: #ecfdf5; border: 1px solid #a7f3d0; color: #064e3b;
  border-radius: 16px; padding: 18px 22px; margin: 20px 0; font-size: 16.5px;
}
section.block {
  background: var(--paper); border: 1px solid var(--line);
  border-radius: 18px; padding: 28px 30px; margin: 22px 0;
  box-shadow: 0 3px 10px rgba(15, 23, 42, 0.03);
}
section.block h2 {
  font-size: 22.5px; margin: 0 0 16px; padding-bottom: 12px;
  border-bottom: 2px solid var(--bg); color: #0f2942;
}
section.block h3 { font-size: 18.5px; margin: 22px 0 10px; color: #0f6251; }
p { margin: 12px 0; }
.map-note {
  background: var(--accent-soft); border-left: 4px solid var(--accent);
  padding: 14px 18px; border-radius: 0 12px 12px 0; margin: 14px 0;
}
.diagram-box {
  background: #f8fafc; border: 1px solid var(--line); border-radius: 14px;
  padding: 18px; margin: 18px 0; overflow-x: auto; text-align: center;
}
.diagram-box svg { max-width: 100%; height: auto; }
.diagram-caption { font-size: 14px; color: var(--muted); margin-top: 8px; }
.jargon-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; margin-top: 14px;
}
.jargon-card {
  background: #f9fbfd; border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; font-size: 15.5px;
}
.jargon-card b {
  display: inline-block; color: var(--accent); font-size: 15.5px; margin-bottom: 4px;
}
.triple-card {
  border-radius: 14px; padding: 18px 22px; margin: 16px 0; border: 1px solid var(--line);
}
.triple-card.metaphor { background: var(--warm-soft); border-color: #fde68a; }
.triple-card.story { background: #f8fafc; border-color: #cbd5e1; }
.triple-card.summary { background: var(--brand-soft); border-color: #6ee7b7; }
.triple-label {
  display: inline-block; font-size: 13px; font-weight: 700; padding: 3px 10px;
  border-radius: 999px; margin-bottom: 8px;
}
.triple-card.metaphor .triple-label { background: #fef3c7; color: #92400e; }
.triple-card.story .triple-label { background: #e2e8f0; color: #1e293b; }
.triple-card.summary .triple-label { background: #0f6251; color: #fff; }
.dive-box {
  border: 1px solid #ddd6fe; background: #fcfbff; border-radius: 16px;
  padding: 20px 24px; margin: 18px 0;
}
.dive-box h3 { color: var(--purple); margin-top: 0; }
.golden-quote {
  background: var(--purple-soft); border-left: 4px solid var(--purple);
  padding: 13px 18px; border-radius: 0 10px 10px 0; margin-top: 14px;
  font-weight: 600; color: #3b0764;
}
code {
  font: 14.5px/1.55 Consolas, "SFMono-Regular", Menlo, monospace;
  background: #edf2f7; padding: 2px 6px; border-radius: 5px; color: #0f172a;
}
pre {
  background: var(--code-bg); color: var(--code-ink); padding: 16px 18px;
  border-radius: 12px; overflow-x: auto; font: 14px/1.65 Consolas, monospace;
  margin: 12px 0; white-space: pre-wrap;
}
pre code { background: none; color: inherit; padding: 0; }
.line-trans {
  list-style: none; padding: 0; margin: 12px 0 0;
}
.line-trans li {
  padding: 10px 14px; border-bottom: 1px dashed var(--line); font-size: 15.5px;
}
.line-trans li:last-child { border-bottom: none; }
.recite-box {
  background: linear-gradient(135deg, #eff6ff 0%, #ecfdf5 100%);
  border: 2px solid #34d399; border-radius: 16px; padding: 22px 24px;
  font-size: 17.5px; line-height: 1.95; color: #064e3b;
}
details.qa {
  border: 1px solid var(--line); border-radius: 14px; padding: 16px 20px;
  margin: 14px 0; background: #fbfdff;
}
details.qa summary {
  cursor: pointer; font-weight: 700; font-size: 17px; color: var(--ink); list-style: none;
  display: flex; justify-content: space-between; align-items: center; gap: 12px;
}
details.qa summary::after {
  content: "展开要点 ＋"; font-size: 12.5px; color: var(--accent);
  background: var(--accent-soft); padding: 3px 11px; border-radius: 999px; white-space: nowrap;
}
details.qa[open] summary::after { content: "收起 －"; }
details.qa .ans {
  margin-top: 14px; padding-top: 14px; border-top: 1px dashed var(--line); font-size: 16px;
}
.ans ul { margin: 8px 0 10px; padding-left: 22px; }
.ans li { margin-bottom: 6px; }
.redline-box {
  background: var(--rose-soft); border-left: 4px solid var(--rose);
  padding: 14px 18px; border-radius: 0 12px 12px 0; margin-top: 18px; font-size: 15.5px; color: #881337;
}
.pager {
  display: flex; justify-content: space-between; flex-wrap: wrap; gap: 12px; margin-top: 28px;
}
.tag-badge {
  display: inline-block; font-size: 12.5px; padding: 2px 9px; border-radius: 6px;
  font-weight: 700; background: var(--brand-soft); color: var(--brand);
}
.tag-badge.p0 { background: var(--rose-soft); color: var(--rose); }
.tag-badge.p1 { background: var(--warm-soft); color: var(--warm); }
footer { margin-top: 44px; text-align: center; color: var(--muted); font-size: 14px; }
@media (max-width: 640px) {
  body { font-size: 16.5px; }
  main { padding: 14px 12px 64px; }
  header.hero, section.block { padding: 20px 18px; }
}
"""


def esc(val: object) -> str:
    return escape(str(val), quote=True)


def rich(text: str) -> str:
    """Escape HTML, then render `inline code` and **bold** cleanly for spoken-style paragraphs."""
    s = esc(text)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    return s


def render_tutorial(spec: dict, *, prev_spec: dict | None = None, next_spec: dict | None = None) -> str:
    nav = (
        '<nav class="topnav">'
        '<a class="pill" href="index.html">🏠 返回 10 篇白话精讲总目录</a>'
        '<a class="pill" href="../../index.html">📋 73 项短板看板</a>'
        '<a class="pill" href="../../timeline.html">📅 波次时间线</a>'
        '<a class="pill" href="../wave1/index.html">🛡️ 前序安全止血 16 篇</a>'
        "</nav>"
    )

    hero = f"""
    <header class="hero">
      <span class="eyebrow">{esc(spec['wave'])} · 编号 {esc(spec['id'])} · 优先级 {esc(spec['priority'])} · {esc(spec['pr_info'])}</span>
      <h1>{esc(spec['title'])}</h1>
      <div class="soul-box">
        <b>🎯 一句话总纲（这一篇的魂）：</b>{rich(spec['one_line_soul'])}
      </div>
    </header>
    <div class="reassure-bar">
      <b>☕ 专属老师定心丸：</b>{rich(spec['reassurance'])}
    </div>
    """

    # 1. 先地图后细节 + 术语扫盲词典
    jargon_cards = "".join(
        f'<div class="jargon-card"><b>🔹 {esc(term)}</b><div>{rich(meaning)}</div></div>'
        for term, meaning in spec["jargon_dict"]
    )
    sec_map = f"""
    <section class="block">
      <h2>🗺️ 第一站：先看地图，再扫除生词（你在哪？为啥要讲这个？）</h2>
      <div class="map-note"><b>📍 你现在在全系统的哪个位置：</b>{rich(spec['map_position'])}</div>
      <div class="diagram-box">
        {spec['svg_diagram']}
        <div class="diagram-caption">{esc(spec['diagram_caption'])}</div>
      </div>
      <h3>📖 术语人话翻译表（先把黑话扒光，绝不带着问号往下走）</h3>
      <div class="jargon-grid">{jargon_cards}</div>
    </section>
    """

    # 2. 核心概念三连击（重点重复三遍！）
    triple = spec["core_triple"]
    story_ps = "".join(f"<p>{rich(p)}</p>" for p in triple["story"])
    sec_triple = f"""
    <section class="block">
      <h2>🔁 第二站：核心概念连讲三遍（比喻 + 故事 + 工程总结，刻进脑子里！）</h2>
      <div class="triple-card metaphor">
        <span class="triple-label">第 1 遍 · 生活大白话比喻（贯穿全文）</span>
        <p style="margin:6px 0 0">{rich(triple['metaphor'])}</p>
      </div>
      <div class="triple-card story">
        <span class="triple-label">第 2 遍 · 真实翻车小故事（如果不这么干会怎样？）</span>
        {story_ps}
      </div>
      <div class="triple-card summary">
        <span class="triple-label">第 3 遍 · 精炼工程版总结（记住这句话！）</span>
        <p style="margin:6px 0 0;font-weight:600;color:#064e3b">{rich(triple['eng_summary'])}</p>
      </div>
    </section>
    """

    # 3. 难点慢放室（反直觉 + 易踩坑 + 面试官最爱抠的细节）
    dives_html = ""
    for idx, dive in enumerate(spec["slow_dives"], start=1):
        walk_ps = "".join(f"<p>{rich(p)}</p>" for p in dive["spoken_walkthrough"])
        dives_html += f"""
        <div class="dive-box">
          <h3>🐢 慢放深挖 {idx}：{esc(dive['title'])}</h3>
          {walk_ps}
          <div class="golden-quote">💎 面试镇场金句：{rich(dive['golden_quote'])}</div>
        </div>
        """
    sec_dives = f"""
    <section class="block">
      <h2>🐢 第三站：难点慢放室（越反直觉、面试官越爱抠的地方，咱停下来掰碎了讲）</h2>
      {dives_html}
    </section>
    """

    # 4. 极简代码逐行翻译官
    tc = spec["tiny_code"]
    trans_items = "".join(
        f"<li><code>{esc(line_code)}</code><br>👉 <b>人话翻译：</b>{rich(line_meaning)}</li>"
        for line_code, line_meaning in tc["line_by_line"]
    )
    files_note = " ｜ ".join(f"<code>{esc(p)}</code>" for p in tc["real_files"])
    sec_code = f"""
    <section class="block">
      <h2>🔍 第四站：极简代码翻译官（只看最核心几行，逐句翻译成人话）</h2>
      <p style="font-size:15px;color:var(--muted)">📂 真实源码落点：{files_note}</p>
      <p>{rich(tc['intro'])}</p>
      <pre><code>{esc(tc['snippet'])}</code></pre>
      <ul class="line-trans">{trans_items}</ul>
    </section>
    """

    # 5. 收尾固定双响炮：30秒面试背诵版 + 3~5个高频追问
    fq_html = ""
    for idx, fq in enumerate(spec["followups"], start=1):
        pts = "".join(f"<li>{rich(pt)}</li>" for pt in fq["points"])
        fq_html += f"""
        <details class="qa" open>
          <summary>🔥 必考追问 {idx}：{esc(fq['q'])}</summary>
          <div class="ans">
            <p style="margin-top:0;color:var(--muted);font-size:15px">🎯 <b>面试官潜台词：</b>{rich(fq['why_ask'])}</p>
            <p><b>🗣️ 开口第一句定调：</b>{rich(fq['opening_line'])}</p>
            <ul>{pts}</ul>
          </div>
        </details>
        """
    redlines = "".join(f"<li>{rich(r)}</li>" for r in spec["red_lines"])
    sec_closing = f"""
    <section class="block">
      <h2>🎯 第五站：收尾上考场（30 秒背诵稿 + 连环追问拆解）</h2>
      <h3>① 🎤 30 秒面试背诵版（在车上念三遍，张嘴就能直接说！）</h3>
      <div class="recite-box">{rich(spec['recite_30s'])}</div>

      <h3 style="margin-top:28px">② 🔥 面试官大概率追问的 {len(spec['followups'])} 个问题 + 答题要点</h3>
      {fq_html}

      <div class="redline-box">
        <b>⚠️ 诚实边界提醒（守住这里绝不翻车）：</b>
        <ul style="margin:6px 0 0;padding-left:20px">{redlines}</ul>
      </div>
    </section>
    """

    pager_left = (
        f'<a class="pill" href="{esc(prev_spec["id"])}.html">← 上一篇：{esc(prev_spec["id"])}</a>'
        if prev_spec
        else '<a class="pill" href="index.html">← 返回总目录</a>'
    )
    pager_right = (
        f'<a class="pill" href="{esc(next_spec["id"])}.html">下一篇：{esc(next_spec["id"])} →</a>'
        if next_spec
        else '<a class="pill" href="index.html">🎉 学完通关！返回总目录 →</a>'
    )
    pager = f'<div class="pager">{pager_left}{pager_right}</div>'

    footer = (
        "<footer>InterviewBuddy 专属技术老师精讲讲义 · 零外部依赖离线 HTML · "
        "每一处路径、函数名与机制均严格对应仓库 dev 分支真实源码</footer>"
    )
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{esc(spec['id'])} 大白话精讲 · {esc(spec['title'])}</title>"
        f"<style>{STYLE}</style></head><body><main>"
        f"{nav}{hero}{sec_map}{sec_triple}{sec_dives}{sec_code}{sec_closing}{pager}{footer}"
        "</main></body></html>\n"
    )
