"""C1 regression suite: model-aware TokenCounter vs UTF-8 byte distortion,
chat-template framing overhead, offline fallback, and billing_ceiling invariants.
"""
from __future__ import annotations

from app.services import token_counter as tc_mod
from app.services.llm import prompt_messages
from app.services.study_chat import fit_messages
from app.services.token_counter import TokenCounter


def test_token_counter_eliminates_chinese_utf8_overestimate_and_reports_honest_method():
    counter = TokenCounter()
    chinese_prose = "你好，我们来系统梳理 AI Agent 的上下文工程、ReAct 工具调用循环与评分护栏设计。" * 20

    openai_est = counter.count_text(chinese_prose, provider="openai", model="gpt-4.1-mini")
    assert openai_est.exact is True
    assert openai_est.method == "tiktoken:o200k_base"
    # Chinese UTF-8 bytes are ~3x–5x larger than real BPE tokens; window waste is eliminated!
    assert openai_est.tokens < openai_est.utf8_bytes * 0.45

    gpt4_legacy = counter.count_text(chinese_prose, provider="openai", model="gpt-4-0613")
    assert gpt4_legacy.exact is True
    assert gpt4_legacy.method == "tiktoken:cl100k_base"

    deepseek_est = counter.count_text(chinese_prose, provider="deepseek", model="deepseek-v4")
    assert deepseek_est.exact is False
    assert "not_actual_tokens" in deepseek_est.method
    assert deepseek_est.tokens < deepseek_est.utf8_bytes * 0.5


def test_count_messages_accounts_for_per_message_framing_and_tool_schemas():
    counter = TokenCounter()
    many_short = [{"role": "user" if i % 2 == 0 else "assistant", "content": "a"} for i in range(50)]
    est = counter.count_messages(many_short, provider="openai", model="gpt-4o")
    # Raw content is only 50 bytes, but 50 chat messages carry 50 * 4 + 3 = 203 framing tokens!
    assert est.utf8_bytes == 50
    assert est.tokens >= 250

    with_tools = counter.count_messages(
        prompt_messages("sys", "use tool"),
        tools=[{"type": "function", "function": {"name": "get_claim", "parameters": {"type": "object"}}}],
        provider="openai",
        model="gpt-4o",
    )
    without_tools = counter.count_messages(prompt_messages("sys", "use tool"), provider="openai", model="gpt-4o")
    assert with_tools.tokens > without_tools.tokens + 15


def test_offline_subword_fallback_handles_chinese_and_dense_code_without_tiktoken(monkeypatch):
    monkeypatch.setattr(tc_mod, "_load_tiktoken_encoding", lambda _name: None)
    counter = TokenCounter()

    cn = "面向对象与函数式编程在并发状态管理上的核心取舍是什么？" * 10
    cn_est = counter.count_text(cn, provider="openai", model="gpt-4o")
    assert cn_est.exact is False
    assert cn_est.method == "calibrated_subword_x1.15_not_actual_tokens"
    assert cn_est.tokens < cn_est.utf8_bytes * 0.6

    dense_symbols = "{a[0]:(b+c)*d-e/f%g^h&i|j~k<l>m!n?o:p;q,r.s}" * 10
    sym_est = counter.count_text(dense_symbols, provider="unknown", model="custom")
    # Every operator/symbol is counted individually with 1.15x margin -> never under-counts dense code!
    assert sym_est.tokens >= len(dense_symbols) * 0.9


def test_study_chat_fit_messages_retains_more_chinese_turns_under_token_budget():
    # 6 turns * 900 Chinese chars = 5,400 chars = 16,200 UTF-8 bytes,
    # which would have blown a 10,000-byte budget, yet is only ~3,500 tokens!
    turns = [{"id": i, "speaker": "user" if i % 2 == 0 else "assistant", "text": "深入分析检索增强生成" * 90} for i in range(6)]
    fitted = fit_messages({"turns": turns, "materials": []}, "继续追问", "中文教练", 10000, provider="openai", model="gpt-4.1")
    # All 6 historical turns fit comfortably in a 10,000-token context window without premature truncation!
    assert len(fitted) == 1 + 6 + 1
    assert "earlier_excerpts" not in fitted[-1]["content"]


def test_billing_ceiling_preserves_wire_floor_and_protects_high_framing_conversations():
    counter = TokenCounter()
    # Exact backward-compatible wire floor for 2-turn synthetic calls
    assert counter.billing_ceiling(prompt_messages("s", "u"), provider="synthetic", model="model-a") == 386
    assert counter.billing_ceiling(prompt_messages("", "a" * 4616), provider="synthetic", model="model-a") == 5000

    # High-turn-count tiny messages where framing tokens exceed raw content bytes
    many = [{"role": "user", "content": "x"} for _ in range(200)]
    ceiling = counter.billing_ceiling(many, provider="openai", model="gpt-4o")
    est = counter.count_messages(many, provider="openai", model="gpt-4o")
    assert ceiling >= est.tokens
