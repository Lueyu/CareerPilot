"""Grill 2.0 orthogonal engine: persistent session state machine + pluggable Domain Rubric Packs.

Layer 1 (Universal):
- Persistent `StudySession.context["grill_state"]` across turns (target=project | interview_exp | design | answer)
- Unified frontend/backend parameter aliases (`target`/`focus`, `intensity=deep|devil|standard|hardcore`)
- Stall detection -> automatic visual/code breakdown (`render_diagram` / `render_code_block` / `read_file_lines`) -> fresh re-test loop
- Strict safe tool whitelist (`GRILL_SAFE_TOOL_WHITELIST`) so Grill has read/visual/memory/import tools without bloating tokens

Layer 2 (Pluggable Domain Rubric Packs):
- `tech_ai_agent`: Activated ONLY when user role/industry/project indicates AI Agent / LLM / RAG / Copilot.
  Follows the 3-step senior AI Agent methodology (Functional -> Design & Trade-offs -> Engineering -> STAR-R Debrief).
- `tech_general`: General software/backend/infra/frontend/data engineering 4-stage decision tree.
- `non_tech_general`: Non-technical industries (product, finance, consulting, healthcare, operations, legal, etc.).
- `interview_exp`: Interview experience (`面经`) question-by-question Grill + concept diagrams + selective bank commit.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

GRILL_SAFE_TOOL_WHITELIST: frozenset[str] = frozenset(
    {
        # Project & authorized folder read-only tools
        "get_project_dossier",
        "search_code",
        "read_file_lines",
        "deep_dive_project_source",
        "list_authorized_folder",
        "search_authorized_folder",
        "read_authorized_folder_file",
        # Visual & conceptual teaching tools
        "render_diagram",
        "render_code_block",
        "render_table",
        "render_analogy_card",
        "render_step_stepper",
        "render_micro_check",
        "render_mindmap",
        "render_interview_playbook",
        # Capability & ownership memory tools
        "get_user_memory",
        "memory_save",
        "memory_update",
        # Interview experience checklist tools
        "get_session_import_checklist",
        "advance_import_question",
        "search_bank",
    }
)

_AI_AGENT_SIGNAL_RE = re.compile(
    r"(?:ai\s*agent|agent\s*(?:开发|应用|架构|工程|系统)|llm|大模型|rag|langgraph|langchain|llamaindex|dify|mcp|function\s*call|copilot|prompt\s*eng|提示词|智能体|工作流编排)",
    re.I,
)
_TECH_SIGNAL_RE = re.compile(
    r"(?:后端|前端|全栈|架构师|开发工程师|算法|数据工程|测试开发|运维|sre|devops|ios|android|java|go|golang|python|rust|c\+\+|react|vue|kubernetes|k8s|分布式|数据库|系统设计|backend|frontend|fullstack|software\s*engineer|infra|ml\s*engineer)",
    re.I,
)
_STALL_SIGNAL_RE = re.compile(
    r"(?:不知道|不太会|不会|卡住|卡壳|没想过|讲不清|说不清|不太熟|不熟|忘了|忘记|不懂|不太理解|帮我讲|教教我|怎么讲|怎么回答|给个思路|don't\s+know|not\s+sure|stuck|no\s+idea|explain\s+to\s+me)",
    re.I,
)
_NEXT_STAGE_RE = re.compile(
    r"(?:下一层|下一阶段|进下一层|进入设计层|进入工程层|进入复盘|直接复盘|出复盘卡|next\s+stage|next\s+layer|wrap\s+up|debrief)",
    re.I,
)
_EXIT_GRILL_RE = re.compile(
    r"(?:退出\s*grill|结束\s*grill|退出拷打|结束拷打|停止拷打|退出面试|回到自由对话|exit\s+grill|stop\s+grilling|quit\s+grill)",
    re.I,
)


@dataclass(frozen=True)
class GrillStageSpec:
    id: str
    label_zh: str
    label_en: str
    hint_zh: str
    hint_en: str


@dataclass(frozen=True)
class GrillRubricPack:
    id: str
    label_zh: str
    label_en: str
    stages: tuple[GrillStageSpec, ...]
    rubric_zh: str
    rubric_en: str


AI_AGENT_RUBRIC_PACK = GrillRubricPack(
    id="tech_ai_agent",
    label_zh="AI Agent 社招 · 三层法",
    label_en="AI Agent Experienced Hire · 3-Layer Method",
    stages=(
        GrillStageSpec("functional", "1. 功能层", "1. Functional", "业务痛点、为何用 Agent 与端到端链路", "Business pain, why Agent, end-to-end flow"),
        GrillStageSpec("design", "2. 设计层", "2. Design", "任务拆解、LLM vs 规则边界、选型对比与代价", "Task decomposition, LLM vs rules, tech trade-offs"),
        GrillStageSpec("engineering", "3. 工程层", "3. Engineering", "上下文管控、幻觉/重试/权限/成本/监控/评测", "Context budget, hallucination, retries, cost, eval"),
        GrillStageSpec("debrief", "4. 复盘卡", "4. Debrief", "背景-动作-结果-反思（STAR-R）与能力盲区卡", "STAR-R synthesis & defense blindspot card"),
    ),
    rubric_zh=(
        "【专属考纲：AI Agent 社招三层深挖法】\n"
        "一、把讲述层级严格分开，逐层推进，严禁一层没挖透就跳层：\n"
        "  - 1. 功能层：业务真实痛点是什么？为什么这个场景必须用 Agent 而不是普通问答机器人或写死工作流？你怎么定义 Agent 成功的标准？\n"
        "  - 2. 设计层：任务怎么拆解？**哪些交给大模型自主判断，哪些必须写死规则**？工具怎么挑选、Prompt 怎么设计、记忆机制怎么选？检索召回准确率不够时怎么优化？\n"
        "  - 3. 工程层：上下文窗口与 Token 预算管控、幻觉治理、工具报错与重试兜底、权限隔离与安全边界、成本控制、线上监控 Trace、效果评估体系（离线黄金集 + 线上 Badcase 闭环）。\n"
        "二、反流水账结构校验：\n"
        "  - 若候选人只报“我用 LangChain + 大模型 + RAG 做了多轮对话”，必须立刻指出“这等于没说决策过程”，要求围绕**一个真实核心场景挖深**，用「背景 → 动作 → 结果 → 反思」讲清你亲手拍板的判断。\n"
        "三、强制技术对比与代价追问：\n"
        "  - 选框架（LangChain / LlamaIndex / Dify / 自研 Harness）各自适配什么场景？\n"
        "  - 工具调用（Function Calling / MCP / 插件）优劣在哪？\n"
        "  - RAG（向量检索 / 混合检索 BM25+Vector / 重排序 Rerank）为何选当前方案？\n"
        "  - 必须追问到底：**在当时项目约束下，为什么做这个选择？放弃了什么？付出了什么代价？**\n"
        "四、收尾复盘卡：输出「已守住的硬核论据 / 暴露的盲区 / 缺失的量化证据 / 60秒高分讲法骨架」。"
    ),
    rubric_en=(
        "[Domain Rubric Pack: Senior AI Agent 3-Layer Method]\n"
        "1. Separate layers strictly: (1) Functional (real pain point, why Agent over simple QA/workflow, success criteria) -> "
        "(2) Design (task decomposition, what goes to LLM vs deterministic rules, tool/prompt/memory choices, RAG recall optimization) -> "
        "(3) Engineering (context budget, hallucination guardrails, retries/fallbacks, auth isolation, cost control, observability, offline+online eval).\n"
        "2. Reject buzzword summaries ('I used LangChain + RAG + chat'); drill ONE real scenario deeply via Context -> Action -> Result -> Reflection.\n"
        "3. Force concrete trade-off contrasts (LangChain vs LlamaIndex vs Dify vs custom Harness; Function Calling vs MCP vs plugins; vector vs hybrid vs rerank): "
        "always probe WHY under project constraints, WHAT was sacrificed, and WHAT cost was paid.\n"
        "4. End with a structured Defense & Blindspot Debrief Card."
    ),
)

TECH_GENERAL_RUBRIC_PACK = GrillRubricPack(
    id="tech_general",
    label_zh="工程架构 · 四维决策树",
    label_en="Software Engineering · 4D Decision Tree",
    stages=(
        GrillStageSpec("context", "1. 业务与边界", "1. Context", "核心痛点、系统边界与个人主导范围", "Pain point, boundaries & personal ownership"),
        GrillStageSpec("tradeoffs", "2. 选型权衡", "2. Trade-offs", "为何不是更简单方案、放弃了什么代价", "Alternatives rejected & costs paid"),
        GrillStageSpec("reliability", "3. 规模与容灾", "3. Scale & Failover", "QPS/P99/数据一致性/故障注入与回滚", "Scale math, consistency, failure & rollback"),
        GrillStageSpec("debrief", "4. 复盘卡", "4. Debrief", "背景-动作-结果-反思与盲区补强清单", "STAR-R debrief & remediation list"),
    ),
    rubric_zh=(
        "【通用软件工程考纲：四维决策树】\n"
        "依次沿「1. 业务痛点与个人职责边界 → 2. 技术选型对比与放弃代价 → 3. 量化规模（QPS/P99/存储）与故障降级回滚 → 4. STAR-R 复盘卡」逐层深挖。\n"
        "绝不假设候选人做 AI Agent，完全基于其实际技术栈与业务约束追问个人真实判断。"
    ),
    rubric_en=(
        "[Domain Rubric Pack: Software Engineering 4D Decision Tree]\n"
        "Probe sequentially across: (1) Business problem & personal ownership -> (2) Technical trade-offs & simpler alternatives -> "
        "(3) Scale metrics (QPS/P99/consistency) & failure/rollback handling -> (4) STAR-R Debrief Card."
    ),
)

NON_TECH_GENERAL_RUBRIC_PACK = GrillRubricPack(
    id="non_tech_general",
    label_zh="通用岗位 · 业务决策深挖",
    label_en="Cross-Industry · Decision Deep-Dive",
    stages=(
        GrillStageSpec("goal", "1. 目标与痛点", "1. Goal & Pain", "核心业务指标、约束条件与你的角色", "Core KPIs, constraints & ownership"),
        GrillStageSpec("options", "2. 方案与取舍", "2. Options & Trade-offs", "备选方案对比、资源取舍与利益相关方对齐", "Alternatives, trade-offs & alignment"),
        GrillStageSpec("execution", "3. 落地与风险", "3. Execution & Risk", "关键阻力、翻车兜底与量化复盘", "Friction, mitigation & measurable outcomes"),
        GrillStageSpec("debrief", "4. 复盘卡", "4. Debrief", "背景-动作-结果-反思与表达精修", "STAR-R debrief & sharpening"),
    ),
    rubric_zh=(
        "【跨行业通用考纲：业务决策深挖】\n"
        "按「1. 业务痛点与成功指标 → 2. 方案拆解与取舍代价 → 3. 执行阻力、风险兜底与结果归因 → 4. 背景-动作-结果-反思复盘卡」逐层追问。\n"
        "严禁套用任何软件/AI 行业术语，完全贴合用户所在行业的真实场景与指标。"
    ),
    rubric_en=(
        "[Domain Rubric Pack: Cross-Industry Decision Deep-Dive]\n"
        "Probe across: (1) Business pain & KPIs -> (2) Options considered & trade-offs -> "
        "(3) Execution risks, stakeholder alignment & measurable impact -> (4) STAR-R Debrief Card. Never assume software/AI jargon."
    ),
)

INTERVIEW_EXP_RUBRIC_PACK = GrillRubricPack(
    id="interview_exp",
    label_zh="面经刷题 · 拷打教学闭环",
    label_en="Interview Exp · Grill & Mastery Loop",
    stages=(
        GrillStageSpec("probe", "1. 当场作答", "1. Probe", "先独立作答当前面经题，暴露真实盲区", "Attempt current question first to reveal gaps"),
        GrillStageSpec("teach", "2. 拆解图示", "2. Visual Teach", "讲透核心思想 + 关联概念图/对比表", "Explain core mental model + visual diagram"),
        GrillStageSpec("retest", "3. 换角复测", "3. Retest", "换场景/追问角度验证真掌握再进下一题", "Re-angle follow-up to confirm mastery"),
        GrillStageSpec("commit", "4. 选择入库", "4. Curate", "完成后自主勾选高价值题目入库", "Selectively commit worthy questions to bank"),
    ),
    rubric_zh=(
        "【面经 Grill 闭环协议】\n"
        "1. 每次严格聚焦**当前 1 道面经题**，绝不一次性把所有题答案全倾倒出来。\n"
        "2. 结合面经原备注里的真实面试节奏（如快速追问/打断），先抛题让用户尝试回答并深挖 1-2 轮。\n"
        "3. 当用户卡壳或要求讲解时，立即用「核心第一性原理 + 关联概念图（调用 `render_diagram` / `render_table` / `render_analogy_card`）+ 常见踩坑」把底层思想讲透，再换一个面试官追问角度当场复测。\n"
        "4. 用户掌握当前题或要求换题时，必须先调用 `advance_import_question` 更新进度条；全部刷完或用户要求保存时，调用 `advance_import_question(open_commit_card=True)` 让用户自主勾选入库（绝不自动污染题库）。"
    ),
    rubric_en=(
        "[Interview Experience Grill Loop]\n"
        "1. Focus strictly on ONE question at a time; never dump answers for the entire list.\n"
        "2. Ask the candidate to answer first and follow up 1-2 rounds.\n"
        "3. When stalled or asked to explain, teach core intuition + invoke visual tools (`render_diagram`/`render_table`/`render_analogy_card`), then verify with a fresh scenario follow-up.\n"
        "4. Call `advance_import_question` when moving on, and `advance_import_question(open_commit_card=True)` for selective bank commit."
    ),
)


def normalize_grill_params(params: dict[str, Any] | None) -> dict[str, str]:
    raw = params if isinstance(params, dict) else {}
    raw_target = str(raw.get("target") or raw.get("focus") or "project").strip().lower()
    target_map = {
        "project": "project",
        "proj": "project",
        "interview_exp": "interview_exp",
        "interview": "interview_exp",
        "exp": "interview_exp",
        "experience": "interview_exp",
        "mianjing": "interview_exp",
        "面经": "interview_exp",
        "design": "design",
        "architecture": "design",
        "sysdesign": "design",
        "answer": "answer",
    }
    target = target_map.get(raw_target, "project")

    raw_intensity = str(raw.get("intensity") or "devil").strip().lower()
    intensity_map = {
        "deep": "deep",
        "standard": "deep",
        "strict": "deep",
        "devil": "devil",
        "hardcore": "devil",
        "stress": "devil",
    }
    intensity = intensity_map.get(raw_intensity, "devil")
    return {"target": target, "intensity": intensity}


def select_grill_rubric_pack(
    *,
    target: str = "project",
    target_role: str = "",
    industry: str = "",
    topic: str = "",
    project_stack: str = "",
) -> GrillRubricPack:
    if target == "interview_exp":
        return INTERVIEW_EXP_RUBRIC_PACK
    combined = " ".join(part for part in (target_role, industry, topic, project_stack) if part).strip()
    if _AI_AGENT_SIGNAL_RE.search(combined):
        return AI_AGENT_RUBRIC_PACK
    if _TECH_SIGNAL_RE.search(combined):
        return TECH_GENERAL_RUBRIC_PACK
    return NON_TECH_GENERAL_RUBRIC_PACK


def filter_tools_for_grill(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not tools:
        return []
    out: list[dict[str, Any]] = []
    for tool in tools:
        fn = tool.get("function") if isinstance(tool, dict) else None
        name = str(fn.get("name") or "") if isinstance(fn, dict) else ""
        if name in GRILL_SAFE_TOOL_WHITELIST:
            out.append(tool)
    return out


def is_grill_exit_request(text: str) -> bool:
    return bool(_EXIT_GRILL_RE.search(text or ""))


def is_user_stalled(text: str) -> bool:
    return bool(_STALL_SIGNAL_RE.search(text or ""))


def advance_grill_session_state(
    existing_state: dict[str, Any] | None,
    *,
    explicit_grill_invoked: bool,
    skill_params: dict[str, Any] | None,
    user_text: str,
    session_context: dict[str, Any] | None,
    project_id: int | None = None,
    project_name: str | None = None,
    project_stack: str = "",
    target_role: str = "",
    industry: str = "",
) -> dict[str, Any] | None:
    """Compute the persisted Grill 2.0 session state for the current turn."""
    ctx = session_context if isinstance(session_context, dict) else {}
    prev = dict(existing_state) if isinstance(existing_state, dict) else None
    has_import_staging = bool(
        isinstance(ctx.get("interview_import"), dict) and (ctx["interview_import"].get("items") or [])
    )

    if is_grill_exit_request(user_text):
        if prev:
            prev["active"] = False
            return prev
        return None

    if not explicit_grill_invoked and not (prev and prev.get("active")):
        return prev

    norm = normalize_grill_params(
        skill_params if explicit_grill_invoked else (prev or skill_params)
    )
    target = norm["target"]
    if explicit_grill_invoked and has_import_staging and not (skill_params or {}).get("target") and not (skill_params or {}).get("focus"):
        target = "interview_exp"
    elif (not explicit_grill_invoked) and prev and prev.get("target"):
        target = str(prev["target"])

    intensity = norm["intensity"]
    topic = str(ctx.get("topic") or "")
    role_str = target_role or str(ctx.get("target_role") or "")
    ind_str = industry or str(ctx.get("industry") or "")
    pack = select_grill_rubric_pack(
        target=target,
        target_role=role_str,
        industry=ind_str,
        topic=topic,
        project_stack=project_stack,
    )

    is_fresh = explicit_grill_invoked or not prev or not prev.get("active") or prev.get("target") != target
    stage_idx = 0 if is_fresh else int(prev.get("current_stage_index") or 0)
    round_in_stage = 1 if is_fresh else int(prev.get("round_in_stage") or 0) + 1
    total_rounds = 1 if is_fresh else int(prev.get("total_rounds") or 0) + 1
    stall_count = 0 if is_fresh else int(prev.get("stall_count") or 0)

    stalled_now = (not is_fresh) and is_user_stalled(user_text)
    if stalled_now:
        stall_count += 1
    elif not is_fresh:
        if _NEXT_STAGE_RE.search(user_text or ""):
            if stage_idx < len(pack.stages) - 1:
                stage_idx += 1
                round_in_stage = 1
        elif target != "interview_exp" and len((user_text or "").strip()) >= 45 and round_in_stage >= 3:
            if stage_idx < len(pack.stages) - 1:
                stage_idx += 1
                round_in_stage = 1

    stage_idx = max(0, min(len(pack.stages) - 1, stage_idx))

    questions_progress = None
    import_id = None
    if has_import_staging:
        imp = ctx["interview_import"]
        items = imp.get("items") or []
        import_id = imp.get("import_id")
        passed = sum(1 for it in items if isinstance(it, dict) and it.get("teach_status") == "covered")
        questions_progress = {
            "passed": passed,
            "total": len(items),
            "current_index": int(imp.get("active_index") or 0),
            "source_label": imp.get("source_label") or "",
            "notes_count": len(imp.get("interview_notes") or []),
        }

    return {
        "active": True,
        "target": target,
        "intensity": intensity,
        "rubric_pack_id": pack.id,
        "rubric_pack_label_zh": pack.label_zh,
        "rubric_pack_label_en": pack.label_en,
        "stages": [
            {
                "id": st.id,
                "label_zh": st.label_zh,
                "label_en": st.label_en,
                "hint_zh": st.hint_zh,
                "hint_en": st.hint_en,
            }
            for st in pack.stages
        ],
        "current_stage_index": stage_idx,
        "round_in_stage": round_in_stage,
        "total_rounds": total_rounds,
        "stall_count": stall_count,
        "stalled_this_turn": stalled_now,
        "project_id": project_id if project_id is not None else (prev.get("project_id") if prev else ctx.get("project_id")),
        "project_name": project_name or (prev.get("project_name") if prev else None),
        "import_id": import_id,
        "questions_progress": questions_progress,
    }


def build_grill_turn_directive(
    grill_state: dict[str, Any],
    *,
    has_project_evidence: bool = False,
    import_staging: dict[str, Any] | None = None,
    language: str = "zh-CN",
) -> str:
    """Build the dynamic, stage-aware Grill 2.0 directive for the current turn."""
    is_en = str(language or "zh-CN").lower().startswith("en")
    pack_id = str(grill_state.get("rubric_pack_id") or "tech_general")
    pack = {
        "tech_ai_agent": AI_AGENT_RUBRIC_PACK,
        "tech_general": TECH_GENERAL_RUBRIC_PACK,
        "non_tech_general": NON_TECH_GENERAL_RUBRIC_PACK,
        "interview_exp": INTERVIEW_EXP_RUBRIC_PACK,
    }.get(pack_id, TECH_GENERAL_RUBRIC_PACK)

    idx = max(0, min(len(pack.stages) - 1, int(grill_state.get("current_stage_index") or 0)))
    cur_stage = pack.stages[idx]
    intensity = str(grill_state.get("intensity") or "devil")
    stalled = bool(grill_state.get("stalled_this_turn"))
    round_no = int(grill_state.get("round_in_stage") or 1)

    parts: list[str] = []
    if is_en:
        parts.append(
            f"[Active Skill: /grill 2.0 | Target={grill_state.get('target')} | Intensity={intensity} | "
            f"Rubric={pack.label_en} | Stage={cur_stage.label_en} (Round {round_no})]"
        )
        parts.append(pack.rubric_en)
        parts.append(
            f"Current Stage Focus ({cur_stage.label_en}): {cur_stage.hint_en}. "
            "Ask 1-2 sharp, concrete questions at a time. Never accept vague claims without mechanisms, trade-offs, or ownership."
        )
        if stalled:
            parts.append(
                "[STALL DETECTED -> VISUAL TEACH & RETEST LOOP]: The candidate is stuck or explicitly asked for help. "
                "Do NOT just lecture in plain text: (1) If a project is bound, read actual code via `search_code`/`read_file_lines`/`get_project_dossier` "
                "and show a real snippet via `render_code_block`; (2) Call `render_diagram` or `render_table` to clarify the architecture/trade-off visually; "
                "(3) Immediately end with ONE concrete 60-second re-test question from a fresh angle to verify real mastery."
            )
        elif has_project_evidence:
            parts.append(
                "A real project is bound: ground your follow-ups in actual modules/files using `get_project_dossier`, `search_code`, `read_file_lines`, "
                "and invoke `render_diagram` / `render_code_block` whenever visual anchoring sharpens understanding."
            )
        parts.append(
            "[CAPABILITY MEMORY PROTOCOL]: Whenever the candidate either (a) exposes a concrete technical/conceptual blindspot, "
            "(b) demonstrates clear mastery on a re-test, or (c) clarifies a real project trade-off/ownership decision, "
            "proactively call `memory_save` with high-signal concise facts (`KnowledgeGapSignal` / `ProjectDecision` / `Feedback`). "
            "Never save generic logs or vague praise."
        )
    else:
        parts.append(
            f"[技能激活：/grill 2.0 | 对象={grill_state.get('target')} | 烈度={intensity} | "
            f"考纲={pack.label_zh} | 当前阶段={cur_stage.label_zh}（本层第 {round_no} 轮）]"
        )
        parts.append(pack.rubric_zh)
        parts.append(
            f"当前阶段重点（{cur_stage.label_zh}）：{cur_stage.hint_zh}。"
            "每轮严格聚焦 1–2 个尖锐追问，先引用用户原话点出薄弱/漏答点再追问，不放过空洞套话。"
        )
        if stalled:
            parts.append(
                "【检测到用户卡壳/求助 → 触发「可视化拆解 + 当场复测」闭环】：\n"
                "1. 先精准点出卡壳的本质缺口；\n"
                "2. **必须辅以视觉工具帮助理解**：优先调用 `render_diagram`（画架构/决策边界/概念关联图）或 `render_table`（做技术选型对比矩阵）；"
                "若已绑定项目代码，先用 `search_code` / `read_file_lines` / `get_project_dossier` 定位真实源码并用 `render_code_block` 亮出代码证据；\n"
                "3. 讲透后**立刻换一个角度或要求 60 秒压缩复述**，当场检验用户是否真正消化，而非停留在“看懂了”。"
            )
        elif has_project_evidence:
            parts.append(
                "【已绑定真实项目】：追问前可调用 `get_project_dossier` / `search_code` / `read_file_lines` 核对真实代码链路，"
                "必要时用 `render_diagram` / `render_code_block` 辅助用户理清自己项目的架构与取舍。"
            )
        parts.append(
            "【实时能力记忆沉淀规则】：当本轮对话出现以下高价值信号之一时，主动调用 `memory_save` 记录：\n"
            "- 暴露明确的能力盲区/薄弱点 → `mtype='KnowledgeGapSignal'`（写明具体卡点与场景）\n"
            "- 通过复测证明某项能力已掌握/进步 → `mtype='Feedback'`（使用同一 `slot_key` 覆盖旧短板，形成能力演进）\n"
            "- 明确个人项目归属或核心技术权衡/代价 → `mtype='ProjectDecision'`\n"
            "严禁记录“完成了某次练习”之类的流水账或空洞夸奖。"
        )

    if isinstance(import_staging, dict) and import_staging.get("interview_notes"):
        notes_preview = "；".join(str(n)[:100] for n in (import_staging.get("interview_notes") or [])[:4])
        if notes_preview:
            parts.append(
                f"【原面经面试官风格与备忘（可用于模拟真实节奏）】：{notes_preview}"
                if not is_en
                else f"[Original Interview Notes / Pace]: {notes_preview}"
            )

    return "\n\n".join(parts)
