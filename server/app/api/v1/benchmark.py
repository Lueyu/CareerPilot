"""岗位对标 API: 种子标准 / JD 导入与对标版本生成。"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.i18n.core import message as localized_message
from app.api.deps import get_workspace
from app.db import get_session
from app.models import JdSource, JobStandard, Skill, Workspace
from app.domains.bank.benchmark_jd import build_targets, parse_jd
from app.domains.assessment.competency import recompute_skill_states
from app.domains.bank.taxonomy import ensure_workspace_skills, seniority_label, sync_workspace_skills_from_profile
from app.domains.bank.tenant_standard import tenant_standard, uses_tenant_standard
from app.ai.telemetry.tracing import add_span, emit_event, finish_trace, start_trace

router = APIRouter()

NEXT_STEP = {
    "UNKNOWN": "先做一次独立诊断",
    "NEEDS_VALIDATION": "补充一次专项验证",
    "BELOW_TARGET": "进入学习计划补齐差距",
    "MEETS_TARGET": "保持: 安排延迟复测",
    "ABOVE_TARGET": "维持现状或挑战更高职级",
}


def _standard_note(standard: JobStandard, tenant: bool) -> str:
    if standard.is_seed:
        return "种子假设 · 非统计结论"
    if tenant:
        return f"参考 {standard.jd_sample_count} 份 JD · 权重仍为种子假设"
    return f"基于 {standard.jd_sample_count} 份 JD 提炼 · 可回退种子"


@router.get("/benchmark")
async def benchmark(
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    tenant = uses_tenant_standard(ws)
    if tenant:
        standard = await tenant_standard(session, ws, persist_seed=True)
        if standard is None:
            return {"standard": None, "rows": []}
        states = await recompute_skill_states(session, ws.id, standard=standard)
        rows = []
        for t in sorted(standard.targets, key=lambda x: -x.weight_pct):
            state = next((s for s in states if s.skill_id == t.skill_id), None)
            level = state.estimated_level if state else None
            rows.append(
                {
                    "skill": {"key": t.skill.key, "name": t.skill.name},
                    "weight_pct": t.weight_pct,
                    "target_level": t.target_level,
                    "current_level": level,
                    "status": state.status if state else "UNKNOWN",
                    "evidence_coverage": state.evidence_coverage if state else 0,
                    "confidence": state.confidence if state else 0.0,
                    "next_step": NEXT_STEP.get(state.status if state else "UNKNOWN", ""),
                }
            )
        return {
            "standard": {
                "role": standard.role,
                "level": standard.level,
                "version": standard.version,
                "jd_sample_count": standard.jd_sample_count,
                "is_seed": standard.is_seed,
                "note": _standard_note(standard, tenant),
            },
            "rows": rows,
        }

    ws_skills = await ensure_workspace_skills(session, ws)
    if not ws_skills:
        return {"standard": None, "rows": []}
    states = await recompute_skill_states(session, ws.id)
    jd_count = int(
        await session.scalar(select(func.count(JdSource.id)).where(JdSource.workspace_id == ws.id)) or 0
    )
    ob = (ws.preferences or {}).get("onboarding") if isinstance(ws.preferences, dict) else {}
    custom_lvl = (ob or {}).get("custom_level_label")
    rows = []
    for ws_sk in sorted(ws_skills, key=lambda x: (-x.weight_pct, x.sort_order)):
        state = next((s for s in states if s.skill_id == ws_sk.skill_id), None)
        level = state.estimated_level if state else None
        rows.append(
            {
                "skill": {"key": ws_sk.key, "name": ws_sk.name},
                "weight_pct": ws_sk.weight_pct,
                "target_level": ws_sk.target_level,
                "current_level": level,
                "status": state.status if state else "UNKNOWN",
                "evidence_coverage": state.evidence_coverage if state else 0,
                "confidence": state.confidence if state else 0.0,
                "next_step": NEXT_STEP.get(state.status if state else "UNKNOWN", ""),
            }
        )
    return {
        "standard": {
            "role": (ws.target_role or "").strip() or "目标岗位",
            "level": seniority_label(ws.target_level, custom_label=custom_lvl),
            "version": f"jd-{jd_count}" if jd_count > 0 else "ws-v1.0",
            "jd_sample_count": jd_count,
            "is_seed": jd_count == 0,
            "note": f"基于 {jd_count} 份 JD 校准 · 本工作区独立标准" if jd_count > 0 else "岗位能力假设 · 随真实证据校准",
        },
        "rows": rows,
    }


class WorkspaceSkillsUpdateIn(BaseModel):
    domains: list[str] = Field(min_length=1, max_length=8)


@router.put("/benchmark/skills")
async def update_workspace_skills_endpoint(
    body: WorkspaceSkillsUpdateIn,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    ws_skills = await sync_workspace_skills_from_profile(session, ws, focus_domains=body.domains)
    ob = dict((ws.preferences or {}).get("onboarding") or {}) if isinstance(ws.preferences, dict) else {}
    ob["focus_domains"] = [r.name for r in ws_skills]
    prefs = dict(ws.preferences or {}) if isinstance(ws.preferences, dict) else {}
    prefs["onboarding"] = ob
    ws.preferences = prefs
    session.add(ws)
    await session.commit()
    return await benchmark(ws=ws, session=session)


# ---------------- JD 导入与对标版本 ----------------

class JdIn(BaseModel):
    text: str = Field(min_length=30, max_length=20000)
    title: str | None = None
    company: str | None = None
    role: str | None = None
    level: str | None = None
    apply: bool = True  # 是否生成并启用对标版本


@router.post("/benchmark/jd")
async def import_jd(
    body: JdIn,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    text = body.text.strip()
    if len(text) < 30:
        raise HTTPException(status_code=422, detail=localized_message("errors.the_job_description_must_contain_at_least_30_characters"))

    trace = await start_trace(session, ws.id, "benchmark_jd", "导入 JD 并生成对标版本", trigger="manual")
    try:
        tenant = uses_tenant_standard(ws)
        base = await tenant_standard(session, ws) if tenant else None
        ws_skills = [] if tenant else await ensure_workspace_skills(session, ws)
        skills_for_parse = (
            [{"key": target.skill.key, "name": target.skill.name} for target in base.targets]
            if base
            else [{"key": s.key, "name": s.name} for s in ws_skills]
        )
        parsed = parse_jd(text, skills_for_parse)

        jd = JdSource(
            workspace_id=ws.id,
            title=body.title or (body.company or "未命名 JD"),
            company=body.company,
            role=base.role if tenant else (body.role or ws.target_role),
            level=base.level if tenant else (body.level or ws.target_level),
            source_type="paste",
            raw_text=text,
            parsed=parsed,
            status="PARSED",
        )
        session.add(jd)
        await session.flush()
        add_span(session, trace, "解析 JD", duration_ms=0, detail={"skill_hits": parsed["skill_hits"], "requirements": len(parsed["requirements"])})

        applied = {"changes": [], "version": None}
        if body.apply:
            if not tenant and ws_skills:
                base_targets = [
                    {
                        "skill_id": s.skill_id,
                        "skill_key": s.key,
                        "skill_name": s.name,
                        "weight_pct": s.weight_pct,
                        "target_level": s.target_level,
                    }
                    for s in ws_skills
                ]
                new_targets, changes = build_targets(base_targets, parsed)
                by_sk_id = {t["skill_id"]: t for t in new_targets}
                for s in ws_skills:
                    if s.skill_id in by_sk_id:
                        s.weight_pct = by_sk_id[s.skill_id]["weight_pct"]
                        s.target_level = by_sk_id[s.skill_id]["target_level"]
                if body.role and body.role.strip():
                    ws.target_role = body.role.strip()[:160]
                if body.level and body.level.strip():
                    ws.target_level = body.level.strip()[:32]
                await session.flush()
                applied = {"changes": changes, "version": f"jd-{jd.id}"}
                jd.status = "APPLIED"
            else:
                base = base or (
                    await session.execute(
                        select(JobStandard).order_by(JobStandard.is_seed.asc(), JobStandard.id.desc()).limit(1)
                    )
                ).scalar_one_or_none()
                if base is None:
                    raise HTTPException(status_code=409, detail=localized_message("errors.no_baseline_standard_is_available_the_initial_standard_is"))
                base_targets = [
                    {
                        "skill_id": t.skill_id,
                        "skill_key": t.skill.key,
                        "skill_name": t.skill.name,
                        "weight_pct": t.weight_pct,
                        "target_level": t.target_level,
                    }
                    for t in base.targets
                ]
                new_targets, changes = build_targets(base_targets, parsed)
                version = f"jd-{jd.id}"
                exists = (
                    await session.execute(
                        select(JobStandard).where(JobStandard.role == base.role, JobStandard.level == base.level, JobStandard.version == version)
                    )
                ).scalar_one_or_none()
                if exists is None:
                    std = JobStandard(
                        role=base.role if tenant else (body.role or base.role),
                        level=base.level if tenant else (body.level or base.level),
                        version=version,
                        jd_sample_count=base.jd_sample_count + 1,
                        is_seed=False,
                    )
                    session.add(std)
                    await session.flush()
                    from app.models import JobStandardTarget

                    for t in new_targets:
                        session.add(JobStandardTarget(standard_id=std.id, skill_id=t["skill_id"], weight_pct=t["weight_pct"], target_level=t["target_level"]))
                    await session.flush()
                    applied = {"changes": changes, "version": version, "standard_id": std.id}
                else:
                    applied = {"changes": changes, "version": version, "standard_id": exists.id, "note": "该 JD 已生成过对标版本"}

                jd.status = "APPLIED"

        await session.commit()
        add_span(session, trace, "生成对标版本", duration_ms=0, detail=applied)
        await finish_trace(session, trace, "SUCCESS")
        await emit_event(session, ws.id, "benchmark_updated", {"jd_id": jd.id, "version": applied.get("version"), "changes": applied.get("changes", [])}, ref_type="jd", ref_id=jd.id)
        await session.commit()
        return {
            "id": jd.id,
            "title": jd.title,
            "status": jd.status,
            "parsed": parsed,
            "applied": applied,
        }
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        await session.rollback()
        await finish_trace(session, trace, "FAILED", fail_reason=str(e)[:300])
        await session.commit()
        raise HTTPException(status_code=500, detail=f"JD 解析失败: {e}") from e


@router.get("/benchmark/jds")
async def list_jds(
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    rows = (
        (await session.execute(
            select(JdSource).where(JdSource.workspace_id == ws.id).order_by(JdSource.id.desc()).limit(20)
        )).scalars().all()
    )
    return {
        "items": [
            {
                "id": j.id,
                "title": j.title,
                "company": j.company,
                "role": j.role,
                "level": j.level,
                "status": j.status,
                "created_at": j.created_at.isoformat() if j.created_at else None,
                "skill_hits": (j.parsed or {}).get("skill_hits", []),
            }
            for j in rows
        ]
    }
