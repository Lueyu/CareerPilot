"""Wave 4 D5 benchmark harness: D1 36-case golden drift + isolated PG shadow review benchmark.

Outputs `docs/benchmarks/d5-shadow-judge-20261203.json`.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

SERVER_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = SERVER_DIR.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from acceptance import judge_meta_eval as d1  # noqa: E402
from app.services.assessment_rubric import JUDGE_VERSION  # noqa: E402
from app.services.shadow_judge import run_shadow_exam_review, summarize_shadow_deltas  # noqa: E402


async def _run_workspace_shadow_benchmark() -> dict:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.db import Base
    from app.models import Evidence, Exam, ExamAnswer, ExamQuestion, Question, ScoringRun, Skill, SkillState, Workspace
    from app.services import model_outbound

    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL must be set to isolated PG test DB for D5 benchmark")

    engine = create_async_engine(db_url, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with factory() as session:
        ws = Workspace(name="D5 Bench Workspace", slug=f"bench-d5-{int(datetime.now().timestamp())}", target_role="AI Agent Engineer", target_level="L4")
        session.add(ws)
        await session.flush()

        skill = Skill(workspace_id=ws.id, key="d5_bench_skill", name="Distributed State & Observability")
        session.add(skill)
        await session.flush()

        rubric_open = {
            "question_version": 1,
            "rubric_version": "rubric-bench-d5",
            "calibration_status": "HUMAN_REVIEWED",
            "max_points": 10.0,
            "criteria": [
                {
                    "criterion_id": "c1",
                    "title": "Outbox & Lease Ordering",
                    "anchors": [
                        {"score": 0, "description": "Missing"},
                        {"score": 1, "description": "Superficial"},
                        {"score": 2, "description": "Mentions DB"},
                        {"score": 3, "description": "Outbox inside TX"},
                        {"score": 4, "description": "Prefetch outbox before lease renewal"},
                    ],
                }
            ],
        }
        q1 = Question(
            workspace_id=ws.id,
            short_code="BENCH-D5-1",
            title="Zero-Double-Pay Outbox Replay",
            qtype="open",
            topic="harness",
            skill_id=skill.id,
            difficulty=4,
            rubric=rubric_open,
            reference_answer="Write outbox before RPC and replay uncommitted outbox before lease renewal.",
        )
        q2 = Question(
            workspace_id=ws.id,
            short_code="BENCH-D5-2",
            title="Context Overflow B8 Isolation",
            qtype="open",
            topic="ctx",
            skill_id=skill.id,
            difficulty=3,
            rubric=rubric_open,
            reference_answer="Exclude LLM_CONTEXT_TOO_LONG from schema_rejected B8 cache poisoning.",
        )
        session.add_all([q1, q2])
        await session.flush()

        exam = Exam(
            workspace_id=ws.id,
            title="D5 Benchmark Config-Changed Exam",
            kind=Exam.KIND_DIAGNOSIS,
            status=Exam.STATUS_COMPLETED,
            score=65.0,
            total_points=20.0,
            gained_points=13.0,
            summary={"official_marker": "bench-locked"},
        )
        skill_state = SkillState(workspace_id=ws.id, skill_id=skill.id, estimated_level=3.1, confidence=0.75, evidence_coverage=2, status="MEETS_TARGET")
        evidence = Evidence(short_code=f"EV-BD5-{ws.id}", workspace_id=ws.id, skill_id=skill.id, kind="EXAM_ANSWER", title="Official Bench Evidence", grade="HIGH", support=0.5)
        session.add_all([exam, skill_state, evidence])
        await session.flush()

        run = ScoringRun(
            exam_id=exam.id,
            workspace_id=ws.id,
            generation=1,
            mode="OFFICIAL",
            status="SUCCEEDED",
            model_fingerprint="legacy-v1-fp",
            judge_version="judge-v0",
            input_hash="bench-d5-hash-1",
        )
        session.add(run)
        await session.flush()
        exam.active_scoring_run_id = run.id

        a1_text = "Persist outbox atomically inside the DB transaction and prefetch uncommitted outbox prior to lease renewal."
        a2_text = "Decode HTTP 413/400 bodies on context overflow so B8 schema cache is never poisoned."
        eq1 = ExamQuestion(
            exam_id=exam.id,
            question_id=q1.id,
            order_no=1,
            frozen_snapshot={"question_id": q1.id, "short_code": q1.short_code, "title": q1.title, "qtype": "open", "rubric": rubric_open, "skill_name": skill.name, "skill_key": skill.key, "submitted_answer": {"text_answer": a1_text}},
        )
        eq2 = ExamQuestion(
            exam_id=exam.id,
            question_id=q2.id,
            order_no=2,
            frozen_snapshot={"question_id": q2.id, "short_code": q2.short_code, "title": q2.title, "qtype": "open", "rubric": rubric_open, "skill_name": skill.name, "skill_key": skill.key, "submitted_answer": {"text_answer": a2_text}},
        )
        session.add_all([eq1, eq2])
        await session.flush()

        ans1 = ExamAnswer(exam_question_id=eq1.id, text_answer=a1_text, points=7.5, max_points=10.0, verdict="PARTIAL", judge_version="judge-v0")
        ans2 = ExamAnswer(exam_question_id=eq2.id, text_answer=a2_text, points=5.5, max_points=10.0, verdict="PARTIAL", judge_version="judge-v0")
        session.add_all([ans1, ans2])
        await session.commit()

        call_no = 0

        def mock_judge(request: httpx.Request) -> httpx.Response:
            nonlocal call_no
            call_no += 1
            quote = a1_text if call_no == 1 else a2_text
            score_val = 4 if call_no == 1 else 3
            body = {
                "question_id": call_no,
                "rubric_version": "rubric-bench-d5",
                "judge_version": JUDGE_VERSION,
                "criterion_scores": [
                    {
                        "criterion_id": "c1",
                        "score": score_val,
                        "max_score": 4,
                        "answer_quotes": [quote],
                        "satisfied_anchors": [f"c1:{score_val}"],
                        "missing_points": [] if score_val == 4 else ["Missing fallback timer details"],
                        "reasoning_summary": f"Shadow score c1={score_val}",
                        "why_not_higher": "Top anchor criteria.",
                    }
                ],
                "critical_errors": [],
                "strengths": ["Accurate"],
                "improvements": [],
            }
            return httpx.Response(
                200,
                json={
                    "id": f"bench-d5-{call_no}",
                    "model": "deepseek-reasoner",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": json.dumps(body, ensure_ascii=False)}}],
                    "usage": {"prompt_tokens": 110, "completion_tokens": 70, "total_tokens": 180},
                },
            )

        async def fake_cfg(*_args, **_kwargs):
            return ({"provider": "deepseek", "model": "deepseek-reasoner", "api_key": "sk-bench", "base_url": "https://api.deepseek.com/v1", "enabled": True, "consent": True}, "deepseek-reasoner", "deepseek")

        with (
            patch.object(model_outbound, "PinnedModelTransport", lambda endpoint, policy: httpx.MockTransport(mock_judge)),
            patch("app.services.project_autopilot_config.runtime_config", fake_cfg),
            patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]),
        ):
            review = await run_shadow_exam_review(
                session,
                ws,
                exam.id,
                route="study_strong",
                language="zh-CN",
                use_cache=False,
            )
            await session.commit()

        await session.refresh(exam)
        await session.refresh(ans1)
        await session.refresh(skill_state)
        await session.refresh(evidence)
        immutable_ok = (
            exam.score == 65.0
            and exam.status == Exam.STATUS_COMPLETED
            and ans1.points == 7.5
            and skill_state.estimated_level == 3.1
            and evidence.support == 0.5
        )
        assert immutable_ok, "Official records mutated during shadow review!"

    await engine.dispose()
    return {
        "exam_id": review["exam_id"],
        "mode": review["mode"],
        "config_changed_detected": review["config_changed_detected"],
        "official_immutable_verified": immutable_ok,
        "metrics": review["metrics"],
        "questions": [
            {
                "order_no": q["order_no"],
                "official_points": q["official_points"],
                "shadow_points": q["shadow_points"],
                "delta_points": q["delta_points"],
                "official_verdict": q["official_verdict"],
                "shadow_verdict": q["shadow_verdict"],
            }
            for q in review["questions"]
        ],
    }


def main() -> int:
    golden = d1.load_golden_set()
    cases = golden["cases"]
    baseline_id = f"{golden['dataset_id']}:{golden['_sha256'][:12]}"

    canonical_rows = []
    lenient_drift_rows = []
    for c in cases:
        gt = c["human_ground_truth"]
        raw_oracle = d1.build_canonical_judgement(c)
        val_oracle = d1.validate_judgement(
            raw_oracle,
            rubric=c["rubric"],
            text=c["answer_text"],
            question_id=c["question_id"],
            answer_revision_id=c["answer_revision_id"],
            calibration_baseline=baseline_id,
        )
        canonical_rows.append({
            "question_id": c["question_id"],
            "max_points": 100.0,
            "official_points": float(gt["overall_score"]),
            "shadow_points": float(val_oracle["overall_score"]),
            "official_verdict": gt["verdict"],
            "shadow_verdict": val_oracle["verdict"],
        })

        lenient_scores = {k: min(4, int(v) + 1) for k, v in gt["criterion_scores"].items()}
        raw_lenient = d1.build_canonical_judgement(c, criterion_scores=lenient_scores, critical_errors=[])
        val_lenient = d1.validate_judgement(
            raw_lenient,
            rubric=c["rubric"],
            text=c["answer_text"],
            question_id=c["question_id"],
            answer_revision_id=c["answer_revision_id"],
            calibration_baseline=baseline_id,
        )
        lenient_drift_rows.append({
            "question_id": c["question_id"],
            "max_points": 100.0,
            "official_points": float(gt["overall_score"]),
            "shadow_points": float(val_lenient["overall_score"]),
            "official_verdict": gt["verdict"],
            "shadow_verdict": val_lenient["verdict"],
        })

    workspace_bench = asyncio.run(_run_workspace_shadow_benchmark())

    report = {
        "benchmark": "wave4_d5_shadow_judge",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "golden_dataset_id": golden["dataset_id"],
        "golden_sha256": golden["_sha256"],
        "golden_case_count": len(cases),
        "canonical_baseline": summarize_shadow_deltas(canonical_rows),
        "lenient_plus1_drift_simulation": summarize_shadow_deltas(lenient_drift_rows),
        "workspace_config_changed_shadow_run": workspace_bench,
    }
    out_path = REPO_DIR / "docs" / "benchmarks" / "d5-shadow-judge-20261203.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
