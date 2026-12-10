"""Evidence-anchored 1/3/10-minute project narratives and 30-Q follow-up bank generator."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MemoryItem, Project, ProjectCard, ProjectFinding

CORE_DIMENSIONS: tuple[str, ...] = (
    "architecture",
    "scale_metrics",
    "ownership",
    "tradeoffs",
    "failures_incident",
    "limitations",
)

_DIMENSION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "architecture": ("架构", "模块", "outbox", "rag", "hnsw", "gateway", "retriever", "design", "architecture"),
    "scale_metrics": ("qps", "p99", "p95", "延迟", "吞吐", "召回", "准确率", "成本", "并发", "ms", "%", "量级"),
    "ownership": ("独立", "主导", "亲手", "负责", "我设计", "我实现", "ownership", "author"),
    "tradeoffs": ("权衡", "取舍", "牺牲", "代价", "相比", "tradeoff", "vs", "为什么选"),
    "failures_incident": ("故障", "事故", "复盘", "oom", "降级", "熔断", "回滚", "失败", "incident"),
    "limitations": ("短板", "局限", "缺陷", "风险", "不支持", "未覆盖", "limitation", "weak"),
}


async def collect_project_evidence_bundle(
    session: AsyncSession,
    workspace_id: int,
    project_id: int,
) -> dict[str, Any]:
    """Gather strictly grounded Project, ProjectCard, MemoryItem, and ProjectFinding records."""
    project = await session.scalar(
        select(Project).where(Project.id == project_id, Project.workspace_id == workspace_id)
    )
    if project is None:
        raise ValueError(f"Project {project_id} not found in workspace {workspace_id}")

    card = await session.scalar(
        select(ProjectCard)
        .where(ProjectCard.workspace_id == workspace_id, ProjectCard.project_id == project_id)
        .order_by(ProjectCard.updated_at.desc(), ProjectCard.id.desc())
        .limit(1)
    )
    findings = list(
        (
            await session.scalars(
                select(ProjectFinding)
                .where(ProjectFinding.workspace_id == workspace_id, ProjectFinding.project_id == project_id)
                .order_by(ProjectFinding.id.desc())
                .limit(30)
            )
        ).all()
    )
    memories = list(
        (
            await session.scalars(
                select(MemoryItem)
                .where(
                    MemoryItem.workspace_id == workspace_id,
                    MemoryItem.status == MemoryItem.STATUS_ACTIVE,
                )
                .order_by(MemoryItem.updated_at.desc(), MemoryItem.id.desc())
                .limit(60)
            )
        ).all()
    )
    proj_mems = [m for m in memories if (m.meta or {}).get("project_id") in (project_id, None)]

    by_dim: dict[str, list[dict[str, str]]] = {d: [] for d in CORE_DIMENSIONS}
    evidence_refs: list[str] = []

    if card is not None:
        cjson = card.card_json if isinstance(card.card_json, dict) else {}
        if card.summary:
            ref = f"ProjectCard:{card.card_id}#summary"
            evidence_refs.append(ref)
            by_dim["architecture"].append({"text": str(card.summary), "ref": ref, "provenance": "repository_observation"})
        for mod in cjson.get("modules") or ():
            ref = f"ProjectCard:{card.card_id}#module:{mod.get('key', '')}"
            evidence_refs.append(ref)
            by_dim["architecture"].append(
                {
                    "text": f"模块 {mod.get('name', '')}: {mod.get('purpose', '')}",
                    "ref": ref,
                    "provenance": "repository_observation",
                }
            )
        for dec in cjson.get("decisions") or ():
            ref = f"ProjectCard:{card.card_id}#decision"
            evidence_refs.append(ref)
            title = str(dec.get("title") or "").strip()
            rat = str(dec.get("rationale") or "").strip()
            tr = str(dec.get("tradeoff") or "").strip()
            if title or rat:
                by_dim["architecture"].append({"text": f"{title}: {rat}", "ref": ref, "provenance": str(dec.get("provenance") or "repository_observation")})
            if tr:
                by_dim["tradeoffs"].append({"text": f"{title} 代价/取舍: {tr}", "ref": ref, "provenance": str(dec.get("provenance") or "repository_observation")})
        for wp in cjson.get("weak_points") or ():
            ref = f"ProjectCard:{card.card_id}#weak"
            evidence_refs.append(ref)
            if wp.get("claim"):
                by_dim["limitations"].append({"text": str(wp["claim"]), "ref": ref, "provenance": str(wp.get("provenance") or "repository_observation")})
        for r in card.risks_json or ():
            ref = f"ProjectCard:{card.card_id}#risk"
            evidence_refs.append(ref)
            if isinstance(r, dict) and r.get("summary"):
                by_dim["failures_incident"].append({"text": str(r["summary"]), "ref": ref, "provenance": str(r.get("provenance") or "repository_observation")})
        auth = card.authorship_json if isinstance(card.authorship_json, dict) else {}
        if auth.get("available") and auth.get("commit_share") is not None:
            ref = f"ProjectCard:{card.card_id}#authorship"
            evidence_refs.append(ref)
            pct = round(float(auth["commit_share"]) * 100)
            paths = ", ".join((auth.get("primary_paths") or [])[:2])
            by_dim["ownership"].append(
                {"text": f"Git 贡献度约 {pct}%，主力代码路径 {paths}", "ref": ref, "provenance": "repository_observation"}
            )

    for f in findings:
        ref = f"ProjectFinding:{f.file_path or f.id}({f.evidence_ref or 'code'})"
        evidence_refs.append(ref)
        txt = f"{f.title}: {f.detail or ''}".strip(": ")
        dim = f.domain if f.domain in by_dim else "architecture"
        by_dim[dim].append({"text": txt, "ref": ref, "provenance": "repository_observation"})

    for m in proj_mems:
        meta = m.meta if isinstance(m.meta, dict) else {}
        dim_hint = str(meta.get("dimension") or "").strip()
        prov = str(meta.get("provenance") or m.source or "user_statement")
        ref = f"Memory:{m.id}[{prov}]"
        txt = str(m.content or "").strip()
        if not txt:
            continue
        evidence_refs.append(ref)
        matched = False
        if dim_hint in by_dim:
            by_dim[dim_hint].append({"text": txt, "ref": ref, "provenance": prov})
            matched = True
        else:
            low = txt.lower()
            for dim, kws in _DIMENSION_KEYWORDS.items():
                if any(kw in low for kw in kws):
                    by_dim[dim].append({"text": txt, "ref": ref, "provenance": prov})
                    matched = True
        if not matched and meta.get("project_id") == project_id:
            by_dim["architecture"].append({"text": txt, "ref": ref, "provenance": prov})

    return {
        "project": project,
        "card": card,
        "findings": findings,
        "by_dim": by_dim,
        "evidence_refs": list(dict.fromkeys(evidence_refs)),
    }


def _first_texts(items: list[dict[str, str]], limit: int = 2) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        t = it["text"].strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
        if len(out) >= limit:
            break
    return out


async def generate_project_narratives(
    session: AsyncSession,
    workspace_id: int,
    project_id: int,
) -> dict[str, Any]:
    """Generate 1 / 3 / 10-minute narratives strictly anchored in verified project evidence."""
    bundle = await collect_project_evidence_bundle(session, workspace_id, project_id)
    proj: Project = bundle["project"]
    by_dim: dict[str, list[dict[str, str]]] = bundle["by_dim"]
    gaps = [dim for dim in CORE_DIMENSIONS if not by_dim[dim]]

    arch = _first_texts(by_dim["architecture"], 3)
    scale = _first_texts(by_dim["scale_metrics"], 2)
    own = _first_texts(by_dim["ownership"], 2)
    trade = _first_texts(by_dim["tradeoffs"], 2)
    fail = _first_texts(by_dim["failures_incident"], 2)
    limit_txt = _first_texts(by_dim["limitations"], 2)

    refs_by_dim = {
        dim: list(dict.fromkeys(it["ref"] for it in by_dim[dim]))[:5]
        for dim in CORE_DIMENSIONS
    }
    all_refs = bundle["evidence_refs"][:12]

    gap_note = f"（待用户补充真实口径：{', '.join(gaps)}）" if gaps else ""

    one_bullets = [
        f"核心定位与架构：{'；'.join(arch[:2]) or '待补充核心架构说明'}",
        f"个人主导与量化结果：{'；'.join((own[:1] + scale[:1])) or '待补充个人归因与实测数据'}",
    ]
    one_script = f"我主导研发了 {proj.name}。" + " ".join(one_bullets) + (f" {gap_note}" if gap_note else "")

    three_bullets = [
        f"架构与核心决策：{'；'.join(arch) or '待补充'}",
        f"选型权衡与代价：{'；'.join(trade) or '待补充选型权衡'}",
        f"个人贡献与量化表现：{'；'.join((own + scale)) or '待补充'}",
        f"已知短板与边界：{'；'.join(limit_txt) or '待补充'}",
    ]
    three_script = f"围绕 {proj.name}，我从三层拆解：\n" + "\n".join(f"- {b}" for b in three_bullets)

    ten_bullets = [
        f"1. 系统定位与模块链路：{'；'.join(arch) or '待补充'}",
        f"2. 个人独立设计与拍板：{'；'.join(own) or '待补充'}",
        f"3. 关键技术选型与代价权衡：{'；'.join(trade) or '待补充'}",
        f"4. 压测口径与生产指标：{'；'.join(scale) or '待补充真实数据'}",
        f"5. 线上故障复盘与降级防线：{'；'.join(fail) or '待补充'}",
        f"6. 当前系统已知局限与演进方向：{'；'.join(limit_txt) or '待补充'}",
    ]
    ten_script = f"《{proj.name} 10 分钟深挖逐字稿提纲》\n" + "\n".join(ten_bullets)

    return {
        "project_id": proj.id,
        "project_name": proj.name,
        "one_min": {
            "duration_minutes": 1,
            "script": one_script.strip(),
            "bullet_outline": one_bullets,
            "evidence_refs": all_refs[:4],
        },
        "three_min": {
            "duration_minutes": 3,
            "script": three_script.strip(),
            "bullet_outline": three_bullets,
            "evidence_refs": all_refs[:8],
        },
        "ten_min": {
            "duration_minutes": 10,
            "script": ten_script.strip(),
            "bullet_outline": ten_bullets,
            "evidence_refs": all_refs,
            "dimension_refs": refs_by_dim,
        },
        "gaps": gaps,
    }


_FOLLOWUP_TEMPLATES: tuple[tuple[str, str], ...] = (
    ("architecture", "请画出并解释 {name} 的核心请求与异步执行主链路。"),
    ("architecture", "为什么 {name} 需要这套分层拆分？模块间契约如何定义？"),
    ("architecture", "如果核心依赖模块挂掉，你的调用链路在哪里熔断？"),
    ("architecture", "{name} 里最复杂的状态流转是如何防止乱序与重复的？"),
    ("architecture", "你的核心数据结构 / 索引 schema 是怎么设计的？"),
    ("ownership", "在这个项目里，哪几个关键模块是你从零独立拍板并编写的？"),
    ("ownership", "和上下游协作者的分工边界在哪里？出现争议你如何拍板？"),
    ("ownership", "如果只看你的提交记录，哪部分代码体现了最高的工程复杂度？"),
    ("ownership", "为什么这个方案最终由你拍板而不是沿用团队旧方案？"),
    ("ownership", "你在代码 Review 时拦下过什么隐藏线上隐患？"),
    ("tradeoffs", "为什么采用当前技术选型而不选业内常见替代方案？代价是什么？"),
    ("tradeoffs", "这套设计在延迟、吞吐和强一致性之间做出了什么显式取舍？"),
    ("tradeoffs", "如果业务规模缩小 10 倍，你这套架构是不是过度设计？"),
    ("tradeoffs", "异步化 / 队列解耦带来的最终一致性窗口怎么对用户兜底？"),
    ("tradeoffs", "为什么愿意承担额外的运维/存储复杂度换取当前收益？"),
    ("scale_metrics", "线上真实峰值 QPS、P95/P99 延迟和错误率口径分别是多少？"),
    ("scale_metrics", "优化前的基线数据是多少？改完后提升了多少（样本量多大）？"),
    ("scale_metrics", "并发放大 10 倍时，首个被打爆的瓶颈资源是什么？"),
    ("scale_metrics", "你的资源开销（内存/CPU/Token 成本）如何量化估算？"),
    ("scale_metrics", "如何证明你的压测流量分布贴近线上真实长尾分布？"),
    ("failures_incident", "线上出现过的最严重故障是什么？当时几分钟发现、如何止血？"),
    ("failures_incident", "当主链路（数据库/模型推理/缓存）超时或 OOM 时怎么降级？"),
    ("failures_incident", "worker 崩溃或网络分区后，未确认的任务如何避免丢失或重复执行？"),
    ("failures_incident", "有没有一次看似修好了、后来又复发的问题？根因是什么？"),
    ("failures_incident", "你的幂等键或租约机制在时钟偏移场景下会失效吗？"),
    ("limitations", "诚实讲，{name} 目前已知最大的架构短板或技术债是什么？"),
    ("limitations", "哪些极端边界场景在当前版本里还没有覆盖到？"),
    ("limitations", "如果给你两周时间重构，最先改掉的脆弱点是哪里？"),
    ("limitations", "当前方案在多区域或超大规模扩张时会遇到什么天花板？"),
    ("limitations", "如果面试官直接挑你这个弱点持续追问，你准备怎么收口？"),
)


async def generate_followup_bank_30(
    session: AsyncSession,
    workspace_id: int,
    project_id: int,
) -> dict[str, Any]:
    """Build 30 high-frequency project follow-ups grounded in real ProjectCard + user_statement evidence."""
    bundle = await collect_project_evidence_bundle(session, workspace_id, project_id)
    proj: Project = bundle["project"]
    by_dim: dict[str, list[dict[str, str]]] = bundle["by_dim"]

    questions: list[dict[str, Any]] = []
    answerable_count = 0
    gaps: list[dict[str, str]] = []

    for idx, (dim, tmpl) in enumerate(_FOLLOWUP_TEMPLATES[:30], start=1):
        ev_list = by_dim.get(dim) or []
        anchors = [item["ref"] for item in ev_list[:3]]
        expected_points = [item["text"][:140] for item in ev_list[:2]]
        is_answerable = len(anchors) >= 1 and len(expected_points) >= 1
        if is_answerable:
            answerable_count += 1
        else:
            gaps.append({"dimension": dim, "question": tmpl.format(name=proj.name)})
        questions.append(
            {
                "index": idx,
                "dimension": dim,
                "question": tmpl.format(name=proj.name),
                "answerable": is_answerable,
                "evidence_anchors": anchors,
                "expected_points": expected_points,
                "answer_outline": "；".join(expected_points) if expected_points else "待通过反向访谈补充真实项目事实",
            }
        )

    rate = round(answerable_count / len(questions), 4) if questions else 0.0
    return {
        "project_id": proj.id,
        "project_name": proj.name,
        "question_count": len(questions),
        "answerable_count": answerable_count,
        "answerability_rate": rate,
        "target_rate": 0.90,
        "passed": rate >= 0.90,
        "questions": questions,
        "gaps": gaps[:6],
    }


__all__ = [
    "CORE_DIMENSIONS",
    "collect_project_evidence_bundle",
    "generate_followup_bank_30",
    "generate_project_narratives",
]
