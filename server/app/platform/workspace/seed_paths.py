"""共享公开题库种子文件路径常量（支持测试在入口脚本上的动态覆写）。"""
from __future__ import annotations

from pathlib import Path
import sys

BANK_PATH = Path(__file__).resolve().parents[4] / "web" / "src" / "data" / "bank.json"


def resolve_bank_path() -> Path:
    seed_mod = sys.modules.get("app.entrypoints.seed")
    if seed_mod is not None and hasattr(seed_mod, "BANK_PATH"):
        return seed_mod.BANK_PATH
    return BANK_PATH
