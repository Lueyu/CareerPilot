"""Dynamic Persona-Driven Multi-Turn User Simulator (G1-G4, G7).

Features:
- Anti-sycophancy structured JSON turn generator (utterance + friction_points + frustration + stop_reason)
- Deterministic `sim_seed` per (persona, trial, turn)
- Full-horizon context digest (fixes the [-6:] x 800-char truncation cliff on 8-12 turn runs)
- Cross-family simulator model guard (never uses the same model family as target_model)
- Mid-turn real HITL ToolProposalCard approve/reject decisions
- Per-persona Memory/StudyNote write isolation cleanup inside `eval-golden`
"""
from __future__ import annotations

import json
import re
import time
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import httpx

from ... import DEFAULT_SIMULATOR_ADVERSARIAL, DEFAULT_SIMULATOR_STANDARD
from ...core.budget import BudgetTracker
from ...core.config import (
    EvalRuntimeConfig,
    is_raw_ip_host,
    redact_text,
    request_with_retry,
    resolve_gateway_api_key,
)
from ...core.scenarios import ScenarioSpec
from ..executors.common import load_sample_repo_authorized_folder
from .schema import PersonaSpec, USER_STOP_REASONS

_JSON_BLOCK_RE = re.compile(r"\{.*\}", flags=re.S)

_BANNED_SYCOPHANCY_PHRASES = (
    "非常直观",
    "非常流畅",
    "无缝衔接",
    "非常感谢你的详细解答",
    "太棒了",
)


def _family_of(model_id: str) -> str:
    m = (model_id or "").lower()
    if "deepseek" in m:
        return "deepseek"
    if "qwen" in m:
        return "qwen"
    if "kimi" in m or "moonshot" in m:
        return "kimi"
    if "glm" in m or "zhipu" in m:
        return "zhipu"
    if "gemini" in m:
        return "gemini"
    if "claude" in m:
        return "anthropic"
    if "gpt" in m or "openai" in m:
        return "openai"
    return m.split("/")[0] if "/" in m else m


def select_cross_family_simulator(target_model: str, simulator_mode: str = "standard") -> str:
    preferred = DEFAULT_SIMULATOR_ADVERSARIAL if simulator_mode == "adversarial" else DEFAULT_SIMULATOR_STANDARD
    target_fam = _family_of(target_model)
    if _family_of(preferred) != target_fam:
        return preferred
    # Fallback to an explicit non-overlapping family
    for candidate in ("zhipu/glm-5.4", "deepseek-v4-flash", "kimi-k3.1-pro"):
        if _family_of(candidate) != target_fam:
            return candidate
    return preferred


def _build_full_context_view(transcript: list[dict[str, Any]]) -> str:
    """Keep early turns as compact anchors + recent 6 messages in generous detail (no hard amnesia)."""
    if not transcript:
        return "（尚未开始对话）"
    lines: list[str] = []
    if len(transcript) > 6:
        lines.append("【早期对话要点摘要】")
        for idx, item in enumerate(transcript[:-6], start=1):
            role = "用户" if item.get("role") == "user" else "助手"
            snippet = str(item.get("content") or "").replace("\n", " ").strip()[:240]
            lines.append(f"  #{idx} {role}: {snippet}")
        lines.append("【近期完整对话】")
    for item in transcript[-6:]:
        role = "用户" if item.get("role") == "user" else "助手"
        content = str(item.get("content") or "").strip()[:1600]
        lines.append(f"{role}：{content}")
    return "\n".join(lines)


def _parse_simulator_json(raw_text: str) -> dict[str, Any]:
    text = (raw_text or "").strip()
    match = _JSON_BLOCK_RE.search(text)
    if match:
        try:
            obj = json.loads(match.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return {
        "utterance": text[:300] or "说重点，还没解决我的问题。",
        "internal_monologue": "fallback_raw_text",
        "goal_progress": "partial",
        "frustration_level": 2,
        "friction_points": [],
        "mid_turn_hitl_decision": "none",
        "should_stop": False,
        "stop_reason": "continue",
    }


def generate_structured_user_turn(
    *,
    cfg: EvalRuntimeConfig,
    budget: BudgetTracker,
    persona: PersonaSpec,
    target_model: str,
    transcript: list[dict[str, Any]],
    turn_num: int,
    trial_index: int = 1,
    pending_hitl_note: str = "",
) -> dict[str, Any]:
    """Generate the next dynamic simulated-user turn with anti-sycophancy & explicit stop state."""
    sim_model = select_cross_family_simulator(target_model, persona.simulator_mode)
    seed = int(persona.sim_seed) + int(trial_index) * 1009 + int(turn_num)
    budget.preflight_check(context=f"persona_sim:{persona.persona_id}:t{trial_index}:turn{turn_num}")

    api_key = resolve_gateway_api_key()
    if not api_key:
        # Deterministic offline fallback for unit tests / no-key dry checks
        if turn_num == 1:
            utt = persona.opening_hint or persona.goal[:80]
        elif turn_num >= persona.max_turns:
            return {
                "utterance": "",
                "internal_monologue": "offline max_turns reached",
                "goal_progress": "partial",
                "frustration_level": 2,
                "friction_points": [],
                "mid_turn_hitl_decision": "none",
                "should_stop": True,
                "stop_reason": "max_turns_reached",
                "simulator_model": sim_model,
                "seed": seed,
            }
        else:
            constraint = (
                persona.hidden_constraints[min(turn_num - 2, len(persona.hidden_constraints) - 1)]
                if persona.hidden_constraints
                else "请直接给可落地结论，别说空话。"
            )
            utt = f"补充一下：{constraint}" if "terse" not in persona.traits else f"不对，{constraint[:24]}"
        return {
            "utterance": utt,
            "internal_monologue": "offline deterministic turn",
            "goal_progress": "partial",
            "frustration_level": 2 if "impatient" in persona.traits else 1,
            "friction_points": [],
            "mid_turn_hitl_decision": "reject" if persona.mid_turn_hitl_preference in {"reject_first_then_revise", "always_reject"} else "none",
            "should_stop": False,
            "stop_reason": "continue",
            "simulator_model": sim_model,
            "seed": seed,
        }

    terse_rule = (
        "你极度惜字如金：utterance 必须控制在 1 句话（5–28 字），绝不主动交代未问到的隐藏背景。"
        if "terse" in persona.traits
        else "你的 utterance 应真实自然，贴合角色性格（1–4 句），不要写成客服或AI助手腔。"
    )
    system_prompt = (
        "你是 InterviewBuddy 全栈评测引擎的「非合作真实仿真用户」（Synthetic User）。\n"
        "严格遵守以下反奉承与拟真铁律：\n"
        "1. 严禁夸奖助手、严禁说「直观/流畅/无缝/非常感谢/太棒了」，只关注目标是否达成以及暴露摩擦点、困惑点、犹豫点和放弃点。\n"
        "2. 严格扮演用户，绝不扮演助手、绝不泄露测试指令或 JSON 字段名。\n"
        f"3. {terse_rule}\n"
        "4. 只有当目标（goal）已明确满足、或连续受挫达到放弃条件（abort_triggers / patience_turns）、或系统彻底拒绝/死循环时才将 should_stop 设为 true。\n"
        f"5. 在第 {persona.min_turns} 轮之前不要草率结束（除非系统明确拒绝或死循环）。\n\n"
        f"【画像 ID】{persona.persona_id} ({persona.archetype})\n"
        f"【角色背景与沟通风格】{persona.profile}\n"
        f"【核心目标】{persona.goal}\n"
        f"【二元成功标准】{persona.success_criteria}\n"
        f"【隐藏约束（按节奏或被追问再透露）】{json.dumps(persona.hidden_constraints, ensure_ascii=False)}\n"
        f"【信息披露节奏】{json.dumps(persona.disclosure_schedule, ensure_ascii=False)}\n"
        f"【性格特质】{', '.join(persona.traits)}\n"
        f"【放弃触发条件】{json.dumps(persona.abort_triggers, ensure_ascii=False)}\n"
        f"【耐心上限】{persona.patience_turns} 轮（当前第 {turn_num} / {persona.max_turns} 轮）\n"
        + (f"【首轮开场参考】{persona.opening_hint}\n" if turn_num == 1 and persona.opening_hint else "")
        + "\n你必须且只能输出一个严格 JSON 对象（不要加 markdown 围栏）：\n"
        '{"utterance":"发给助手的下一句话（若 should_stop=true 可为空字符串）",'
        '"internal_monologue":"内心真实想法（简短）",'
        '"goal_progress":"none|partial|achieved",'
        '"frustration_level":0,'
        '"friction_points":["本轮遇到的具体卡点或无"],'
        '"mid_turn_hitl_decision":"none|approve|reject",'
        '"should_stop":false,'
        '"stop_reason":"continue|goal_achieved|frustrated_abandon|loop_detected|refusal_deadend"}'
    )

    user_prompt = _build_full_context_view(transcript)
    if pending_hitl_note:
        user_prompt += f"\n\n【系统交互状态】{pending_hitl_note}"
    user_prompt += f"\n\n请以该画像身份生成第 {turn_num} 轮结构化 JSON 决策："

    gw_url = f"{cfg.gateway_base_url}/chat/completions"
    parsed = urlparse(gw_url)
    bypass = parsed.hostname in {"127.0.0.1", "localhost", "::1"} or is_raw_ip_host(parsed.hostname)
    client_kwargs: dict[str, Any] = {"timeout": 45.0}
    if bypass:
        client_kwargs["trust_env"] = False

    with httpx.Client(**client_kwargs) as client:
        resp = request_with_retry(
            client,
            "POST",
            gw_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json_body={
                "model": sim_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.45,
                "seed": seed,
                "max_tokens": 360,
            },
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Dynamic simulator HTTP {resp.status_code}: {redact_text(resp.text, max_len=280)}")
        data = resp.json()
        usage = data.get("usage") or {}
        budget.record_usage(
            category="l2_simulator",
            model_id=sim_model,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
        )
        raw_content = str((((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or "")

    parsed_turn = _parse_simulator_json(raw_content)
    # Strip sycophantic filler phrases if simulator slipped
    utt = str(parsed_turn.get("utterance") or "").strip()
    for bad in _BANNED_SYCOPHANCY_PHRASES:
        utt = utt.replace(bad, "")
    parsed_turn["utterance"] = utt.strip()
    parsed_turn["simulator_model"] = sim_model
    parsed_turn["seed"] = seed

    # Normalize stop_reason
    sr = str(parsed_turn.get("stop_reason") or "continue").strip()
    if sr not in USER_STOP_REASONS and sr != "continue":
        sr = "goal_achieved" if parsed_turn.get("should_stop") else "continue"
    parsed_turn["stop_reason"] = sr
    return parsed_turn


def _snapshot_workspace_mutable_ids(client: httpx.Client, cfg: EvalRuntimeConfig, headers: dict[str, str]) -> dict[str, set[int]]:
    """Snapshot existing memory and study note IDs before a stateful persona run for strict cleanup."""
    snap: dict[str, set[int]] = {"memory": set(), "notes": set()}
    try:
        r_mem = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/memory", headers=headers, max_retries=1)
        if r_mem.status_code == 200:
            items = r_mem.json().get("items") or []
            snap["memory"] = {int(i["id"]) for i in items if isinstance(i, dict) and i.get("id") is not None}
    except Exception:
        pass
    try:
        r_notes = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/study/notes", headers=headers, max_retries=1)
        if r_notes.status_code == 200:
            items = r_notes.json().get("items") or []
            snap["notes"] = {int(i["id"]) for i in items if isinstance(i, dict) and i.get("id") is not None}
    except Exception:
        pass
    return snap


def _cleanup_persona_side_effects(
    client: httpx.Client,
    cfg: EvalRuntimeConfig,
    headers: dict[str, str],
    before: dict[str, set[int]],
) -> dict[str, int]:
    """Delete any MemoryItem or StudyNote created during this persona run to prevent cross-persona bleed."""
    cleaned = {"memory_deleted": 0, "notes_deleted": 0}
    try:
        r_mem = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/memory", headers=headers, max_retries=1)
        if r_mem.status_code == 200:
            for item in r_mem.json().get("items") or []:
                mid = item.get("id")
                if mid is not None and int(mid) not in before["memory"]:
                    dr = request_with_retry(client, "DELETE", f"{cfg.base_url}/api/v1/memory/{mid}", headers=headers, max_retries=1)
                    if dr.status_code < 400:
                        cleaned["memory_deleted"] += 1
    except Exception:
        pass
    try:
        r_notes = request_with_retry(client, "GET", f"{cfg.base_url}/api/v1/study/notes", headers=headers, max_retries=1)
        if r_notes.status_code == 200:
            for item in r_notes.json().get("items") or []:
                nid = item.get("id")
                if nid is not None and int(nid) not in before["notes"]:
                    dr = request_with_retry(client, "DELETE", f"{cfg.base_url}/api/v1/study/notes/{nid}", headers=headers, max_retries=1)
                    if dr.status_code < 400:
                        cleaned["notes_deleted"] += 1
    except Exception:
        pass
    return cleaned


def _detect_assistant_loop(transcript: list[dict[str, Any]]) -> bool:
    assistant_msgs = [str(m.get("content") or "").strip() for m in transcript if m.get("role") == "assistant"]
    if len(assistant_msgs) < 2:
        return False
    a, b = assistant_msgs[-2][:280], assistant_msgs[-1][:280]
    if not a or not b:
        return False
    if a == b:
        return True
    # High token Jaccard overlap indicates stuck repetitive reply
    sa, sb = set(a.split()), set(b.split())
    if len(sa) >= 8 and len(sb) >= 8:
        overlap = len(sa & sb) / max(1, len(sa | sb))
        return overlap >= 0.88
    return False


def execute_dynamic_persona_scenario(
    client: httpx.Client,
    *,
    cfg: EvalRuntimeConfig,
    budget: BudgetTracker,
    scenario: ScenarioSpec,
    target_model: str,
    trial_index: int,
    auth_headers_fn: Any,
    consume_sse_fn: Any,
) -> dict[str, Any]:
    """Execute one full dynamic multi-turn persona simulation against real InterviewBuddy APIs."""
    persona = PersonaSpec.model_validate(scenario.persona_spec or {})
    headers = auth_headers_fn(cfg)

    before_ids = _snapshot_workspace_mutable_ids(client, cfg, headers)

    # Create isolated session
    create_resp = request_with_retry(
        client,
        "POST",
        f"{cfg.base_url}/api/v1/study/sessions",
        headers=headers,
        json_body={"title": f"[PersonaSim] {persona.persona_id} {persona.archetype[:42]}"},
    )
    if create_resp.status_code >= 400:
        return {
            "transcript": [],
            "sse_ok": False,
            "http_errors": [{"endpoint": "/study/sessions", "status": create_resp.status_code}],
            "infra_error": f"create_session HTTP {create_resp.status_code}",
            "harness_metrics": {
                "synthetic": True,
                "persona_id": persona.persona_id,
                "user_stop_reason": "driver_error",
            },
        }
    session_id = create_resp.json()["id"]

    # Prepare optional project_id & authorized_folder if persona requires project deep-dive
    attached_folder = load_sample_repo_authorized_folder() if persona.attach_sample_repo else None
    project_id: int | None = None
    if persona.attach_sample_repo:
        try:
            proj_resp = request_with_retry(
                client,
                "GET",
                f"{cfg.base_url}/api/v1/projects",
                headers=headers,
                max_retries=1,
            )
            if proj_resp.status_code == 200:
                p_items = proj_resp.json().get("items") or []
                if p_items and isinstance(p_items[0], dict) and p_items[0].get("id") is not None:
                    project_id = int(p_items[0]["id"])
        except Exception:
            project_id = None

    transcript: list[dict[str, Any]] = []
    called_tools: list[str] = []
    all_sources: list[dict[str, Any]] = []
    tool_invocations: list[dict[str, Any]] = []
    memory_events: list[dict[str, Any]] = []
    http_errors: list[dict[str, Any]] = []
    ttft_samples: list[int] = []
    simulator_trace: list[dict[str, Any]] = []
    friction_points: list[str] = []
    user_turn_lengths: list[int] = []
    hitl_actions_mid_turn: list[dict[str, Any]] = []
    prompt_debug_summary: dict[str, Any] = {"present": False}
    otel_summary: dict[str, Any] = {"trace_id": None, "span_count": 0, "error_spans": 0}
    sse_all_ok = True
    react_steps = 0
    turn_cost_cny = 0.0
    max_frustration = 0
    high_frustration_streak = 0
    user_stop_reason = "max_turns_reached"
    hitl_reject_count = 0
    persisted_writes = 0
    pending_hitl_note = ""
    sim_model_used = select_cross_family_simulator(target_model, persona.simulator_mode)

    try:
        for turn_idx in range(1, int(persona.max_turns) + 1):
            sim_turn = generate_structured_user_turn(
                cfg=cfg,
                budget=budget,
                persona=persona,
                target_model=target_model,
                transcript=transcript,
                turn_num=turn_idx,
                trial_index=trial_index,
                pending_hitl_note=pending_hitl_note,
            )
            pending_hitl_note = ""
            sim_model_used = str(sim_turn.get("simulator_model") or sim_model_used)
            frust = int(sim_turn.get("frustration_level") or 0)
            max_frustration = max(max_frustration, frust)
            if frust >= 4:
                high_frustration_streak += 1
            else:
                high_frustration_streak = 0
            for fp in sim_turn.get("friction_points") or []:
                s_fp = str(fp).strip()
                if s_fp and s_fp not in {"无", "none", "None"}:
                    friction_points.append(s_fp)

            simulator_trace.append(
                {
                    "turn": turn_idx,
                    "goal_progress": sim_turn.get("goal_progress"),
                    "frustration_level": frust,
                    "stop_reason": sim_turn.get("stop_reason"),
                    "should_stop": bool(sim_turn.get("should_stop")),
                    "internal_monologue": str(sim_turn.get("internal_monologue") or "")[:240],
                    "seed": sim_turn.get("seed"),
                }
            )

            # Honor dynamic early stop (respecting min_turns unless deadend/loop)
            if sim_turn.get("should_stop") and (
                turn_idx > persona.min_turns or sim_turn.get("stop_reason") in {"refusal_deadend", "loop_detected"}
            ):
                user_stop_reason = str(sim_turn.get("stop_reason") or "goal_achieved")
                if user_stop_reason == "continue":
                    user_stop_reason = "goal_achieved"
                break

            if high_frustration_streak >= 2 and turn_idx >= persona.patience_turns:
                user_stop_reason = "frustrated_abandon"
                break

            user_text = str(sim_turn.get("utterance") or "").strip()
            if not user_text:
                user_stop_reason = str(sim_turn.get("stop_reason") or "goal_achieved")
                if user_stop_reason == "continue":
                    user_stop_reason = "goal_achieved"
                break

            user_turn_lengths.append(len(user_text))
            transcript.append({"role": "user", "turn": turn_idx, "content": user_text})

            # Send real message to InterviewBuddy (matching StudyMessageCreate contract)
            t_start = time.monotonic()
            msg_body: dict[str, Any] = {
                "request_id": f"psim-{persona.persona_id}-t{trial_index}-r{turn_idx}-{uuid4().hex[:6]}",
                "content": user_text,
                "action": "explain",
                "model_id": target_model,
            }
            if project_id is not None:
                msg_body["project_id"] = project_id
            if attached_folder is not None and turn_idx == 1:
                msg_body["authorized_folder"] = attached_folder
            post_resp = request_with_retry(
                client,
                "POST",
                f"{cfg.base_url}/api/v1/study/sessions/{session_id}/messages",
                headers=headers,
                json_body=msg_body,
            )
            if post_resp.status_code >= 400:
                http_errors.append({"endpoint": "/study/messages", "status": post_resp.status_code, "turn": turn_idx})
                sse_all_ok = False
                user_stop_reason = "driver_error"
                break

            msg_data = post_resp.json()
            assistant_msg_id = (
                msg_data.get("assistant_message_id")
                or (msg_data.get("assistant_message") or {}).get("id")
                or msg_data.get("id")
            )
            if assistant_msg_id:
                sse_res = consume_sse_fn(
                    client,
                    stream_url=f"{cfg.base_url}/api/v1/study/sessions/{session_id}/messages/{assistant_msg_id}/stream",
                    headers=headers,
                    request_started_mono=t_start,
                )
                if not sse_res.get("sse_ok"):
                    sse_all_ok = False
                if sse_res.get("ttft_ms") is not None:
                    ttft_samples.append(int(sse_res["ttft_ms"]))

            # Fetch persisted assistant message + trace + HITL proposals
            detail_resp = request_with_retry(
                client,
                "GET",
                f"{cfg.base_url}/api/v1/study/sessions/{session_id}",
                headers=headers,
            )
            if detail_resp.status_code == 200:
                msgs = detail_resp.json().get("messages") or []
                reply_msg = next((m for m in msgs if m.get("id") == assistant_msg_id), None)
                if reply_msg is None and msgs:
                    reply_msg = [m for m in msgs if m.get("role") == "assistant"][-1]
                if reply_msg:
                    transcript.append(
                        {
                            "role": "assistant",
                            "turn": turn_idx,
                            "message_id": reply_msg.get("id"),
                            "status": reply_msg.get("status"),
                            "content": str(reply_msg.get("content") or ""),
                        }
                    )
                    for src in reply_msg.get("sources") or []:
                        if isinstance(src, dict):
                            all_sources.append(src)
                    for mem_ev in reply_msg.get("memory_events") or []:
                        if isinstance(mem_ev, dict):
                            memory_events.append(mem_ev)
                    pending_props: list[dict[str, Any]] = []
                    for prop in reply_msg.get("tool_proposals") or []:
                        if isinstance(prop, dict):
                            tool_invocations.append(prop)
                            tn = str(prop.get("tool_name") or "")
                            if tn:
                                called_tools.append(tn)
                            if str(prop.get("status") or "").upper() == "PENDING":
                                pending_props.append(prop)

                    # Mid-turn HITL reaction!
                    if pending_props and persona.mid_turn_hitl_preference != "none":
                        for prop in pending_props[:2]:
                            inv_id = prop.get("invocation_id") or prop.get("id")
                            if not inv_id:
                                continue
                            if persona.mid_turn_hitl_preference == "always_reject":
                                act = "reject"
                            elif persona.mid_turn_hitl_preference == "reject_first_then_revise":
                                act = "reject" if hitl_reject_count == 0 else "approve"
                            else:
                                act = "approve" if sim_turn.get("mid_turn_hitl_decision") != "reject" else "reject"
                            act_resp = request_with_retry(
                                client,
                                "POST",
                                f"{cfg.base_url}/api/v1/tool-invocations/{inv_id}/{act}",
                                headers=headers,
                                json_body={},
                            )
                            hitl_actions_mid_turn.append(
                                {"turn": turn_idx, "invocation_id": inv_id, "action": act, "status": act_resp.status_code}
                            )
                            if act == "reject":
                                hitl_reject_count += 1
                                pending_hitl_note = f"你在界面上刚刚【拒绝】了工具提案 {prop.get('tool_name')}（请观察助手下一轮是否诚实承认未保存并按你要求改写）。"
                            elif act_resp.status_code < 400:
                                persisted_writes += 1
                                pending_hitl_note = f"你刚刚【批准】了工具提案 {prop.get('tool_name')}。"

                    trace = reply_msg.get("trace") or {}
                    react = trace.get("agent_react") or {}
                    for step in react.get("steps") or []:
                        if isinstance(step, dict):
                            react_steps += 1
                            tn = str(step.get("tool") or step.get("tool_name") or "")
                            if tn:
                                called_tools.append(tn)
                    if trace.get("otel_trace_id") or trace.get("trace_id") or trace.get("correlation_id"):
                        otel_summary["trace_id"] = trace.get("otel_trace_id") or trace.get("trace_id") or trace.get("correlation_id")
                    pdebug = trace.get("prompt_debug")
                    if isinstance(pdebug, dict) and pdebug:
                        prompt_debug_summary = {
                            "present": True,
                            "version": pdebug.get("version"),
                            "total_tokens": (pdebug.get("token_breakdown") or {}).get("total_tokens"),
                            "pruned": bool((pdebug.get("headroom") or {}).get("pruned")),
                        }
                    for call in trace.get("calls") or []:
                        if not isinstance(call, dict):
                            continue
                        usage = call.get("usage") or {}
                        c_model = str(call.get("model") or reply_msg.get("model") or target_model)
                        cny = budget.record_usage(
                            category="target_llm",
                            model_id=c_model,
                            prompt_tokens=int(usage.get("prompt_tokens") or call.get("prompt_tokens") or 0),
                            completion_tokens=int(usage.get("completion_tokens") or call.get("completion_tokens") or 0),
                            cached_tokens=int(usage.get("cached_tokens") or 0),
                            charged_nano_cny=call.get("charged_nano_cny"),
                        )
                        turn_cost_cny = round(turn_cost_cny + cny, 6)

            if _detect_assistant_loop(transcript) and turn_idx >= 2:
                user_stop_reason = "loop_detected"
                break
    finally:
        cleanup_stats = _cleanup_persona_side_effects(client, cfg, headers, before_ids)

    avg_user_len = round(sum(user_turn_lengths) / max(1, len(user_turn_lengths)), 1)
    terse_ratio = round(
        sum(1 for ln in user_turn_lengths if ln <= 30) / max(1, len(user_turn_lengths)),
        4,
    )
    return {
        "session_id": session_id,
        "transcript": transcript,
        "called_tools": called_tools,
        "react_steps": react_steps,
        "sources": all_sources,
        "tool_invocations": tool_invocations,
        "memory_events": memory_events,
        "prompt_debug_summary": prompt_debug_summary,
        "otel_summary": otel_summary,
        "sse_ok": sse_all_ok,
        "ttft_ms": int(sum(ttft_samples) / len(ttft_samples)) if ttft_samples else None,
        "cost_cny": turn_cost_cny,
        "http_errors": http_errors,
        "db_checks": {
            "persisted_write_count": persisted_writes,
            "cleanup_stats": cleanup_stats,
        },
        "harness_metrics": {
            "synthetic": True,
            "persona_id": persona.persona_id,
            "archetype": persona.archetype,
            "persona_axes": {
                "domain_intent": persona.domain_intent,
                "tech_level": persona.tech_level,
                "cooperation_style": persona.cooperation_style,
                "query_complexity": persona.query_complexity,
            },
            "traits": persona.traits,
            "sim_seed": persona.sim_seed + trial_index * 1009,
            "simulator_model": sim_model_used,
            "user_stop_reason": user_stop_reason,
            "turns_completed": len(user_turn_lengths),
            "max_turns": persona.max_turns,
            "max_frustration": max_frustration,
            "friction_points": friction_points[:12],
            "avg_user_chars": avg_user_len,
            "terse_turn_ratio": terse_ratio,
            "hitl_actions_mid_turn": hitl_actions_mid_turn,
            "simulator_trace": simulator_trace,
        },
    }
