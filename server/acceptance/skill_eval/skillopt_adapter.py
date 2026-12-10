"""Official Microsoft SkillOpt (ReflACT) Benchmark Adapter for InterviewBuddy Vertical Skills.

Bridges `server/acceptance/skill_eval/<skill>/eval_cases.json` (train:25 / val:15 / regression:10)
into Microsoft Research's `skillopt.envs.base.EnvAdapter` + `skillopt.datasets.base.SplitDataLoader`
so `ReflACTTrainer` trains Markdown skill instructions (`best_skill.md`) with train-only reflection,
held-out `val` gating, and untouched `regression` testing.

Imports of `skillopt` are guarded so standard backend CI passes even when `skillopt` is not installed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from typing import Any

try:
    from skillopt.datasets.base import BatchSpec, SplitDataLoader  # type: ignore[import-not-found]
    from skillopt.envs.base import EnvAdapter  # type: ignore[import-not-found]
    _SKILLOPT_AVAILABLE = True
except ImportError:  # pragma: no cover - optional training dependency
    _SKILLOPT_AVAILABLE = False

    class BatchSpec:  # type: ignore[no-redef]
        payload: list[dict[str, Any]] | None = None

    class SplitDataLoader:  # type: ignore[no-redef]
        def __init__(self, split_dir: str = "", split_mode: str = "split_dir", seed: int = 42) -> None:
            self.split_dir = split_dir
            self.split_mode = split_mode
            self.seed = seed

        def setup(self, cfg: dict[str, Any]) -> None:
            pass

    class EnvAdapter:  # type: ignore[no-redef]
        def setup(self, cfg: dict[str, Any]) -> None:
            pass

from acceptance.skill_eval.compare import compare_reports, render_compare_markdown
from acceptance.skill_eval.grader import render_review_sheet_markdown, run_grader
from acceptance.skill_eval.judge import evaluate_with_user_judge
from acceptance.skill_eval.schema import (
    BudgetTracker,
    grade_case_response,
    load_eval_cases,
    resolve_eval_llm_configs,
)
from acceptance.skill_eval.sut import run_skill_task_sut
from app.domains.study.builtin_skills import SKILL_SPECS_BY_ID, get_skill_spec

ALLOWED_SKILL_IDS = tuple(SKILL_SPECS_BY_ID.keys())

SKILL_EVAL_ROOT = Path(__file__).resolve().parent


def materialize_skillopt_split_dir(cases_path: Path, split_dir: Path) -> Path:
    """Materialize InterviewBuddy `train / val / regression` splits into SkillOpt `train / val / test` dirs."""
    all_cases = load_eval_cases(cases_path, split="all")
    mapping = {
        "train": [c for c in all_cases if c.get("split") == "train"],
        "val": [c for c in all_cases if c.get("split") == "val"],
        "test": [c for c in all_cases if c.get("split") == "regression"],
    }
    for sp_name, items in mapping.items():
        d = split_dir / sp_name
        d.mkdir(parents=True, exist_ok=True)
        (d / "cases.json").write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return split_dir


def export_seed_skill_md(skill_id: str, dest: Path) -> Path:
    """Export baseline `builtin_skills.py` directive into clean SkillOpt Markdown seed."""
    spec = get_skill_spec(skill_id)
    if spec is None:
        raise ValueError(f"Unknown builtin skill: {skill_id}")
    content = (
        f"# InterviewBuddy Skill: /{spec.id} ({spec.title_zh} / {spec.title_en})\n\n"
        f"## 中文执行指令 (Chinese Protocol)\n"
        f"{spec.directive_zh.strip()}\n\n"
        f"## English Execution Protocol\n"
        f"{spec.directive_en.strip()}\n\n"
        f"## Output & Tool Discipline\n"
        f"- Follow the user's language (respond in Chinese for Chinese inputs, English for English inputs).\n"
        f"- Never fabricate metrics, source code lines, or user experiences not present in the conversation.\n"
        f"- Execute required tools cleanly and synthesize a complete, directly usable final answer in one turn.\n"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")
    return dest


class InterviewBuddySkillDataLoader(SplitDataLoader):
    """SkillOpt SplitDataLoader consuming materialized InterviewBuddy vertical Skill JSON splits."""

    def load_split_items(self, split_path: str) -> list[dict[str, Any]]:
        p = Path(split_path) / "cases.json"
        if not p.is_file():
            json_files = sorted(Path(split_path).glob("*.json"))
            if not json_files:
                raise FileNotFoundError(f"No cases.json found in {split_path}")
            p = json_files[0]
        raw = json.loads(p.read_text(encoding="utf-8-sig"))
        out: list[dict[str, Any]] = []
        for c in raw:
            item = dict(c)
            item["id"] = str(c["id"])
            item["task_type"] = str(c.get("category") or "general")
            checks_desc = "; ".join(
                f"{ch.get('type')}({', '.join(f'{k}={v}' for k, v in ch.items() if k != 'type')})"
                for ch in (c.get("checks") or [])
            )
            item["reference_text"] = (
                f"Skill Objective: {c.get('objective') or ''}\n"
                f"Expected Steps: {c.get('expect_steps') or []}\n"
                f"Hard & Rubric Checks: {checks_desc}"
            )
            out.append(item)
        return out


class InterviewBuddySkillOptAdapter(EnvAdapter):
    """Microsoft SkillOpt EnvAdapter wrapping InterviewBuddy's production SUT + Dual-Track Grader."""

    def __init__(
        self,
        *,
        skill_id: str,
        split_dir: str,
        target_cfg: dict[str, Any],
        judge_cfg: dict[str, Any],
        budget: BudgetTracker,
        workers: int = 5,
        analyst_workers: int = 4,
        minibatch_size: int = 6,
        edit_budget: int = 4,
        failure_only: bool = False,
        seed: int = 42,
    ) -> None:
        self.skill_id = skill_id
        self.target_cfg = dict(target_cfg)
        self.judge_cfg = dict(judge_cfg)
        self.budget = budget
        self.workers = max(1, int(workers))
        self.analyst_workers = max(1, int(analyst_workers))
        self.minibatch_size = max(1, int(minibatch_size))
        self.edit_budget = max(1, int(edit_budget))
        self.failure_only = bool(failure_only)
        self.dataloader = InterviewBuddySkillDataLoader(
            split_dir=split_dir,
            split_mode="split_dir",
            seed=seed,
        )

    def setup(self, cfg: dict[str, Any]) -> None:
        super().setup(cfg)
        self.dataloader.setup(cfg)

    def get_dataloader(self):
        return self.dataloader

    def build_env_from_batch(self, batch: BatchSpec, **kwargs: Any) -> list[dict[str, Any]]:
        return list(batch.payload or [])

    def build_train_env(self, batch_size: int, seed: int, **kwargs: Any) -> list[dict[str, Any]]:
        batch = self.dataloader.build_train_batch(batch_size=batch_size, seed=seed, **kwargs)
        return self.build_env_from_batch(batch, **kwargs)

    def build_eval_env(self, env_num: int, split: str, seed: int, **kwargs: Any) -> list[dict[str, Any]]:
        batch = self.dataloader.build_eval_batch(env_num=env_num, split=split, seed=seed, **kwargs)
        return self.build_env_from_batch(batch, **kwargs)

    def get_task_types(self) -> list[str]:
        items = list(getattr(self.dataloader, "train_items", []) or [])
        types = sorted({str(it.get("task_type") or "general") for it in items})
        return types or [self.skill_id]

    async def _rollout_batch_async(
        self,
        items: list[dict[str, Any]],
        skill_content: str,
        prediction_dir: Path,
    ) -> list[dict[str, Any]]:
        sem = asyncio.Semaphore(self.workers)

        async def _run_one(item: dict[str, Any]) -> dict[str, Any]:
            cid = str(item["id"])
            task_dir = prediction_dir / cid
            task_dir.mkdir(parents=True, exist_ok=True)
            if self.budget.exceeded():
                return {
                    "id": cid,
                    "hard": 0,
                    "soft": 0.0,
                    "predicted_answer": "",
                    "task_description": str(item.get("input") or ""),
                    "reference_text": str(item.get("reference_text") or ""),
                    "task_type": str(item.get("task_type") or "general"),
                    "n_turns": 0,
                }
            async with sem:
                sut_out = await run_skill_task_sut(
                    skill_id=self.skill_id,
                    case=item,
                    target_cfg=self.target_cfg,
                    skill_override_text=skill_content,
                )
                self.budget.record(sut_out["cost_cny"], calls=sut_out["llm_calls"])

                judge_dict: dict[str, Any] | None = None
                if sut_out["ok"] and not self.budget.exceeded():
                    judge_dict, judge_cost, _j_usage = await evaluate_with_user_judge(
                        skill_id=self.skill_id,
                        case=item,
                        response=sut_out,
                        judge_cfg=self.judge_cfg,
                    )
                    self.budget.record(judge_cost, calls=1)

                outcome = grade_case_response(sut_out, item, judge_result=judge_dict)

                conv: list[dict[str, Any]] = []
                for h in item.get("history") or []:
                    conv.append({"role": h.get("role", "user"), "content": str(h.get("content") or "")})
                conv.append({"role": "user", "content": str(item.get("input") or "")})
                for tc in sut_out.get("tool_calls") or []:
                    conv.append(
                        {
                            "type": "tool_call",
                            "cmd": f"{tc.get('name')}({json.dumps(tc.get('arguments') or {}, ensure_ascii=False)[:400]})",
                            "obs": f"status={tc.get('status', 'ok')}",
                        }
                    )
                full_reply = str(sut_out.get("text") or "")
                if sut_out.get("visual_text"):
                    full_reply += f"\n\n[Visual Blocks]\n{sut_out['visual_text'][:1200]}"
                conv.append({"role": "assistant", "content": full_reply[:3500]})

                failed_chks = [f"{c['type']}: {c['detail']}" for c in outcome.checks if not c["passed"]]
                passed_chks = [c["type"] for c in outcome.checks if c["passed"]]
                j_summary = (
                    f"task_completion={judge_dict.get('task_completion')}/5, "
                    f"clarity={judge_dict.get('clarity_actionability')}/5, "
                    f"user_thumbs_up={judge_dict.get('user_thumbs_up')}/5, "
                    f"skill_specific={judge_dict.get('skill_specific_score')}/5, "
                    f"rationale={judge_dict.get('rationale')}"
                    if isinstance(judge_dict, dict)
                    else "judge_missing"
                )
                conv.append(
                    {
                        "role": "system",
                        "content": (
                            f"[GRADER_FEEDBACK] passed={outcome.passed} hard_passed={outcome.hard_passed} "
                            f"score={outcome.score:.3f} det_score={outcome.deterministic_score:.3f}\n"
                            f"Failed Checks: {failed_chks or 'NONE'}\n"
                            f"Passed Checks: {passed_chks}\n"
                            f"Cross-Family User Judge: {j_summary}\n"
                            f"Case Objective: {item.get('objective') or ''}"
                        ),
                    }
                )
                (task_dir / "conversation.json").write_text(
                    json.dumps(conv, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

                return {
                    "id": cid,
                    "hard": 1 if outcome.passed else 0,
                    "soft": float(outcome.score),
                    "predicted_answer": full_reply[:1800],
                    "task_description": str(item.get("input") or ""),
                    "reference_text": str(item.get("reference_text") or ""),
                    "task_type": str(item.get("task_type") or "general"),
                    "n_turns": 1 + len(sut_out.get("tool_calls") or []),
                }

        return list(await asyncio.gather(*(_run_one(it) for it in items)))

    def rollout(
        self,
        env_manager: Any,
        skill_content: str,
        out_dir: str,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = list(env_manager or [])
        os.makedirs(out_dir, exist_ok=True)
        rollouts_file = Path(out_dir) / "rollouts.json"
        if rollouts_file.is_file():
            try:
                cached = json.loads(rollouts_file.read_text(encoding="utf-8"))
                if isinstance(cached, list) and len(cached) == len(items):
                    return cached
            except Exception:
                pass
        prediction_dir = Path(out_dir) / "predictions"
        prediction_dir.mkdir(parents=True, exist_ok=True)
        results = asyncio.run(self._rollout_batch_async(items, skill_content, prediction_dir))
        rollouts_file.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        hard_n = sum(1 for r in results if r.get("hard"))
        avg_soft = sum(float(r.get("soft") or 0.0) for r in results) / max(len(results), 1)
        print(
            f"  [InterviewBuddy/{self.skill_id}] rollout n={len(results)} "
            f"hard={hard_n}/{len(results)} ({hard_n / max(len(results), 1):.1%}) "
            f"soft={avg_soft:.4f} cum_cost=¥{self.budget.spent_cny:.4f}",
            flush=True,
        )
        return results


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - live CLI entrypoint
    parser = argparse.ArgumentParser(description="Run official Microsoft SkillOpt on an InterviewBuddy vertical Skill.")
    parser.add_argument("--skill", required=True, choices=list(ALLOWED_SKILL_IDS))
    parser.add_argument("--skillopt-repo", type=Path, default=None, help="Optional path to local microsoft/SkillOpt checkout")
    parser.add_argument("--before-report", type=Path, default=None, help="Optional baseline grader JSON for compare.py")
    parser.add_argument("--out-root", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--batch-size", type=int, default=12)
    parser.add_argument("--minibatch-size", type=int, default=6)
    parser.add_argument("--lr", type=int, default=4)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--max-cost-cny", type=float, default=40.0)
    args = parser.parse_args(argv)

    if args.skillopt_repo is not None and str(args.skillopt_repo) not in sys.path:
        sys.path.insert(0, str(args.skillopt_repo))
    from skillopt.config import flatten_config, load_config  # type: ignore[import-not-found]
    from skillopt.engine.trainer import ReflACTTrainer  # type: ignore[import-not-found]

    os.environ["PYTHONUTF8"] = "1"
    target_cfg, judge_cfg = resolve_eval_llm_configs()
    if not (target_cfg.get("api_key") and judge_cfg.get("api_key")):
        raise RuntimeError("Missing real LLM / Cross-Family Judge API keys.")

    args.out_root.mkdir(parents=True, exist_ok=True)
    cases_path = SKILL_EVAL_ROOT / args.skill / "eval_cases.json"
    split_dir = materialize_skillopt_split_dir(cases_path, args.out_root / "splits")
    seed_md = export_seed_skill_md(args.skill, args.out_root / "initial_skill.md")

    default_yaml = (
        args.skillopt_repo / "configs" / "_base_" / "default.yaml"
        if args.skillopt_repo
        else Path(__import__("skillopt").__file__).resolve().parent.parent / "configs" / "_base_" / "default.yaml"
    )
    base_cfg = flatten_config(load_config(str(default_yaml)))
    cfg = {
        **base_cfg,
        "out_root": str(args.out_root / "trainer_out"),
        "env": f"interviewbuddy_{args.skill}",
        "skill_init": str(seed_md),
        "split_mode": "split_dir",
        "split_dir": str(split_dir),
        "model_backend": "openai_compatible",
        "optimizer_backend": "openai_compatible",
        "target_backend": "openai_compatible",
        "optimizer_model": judge_cfg["model"],
        "target_model": target_cfg["model"],
        "openai_compatible_base_url": judge_cfg["base_url"],
        "openai_compatible_api_key": judge_cfg["api_key"],
        "optimizer_openai_compatible_base_url": judge_cfg["base_url"],
        "optimizer_openai_compatible_api_key": judge_cfg["api_key"],
        "optimizer_openai_compatible_temperature": 0.2,
        "optimizer_openai_compatible_max_tokens": 4096,
        "target_openai_compatible_base_url": target_cfg["base_url"],
        "target_openai_compatible_api_key": target_cfg["api_key"],
        "num_epochs": args.epochs,
        "train_size": 25,
        "batch_size": args.batch_size,
        "accumulation": 1,
        "seed": 42,
        "minibatch_size": args.minibatch_size,
        "merge_batch_size": 4,
        "analyst_workers": 4,
        "failure_only": False,
        "learning_rate": args.lr,
        "min_learning_rate": 2,
        "lr_scheduler": "cosine",
        "lr_control_mode": "fixed",
        "skill_update_mode": "patch",
        "use_slow_update": False,
        "use_meta_skill": False,
        "use_gate": True,
        "sel_env_num": 15,
        "test_env_num": 10,
        "eval_test": True,
    }

    budget = BudgetTracker(max_cost_cny=args.max_cost_cny)
    adapter = InterviewBuddySkillOptAdapter(
        skill_id=args.skill,
        split_dir=str(split_dir),
        target_cfg=target_cfg,
        judge_cfg=judge_cfg,
        budget=budget,
        workers=args.workers,
        analyst_workers=4,
        minibatch_size=args.minibatch_size,
        edit_budget=args.lr,
        failure_only=False,
        seed=42,
    )
    trainer = ReflACTTrainer(cfg, adapter)
    summary = trainer.train()
    (args.out_root / "skillopt_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    best_skill_path = args.out_root / "trainer_out" / "best_skill.md"
    if not best_skill_path.is_file():
        best_skill_path = seed_md

    after_report = asyncio.run(
        run_grader(
            skill=args.skill,
            version="v2-skillopt",
            cases_path=cases_path,
            split="all",
            skill_file=best_skill_path,
            max_cost_cny=max(10.0, args.max_cost_cny - budget.spent_cny + 10.0),
            concurrency=args.workers,
        )
    )
    (args.out_root / f"{args.skill}_after.json").write_text(json.dumps(after_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.out_root / f"{args.skill}_after_review.md").write_text(render_review_sheet_markdown(after_report), encoding="utf-8")

    if args.before_report and args.before_report.is_file():
        before_report = json.loads(args.before_report.read_text(encoding="utf-8-sig"))
        diff = compare_reports(before_report, after_report)
        (args.out_root / f"{args.skill}_compare.json").write_text(json.dumps(diff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        md = render_compare_markdown(diff)
        (args.out_root / f"{args.skill}_compare.md").write_text(md, encoding="utf-8")
        print(md)
    return 0


__all__ = [
    "InterviewBuddySkillDataLoader",
    "InterviewBuddySkillOptAdapter",
    "export_seed_skill_md",
    "materialize_skillopt_split_dir",
]

if __name__ == "__main__":
    raise SystemExit(main())
