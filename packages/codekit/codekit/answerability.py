"""Adversarial 30-question follow-up generator and evidenced-only answerability evaluator."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from codekit.coverage import AI_DEFAULT_DIMENSIONS, _claim_has_code_evidence, _match_text_to_dimension

TARGET_QUESTION_COUNT = 30
TARGET_ANSWERABILITY_RATE = 0.90

_DIMENSION_TEMPLATES: tuple[tuple[str, str], ...] = (
    ("背景动机", "{repo} 立项时最核心要解决什么问题，如何衡量是否成功？"),
    ("背景动机", "项目最初有哪些技术或业务约束限制了方案边界？"),
    ("架构", "{repo} 的核心分层与数据流转是如何解耦的？"),
    ("架构", "如果请求量增长十倍，当前架构最先暴露的单点或瓶颈在哪里？"),
    ("架构", "各核心模块之间的依赖边界和接口契约是如何约束的？"),
    ("关键模块", "请解释主力模块的实现细节与核心状态变更逻辑。"),
    ("关键模块", "核心模块如何处理异常输入、边界条件以及下游不可用？"),
    ("关键模块", "关键算法或检索/调度逻辑在代码中落在哪些具体步骤？"),
    ("选型权衡", "为什么采用当前技术栈与存储方案，放弃了哪些替代选项？"),
    ("选型权衡", "当前选型在开发效率、扩展性与运维复杂度之间做了什么取舍？"),
    ("选型权衡", "如果要替换核心依赖组件，当前抽象能否低成本迁移？"),
    ("难点", "实现过程中遇到最隐蔽的 Bug 或并发一致性问题是什么？"),
    ("难点", "当上游数据脏、截断或格式异常时，系统如何防止错误传播？"),
    ("性能与规模", "当前索引、查询或批处理路径的时间与内存开销主要在哪里？"),
    ("性能与规模", "有没有做过缓存、批处理或异步化改造？量化收益如何？"),
    ("性能与规模", "大文件或大批量输入场景下如何避免 OOM 与超长阻塞？"),
    ("可靠性", "外部调用或工作节点超时、崩溃重启后如何保证断点续跑与幂等？"),
    ("可靠性", "失败重试与退避策略是如何设计的，何时停止重试而非无限循环？"),
    ("可靠性", "敏感信息、密钥或越权输入如何在代码边界被拦截与脱敏？"),
    ("测试", "目前测试套件重点覆盖了哪些不变量与回归场景？"),
    ("测试", "外部模型或数据库依赖是如何隔离测的，是否存在虚假通过风险？"),
    ("测试", "如果要补一条高价值集成测试，你会验证哪条端到端链路？"),
    ("上线运维", "服务如何构建、配置与启动，环境变量和密钥如何外置？"),
    ("上线运维", "线上出现延迟飙升或错误率上升时，靠什么日志/指标定位？"),
    ("上线运维", "优雅停机和发布回滚流程是如何保证不丢正在执行的任务的？"),
    ("个人贡献", "整个仓库中哪些核心模块设计与实现是由你主导完成的？"),
    ("个人贡献", "在团队评审或跨模块联调中，你推动解决了哪个关键分歧？"),
    ("复盘改进", "回看当前代码实现，你认为最值得立刻偿还的技术债是什么？"),
    ("复盘改进", "如果重新架构下一版本，哪一块数据模型或流程你会推翻重做？"),
    ("复盘改进", "针对当前尚未证实的假设或性能边界，你的下一步验证计划是什么？"),
)


def _extract_topic_tokens(text: str) -> list[str]:
    cleaned = "".join(ch if ch.isalnum() or ch in ("_", ".", "/") else " " for ch in text.lower())
    return [tok for tok in cleaned.split() if len(tok) >= 3]


def generate_adversarial_questions(
    *,
    repo_name: str,
    modules: Sequence[Mapping[str, Any]],
    claims: Sequence[Mapping[str, Any]],
    decisions: Sequence[Mapping[str, Any]] = (),
    coverage: Mapping[str, Any] | None = None,
    target_count: int = TARGET_QUESTION_COUNT,
) -> list[dict[str, Any]]:
    """Generate `target_count` (default 30) repository-grounded interview follow-up questions."""
    _ = coverage
    questions: list[dict[str, Any]] = []
    seen_texts: set[str] = set()

    def _add(dim: str, prompt: str, extra_tokens: Sequence[str] = ()) -> None:
        if len(questions) >= target_count:
            return
        text = prompt.strip()
        if text in seen_texts:
            return
        seen_texts.add(text)
        tokens = list(dict.fromkeys([*_extract_topic_tokens(text), *[t.lower() for t in extra_tokens if len(t) >= 2]]))
        questions.append(
            {
                "id": f"q{len(questions) + 1}",
                "dimension": dim,
                "question": text,
                "topic_tokens": tokens,
            }
        )

    for m in modules:
        name = str(m.get("name") or "core").strip()
        paths = [str(p) for p in (m.get("paths") or [])[:3]]
        _add(
            "关键模块",
            f"在模块「{name}」({', '.join(paths) if paths else repo_name}) 中，核心职责与关键依赖是如何协作的？",
            extra_tokens=[name, *paths],
        )

    for dec in decisions:
        title = str(dec.get("title") or "").strip()
        if title:
            _add("选型权衡", f"关于决策「{title}」，当时面临的核心权衡和潜在退路是什么？", extra_tokens=_extract_topic_tokens(title))

    for claim in claims:
        if not _claim_has_code_evidence(claim):
            continue
        title = str(claim.get("title") or "").strip()
        dim = str(claim.get("dimension") or "架构")
        if dim not in AI_DEFAULT_DIMENSIONS:
            dim = "架构"
        if title:
            _add(dim, f"代码中观察到「{title}」：请说明其触发路径、约束边界及异常情况。", extra_tokens=_extract_topic_tokens(title))

    idx = 0
    while len(questions) < target_count:
        dim, template = _DIMENSION_TEMPLATES[idx % len(_DIMENSION_TEMPLATES)]
        text = template.format(repo=repo_name)
        if text in seen_texts:
            text = f"[{idx // len(_DIMENSION_TEMPLATES) + 1}] {text}"
        _add(dim, text)
        idx += 1

    return questions[:target_count]


def evaluate_answerability(
    questions: Sequence[Mapping[str, Any]],
    *,
    claims: Sequence[Mapping[str, Any]],
    weak_points: Sequence[Mapping[str, Any]] = (),
    user_statements: Mapping[str, str] | None = None,
    modules: Sequence[Mapping[str, Any]] | None = None,
    coverage: Mapping[str, Any] | None = None,
    target_rate: float = TARGET_ANSWERABILITY_RATE,
) -> dict[str, Any]:
    """Judge whether each question can be answered from EVIDENCED facts alone (`>= 0.90` target)."""
    _ = modules, coverage
    evidenced_claims = [c for c in claims if _claim_has_code_evidence(c)]
    evidenced_wps = [wp for wp in weak_points if wp.get("evidence")]
    statements = {str(k).strip(): str(v).strip() for k, v in (user_statements or {}).items() if str(v or "").strip()}

    evidenced_corpus: list[tuple[str | None, str]] = []
    for c in evidenced_claims:
        paths = " ".join(str(r.get("path", "")) for r in (c.get("citations") or []))
        blob = f"{c.get('title', '')} {c.get('text', '')} {paths}".lower()
        evidenced_corpus.append((c.get("dimension"), blob))
    for wp in evidenced_wps:
        paths = " ".join(str(e.get("path", "")) for e in (wp.get("evidence") or []))
        blob = f"{wp.get('claim', '')} {' '.join(wp.get('followups') or ())} {paths}".lower()
        evidenced_corpus.append((None, blob))

    answerable = 0
    gaps: list[dict[str, Any]] = []
    for q in questions:
        dim = str(q.get("dimension") or "").strip()
        q_text = str(q.get("question") or "").strip()
        tokens = [str(t).lower() for t in (q.get("topic_tokens") or ()) if len(str(t)) >= 3]

        covered = False
        if dim and statements.get(dim):
            covered = True
        elif evidenced_corpus:
            for c_dim, blob in evidenced_corpus:
                if dim and c_dim == dim:
                    covered = True
                    break
                if dim and _match_text_to_dimension(blob, dim):
                    covered = True
                    break
                if tokens and sum(1 for tok in tokens if tok in blob) >= 2:
                    covered = True
                    break

        if covered:
            answerable += 1
        else:
            gaps.append(
                {
                    "question": q_text,
                    "dimension": dim or None,
                    "reason": "缺少已引证代码事实或本人确认陈述支撑该问题作答",
                }
            )

    total = len(questions)
    rate = round(answerable / total, 4) if total else 0.0
    return {
        "question_count": total,
        "answerable_count": answerable,
        "rate": rate,
        "target_rate": target_rate,
        "passed": rate >= target_rate and total > 0,
        "gaps": gaps,
    }


__all__ = [
    "TARGET_ANSWERABILITY_RATE",
    "TARGET_QUESTION_COUNT",
    "evaluate_answerability",
    "generate_adversarial_questions",
]
