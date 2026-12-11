"""Evidence-anchored 1/3/10-minute project narratives and 30-Q follow-up bank generator."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm.adapter.types import prompt_messages
from app.ai.llm.workspace_resolver import (
    build_generation_provenance,
    extract_usage_total_tokens,
    resolve_workspace_llm_adapter,
)
from app.domains.project.evidence_bundle import (
    CORE_DIMENSIONS,
    DimensionLiteral,
    collect_project_evidence_bundle,
    serialize_bundle_for_prompt,
)
from app.models import Project


class _NarrativeTierDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    script: str = Field(min_length=12, max_length=8000)
    bullet_outline: list[str] = Field(min_length=1, max_length=16)
    evidence_refs: list[str] = Field(default_factory=list, max_length=24)


class _ProjectNarrativesEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    one_min: _NarrativeTierDraft
    three_min: _NarrativeTierDraft
    ten_min: _NarrativeTierDraft


class _FollowupQuestionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dimension: DimensionLiteral
    question: str = Field(min_length=4, max_length=1000)
    evidence_anchors: list[str] = Field(default_factory=list, max_length=16)
    expected_points: list[str] = Field(default_factory=list, max_length=16)
    answer_outline: str = Field(default="", max_length=2000)


class _FollowupBank30Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questions: list[_FollowupQuestionDraft] = Field(min_length=15, max_length=45)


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


def _ground_refs(raw_refs: list[str], valid_set: set[str], fallback_pool: list[str], *, cap: int) -> list[str]:
    cleaned = [r for r in dict.fromkeys(str(x).strip() for x in raw_refs) if r in valid_set]
    if not cleaned and fallback_pool:
        cleaned = [r for r in fallback_pool if r in valid_set]
    return cleaned[:cap]


def _build_degraded_narratives(
    proj: Project,
    by_dim: dict[str, list[dict[str, str]]],
    all_refs: list[str],
    refs_by_dim: dict[str, list[str]],
    gaps: list[str],
    provenance: dict[str, Any],
) -> dict[str, Any]:
    arch = _first_texts(by_dim["architecture"], 3)
    scale = _first_texts(by_dim["scale_metrics"], 2)
    own = _first_texts(by_dim["ownership"], 2)
    trade = _first_texts(by_dim["tradeoffs"], 2)
    fail = _first_texts(by_dim["failures_incident"], 2)
    limit_txt = _first_texts(by_dim["limitations"], 2)
    gap_note = f"（离线降级骨架，待补充维度：{', '.join(gaps)}）" if gaps else ""

    one_bullets = [
        f"核心定位与架构：{'；'.join(arch[:2]) or '待补充核心架构说明'}",
        f"个人主导与量化结果：{'；'.join((own[:1] + scale[:1])) or '待补充个人归因与实测数据'}",
    ]
    three_bullets = [
        f"架构与核心决策：{'；'.join(arch) or '待补充'}",
        f"选型权衡与代价：{'；'.join(trade) or '待补充选型权衡'}",
        f"个人贡献与量化表现：{'；'.join((own + scale)) or '待补充'}",
        f"已知短板与边界：{'；'.join(limit_txt) or '待补充'}",
    ]
    ten_bullets = [
        f"1. 系统定位与模块链路：{'；'.join(arch) or '待补充'}",
        f"2. 个人独立设计与拍板：{'；'.join(own) or '待补充'}",
        f"3. 关键技术选型与代价权衡：{'；'.join(trade) or '待补充'}",
        f"4. 压测口径与生产指标：{'；'.join(scale) or '待补充真实数据'}",
        f"5. 线上故障复盘与降级防线：{'；'.join(fail) or '待补充'}",
        f"6. 当前系统已知局限与演进方向：{'；'.join(limit_txt) or '待补充'}",
    ]
    return {
        "project_id": proj.id,
        "project_name": proj.name,
        "one_min": {"duration_minutes": 1, "script": (f"[{proj.name}] " + " ".join(one_bullets) + f" {gap_note}").strip(), "bullet_outline": one_bullets, "evidence_refs": all_refs[:4]},
        "three_min": {"duration_minutes": 3, "script": f"[{proj.name} 3分钟提纲]\n" + "\n".join(f"- {b}" for b in three_bullets), "bullet_outline": three_bullets, "evidence_refs": all_refs[:8]},
        "ten_min": {"duration_minutes": 10, "script": f"[{proj.name} 10分钟提纲]\n" + "\n".join(ten_bullets), "bullet_outline": ten_bullets, "evidence_refs": all_refs[:12], "dimension_refs": refs_by_dim},
        "gaps": gaps,
        **provenance,
    }


async def generate_project_narratives(
    session: AsyncSession,
    workspace_id: int,
    project_id: int,
    *,
    llm_adapter: Any = None,
    llm_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate 1 / 3 / 10-minute spoken narratives via structured LLM grounded in verified evidence."""
    bundle = await collect_project_evidence_bundle(session, workspace_id, project_id)
    proj: Project = bundle["project"]
    by_dim: dict[str, list[dict[str, str]]] = bundle["by_dim"]
    gaps = [dim for dim in CORE_DIMENSIONS if not by_dim[dim]]
    valid_refs = set(bundle["evidence_refs"])
    all_refs = bundle["evidence_refs"][:12]
    refs_by_dim = {dim: list(dict.fromkeys(it["ref"] for it in by_dim[dim]))[:5] for dim in CORE_DIMENSIONS}

    resolved_llm = await resolve_workspace_llm_adapter(
        session, workspace_id, llm_adapter=llm_adapter, llm_config=llm_config
    )
    if not resolved_llm.active or resolved_llm.adapter is None:
        prov = build_generation_provenance(
            active=False, degraded_reason=resolved_llm.degraded_reason or "NO_ACTIVE_LLM_CREDENTIALS"
        )
        return _build_degraded_narratives(proj, by_dim, all_refs, refs_by_dim, gaps, prov)

    sys_prompt = (
        "你是资深技术架构面试教练。请完全基于给定的项目实证（evidence_by_dimension），为候选人撰写自然流畅、"
        "可直接脱稿口述的第一人称中文面试讲稿：one_min（1分钟电梯陈述）、three_min（3分钟核心拆解）、ten_min（10分钟深度架构复盘）。\n"
        "铁律：\n"
        "1. 必须围绕该项目独有的模块名、协议机制、状态机/存储边界、技术取舍、故障与真实指标展开口语化叙事，严禁套用任何通用八股文模板或空话。\n"
        "2. 严禁编造证据中不存在的 QPS、延迟、百分比或个人归因；对于 missing_dimensions 中缺失的维度，在讲稿或提纲中诚实标注待实测补充。\n"
        "3. evidence_refs 只能精确引用 allowed_evidence_refs 列表中的原始字符串，严禁自造引用 ID。\n"
        "4. 只输出严格符合 Schema 的 JSON 对象。"
    )
    res = await resolved_llm.adapter.complete_structured(
        prompt_messages(sys_prompt, serialize_bundle_for_prompt(bundle, gaps)),
        _ProjectNarrativesEnvelope,
        repair_shots=1,
        max_tokens=6144,
        timeout=150.0,
        span_name="project:narratives",
        session=session,
    )
    if not res.ok or res.parsed is None:
        prov = build_generation_provenance(
            active=False, model_id=resolved_llm.model_id, degraded_reason="LLM_UPSTREAM_UNAVAILABLE"
        )
        return _build_degraded_narratives(proj, by_dim, all_refs, refs_by_dim, gaps, prov)

    parsed: _ProjectNarrativesEnvelope = res.parsed
    tokens = extract_usage_total_tokens(res.usage, fallback_if_ok=1)
    prov = build_generation_provenance(active=True, tokens_used=tokens, model_id=resolved_llm.model_id)
    return {
        "project_id": proj.id,
        "project_name": proj.name,
        "one_min": {
            "duration_minutes": 1,
            "script": parsed.one_min.script.strip(),
            "bullet_outline": [b.strip() for b in parsed.one_min.bullet_outline if b.strip()],
            "evidence_refs": _ground_refs(parsed.one_min.evidence_refs, valid_refs, all_refs[:4], cap=4),
        },
        "three_min": {
            "duration_minutes": 3,
            "script": parsed.three_min.script.strip(),
            "bullet_outline": [b.strip() for b in parsed.three_min.bullet_outline if b.strip()],
            "evidence_refs": _ground_refs(parsed.three_min.evidence_refs, valid_refs, all_refs[:8], cap=8),
        },
        "ten_min": {
            "duration_minutes": 10,
            "script": parsed.ten_min.script.strip(),
            "bullet_outline": [b.strip() for b in parsed.ten_min.bullet_outline if b.strip()],
            "evidence_refs": _ground_refs(parsed.ten_min.evidence_refs, valid_refs, all_refs[:12], cap=12),
            "dimension_refs": refs_by_dim,
        },
        "gaps": gaps,
        **prov,
    }


_DEGRADED_FOLLOWUP_FALLBACKS: tuple[tuple[DimensionLiteral, str], ...] = (
    ("architecture", "核心请求与执行链路各模块边界是如何划分的？"),
    ("architecture", "关键状态流转如何保证幂等与顺序一致性？"),
    ("architecture", "核心依赖异常时调用链在哪个边界执行熔断？"),
    ("architecture", "核心存储或索引数据结构是如何设计的？"),
    ("architecture", "跨模块通信协议为什么采用当前形态？"),
    ("ownership", "哪几个核心模块由你独立拍板并亲手编码落地？"),
    ("ownership", "与上下游协作者的责任切分边界在哪里？"),
    ("ownership", "提交记录中哪段实现最体现你的工程复杂度判断？"),
    ("ownership", "为何由你主导推进该方案而非沿用旧实现？"),
    ("ownership", "代码审查或联调中你拦截过哪类潜在生产风险？"),
    ("tradeoffs", "主技术选型放弃了哪套备选方案，显式代价是什么？"),
    ("tradeoffs", "延迟、吞吐与一致性之间做了怎样的取舍？"),
    ("tradeoffs", "规模缩小一个量级时当前设计是否存在过度工程？"),
    ("tradeoffs", "异步解耦或缓冲窗口如何向业务侧兜底？"),
    ("tradeoffs", "为何愿意承担当前方案带来的额外维护复杂度？"),
    ("scale_metrics", "线上峰值吞吐、P95/P99 延迟与错误率实测口径是多少？"),
    ("scale_metrics", "改造前基线与改造后收益对比及样本规模是多少？"),
    ("scale_metrics", "流量放大十倍时最先触顶的硬件或外部资源是什么？"),
    ("scale_metrics", "内存、CPU 或调用成本是如何按单请求量化的？"),
    ("scale_metrics", "压测负载如何覆盖长尾极端请求分布？"),
    ("failures_incident", "最典型的一次线上故障或资源吃紧是如何定位止血的？"),
    ("failures_incident", "下游超时或内存水位告警时的自动降级路径是什么？"),
    ("failures_incident", "进程崩溃或连接断开后未决任务如何恢复且不重入？"),
    ("failures_incident", "是否存在修补后二次暴露的根因问题，如何根治？"),
    ("failures_incident", "租约、锁或幂等键在时钟漂移与抖动下是否安全？"),
    ("limitations", "当前版本尚未解决的最大架构局限或技术债是什么？"),
    ("limitations", "哪类极端边界输入在现有实现中尚未覆盖？"),
    ("limitations", "若给你两周重构窗口，最优先拆除的脆弱点是哪里？"),
    ("limitations", "跨地域或多租户规模继续扩张时会撞上什么天花板？"),
    ("limitations", "面试官抓住该短板连续追问时你的诚实收口口径是什么？"),
)


def _finalize_followup_items(
    raw_items: list[dict[str, Any]],
    *,
    by_dim: dict[str, list[dict[str, str]]],
    valid_refs: set[str],
    proj_name: str,
) -> dict[str, Any]:
    questions: list[dict[str, Any]] = []
    answerable_count = 0
    gaps: list[dict[str, str]] = []

    for idx, item in enumerate(raw_items[:30], start=1):
        dim = str(item.get("dimension") or "architecture")
        if dim not in CORE_DIMENSIONS:
            dim = "architecture"
        dim_ev = by_dim.get(dim) or []
        dim_valid_refs = [it["ref"] for it in dim_ev if it["ref"] in valid_refs]
        if not dim_ev:
            anchors, expected_pts, is_answerable = [], [], False
        else:
            anchors = [r for r in dict.fromkeys(item.get("evidence_anchors") or ()) if r in valid_refs]
            if not anchors:
                anchors = list(dict.fromkeys(dim_valid_refs))[:3]
            raw_pts = [str(p).strip() for p in (item.get("expected_points") or ()) if str(p).strip()]
            expected_pts = raw_pts[:3] if raw_pts else [it["text"][:140] for it in dim_ev[:2]]
            is_answerable = len(anchors) >= 1 and len(expected_pts) >= 1

        q_text = str(item.get("question") or "").strip() or f"围绕 {proj_name} 在 {dim} 维度的关键机制与边界是什么？"
        if is_answerable:
            answerable_count += 1
            outline = str(item.get("answer_outline") or "").strip() or "；".join(expected_pts)
        else:
            gaps.append({"dimension": dim, "question": q_text})
            outline = "待通过反向访谈补充真实项目事实"

        questions.append(
            {
                "index": idx,
                "dimension": dim,
                "question": q_text,
                "answerable": is_answerable,
                "evidence_anchors": anchors[:3],
                "expected_points": expected_pts,
                "answer_outline": outline,
            }
        )

    rate = round(answerable_count / len(questions), 4) if questions else 0.0
    return {
        "question_count": len(questions),
        "answerable_count": answerable_count,
        "answerability_rate": rate,
        "target_rate": 0.90,
        "passed": rate >= 0.90,
        "questions": questions,
        "gaps": gaps[:6],
    }


def _build_degraded_bank_30(
    proj: Project,
    by_dim: dict[str, list[dict[str, str]]],
    valid_refs: set[str],
    provenance: dict[str, Any],
) -> dict[str, Any]:
    raw_items = [
        {"dimension": dim, "question": f"[{proj.name}] {q_body}", "evidence_anchors": [], "expected_points": []}
        for dim, q_body in _DEGRADED_FOLLOWUP_FALLBACKS[:30]
    ]
    core = _finalize_followup_items(raw_items, by_dim=by_dim, valid_refs=valid_refs, proj_name=proj.name)
    return {"project_id": proj.id, "project_name": proj.name, **core, **provenance}


async def generate_followup_bank_30(
    session: AsyncSession,
    workspace_id: int,
    project_id: int,
    *,
    llm_adapter: Any = None,
    llm_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build 30 project-specific senior-interviewer follow-up questions via structured LLM."""
    bundle = await collect_project_evidence_bundle(session, workspace_id, project_id)
    proj: Project = bundle["project"]
    by_dim: dict[str, list[dict[str, str]]] = bundle["by_dim"]
    valid_refs = set(bundle["evidence_refs"])
    gaps = [dim for dim in CORE_DIMENSIONS if not by_dim[dim]]

    resolved_llm = await resolve_workspace_llm_adapter(
        session, workspace_id, llm_adapter=llm_adapter, llm_config=llm_config
    )
    if not resolved_llm.active or resolved_llm.adapter is None:
        prov = build_generation_provenance(
            active=False, degraded_reason=resolved_llm.degraded_reason or "NO_ACTIVE_LLM_CREDENTIALS"
        )
        return _build_degraded_bank_30(proj, by_dim, valid_refs, prov)

    sys_prompt = (
        "你是严苛的一线技术架构终面官。请严格基于候选人项目的真实架构模块、决策代码证据与个人记忆（evidence_by_dimension），"
        "生成恰好 30 道高穿透力、针对该项目具体实现细节的深挖追问题（questions 列表长度必须为 30）。\n"
        "要求：\n"
        "1. 覆盖全部 6 个维度（architecture, ownership, tradeoffs, scale_metrics, failures_incident, limitations），每个维度各 5 道题。\n"
        "2. 每道题必须直接点名拷问该项目中真实存在的具体组件、协议、数据结构、分片/锁机制、缓存策略、异常窗口或取舍，严禁出放之四海皆准的泛化套话模板题！\n"
        "3. 若某维度在 evidence_by_dimension 中有实证，evidence_anchors 必须只引用 allowed_evidence_refs 中的真实字符串，并给出简明 expected_points 与 answer_outline；"
        "若某维度在 missing_dimensions 中无实证，仍须针对该项目架构推演出面试官必问的追问题，且将 evidence_anchors 置为空数组 []。\n"
        "4. 只输出严格符合 Schema 的 JSON 对象。"
    )
    res = await resolved_llm.adapter.complete_structured(
        prompt_messages(sys_prompt, serialize_bundle_for_prompt(bundle, gaps)),
        _FollowupBank30Envelope,
        repair_shots=1,
        max_tokens=10240,
        timeout=180.0,
        span_name="project:followup_bank_30",
        session=session,
    )
    if not res.ok or res.parsed is None:
        prov = build_generation_provenance(
            active=False, model_id=resolved_llm.model_id, degraded_reason="LLM_UPSTREAM_UNAVAILABLE"
        )
        return _build_degraded_bank_30(proj, by_dim, valid_refs, prov)

    drafts = [d.model_dump() for d in res.parsed.questions]
    if len(drafts) < 30:
        mod_hint = (by_dim.get("architecture") or [{"text": proj.name}])[0]["text"][:40]
        for dim, q_body in _DEGRADED_FOLLOWUP_FALLBACKS:
            if len(drafts) >= 30:
                break
            drafts.append({"dimension": dim, "question": f"针对 {mod_hint}：{q_body}", "evidence_anchors": [], "expected_points": [], "answer_outline": ""})

    core = _finalize_followup_items(drafts[:30], by_dim=by_dim, valid_refs=valid_refs, proj_name=proj.name)
    tokens = extract_usage_total_tokens(res.usage, fallback_if_ok=1)
    prov = build_generation_provenance(active=True, tokens_used=tokens, model_id=resolved_llm.model_id)
    return {"project_id": proj.id, "project_name": proj.name, **core, **prov}


__all__ = [
    "CORE_DIMENSIONS",
    "DimensionLiteral",
    "collect_project_evidence_bundle",
    "generate_followup_bank_30",
    "generate_project_narratives",
]
