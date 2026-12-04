from datetime import datetime

from sqlalchemy import exists, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Exam, ExamAnswer, ExamQuestion, MemoryItem

TASK_COMPLETION_TYPE = "TaskCompletion"


async def sync_exam_completion_memory(session: AsyncSession, workspace_id: int) -> None:
    """Capture newly completed answered exams for a workspace at exam-completion time.

    Uses schema-agnostic SQLAlchemy Core (matching `017_exam_completion_memory.sql`)
    so isolated test schemas without `public` stored procedures work identically.
    """
    if not isinstance(session, AsyncSession):
        return
    await session.flush()

    answered_clause = exists(
        select(literal(1))
        .select_from(ExamQuestion)
        .join(ExamAnswer, ExamAnswer.exam_question_id == ExamQuestion.id)
        .where(
            ExamQuestion.exam_id == Exam.id,
            or_(
                ExamAnswer.choice_index >= 0,
                ExamAnswer.text_answer.op("~")(r"[^[:space:]　]"),
                ExamAnswer.transcript.op("~")(r"[^[:space:]　]"),
            ),
        )
    )
    existing_item = MemoryItem.__table__.alias("existing_exam_mem")
    source_ref_expr = literal("exam_completion:") + func.cast(Exam.id, MemoryItem.source_ref.type)
    not_recorded_clause = ~exists(
        select(literal(1))
        .select_from(existing_item)
        .where(
            existing_item.c.workspace_id == Exam.workspace_id,
            existing_item.c.mtype == TASK_COMPLETION_TYPE,
            existing_item.c.source_ref == source_ref_expr,
        )
    )

    src_select = select(
        Exam.workspace_id,
        literal(TASK_COMPLETION_TYPE),
        literal("已记录考试完成：") + Exam.title,
        literal("SYSTEM"),
        source_ref_expr,
        literal(MemoryItem.STATUS_CANDIDATE),
        literal(1),
        literal("CURRENT"),
        func.jsonb_build_object(
            "exam_id",
            Exam.id,
            "exam_kind",
            Exam.kind,
            "completed_at",
            Exam.completed_at,
        ),
        Exam.completed_at,
    ).where(
        Exam.workspace_id == workspace_id,
        Exam.status == Exam.STATUS_COMPLETED,
        Exam.completed_at.is_not(None),
        answered_clause,
        not_recorded_clause,
    )

    stmt = (
        insert(MemoryItem)
        .from_select(
            [
                "workspace_id",
                "mtype",
                "content",
                "source",
                "source_ref",
                "status",
                "revision",
                "freshness",
                "meta",
                "created_at",
            ],
            src_select,
        )
        .on_conflict_do_nothing()
    )
    await session.execute(stmt)


async def record_task_completion(session, task):
    await session.execute(insert(MemoryItem).values(
        workspace_id=task.workspace_id,
        mtype=TASK_COMPLETION_TYPE,
        content=f"已记录学习任务完成：{task.title}",
        source="SYSTEM",
        source_ref=f"learning_task:{task.id}",
        status=MemoryItem.STATUS_CANDIDATE,
        meta={
            "source_task_id": task.id,
            "completed_at": task.completed_at.isoformat(),
            "task_kind": task.kind,
            **({"exam_id": task.content["retest_result"]["exam_id"]} if task.kind == "RETEST" else {}),
        },
    ).on_conflict_do_nothing())


async def record_daily_plan_evidence(
    session: AsyncSession, *, workspace_id: int, item_key: str, title: str, note: str, completed_at: datetime,
) -> None:
    await session.execute(insert(MemoryItem).values(
        workspace_id=workspace_id,
        mtype=TASK_COMPLETION_TYPE,
        content=f"自记学习进度：{title}\n{note}",
        source="SYSTEM",
        source_ref=f"daily_plan:{item_key}",
        status=MemoryItem.STATUS_CANDIDATE,
        meta={
            "daily_plan_date": completed_at.date().isoformat(),
            "daily_plan_item_key": item_key,
            "evidence_kind": "self_report",
            "completed_at": completed_at.isoformat(),
        },
    ).on_conflict_do_nothing())
