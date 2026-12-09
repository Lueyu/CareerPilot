#!/usr/bin/env python3
"""Build Wave 4 standalone offline HTML tutorial pack (`docs/known-issues/reports/wave4/`)
and `docs/known-issues/WAVE4_STUDY_GUIDE.md`, then run `verify_html_pack` gates.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "scripts" / "wave4_tutorials"
if str(PKG_DIR) not in sys.path:
    sys.path.insert(0, str(PKG_DIR))

from html_renderer_v2 import (  # noqa: E402
    build_tutorial_pack,
    render_wave4_hub_index,
    verify_html_pack,
)
from specs_01_cache_ttft import SPECS_TRACK_4A  # noqa: E402
from specs_02_context_overflow import SPECS_TRACK_4B  # noqa: E402
from specs_03_observability import SPECS_TRACK_4C  # noqa: E402
from specs_04_reliability_eval import SPECS_TRACK_4D  # noqa: E402

ALL_WAVE4_SPECS = [
    *SPECS_TRACK_4A,
    *SPECS_TRACK_4B,
    *SPECS_TRACK_4C,
    *SPECS_TRACK_4D,
]

ROADMAP_SVG = """<svg viewBox="0 0 920 275" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="第 4 波 9 讲四条并进轨道全景路线图">
  <rect x="8" y="8" width="904" height="259" rx="18" fill="#f8fafc" stroke="#cbd5e1"/>
  <rect x="24" y="26" width="208" height="223" rx="14" fill="#eef4ff" stroke="#93c5fd"/>
  <text x="128" y="54" text-anchor="middle" fill="#1e3a8a" font-size="13" font-weight="bold">4-A · 成本与 TTFT 优化</text>
  <text x="36" y="82" fill="#334155" font-size="11.8">• C3 前缀缓存 + 方言适配</text>
  <text x="36" y="106" fill="#1d4ed8" font-size="11.3" font-weight="bold">  热轮次命中率 85.69%</text>
  <text x="36" y="132" fill="#334155" font-size="11.8">• 确定性 Grading Cache</text>
  <text x="36" y="156" fill="#065f46" font-size="11.3" font-weight="bold">  调用 -80% · 25/25 零漂移</text>
  <text x="36" y="184" fill="#334155" font-size="11.8">• E4 独立子会话并发 gather</text>
  <text x="36" y="208" fill="#1d4ed8" font-size="11.3" font-weight="bold">  1.87x / RAG 指纹 2.70x</text>

  <rect x="246" y="26" width="208" height="223" rx="14" fill="#ecfdf5" stroke="#6ee7b7"/>
  <text x="350" y="54" text-anchor="middle" fill="#065f46" font-size="13" font-weight="bold">4-B · 长程记忆与隔离</text>
  <text x="258" y="82" fill="#334155" font-size="11.8">• C2 Pinned Facts 永不裁剪</text>
  <text x="258" y="106" fill="#334155" font-size="11.8">  + Epoch 分块 Rolling Summary</text>
  <text x="258" y="134" fill="#065f46" font-size="11.3" font-weight="bold">  24轮三档预算保留 0%→100%</text>
  <text x="258" y="160" fill="#0f6251" font-size="11.3">  纠正旧槽位清理 · 前缀恒定</text>
  <text x="258" y="188" fill="#334155" font-size="11.8">• D6 LLM_CONTEXT_TOO_LONG</text>
  <text x="258" y="212" fill="#be123c" font-size="11.3" font-weight="bold">  工具观察瘦身单次救回</text>

  <rect x="468" y="26" width="208" height="223" rx="14" fill="#f5f3ff" stroke="#c4b5fd"/>
  <text x="572" y="54" text-anchor="middle" fill="#5b21b6" font-size="13" font-weight="bold">4-C · OTel + Prometheus</text>
  <text x="480" y="82" fill="#334155" font-size="11.8">• K3 OTel GenAI 语义规范</text>
  <text x="480" y="106" fill="#334155" font-size="11.8">  父子树拓扑 + 瀑布回放</text>
  <text x="480" y="132" fill="#5b21b6" font-size="11.3" font-weight="bold">  Figma 先行 · OTLP JSON导出</text>
  <text x="480" y="160" fill="#334155" font-size="11.8">• G2 Owner 鉴权 /metrics</text>
  <text x="480" y="186" fill="#5b21b6" font-size="11.3" font-weight="bold">  404/__unmatched__ 低基数</text>
  <text x="480" y="212" fill="#334155" font-size="11.3">  HTTP/LLM + 3 队列年龄监控</text>

  <rect x="690" y="26" width="206" height="223" rx="14" fill="#fff8eb" stroke="#fcd34d"/>
  <text x="793" y="54" text-anchor="middle" fill="#92400e" font-size="13" font-weight="bold">4-D · 高可用与影子校准</text>
  <text x="702" y="82" fill="#334155" font-size="11.8">• F1 共享 PG Outbox 防双付</text>
  <text x="702" y="106" fill="#065f46" font-size="11.3" font-weight="bold">  kill -9 跨机 0 重复付费</text>
  <text x="702" y="132" fill="#334155" font-size="11.8">• F4 优雅排水 + Pre-RPC 退单</text>
  <text x="702" y="156" fill="#92400e" font-size="11.3" font-weight="bold">  492ms 释租(vs 45s/180s)</text>
  <text x="702" y="184" fill="#334155" font-size="11.8">• D5 只读 Shadow Judge</text>
  <text x="702" y="208" fill="#be123c" font-size="11.3" font-weight="bold">  100% 不改写正式分与快照</text>
</svg>"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "docs" / "known-issues" / "reports" / "wave4",
    )
    parser.add_argument(
        "--md-path",
        type=Path,
        default=ROOT / "docs" / "known-issues" / "WAVE4_STUDY_GUIDE.md",
    )
    args = parser.parse_args()

    extra_nav = [
        ("📋 短板总看板", "../../index.html"),
        ("📅 波次时间线", "../../timeline.html"),
        ("🚀 第 3 波 9 讲", "../wave3/index.html"),
    ]
    project_title = "InterviewBuddy 第 4 波（工程化纵深与可观测进阶）9 堂通关精讲"
    pack_soul = (
        "第 4 波把前三波立住的 RAG/Agent/Memory 底座彻底打造成可上线、抗崩溃、可观测、能算账的生产级 AI 系统："
        "4-A 前缀与批改双层缓存 + 并发取证压低成本与 TTFT；"
        "4-B 钉死核心约束与 Epoch 稳态摘要 + 超窗隔离重算；"
        "4-C OTel GenAI 父子树瀑布回放 + 低基数 Prometheus 指标；"
        "4-D 共享 PG Outbox 跨机防双付 + 信号/stop-file 优雅排水 + 只读影子复评。"
    )
    pack_reassurance = (
        "每讲默认开启舒适夜间护眼阅读，右上角支持一键切换日间模式与「🎯 面试自测模式」（先遮罩答案自己张嘴讲，点击即核对）。"
        "如果时间紧张，优先精读 C3（缓存机制与防 400）、C2（长程约束 vs KV-Cache）、K3（OTel 父子树）和 F1/F4（跨机 Outbox 与优雅排水）。"
    )

    build_tutorial_pack(
        specs=ALL_WAVE4_SPECS,
        output_dir=args.out_dir,
        md_path=args.md_path,
        project_title=project_title,
        pack_soul=pack_soul,
        pack_reassurance=pack_reassurance,
        hub_href="index.html",
        extra_nav_links=extra_nav,
    )

    hub_html = render_wave4_hub_index(
        ALL_WAVE4_SPECS,
        project_title=project_title,
        pack_soul=pack_soul,
        pack_reassurance=pack_reassurance,
        roadmap_svg=ROADMAP_SVG,
        roadmap_caption="InterviewBuddy 第 4 波 4 条并进轨道 · 9 项工程化纵深改造与真实基准量化成果总览",
        extra_nav_links=extra_nav,
    )
    hub_path = args.out_dir.resolve() / "index.html"
    hub_path.write_text(hub_html, encoding="utf-8")

    count = verify_html_pack(args.out_dir)
    print(f"[wave4-reports-ok] Built {count} HTML files in {args.out_dir} and guide {args.md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
