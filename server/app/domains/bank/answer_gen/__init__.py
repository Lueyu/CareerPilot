"""面经深度参考答案生成子包（LLM 教学路径 + 规则模板降级）。"""
from app.ai.llm.adapter import AgentAdapter
from app.domains.bank.answer_gen.generator import (
    _llm_answer,
    _rule_answer,
    build_rubric,
    generate_answer,
    render_html,
)
from app.domains.bank.answer_gen.templates import (
    DOMAIN_FRAME,
    LLM_SYSTEM,
    LLM_USER_TMPL,
    TOPIC_KNOWLEDGE,
    _match_topics,
)

__all__ = [
    "AgentAdapter",
    "DOMAIN_FRAME",
    "LLM_SYSTEM",
    "LLM_USER_TMPL",
    "TOPIC_KNOWLEDGE",
    "_llm_answer",
    "_match_topics",
    "_rule_answer",
    "build_rubric",
    "generate_answer",
    "render_html"
]
