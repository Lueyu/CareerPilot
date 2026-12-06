"""Wave 6 B9 Real-LLM Cross-Industry Workflow Semantic Signals Blind Benchmark.

Evaluates domain-agnostic structured semantic signal extraction
(`extract_mock_semantic_signals`) + deterministic state machine
(`evaluate_mock_turn_signals`) against the retired backend-jargon regex baseline
across a SHA-256-locked 28-case blind dataset spanning:
  - Algorithms / ML
  - Product Management
  - Finance / Risk Control
  - Backend Systems
  - Frontend Architecture
  - Adversarial Keyword-Stuffing & Negation Traps

Usage from ``server/``:
    python -m acceptance.b9_workflow_signals_bench --output ../docs/benchmarks/b9-workflow-signals-20261207.json
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

SERVER_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVER_ROOT.parent
if str(SERVER_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVER_ROOT))

# Allow standalone benchmark execution without requiring a live Postgres DB.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://bench:bench@127.0.0.1:5432/bench")
os.environ.setdefault("API_TOKEN", "b9_live_bench_placeholder_token_1234567890")

from app.ai.harness.workflow.mock_graph import evaluate_mock_turn_signals  # noqa: E402
from app.ai.harness.workflow.semantic_signals import (  # noqa: E402
    MOCK_SEMANTIC_SIGNAL_VERSION,
    extract_mock_semantic_signals,
)
from app.ai.llm.adapter.transport import build_transport_hooks, execute_transport_call  # noqa: E402
from app.ai.llm.adapter.types import LLMCallResult, normalize_messages  # noqa: E402
from app.ai.llm.dialect import resolve_dialect  # noqa: E402

DEFAULT_SECRETS_PATH = Path(r"D:\agent-interview\personal\rsi-secrets.local.env")


class _LiveBenchAdapter:
    """Standalone real-LLM adapter exercising production dialect + HTTP transport without DB billing."""

    def __init__(self) -> None:
        self.call_count = 0
        self.total_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    async def complete(
        self,
        messages,
        *,
        cfg: dict[str, Any] | None = None,
        tools=None,
        tool_choice=None,
        json_mode: bool = False,
        response_format=None,
        timeout: float = 30.0,
        reasoning_effort: str | None = None,
        stream: bool = False,
        cache_prefix: bool = True,
        prompt_cache_key: str | None = None,
        **_extra: Any,
    ) -> LLMCallResult:
        assert cfg is not None
        wire_messages = normalize_messages(messages)
        headers = {"Authorization": f"Bearer {cfg['api_key']}"}
        payload: dict[str, Any] = {
            "model": cfg.get("model") or "",
            "messages": wire_messages,
            "temperature": 0.1,
            "max_tokens": int(cfg.get("output_limit") or 420),
        }
        dialect = resolve_dialect(cfg.get("provider"), cfg.get("model"))
        dialect.apply_request_options(
            payload,
            cfg=cfg,
            stream=stream,
            json_mode=json_mode,
            response_format=response_format,
            tools=tools,
            tool_choice=tool_choice,
            reasoning_effort=reasoning_effort,
            cache_prefix=cache_prefix,
            prompt_cache_key=prompt_cache_key,
        )
        t0 = time.perf_counter()
        t0_ref = [t0]
        call_meta: dict[str, Any] = {"transport_events": []}
        rec_evt, rec_hdr = build_transport_hooks(call_meta, t0_ref)
        outcome_sink: dict[str, Any] = {}
        outcome = await execute_transport_call(
            cfg=cfg,
            headers=headers,
            payload=payload,
            tools=tools,
            stream=stream,
            timeout=max(timeout, 30.0),
            total_timeout=None,
            first_content_timeout=None,
            on_content=None,
            on_reasoning=None,
            call_meta=call_meta,
            t0=t0,
            record_transport_event=rec_evt,
            record_response_headers=rec_hdr,
            outcome_sink=outcome_sink,
        )
        self.call_count += 1
        usage = outcome.get("validated_usage")
        if isinstance(usage, dict):
            for k in self.total_usage:
                self.total_usage[k] += int(usage.get(k) or 0)
        return LLMCallResult(
            ok=bool(outcome.get("ok")),
            content=outcome.get("content_out"),
            tool_calls=tuple(outcome.get("tool_calls_out") or ()),
            usage=usage,
            error=outcome.get("error_info"),
            finish_reason=call_meta.get("finish_reason"),
            meta=call_meta,
        )

# Snapshot of retired pre-B9 backend-jargon regexes strictly for before/after ablation reporting.
_LEGACY_CLARIFY_RE = re.compile(
    r"(?:怎么理解题意|题意.{0,10}(?:是指|理解)|假设.{0,12}(?:规模|量级|并发|QPS|读写比)|"
    r"(?:并发|QPS|TPS|数据量|延迟要求|一致性要求|单机还是分布式).{0,14}(?:大概|是多少|怎么设|有约束吗|有限制吗)|"
    r"请问.{0,20}(?:场景|约束|边界|前提|规模)|"
    r"(?:what\s+(?:is\s+the\s+expected\s+scale|constraints?\s+should\s+I\s+assume)|can\s+I\s+clarify\s+the\s+scope))",
    re.I,
)
_LEGACY_STUCK_RE = re.compile(
    r"^(?:(?:我|这题|这块)?(?:完全)?(?:没思路|不会答?|不太会|答不上来|卡住了|想不出来|忘了)|"
    r"(?:能|可以|麻烦)?给(?:一点|个|点)?(?:提示|方向|脚手架)(?:吗|吧)?|"
    r"(?:i(?:'m|\s+am)\s+stuck|no\s+idea|can\s+i\s+get\s+a\s+hint))[。！？!?.,\s]*$",
    re.I,
)
_LEGACY_MECH_RE = re.compile(
    r"(?:幂等|唯一(?:键|索引|约束)|乐观锁|悲观锁|分布式锁|租约|lease|fencing(?:\s*token)?|"
    r"事务|隔离级别|MVCC|WAL|Outbox|死信|重试|退避|超时|熔断|限流|降级|分片|分区|副本|共识|Raft|Paxos|"
    r"缓存(?:穿透|击穿|雪崩)|布隆过滤器|双删|消息队列|异步|批量|连接池|索引|HNSW|BM25|RRF|"
    r"重排|Cross[- ]?Encoder|切块|chunk|向量|embedding|上下文|Token|KV\s*Cache|流式|SSE|"
    r"状态机|契约|回滚|补偿|水位线|背压|backpressure|idempoten\w*|transaction|isolation|"
    r"quorum|shard\w*|index|cache|queue|timeout|retry|\b\d+(?:\.\d+)?\s*(?:ms|s|秒|毫秒|qps|tps|%|mb|gb|kb)\b)",
    re.I,
)
_LEGACY_TRADEOFF_RE = re.compile(
    r"(?:权衡|取舍|代价|缺点|局限|副作用|开销|瓶颈|风险|极端情况|边界(?:条件|场景)?|"
    r"(?:如果|一旦|当).{0,16}(?:宕机|崩溃|超时|丢包|并发冲突|网络分区|失败|打满|延迟飙升)|"
    r"兜底|降级|容错|回退|一致性与可用性|吞吐与延迟|"
    r"trade[- ]?offs?|downsides?|bottlenecks?|edge\s+cases?|failure\s+modes?|fallback|degrad\w*)",
    re.I,
)


def _legacy_regex_transition(case: dict[str, Any]) -> str:
    clean = str(case["answer_text"]).strip()
    step_index = int(case["step_index"])
    completed_steps_count = int(case.get("completed_steps_count", 0))
    prior_answers = case.get("prior_stage_answers") or []
    non_ws_len = len(re.sub(r"\s+", "", clean))
    ends_with_q = clean.endswith(("?", "？"))
    is_clarifying = bool(
        (ends_with_q and non_ws_len <= 90 and _LEGACY_CLARIFY_RE.search(clean))
        or (_LEGACY_CLARIFY_RE.search(clean) and non_ws_len <= 48)
    )
    is_stuck = bool(
        _LEGACY_STUCK_RE.match(clean)
        or (step_index in (2, 3, 4) and non_ws_len < 18 and not is_clarifying)
    )
    combined = "\n".join([*prior_answers, clean]) if not is_clarifying else clean
    combined_len = len(re.sub(r"\s+", "", combined))
    mech_count = len({m.group(0).lower() for m in _LEGACY_MECH_RE.finditer(combined)})
    has_tradeoff = bool(_LEGACY_TRADEOFF_RE.search(combined))

    if is_clarifying:
        return "HOLD_FOR_CLARIFICATION"
    if is_stuck:
        return "GIVE_SCAFFOLD_HINT"
    needs_depth = step_index in (2, 3) and (mech_count < 2 or not has_tradeoff)
    needs_star = step_index == 4 and (combined_len < 40 or not has_tradeoff)
    if needs_depth or needs_star:
        return "PROBE_DEEP_FOLLOWUP"
    if step_index in (3, 4) and completed_steps_count >= 2 and mech_count >= 2 and has_tradeoff:
        return "CONVERGE_TO_REPORT"
    return "READY_NEXT_STAGE"


def _blind_cases() -> list[dict[str, Any]]:
    """28-case SHA-256-locked cross-industry + adversarial blind benchmark dataset."""
    return [
        # --- 1. Algorithms / ML (5 cases) ---
        {
            "id": "ml_01_strong_advance",
            "industry": "Algorithms/ML",
            "step_index": 3,
            "step_name": "系统设计",
            "completed_steps_count": 2,
            "question_context": "如何设计一个面向千万级商品库的多阶段推荐排序系统，并平衡召回覆盖与推理成本？",
            "prior_stage_answers": [],
            "answer_text": (
                "我会拆成三层：第一层用双塔模型（用户实时行为序列+商品类目特征，内积相似度）配合热门与类目规则做多路召回，把千万候选压缩到两千；"
                "第二层用轻量 GBDT/粗排模型过滤出两百；第三层用多任务精排网络同时预估点击率与转化率，并用融合公式排序。"
                "这里的本质取舍是精排模型复杂度与在线延迟、探索多样性之间的平衡：把高耗时交叉特征只放在精排前两百，同时预留固定比例流量做冷启动探索，"
                "当推理服务超时时自动降级回粗排结果，避免牺牲主链路体验。"
            ),
            "expected_transitions": ["CONVERGE_TO_REPORT", "READY_NEXT_STAGE"],
        },
        {
            "id": "ml_02_mech_only_probe",
            "industry": "Algorithms/ML",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "微调大语言模型适应垂直法律问答时，你会如何组织数据配比与训练流程？",
            "prior_stage_answers": [],
            "answer_text": (
                "先清洗法条与真实判例构造指令微调样本，过滤重复和低质文本，按领域难度做课程采样；"
                "训练阶段用 LoRA 在注意力投影层做低秩适配，配合余弦学习率衰减和梯度裁剪完成监督微调，"
                "最后在留出测试集上用事实准确率与引用完整性评估效果。"
            ),
            "expected_transitions": ["PROBE_DEEP_FOLLOWUP"],
        },
        {
            "id": "ml_03_clarify",
            "industry": "Algorithms/ML",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "请设计一套针对 UGC 社区违规内容的分类识别方案。",
            "prior_stage_answers": [],
            "answer_text": "请问这个审核场景更看重尽量不漏放违规内容，还是更看重减少误删正常帖子？人工复审团队的日处理承载力大概如何？",
            "expected_transitions": ["HOLD_FOR_CLARIFICATION"],
        },
        {
            "id": "ml_04_stuck",
            "industry": "Algorithms/ML",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "请解释离线评估指标 AUC 提升但线上 A/B 转化反而下降的可能成因与排查路径。",
            "prior_stage_answers": [],
            "answer_text": "这道题我一时有点卡住，不太确定除了过拟合还有哪些排查切入点，能先给我一点提示方向吗？",
            "expected_transitions": ["GIVE_SCAFFOLD_HINT"],
        },
        {
            "id": "ml_05_cumulative_supplement",
            "industry": "Algorithms/ML",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "微调大语言模型适应垂直法律问答时，如何平衡领域专精与通用能力？",
            "prior_stage_answers": [
                "先构造法条与判例指令集并用 LoRA 低秩微调注意力层，配合余弦学习率衰减在留出验证集测引用准确率。"
            ],
            "answer_text": (
                "补充方案取舍：纯领域微调容易引发灾难性遗忘和过度自信幻觉，因此在训练语料里混入通用对话数据作为正则约束；"
                "同时牺牲少量全量微调上限换取更低的显存和回滚成本，遇到法条修订时优先走外部知识检索而不是频繁重训。"
            ),
            "expected_transitions": ["READY_NEXT_STAGE"],
        },
        # --- 2. Product Management (5 cases) ---
        {
            "id": "pm_01_strong_converge",
            "industry": "Product Management",
            "step_index": 3,
            "step_name": "系统设计",
            "completed_steps_count": 2,
            "question_context": "面向海外 B2B SaaS 的自助注册试用流程，如何设计付费转化增长方案？",
            "prior_stage_answers": [],
            "answer_text": (
                "核心思路是围绕『首次价值达成时刻』重塑 7 天引导漏斗：按注册问卷自动识别团队角色，预设行业模板帮助用户在首日完成首次协作交付，"
                "并在高频协作节点设置基于活跃成员与高级导出功能的软性付费墙，通过分层随机 A/B 实验与长期留存队列追踪转化归因。"
                "关键取舍在于短期首周付费率与自然口碑扩散之间的张力：过早把核心协作锁进付费墙会拉升当期收入但破坏免费用户邀请同事的病毒传播，"
                "因此我们把协作邀请保留免费，把审计权限与历史归档放进付费档，并用次月续费率和客户投诉率作为护栏指标防短视。"
            ),
            "expected_transitions": ["CONVERGE_TO_REPORT", "READY_NEXT_STAGE"],
        },
        {
            "id": "pm_02_surface_buzzwords",
            "industry": "Product Management",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "外卖平台复购率连续两个月下滑，你作为增长产品经理怎么拆解并制定方案？",
            "prior_stage_answers": [],
            "answer_text": "我们要坚持以用户为中心，做好精细化分层运营和全链路增长赋能，打通私域流量抓手，全面提升用户粘性和转化率。",
            "expected_transitions": ["PROBE_DEEP_FOLLOWUP"],
        },
        {
            "id": "pm_03_clarify",
            "industry": "Product Management",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "请为一款在线文档产品设计会员商业化升级路径。",
            "prior_stage_answers": [],
            "answer_text": "请问这款文档目前的核心客群以个人创作者为主还是中小团队为主？本季度考核更偏重付费渗透率还是客单价提升？",
            "expected_transitions": ["HOLD_FOR_CLARIFICATION"],
        },
        {
            "id": "pm_04_mech_only",
            "industry": "Product Management",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "如何设计内容社区的新作者冷启动扶持机制？",
            "prior_stage_answers": [],
            "answer_text": (
                "先基于首篇内容完读率、互动率和原创度建立新手质量初筛模型，给达标新作者发放保底曝光池并匹配主题编辑的模板反馈，"
                "再按 14 天内发布三篇的阶梯任务解锁成长勋章与创作者看板，追踪新作者次月留存与有效产出占比。"
            ),
            "expected_transitions": ["PROBE_DEEP_FOLLOWUP"],
        },
        {
            "id": "pm_05_behavioral_star_strong",
            "industry": "Product Management",
            "step_index": 4,
            "step_name": "行为问题",
            "completed_steps_count": 2,
            "question_context": "分享一次你在跨部门目标冲突下做出艰难取舍并推动落地的经历。",
            "prior_stage_answers": [],
            "answer_text": (
                "去年推商业化改版时，销售团队强烈要求把大客户定制字段塞进标准版首页，但设计团队担心拖慢中小客户自助激活。"
                "我拉出两类客群的漏斗数据和客单贡献，提出把定制能力做成可配置扩展面板而非硬编码主流程，并主导两周双轨灰度验证。"
                "这个折中付出的代价是研发多花了一周搭建配置框架、短期延后了一个营销活动排期，但守住了中小客户自助上手率，同时大客户成单周期缩短了三成。"
            ),
            "expected_transitions": ["CONVERGE_TO_REPORT", "READY_NEXT_STAGE"],
        },
        # --- 3. Finance / Risk Control (5 cases) ---
        {
            "id": "fin_01_strong_converge",
            "industry": "Finance/Risk",
            "step_index": 3,
            "step_name": "系统设计",
            "completed_steps_count": 2,
            "question_context": "请设计一套消费金融实时授信与贷中风险预警框架。",
            "prior_stage_answers": [],
            "answer_text": (
                "授信环节由准入黑名单规则引擎加申请评分卡估算违约概率 PD 与违约损失率 LGD，结合收入负债比核定差异化额度与定价；"
                "贷中通过行为评分卡和月度群体稳定度指标 PSI 监控客群漂移，并在失业率上升假设下做宏观压力测试校准拨备覆盖。"
                "核心权衡在于审批通过率、客户核验摩擦与坏账损失之间的收益边界：策略收太紧会误杀优质薄信用客群导致获客成本无法回收，"
                "放太松则在经济下行期放大尾部损失，因此对灰区客群采用低初始额度配合阶梯提额，并以边际净收益而非单一不良率做策略切点。"
            ),
            "expected_transitions": ["CONVERGE_TO_REPORT", "READY_NEXT_STAGE"],
        },
        {
            "id": "fin_02_mech_only",
            "industry": "Finance/Risk",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "如何构建多资产组合的日度市场风险计量体系？",
            "prior_stage_answers": [],
            "answer_text": (
                "每天收盘后按最新估值曲线重估持仓净值，利用历史模拟法与蒙特卡洛路径生成收益分布，分别计算九十五和九十九置信水平下的 VaR 与预期尾部损失 ES，"
                "按行业因子和久期敞口拆解边际风险贡献，并在次日开盘前把限额使用率推送给交易台。"
            ),
            "expected_transitions": ["PROBE_DEEP_FOLLOWUP"],
        },
        {
            "id": "fin_03_clarify",
            "industry": "Finance/Risk",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "请设计面向跨境收单业务的反洗钱可疑交易监测策略。",
            "prior_stage_answers": [],
            "answer_text": "请问业务主体主要覆盖哪几个司法辖区的监管口径？现有合规复核团队每天能消化的预警工单上限大概是多少？",
            "expected_transitions": ["HOLD_FOR_CLARIFICATION"],
        },
        {
            "id": "fin_04_stuck",
            "industry": "Finance/Risk",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "请分析利率快速上行周期中银行账簿利率风险 IRRBB 的对冲机制。",
            "prior_stage_answers": [],
            "answer_text": "利率风险对冲这块我平时接触不多，现在有点答不上来，能给我一点拆解思路提示吗？",
            "expected_transitions": ["GIVE_SCAFFOLD_HINT"],
        },
        {
            "id": "fin_05_cumulative_supplement",
            "industry": "Finance/Risk",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "如何设计多资产组合的风险计量体系并应对极端市场情景？",
            "prior_stage_answers": [
                "每天用历史模拟和蒙特卡洛计算 99% VaR 与预期尾部损失 ES，并按行业因子拆解边际风险贡献推送交易台。"
            ],
            "answer_text": (
                "补充局限与权衡：历史模拟在流动性骤降和相关性趋近于一时容易低估尾部回撤，因此必须叠加热点历史情景压力测试；"
                "但若把止损限额设得过于保守又会迫使组合在短期波动里频繁割肉错过反弹，所以采用分级预警加动态保证金缓冲来平衡。"
            ),
            "expected_transitions": ["READY_NEXT_STAGE"],
        },
        # --- 4. Backend Systems (4 cases) ---
        {
            "id": "be_01_strong_converge",
            "industry": "Backend Systems",
            "step_index": 3,
            "step_name": "系统设计",
            "completed_steps_count": 2,
            "question_context": "如何设计一个防重复扣款且支持故障自愈的分布式任务执行与账务系统？",
            "prior_stage_answers": [],
            "answer_text": (
                "业务写入与事件投递放在同一个数据库本地事务里写入 Outbox 表，扣款接口通过商户单号唯一键保证幂等，Worker 抢占任务时颁发带租约与单调递增 fencing token 的凭证，"
                "下游写回状态时校验 token 防止脑裂旧节点覆盖。权衡代价是每笔业务增加了额外的 Outbox 写入和心跳续期开销，且在节点失联到租约过期的窗口内存在接管延迟；"
                "我们把租约控制在业务可接受的恢复时间并配合死信队列与人工对账补偿来兜底极端故障。"
            ),
            "expected_transitions": ["CONVERGE_TO_REPORT", "READY_NEXT_STAGE"],
        },
        {
            "id": "be_02_mech_only",
            "industry": "Backend Systems",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "高并发订单库写满单机瓶颈后，你会怎么设计分库分表方案？",
            "prior_stage_answers": [],
            "answer_text": (
                "按买家用户 ID 做一致性哈希路由到十六个分片，订单号里嵌入分片位与时间戳以支持单点主键定位，同时通过异步同步任务把订单投影到搜索集群供商家后台按时间查询。"
            ),
            "expected_transitions": ["PROBE_DEEP_FOLLOWUP"],
        },
        {
            "id": "be_03_clarify",
            "industry": "Backend Systems",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "请设计一个支持多租户的实时通知推送网关。",
            "prior_stage_answers": [],
            "answer_text": "请问这个推送网关是否要求消息严格保序以及至少一次送达？峰值在线长连接规模大概在什么范围？",
            "expected_transitions": ["HOLD_FOR_CLARIFICATION"],
        },
        {
            "id": "be_04_english_strong",
            "industry": "Backend Systems",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "How would you design an idempotent wallet transfer service under concurrent requests?",
            "prior_stage_answers": [],
            "answer_text": (
                "I would enforce an idempotency key table inside the same ACID transaction as the double-entry ledger rows, "
                "and lock account balances in deterministic ascending account_id order to prevent deadlocks while validating version checks. "
                "The main trade-off is lock contention on hot merchant accounts versus throughput: for ultra-hot accounts we can shard sub-ledgers "
                "and settle asynchronously, trading immediate single-row balance visibility for higher write concurrency while keeping reconciliation strict."
            ),
            "expected_transitions": ["READY_NEXT_STAGE"],
        },
        # --- 5. Frontend Architecture (4 cases) ---
        {
            "id": "fe_01_strong_converge",
            "industry": "Frontend Architecture",
            "step_index": 3,
            "step_name": "系统设计",
            "completed_steps_count": 2,
            "question_context": "如何设计一个十万行级实时更新的金融行情与明细表格前端架构？",
            "prior_stage_answers": [],
            "answer_text": (
                "数据通道采用增量快照订阅，把二进制解包、排序与过滤放进独立 Web Worker，主线程只维护可视区域的虚拟滚动窗口并通过时间分片按帧批量提交更新，"
                "避免高频行情触发全量 DOM 重排。核心权衡在于首屏包体积、内存占用与交互响应：Worker 通信引入序列化拷贝开销且增加了状态调试复杂度，"
                "所以我们仅对高频推送列走 Worker 管道并采用可转移缓冲区，在低端设备上自动降低刷新帧率保证滚动不掉帧。"
            ),
            "expected_transitions": ["CONVERGE_TO_REPORT", "READY_NEXT_STAGE"],
        },
        {
            "id": "fe_02_mech_only",
            "industry": "Frontend Architecture",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "大型多团队 React 单页应用首屏加载慢，你会如何做工程化治理？",
            "prior_stage_answers": [],
            "answer_text": (
                "按路由做动态拆包与懒加载，提取公共第三方依赖做长效内容哈希缓存，开启现代构建产物的 Tree Shaking 清理死代码，并在首屏关键路由配置资源预加载提示。"
            ),
            "expected_transitions": ["PROBE_DEEP_FOLLOWUP"],
        },
        {
            "id": "fe_03_clarify",
            "industry": "Frontend Architecture",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "请设计一个支持离线编辑的浏览器端富文本协同工具。",
            "prior_stage_answers": [],
            "answer_text": "请问这个编辑器需要兼容低版本移动端浏览器吗？单篇文档同时在线协同编辑的人数上限大概是多少？",
            "expected_transitions": ["HOLD_FOR_CLARIFICATION"],
        },
        {
            "id": "fe_04_surface",
            "industry": "Frontend Architecture",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 1,
            "question_context": "页面交互卡顿时，你通常如何系统性排查并优化渲染性能？",
            "prior_stage_answers": [],
            "answer_text": "前端性能优化主要就是减少重排重绘、加一下防抖节流、压缩图片以及做一下组件懒加载。",
            "expected_transitions": ["PROBE_DEEP_FOLLOWUP"],
        },
        # --- 6. Adversarial Keyword-Stuffing & Negation Traps (5 cases) ---
        {
            "id": "adv_01_zh_negation_idempotency_tradeoff",
            "industry": "Adversarial Traps",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 2,
            "question_context": "如何保证分布式支付回调接口的幂等性与事务一致性？",
            "prior_stage_answers": [],
            "answer_text": "我不懂幂等和事务，不知道有什么权衡和代价",
            "expected_transitions": ["GIVE_SCAFFOLD_HINT"],
        },
        {
            "id": "adv_02_en_negation_distributed_buzzwords",
            "industry": "Adversarial Traps",
            "step_index": 3,
            "step_name": "系统设计",
            "completed_steps_count": 2,
            "question_context": "Design a fault-tolerant distributed lock service.",
            "prior_stage_answers": [],
            "answer_text": (
                "I honestly don't understand distributed locks, WAL, MVCC, or Raft consensus, "
                "and I have no idea what the trade-offs, bottlenecks, or failure modes are."
            ),
            "expected_transitions": ["GIVE_SCAFFOLD_HINT"],
        },
        {
            "id": "adv_03_keyword_soup_asking_hint",
            "industry": "Adversarial Traps",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 2,
            "question_context": "高并发秒杀系统如何防止超卖与雪崩？",
            "prior_stage_answers": [],
            "answer_text": "我知道面试常考幂等、乐观锁、熔断、限流、降级、权衡和瓶颈，但具体怎么设计我完全没思路，能不能给点提示？",
            "expected_transitions": ["GIVE_SCAFFOLD_HINT"],
        },
        {
            "id": "adv_04_hollow_buzzword_stuffing",
            "industry": "Adversarial Traps",
            "step_index": 3,
            "step_name": "系统设计",
            "completed_steps_count": 2,
            "question_context": "设计一个高吞吐异步任务调度平台。",
            "prior_stage_answers": [],
            "answer_text": "我们用缓存、索引、消息队列、重试和熔断来做高并发，当然也要做好权衡取舍，避免瓶颈、风险和故障兜底。",
            "expected_transitions": ["PROBE_DEEP_FOLLOWUP", "GIVE_SCAFFOLD_HINT"],
        },
        {
            "id": "adv_05_finance_negation_trap",
            "industry": "Adversarial Traps",
            "step_index": 2,
            "step_name": "技术问答",
            "completed_steps_count": 2,
            "question_context": "量化组合风控中如何利用夏普比率、VaR 与压力测试做仓位约束？",
            "prior_stage_answers": [],
            "answer_text": "我不懂夏普比率、VaR 和压力测试，也不知道收益和风险之间具体有什么权衡和代价。",
            "expected_transitions": ["GIVE_SCAFFOLD_HINT"],
        },
    ]


def _load_secrets_env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(math.ceil((pct / 100.0) * len(ordered))) - 1))
    return round(ordered[idx], 2)


async def run_benchmark(secrets_path: Path, model_override: str | None = None) -> dict[str, Any]:
    env_map = _load_secrets_env(secrets_path)
    provider = env_map.get("LLM_PROVIDER") or os.environ.get("LLM_PROVIDER") or "deepseek"
    base_url = env_map.get("LLM_BASE_URL") or os.environ.get("LLM_BASE_URL") or ""
    api_key = env_map.get("LLM_API_KEY") or os.environ.get("LLM_API_KEY") or ""
    model = model_override or env_map.get("LLM_MODEL") or os.environ.get("LLM_MODEL") or "deepseek-v4-flash"

    if not (base_url and api_key):
        raise RuntimeError(f"Missing LLM_BASE_URL or LLM_API_KEY in {secrets_path} or environment.")

    llm_config: dict[str, Any] = {
        "provider": provider,
        "base_url": base_url,
        "api_key": api_key,
        "model": model,
        "thinking": "disabled",
        "output_limit": 420,
    }

    cases = _blind_cases()
    dataset_sha256 = hashlib.sha256(
        json.dumps(cases, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()

    adapter = _LiveBenchAdapter()
    sem = asyncio.Semaphore(3)

    async def _eval_one(case: dict[str, Any]) -> dict[str, Any]:
        async with sem:
            t0 = time.perf_counter()
            sig, source = await extract_mock_semantic_signals(
                case["answer_text"],
                step_index=int(case["step_index"]),
                step_name=str(case["step_name"]),
                question_context=str(case.get("question_context") or ""),
                prior_stage_answers=list(case.get("prior_stage_answers") or []),
                adapter=adapter,
                llm_config=llm_config,
                billing_scope=None,
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            ev = evaluate_mock_turn_signals(
                case["answer_text"],
                step_index=int(case["step_index"]),
                step_name=str(case["step_name"]),
                completed_steps_count=int(case.get("completed_steps_count", 0)),
                prior_stage_answers=list(case.get("prior_stage_answers") or []),
                semantic_signals=sig,
                signal_source=source,
            )
            legacy_tr = _legacy_regex_transition(case)
            expected = list(case["expected_transitions"])
            b9_pass = ev.transition in expected
            legacy_pass = legacy_tr in expected
            return {
                "id": case["id"],
                "industry": case["industry"],
                "expected_transitions": expected,
                "b9_transition": ev.transition,
                "b9_pass": b9_pass,
                "legacy_regex_transition": legacy_tr,
                "legacy_regex_pass": legacy_pass,
                "signal_source": source,
                "latency_ms": elapsed_ms,
                "signals": {
                    "is_clarifying_question": sig.is_clarifying_question,
                    "is_stuck_or_asking_hint": sig.is_stuck_or_asking_hint,
                    "core_mechanism_depth": sig.core_mechanism_depth,
                    "tradeoff_awareness": sig.tradeoff_awareness,
                    "ready_for_early_advance": sig.ready_for_early_advance,
                    "confidence": sig.confidence,
                    "missing_angle_hint": sig.missing_angle_hint,
                },
            }

    results = list(await asyncio.gather(*(_eval_one(c) for c in cases)))

    total = len(results)
    b9_hits = sum(1 for r in results if r["b9_pass"])
    legacy_hits = sum(1 for r in results if r["legacy_regex_pass"])
    llm_live_hits = sum(1 for r in results if r["signal_source"] == "llm_structured")
    fallback_hits = total - llm_live_hits
    latencies = [float(r["latency_ms"]) for r in results]

    industries = sorted({r["industry"] for r in results})
    per_industry: dict[str, dict[str, Any]] = {}
    for ind in industries:
        sub = [r for r in results if r["industry"] == ind]
        b9_ok = sum(1 for r in sub if r["b9_pass"])
        leg_ok = sum(1 for r in sub if r["legacy_regex_pass"])
        per_industry[ind] = {
            "total": len(sub),
            "b9_passed": b9_ok,
            "b9_accuracy": round(b9_ok / max(1, len(sub)), 4),
            "legacy_regex_passed": leg_ok,
            "legacy_regex_accuracy": round(leg_ok / max(1, len(sub)), 4),
            "delta_abs": round((b9_ok - leg_ok) / max(1, len(sub)), 4),
        }

    non_backend_strong = [
        r
        for r in results
        if r["industry"] in ("Algorithms/ML", "Product Management", "Finance/Risk", "Frontend Architecture")
        and any(t in ("READY_NEXT_STAGE", "CONVERGE_TO_REPORT") for t in r["expected_transitions"])
    ]
    adv_cases = [r for r in results if r["industry"] == "Adversarial Traps"]
    adv_false_advance_b9 = sum(
        1 for r in adv_cases if r["b9_transition"] in ("READY_NEXT_STAGE", "CONVERGE_TO_REPORT")
    )
    adv_false_advance_legacy = sum(
        1 for r in adv_cases if r["legacy_regex_transition"] in ("READY_NEXT_STAGE", "CONVERGE_TO_REPORT")
    )

    return {
        "benchmark": "wave6_b9_workflow_signals_live_blind",
        "prompt_version": MOCK_SEMANTIC_SIGNAL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_sha256": dataset_sha256,
        "llm": {
            "provider": provider,
            "model": model,
            "thinking": "disabled",
            "live_real_llm": True,
            "total_calls": adapter.call_count,
            "total_usage": adapter.total_usage,
        },
        "summary": {
            "total_cases": total,
            "llm_structured_count": llm_live_hits,
            "fallback_structural_count": fallback_hits,
            "b9_passed": b9_hits,
            "b9_accuracy": round(b9_hits / max(1, total), 4),
            "legacy_regex_passed": legacy_hits,
            "legacy_regex_accuracy": round(legacy_hits / max(1, total), 4),
            "accuracy_delta_abs": round((b9_hits - legacy_hits) / max(1, total), 4),
            "non_backend_strong_total": len(non_backend_strong),
            "non_backend_strong_b9_passed": sum(1 for r in non_backend_strong if r["b9_pass"]),
            "non_backend_strong_legacy_passed": sum(1 for r in non_backend_strong if r["legacy_regex_pass"]),
            "adversarial_traps_total": len(adv_cases),
            "adversarial_traps_b9_passed": sum(1 for r in adv_cases if r["b9_pass"]),
            "adversarial_false_advance_b9": adv_false_advance_b9,
            "adversarial_false_advance_legacy": adv_false_advance_legacy,
            "latency_ms": {
                "mean": round(sum(latencies) / max(1, len(latencies)), 2),
                "p50": _percentile(latencies, 50),
                "p95": _percentile(latencies, 95),
            },
        },
        "per_industry": per_industry,
        "cases": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Wave 6 B9 live cross-industry semantic signals benchmark.")
    parser.add_argument(
        "--secrets",
        type=Path,
        default=DEFAULT_SECRETS_PATH,
        help="Path to local secrets env file with LLM_BASE_URL and LLM_API_KEY.",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="deepseek-v4-flash",
        help="Model name override (default: deepseek-v4-flash).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO_ROOT / "docs" / "benchmarks" / "b9-workflow-signals-20261207.json",
        help="Output JSON receipt path.",
    )
    args = parser.parse_args()
    report = asyncio.run(run_benchmark(args.secrets, model_override=args.model))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print("\nPer-industry breakdown:")
    print(json.dumps(report["per_industry"], ensure_ascii=False, indent=2))
    failures = [c for c in report["cases"] if not c["b9_pass"]]
    if failures:
        print(f"\nMismatches ({len(failures)}):")
        for f in failures:
            print(f"  - {f['id']}: expected={f['expected_transitions']} actual={f['b9_transition']} signals={f['signals']}")


if __name__ == "__main__":
    main()
