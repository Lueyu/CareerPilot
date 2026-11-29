#!/usr/bin/env python3
"""Rebuild docs/known-issues/reports/wave01/*.html from scripts/wave01_tutorials/."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "scripts" / "wave01_tutorials"
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

from build_tutorials_template import STYLE, esc, render_tutorial  # noqa: E402
from tutorials_01_f3_g1 import SPECS_F3_G1  # noqa: E402
from tutorials_02_i2_c6 import SPECS_I2_C6  # noqa: E402
from tutorials_03_i1_d9 import SPECS_I1_D9  # noqa: E402
from tutorials_04_c7_b7 import SPECS_C7_B7  # noqa: E402
from tutorials_05_c1_b8 import SPECS_C1_B8  # noqa: E402

ALL_SPECS = [*SPECS_F3_G1, *SPECS_I2_C6, *SPECS_I1_D9, *SPECS_C7_B7, *SPECS_C1_B8]
DEFAULT_OUT = ROOT / "docs" / "known-issues" / "reports" / "wave01"


def render_hub_index(specs: list[dict]) -> str:
    wave0_cards = []
    wave1_cards = []
    for s in specs:
        badge_cls = "p0" if s["priority"] == "P0" else "p1"
        card_html = f"""
        <a class="card" href="{esc(s['id'])}.html" style="display:block;color:inherit;text-decoration:none;transition:transform .15s,border-color .15s">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
            <span class="tag-badge {badge_cls}">{esc(s['id'])} · {esc(s['priority'])}</span>
            <span style="font-size:12.5px;color:#54657e">{esc(s['pr_info'])}</span>
          </div>
          <h4 style="margin:0 0 8px;color:#132238;font-size:17px">{esc(s['title'])}</h4>
          <p style="margin:0 0 10px;font-size:14px;color:#54657e">{esc(s['subtitle'])}</p>
          <div style="font-size:12.5px;color:#0f5c4d;font-weight:600">面试权重：{esc(s['interview_weight'])}</div>
        </a>
        """
        if s["wave"].startswith("第 0 波"):
            wave0_cards.append(card_html)
        else:
            wave1_cards.append(card_html)

    roadmap_svg = """
<svg viewBox="0 0 920 260" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="第 0 波 + 第 1 波全景演进地图">
  <rect x="10" y="10" width="900" height="240" rx="16" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="28" y="32" width="405" height="196" rx="14" fill="#eff6ff" stroke="#93c5fd"/>
  <text x="230" y="60" text-anchor="middle" fill="#1e3a8a" font-size="14.5" font-weight="bold">第 0 波 · 收口与排雷（6 项全清：本批 5 篇 + 前序 F8）</text>
  <text x="48" y="92" fill="#1e293b" font-size="12.5">· F3：GitHub Actions 2,002+ 隔离测试零豁免硬门禁</text>
  <text x="48" y="118" fill="#1e293b" font-size="12.5">· G1：structlog JSON + 轮转 + 跨异步 correlation_id</text>
  <text x="48" y="144" fill="#1e293b" font-size="12.5">· I2：ADR 0001–0012 架构取舍与量化演进阈值</text>
  <text x="48" y="170" fill="#1e293b" font-size="12.5">· C6：修复练习 Prompt 混入 Python repr 脏字面量</text>
  <text x="48" y="196" fill="#1e293b" font-size="12.5">· I1：重写 ARCHITECTURE.md + 砍死码与 5 个空壳工作流</text>

  <text x="458" y="136" text-anchor="middle" fill="#0f5c4d" font-size="28" font-weight="bold">➜</text>

  <rect x="485" y="32" width="407" height="196" rx="14" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="688" y="60" text-anchor="middle" fill="#065f46" font-size="15" font-weight="bold">第 1 波 · 原生多轮网关底座与评分护栏（5 项全清）</text>
  <text x="505" y="92" fill="#064e3b" font-size="12.5">· D9：判卷证据归一化、省略号跨度恢复与短词防绕过</text>
  <text x="505" y="118" fill="#064e3b" font-size="12.5">· C7：无状态 messages 协议 + 冻结回执 + Prefix Cache</text>
  <text x="505" y="144" fill="#064e3b" font-size="12.5">· B7：流式 tool_calls 重组 + 方言层 + 安全长连接池</text>
  <text x="505" y="170" fill="#064e3b" font-size="12.5">· C1：零外网模型感知 TokenCounter + 预冻结安全垫</text>
  <text x="505" y="196" fill="#064e3b" font-size="12.5">· B8：Strict json_schema 降级重修 + ObservationMasker</text>
</svg>
    """

    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CareerPilot 第 0 波 + 第 1 波（Agent 底座）10 篇图文实战教程总览</title>
<style>{STYLE}
a.card:hover {{ border-color: var(--brand); transform: translateY(-2px); box-shadow: 0 8px 20px rgba(15,23,42,0.07); }}
</style></head><body><main>
<nav class="topnav">
  <a class="pill" href="../../index.html">← 返回 KNOWN_ISSUES 73 项总看板</a>
  <a class="pill" href="../../timeline.html">查看波次施工时间线</a>
  <a class="pill" href="../wave1/index.html">前序安全与账本止血 16 篇报告</a>
</nav>
<header class="hero">
  <span class="eyebrow">上海 AI Agent 核心岗位冲刺 · 零基础友好 · 源码级图文精讲</span>
  <h1>第 0 波（收口排雷）+ 第 1 波（原生多轮网关与评分护栏）10 篇实战教程</h1>
  <p class="lead">每一篇都按「大白话生活类比 → SVG 架构图解与方案取舍 → 真实代码拆解 → 3 步自学实操与自测闪卡 → 60 秒面试主动出击讲法 + 面试官毒辣连环追问满分答案」编写，完全离线可读。</p>
  <div class="meta-strip">
    <div class="meta-box"><b>本次交付覆盖</b>第 0 波新 5 项（连同前序 F8 共 6/6 全清）+ 第 1 波 5/5 全清</div>
    <div class="meta-box"><b>累计已闭环</b>原安全止血 16 项 + 本次 10 项 + 5 项 ACCEPTED</div>
    <div class="meta-box"><b>质量门禁</b>独立 PR 审查 + 2,000+ 隔离测试全绿</div>
    <div class="meta-box"><b>推荐消化顺序</b>先读 I1/I2 建全局观 → 再啃 C7/B7/C1/B8/D9 核心深度</div>
  </div>
</header>

<section class="block">
  <h2>全景演进地图：这 10 项改造是如何环环相扣的？</h2>
  <div class="diagram-box">
    {roadmap_svg}
    <div class="diagram-caption">从「清死码、建门禁、串追踪」到「无状态多轮协议、流式工具重组、安全连接池、精确分词、受限解码与观察折叠」的完整工业级链路</div>
  </div>
  <div class="callout">
    <b>💡 高效备战建议（早上验收后怎么学最快？）：</b><br>
    1. <b>第一遍（30 分钟建框架）：</b>先看 <code>I1</code> 与 <code>I2</code>，把项目的整体边界与「为什么单库 PG16 + 自研薄网关」讲顺；<br>
    2. <b>第二遍（90 分钟吃透五大硬核杀手锏）：</b>精读 <code>C7 → B7 → C1 → B8 → D9</code>，每看完一篇先不看答案做底部的 3 道自测闪卡；<br>
    3. <b>第三遍（考前模拟对练）：</b>把每篇第 5 节的「60 秒主动讲法」和「面试官追问」大声脱稿复述一遍——里面埋好的踩坑细节（如 Round-Robin DNS 空闲连接驱逐、tiktoken 冷启动外网阻塞、Strict Schema 默认值非空陷阱、Prefix KV-Cache 观察折叠不变性）每一条都是区分初级调包侠与资深 Agent 工程师的分水岭！
  </div>
</section>

<section class="block">
  <h2>第 0 波 · 收口与排雷（5 篇）</h2>
  <div class="grid-2">{''.join(wave0_cards)}</div>
</section>

<section class="block">
  <h2>第 1 波 · 原生多轮网关底座与评分护栏（5 篇）</h2>
  <div class="grid-2">{''.join(wave1_cards)}</div>
</section>

<footer>CareerPilot 工业级 Agent 实战图文教程库 · 本地零外部依赖单页构建</footer>
</main></body></html>
"""


def build_all(output_dir: Path = DEFAULT_OUT) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for spec in ALL_SPECS:
        path = output_dir / f"{spec['id']}.html"
        path.write_text(render_tutorial(spec), encoding="utf-8")
        written.append(path)
    hub = output_dir / "index.html"
    hub.write_text(render_hub_index(ALL_SPECS), encoding="utf-8")
    written.append(hub)
    return written


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    files = build_all(args.out.resolve())
    print(f"Generated {len(files)} HTML files in {args.out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
