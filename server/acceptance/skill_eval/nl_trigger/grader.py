"""Per-skill executable grader wrapper for `nl_trigger` (11-Skill Natural Language Trigger Eval)."""
from __future__ import annotations

from pathlib import Path
import sys

SERVER_ROOT = Path(__file__).resolve().parents[3]
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

from acceptance.skill_eval.grader import main as _shared_main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(_shared_main(["--skill", "nl_trigger", *sys.argv[1:]]))
