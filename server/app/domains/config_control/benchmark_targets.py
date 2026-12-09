"""Competency benchmark inspection & custom target/weight/rubric-focus updates (preserves SkillState evidence integrity)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.bank.taxonomy import ensure_workspace_skills
from app.models import JdSource, SkillState, Workspace
from app.models.workspace_skill import WorkspaceSkill


async def inspect_benchmark_state(session: AsyncSession, ws: Workspace) -> dict[str, Any]:
    skills = await ensure_workspace_skills(session, ws)
    states = (
        await session.scalars(select(SkillState).where(SkillState.workspace_id == ws.id))
    ).all()
    state_by_skill = {st.skill_id: st for st in states}
    latest_jd = (
        await session.scalars(
            select(JdSource).where(JdSource.workspace_id == ws.id).order_by(JdSource.id.desc()).limit(1)
        )
    ).first()
    onb = (ws.preferences or {}).get("onboarding") if isinstance(ws.preferences, dict) else {}
    return {
        "industry_key": getattr(ws, "industry_key", "tech_ai") or "tech_ai",
        "target_role": ws.target_role,
        "target_level": ws.target_level,
        "custom_level_label": (onb or {}).get("custom_level_label") if isinstance(onb, dict) else None,
        "latest_jd": (
            {
                "id": latest_jd.id,
                "title": latest_jd.title,
                "company": latest_jd.company,
                "role": latest_jd.role,
                "level": latest_jd.level,
                "summary": (latest_jd.raw_text or "")[:240],
            }
            if latest_jd is not None
            else None
        ),
        "skills": [
            {
                "key": sk.key,
                "name": sk.name,
                "weight_pct": int(sk.weight_pct or 0),
                "target_level": float(sk.target_level or 3.8),
                "focus_notes": (sk.description or "").strip(),
                "measured_level": (
                    float(state_by_skill[sk.skill_id].estimated_level)
                    if sk.skill_id in state_by_skill and state_by_skill[sk.skill_id].estimated_level is not None
                    else None
                ),
                "measured_status": (
                    state_by_skill[sk.skill_id].status if sk.skill_id in state_by_skill else SkillState.STATUS_UNKNOWN
                ),
                "evidence_coverage": (
                    int(state_by_skill[sk.skill_id].evidence_coverage or 0) if sk.skill_id in state_by_skill else 0
                ),
            }
            for sk in skills
        ],
        "evidence_integrity_note": "个人已评测掌握度（measured_level）由独立作答证据严格计算，不可通过自然语言手动改分。",
    }


def _normalize_weights_to_100(rows: list[WorkspaceSkill]) -> None:
    if not rows:
        return
    floor = 1 if len(rows) <= 100 else 0
    raw = [max(1, int(r.weight_pct or 1)) for r in rows]
    total = sum(raw)
    if total == 100:
        return
    scaled = [max(floor, round(w * 100 / total)) for w in raw]
    diff = 100 - sum(scaled)
    while diff != 0:
        if diff > 0:
            idx = max(range(len(scaled)), key=lambda i: (raw[i], -i))
            scaled[idx] += diff
            diff = 0
        else:
            candidates = [i for i, val in enumerate(scaled) if val > floor]
            if not candidates:
                break
            idx = max(candidates, key=lambda i: scaled[i])
            step = min(scaled[idx] - floor, -diff)
            scaled[idx] -= step
            diff += step
    for row, val in zip(rows, scaled):
        row.weight_pct = int(val)


async def update_skill_targets_and_focus(
    session: AsyncSession,
    ws: Workspace,
    updates: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Update target_level (1.0-5.0), weight_pct, and focus_notes (description) on WorkspaceSkill rows.

    Strictly read-only with respect to SkillState / measured mastery.
    Returns (before_snapshot, after_snapshot).
    """
    skills = await ensure_workspace_skills(session, ws)
    if not skills:
        raise ValueError("当前工作区暂无能力域配置。")
    before = [
        {
            "key": sk.key,
            "name": sk.name,
            "weight_pct": int(sk.weight_pct or 0),
            "target_level": float(sk.target_level or 3.8),
            "focus_notes": (sk.description or "").strip(),
        }
        for sk in skills
    ]
    by_key = {sk.key.lower(): sk for sk in skills}
    by_name = {sk.name.strip().lower(): sk for sk in skills}

    matched_count = 0
    weights_touched = False
    for upd in updates:
        if not isinstance(upd, dict):
            continue
        ident = str(upd.get("skill") or upd.get("key") or upd.get("name") or "").strip().lower()
        if not ident:
            continue
        target = by_key.get(ident) or by_name.get(ident)
        if target is None:
            target = next((sk for sk in skills if ident in sk.name.lower() or ident in sk.key.lower()), None)
        if target is None:
            raise ValueError(f"未找到能力域「{upd.get('skill') or upd.get('name') or upd.get('key')}」。")
        matched_count += 1
        if upd.get("target_level") is not None:
            lvl = float(upd["target_level"])
            if lvl < 1.0 or lvl > 5.0:
                raise ValueError("target_level 必须在 1.0 到 5.0 之间。")
            target.target_level = round(lvl, 2)
        if upd.get("weight_pct") is not None:
            wp = int(upd["weight_pct"])
            if wp < 1 or wp > 90:
                raise ValueError("单个能力域权重 weight_pct 必须在 1 到 90 之间。")
            target.weight_pct = wp
            weights_touched = True
        if upd.get("focus_notes") is not None:
            target.description = str(upd["focus_notes"]).strip()[:1000] or None

    if matched_count == 0:
        raise ValueError("至少需要指定一个有效的能力域更新项。")
    if weights_touched:
        _normalize_weights_to_100(skills)

    await session.flush()
    after = [
        {
            "key": sk.key,
            "name": sk.name,
            "weight_pct": int(sk.weight_pct or 0),
            "target_level": float(sk.target_level or 3.8),
            "focus_notes": (sk.description or "").strip(),
        }
        for sk in skills
    ]
    return before, after
