"""Strictly grounded 6-dimension project evidence bundle collector (`ProjectCard`, `ProjectFinding`, `MemoryItem`)."""
from __future__ import annotations

from collections.abc import Mapping
import json
from typing import Any, Literal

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

DimensionLiteral = Literal[
    "architecture",
    "scale_metrics",
    "ownership",
    "tradeoffs",
    "failures_incident",
    "limitations",
]

_DIMENSION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "architecture": ("架构", "模块", "outbox", "rag", "hnsw", "gateway", "retriever", "design", "architecture", "wss", "ledger", "tcc"),
    "scale_metrics": ("qps", "p99", "p95", "延迟", "吞吐", "召回", "准确率", "成本", "并发", "ms", "%", "量级", "tps"),
    "ownership": ("独立", "主导", "亲手", "负责", "我设计", "我实现", "ownership", "author", "贡献"),
    "tradeoffs": ("权衡", "取舍", "牺牲", "代价", "相比", "tradeoff", "vs", "为什么选"),
    "failures_incident": ("故障", "事故", "复盘", "oom", "降级", "熔断", "回滚", "失败", "incident", "超时"),
    "limitations": ("短板", "局限", "缺陷", "风险", "不支持", "未覆盖", "limitation", "weak", "瓶颈"),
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
                .where(MemoryItem.workspace_id == workspace_id, MemoryItem.status == MemoryItem.STATUS_ACTIVE)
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
        for idx, mod in enumerate(cjson.get("modules") or ()):
            if not isinstance(mod, Mapping):
                continue
            mkey = str(mod.get("key") or idx)
            ref = f"ProjectCard:{card.card_id}#module:{mkey}"
            evidence_refs.append(ref)
            by_dim["architecture"].append(
                {"text": f"模块 {mod.get('name', mkey)}: {mod.get('purpose', '')}", "ref": ref, "provenance": "repository_observation"}
            )
        for idx, dec in enumerate(cjson.get("decisions") or ()):
            if not isinstance(dec, Mapping):
                continue
            ref = f"ProjectCard:{card.card_id}#decision" if idx == 0 else f"ProjectCard:{card.card_id}#decision:{idx + 1}"
            evidence_refs.append(ref)
            title, rat, tr = str(dec.get("title") or "").strip(), str(dec.get("rationale") or "").strip(), str(dec.get("tradeoff") or "").strip()
            prov = str(dec.get("provenance") or "repository_observation")
            if title or rat:
                by_dim["architecture"].append({"text": f"{title}: {rat}".strip(": "), "ref": ref, "provenance": prov})
            if tr:
                by_dim["tradeoffs"].append({"text": f"{title} 代价/取舍: {tr}".strip(), "ref": ref, "provenance": prov})
        for idx, hl in enumerate(cjson.get("highlights") or ()):
            if txt := str(hl or "").strip():
                ref = f"ProjectCard:{card.card_id}#highlight:{idx + 1}"
                evidence_refs.append(ref)
                tdim = "scale_metrics" if any(k in txt.lower() for k in _DIMENSION_KEYWORDS["scale_metrics"]) else "architecture"
                by_dim[tdim].append({"text": txt, "ref": ref, "provenance": "repository_observation"})
        for idx, tr_item in enumerate(cjson.get("tradeoffs") or ()):
            if txt := str(tr_item or "").strip():
                ref = f"ProjectCard:{card.card_id}#tradeoff:{idx + 1}"
                evidence_refs.append(ref)
                by_dim["tradeoffs"].append({"text": txt, "ref": ref, "provenance": "repository_observation"})
        for idx, wp in enumerate(cjson.get("weak_points") or ()):
            if isinstance(wp, Mapping) and wp.get("claim"):
                ref = f"ProjectCard:{card.card_id}#weak" if idx == 0 else f"ProjectCard:{card.card_id}#weak:{idx + 1}"
                evidence_refs.append(ref)
                by_dim["limitations"].append({"text": str(wp["claim"]), "ref": ref, "provenance": str(wp.get("provenance") or "repository_observation")})
        for idx, r in enumerate(card.risks_json or ()):
            if isinstance(r, Mapping) and r.get("summary"):
                ref = f"ProjectCard:{card.card_id}#risk" if idx == 0 else f"ProjectCard:{card.card_id}#risk:{idx + 1}"
                evidence_refs.append(ref)
                by_dim["failures_incident"].append({"text": str(r["summary"]), "ref": ref, "provenance": str(r.get("provenance") or "repository_observation")})
        auth = card.authorship_json if isinstance(card.authorship_json, dict) else {}
        if auth.get("available") and auth.get("commit_share") is not None:
            ref = f"ProjectCard:{card.card_id}#authorship"
            evidence_refs.append(ref)
            pct = round(float(auth["commit_share"]) * 100)
            paths = ", ".join((auth.get("primary_paths") or [])[:2])
            by_dim["ownership"].append({"text": f"Git 贡献度约 {pct}%，主力代码路径 {paths}".strip(), "ref": ref, "provenance": "repository_observation"})
        elif auth.get("author_pct") is not None:
            ref = f"ProjectCard:{card.card_id}#authorship"
            evidence_refs.append(ref)
            by_dim["ownership"].append({"text": f"主力代码贡献占比约 {auth['author_pct']}%", "ref": ref, "provenance": "repository_observation"})

    for f in findings:
        ref = f"ProjectFinding:{f.file_path or f.id}({f.evidence_ref or 'code'})"
        evidence_refs.append(ref)
        txt = f"{f.title}: {f.detail or ''}".strip(": ")
        by_dim[f.domain if f.domain in by_dim else "architecture"].append({"text": txt, "ref": ref, "provenance": "repository_observation"})

    for m in proj_mems:
        meta = m.meta if isinstance(m.meta, dict) else {}
        dim_hint, prov = str(meta.get("dimension") or "").strip(), str(meta.get("provenance") or m.source or "user_statement")
        ref, txt = f"Memory:{m.id}[{prov}]", str(m.content or "").strip()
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


def serialize_bundle_for_prompt(bundle: dict[str, Any], gaps: list[str]) -> str:
    proj: Project = bundle["project"]
    by_dim: dict[str, list[dict[str, str]]] = bundle["by_dim"]
    payload = {
        "project_name": proj.name,
        "allowed_evidence_refs": bundle["evidence_refs"][:36],
        "missing_dimensions": gaps,
        "evidence_by_dimension": {
            dim: [
                {"ref": it["ref"], "provenance": it["provenance"], "fact": it["text"][:260]}
                for it in (by_dim.get(dim) or [])[:8]
            ]
            for dim in CORE_DIMENSIONS
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


__all__ = [
    "CORE_DIMENSIONS",
    "DimensionLiteral",
    "collect_project_evidence_bundle",
    "serialize_bundle_for_prompt",
]
