"""CLI 入口：`python -m app.ai.llm.prompts snapshot|diff`。"""
import sys

from app.ai.llm.prompts.registry import _cli

if __name__ == "__main__":
    raise SystemExit(_cli(sys.argv[1:]))
