"""Unit tests for 3-tier natural-language Skill Trigger (Regex + Vector + Flash LLM) and NL Config Control Plane unity."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.domains.study.builtin_skills import SKILL_SPECS
from app.domains.study.chat.nl_skill_turn import (
    apply_nl_skill_trigger_for_turn,
    upgrade_turn_nl_skill_trigger,
)
from app.domains.study.skill_trigger import (
    clear_skill_trigger_cache,
    match_tier1_skill_trigger,
    resolve_nl_skill_trigger,
)
from app.domains.study.skill_trigger_spec import (
    ALLOWED_SKILL_IDS,
    FLASH_CONFIDENCE_FLOOR,
    SKILL_VECTOR_PROTOTYPES,
    FlashSkillTriggerClassification,
)


def test_all_11_builtin_skills_covered_in_trigger_spec():
    builtin_ids = tuple(s.id for s in SKILL_SPECS)
    assert ALLOWED_SKILL_IDS == builtin_ids
    proto_ids = tuple(sid for sid, _ in SKILL_VECTOR_PROTOTYPES)
    assert proto_ids == builtin_ids
    for sid, phrases in SKILL_VECTOR_PROTOTYPES:
        assert len(phrases) >= 2, f"Skill {sid} needs at least 2 canonical vector prototypes"


@pytest.mark.parametrize(
    ("query", "expected_skill"),
    [
        ("帮我开启一场真实压力的模拟面试，岗位是 AI Agent 后端", "mock"),
        ("Please act as a technical interviewer and run a mock interview for me", "mock"),
        ("来魔鬼拷打一下我的分布式调度项目，别留情面", "grill"),
        ("Please relentlessly grill my RAG architecture design", "grill"),
        ("给我实时出卷，组一套5题30分钟的限时笔试测评", "exam"),
        ("Generate a timed closed-book exam covering distributed systems", "exam"),
        ("带我做一次秒杀系统的系统设计白板推演，从SLA和QPS估算开始", "sysdesign"),
        ("Walk me through a 4-phase system design whiteboard session for rate limiting", "sysdesign"),
        ("帮我用STAR法则精修一下这段项目经历，出个30秒电梯版和2分钟版本", "star"),
        ("Rewrite my project story in STAR format without filler", "star"),
        ("咱们做一次费曼反讲检验，我先给你讲一遍Raft选举，你负责挑刺", "feynman"),
        ("Let me explain consistent hashing in Feynman reverse-teach mode and poke holes", "feynman"),
        ("刚面完字节二面，帮我做一次真面复盘，拆解一下面试官潜台词", "postmortem"),
        ("Let's do an interview postmortem to debrief my real interview today", "postmortem"),
        ("针对我薄弱的分布式事务，安排一个弱项专项突破带随堂微测", "drill"),
        ("Run a targeted weakness drill on Kubernetes scheduling with a micro-check", "drill"),
        ("离字节一面还有14天，每天能学90分钟，帮我制定冲刺备战计划", "plan"),
        ("Build a prep sprint plan for my interview in 3 weeks", "plan"),
        ("帮我做一下背景与项目扫描，把我的简历和GitHub沉淀成项目档案和追问点", "profile"),
        ("Scan my resume and build a project dossier with likely follow-up questions", "profile"),
        ("帮我拆解这份高级AI工程师岗位JD并做目标岗位校准", "jd"),
        ("Calibrate my target JD from this job description", "jd"),
    ],
)
def test_tier1_positive_rules_for_all_11_skills(query: str, expected_skill: str):
    dec = match_tier1_skill_trigger(query)
    assert dec is not None, f"Expected Tier-1 hit for {query!r}"
    assert dec.skill_id == expected_skill
    assert dec.tier_used == "regex_rule"
    assert dec.confidence == 1.0


@pytest.mark.parametrize(
    "query",
    [
        "帮我切换成深色主题模式",
        "把 thinking 思考模式关掉，回复长度调成精简",
        "修改我的默认模型和 API Key 配置",
        "我要提交一个产品反馈：侧边栏加载太慢",
        "报个 bug，刚刚消息发送失败了",
        "帮我撤销刚才的配置修改",
        "查看一下工作区配置和审计记录",
        "把知识库里那份旧 PDF 文档删除掉",
        "连接我的 GitHub 账号并列出私有仓库",
        "把能力维度里系统设计的目标分调到 4.5、权重改成 25%",
        "新建一个工作区叫金融面试冲刺",
        "Switch to dark mode and disable thinking mode",
    ],
)
def test_tier1_yields_cleanly_to_nl_config_control_plane(query: str):
    dec = match_tier1_skill_trigger(query)
    assert dec is not None, f"Expected config control guard for {query!r}"
    assert dec.skill_id is None
    assert dec.tier_used == "config_control_guard"


@pytest.mark.parametrize(
    "query",
    [
        "你好",
        "继续",
        "不确定先模拟面试还是先出一套卷子",
        "什么是 STAR 原则？",
        "介绍一下费曼学习法",
        "京东 JD 的推荐系统架构是怎么设计的？",
        "Python 里 unittest.mock 和 pytest-mock 怎么用？",
        "SQL 的 EXPLAIN 执行计划怎么看索引命中？",
        "数仓里的 Star Schema 星型模型和雪花模型有什么区别？",
        "SRE 团队的线上故障 Postmortem 模板包含哪些部分？",
        "What is the STAR method?",
    ],
)
def test_tier1_blocks_underspecified_hesitation_and_concept_traps(query: str):
    dec = match_tier1_skill_trigger(query)
    assert dec is not None, f"Expected negative guard for {query!r}"
    assert dec.skill_id is None
    assert dec.tier_used == "negative_guard"


@pytest.mark.asyncio
async def test_tier2_vector_direct_reject_and_gray_zone(monkeypatch):
    clear_skill_trigger_cache()
    from app.domains.study import skill_trigger as mod

    # Case 1: High confidence (>= 0.80) and wide margin (>= 0.06) -> direct vector trigger
    async def _high_score(_q: str):
        return [("star", 0.86), ("profile", 0.72)]

    monkeypatch.setattr(mod, "score_skill_vector_prototypes", _high_score)
    dec_high = await resolve_nl_skill_trigger("这段项目经历太像流水账了，帮我提炼亮点讲得更有说服力")
    assert dec_high.skill_id == "star"
    assert dec_high.tier_used == "vector_prototype"

    # Case 2: Low margin (< 0.06) -> gray zone (fail-closed when no Flash config)
    async def _tight_margin(_q: str):
        return [("grill", 0.83), ("mock", 0.80)]

    monkeypatch.setattr(mod, "score_skill_vector_prototypes", _tight_margin)
    dec_margin = await resolve_nl_skill_trigger("对我做一次硬核工程发问")
    assert dec_margin.skill_id is None
    assert dec_margin.tier_used == "vector_gray_no_llm"

    # Case 3: Below gray floor (< VECTOR_GRAY_FLOOR) -> fast vector reject (no LLM call)
    async def _low_score(_q: str):
        return [("drill", 0.15), ("mock", 0.10)]

    monkeypatch.setattr(mod, "score_skill_vector_prototypes", _low_score)
    dec_low = await resolve_nl_skill_trigger("今天天气不错适合散步")
    assert dec_low.skill_id is None
    assert dec_low.tier_used == "vector_reject"


@pytest.mark.asyncio
async def test_tier3_flash_llm_confidence_gate_and_cache(monkeypatch):
    clear_skill_trigger_cache()
    from app.domains.study import skill_trigger as mod

    async def _gray_score(_q: str):
        return [("postmortem", 0.68), ("drill", 0.55)]

    monkeypatch.setattr(mod, "score_skill_vector_prototypes", _gray_score)

    calls: list[dict] = []

    class _FakeAdapter:
        def __init__(self, result: FlashSkillTriggerClassification):
            self._result = result

        async def complete_structured(self, messages, schema, **kwargs):
            calls.append(kwargs)
            assert kwargs["cfg"]["thinking"] == "disabled"
            return SimpleNamespace(ok=True, parsed=self._result, usage={"total_tokens": 48})

    fake_cfg = {"provider": "deepseek", "model": "deepseek-v4-flash", "base_url": "https://api.example.com/v1", "api_key": "k"}

    # Above threshold (>= 0.75) -> activates & caches
    q1 = "刚才和面试官聊完，有几道题答得支支吾吾想拆解原因"
    d1 = await resolve_nl_skill_trigger(
        q1,
        flash_llm_config=fake_cfg,
        adapter_factory=lambda: _FakeAdapter(FlashSkillTriggerClassification(skill_id="postmortem", confidence=0.88, rationale="Real interview debrief")),
    )
    assert d1.skill_id == "postmortem"
    assert d1.tier_used == "flash_llm"
    assert len(calls) == 1

    # Second identical call hits cache with 0 LLM calls
    d1_cached = await resolve_nl_skill_trigger(
        q1,
        flash_llm_config=fake_cfg,
        adapter_factory=lambda: _FakeAdapter(FlashSkillTriggerClassification(skill_id="drill", confidence=0.99, rationale="should not be called")),
    )
    assert d1_cached.skill_id == "postmortem"
    assert d1_cached.tier_used == "flash_llm_cache"
    assert d1_cached.cache_hit is True
    assert len(calls) == 1

    # Below threshold (< 0.75) -> rejected cleanly
    q2 = "我觉得最近面试有点紧张"
    d2 = await resolve_nl_skill_trigger(
        q2,
        flash_llm_config=fake_cfg,
        adapter_factory=lambda: _FakeAdapter(FlashSkillTriggerClassification(skill_id="mock", confidence=FLASH_CONFIDENCE_FLOOR - 0.10, rationale="Uncertain")),
    )
    assert d2.skill_id is None
    assert d2.tier_used == "flash_llm_below_threshold"

    # Mostly-ASCII English skips Chinese vector reject and goes straight to Tier-3
    d_en = await resolve_nl_skill_trigger(
        "I finished my interview an hour ago and stumbled on two questions, help me unpack why",
        flash_llm_config=fake_cfg,
        adapter_factory=lambda: _FakeAdapter(FlashSkillTriggerClassification(skill_id="postmortem", confidence=0.91, rationale="English postmortem")),
    )
    assert d_en.skill_id == "postmortem"
    assert d_en.tier_used == "flash_llm"


@pytest.mark.asyncio
async def test_turn_priority_and_two_phase_upgrade(monkeypatch):
    clear_skill_trigger_cache()
    from app.domains.study import skill_trigger as mod

    # Priority 1: explicit /skill already active -> NL trigger does NOT override
    coach1: dict = {"active_skills": ["mock"], "active_skill": "mock"}
    trace1: dict = {}
    ids, fast, is_grill = await apply_nl_skill_trigger_for_turn(
        coach=coach1,
        trace=trace1,
        question="帮我用STAR法则改写项目",
        reply_action="explain",
        active_skill_ids=["mock"],
        fast_skill_decision=None,
        explicit_grill_invoked=False,
    )
    assert ids == ["mock"]
    assert fast is None
    assert "nl_skill_trigger" not in trace1
    assert is_grill is False

    # Priority 2: active workflow -> NL trigger does NOT override
    coach2: dict = {"workflow": {"run_id": "r1"}}
    trace2: dict = {}
    ids2, fast2, _ = await apply_nl_skill_trigger_for_turn(
        coach=coach2,
        trace=trace2,
        question="帮我用STAR法则改写项目",
        reply_action="explain",
        active_skill_ids=[],
        fast_skill_decision=None,
        explicit_grill_invoked=False,
    )
    assert ids2 == []
    assert fast2 is None

    # Phase 1 offline gray zone -> Phase 2 live Flash upgrade
    async def _gray(_q: str):
        return [("drill", 0.65), ("feynman", 0.58)]

    monkeypatch.setattr(mod, "score_skill_vector_prototypes", _gray)
    coach3: dict = {}
    trace3: dict = {}
    ids3, fast3, _ = await apply_nl_skill_trigger_for_turn(
        coach=coach3,
        trace=trace3,
        question="我一直搞不清 MVCC 快照读和当前读，帮我用最直觉的方法学会再考考我",
        reply_action="explain",
        active_skill_ids=[],
        fast_skill_decision=None,
        explicit_grill_invoked=False,
        allow_live_llm=False,
    )
    assert ids3 == []
    assert trace3["nl_skill_trigger"]["tier_used"] == "vector_gray_no_llm"

    class _UpgradeAdapter:
        async def complete_structured(self, messages, schema, **kwargs):
            return SimpleNamespace(
                ok=True,
                parsed=FlashSkillTriggerClassification(skill_id="drill", confidence=0.92, rationale="Weakness intuition + micro-check"),
                usage={"total_tokens": 52},
            )

    turn = {
        "question": "我一直搞不清 MVCC 快照读和当前读，帮我用最直觉的方法学会再考考我",
        "coach": coach3,
        "active_skills": [],
        "action": "explain",
        "effective_agent_role": "coach",
    }

    async def _cfg():
        return {"provider": "deepseek", "model": "deepseek-v4-flash", "base_url": "https://api.example.com/v1", "api_key": "k"}

    dec = await upgrade_turn_nl_skill_trigger(
        turn,
        trace3,
        workspace_id=1,
        billing_scope=None,
        flash_config_loader=_cfg,
        adapter_factory=_UpgradeAdapter,
    )
    assert dec is not None and dec.skill_id == "drill"
    assert turn["active_skills"] == ["drill"]
    assert coach3["active_skill"] == "drill"
    assert trace3["nl_skill_trigger"]["tier_used"] == "flash_llm"
    assert trace3["nl_skill_trigger"]["top_vector_skill"] == "drill"


@pytest.mark.asyncio
async def test_real_local_onnx_vector_tier_scores_cleanly(monkeypatch):
    pytest.importorskip("fastembed")
    from app.ai.rag.providers import reset_default_rag_providers
    from app.domains.study.skill_trigger import score_skill_vector_prototypes

    monkeypatch.setenv("RAG_DISABLE_LOCAL_ONNX", "0")
    reset_default_rag_providers()
    try:
        ranked = await score_skill_vector_prototypes("帮我把刚面完的真实面试题目拆解下失分原因和考官意图")
        assert len(ranked) == 11
        assert ranked[0][1] >= ranked[-1][1]
        assert ranked[0][1] > 0.50
    finally:
        reset_default_rag_providers()


def test_unified_cooperation_with_nl_config_control_plane():
    """Verify PR #222 NL Config Control Plane and 11-Skill NL Trigger never hijack each other."""
    from app.domains.study.chat.capacity import select_turn_tool_flags

    pure_config_queries = [
        "帮我切换成深色主题模式",
        "把 thinking 思考模式关掉，回复长度调成精简",
        "我要提交一个产品反馈：侧边栏加载太慢",
        "把知识库里那份旧 PDF 文档删除掉",
        "连接我的 GitHub 账号并列出私有仓库",
        "把能力维度里系统设计的目标分调到 4.5、权重改成 25%",
    ]
    for q in pure_config_queries:
        dec = match_tier1_skill_trigger(q)
        assert dec is not None and dec.skill_id is None and dec.tier_used == "config_control_guard"
        flags = select_turn_tool_flags({"action": "explain"}, q)
        assert flags["include_config_tools"] is True, f"Expected config tools enabled for {q!r}"

    # Cooperative bridge: /profile & /jd activate skill directive AND retain config tools
    dec_prof = match_tier1_skill_trigger("帮我做一下背景与项目扫描，把简历和GitHub沉淀成项目档案和追问点")
    assert dec_prof is not None and dec_prof.skill_id == "profile"
    flags_prof = select_turn_tool_flags({"action": "project", "active_skills": ["profile"]}, "帮我扫描GitHub项目档案")
    assert flags_prof["include_project_import_tools"] is True
    assert flags_prof["include_config_tools"] is True


@pytest.mark.asyncio
async def test_ordinary_qa_fast_rejects_without_flash_llm_call(monkeypatch: pytest.MonkeyPatch):
    """Ordinary concept/applied Q&A must stay below VECTOR_GRAY_FLOOR when local ONNX is enabled."""
    pytest.importorskip("fastembed")
    from app.ai.rag.providers import reset_default_rag_providers

    monkeypatch.setenv("RAG_DISABLE_LOCAL_ONNX", "0")
    reset_default_rag_providers()
    try:
        clear_skill_trigger_cache()
        llm_called = False

        class _NoCallAdapter:
            async def complete_structured(self, *args, **kwargs):
                nonlocal llm_called
                llm_called = True
                raise AssertionError("Flash LLM must not be called for ordinary Q&A")

        fake_cfg = {"provider": "deepseek", "model": "deepseek-v4-flash", "base_url": "https://api.example.com/v1", "api_key": "k"}
        ordinary_queries = [
            "Explain vector retrieval",
            "What is a vector?",
            "解释一下 KV Cache。",
            "讲一下 RAG 召回评估指标。",
            "什么是注意力缩放因子？",
            "在线上高并发环境下，既要保证吞吐又要控制尾延迟，如何排查故障窗口并设计幂等恢复架构？",
            "请用两句话说说如何确定岗位最看重的能力。",
            "请完整讲清楚这三项服务的架构、交互、调用顺序和各自职责，再举一个有代表性的例子。",
            "One supplier can ship today but the batch is uninspected. What would you do first?",
        ]
        for q in ordinary_queries:
            dec = await resolve_nl_skill_trigger(
                q,
                flash_llm_config=fake_cfg,
                use_cache=False,
                adapter_factory=_NoCallAdapter,
            )
            assert dec.skill_id is None, f"Unexpected trigger on {q!r}: {dec}"
            assert dec.tier_used in ("vector_reject", "negative_guard"), f"Expected fast local reject on {q!r}, got {dec.tier_used}"
        assert llm_called is False
    finally:
        monkeypatch.undo()
        reset_default_rag_providers()



