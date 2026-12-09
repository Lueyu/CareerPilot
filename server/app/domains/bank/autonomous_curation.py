"""Async interview-note import, context-aware autonomous curation (ADMIT/ADAPT/SKIP), and RL trace persistence."""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import logging
import re
from contextlib import suppress
from typing import Any, Iterable
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import db as app_db
from app.ai.llm.adapter import adapter as default_llm_adapter, prompt_messages
from app.domains.assessment.live_tasks.state import _publish, serialize_background_task
from app.domains.bank.benchmark_jd import SKILL_KEYWORDS
from app.domains.bank.import_helpers import SKILL_TOPIC, normalized_title
from app.domains.bank.import_text import extract_structured_questions, read_json
from app.domains.bank.practice import visible_question_workspace_clause
from app.domains.project.context import project_profile
from app.domains.project.ephemeral_scanner import extract_text_from_upload_bytes, scan_external_project_url
from app.models.background_task import BackgroundTask
from app.models.curation_trace import CurationDecisionTrace
from app.models.jd import JdSource
from app.models.memory import MemoryItem
from app.models.project import Project
from app.models.question import SOURCE_PRIVATE, Question
from app.models.skill import Skill
from app.models.workspace import Workspace

TASK_KIND_IMPORT_NOTES = "import_interview_notes"
_ACTIVE_CURATION_TASKS: dict[str, asyncio.Task[Any]] = {}
logger = logging.getLogger(__name__)
_PG_UNSAFE_CHARS_RE = re.compile(r"[\x00\ud800-\udfff]")


def _sanitize_pg_text(value: str | None) -> str:
    """Strip NUL bytes and lone UTF-16 surrogates rejected by PostgreSQL TEXT/JSONB."""
    return _PG_UNSAFE_CHARS_RE.sub("", value) if value else ""


def _sanitize_pg_json(value: Any) -> Any:
    """Recursively sanitize nested JSON payloads before PostgreSQL JSONB persistence."""
    if isinstance(value, str):
        return _sanitize_pg_text(value)
    if isinstance(value, dict):
        return {_sanitize_pg_text(str(k)): _sanitize_pg_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_pg_json(item) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_pg_json(item) for item in value]
    return value


def _safe_curation_error_message(exc: Exception) -> str:
    """Return a concise user-facing curation error without leaking SQL statements or driver internals."""
    raw = _sanitize_pg_text(str(exc)).strip()
    low = raw.lower()
    if any(marker in low for marker in ("[sql:", "sqlalchemy", "asyncpg", "insert into", "update ", "select ", "psycopg")):
        return "面经解析结果写入数据库时发生异常，请重试或换用纯文本/Markdown 导入。"
    return (raw[:200] or "面经智能导入与筛选执行失败，请稍后重试。")

_NOISE_PATTERNS = re.compile(
    r"(自我介绍|反问环节|你有什么想问|期望薪资|薪资福利|什么时候入职|能实习几个月|为什么离职|个人爱好|办公地点|hr\s*面|谈薪|加班怎么看)", re.I
)
_OFF_ROLE_HINTS = (
    "会计", "借贷记账", "税务申报", "增值税", "临床", "外科手术", "缝合", "护理学",
    "photoshop", "抠图", "美甲", "烹饪", "土木工程", "建筑力学", "房产中介", "电话销售",
)
_ENG_SIGNAL_RE = re.compile(
    r"(设计|架构|原理|区别|优化|实现|解决|算法|模型|缓存|数据库|索引|并发|异步|检索|重排|微调|提示词|工具|内存|延迟|吞吐|降级|限流|幂等|评测|系统|rag|llm|agent|sql|redis|kafka|mcp|api|http|tcp|docker|k8s|python|java|go|react)", re.I
)
_CN_STOP = frozenset({"什么", "怎么", "如何", "为什么", "一下", "进行", "可以", "这个", "那个", "是否", "以及", "一个", "我们", "你们", "你的", "常见"})


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _tokenize(text: str) -> set[str]:
    low = (text or "").lower()
    tokens = {w for w in re.findall(r"[a-z][a-z0-9_+#.-]{1,24}", low) if len(w) >= 2}
    for terms in SKILL_KEYWORDS.values():
        for term in terms:
            if (t := term.lower().strip()) and t in low:
                tokens.add(t)
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", low):
        for i in range(len(run) - 1):
            if (bg := run[i : i + 2]) not in _CN_STOP:
                tokens.add(bg)
    return tokens


def _infer_skill_key(text: str) -> str:
    low = (text or "").lower()
    best_key, best_hits = "agent", 0
    for key, terms in SKILL_KEYWORDS.items():
        if (hits := sum(1 for t in terms if t.lower() in low)) > best_hits:
            best_key, best_hits = key, hits
    return best_key


def _jaccard(a: set[str], b: set[str]) -> float:
    return (len(a & b) / len(a | b)) if (a and b) else 0.0


def _wipe_files_mem(files_mem: list[tuple[str, bytearray]]) -> None:
    for _, buf in files_mem:
        if isinstance(buf, bytearray):
            if len(buf):
                buf[:] = b"\x00" * len(buf)
            buf.clear()
    files_mem.clear()


def _extract_candidates_from_text(text: str, *, company: str | None = None, role: str | None = None) -> list[dict[str, Any]]:
    raw = _sanitize_pg_text(text).strip()
    clean_company = _sanitize_pg_text(company).strip() or None
    clean_role = _sanitize_pg_text(role).strip() or None
    if not raw:
        return []
    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []

    def _add(title: str, answer: str = "", conf: float = 0.75) -> None:
        clean = re.sub(r"^\s*(?:[-*•]+|\d+[.、)])\s*", "", _sanitize_pg_text(title)).strip()
        clean = re.sub(r"^\s*(?:问|问题|Q\d*|q\d*)\s*[:：]\s*", "", clean).strip()
        norm = normalized_title(clean)
        if len(clean) < 4 or not norm or norm in seen:
            return
        seen.add(norm)
        candidates.append({"title": clean[:240], "answer": _sanitize_pg_text(answer).strip()[:4000], "confidence": conf, "company": clean_company, "role": clean_role})

    for item in extract_structured_questions(raw, include_numbered_answers=True):
        _add(item.get("title") or "", item.get("answer") or "", float(item.get("confidence") or 0.75))
    if not candidates:
        for ln in (line.strip() for line in raw.splitlines()):
            if len(ln) >= 6 and not ln.startswith("```") and (ln.endswith(("?", "？")) or re.match(r"^(?:[-*•]|\d+[.、)]|Q\d*[:：])", ln, re.I)):
                _add(ln, "", 0.65)
    return candidates[:40]


def _decision(action: str, confidence: float, rationale: str, title: str, skill_key: str, *, adapted_prompt: str = "", matched_project: str | None = None) -> dict[str, Any]:
    return {
        "ai_action": action, "confidence": round(max(0.0, min(1.0, confidence)), 2), "rationale": rationale[:400],
        "adapted_title": title[:240], "adapted_prompt": adapted_prompt[:600], "matched_project_name": matched_project, "suggested_skill_key": skill_key,
    }


async def evaluate_question_for_curation(
    question_dict: dict[str, Any], *, projects: list[dict[str, Any]], memories: list[str],
    target_jd: dict[str, Any] | str | None, existing_titles: Iterable[str], llm_adapter: Any = None,
) -> dict[str, Any]:
    """Context-aware ADMIT / ADAPT / SKIP evaluator (LLM-capable with deterministic semantic/dedup fallback)."""
    title = str(question_dict.get("title") or "").strip()
    answer = str(question_dict.get("answer") or "").strip()
    q_text = f"{title}\n{answer}".strip()
    skill_key = _infer_skill_key(q_text)
    norm_t, q_tokens = normalized_title(title), _tokenize(title)

    for ex in (str(t) for t in existing_titles if t):
        if normalized_title(ex) == norm_t or _jaccard(q_tokens, _tokenize(ex)) >= 0.72:
            return _decision(CurationDecisionTrace.ACTION_SKIP, 0.93, "题库中已存在高度相似题目，自动去重过滤。", title, skill_key)

    active_adapter = llm_adapter if llm_adapter is not None else (default_llm_adapter if default_llm_adapter.active else None)
    if active_adapter is not None and hasattr(active_adapter, "complete"):
        try:
            sys_prompt = "You are an autonomous interview question curator. Output strict JSON: {ai_action:'ADMIT'|'ADAPT'|'SKIP', confidence, rationale, adapted_title, adapted_prompt, matched_project_name}."
            payload = {"question": {"title": title, "answer": answer[:800]}, "projects": projects[:5], "memories": memories[:10], "target_jd": target_jd}
            res = await active_adapter.complete(prompt_messages(sys_prompt, json.dumps(payload, ensure_ascii=False)), json_mode=True, timeout=20.0)
            parsed = read_json(getattr(res, "content", "") or "")
            if isinstance(parsed, dict) and parsed.get("ai_action") in ("ADMIT", "ADAPT", "SKIP"):
                return _decision(
                    parsed["ai_action"], float(parsed.get("confidence") or 0.8),
                    str(parsed.get("rationale") or "AI 结合岗位与项目画像自动评估。"),
                    str(parsed.get("adapted_title") or title), skill_key,
                    adapted_prompt=str(parsed.get("adapted_prompt") or ""),
                    matched_project=parsed.get("matched_project_name") or None,
                )
        except Exception:
            pass

    if len(title) < 6 or _NOISE_PATTERNS.search(title):
        return _decision(CurationDecisionTrace.ACTION_SKIP, 0.90, "属于寒暄、流程或非核心能力考察问题，自动过滤。", title, skill_key)

    jd_text = target_jd if isinstance(target_jd, str) else (" ".join([
        str(target_jd.get("role") or ""), str(target_jd.get("summary") or ""), str(target_jd.get("text") or ""),
        " ".join(target_jd.get("requirements") or []), " ".join(target_jd.get("keywords") or []),
    ]) if isinstance(target_jd, dict) else "")
    mem_text = " ".join(memories)
    jd_tokens, mem_tokens, all_q_tokens = _tokenize(jd_text), _tokenize(mem_text), _tokenize(q_text)

    best_proj_name: str | None = None
    best_proj_hits: list[str] = []
    for proj in projects:
        p_name = str(proj.get("name") or "").strip()
        p_blob = " ".join([p_name, " ".join(proj.get("stack") or []), str(proj.get("summary") or ""),
                           " ".join((proj.get("profile") or {}).values()) if isinstance(proj.get("profile"), dict) else ""])
        overlap = sorted(all_q_tokens & _tokenize(p_blob))
        if p_name and p_name.lower() in q_text.lower() and p_name not in overlap:
            overlap.insert(0, p_name)
        if len(overlap) > len(best_proj_hits):
            best_proj_name, best_proj_hits = p_name or None, overlap

    low_q = q_text.lower()
    user_ctx_low = f"{jd_text} {mem_text} {' '.join(str(p.get('name') or '') for p in projects)}".lower()
    off_hits = [w for w in _OFF_ROLE_HINTS if w in low_q and w not in user_ctx_low]
    if off_hits and not best_proj_hits and not (all_q_tokens & jd_tokens):
        return _decision(CurationDecisionTrace.ACTION_SKIP, 0.87, f"命中非目标岗位领域词（{off_hits[0]}），与当前 JD 和项目画像无关，自动过滤。", title, skill_key)

    if best_proj_name and len(best_proj_hits) >= 2:
        adapted_title = title if best_proj_name.lower() in title.lower() else f"{title.rstrip('？? ')}（结合项目「{best_proj_name}」）？"
        terms_str = "、".join(best_proj_hits[:3])
        prompt = f"追问锚点：请结合你在「{best_proj_name}」项目中围绕 {terms_str} 的真实架构选型、量化指标与故障降级方案展开回答。"
        return _decision(CurationDecisionTrace.ACTION_ADAPT, min(0.95, 0.76 + 0.04 * len(best_proj_hits)),
                         f"匹配你的项目「{best_proj_name}」（关键词：{terms_str}），已结合项目经历改写追问锚点。",
                         adapted_title, skill_key, adapted_prompt=prompt, matched_project=best_proj_name)

    if jd_overlap := sorted(all_q_tokens & (jd_tokens | mem_tokens)):
        return _decision(CurationDecisionTrace.ACTION_ADMIT, min(0.92, 0.75 + 0.03 * len(jd_overlap)),
                         f"命中目标岗位 JD / 长期记忆关注点（{'、'.join(jd_overlap[:3])}），直接收编入库。",
                         title, skill_key, matched_project=best_proj_name if best_proj_hits else None)

    if _ENG_SIGNAL_RE.search(q_text):
        return _decision(CurationDecisionTrace.ACTION_ADMIT, 0.74, "符合核心工程面试考察维度，已自动收编进入面经库。", title, skill_key)
    return _decision(CurationDecisionTrace.ACTION_SKIP, 0.80, "与当前目标岗位、技术栈和项目画像缺少明确关联，已归入 30 天自动过滤池。", title, skill_key)


def _build_answer_markdown(raw_answer: str, title: str, adapted_prompt: str, rationale: str) -> str:
    body = (
        f"> [!TIP]\n> {rationale}\n\n### 参考解析\n{raw_answer.strip()}"
        if raw_answer.strip()
        else f"> [!TIP]\n> {rationale}\n\n### 核心作答结构\n1. **先给结论**：围绕「{title}」一句话点明核心机制与工程取舍。\n2. **结构化拆解**：说明关键数据结构/流程、边界条件与量化指标。\n3. **故障与权衡**：补充超时、降级、一致性或成本方面的真实取舍。"
    )
    return f"{body}\n\n> [!IMPORTANT]\n> {adapted_prompt.strip()}" if adapted_prompt.strip() else body


async def admit_question_from_trace(
    session: AsyncSession, ws: Workspace, trace: CurationDecisionTrace, *, eval_result: dict[str, Any] | None = None,
) -> Question:
    """Create and link an admitted Question from a CurationDecisionTrace (used by curation & salvage)."""
    raw_q, ev = _sanitize_pg_json(trace.raw_question_json or {}), _sanitize_pg_json(eval_result or {})
    title = _sanitize_pg_text(str(ev.get("adapted_title") or raw_q.get("title") or "未命名面经题")).strip()[:240]
    skill_key = _sanitize_pg_text(str(ev.get("suggested_skill_key") or _infer_skill_key(title)))
    skills = {s.key: s for s in (await session.scalars(select(Skill))).all()}
    matched_skill = skills.get(skill_key) or skills.get("agent") or next(iter(skills.values()), None)
    matched_project = _sanitize_pg_text(str(ev.get("matched_project_name") or "")).strip() or None
    adapted_prompt = _sanitize_pg_text(str(ev.get("adapted_prompt") or ""))
    rationale = _sanitize_pg_text(trace.rationale or "AI 自主收编面经题")
    q = Question(
        short_code=f"Q-CUR-{uuid4().hex[:8].upper()}", workspace_id=ws.id, title=title,
        qtype=_sanitize_pg_text(str(raw_q.get("qtype") or "open"))[:24], topic=SKILL_TOPIC.get(skill_key, "harness"),
        skill_id=matched_skill.id if matched_skill else None, difficulty=int(raw_q.get("difficulty") or 3),
        answer_html=_build_answer_markdown(_sanitize_pg_text(str(raw_q.get("answer") or "")), title, adapted_prompt, rationale),
        rubric={"points": [{"title": "核心结论与项目取舍", "keywords": [skill_key]}], "max_points": 5.0, "source": "interview_curation"},
        company=_sanitize_pg_text(str(raw_q.get("company") or "面经精选"))[:160], role=_sanitize_pg_text(str(raw_q.get("role") or ws.target_role or ""))[:120] or None,
        source_type=SOURCE_PRIVATE, tags=[t for t in (skill_key, matched_project, trace.ai_action.lower()) if t], is_demo=ws.is_demo,
        generation_meta=_sanitize_pg_json({
            "source": "interview_curation", "ai_rationale": rationale, "curation_action": trace.ai_action,
            "curation_trace_id": trace.id, "matched_project": matched_project, "adapted_prompt": adapted_prompt,
            "confidence": trace.confidence, "archived": False,
        }),
    )
    session.add(q)
    await session.flush()
    trace.admitted_question_id = q.id
    return q


def _stage_payload(done_idx: int, counts: dict[str, int] | None = None) -> list[dict[str, Any]]:
    c = counts or {}
    labels = [("parse", "解析原文与附件"), ("extract", "提取候选面试题"), ("evaluate", "结合项目与 JD 自主评估"),
              ("admit", f"入库完成：收编 {c.get('admitted', 0)} 题，过滤 {c.get('skipped', 0)} 题")]
    return [{"key": k, "label": lbl, "status": "completed" if i < done_idx else ("running" if i == done_idx else "pending")} for i, (k, lbl) in enumerate(labels)]


async def _load_workspace_context(session: AsyncSession, ws: Workspace) -> tuple[list[dict], list[str], dict, list[str]]:
    proj_rows = (await session.scalars(select(Project).where(Project.workspace_id == ws.id, Project.archived_at.is_(None)).order_by(Project.id.desc()).limit(10))).all()
    projects = [{"id": p.id, "name": p.name, "stack": list((p.meta or {}).get("stack") or []), "summary": (p.meta or {}).get("description") or "", "profile": project_profile(p)} for p in proj_rows]
    mem_rows = (await session.scalars(select(MemoryItem).where(MemoryItem.workspace_id == ws.id, MemoryItem.status == MemoryItem.STATUS_ACTIVE).order_by(MemoryItem.importance.desc(), MemoryItem.id.desc()).limit(30))).all()
    memories = [m.content for m in mem_rows if m.content]
    latest_jd = (await session.scalars(select(JdSource).where(JdSource.workspace_id == ws.id).order_by(JdSource.id.desc()).limit(1))).first()
    target_jd = (
        {"role": latest_jd.role or ws.target_role, "text": latest_jd.raw_text, "requirements": list((latest_jd.parsed or {}).get("requirements") or []), "keywords": list((latest_jd.parsed or {}).get("keywords") or [])}
        if latest_jd else {"role": ws.target_role or "AI Agent 应用开发工程师", "text": ws.target_role or ""}
    )
    existing = list((await session.scalars(select(Question.title).where(visible_question_workspace_clause(ws.id)))).all())
    return projects, memories, target_jd, existing


async def _run_curation_background_task(
    task_id: str, workspace_id: int, *, pasted_text: str, url: str | None,
    files_mem: list[tuple[str, bytearray]], source_kind: str, company: str | None, role: str | None,
) -> None:
    try:
        async with app_db.SessionLocal() as session:
            row, ws = await session.get(BackgroundTask, task_id), await session.get(Workspace, workspace_id)
            if row is None or ws is None:
                return
            row.status, row.started_at, row.stage, row.progress_pct, row.stages_json, row.updated_at = (
                BackgroundTask.STATUS_RUNNING, _utc_now(), "解析原文与附件", 20, _stage_payload(0), _utc_now()
            )
            await session.commit()
            _publish(task_id, "progress", serialize_background_task(row))

            text_parts = [pasted_text.strip()] if pasted_text.strip() else []
            for fname, fbuf in files_mem:
                with suppress(Exception):
                    if (extracted := extract_text_from_upload_bytes(fname, bytes(fbuf))[0].strip()):
                        text_parts.append(extracted)
            if url and url.strip():
                with suppress(Exception):
                    dossier = await scan_external_project_url(url.strip(), role_hint=ws.target_role, workspace_id=ws.id)
                    text_parts.extend(filter(None, [dossier.get("summary") or "", *(dossier.get("interview_probes") or [])]))

            candidates = _extract_candidates_from_text("\n\n".join(text_parts), company=company, role=role)
            row.stage, row.target_count, row.progress_pct, row.stages_json, row.updated_at = (
                f"提取候选面试题（{len(candidates)} 题）", len(candidates), 45, _stage_payload(1), _utc_now()
            )
            await session.commit()
            _publish(task_id, "progress", serialize_background_task(row))

            projects, memories, target_jd, existing_titles = await _load_workspace_context(session, ws)
            ctx_snap = _sanitize_pg_json({"target_role": target_jd.get("role"), "project_names": [p["name"] for p in projects], "memory_count": len(memories), "jd_keywords": list(target_jd.get("keywords") or [])[:12]})
            ctx_digest = hashlib.sha256(json.dumps(ctx_snap, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()

            row.stage, row.progress_pct, row.stages_json, row.updated_at = "结合你的项目与 JD 评估", 75, _stage_payload(2), _utc_now()
            await session.commit()

            admitted_cnt = adapted_cnt = skipped_cnt = 0
            trace_ids: list[int] = []
            for cand in candidates:
                clean_cand = _sanitize_pg_json(cand)
                ev = _sanitize_pg_json(await evaluate_question_for_curation(clean_cand, projects=projects, memories=memories, target_jd=target_jd, existing_titles=existing_titles))
                trace = CurationDecisionTrace(
                    workspace_id=ws.id, task_id=task_id, source_kind=source_kind, context_digest=ctx_digest,
                    context_snapshot_json=ctx_snap, raw_question_json=clean_cand, ai_action=ev["ai_action"],
                    confidence=float(ev["confidence"]), rationale=_sanitize_pg_text(str(ev.get("rationale") or ""))[:400], explicit_reward=0, implicit_signals_json={},
                )
                session.add(trace)
                await session.flush()
                trace_ids.append(trace.id)
                if ev["ai_action"] in (CurationDecisionTrace.ACTION_ADMIT, CurationDecisionTrace.ACTION_ADAPT):
                    q = await admit_question_from_trace(session, ws, trace, eval_result=ev)
                    existing_titles.extend((q.title, clean_cand["title"]))
                    admitted_cnt += 1
                    adapted_cnt += int(ev["ai_action"] == CurationDecisionTrace.ACTION_ADAPT)
                else:
                    skipped_cnt += 1

            now = _utc_now()
            counts = {"total": len(candidates), "admitted": admitted_cnt, "adapted": adapted_cnt, "skipped": skipped_cnt}
            row.status, row.completed_count, row.progress_pct = BackgroundTask.STATUS_COMPLETED, admitted_cnt, 100
            row.stage = f"入库完成：收编 {admitted_cnt} 题，过滤 {skipped_cnt} 题"
            row.stages_json = _stage_payload(4, counts)
            row.config_json = {**(row.config_json or {}), "summary": {**counts, "trace_ids": trace_ids}}
            row.updated_at = row.finished_at = now
            await session.commit()
            _publish(task_id, "completed", serialize_background_task(row))
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("Curation background task %s failed (%s): %s", task_id, type(exc).__name__, _sanitize_pg_text(str(exc))[:240])
        with suppress(Exception):
            async with app_db.SessionLocal() as err_session:
                if (row := await err_session.get(BackgroundTask, task_id)) is not None:
                    now = _utc_now()
                    row.status, row.stage, row.updated_at, row.finished_at = BackgroundTask.STATUS_FAILED, "failed", now, now
                    row.error_detail = {"code": "CURATION_FAILED", "message": _safe_curation_error_message(exc)}
                    await err_session.commit()
                    _publish(task_id, "failed", serialize_background_task(row))
    finally:
        _wipe_files_mem(files_mem)


async def enqueue_interview_note_import_task(
    session: AsyncSession, ws: Workspace, *, pasted_text: str = "", url: str | None = None,
    files_mem: list[tuple[str, bytes | bytearray]] | None = None, source_kind: str = "upload",
    company: str | None = None, role: str | None = None,
) -> dict[str, Any]:
    """Create a unified BackgroundTask (`import_interview_notes`) and dispatch async curation."""
    owned_files = [(fname, bytearray(raw)) for fname, raw in (files_mem or [])]
    norm_source = {"upload": "file", "file": "file", "url": "url", "text": "text", "chat": "chat"}.get((source_kind or "").lower())
    norm_source = norm_source or ("file" if owned_files else ("url" if (url or "").strip() else "text"))

    clean_pasted = _sanitize_pg_text(pasted_text or "")
    clean_company = _sanitize_pg_text(company).strip() or None
    clean_role = _sanitize_pg_text(role).strip() or None
    task_id, now = f"task_{uuid4().hex[:16]}", _utc_now()
    title_suffix = f" · {len(owned_files)} 个文件" if owned_files else (" · 链接解析" if url else "")
    row = BackgroundTask(
        id=task_id, workspace_id=ws.id, kind=TASK_KIND_IMPORT_NOTES, status=BackgroundTask.STATUS_QUEUED,
        title=f"面经智能导入与筛选{title_suffix}"[:200], target_count=0, completed_count=0, retry_round=0,
        max_retry_rounds=1, timeout_seconds=180, stage="queued", progress_pct=5,
        config_json=_sanitize_pg_json({"task_type": TASK_KIND_IMPORT_NOTES, "source_kind": norm_source, "has_url": bool(url and url.strip()), "file_count": len(owned_files), "company": clean_company, "role": clean_role}),
        stages_json=_stage_payload(0), thinking_log=[], created_at=now, updated_at=now,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)

    runner = asyncio.create_task(
        _run_curation_background_task(task_id, ws.id, pasted_text=clean_pasted, url=url, files_mem=owned_files, source_kind=norm_source, company=clean_company, role=clean_role),
        name=f"curation-{task_id}",
    )
    _ACTIVE_CURATION_TASKS[task_id] = runner
    runner.add_done_callback(lambda _t, tid=task_id: _ACTIVE_CURATION_TASKS.pop(tid, None))
    return {**serialize_background_task(row), "task_type": row.kind}


async def await_curation_task(task_id: str, timeout: float = 10.0) -> None:
    """Await an in-flight curation background task (useful for graceful drain & tests)."""
    task = _ACTIVE_CURATION_TASKS.get(task_id)
    if task is not None and not task.done():
        await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
