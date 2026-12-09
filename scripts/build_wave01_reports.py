#!/usr/bin/env python3
"""Rebuild docs/known-issues/reports/wave01/*.html and docs/known-issues/WAVE01_STUDY_GUIDE.md."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "scripts" / "wave01_tutorials"
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

from build_tutorials_template import STYLE, esc, render_tutorial, rich  # noqa: E402
from tutorials_01_f3_g1 import SPECS_F3_G1  # noqa: E402
from tutorials_02_i2_c6 import SPECS_I2_C6  # noqa: E402
from tutorials_03_i1_d9 import SPECS_I1_D9  # noqa: E402
from tutorials_04_c7_b7 import SPECS_C7_B7  # noqa: E402
from tutorials_05_c1_b8 import SPECS_C1_B8  # noqa: E402

ALL_SPECS = [*SPECS_F3_G1, *SPECS_I2_C6, *SPECS_I1_D9, *SPECS_C7_B7, *SPECS_C1_B8]
DEFAULT_OUT = ROOT / "docs" / "known-issues" / "reports" / "wave01"
DEFAULT_MD = ROOT / "docs" / "known-issues" / "WAVE01_STUDY_GUIDE.md"


def render_hub_index(specs: list[dict]) -> str:
    wave0_cards = []
    wave1_cards = []
    for idx, s in enumerate(specs, start=1):
        badge_cls = "p0" if s["priority"] == "P0" else "p1"
        card_html = f"""
        <a class="jargon-card" href="{esc(s['id'])}.html" style="display:block;color:inherit;text-decoration:none;transition:transform .15s,border-color .15s;padding:18px 20px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
            <span class="tag-badge {badge_cls}">第 {idx} 讲 · {esc(s['id'])} ({esc(s['priority'])})</span>
            <span style="font-size:13px;color:#55667d">{esc(s['pr_info'])}</span>
          </div>
          <div style="font-weight:700;color:#17253a;font-size:17.5px;margin-bottom:8px">{esc(s['title'])}</div>
          <div style="font-size:15px;color:#334155;line-height:1.7">🎯 <b>一句话抓魂：</b>{rich(s['one_line_soul'])}</div>
        </a>
        """
        if s["wave"].startswith("第 0 波"):
            wave0_cards.append(card_html)
        else:
            wave1_cards.append(card_html)

    roadmap_svg = """
<svg viewBox="0 0 920 250" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="10 讲通关路线大图">
  <rect x="10" y="10" width="900" height="230" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="28" y="30" width="405" height="190" rx="14" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="230" y="58" text-anchor="middle" fill="#1e3a8a" font-size="14.5" font-weight="bold">🧹 上半册 · 第 0 波：先把家里打扫干净再迎客（全 6 项清零）</text>
  <text x="46" y="88" fill="#1e293b" font-size="12.5">第 1 讲 F3：不许跳题的自动质检流水线（附 2 个 Linux 大坑）</text>
  <text x="46" y="114" fill="#1e293b" font-size="12.5">第 2 讲 G1：给异步任务戴上「医院就诊手环」串起全链路</text>
  <text x="46" y="140" fill="#1e293b" font-size="12.5">第 3 讲 I2：12 份架构军令状（把「没做」讲成「主动克制」）</text>
  <text x="46" y="166" fill="#1e293b" font-size="12.5">第 4 讲 C6：撕掉练习题干上的 Python 列表代码标签</text>
  <text x="46" y="192" fill="#1e293b" font-size="12.5">第 5 讲 I1：拆掉 5 个空壳按钮，重画真材实料架构总图</text>

  <text x="458" y="132" text-anchor="middle" fill="#0f6251" font-size="28" font-weight="bold">➜</text>

  <rect x="485" y="30" width="407" height="190" rx="14" fill="#e8f6f2" stroke="#6ee7b7"/>
  <text x="688" y="58" text-anchor="middle" fill="#065f46" font-size="14.5" font-weight="bold">🚀 下半册 · 第 1 波：换上百万级 Agent 发动机底座（5 项全清）</text>
  <text x="503" y="88" fill="#064e3b" font-size="12.5">第 6 讲 D9：法官核对笔录标尺（防换行误伤 + 堵死单字“的”）</text>
  <text x="503" y="114" fill="#064e3b" font-size="12.5">第 7 讲 C7：分格活页夹 + 独立塑封小票（保缓存、零串账）</text>
  <text x="503" y="140" fill="#064e3b" font-size="12.5">第 8 讲 B7：流式工具拼乐高 + 方言官 + 防偷家 ETC 连接池</text>
  <text x="503" y="166" fill="#064e3b" font-size="12.5">第 9 讲 C1：拔网线也不死机的机场精密行李秤（Token 计数器）</text>
  <text x="503" y="192" fill="#064e3b" font-size="12.5">第 10 讲 B8：防呆电子税表 + 不破缓存的侦探卷宗折叠夹</text>
</svg>
    """

    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>专属老师大白话精讲 · InterviewBuddy 第 0+1 波 10 堂通关私教课</title>
<style>{STYLE}
a.jargon-card:hover {{ border-color: var(--brand); transform: translateY(-2px); box-shadow: 0 8px 20px rgba(15,23,42,0.07); }}
</style></head><body><main>
<nav class="topnav">
  <a class="pill" href="../../index.html">← 返回 73 项短板总看板</a>
  <a class="pill" href="../../timeline.html">📅 查看波次时间线</a>
  <a class="pill" href="../wave1/index.html">🛡️ 前序安全止血 16 篇报告</a>
</nav>
<header class="hero">
  <span class="eyebrow">🎧 车载听书级白话 · 每一个术语跟人话翻译 · 30 秒背诵卡直接上考场</span>
  <h1>InterviewBuddy 第 0 波 + 第 1 波（Agent 底座）10 堂通关私教课</h1>
  <div class="soul-box">
    <b>🎯 全册一句话总纲：</b>这 10 堂课其实就干了两件大事——<b>上半场（第 0 波）把家里假布景拆掉、装上监控探头和质检线，保证绝不穿帮；下半场（第 1 波）把老式传声筒彻底换成支持多轮角色、流式拼工具、不断流连接池、精确算账、防呆填表和自动叠旧档案的现代工业级 Agent 发动机！</b>
  </div>
</header>

<div class="reassure-bar">
  <b>☕ 老师先给你吃颗定心丸：</b>不用一口气背完 10 篇！如果今天时间紧，<b>直接先点下半册的第 7、8、10、6 讲（<code>C7 → B7 → B8 → D9</code>）</b>——这四篇是上海 65~75w AI Agent 岗面试官最爱追着问的「硬通货」。每一篇最后都给你备好了<b>「30 秒张嘴就能背的口语稿」</b>，在车上念三遍就能变成本能反应！
</div>

<section class="block">
  <h2>🗺️ 全景作战地图：先看清这 10 块拼图是怎么咬合在一起的</h2>
  <div class="diagram-box">
    {roadmap_svg}
    <div class="diagram-caption">注：第 0 波第 6 项 F8（租约续期与回执）已收录于前序 16 篇安全止血报告中，至此第 0 波 6/6、第 1 波 5/5 全部通关！</div>
  </div>
</section>

<section class="block">
  <h2>🧹 上半册 · 第 0 波：收口与排雷（第 1 ~ 5 讲）</h2>
  <div class="jargon-grid" style="grid-template-columns:1fr">{''.join(wave0_cards)}</div>
</section>

<section class="block">
  <h2>🚀 下半册 · 第 1 波：原生多轮网关底座与评分护栏（第 6 ~ 10 讲 · 面试重中之重！）</h2>
  <div class="jargon-grid" style="grid-template-columns:1fr">{''.join(wave1_cards)}</div>
</section>

<footer>InterviewBuddy 专属技术老师大白话精讲 · 离线零外链构建</footer>
</main></body></html>
"""


def render_markdown_guide(specs: list[dict]) -> str:
    lines: list[str] = [
        "# 🎧 InterviewBuddy 第 0 波 + 第 1 波：专属技术老师白话通关总讲义",
        "",
        "> **阅读/听书指南**：这份文档把全部 10 堂私教课串成了一本连续的「老友唠嗑讲义」。每一个专业词后面都紧跟人话翻译；核心概念用「生活比喻 + 翻车故事 + 工程总结」连讲三遍；最后附带直接能背的 **30 秒面试稿** 和 **连环追问拆解**。",
        "> 网页图文版（含 SVG 架构图）：`docs/known-issues/reports/wave01/index.html`（本地预览：`http://127.0.0.1:18863/reports/wave01/index.html`）",
        "",
        "## 🗺️ 全册一句话总纲（先看森林，再看树木）",
        "",
        "咱们这一整晚干完的第 0 波 + 第 1 波，说破天其实就干了**两件大事**：",
        "1. **上半场（第 0 波：大扫除排雷）**：把家里容易被面试官一眼戳穿的假按钮拆掉（`I1`）、把露在菜盘子外面的代码标签撕掉（`C6`）、给所有异步任务戴上医院追踪手环（`G1`）、装上不许跳题的自动改卷流水线（`F3`），再写好 12 份为什么这么设计的说明书（`I2`）。",
        "2. **下半场（第 1 波：换装工业级 Agent 发动机）**：把以前「所有对话搅成一锅粥塞进单条消息」的老传声筒，彻底换成**分格活页夹 + 独立塑封小票**（`C7`），打通**流式工具碎片拼图 + 多国方言官 + 防偷家不断流连接池**（`B7`），配上**断网不死机的精密行李秤**（`C1`）、**防呆电子税表 + 不破缓存的侦探卷宗折叠夹**（`B8`），最后给考卷法官配一把**既不冤枉好人也不放过单字「的」的证物标尺**（`D9`）！",
        "",
        "---",
        "",
    ]
    for idx, s in enumerate(specs, start=1):
        lines.append(f"## 第 {idx} 讲 · {s['title']}（`{s['id']}` · {s['pr_info']}）")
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


def build_all(output_dir: Path = DEFAULT_OUT, md_path: Path = DEFAULT_MD) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for i, spec in enumerate(ALL_SPECS):
        prev_spec = ALL_SPECS[i - 1] if i > 0 else None
        next_spec = ALL_SPECS[i + 1] if i + 1 < len(ALL_SPECS) else None
        path = output_dir / f"{spec['id']}.html"
        path.write_text(render_tutorial(spec, prev_spec=prev_spec, next_spec=next_spec), encoding="utf-8")
        written.append(path)
    hub = output_dir / "index.html"
    hub.write_text(render_hub_index(ALL_SPECS), encoding="utf-8")
    written.append(hub)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_markdown_guide(ALL_SPECS), encoding="utf-8")
    written.append(md_path)
    return written


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--md", type=Path, default=DEFAULT_MD)
    args = parser.parse_args()
    files = build_all(args.out.resolve(), args.md.resolve())
    print(f"Generated {len(files)} files (11 HTML + 1 Markdown Study Guide)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
