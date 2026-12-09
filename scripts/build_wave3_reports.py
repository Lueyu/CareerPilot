#!/usr/bin/env python3
"""Build Wave 3 standalone offline HTML tutorial pack (`docs/known-issues/reports/wave3/`)
and `docs/known-issues/WAVE3_STUDY_GUIDE.md`, then run `verify_html_pack` gates.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "scripts" / "wave3_tutorials"
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

from html_renderer_template import build_tutorial_pack, verify_html_pack  # noqa: E402
from specs_01_rag import SPECS_RAG  # noqa: E402
from specs_02_agent import SPECS_AGENT  # noqa: E402
from specs_03_memory import SPECS_MEMORY  # noqa: E402
from specs_04_routing_workflow import SPECS_ROUTING_WORKFLOW  # noqa: E402

ALL_WAVE3_SPECS = [
    *SPECS_RAG,
    *SPECS_AGENT,
    *SPECS_MEMORY,
    *SPECS_ROUTING_WORKFLOW,
]

ROADMAP_SVG = """<svg viewBox="0 0 920 290" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="第 3 波 9 讲四大主战役全景路线图">
  <rect x="8" y="8" width="904" height="274" rx="18" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="24" y="28" width="210" height="234" rx="14" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="129" y="56" text-anchor="middle" fill="#1e3a8a" font-size="13.5" font-weight="bold">📚 战役一 · 四阶段 Hybrid RAG</text>
  <text x="36" y="86" fill="#334155" font-size="12">• A1 庖丁切块 + 父子页眉</text>
  <text x="36" y="110" fill="#334155" font-size="12">• jieba BM25 + HNSW + RRF</text>
  <text x="36" y="134" fill="#334155" font-size="12">• Cross-Encoder 精排拒答门</text>
  <text x="36" y="162" fill="#1d4ed8" font-size="11.5" font-weight="bold">Recall@12: 0.6379 → 0.9899</text>
  <text x="36" y="192" fill="#334155" font-size="12">• A6 三维联合记忆排序</text>
  <text x="36" y="216" fill="#0f6251" font-size="11.5">Relevance×Importance×Decay</text>
  <text x="36" y="240" fill="#64748b" font-size="11">分类型半衰期 + 非零保底地板</text>

  <rect x="248" y="28" width="222" height="234" rx="14" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="359" y="56" text-anchor="middle" fill="#92400e" font-size="13.5" font-weight="bold">🕵️ 战役二 · 受限 Agent + HITL</text>
  <text x="260" y="86" fill="#78350f" font-size="12">• B1 ≤5轮三重预算 ReAct 环</text>
  <text x="260" y="110" fill="#78350f" font-size="12">• 错误观察自愈 + 保 KV-Cache</text>
  <text x="260" y="138" fill="#78350f" font-size="12">• K2 三大写提案幂等审批账本</text>
  <text x="260" y="162" fill="#b45309" font-size="11.5" font-weight="bold">Figma 72:134 ToolProposalCard</text>
  <text x="260" y="190" fill="#78350f" font-size="12">• K1 20 任务多步轨迹评测集</text>
  <text x="260" y="216" fill="#065f46" font-size="11.5" font-weight="bold">完成率 0.10 → 1.00 (消融 0.65)</text>
  <text x="260" y="240" fill="#64748b" font-size="11">越权与未批直写 100% 拦截</text>

  <rect x="484" y="28" width="196" height="234" rx="14" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="582" y="56" text-anchor="middle" fill="#065f46" font-size="13.5" font-weight="bold">🧠 战役三 · 双向记忆闭环</text>
  <text x="496" y="86" fill="#064e3b" font-size="12">• C5 拔除 GET /memory 写毒刺</text>
  <text x="496" y="112" fill="#064e3b" font-size="12">• 全类型 ACTIVE 带预算注入</text>
  <text x="496" y="138" fill="#064e3b" font-size="12">• 回合后提取 + 单例槽位检测</text>
  <text x="496" y="166" fill="#0f6251" font-size="11.5" font-weight="bold">supersedes_id 原子新旧更替</text>
  <text x="496" y="192" fill="#064e3b" font-size="12">• 下游依赖级联失效</text>
  <text x="496" y="218" fill="#be123c" font-size="11.5" font-weight="bold">撤回 DISMISSED 下一轮零引用</text>
  <text x="496" y="240" fill="#64748b" font-size="11">附 E2E 生命周期回执报告</text>

  <rect x="694" y="28" width="202" height="234" rx="14" fill="#f5f3ff" stroke="#c4b5fd"/>
  <text x="795" y="56" text-anchor="middle" fill="#5b21b6" font-size="13.5" font-weight="bold">🧭 战役四 · 路由与条件状态图</text>
  <text x="706" y="86" fill="#4c1d95" font-size="12">• B2 双端共享契约 + 三级路由</text>
  <text x="706" y="110" fill="#5b21b6" font-size="11.5" font-weight="bold">零泄漏盲测 F1: 0.33 → 0.97</text>
  <text x="706" y="138" fill="#4c1d95" font-size="12">• B4 显式 active_mode 破粘性</text>
  <text x="706" y="164" fill="#4c1d95" font-size="12">• B3 确定性信号双条件状态图</text>
  <text x="706" y="190" fill="#5b21b6" font-size="11.5" font-weight="bold">追问(≤2) / 提示(≤1) / 提前收敛</text>
  <text x="706" y="216" fill="#4c1d95" font-size="11.5">Figma 72:171 状态横幅实时联动</text>
  <text x="706" y="240" fill="#64748b" font-size="11">严守乐观锁与 LLM 零写状态红线</text>
</svg>"""


def _inject_cross_nav(output_dir: Path) -> None:
    """Add convenient back-links to KNOWN_ISSUES board & timeline in Wave 3 index.html."""
    idx_path = output_dir / "index.html"
    html = idx_path.read_text(encoding="utf-8")
    nav_bar = (
        '<nav class="topnav">'
        '<a class="pill" href="../../index.html">← 返回短板总看板</a>'
        '<a class="pill" href="../../timeline.html">📅 查看波次时间线</a>'
        '<a class="pill" href="../wave01/index.html">📘 第 0+1 波底座 10 讲</a>'
        "</nav>\n"
    )
    if 'href="../../index.html"' not in html:
        html = html.replace("<main>\n", f"<main>\n{nav_bar}", 1)
        idx_path.write_text(html, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "docs" / "known-issues" / "reports" / "wave3",
    )
    parser.add_argument(
        "--md-path",
        type=Path,
        default=ROOT / "docs" / "known-issues" / "WAVE3_STUDY_GUIDE.md",
    )
    args = parser.parse_args()

    build_tutorial_pack(
        specs=ALL_WAVE3_SPECS,
        output_dir=args.out_dir,
        md_path=args.md_path,
        project_title="InterviewBuddy 第 3 波（三大王牌主战役）9 堂通关私教课",
        pack_soul=(
            "这 9 堂课一口气立住了高级 AI Agent 工程师最核心的三根顶梁柱："
            "① 结构化父子切块 + BM25/HNSW/RRF/Rerank 四阶段消融 RAG（Recall@12 0.9899）；"
            "② 戴三重硬预算紧箍咒的受限 ReAct + 幂等 HITL 写审批账本 + 20 题多步轨迹评测；"
            "③ 零副作用双向演化 Memory + 三级混合意图路由（F1 0.9693）+ 确定性信号驱动的条件状态图！"
        ),
        pack_reassurance=(
            "不用怕内容多！面试前如果只有 15 分钟热身，直接先看 A1（四阶段 RAG 消融）、B1+K2（受限 ReAct 与幂等写审批）、"
            "C5（记忆冲突顶替）和 B2/B3（三级路由 + 条件状态图）。每篇结尾都有「30 秒张嘴就背卡」和面试官连环追问拆招，读完底气拉满！"
        ),
        roadmap_svg=ROADMAP_SVG,
    )
    _inject_cross_nav(args.out_dir)
    summary = verify_html_pack(args.out_dir)
    print(f"Verified Wave 3 tutorial pack: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
