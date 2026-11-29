"""Generator for Wave 0 & Wave 1 Agent-Foundation Illustrated HTML Tutorials.

Produces zero-external-dependency, offline-ready, mobile/desktop responsive HTML
tutorials with inline SVG architecture diagrams, step-by-step mental models,
code walkthroughs, interactive flashcards, 60-second interview pitches, and
multi-level interviewer grilling Q&A.
"""
from __future__ import annotations

import json
from html import escape
from pathlib import Path

STYLE = """
:root {
  color-scheme: light;
  --bg: #f4f7fb;
  --paper: #ffffff;
  --ink: #132238;
  --muted: #54657e;
  --line: #d8e2ef;
  --brand: #0f5c4d;
  --brand-soft: #e6f4f0;
  --accent: #1d4ed8;
  --accent-soft: #eff6ff;
  --warn: #b45309;
  --warn-soft: #fffbeb;
  --danger: #b91c1c;
  --danger-soft: #fef2f2;
  --code-bg: #0f172a;
  --code-ink: #e2e8f0;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font: 16.5px/1.8 -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
}
main { max-width: 1120px; margin: 0 auto; padding: 28px 24px 88px; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.topnav {
  display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
  margin-bottom: 22px; font-size: 14px;
}
.pill {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 5px 13px; border-radius: 999px;
  background: var(--paper); border: 1px solid var(--line);
  color: var(--ink); font-weight: 500;
}
.pill:hover { border-color: var(--accent); text-decoration: none; }
header.hero {
  background: linear-gradient(135deg, #0d3b36 0%, #134e4a 55%, #1e3a5f 100%);
  color: #fff; padding: 36px 38px; border-radius: 20px;
  box-shadow: 0 12px 30px rgba(15, 23, 42, 0.10);
}
header.hero .eyebrow {
  display: inline-block; background: rgba(255,255,255,0.16);
  padding: 3px 12px; border-radius: 999px; font-size: 13px; letter-spacing: 0.4px;
}
header.hero h1 {
  font-size: clamp(26px, 3.6vw, 38px); line-height: 1.3; margin: 12px 0 12px;
}
header.hero p.lead {
  color: #d9f2ec; font-size: 17px; max-width: 880px; margin: 0;
}
.meta-strip {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px; margin-top: 22px;
}
.meta-box {
  background: rgba(255,255,255,0.10); border: 1px solid rgba(255,255,255,0.18);
  border-radius: 12px; padding: 10px 14px; font-size: 13.5px;
}
.meta-box b { display: block; color: #a7f3d0; font-size: 12px; text-transform: uppercase; }
section.block {
  background: var(--paper); border: 1px solid var(--line);
  border-radius: 16px; padding: 26px 30px; margin: 22px 0;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.03);
}
section.block h2 {
  font-size: 22px; margin: 0 0 14px; padding-bottom: 10px;
  border-bottom: 2px solid var(--bg); display: flex; align-items: center; gap: 10px;
}
section.block h3 { font-size: 18px; margin: 20px 0 8px; color: #1e3a5f; }
.callout {
  border-left: 4px solid var(--brand); background: var(--brand-soft);
  padding: 14px 18px; border-radius: 0 10px 10px 0; margin: 14px 0;
}
.callout.warn { border-left-color: var(--warn); background: var(--warn-soft); }
.callout.pitch { border-left-color: var(--accent); background: var(--accent-soft); }
.diagram-box {
  background: #f8fafc; border: 1px solid var(--line); border-radius: 14px;
  padding: 18px; margin: 16px 0; overflow-x: auto; text-align: center;
}
.diagram-box svg { max-width: 100%; height: auto; }
.diagram-caption { font-size: 13.5px; color: var(--muted); margin-top: 8px; }
.grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
.card {
  background: #f9fbfd; border: 1px solid var(--line); border-radius: 12px; padding: 18px;
}
.card h4 { margin: 0 0 8px; font-size: 16px; color: var(--brand); }
.step-list { counter-reset: learnstep; list-style: none; padding: 0; margin: 12px 0; }
.step-list li {
  counter-increment: learnstep; position: relative; padding: 14px 16px 14px 54px;
  background: #f9fbfd; border: 1px solid var(--line); border-radius: 12px; margin-bottom: 12px;
}
.step-list li::before {
  content: counter(learnstep); position: absolute; left: 14px; top: 14px;
  width: 28px; height: 28px; border-radius: 50%; background: var(--brand);
  color: #fff; font-weight: 700; font-size: 14px; display: flex;
  align-items: center; justify-content: center;
}
.table-wrap { overflow-x: auto; margin: 14px 0; }
table { border-collapse: collapse; width: 100%; min-width: 580px; font-size: 14.5px; }
th, td { border-bottom: 1px solid var(--line); padding: 11px 14px; text-align: left; vertical-align: top; }
th { background: #eef3f9; color: #1e3a5f; font-weight: 600; }
code {
  font: 13.5px/1.55 Consolas, "SFMono-Regular", Menlo, monospace;
  background: #edf2f7; padding: 2px 6px; border-radius: 5px; color: #0f172a;
}
pre {
  background: var(--code-bg); color: var(--code-ink); padding: 16px 18px;
  border-radius: 12px; overflow-x: auto; font: 13.5px/1.6 Consolas, monospace;
  margin: 12px 0; white-space: pre-wrap;
}
pre code { background: none; color: inherit; padding: 0; }
details.qa {
  border: 1px solid var(--line); border-radius: 12px; padding: 14px 18px;
  margin: 12px 0; background: #fbfdff;
}
details.qa summary {
  cursor: pointer; font-weight: 600; color: var(--ink); list-style: none;
  display: flex; justify-content: space-between; align-items: center; gap: 12px;
}
details.qa summary::after {
  content: "展开答案 ＋"; font-size: 12.5px; color: var(--accent);
  background: var(--accent-soft); padding: 2px 10px; border-radius: 999px; white-space: nowrap;
}
details.qa[open] summary::after { content: "收起 －"; }
details.qa .ans {
  margin-top: 12px; padding-top: 12px; border-top: 1px dashed var(--line); color: #1e293b;
}
.tag-badge {
  display: inline-block; font-size: 12px; padding: 2px 9px; border-radius: 6px;
  font-weight: 600; background: var(--brand-soft); color: var(--brand);
}
.tag-badge.p0 { background: var(--danger-soft); color: var(--danger); }
.tag-badge.p1 { background: var(--warn-soft); color: var(--warn); }
footer { margin-top: 40px; text-align: center; color: var(--muted); font-size: 13.5px; }
@media (max-width: 640px) {
  main { padding: 16px 12px 60px; }
  header.hero, section.block { padding: 20px 18px; }
}
"""


def esc(val: object) -> str:
    return escape(str(val), quote=True)


def render_tutorial(spec: dict) -> str:
    nav = (
        '<nav class="topnav">'
        '<a class="pill" href="index.html">← 返回第 0+1 波图文教程总览</a>'
        '<a class="pill" href="../wave1/index.html">查看前序 Wave 1 安全止血 16 篇报告</a>'
        '<a class="pill" href="../../index.html">短板总看板</a>'
        '<a class="pill" href="../../timeline.html">施工时间线</a>'
        '</nav>'
    )
    hero = f"""
    <header class="hero">
      <span class="eyebrow">{esc(spec['wave'])} · 条目 {esc(spec['id'])} · {esc(spec['priority'])}</span>
      <h1>{esc(spec['title'])}</h1>
      <p class="lead">{esc(spec['subtitle'])}</p>
      <div class="meta-strip">
        <div class="meta-box"><b>核心能力域</b>{esc(spec['domain'])}</div>
        <div class="meta-box"><b>关联 PR / 提交</b>{esc(spec['pr_info'])}</div>
        <div class="meta-box"><b>验证结果</b>{esc(spec['test_summary'])}</div>
        <div class="meta-box"><b>面试重要度</b>{esc(spec['interview_weight'])}</div>
      </div>
    </header>
    """

    # 1. 小白友好的问题引入与生活类比
    sec1_p = "".join(f"<p>{esc(p)}</p>" for p in spec["eli5_story"])
    sec1 = f"""
    <section class="block">
      <h2>1. 零基础秒懂：原来到底出了什么问题？</h2>
      <div class="callout"><b>一句话生活类比：</b>{esc(spec['analogy'])}</div>
      {sec1_p}
    </section>
    """

    # 2. 图文架构对比与思考推演过程
    alt_rows = "".join(
        f"<tr><td><b>{esc(r[0])}</b></td><td>{esc(r[1])}</td><td>{esc(r[2])}</td><td>{esc(r[3])}</td></tr>"
        for r in spec["alternatives"]
    )
    thought_p = "".join(f"<p>{esc(p)}</p>" for p in spec["thinking_process"])
    sec2 = f"""
    <section class="block">
      <h2>2. 图解架构演进与我的思考过程</h2>
      <div class="diagram-box">
        {spec['svg_diagram']}
        <div class="diagram-caption">{esc(spec['diagram_caption'])}</div>
      </div>
      <h3>思考推演：为什么选这个方案而不是别的捷径？</h3>
      {thought_p}
      <div class="table-wrap">
        <table>
          <thead><tr><th>候选方案</th><th>优点</th><th>致命缺陷 / 代价</th><th>最终裁决</th></tr></thead>
          <tbody>{alt_rows}</tbody>
        </table>
      </div>
    </section>
    """

    # 3. 修改内容与源码逐文件拆解
    file_rows = "".join(
        f"<tr><td><code>{esc(f['path'])}</code></td><td>{esc(f['change'])}</td><td>{esc(f['why'])}</td></tr>"
        for f in spec["files"]
    )
    code_walk = ""
    for cw in spec.get("code_snippets", []):
        code_walk += f"<h3>{esc(cw['title'])}</h3><p>{esc(cw['explain'])}</p><pre><code>{esc(cw['code'])}</code></pre>"
    verify_rows = "".join(
        f"<tr><td>{esc(v[0])}</td><td>{esc(v[1])}</td><td><code>{esc(v[2])}</code></td></tr>"
        for v in spec["verifications"]
    )
    sec3 = f"""
    <section class="block">
      <h2>3. 硬核拆解：具体改了哪些代码？怎么验证它真的有效？</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>文件路径</th><th>核心改动</th><th>解决什么边界问题</th></tr></thead>
          <tbody>{file_rows}</tbody>
        </table>
      </div>
      {code_walk}
      <h3>真实隔离环境验证回执</h3>
      <div class="table-wrap">
        <table>
          <thead><tr><th>测试场景</th><th>实测结果</th><th>命令 / 证据锚点</th></tr></thead>
          <tbody>{verify_rows}</tbody>
        </table>
      </div>
    </section>
    """

    # 4. 我该如何真正学会它？
    learn_items = "".join(
        f"<li><b>{esc(step['title'])}</b><br>{esc(step['body'])}</li>"
        for step in spec["how_to_learn"]
    )
    flashcards = "".join(
        f'<details class="qa"><summary>自测题 {idx+1}：{esc(q["q"])}</summary><div class="ans">{esc(q["a"])}</div></details>'
        for idx, q in enumerate(spec["self_quiz"])
    )
    sec4 = f"""
    <section class="block">
      <h2>4. 我该如何上手把这块彻底学会？（3 步实操 + 自测闪卡）</h2>
      <ol class="step-list">{learn_items}</ol>
      <h3>合上代码自测一下（点击展开答案）</h3>
      {flashcards}
    </section>
    """

    # 5. 面试怎么讲 + 面试官连环追问标准答案
    followups = "".join(
        f'<details class="qa" open><summary>🔥 面试官追问 {idx+1}：{esc(fq["q"])}</summary>'
        f'<div class="ans"><p><b>考察意图：</b>{esc(fq["intent"])}</p>'
        f'<p><b>满分回答框架：</b>{esc(fq["a"])}</p></div></details>'
        for idx, fq in enumerate(spec["interviewer_grill"])
    )
    pitfalls = "".join(f"<li>{esc(p)}</li>" for p in spec["red_lines"])
    sec5 = f"""
    <section class="block">
      <h2>5. 上海 AI Agent 岗面试实战：怎么讲出高薪感 & 应对毒辣追问</h2>
      <div class="callout pitch">
        <b>🎤 60 秒主动出击讲法（直接背诵内化）：</b><br>
        {esc(spec['elevator_pitch'])}
      </div>
      <h3>资深面试官大概率顺着追问的深水区问题</h3>
      {followups}
      <div class="callout warn">
        <b>⚠️ 叙事诚实红线（绝对不要吹过头的地方）：</b>
        <ul style="margin:6px 0 0;padding-left:20px">{pitfalls}</ul>
      </div>
    </section>
    """

    footer = (
        "<footer>CareerPilot 工业级 Agent 架构演进教程 · 零外部依赖离线单页 HTML · "
        "所有结论与代码行号均锚定真实合入提交</footer>"
    )
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{esc(spec['id'])} · {esc(spec['title'])} — CareerPilot 实战教程</title>"
        f"<style>{STYLE}</style></head><body><main>"
        f"{nav}{hero}{sec1}{sec2}{sec3}{sec4}{sec5}{footer}"
        "</main></body></html>\n"
    )
