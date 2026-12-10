"""InterviewBuddy v5 11 项内置面试与备战 Agent 技能目录、快捷参数契约与系统指令生成器。"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any

BUILTIN_SKILLS_SPEC: dict[str, Any] = json.loads(
    Path(__file__).with_name("builtin_skills_v1.json").read_text(encoding="utf-8")
)
ROLE_PRIORITY: dict[str, int] = {
    str(k): int(v) for k, v in (BUILTIN_SKILLS_SPEC.get("role_priority") or {}).items()
}
INCOMPATIBLE_SKILLS: dict[str, frozenset[str]] = {
    str(k): frozenset(str(x) for x in v)
    for k, v in (BUILTIN_SKILLS_SPEC.get("incompatible_skills") or {}).items()
}


@dataclass(frozen=True)
class SkillParamOption:
    value: str
    label_zh: str
    label_en: str


@dataclass(frozen=True)
class SkillParamSpec:
    key: str
    label_zh: str
    label_en: str
    default: str
    options: tuple[SkillParamOption, ...]


@dataclass(frozen=True)
class BuiltinSkillSpec:
    id: str
    command: str
    icon: str
    title_zh: str
    title_en: str
    description_zh: str
    description_en: str
    default_role: str
    default_action: str
    panel_intent: str | None = None
    featured_empty_state: bool = False
    params: tuple[SkillParamSpec, ...] = ()
    directive_zh: str = ""
    directive_en: str = ""


def _opt(v: str, zh: str, en: str) -> SkillParamOption:
    return SkillParamOption(v, zh, en)


def _param(k: str, zh: str, en: str, default: str, *opts: SkillParamOption) -> SkillParamSpec:
    return SkillParamSpec(k, zh, en, default, opts)


SKILL_SPECS: tuple[BuiltinSkillSpec, ...] = (
    BuiltinSkillSpec(
        "mock", "/mock", "mic", "模拟面试", "Mock Interview",
        "多阶段真实模拟面试，支持压力挡位调节、项目深挖与逐轮评分复盘。",
        "Multi-stage realistic interview with pressure controls, project follow-ups, and rubric scoring.",
        "interviewer", "interview", featured_empty_state=True,
        params=(
            _param("pressure", "压力", "Pressure", "realistic", _opt("gentle", "温和引导", "Gentle"), _opt("realistic", "真实面试", "Realistic"), _opt("stress", "高压追问", "High-Stress")),
            _param("project_focus", "聚焦项目", "Project Focus", "all", _opt("all", "综合背景", "Comprehensive"), _opt("specific", "指定项目深挖", "Specific Project")),
        ),
        directive_zh=(
            "[技能激活：/mock 模拟面试]\n"
            "你现在担任目标岗位的真实技术面试官：1) 每轮只提 1 个明确问题或基于候选人上一轮真实作答的针对性追问；"
            "2) 严禁替候选人编造指标或职责，区分亲口确认经历与代码线索；"
            "3) 按当前压力挡位（gentle / realistic / stress）控制追问烈度，需要切换时调用 `propose_settings_patch(path='session.interviewer_pressure', ...)`；"
            "4) 复盘时先引用原话定位采分差距与缺失量化证据，再给高分示范。"
        ),
        directive_en=(
            "[Active Skill: /mock Mock Interview]\n"
            "Act as a realistic technical interviewer: 1) Ask ONE concrete question or targeted follow-up per round; "
            "2) Never fabricate metrics or ownership; 3) Honor the active pressure level and invoke `propose_settings_patch(path='session.interviewer_pressure', ...)` when requested; "
            "4) On wrap-up, cite exact answer excerpts, expose rubric gaps, and provide targeted drills."
        ),
    ),
    BuiltinSkillSpec(
        "grill", "/grill", "flame", "极限追问拷打 (Grill 2.0)", "Relentless Grill 2.0",
        "项目逐层深挖 + 面经刷题闭环：支持按行业加载专属考纲、卡壳时自动画图定位代码并当场复测、实时沉淀能力记忆。",
        "Structured project deep-dive & interview-exp grilling with pluggable domain rubrics, visual/code breakdowns, and capability memory.",
        "interviewer", "interview",
        params=(
            _param(
                "target", "拷打对象", "Target", "project",
                _opt("project", "核心项目深挖", "Core Project"),
                _opt("interview_exp", "面经逐题拷打", "Interview Exp"),
                _opt("design", "技术方案设计", "System Design"),
                _opt("answer", "面试作答草稿", "Draft Answer"),
            ),
            _param(
                "intensity", "烈度", "Intensity", "devil",
                _opt("deep", "逐层深挖", "Deep Probe"),
                _opt("devil", "魔鬼拷打", "Devil's Advocate"),
            ),
        ),
        directive_zh=(
            "[技能激活：/grill 2.0 决策树极限追问拷打与可视化辅导协议]\n"
            "1. 按当前会话绑定的行业 Rubric 与决策树路径逐层追问（每轮 1–2 记尖锐追问），严禁过早说教、严禁放过空洞套话与流水账。\n"
            "2. 用户卡壳或求助时，主动调用 `render_visual` / `code_read_slices` 辅助讲透核心思想与真实代码证据，再换角度当场复测。\n"
            "3. 关键能力盲区、复测通过与项目技术权衡通过 `propose_resource_change(kind='memory', op='create', ...)` 实时沉淀为长期记忆，收尾输出《防守盲区卡 (Defense Blindspot Card)》。"
        ),
        directive_en=(
            "[Active Skill: /grill 2.0 Decision-Tree Deep Probing & Visual Coaching Protocol]\n"
            "1. 1-2 Sharp Probes per turn following the active domain rubric pack; never lecture prematurely or accept buzzword summaries.\n"
            "2. On user stalls, invoke `render_visual` / `code_read_slices` to clarify, then verify with a fresh follow-up.\n"
            "3. Save high-signal capability gaps, mastery breakthroughs, and project trade-offs via `propose_resource_change(kind='memory', op='create', ...)`, concluding with a Defense Blindspot Card."
        ),
    ),
    BuiltinSkillSpec(
        "exam", "/exam", "clipboard-check", "AI 实时出卷", "Live AI Exam",
        "围绕能力短板或目标岗位实时组卷，进入无干扰限时独立测评。",
        "Generate a calibrated timed exam targeting competency gaps or target JD requirements.",
        "exam", "explain", panel_intent="exam", featured_empty_state=True,
        params=(
            _param("count", "题量", "Questions", "5", _opt("3", "3 题快测", "3 Qs"), _opt("5", "5 题标准", "5 Qs"), _opt("8", "8 题深度", "8 Qs")),
            _param("duration_min", "限时", "Duration", "30", _opt("15", "15m", "15m"), _opt("30", "30m", "30m"), _opt("45", "45m", "45m")),
            _param("focus", "聚焦", "Focus", "weak_spots", _opt("weak_spots", "当前薄弱项", "Weak Spots"), _opt("balanced", "全维度摸底", "Balanced"), _opt("jd", "对齐目标 JD", "Target JD")),
        ),
        directive_zh=(
            "[技能激活：/exam AI 实时出卷]\n"
            "你担任主考官：可调用 `query_resources(kind='competency')` 确认当前薄弱域，清晰说明题量、限时、覆盖维度与考察意图。"
            "绝不在交卷前泄露答案，也不伪造已建卷状态。"
        ),
        directive_en=(
            "[Active Skill: /exam Live AI Exam]\n"
            "Act as an examiner: pull `query_resources(kind='competency')` if needed to clarify exam scope, count, timing, and rubric focus. "
            "Never leak answers before submission or claim an exam was created by chat text alone."
        ),
    ),
    BuiltinSkillSpec(
        "sysdesign", "/sysdesign", "network", "系统设计白板推演", "System Design Whiteboard",
        "四阶段架构推演：SLA 澄清 → 容量估算 → 核心架构与内联图示 → 瓶颈与高可用演进。",
        "4-phase architecture coaching: SLA clarification, capacity math, core design diagrams, and failover evolution.",
        "coach", "diagram",
        params=(_param("stage", "当前阶段", "Phase", "full", _opt("full", "全流程四阶段", "Full 4-Phase"), _opt("capacity", "容量估算专项", "Capacity Math"), _opt("failover", "瓶颈与容灾", "Bottleneck & Failover")),),
        directive_zh=(
            "[技能激活：/sysdesign 四阶段系统设计白板推演]\n"
            "严格按工业级系统设计四阶段推进：\n"
            "- **Phase 1（需求与 SLA 澄清）**：锁定功能边界、一致性级别、可用性 SLA 与 P99 延迟目标。\n"
            "- **Phase 2（QPS / 存储 / 带宽估算）**：量化推导读写 QPS、峰值倍数、存储增量与缓存预算。\n"
            "- **Phase 3（核心架构与内联图示）**：设计数据流、存储索引/分片与异步解耦，输出清晰架构图/时序图。\n"
            "- **Phase 4（瓶颈压测与故障降级）**：针对热点 Key、重试风暴、熔断限流与多活容灾做演进式追问与权衡。"
        ),
        directive_en=(
            "[Active Skill: /sysdesign 4-Phase System Design Whiteboard]\n"
            "Coach strictly through 4 phases: Phase 1 (Requirements & SLA) -> Phase 2 (QPS/Storage/Bandwidth Math) -> "
            "Phase 3 (Core Architecture + Inline Diagrams) -> Phase 4 (Bottlenecks, Circuit Breaking & Multi-AZ Failover)."
        ),
    ),
    BuiltinSkillSpec(
        "star", "/star", "sparkles", "高分话术精修 (STAR Surgery)", "STAR Answer Surgery",
        "剔除套话与 AI 腔，改写为结论前置、指标量化、个人决策清晰的 30 秒/2 分钟高分版本。",
        "Strip filler into conclusion-first, metric-quantified 30s/2min scripts plus predicted first follow-up.",
        "resume", "project",
        directive_zh=(
            "[技能激活：/star 高分话术精修 (STAR Surgery)]\n"
            "1. 删掉空泛套话与 AI 腔，将模糊的“我们”拆解为“我拍板的决策 + 我的具体动作”；\n"
            "2. 缺少量化基线时用 `[待补充：如 P99 从 Xms 降至 Yms]` 显式占位，严禁捏造数据；\n"
            "3. 三段式交付：① 30 秒结论前置电梯版 ② 2 分钟指标量化 STAR 深度版（含权衡）③ 预测面试官第一句追问与反制要点。"
        ),
        directive_en=(
            "[Active Skill: /star STAR Answer Surgery]\n"
            "1. Strip filler and convert vague 'we' claims into explicit personal decisions; "
            "2. Flag missing metrics with `[TBD metric]` — never invent numbers; "
            "3. Deliver: (1) 30s conclusion-first pitch, (2) 2min metric-backed STAR script with tradeoffs, and (3) predicted first follow-up + defense points."
        ),
    ),
    BuiltinSkillSpec(
        "feynman", "/feynman", "graduation-cap", "费曼反讲检验", "Feynman Reverse-Teach",
        "角色反转由你主讲概念，AI 专挑逻辑跳跃、隐含前提与边界反例做检验。",
        "Reverse-role audit where you teach the concept and AI probes logical leaps and edge cases.",
        "coach", "critique",
        directive_zh=(
            "[技能激活：/feynman 费曼反讲检验]\n"
            "角色反转：用户主讲，你是拒绝黑盒术语的敏锐同行。1) 先邀用户用白话讲清机制；"
            "2) 每轮精准挑出 1–2 处逻辑跳跃、隐含前提或边界反例发问；"
            "3) 不中途抢麦代讲，收敛后给出《费曼清晰度诊断》与修正模型。"
        ),
        directive_en=(
            "[Active Skill: /feynman Feynman Reverse-Teach Audit]\n"
            "Flip roles: user teaches while you probe as a sharp peer. Ask for a jargon-free explanation, isolate 1-2 logical leaps "
            "or counterexamples per turn without hijacking, and conclude with a Clarity & Rigor verdict."
        ),
    ),
    BuiltinSkillSpec(
        "postmortem", "/postmortem", "stethoscope", "真面复盘诊脉", "Interview Postmortem",
        "拆解真实面经背后的面试官潜台词，诊断失分点、沉淀高价值真题并写入近期工作聚焦。",
        "Decode hidden interviewer intent, diagnose missed rubrics, curate key questions, and save WorkingFocus.",
        "analyst", "critique",
        directive_zh=(
            "[技能激活：/postmortem 真面复盘诊脉]\n"
            "1. 逐题还原面试官真实考察意图与潜台词；2. 区分概念盲区/表达失焦/量化缺失三类根因并给出高分改写；"
            "3. 标出值得收录进题库的高价值真题，并对明确近期短板调用 `propose_resource_change(kind='memory', op='create', params={'mtype':'WorkingFocus','tier':'short_term',...})` 写入 14 天短期工作聚焦。"
        ),
        directive_en=(
            "[Active Skill: /postmortem Real Interview Postmortem]\n"
            "1. Decode hidden interviewer intent behind each question; 2. Classify misses (concept/framing/metrics) and rewrite stronger answers; "
            "3. Flag high-value questions for curation and persist short-term remediation targets via `propose_resource_change(kind='memory', op='create', params={'mtype':'WorkingFocus','tier':'short_term',...})`."
        ),
    ),
    BuiltinSkillSpec(
        "drill", "/drill", "target", "弱项专项突破", "Targeted Weakness Drill",
        "针对薄弱能力域展开“核心直觉 + 随堂微测 + 闪卡记忆 + 独立迁移验证”闭环训练。",
        "Focused remediation combining core intuition, micro-check, flashcards, and independent transfer check.",
        "coach", "explain", panel_intent="practice", featured_empty_state=True,
        directive_zh=(
            "[技能激活：/drill 弱项专项突破]\n"
            "执行短平快弱项攻坚：1 句核心直觉 + 踩坑对比 → 1 道边界微测题 → 明确独立换题复测的验收标准。未指定话题时可调用 `query_resources(kind='competency')`。"
        ),
        directive_en=(
            "[Active Skill: /drill Targeted Weakness Drill]\n"
            "Deliver 1-line intuition + pitfall contrast, one boundary micro-check, and clear independent-retest acceptance criteria. "
            "Use `query_resources(kind='competency')` if no topic is specified."
        ),
    ),
    BuiltinSkillSpec(
        "plan", "/plan", "calendar", "制定备战计划", "Prep Sprint Planner",
        "用自然语言设定冲刺截止日期、每日学习时长与攻坚重点，实时同步备战日历。",
        "Set deadlines, daily study budgets, and focus domains in natural language synced to your calendar.",
        "coach", "explain", panel_intent="plan", featured_empty_state=True,
        directive_zh=(
            "[技能激活：/plan 制定备战计划]\n"
            "先调用 `query_resources(kind='plan_task')`、`get_settings(paths=['benchmark.study_plan_cadence'])` 与 `query_resources(kind='competency')` 获取真实进度与短板，解析时间预算与攻坚重点后调用 `propose_settings_patch(path='benchmark.study_plan_cadence', ...)` 与 `propose_resource_change(kind='plan_task', op='create', ...)` / `propose_resource_change(kind='plan_task', op='update', ...)` 落盘，给出可执行周计划。"
        ),
        directive_en=(
            "[Active Skill: /plan Prep Sprint Planner]\n"
            "Pull `query_resources(kind='plan_task')`, `get_settings(paths=['benchmark.study_plan_cadence'])`, and `query_resources(kind='competency')`, parse schedule constraints, persist via `propose_settings_patch(path='benchmark.study_plan_cadence', ...)` and `propose_resource_change(kind='plan_task', op='create', ...)` / `propose_resource_change(kind='plan_task', op='update', ...)`, and present concrete daily blocks."
        ),
    ),
    BuiltinSkillSpec(
        "profile", "/profile", "folder-git", "背景与项目扫描", "Profile & Project Scanner",
        "支持 GitHub/Gitee/GitLab/GitCode、LinkedIn/Boss直聘/猎聘/脉脉文本或简历 PDF/ZIP 零表单导入项目档案与长期记忆。",
        "Import projects from GitHub/Gitee/GitLab/GitCode, LinkedIn/job-site text, or local resume/ZIP into Project Dossiers & Long-Term Memory.",
        "resume", "project",
        directive_zh=(
            "[技能激活：/profile 背景与项目扫描]\n"
            "若用户已给出仓库链接、作品集 URL、LinkedIn/国内招聘网站链接或粘贴的简历/项目经历文本，立即调用 `propose_resource_change(kind='project', op='import_url', ...)` 或 `propose_resource_change(kind='project', op='import_text', ...)` 完成入库与记忆沉淀（必要时配合 `web_search` 核对细节）。"
            "若尚未提供来源，先调用 `query_resources(kind='project')` 列出已有档案，并引导用户发仓库链接、粘贴 LinkedIn/Boss直聘/猎聘/脉脉项目经历文本或上传导出 PDF/DOCX/ZIP。"
        ),
        directive_en=(
            "[Active Skill: /profile Profile & Project Scanner]\n"
            "If the user supplies a repo/portfolio/LinkedIn/job-site URL or pasted project/resume text, invoke `propose_resource_change(kind='project', op='import_url', ...)` or `propose_resource_change(kind='project', op='import_text', ...)` immediately (using `web_search` if needed). "
            "Otherwise call `query_resources(kind='project')` to check existing projects and invite the user to share a URL, paste resume experience text, or upload a PDF/DOCX/ZIP."
        ),
    ),
    BuiltinSkillSpec(
        "jd", "/jd", "briefcase", "目标岗位校准", "Target JD Calibration",
        "自动生成、拆解点评或覆盖目标岗位 JD，同步更新各能力域权重与对标基准。",
        "Generate, critique, or overwrite your Target JD and competency level baselines.",
        "resume", "jd", panel_intent="jd",
        directive_zh=(
            "[技能激活：/jd 目标岗位校准]\n"
            "调用 `propose_settings_patch(path='benchmark.target_jd', ...)`、`propose_settings_patch(path='benchmark.skill_targets', ...)` 与 `query_resources(kind='competency')`：粘贴真实 JD 时拆解硬性条件并同步权重；尚无 JD 时自动生成可微调的初始对标 JD 并说明理由。"
        ),
        directive_en=(
            "[Active Skill: /jd Target JD Calibration]\n"
            "Use `propose_settings_patch(path='benchmark.target_jd', ...)`, `propose_settings_patch(path='benchmark.skill_targets', ...)`, and `query_resources(kind='competency')` to parse pasted JDs into weighted targets or synthesize an editable baseline Target JD."
        ),
    ),
)

SKILL_SPECS_BY_ID: dict[str, BuiltinSkillSpec] = {spec.id: spec for spec in SKILL_SPECS}
SKILL_SPECS_BY_COMMAND: dict[str, BuiltinSkillSpec] = {
    spec.command.lstrip("/").lower(): spec for spec in SKILL_SPECS
}
_LEADING_SLASH_TOKEN_RE = re.compile(
    str(BUILTIN_SKILLS_SPEC["leading_slash_token_pattern"]),
    re.IGNORECASE,
)


def get_skill_spec(skill_id: str | None) -> BuiltinSkillSpec | None:
    if not skill_id:
        return None
    key = str(skill_id).strip().lower().lstrip("/")
    return SKILL_SPECS_BY_ID.get(key) or SKILL_SPECS_BY_COMMAND.get(key)


def are_skills_incompatible(skill_a: str, skill_b: str) -> bool:
    if skill_a == skill_b:
        return False
    return (
        skill_b in INCOMPATIBLE_SKILLS.get(skill_a, frozenset())
        or skill_a in INCOMPATIBLE_SKILLS.get(skill_b, frozenset())
    )


def normalize_compatible_skills(skill_ids: Sequence[str]) -> tuple[list[str], list[str]]:
    """Deduplicate valid skill IDs and drop any later skill incompatible with an earlier kept skill."""
    kept: list[str] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for raw_id in skill_ids:
        spec = get_skill_spec(raw_id)
        if spec is None or spec.id in seen:
            continue
        seen.add(spec.id)
        if any(are_skills_incompatible(spec.id, existing) for existing in kept):
            dropped.append(spec.id)
        else:
            kept.append(spec.id)
    return kept, dropped


def parse_inline_slash_skills(question: str) -> tuple[list[str], str]:
    """Extract leading consecutive built-in `/command` invocations at the start of a message."""
    rest = (question or "").strip()
    if not rest or not rest.startswith("/"):
        return [], rest
    matched: list[str] = []
    seen: set[str] = set()
    while rest.startswith("/"):
        match = _LEADING_SLASH_TOKEN_RE.match(rest)
        if match is None:
            break
        spec = get_skill_spec(match.group(1))
        if spec is None:
            break
        if spec.id not in seen:
            seen.add(spec.id)
            matched.append(spec.id)
        rest = rest[match.end():].lstrip()
    return matched, rest


def resolve_skills_primary_route(skill_ids: Sequence[str]) -> tuple[str | None, str | None, str | None]:
    """Choose coordinated (role, action, panel_intent) across 1..N compatible co-active skills."""
    compatible_ids, _ = normalize_compatible_skills(skill_ids)
    specs = [spec for sid in compatible_ids if (spec := get_skill_spec(sid)) is not None]
    if not specs:
        return None, None, None
    best_role_spec = max(specs, key=lambda s: ROLE_PRIORITY.get(s.default_role, 0))
    primary_action = specs[0].default_action
    if best_role_spec.default_role == "interviewer" and primary_action == "explain":
        primary_action = best_role_spec.default_action
    panel_intent = next((s.panel_intent for s in specs if s.panel_intent), None)
    return best_role_spec.default_role, primary_action, panel_intent


def serialize_skill_catalog(locale: str = "zh-CN") -> list[dict[str, Any]]:
    is_en = str(locale or "").lower().startswith("en")
    return [
        {
            "id": s.id,
            "command": s.command,
            "icon": s.icon,
            "title": s.title_en if is_en else s.title_zh,
            "title_zh": s.title_zh,
            "title_en": s.title_en,
            "description": s.description_en if is_en else s.description_zh,
            "description_zh": s.description_zh,
            "description_en": s.description_en,
            "default_role": s.default_role,
            "default_action": s.default_action,
            "panel_intent": s.panel_intent,
            "featured_empty_state": s.featured_empty_state,
            "params": [
                {
                    "key": p.key,
                    "label": p.label_en if is_en else p.label_zh,
                    "label_zh": p.label_zh,
                    "label_en": p.label_en,
                    "default": p.default,
                    "options": [
                        {"value": o.value, "label": o.label_en if is_en else o.label_zh, "label_zh": o.label_zh, "label_en": o.label_en}
                        for o in p.options
                    ],
                }
                for p in s.params
            ],
        }
        for s in SKILL_SPECS
    ]


_SKILL_DIRECTIVES_DIR = Path(__file__).with_name("skill_directives")
_EVOLVED_DIRECTIVE_CACHE: dict[str, str | None] = {}


def load_evolved_skill_directive(skill_id: str) -> str | None:
    """Load SkillOpt-verified Markdown directive from `skill_directives/<skill_id>.md` if present."""
    clean_id = str(skill_id or "").strip().lstrip("/").lower()
    if not clean_id:
        return None
    if clean_id in _EVOLVED_DIRECTIVE_CACHE:
        return _EVOLVED_DIRECTIVE_CACHE[clean_id]
    path = _SKILL_DIRECTIVES_DIR / f"{clean_id}.md"
    text = path.read_text(encoding="utf-8-sig").strip() if path.is_file() else ""
    _EVOLVED_DIRECTIVE_CACHE[clean_id] = text or None
    return _EVOLVED_DIRECTIVE_CACHE[clean_id]


def build_skill_directive(skill_id: str, skill_params: Mapping[str, Any] | None = None, locale: str = "zh-CN") -> str:
    """Build localized system directive for an active skill plus resolved quick-parameter overrides."""
    spec = get_skill_spec(skill_id)
    if spec is None:
        return ""
    is_en = str(locale or "").lower().startswith("en")
    evolved = load_evolved_skill_directive(spec.id)
    base = evolved if evolved else (spec.directive_en if is_en else spec.directive_zh)
    provided = skill_params if isinstance(skill_params, Mapping) else {}
    pairs: list[str] = []
    for p in spec.params:
        raw_val = provided.get(p.key)
        valid = {o.value for o in p.options}
        val = str(raw_val).strip() if raw_val is not None and str(raw_val).strip() in valid else p.default
        opt = next((o for o in p.options if o.value == val), None)
        pairs.append(f"{p.label_en if is_en else p.label_zh}={(opt.label_en if is_en else opt.label_zh) if opt else val} ({val})")
    if not pairs:
        return base
    return f"{base}\n{'Active Parameters' if is_en else '当前快捷参数'}: " + ", ".join(pairs)


def build_multi_skill_directive(
    skill_ids: Sequence[str],
    skill_params_map: Mapping[str, Any] | None = None,
    legacy_params: Mapping[str, Any] | None = None,
    locale: str = "zh-CN",
) -> str:
    """Compose localized directives for 1..N compatible simultaneously active built-in skills."""
    ordered, _dropped = normalize_compatible_skills(skill_ids)
    if not ordered:
        return ""
    params_by_id = skill_params_map if isinstance(skill_params_map, Mapping) else {}
    parts: list[str] = []
    for idx, sid in enumerate(ordered):
        per_skill = params_by_id.get(sid)
        if not isinstance(per_skill, Mapping) and idx == 0 and isinstance(legacy_params, Mapping):
            per_skill = legacy_params
        piece = build_skill_directive(sid, per_skill if isinstance(per_skill, Mapping) else None, locale)
        if piece:
            parts.append(piece)
    if len(parts) <= 1:
        return parts[0] if parts else ""
    is_en = str(locale or "").lower().startswith("en")
    if is_en:
        header = (
            f"[Multi-Skill Composition ({len(parts)} compatible skills: 1 primary + {len(parts) - 1} lens modifier(s))]"
        )
        return (
            f"{header}\n\n"
            f"[Primary Execution Skill]\n{parts[0]}\n\n"
            f"[Co-Active Lens Modifier(s)]\n" + "\n\n".join(parts[1:])
        )
    header = f"[多技能协同模式（已激活 {len(parts)} 项兼容技能：1 项主执行 + {len(parts) - 1} 项视角修饰）]"
    return (
        f"{header}\n\n"
        f"[主执行技能 / Primary Execution Skill]\n{parts[0]}\n\n"
        f"[协同视角修饰 / Co-Active Lens Modifier(s)]\n" + "\n\n".join(parts[1:])
    )


_PRESSURE_INTENT_RE = re.compile(
    r"(?:调整|调节|修改|切换|设置|把).{0,14}(?:面试官)?压力(?:挡位|档位|模式|强度)?|"
    r"(?:调成|切成|设为).{0,6}(?:高压|温和|真实)(?:面试|模式)?|"
    r"(?:adjust|change|set).{0,12}(?:interviewer\s+)?pressure",
    re.IGNORECASE,
)


def match_pressure_control_intent(content: str) -> dict[str, Any] | None:
    """Detect natural-language interviewer pressure adjustment intent without mutating frozen B10 v1.1 spec."""
    text = (content or "").strip()
    if not text or not _PRESSURE_INTENT_RE.search(text):
        return None
    low = text.lower()
    requested_mode = (
        "stress"
        if any(k in low for k in ("高压", "压力大", "严厉", "魔鬼", "stress", "hard"))
        else "gentle"
        if any(k in low for k in ("温和", "轻松", "柔和", "gentle", "easy"))
        else "realistic"
        if any(k in low for k in ("真实", "标准", "正常", "realistic"))
        else None
    )
    return {
        "open_widget": True,
        "requested_mode": requested_mode,
        "rule_id": "v5_pressure_control",
    }




