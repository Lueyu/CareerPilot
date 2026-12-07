from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import JSONB

from app.config import get_settings
from app.platform.i18n.core import request_language
from app.models.study_chat import StudyMessage, StudySession


async def admit_generation(session, workspace_id):
    """Caller holds the Workspace row lock until its turn is committed."""
    settings = get_settings()
    await session.execute(select(func.pg_advisory_xact_lock(20261128, 1101)))
    active = select(StudySession.workspace_id).join(
        StudyMessage, StudyMessage.session_id == StudySession.id,
    ).where(
        StudyMessage.role == "assistant", StudyMessage.status == "generating",
        StudyMessage.expires_at > func.clock_timestamp(),
    ).subquery()
    total, workspace = (await session.execute(select(
        func.count(), func.count().filter(active.c.workspace_id == workspace_id),
    ).select_from(active))).one()
    if workspace >= settings.study_generation_workspace_limit or total >= settings.study_generation_global_limit:
        detail = ("学习回复正在生成，请稍后重试。" if request_language() == "zh-CN"
                  else "Study generation capacity is full. Retry shortly.")
        raise HTTPException(429, detail, headers={"Retry-After": "2"})
    return {
        "workspace_id": workspace_id,
        "workspace_limit": settings.study_generation_workspace_limit,
        "global_accepted_limit": settings.study_generation_global_limit,
    }


def generation_event(trace, event, attempt):
    trace["lifecycle"] = [*(trace.get("lifecycle") or [])[-31:], {
        "event": event, "attempt": attempt, "at": datetime.now(timezone.utc).isoformat(),
    }]


def interrupted_coach(event):
    trace = func.coalesce(StudyMessage.coach["trace"], literal({}, type_=JSONB))
    events = func.coalesce(StudyMessage.coach["trace"]["lifecycle"], literal([], type_=JSONB))
    terminal = func.jsonb_build_object(
        "stage", "interrupted", "error_kind", event, "lifecycle",
        events.op("||")(func.jsonb_build_array(func.jsonb_build_object(
            "event", event, "attempt", StudyMessage.attempt, "at", func.clock_timestamp(),
        ))),
    )
    return StudyMessage.coach.op("||")(func.jsonb_build_object("trace", trace.op("||")(terminal)))


def select_turn_tool_flags(turn: dict, question: str = "") -> dict[str, bool]:
    """Compute per-turn OpenAI tool-schema pruning flags purely from session state."""
    del question
    row = turn.get("row")
    ctx = getattr(row, "context", None) if row is not None else None
    ctx = ctx if isinstance(ctx, dict) else {}
    coach = turn.get("coach") if isinstance(turn.get("coach"), dict) else {}
    active_skills = [str(s).strip() for s in (coach.get("active_skills") or []) if str(s).strip()]
    single = str(coach.get("active_skill") or "").strip()
    if single and single not in active_skills:
        active_skills.append(single)

    import_staging = ctx.get("interview_import")
    has_import_staging = bool(isinstance(import_staging, dict) and (import_staging.get("items") or []))
    include_import_tools = has_import_staging or ("import_interview" in active_skills)

    has_folder = bool(isinstance(ctx.get("authorized_folder"), dict) and ctx["authorized_folder"].get("file_count"))
    has_bound_project = bool(turn.get("has_bound_project", True)) or has_folder
    include_visual_tools = not bool(coach.get("workflow"))

    return {
        "include_project_tools": has_bound_project,
        "include_visual_tools": include_visual_tools,
        "include_import_tools": include_import_tools,
        "include_folder_tools": has_folder,
    }


_SENTENCE_BOUNDARIES = "。！？.!?\n"


def salvage_truncated_stream_result(
    result,
    fragments: list[str],
    *,
    artifact: str | None = None,
    language: str = "zh-CN",
):
    """Preserve substantial streamed prose at a complete sentence boundary when finish_reason=length."""
    from app.ai.llm.adapter import LLMCallResult

    if result is None or result.ok or artifact:
        return result
    meta = dict(result.meta or {})
    if str(meta.get("stream_error") or "").lower() != "output_truncated":
        return result
    streamed = "".join(fragments).strip()
    est_tokens = sum(1.0 if ord(ch) > 127 else 0.35 for ch in streamed)
    if len(streamed) < 200 or est_tokens < 60:
        return result
    if streamed[-1] not in _SENTENCE_BOUNDARIES:
        last_end = max(streamed.rfind(ch) for ch in _SENTENCE_BOUNDARIES)
        if last_end < 0:
            return result
        trimmed = streamed[: last_end + 1].rstrip()
        if len(trimmed) < 160:
            return result
        streamed = trimmed
    is_en = str(language or "zh-CN").lower().startswith("en")
    note = (
        '\n\n---\n> *This reply reached the model\'s single-turn output limit and wrapped up at a complete sentence. Reply "Continue" to expand further.*'
        if is_en
        else "\n\n---\n> *本轮回答已触达模型单次输出上限并自动收尾，直接回复「继续」即可接着展开。*"
    )
    meta["salvaged_truncation"] = True
    return LLMCallResult(
        ok=True,
        content=streamed + note,
        finish_reason="length",
        usage=result.usage,
        meta=meta,
    )
