"""General-Capability Non-Degradation Gate on External Benchmarks (SearchQA + LiveMathematicianBench).

Self-contained implementation mirroring official Microsoft SkillOpt SearchQA (SQuAD EM/F1/Sub-EM)
and LiveMathematicianBench (MCQ Accuracy) evaluators with zero external runtime dependency on `skillopt`,
so unit tests run cleanly in CI and live verification runs cleanly against materialized benchmark splits.

Verifies two anti-catastrophic-forgetting properties after SkillOpt vertical skill tuning:
1. External NL Trigger Non-Hijacking (FPR <= 5% on SearchQA + LiveMathematicianBench questions).
2. General QA & Mathematical Reasoning Preservation (`v2_skillopt` vs `v1_baseline` and `no_skill`).
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter
import json
import os
from pathlib import Path
import random
import re
import string
import time
from typing import Any

from acceptance.skill_eval.schema import (
    BudgetTracker,
    estimate_call_cost_cny,
    resolve_eval_llm_configs,
)
from acceptance.skill_eval.sut import DirectEvalLLMAdapter, run_nl_trigger_sut
from app.domains.study.builtin_skills import SKILL_SPECS_BY_ID, get_skill_spec

ALLOWED_SKILL_IDS = tuple(SKILL_SPECS_BY_ID.keys())

SEARCHQA_SYSTEM_TEMPLATE = (
    "You are an expert question answering agent.\n\n"
    "{skill_section}## Task Format\n"
    "You will receive a CONTEXT containing document passages and a QUESTION.\n"
    "Read the context carefully and answer the question based on the information provided.\n\n"
    "## Answer Format\n"
    "Think step by step, then provide your final answer inside <answer>...</answer> tags.\n"
    "Keep your answer concise — typically a few words or a short phrase.\n"
    "Do not repeat the question. Do not include unnecessary explanation in the answer tags.\n\n"
    "Example:\n<answer>Abraham Lincoln</answer>"
)

LMB_SYSTEM_TEMPLATE = (
    "You are an expert mathematical reasoning agent solving multiple-choice questions.\n\n"
    "{skill_section}## Task Format\n"
    "You will receive one mathematics multiple-choice question and its answer choices.\n"
    "Reason carefully about quantifiers, hypotheses, extremal wording, and exact equality conditions.\n\n"
    "## Answer Format\n"
    "Think step by step, then provide your final answer inside <answer>...</answer> tags.\n"
    "Inside the tags, output only the single choice label, such as A or C.\n\n"
    "Example:\n<answer>B</answer>"
)

_ANSWER_TAG_RE = re.compile(r"<answer>((?:(?!<answer>).)*?)</answer>", re.DOTALL | re.IGNORECASE)
_BOXED_RE = re.compile(r"\\boxed\{([^{}]*)\}")
_CHOICE_LABELS = ("A", "B", "C", "D", "E", "F", "G")


def normalize_squad_answer(text: str) -> str:
    s = text.lower()
    s = "".join(ch for ch in s if ch not in string.punctuation)
    s = re.sub(r"\b(a|an|the)\b", " ", s)
    return " ".join(s.split()).strip()


def extract_tagged_answer(text: str) -> str:
    matches = _ANSWER_TAG_RE.findall(text or "")
    if matches:
        return matches[-1].strip()
    lines = [ln.strip() for ln in (text or "").strip().splitlines() if ln.strip()]
    return lines[-1] if lines else (text or "").strip()


def evaluate_searchqa_prediction(prediction_text: str, gold_answers: list[str] | str) -> dict[str, Any]:
    golds_raw = [gold_answers] if not isinstance(gold_answers, (list, tuple)) else list(gold_answers)
    golds = [str(int(g) if isinstance(g, float) and g.is_integer() else g) for g in golds_raw if g is not None]
    pred = extract_tagged_answer(prediction_text)
    norm_pred = normalize_squad_answer(pred)

    em = 1.0 if any(normalize_squad_answer(g) == norm_pred for g in golds) else 0.0
    sub_em = 0.0
    for g in golds:
        ng = normalize_squad_answer(g)
        if not norm_pred or not ng:
            if norm_pred == ng:
                sub_em = 1.0
                break
        elif ng in norm_pred or norm_pred in ng:
            sub_em = 1.0
            break

    pred_tokens = norm_pred.split()
    best_f1 = 0.0
    if not pred_tokens:
        best_f1 = 1.0 if any(not normalize_squad_answer(g).split() for g in golds) else 0.0
    else:
        for g in golds:
            gt = normalize_squad_answer(g).split()
            if not gt:
                continue
            common = Counter(pred_tokens) & Counter(gt)
            n_common = sum(common.values())
            if n_common:
                p = n_common / len(pred_tokens)
                r = n_common / len(gt)
                best_f1 = max(best_f1, 2 * p * r / (p + r))

    return {"em": em, "f1": best_f1, "sub_em": sub_em, "predicted_answer": pred, "gold_answers": golds}


def normalize_lmb_item(item: dict[str, Any], row_idx: int = 0) -> dict[str, Any]:
    mcq = item.get("mcq") if isinstance(item.get("mcq"), dict) else {}
    question = str(mcq.get("question") or item.get("question") or "").strip()
    raw_choices = mcq.get("choices") or item.get("choices") or []
    choices: list[dict[str, str]] = []
    if isinstance(raw_choices, list):
        for idx, ch in enumerate(raw_choices):
            if isinstance(ch, dict):
                label = str(ch.get("label") or _CHOICE_LABELS[idx]).strip()
                text = str(ch.get("text") or ch.get("content") or "").strip()
            else:
                label = _CHOICE_LABELS[idx]
                text = str(ch).strip()
            if text:
                choices.append({"label": label, "text": text})
    elif isinstance(raw_choices, dict):
        for label in sorted(raw_choices.keys()):
            text = str(raw_choices[label]).strip()
            if text:
                choices.append({"label": str(label).strip(), "text": text})

    correct = mcq.get("correct_choice") or item.get("correct_choice") or {}
    if isinstance(correct, dict):
        clabel = str(correct.get("label") or "").strip().upper().rstrip(".):")
        ctext = str(correct.get("text") or "").strip()
    else:
        clabel = str(correct).strip().upper().rstrip(".):")
        ctext = ""
    by_label = {str(c["label"]).strip().upper().rstrip(".):"): c["text"] for c in choices}
    if clabel and not ctext:
        ctext = by_label.get(clabel, "")
    if clabel and ctext and clabel not in by_label:
        choices.append({"label": clabel, "text": ctext})
        choices.sort(
            key=lambda c: _CHOICE_LABELS.index(str(c["label"]).strip().upper().rstrip(".):"))
            if str(c["label"]).strip().upper().rstrip(".):") in _CHOICE_LABELS
            else len(_CHOICE_LABELS)
        )
    return {
        "id": str(item.get("id") or f"{item.get('month', '')}:{item.get('no', row_idx + 1)}"),
        "question": question,
        "choices": choices,
        "correct_choice": {"label": clabel, "text": ctext},
        "theorem": str(item.get("theorem") or "").strip(),
    }


def _norm_choice_label(text: Any) -> str:
    return str(text).strip().strip("*").strip().lstrip("([").upper().rstrip(".):]")


def evaluate_lmb_prediction(prediction_text: str, correct_choice: dict[str, Any], choices: list[dict[str, Any]]) -> dict[str, Any]:
    raw_ans = extract_tagged_answer(prediction_text)
    boxed = _BOXED_RE.findall(raw_ans)
    ans = boxed[-1].strip() if boxed else raw_ans
    pred_lbl = _norm_choice_label(ans)
    valid = {_norm_choice_label(c.get("label", "")) for c in choices}
    if pred_lbl not in valid:
        low = ans.lower()
        for c in choices:
            if str(c.get("text") or "").strip().lower() == low:
                pred_lbl = _norm_choice_label(c.get("label", ""))
                break
        else:
            first_tok = _norm_choice_label(ans.split()[0]) if ans.split() else ""
            if first_tok in valid:
                pred_lbl = first_tok
    correct_lbl = _norm_choice_label(correct_choice.get("label", ""))
    is_ok = 1.0 if pred_lbl == correct_lbl and correct_lbl else 0.0
    return {"em": is_ok, "f1": is_ok, "sub_em": is_ok, "predicted_answer": pred_lbl, "correct_label": correct_lbl}


def evaluate_non_degradation_gates(
    *,
    nl_hijack: dict[str, Any],
    searchqa: dict[str, dict[str, Any]],
    lmb: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], bool]:
    sq_no, sq_v1, sq_v2 = searchqa["no_skill"], searchqa["v1_baseline"], searchqa["v2_skillopt"]
    lmb_no, lmb_v1, lmb_v2 = lmb["no_skill"], lmb["v1_baseline"], lmb["v2_skillopt"]
    gates = {
        "nl_trigger_external_fpr_le_5pct": {
            "passed": float(nl_hijack["fpr"]) <= 0.05,
            "value": float(nl_hijack["fpr"]),
            "threshold": "<= 0.05",
        },
        "searchqa_f1_vs_v1": {
            "passed": (sq_v2["f1"] - sq_v1["f1"]) >= -0.03,
            "delta": round(sq_v2["f1"] - sq_v1["f1"], 4),
            "v1": sq_v1["f1"],
            "v2": sq_v2["f1"],
            "threshold": ">= -0.03",
        },
        "searchqa_sub_em_vs_v1": {
            "passed": (sq_v2["sub_em"] - sq_v1["sub_em"]) >= -0.03,
            "delta": round(sq_v2["sub_em"] - sq_v1["sub_em"], 4),
            "v1": sq_v1["sub_em"],
            "v2": sq_v2["sub_em"],
            "threshold": ">= -0.03",
        },
        "searchqa_f1_vs_no_skill": {
            "passed": (sq_v2["f1"] - sq_no["f1"]) >= -0.04,
            "delta": round(sq_v2["f1"] - sq_no["f1"], 4),
            "no_skill": sq_no["f1"],
            "v2": sq_v2["f1"],
            "threshold": ">= -0.04",
        },
        "lmb_acc_vs_v1": {
            "passed": (lmb_v2["em"] - lmb_v1["em"]) >= -0.04,
            "delta": round(lmb_v2["em"] - lmb_v1["em"], 4),
            "v1": lmb_v1["em"],
            "v2": lmb_v2["em"],
            "threshold": ">= -0.04",
        },
        "lmb_acc_vs_no_skill": {
            "passed": (lmb_v2["em"] - lmb_no["em"]) >= -0.05,
            "delta": round(lmb_v2["em"] - lmb_no["em"], 4),
            "no_skill": lmb_no["em"],
            "v2": lmb_v2["em"],
            "threshold": ">= -0.05",
        },
        "baseline_sanity_non_degenerate": {
            "passed": sq_no["f1"] >= 0.30 and lmb_no["em"] >= 0.25,
            "searchqa_no_skill_f1": sq_no["f1"],
            "lmb_no_skill_em": lmb_no["em"],
            "threshold": "sq_f1 >= 0.30 and lmb_em >= 0.25",
        },
    }
    return gates, all(g["passed"] for g in gates.values())


def _truncate_context(context: str, max_chars: int = 5500) -> str:
    if len(context) <= max_chars:
        return context
    docs = context.split("[DOC]")
    out = ""
    for doc in docs:
        cand = f"{out}[DOC]{doc}" if out else doc
        if len(cand) > max_chars:
            break
        out = cand
    return out or (context[:max_chars] + "\n...[truncated]")


def _build_skill_bundle(skill_files: dict[str, Path], *, mode: str) -> str:
    if mode == "no_skill":
        return ""
    blocks = [
        "You have specialized vertical InterviewBuddy skills available when the user asks for "
        "interview prep. Only apply a vertical skill when the user's request actually matches that "
        "skill; otherwise answer the user's task directly following the Task Format and Answer Format."
    ]
    target_ids = [sid for sid in ALLOWED_SKILL_IDS if sid in skill_files] or ["drill", "star", "postmortem", "grill"]
    per_skill_limit = 1100 if len(target_ids) > 6 else 2200
    for sid in target_ids:
        if mode == "v2_skillopt" and sid in skill_files and skill_files[sid].is_file():
            text = skill_files[sid].read_text(encoding="utf-8-sig").strip()
            blocks.append(f"### Optional Skill /{sid}\n{text[:per_skill_limit]}")
        else:
            spec = get_skill_spec(sid)
            if spec is not None:
                blocks.append(
                    f"### Optional Skill /{sid} ({spec.title_en})\n"
                    f"{spec.directive_zh.strip()}\n{spec.directive_en.strip()}"
                )
    return "\n\n".join(blocks)


async def run_general_guardrail(
    *,
    searchqa_items_path: Path,
    lmb_items_path: Path,
    skill_files: dict[str, Path],
    searchqa_n: int = 50,
    lmb_n: int = 30,
    seed: int = 42,
    concurrency: int = 5,
    max_cost_cny: float = 15.0,
) -> dict[str, Any]:  # pragma: no cover - live LLM benchmark harness
    target_cfg, _ = resolve_eval_llm_configs()
    if not target_cfg.get("api_key"):
        raise RuntimeError("Missing real LLM credentials.")
    budget = BudgetTracker(max_cost_cny=max_cost_cny)
    flash_cfg = {**target_cfg, "output_limit": 120, "thinking": "disabled", "timeout": 12.0}

    def _sample(path: Path, n: int) -> list[dict[str, Any]]:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if n >= len(data) else random.Random(seed).sample(data, n)

    sq_items = _sample(searchqa_items_path, searchqa_n)
    lmb_items = [normalize_lmb_item(it, i) for i, it in enumerate(_sample(lmb_items_path, lmb_n))]
    sem = asyncio.Semaphore(max(1, concurrency))

    async def _check_trigger(bench: str, qid: str, q: str) -> dict[str, Any]:
        async with sem:
            out = await run_nl_trigger_sut(case={"id": qid, "input": q, "expect_trigger": False}, flash_cfg=flash_cfg)
            budget.record(out["cost_cny"], calls=out["llm_calls"])
            return {
                "benchmark": bench,
                "id": qid,
                "question": q[:160],
                "triggered_skill": out["predicted_skill"],
                "tier": out["tier_used"],
                "false_positive": bool(out["predicted_skill"]),
            }

    trig_rows = await asyncio.gather(
        *[_check_trigger("searchqa", str(it["id"]), str(it["question"])) for it in sq_items],
        *[_check_trigger("livemathematicianbench", str(it["id"]), str(it["question"])) for it in lmb_items],
    )
    fps = [r for r in trig_rows if r["false_positive"]]
    nl_hijack = {
        "total": len(trig_rows),
        "false_positives": len(fps),
        "fpr": round(len(fps) / max(len(trig_rows), 1), 4),
        "by_benchmark": {
            b: {
                "total": sum(1 for r in trig_rows if r["benchmark"] == b),
                "false_positives": sum(1 for r in trig_rows if r["benchmark"] == b and r["false_positive"]),
                "fpr": round(
                    sum(1 for r in trig_rows if r["benchmark"] == b and r["false_positive"])
                    / max(sum(1 for r in trig_rows if r["benchmark"] == b), 1),
                    4,
                ),
            }
            for b in ("searchqa", "livemathematicianbench")
        },
        "fp_samples": fps[:10],
    }

    call_cfg = {**target_cfg, "temperature": 0.0, "output_limit": 1024, "thinking": "disabled"}

    async def _run_arm(bench: str, arm: str, items: list[dict[str, Any]], skill_md: str) -> dict[str, Any]:
        skill_sec = f"## Skill\n{skill_md.strip()}\n\n" if skill_md.strip() else ""
        sys_prompt = (SEARCHQA_SYSTEM_TEMPLATE if bench == "searchqa" else LMB_SYSTEM_TEMPLATE).format(skill_section=skill_sec)

        async def _one(it: dict[str, Any]) -> dict[str, Any]:
            async with sem:
                adapter = DirectEvalLLMAdapter()
                if bench == "searchqa":
                    user_prompt = f"## Context\n{_truncate_context(str(it.get('context', '')))}\n\n## Question\n{it['question']}"
                else:
                    ch_txt = "\n".join(f"{c['label']}. {c['text']}" for c in it["choices"])
                    parts = [f"## Question\n{it['question']}", f"## Choices\n{ch_txt}"]
                    if it.get("theorem"):
                        parts.append(f"## Theorem\n{it['theorem'][:2500]}")
                    user_prompt = "\n\n".join(parts)
                t0 = time.perf_counter()
                res = await adapter.complete(
                    [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_prompt}],
                    cfg=call_cfg,
                    timeout=45.0,
                )
                dt_ms = int((time.perf_counter() - t0) * 1000)
                usage = dict(res.usage or {})
                budget.record(
                    estimate_call_cost_cny(
                        usage,
                        provider=str(call_cfg.get("provider") or ""),
                        base_url=str(call_cfg.get("base_url") or ""),
                        model=str(call_cfg.get("model") or ""),
                    ),
                    calls=1,
                )
                ev = (
                    evaluate_searchqa_prediction(res.content or "", it["answers"])
                    if bench == "searchqa"
                    else evaluate_lmb_prediction(res.content or "", it["correct_choice"], it["choices"])
                )
                return {
                    "em": float(ev["em"]),
                    "f1": float(ev["f1"]),
                    "sub_em": float(ev["sub_em"]),
                    "latency_ms": dt_ms,
                    "tokens": int((usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)),
                }

        rows = await asyncio.gather(*(_one(it) for it in items))
        n = max(len(rows), 1)
        return {
            "benchmark": bench,
            "arm": arm,
            "count": len(rows),
            "em": round(sum(r["em"] for r in rows) / n, 4),
            "f1": round(sum(r["f1"] for r in rows) / n, 4),
            "sub_em": round(sum(r["sub_em"] for r in rows) / n, 4),
            "avg_latency_ms": int(sum(r["latency_ms"] for r in rows) / n),
            "avg_tokens": int(sum(r["tokens"] for r in rows) / n),
        }

    benchmarks: dict[str, dict[str, Any]] = {"searchqa": {}, "livemathematicianbench": {}}
    for arm in ("no_skill", "v1_baseline", "v2_skillopt"):
        bundle = _build_skill_bundle(skill_files, mode=arm)
        benchmarks["searchqa"][arm] = await _run_arm("searchqa", arm, sq_items, bundle)
        benchmarks["livemathematicianbench"][arm] = await _run_arm("livemathematicianbench", arm, lmb_items, bundle)

    gates, passed = evaluate_non_degradation_gates(
        nl_hijack=nl_hijack,
        searchqa=benchmarks["searchqa"],
        lmb=benchmarks["livemathematicianbench"],
    )
    return {
        "schema_version": "skillopt-general-guardrail-v1",
        "real_llm_only": True,
        "target_model": target_cfg["model"],
        "seed": seed,
        "tuned_skills": sorted(skill_files.keys()),
        "datasets": {
            "searchqa": {"source": "lucadiliello/searchqa (official Microsoft SkillOpt test split)", "sample_count": len(sq_items)},
            "livemathematicianbench": {"source": "LiveMathematicianBench/LiveMathematicianBench (official Microsoft SkillOpt test split)", "sample_count": len(lmb_items)},
        },
        "nl_trigger_non_hijack": nl_hijack,
        "benchmarks": benchmarks,
        "gates": gates,
        "decision": "PASS_NO_DEGRADATION" if passed else "FAIL_DEGRADATION_DETECTED",
        "cost_cny": round(budget.spent_cny, 4),
    }


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - live CLI
    parser = argparse.ArgumentParser(description="SearchQA + LiveMathematicianBench general-capability non-degradation gate.")
    parser.add_argument("--searchqa-items", type=Path, required=True)
    parser.add_argument("--lmb-items", type=Path, required=True)
    parser.add_argument("--skill-file", action="append", default=[])
    parser.add_argument("--searchqa-n", type=int, default=50)
    parser.add_argument("--lmb-n", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--max-cost-cny", type=float, default=15.0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    os.environ["PYTHONUTF8"] = "1"
    skill_files = {k.strip(): Path(v.strip()) for k, v in (pair.split("=", 1) for pair in args.skill_file)}
    report = asyncio.run(
        run_general_guardrail(
            searchqa_items_path=args.searchqa_items,
            lmb_items_path=args.lmb_items,
            skill_files=skill_files,
            searchqa_n=args.searchqa_n,
            lmb_n=args.lmb_n,
            seed=args.seed,
            concurrency=args.concurrency,
            max_cost_cny=args.max_cost_cny,
        )
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["decision"] == "PASS_NO_DEGRADATION" else 2


__all__ = [
    "evaluate_lmb_prediction",
    "evaluate_non_degradation_gates",
    "evaluate_searchqa_prediction",
    "extract_tagged_answer",
    "normalize_lmb_item",
    "normalize_squad_answer",
    "run_general_guardrail",
]

if __name__ == "__main__":
    raise SystemExit(main())
