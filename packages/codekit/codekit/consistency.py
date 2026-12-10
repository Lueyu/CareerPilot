"""Cross-consistency contradiction detector comparing resume/stated claims vs observed code evidence."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import re
from typing import Any

_HIGH_QPS_RE = re.compile(
    r"(?:\b\d+(?:\.\d+)?\s*[kKwWmM万千]?\s*(?:qps|rps|tps|并发)\b|\d+\s*[万千亿]\s*(?:qps|rps|并发|级|日活|dau)|高并发|海量数据|分布式集群)",
    re.I,
)
_SINGLE_NODE_RE = re.compile(r"\b(?:sqlite3?|single[-_ ]node|prototype|in[-_ ]memory)\b|单机|原型", re.I)
_K8S_RE = re.compile(r"\b(?:kubernetes|k8s|helm|istio|eks|gke|ack)\b", re.I)
_REDIS_RE = re.compile(r"\b(?:redis|memcached|dragonfly|redis集群)\b", re.I)
_KAFKA_RE = re.compile(r"\b(?:kafka|rocketmq|rabbitmq|pulsar)\b", re.I)
_TEST_CLAIM_RE = re.compile(r"(?:完整单测|高测试覆盖|自动化测试流水线|ci/cd|100%\s*test|full test coverage)", re.I)
_SOLE_OWNER_RE = re.compile(r"(?:独立完成|一人从\s*0\s*到\s*1|全部代码由本人编写|sole author|100%\s*ownership)", re.I)


def _normalize_statements(items: Sequence[str | Mapping[str, Any]] | None) -> list[str]:
    out: list[str] = []
    for item in items or ():
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        elif isinstance(item, Mapping):
            text = str(item.get("text") or item.get("claim") or item.get("content") or "").strip()
            if text:
                out.append(text)
    return out


def detect_contradictions(
    *,
    resume_claims_or_statements: Sequence[str | Mapping[str, Any]] | None,
    claims: Sequence[Mapping[str, Any]],
    index_stats: Mapping[str, Any] | None = None,
    authorship: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Detect verifiable contradictions between resume/stated claims and code/repo evidence."""
    statements = _normalize_statements(resume_claims_or_statements)
    if not statements:
        return []

    stats = dict(index_stats or {})
    paths = [str(p).lower() for p in (stats.get("indexed_paths") or ())]
    evidence_text = " ".join(f"{c.get('title', '')} {c.get('text', '')}" for c in claims if c.get("citations")).lower()
    combined_code = f"{evidence_text} {' '.join(paths)}"

    has_k8s = bool(stats.get("has_k8s")) or any(k in combined_code for k in ("k8s", "kubernetes", "helm"))
    has_redis = bool(stats.get("has_redis")) or ("redis" in combined_code)
    has_mq = bool(stats.get("has_mq")) or any(k in combined_code for k in ("kafka", "rabbitmq", "rocketmq"))
    test_count = stats.get("test_file_count")
    if test_count is None and paths:
        test_count = sum(1 for p in paths if "/test" in f"/{p}" or p.startswith("test"))

    risks: list[dict[str, Any]] = []
    for stmt in statements:
        if _HIGH_QPS_RE.search(stmt) and (_SINGLE_NODE_RE.search(evidence_text) or (paths and not has_redis and not has_mq)):
            risks.append(
                {
                    "kind": "scale_vs_prototype_mismatch",
                    "severity": "high",
                    "summary": f"陈述规模指标与代码架构不匹配：{stmt[:120]}",
                    "resume_or_stated": stmt[:400],
                    "code_evidence": "当前代码证据显示为单机/SQLite/同步原型，且未见分布式缓存或消息队列削峰证据",
                    "advice": "如实区分当前原型实现与生产目标/压测边界，明确说明实测并发基线及后续水平扩展改造方案。",
                    "provenance": "repository_observation",
                }
            )
        if _K8S_RE.search(stmt) and not has_k8s and (paths or evidence_text):
            risks.append(
                {
                    "kind": "missing_orchestration_evidence",
                    "severity": "medium",
                    "summary": "陈述包含 Kubernetes/云原生编排，但仓库内未见 K8s/Helm 部署清单",
                    "resume_or_stated": stmt[:400],
                    "code_evidence": "已索引文件路径与观察结论中未出现 k8s/helm/deployment 配置",
                    "advice": "若编排配置位于独立运维仓库，请在面试前明确交代仓库边界与实际参与范围，避免被误判为虚构经历。",
                    "provenance": "repository_observation",
                }
            )
        if _REDIS_RE.search(stmt) and not has_redis and (paths or evidence_text):
            risks.append(
                {
                    "kind": "missing_cache_evidence",
                    "severity": "medium",
                    "summary": "陈述使用了 Redis 缓存或分布式状态，但代码未观察到 Redis 集成",
                    "resume_or_stated": stmt[:400],
                    "code_evidence": "已读源码与文件目录中未见 redis 客户端调用或依赖",
                    "advice": "核对是否使用了内存缓存/本地存储替代，或者属于未合并分支，面试前统一口径。",
                    "provenance": "repository_observation",
                }
            )
        if _KAFKA_RE.search(stmt) and not has_mq and (paths or evidence_text):
            risks.append(
                {
                    "kind": "missing_mq_evidence",
                    "severity": "medium",
                    "summary": "陈述使用了消息队列中间件，但当前代码证据未包含对应 MQ 集成",
                    "resume_or_stated": stmt[:400],
                    "code_evidence": "已读源码与路径中未发现 Kafka/RabbitMQ/RocketMQ 客户端或配置",
                    "advice": "若异步解耦由数据库 Outbox/本地队列替代，应如实讲解当前实现取舍而非套用 MQ 术语。",
                    "provenance": "repository_observation",
                }
            )
        if _TEST_CLAIM_RE.search(stmt) and test_count == 0:
            risks.append(
                {
                    "kind": "missing_test_evidence",
                    "severity": "medium",
                    "summary": "陈述强调高测试覆盖或自动化流水线，但仓库中未发现测试文件",
                    "resume_or_stated": stmt[:400],
                    "code_evidence": "indexed test_file_count = 0",
                    "advice": "补充关键单元测试后再写入简历，或如实描述当时采用的手工回归方式及缺陷。",
                    "provenance": "repository_observation",
                }
            )
        if _SOLE_OWNER_RE.search(stmt) and authorship and authorship.get("available"):
            share = authorship.get("commit_share")
            if isinstance(share, (int, float)) and authorship.get("total_commits", 0) >= 2 and share < 0.4:
                risks.append(
                    {
                        "kind": "ownership_share_mismatch",
                        "severity": "high",
                        "summary": f"个人陈述独立负责全部实现，但 Git 提交统计占比仅 {round(share * 100)}%",
                        "resume_or_stated": stmt[:400],
                        "code_evidence": f"matching_commits={authorship.get('matching_commits')}/{authorship.get('total_commits')}",
                        "advice": "精确界定自己实际主导的模块与协作分工，准备回答他人提交模块的设计细节风险。",
                        "provenance": "repository_observation",
                    }
                )

    return risks


__all__ = ["detect_contradictions"]
