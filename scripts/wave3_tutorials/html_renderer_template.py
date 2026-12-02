#!/usr/bin/env python3
"""Reusable offline HTML tutorial + Markdown study-guide renderer & validator for `tech-tutor`.

Usage in any project:
    import sys
    sys.path.insert(0, r"C:\\Users\\97956\\.agents\\skills\\tech-tutor\\resources")
    from html_renderer_template import build_tutorial_pack, verify_html_pack

    build_tutorial_pack(
        specs=MY_SPECS,
        output_dir=Path("docs/tutorials"),
        md_path=Path("docs/STUDY_GUIDE.md"),
        project_title="MyProject 核心架构私教课",
        pack_soul="一句话说透整套课程的总纲……",
        pack_reassurance="先吃颗定心丸……",
        roadmap_svg="<svg ...>...</svg>",
    )
    verify_html_pack(Path("docs/tutorials"))

Each item in `specs` is a dict with:
    id: str                     # e.g. "01-gateway" or "B7"
    group: str                  # e.g. "第 1 部分 · 核心底座"
    priority: str               # e.g. "P0" / "核心" / "必考"
    title: str                  # e.g. "B7：流式工具拼图与安全长连接池"
    meta_note: str              # e.g. "PR #80 · llm_stream.py"
    one_line_soul: str          # 一句话总纲（点明魂）
    reassurance: str            # 开篇定心丸
    map_position: str           # 全系统上下游位置
    svg_diagram: str            # Inline <svg>...</svg>
    diagram_caption: str        # 图注
    jargon_dict: list[tuple[str, str]]  # [(术语, 人话翻译), ...]
    core_triple: dict           # {"metaphor": str, "story": list[str], "eng_summary": str}
    slow_dives: list[dict]      # [{"title": str, "spoken_walkthrough": list[str], "golden_quote": str}, ...]
    tiny_code: dict             # {"real_files": list[str], "intro": str, "snippet": str, "line_by_line": list[tuple[str, str]]}
    recite_30s: str             # 30秒面试背诵版
    followups: list[dict]       # [{"q": str, "why_ask": str, "opening_line": str, "points": list[str]}, ...] # 3..5 items
    red_lines: list[str]        # 诚实红线提醒
"""
from __future__ import annotations

from collections import OrderedDict
from html import escape
from pathlib import Path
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
.jargon-card b { display: inline-block; color: var(--accent); font-size: 15.5px; margin-bottom: 4px; }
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
.line-trans { list-style: none; padding: 0; margin: 12px 0 0; }
.line-trans li { padding: 10px 14px; border-bottom: 1px dashed var(--line); font-size: 15.5px; }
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
details.qa .ans { margin-top: 14px; padding-top: 14px; border-top: 1px dashed var(--line); font-size: 16px; }
.ans ul { margin: 8px 0 10px; padding-left: 22px; }
.ans li { margin-bottom: 6px; }
.redline-box {
  background: var(--rose-soft); border-left: 4px solid var(--rose);
  padding: 14px 18px; border-radius: 0 12px 12px 0; margin-top: 18px; font-size: 15.5px; color: #881337;
}
.pager { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 12px; margin-top: 28px; }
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
    """Escape HTML, then render `inline code` and **bold** cleanly."""
    s = esc(text)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    return s


def render_tutorial(
    spec: dict,
    *,
    has_hub: bool = True,
    extra_nav_links: list[tuple[str, str]] | None = None,
    prev_spec: dict | None = None,
    next_spec: dict | None = None,
) -> str:
    group_label = spec.get("group") or spec.get("wave") or "核心精讲"
    meta_note = spec.get("meta_note") or spec.get("pr_info") or ""
    priority = spec.get("priority") or "核心"
    followups = spec["followups"]
    if not 3 <= len(followups) <= 6:
        raise ValueError(f"{spec['id']}: followups must contain 3..6 items, got {len(followups)}")

    nav_items: list[str] = []
    if has_hub:
        nav_items.append('<a class="pill" href="index.html">🏠 返回私教课总目录</a>')
    for label, href in extra_nav_links or []:
        nav_items.append(f'<a class="pill" href="{esc(href)}">{esc(label)}</a>')
    nav = f'<nav class="topnav">{"".join(nav_items)}</nav>' if nav_items else ""

    eyebrow_parts = [group_label, f"编号 {spec['id']}", priority]
    if meta_note:
        eyebrow_parts.append(meta_note)
    hero = f"""
    <header class="hero">
      <span class="eyebrow">{esc(" · ".join(eyebrow_parts))}</span>
      <h1>{esc(spec['title'])}</h1>
      <div class="soul-box">
        <b>🎯 一句话总纲（这一篇的魂）：</b>{rich(spec['one_line_soul'])}
      </div>
    </header>
    <div class="reassure-bar">
      <b>☕ 专属老师定心丸：</b>{rich(spec['reassurance'])}
    </div>
    """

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

    fq_html = ""
    for idx, fq in enumerate(followups, start=1):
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
    redlines = "".join(f"<li>{rich(r)}</li>" for r in spec.get("red_lines", []))
    redline_block = (
        f'<div class="redline-box"><b>⚠️ 诚实边界提醒（守住这里绝不翻车）：</b>'
        f'<ul style="margin:6px 0 0;padding-left:20px">{redlines}</ul></div>'
        if redlines
        else ""
    )
    sec_closing = f"""
    <section class="block">
      <h2>🎯 第五站：收尾上考场（30 秒背诵稿 + 连环追问拆解）</h2>
      <h3>① 🎤 30 秒面试背诵版（在车上念三遍，张嘴就能直接说！）</h3>
      <div class="recite-box">{rich(spec['recite_30s'])}</div>
      <h3 style="margin-top:28px">② 🔥 面试官大概率追问的 {len(followups)} 个问题 + 答题要点</h3>
      {fq_html}
      {redline_block}
    </section>
    """

    pager = ""
    if has_hub or prev_spec or next_spec:
        pager_left = (
            f'<a class="pill" href="{esc(prev_spec["id"])}.html">← 上一讲：{esc(prev_spec["id"])}</a>'
            if prev_spec
            else ('<a class="pill" href="index.html">← 返回总目录</a>' if has_hub else "")
        )
        pager_right = (
            f'<a class="pill" href="{esc(next_spec["id"])}.html">下一讲：{esc(next_spec["id"])} →</a>'
            if next_spec
            else ('<a class="pill" href="index.html">🎉 学完通关！返回总目录 →</a>' if has_hub else "")
        )
        pager = f'<div class="pager">{pager_left}{pager_right}</div>'

    footer = "<footer>专属技术讲解老师（tech-tutor）离线零外链图文讲义 · 每一处路径与机制均锚定真实源码</footer>"
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{esc(spec['id'])} 大白话精讲 · {esc(spec['title'])}</title>"
        f"<style>{STYLE}</style></head><body><main>"
        f"{nav}{hero}{sec_map}{sec_triple}{sec_dives}{sec_code}{sec_closing}{pager}{footer}"
        "</main></body></html>\n"
    )


def render_hub_index(
    specs: list[dict],
    *,
    project_title: str,
    pack_soul: str,
    pack_reassurance: str,
    roadmap_svg: str = "",
    roadmap_caption: str = "",
    extra_nav_links: list[tuple[str, str]] | None = None,
) -> str:
    groups: OrderedDict[str, list[str]] = OrderedDict()
    for idx, s in enumerate(specs, start=1):
        grp = s.get("group") or s.get("wave") or "课程列表"
        prio = s.get("priority") or "核心"
        badge_cls = "p0" if prio == "P0" else ("p1" if prio == "P1" else "")
        meta = s.get("meta_note") or s.get("pr_info") or ""
        card = f"""
        <a class="jargon-card" href="{esc(s['id'])}.html" style="display:block;color:inherit;text-decoration:none;transition:transform .15s,border-color .15s;padding:18px 20px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
            <span class="tag-badge {badge_cls}">第 {idx} 讲 · {esc(s['id'])} ({esc(prio)})</span>
            <span style="font-size:13px;color:#55667d">{esc(meta)}</span>
          </div>
          <div style="font-weight:700;color:#17253a;font-size:17.5px;margin-bottom:8px">{esc(s['title'])}</div>
          <div style="font-size:15px;color:#334155;line-height:1.7">🎯 <b>一句话抓魂：</b>{rich(s['one_line_soul'])}</div>
        </a>
        """
        groups.setdefault(grp, []).append(card)

    nav_html = ""
    if extra_nav_links:
        links = "".join(f'<a class="pill" href="{esc(href)}">{esc(lbl)}</a>' for lbl, href in extra_nav_links)
        nav_html = f'<nav class="topnav">{links}</nav>'

    map_sec = ""
    if roadmap_svg:
        cap = f'<div class="diagram-caption">{esc(roadmap_caption)}</div>' if roadmap_caption else ""
        map_sec = f'<section class="block"><h2>🗺️ 全景作战地图</h2><div class="diagram-box">{roadmap_svg}{cap}</div></section>'

    group_secs = "".join(
        f'<section class="block"><h2>{esc(g_name)}</h2><div class="jargon-grid" style="grid-template-columns:1fr">{"".join(cards)}</div></section>'
        for g_name, cards in groups.items()
    )

    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(project_title)}</title>
<style>{STYLE}
a.jargon-card:hover {{ border-color: var(--brand); transform: translateY(-2px); box-shadow: 0 8px 20px rgba(15,23,42,0.07); }}
</style></head><body><main>
{nav_html}
<header class="hero">
  <span class="eyebrow">🎧 车载听书级白话 · 每一个术语跟人话翻译 · 30 秒背诵卡直接上考场</span>
  <h1>{esc(project_title)}</h1>
  <div class="soul-box"><b>🎯 全册一句话总纲：</b>{rich(pack_soul)}</div>
</header>
<div class="reassure-bar"><b>☕ 老师先给你吃颗定心丸：</b>{rich(pack_reassurance)}</div>
{map_sec}
{group_secs}
<footer>专属技术讲解老师（tech-tutor）离线零外链构建</footer>
</main></body></html>
"""


def render_markdown_guide(specs: list[dict], *, project_title: str, pack_soul: str) -> str:
    lines: list[str] = [
        f"# 🎧 {project_title}",
        "",
        f"> 🎯 **全册一句话总纲**：{pack_soul}",
        "",
        "---",
        "",
    ]
    for idx, s in enumerate(specs, start=1):
        meta = s.get("meta_note") or s.get("pr_info") or ""
        lines.append(f"## 第 {idx} 讲 · {s['title']}（`{s['id']}`{' · ' + meta if meta else ''}）")
        lines.append("")
        lines.append(f"🎯 **一句话总纲（它的魂）**：{s['one_line_soul']}")
        lines.append("")
        lines.append(f"☕ **定心丸**：{s['reassurance']}")
        lines.append("")
        lines.append(f"📍 **你在系统地图的哪儿**：{s['map_position']}")
        lines.append("")
        lines.append("### 📖 术语人话小词典")
        for term, meaning in s["jargon_dict"]:
            lines.append(f"- **{term}**：{meaning}")
        lines.append("")
        lines.append("### 🔁 核心概念连讲三遍（刻进脑子里）")
        lines.append(f"1. **生活比喻**：{s['core_triple']['metaphor']}")
        lines.append("2. **真实翻车故事**：" + " ".join(s["core_triple"]["story"]))
        lines.append(f"3. **工程版总结**：{s['core_triple']['eng_summary']}")
        lines.append("")
        lines.append("### 🐢 难点慢放室（面试官最爱抠的坑）")
        for d_idx, dive in enumerate(s["slow_dives"], start=1):
            lines.append(f"#### 慢放 {d_idx}：{dive['title']}")
            for p in dive["spoken_walkthrough"]:
                lines.append(p)
                lines.append("")
            lines.append(f"> 💎 **面试镇场金句**：{dive['golden_quote']}")
            lines.append("")
        lines.append("### 🎯 收尾双响炮：直接背诵上考场")
        lines.append(f"**① 🎤 30 秒面试背诵版**：\n> {s['recite_30s']}")
        lines.append("")
        lines.append("**② 🔥 面试官高频追问 + 答题要点**：")
        for q_idx, fq in enumerate(s["followups"], start=1):
            lines.append(f"- **追问 {q_idx}：{fq['q']}**（*潜台词：{fq['why_ask']}*）")
            lines.append(f"  - 开口定调：{fq['opening_line']}")
            for pt in fq["points"]:
                lines.append(f"  - {pt}")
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
    pack_reassurance: str,
    md_path: Path | None = None,
    roadmap_svg: str = "",
    roadmap_caption: str = "",
    extra_nav_links: list[tuple[str, str]] | None = None,
) -> list[Path]:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    has_hub = len(specs) >= 2
    written: list[Path] = []
    for i, spec in enumerate(specs):
        prev_s = specs[i - 1] if i > 0 else None
        next_s = specs[i + 1] if i + 1 < len(specs) else None
        p = output_dir / f"{spec['id']}.html"
        p.write_text(
            render_tutorial(spec, has_hub=has_hub, extra_nav_links=extra_nav_links, prev_spec=prev_s, next_spec=next_s),
            encoding="utf-8",
        )
        written.append(p)
    if has_hub:
        hub = output_dir / "index.html"
        hub.write_text(
            render_hub_index(
                specs,
                project_title=project_title,
                pack_soul=pack_soul,
                pack_reassurance=pack_reassurance,
                roadmap_svg=roadmap_svg,
                roadmap_caption=roadmap_caption,
                extra_nav_links=extra_nav_links,
            ),
            encoding="utf-8",
        )
        written.append(hub)
    if md_path is not None:
        md_target = md_path.resolve()
        md_target.parent.mkdir(parents=True, exist_ok=True)
        md_target.write_text(render_markdown_guide(specs, project_title=project_title, pack_soul=pack_soul), encoding="utf-8")
        written.append(md_target)
    return written


def verify_html_pack(output_dir: Path) -> int:
    """Validate zero external CDN links, zero broken relative links, and mandatory teaching sections."""
    output_dir = output_dir.resolve()
    pages = sorted(output_dir.glob("*.html"))
    if not pages:
        raise AssertionError(f"No HTML files found in {output_dir}")
    required_markers = ("一句话总纲", "术语人话翻译表", "核心概念连讲三遍", "难点慢放室", "30 秒面试背诵版", "必考追问")
    for p in pages:
        html = p.read_text(encoding="utf-8")
        ext = re.findall(r'(?:src|href)="https?://[^"]+"', html)
        if ext:
            raise AssertionError(f"Forbidden external URL in {p.name}: {ext}")
        for href in re.findall(r'href="([^"#]+)"', html):
            if href.startswith(("mailto:", "javascript:")):
                continue
            target = (p.parent / href).resolve()
            if not target.is_file():
                raise AssertionError(f"Broken relative link {href!r} in {p.name} -> {target}")
        if p.name != "index.html":
            for marker in required_markers:
                if marker not in html:
                    raise AssertionError(f"Missing required teaching section {marker!r} in {p.name}")
    return len(pages)
