"""AgentAdapter: 原生多轮 messages 协议与不可变 LLMCallResult 统一出口（C7）。

PRD: 所有 LLM 依赖必须有规则引擎降级。本文件提供:
- 未配置/供应商失败: 返回 LLMCallResult(ok=False, error=..., meta=...)，调用方走确定性降级或 fail-closed;
- 已配置模式: OpenAI 兼容 /chat/completions（httpx 直连，支持 system/user/assistant/tool 多轮消息与 tool_calls）;
- 无共享可变实例属性（零 self.last_*），并发请求诊断完全隔离。
"""
from __future__ import annotations

import asyncio
import hashlib
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
from sqlalchemy import select

from app.api.error_catalog import CONTEXT_LENGTH_MARKERS, classify_llm_error, parse_upstream_error_body
from app.config import MAX_STUDY_TIMEOUT_SECONDS, get_settings
from app.services.failure_signals import FailureCode, record_failure
from app.services.llm_dialect import extract_usage_metrics, resolve_dialect
from app.services.llm_endpoint_config import resolve_llm_config
from app.services.llm_stream import ChatCompletionStream, StreamFailure
from app.services.model_outbound import ModelOutboundPolicy, OutboundPolicyError, model_client
from app.services.private_model_billing import BillingScope, BudgetPolicyError, reserve, settle
from app.services.secret_storage import SecretStorageError, open_setting

MessageRole = Literal["system", "user", "assistant", "tool"]
_VALID_ROLES = frozenset({"system", "user", "assistant", "tool"})

# Synchronous readiness hint only. Async calls always authenticate current storage.
_CACHE: dict[str, Any] | None = None


@dataclass(frozen=True)
class ToolCallItem:
    id: str
    name: str
    arguments: str
    type: Literal["function"] = "function"

    def to_wire(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": "function",
            "function": {"name": self.name, "arguments": self.arguments},
        }


@dataclass(frozen=True)
class LLMCallResult:
    ok: bool
    content: str | None = None
    tool_calls: tuple[ToolCallItem, ...] = ()
    finish_reason: str | None = None
    usage: dict[str, int] | None = None
    error: dict[str, Any] | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    upstream_error: dict[str, str] | None = None


def prompt_messages(system: str, user: str) -> list[dict[str, Any]]:
    """Build a canonical 2-turn [system, user] message list for single-shot tasks."""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _normalize_tool_call(raw: Any) -> dict[str, Any]:
    if isinstance(raw, ToolCallItem):
        if not (raw.id.strip() and raw.name.strip() and isinstance(raw.arguments, str)):
            raise ValueError("invalid ToolCallItem")
        return raw.to_wire()
    if not isinstance(raw, Mapping):
        raise ValueError("tool_call must be a mapping")
    tc_id = raw.get("id")
    tc_type = raw.get("type", "function")
    fn = raw.get("function")
    if (
        not isinstance(tc_id, str)
        or not tc_id.strip()
        or tc_type != "function"
        or not isinstance(fn, Mapping)
        or not isinstance(fn.get("name"), str)
        or not fn["name"].strip()
        or not isinstance(fn.get("arguments"), str)
    ):
        raise ValueError("invalid tool_call wire shape")
    return {
        "id": tc_id.strip(),
        "type": "function",
        "function": {"name": fn["name"].strip(), "arguments": fn["arguments"]},
    }


def _parse_response_tool_calls(raw_calls: Any) -> tuple[ToolCallItem, ...]:
    if not isinstance(raw_calls, list) or not 1 <= len(raw_calls) <= 64:
        raise ValueError("invalid response tool_calls list")
    parsed: list[ToolCallItem] = []
    for entry in raw_calls:
        wire = _normalize_tool_call(entry)
        parsed.append(
            ToolCallItem(
                id=wire["id"],
                name=wire["function"]["name"],
                arguments=wire["function"]["arguments"],
            )
        )
    return tuple(parsed)


def normalize_messages(messages: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Validate and normalize a multi-turn OpenAI-compatible messages sequence."""
    if not isinstance(messages, Sequence) or isinstance(messages, (str, bytes)) or not 1 <= len(messages) <= 256:
        raise ValueError("messages must be a non-empty sequence of 1..256 items")
    wire_messages: list[dict[str, Any]] = []
    for item in messages:
        if not isinstance(item, Mapping):
            raise ValueError("message item must be a mapping")
        role = item.get("role")
        if role not in _VALID_ROLES:
            raise ValueError(f"unsupported role: {role!r}")
        content = item.get("content")
        raw_tool_calls = item.get("tool_calls")
        if role == "assistant" and raw_tool_calls:
            if content is not None and not isinstance(content, str):
                raise ValueError("assistant content must be str or None")
            if not isinstance(raw_tool_calls, Sequence) or isinstance(raw_tool_calls, (str, bytes)):
                raise ValueError("assistant tool_calls must be a sequence")
            normalized_calls = [_normalize_tool_call(tc) for tc in raw_tool_calls]
            if not normalized_calls:
                raise ValueError("assistant tool_calls cannot be empty")
            msg: dict[str, Any] = {"role": "assistant", "content": content, "tool_calls": normalized_calls}
        else:
            if not isinstance(content, str):
                raise ValueError(f"{role} content must be a string")
            msg = {"role": role, "content": content}
        if role == "tool":
            tool_call_id = item.get("tool_call_id")
            if not isinstance(tool_call_id, str) or not tool_call_id.strip():
                raise ValueError("tool message requires non-empty tool_call_id")
            msg["tool_call_id"] = tool_call_id.strip()
        name = item.get("name")
        if name is not None:
            if not isinstance(name, str) or not name.strip():
                raise ValueError("message name must be non-empty string")
            msg["name"] = name.strip()
        wire_messages.append(msg)
    return wire_messages


async def get_llm_config() -> dict[str, Any]:
    """返回 {provider, api_key, base_url, model, source}; source ∈ db|env|none。"""
    cfg = get_settings()
    merged = resolve_llm_config(cfg)
    try:
        from app.db import SessionLocal
        from app.models import AppSetting

        async with SessionLocal() as session:
            from app.services.recovery_control import require_normal
            await require_normal(session)
            row = (await session.execute(select(AppSetting).where(AppSetting.key == "llm"))).scalar_one_or_none()
        if row and isinstance(row.value, dict):
            merged = resolve_llm_config(cfg, open_setting("llm", row.value))
        elif row:
            raise SecretStorageError()
    except SecretStorageError:
        set_llm_config_cache({})
        record_failure(FailureCode.CONFIG_DENIED)
        raise
    except Exception:
        set_llm_config_cache({})
        record_failure(FailureCode.CONFIG_READ)
        raise SecretStorageError() from None
    set_llm_config_cache(merged)
    return merged


def set_llm_config_cache(value: dict[str, Any] | None) -> None:
    """Keep only boolean synchronous readiness hints, never a credential/config cache."""
    global _CACHE
    _CACHE = None if value is None else {"provider": bool(value.get("provider")), "api_key": bool(value.get("api_key"))}


LLM_SHARING_SETTING_KEY = "llm_sharing"


def workspace_llm_setting_key(workspace_id: int) -> str:
    return f"ws:{workspace_id}:llm"


async def get_llm_sharing_config() -> dict[str, Any]:
    """Return owner-controlled sharing policy for non-owner registered workspaces."""
    cfg = get_settings()
    default = {
        "enabled": False,
        "per_workspace_daily_limit_cny": str(cfg.private_llm_daily_budget_cny or "10"),
    }
    try:
        from app.db import SessionLocal
        from app.models import AppSetting

        async with SessionLocal() as session:
            row = (
                await session.execute(select(AppSetting).where(AppSetting.key == LLM_SHARING_SETTING_KEY))
            ).scalar_one_or_none()
        if row and isinstance(row.value, dict):
            return {
                "enabled": bool(row.value.get("enabled", False)),
                "per_workspace_daily_limit_cny": str(
                    row.value.get("per_workspace_daily_limit_cny") or default["per_workspace_daily_limit_cny"]
                ),
            }
    except Exception:
        return default
    return default


async def get_workspace_llm_config(workspace_id: int | None, *, is_owner: bool = True) -> dict[str, Any]:
    """Resolve effective LLM config for a workspace: BYOK -> Owner/Shared default -> none."""
    if workspace_id is not None:
        key = workspace_llm_setting_key(workspace_id)
        try:
            from app.db import SessionLocal
            from app.models import AppSetting

            async with SessionLocal() as session:
                row = (await session.execute(select(AppSetting).where(AppSetting.key == key))).scalar_one_or_none()
            if row and isinstance(row.value, dict):
                opened = open_setting(key, row.value)
                if opened.get("provider") and opened.get("api_key"):
                    return {
                        "provider": opened.get("provider", ""),
                        "base_url": opened.get("base_url", ""),
                        "model": opened.get("model", ""),
                        "api_key": opened.get("api_key", ""),
                        "source": "byok",
                    }
        except SecretStorageError:
            raise
        except Exception:
            pass

    global_cfg = await get_llm_config()
    has_global = bool(global_cfg.get("provider") and global_cfg.get("api_key"))
    if has_global:
        if is_owner:
            return {**global_cfg, "source": "owner_default"}
        sharing = await get_llm_sharing_config()
        if sharing["enabled"]:
            return {
                **global_cfg,
                "source": "shared",
                "daily_limit_cny": sharing["per_workspace_daily_limit_cny"],
            }

    return {"provider": "", "base_url": "", "model": "", "api_key": "", "source": "none"}


class AgentAdapter:
    """Stateless LLM gateway adapter. Every call owns its isolated diagnostic state."""

    async def _effective(self) -> dict[str, Any]:
        return await get_llm_config()

    async def _effective_for_workspace(self, workspace_id: int) -> dict[str, Any]:
        is_owner = False
        account_id: int | None = None
        try:
            from sqlalchemy import or_

            from app.db import SessionLocal
            from app.models.auth import AuthAccount
            from app.models.workspace import Workspace
            from app.services.local_credentials import tenant_workspace_ids

            async with SessionLocal() as session:
                ws = await session.get(Workspace, workspace_id)
                acct: AuthAccount | None = None
                if ws is not None and ws.owner_account_id is not None:
                    acct = await session.get(AuthAccount, ws.owner_account_id)
                if acct is None:
                    acct = (
                        await session.execute(
                            select(AuthAccount).where(AuthAccount.workspace_id == workspace_id)
                        )
                    ).scalar_one_or_none()
                if acct is not None:
                    is_owner = bool(acct.is_owner)
                    account_id = int(acct.id)
                elif ws is not None:
                    isolated = await session.scalar(
                        select(Workspace.id).where(
                            Workspace.id == workspace_id,
                            or_(
                                Workspace.id.in_(tenant_workspace_ids()),
                                Workspace.slug.like("u-%"),
                            ),
                        )
                    )
                    if isolated is None and ws.owner_account_id is None and ws.slug == get_settings().default_workspace_slug:
                        is_owner = True
                    elif isolated is None and ws.owner_account_id is None and ws.slug.startswith("test-"):
                        is_owner = True
        except Exception:
            is_owner = False
        resolved = await get_workspace_llm_config(workspace_id, is_owner=is_owner)
        if account_id is not None and "account_id" not in resolved:
            resolved = {**resolved, "account_id": account_id}
        return resolved

    @property
    def active(self) -> bool:
        """同步快捷判断: 缓存可用用缓存, 否则 env。保存配置后会 set_llm_config_cache 刷新。"""
        cfg = _CACHE
        if cfg is None:
            s = get_settings()
            return bool(s.llm_provider and s.llm_api_key)
        return bool(cfg.get("provider") and cfg.get("api_key"))

    async def complete(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        cfg: dict[str, Any] | None = None,
        tools: Sequence[Mapping[str, Any]] | None = None,
        tool_choice: str | Mapping[str, Any] | None = None,
        json_mode: bool = False,
        response_format: Mapping[str, Any] | None = None,
        timeout: float = 60.0,
        trace: Any = None,
        session: Any = None,
        span_name: str | None = None,
        reasoning_effort: str | None = None,
        stream: bool = False,
        total_timeout: float | None = None,
        first_content_timeout: float | None = None,
        on_content=None,
        on_reasoning=None,
        billing_scope: BillingScope | None = None,
        billing_override: Any = None,
        meta_sink: dict[str, Any] | None = None,
        prompt_bundle: str | None = None,
        cache_prefix: bool = True,
        prompt_cache_key: str | None = None,
    ) -> LLMCallResult:
        """Send a native multi-turn messages sequence and return an immutable LLMCallResult."""
        call_meta: dict[str, Any] = meta_sink if meta_sink is not None else {}
        call_meta.clear()
        if billing_scope is None and trace is not None and getattr(trace, "workspace_id", None) is not None:
            billing_scope = BillingScope(trace.workspace_id, f"trace:{trace.id}:{span_name or 'llm'}")
        if cfg is None:
            ws_id = billing_scope.workspace_id if billing_scope is not None else None
            effective_fn = getattr(self._effective, "__func__", self._effective)
            if ws_id is not None and effective_fn is _DEFAULT_ADAPTER_EFFECTIVE:
                cfg = await self._effective_for_workspace(ws_id)
            else:
                cfg = await self._effective()
        try:
            wire_messages = normalize_messages(messages)
        except ValueError:
            return LLMCallResult(ok=False, error={"kind": "configuration"}, meta=call_meta)
        if not (cfg.get("provider") and cfg.get("api_key") and cfg.get("base_url")):
            return LLMCallResult(ok=False, error={"kind": "configuration"}, meta=call_meta)
        if total_timeout is not None and (
            not stream
            or type(total_timeout) not in (int, float)
            or not 0 < total_timeout <= MAX_STUDY_TIMEOUT_SECONDS
            or not math.isfinite(total_timeout)
        ):
            return LLMCallResult(ok=False, error={"kind": "configuration"}, meta=call_meta)
        if first_content_timeout is not None and (
            not stream
            or type(first_content_timeout) not in (int, float)
            or not 0 < first_content_timeout <= MAX_STUDY_TIMEOUT_SECONDS
            or not math.isfinite(first_content_timeout)
        ):
            return LLMCallResult(ok=False, error={"kind": "configuration"}, meta=call_meta)
        if response_format is not None and not isinstance(response_format, Mapping):
            return LLMCallResult(ok=False, error={"kind": "configuration"}, meta=call_meta)
        if tools is not None and (
            not isinstance(tools, Sequence)
            or isinstance(tools, (str, bytes))
            or len(tools) == 0
            or len(tools) > 64
            or any(not isinstance(t, Mapping) for t in tools)
        ):
            return LLMCallResult(ok=False, error={"kind": "configuration"}, meta=call_meta)

        headers = {"Authorization": f"Bearer {cfg['api_key']}"}
        payload: dict[str, Any] = {
            "model": cfg.get("model") or "",
            "messages": wire_messages,
            "temperature": 0.2,
        }
        payload["max_tokens"] = cfg.get("output_limit", get_settings().private_llm_max_output_tokens)
        if billing_scope is None and trace is not None and getattr(trace, "workspace_id", None) is not None:
            billing_scope = BillingScope(trace.workspace_id, f"trace:{trace.id}:{span_name or 'llm'}")
        effective_pck = prompt_cache_key
        if billing_scope is not None:
            raw_pck = prompt_cache_key or cfg.get("prompt_cache_key")
            if isinstance(raw_pck, str) and raw_pck.strip():
                prefix = f"ws:{billing_scope.workspace_id}:"
                effective_pck = raw_pck.strip() if raw_pck.strip().startswith(prefix) else f"{prefix}{raw_pck.strip()}"
        dialect = resolve_dialect(cfg.get("provider"), cfg.get("model"))
        dialect_meta = dialect.apply_request_options(
            payload,
            cfg=cfg,
            stream=stream,
            json_mode=json_mode,
            response_format=response_format,
            tools=tools,
            tool_choice=tool_choice,
            reasoning_effort=reasoning_effort,
            cache_prefix=cache_prefix,
            prompt_cache_key=effective_pck,
        )

        try:
            from app.services.prompt_registry import resolve_call_fingerprint

            fp = resolve_call_fingerprint(
                wire_messages,
                tools,
                explicit_bundle=prompt_bundle,
                span_name=span_name,
            )
            prompt_bundle_version: str = fp.bundle_version
            prompt_sha256: str | None = fp.prompt_sha256
            tool_schema_sha256: str | None = fp.tool_schema_sha256
        except Exception:
            prompt_bundle_version = "unregistered"
            prompt_sha256 = None
            tool_schema_sha256 = None

        t0 = time.perf_counter()
        retries = 0
        call_meta.update(
            transport_phase="request_not_yet_traced",
            response_headers_received=False,
            response_body_complete=False,
            transport_events=[],
            prompt_bundle_version=prompt_bundle_version,
            prompt_sha256=prompt_sha256,
            cache_control_applied=bool(dialect_meta.get("cache_control_applied")),
        )
        if dialect_meta.get("cache_breakpoints"):
            call_meta["cache_breakpoints"] = dialect_meta["cache_breakpoints"]
        if dialect_meta.get("prompt_cache_key"):
            call_meta["prompt_cache_key"] = dialect_meta["prompt_cache_key"]
        if tool_schema_sha256 is not None:
            call_meta["tool_schema_sha256"] = tool_schema_sha256
        request_kind = "UNKNOWN"

        async def record_transport_event(event: str, info: dict[str, Any]) -> None:
            nonlocal request_kind
            parts = event.split(".")
            if len(parts) != 3:
                return
            protocol, operation, outcome = parts
            if protocol not in {"connection", "proxy", "http11", "http2"} or outcome not in {"started", "complete", "failed"}:
                return
            if operation not in {
                "connect_tcp", "connect_unix_socket", "start_tls", "retry",
                "send_connection_init", "send_request_headers", "send_request_body",
                "receive_response_headers", "receive_response_body", "receive_remote_settings",
                "response_closed", "close",
            }:
                return
            is_http = protocol in {"http11", "http2"}
            if is_http and outcome == "started":
                method = getattr(info.get("request"), "method", None)
                if method in (b"CONNECT", "CONNECT"):
                    request_kind = "PROXY_CONNECT"
                elif method in (b"POST", "POST"):
                    request_kind = "TARGET_POST"
            kind = request_kind if is_http else "UNKNOWN"
            events = call_meta["transport_events"]
            if len(events) < 256:
                events.append({"event": event, "elapsed_ms": int((time.perf_counter() - t0) * 1000), "request_kind": kind})
            else:
                call_meta["transport_events_truncated"] = True
            if operation not in {"response_closed", "close"} and not (
                call_meta.get("stream_done") and call_meta.get("response_body_complete")
            ):
                call_meta["transport_phase"] = kind.lower() + ":" + event if is_http else event

        async def record_response_headers(response: httpx.Response) -> None:
            from app.services.project_autopilot_sources import retry_seconds, safe_request_id

            call_meta.update(
                status=response.status_code,
                transport_phase="reading_response_body",
                response_headers_received=True,
                response_headers_ms=int((time.perf_counter() - t0) * 1000),
            )
            request_id = safe_request_id(response.headers.get("x-request-id") or response.headers.get("request-id"))
            if request_id:
                call_meta["request_id"] = request_id
            retry_after = retry_seconds(response.headers.get("retry-after"))
            if retry_after is not None:
                call_meta["retry_after"] = retry_after
            media_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if media_type:
                call_meta["content_type"] = media_type if media_type in {
                    "application/json", "application/problem+json", "text/plain", "text/html",
                    "text/event-stream", "application/octet-stream",
                } else "other"

        try:
            ModelOutboundPolicy.deployment().endpoint(cfg["base_url"])
        except OutboundPolicyError as exc:
            exc.request_meta = dict(call_meta)
            raise
        try:
            call_id = await reserve(
                billing_scope,
                cfg,
                wire_messages,
                payload["max_tokens"],
                tools=tools,
                billing_override=billing_override,
            )
        except BudgetPolicyError as exc:
            exc.request_meta = dict(call_meta)
            raise
        call_meta["billing_call_id"] = call_id

        t0 = time.perf_counter()
        charge = None
        billing_usage: dict[str, Any] | None = None
        validated_usage: dict[str, int] | None = None
        cache_info: dict[str, Any] = {
            "cached_tokens": 0,
            "cache_creation_tokens": 0,
            "cache_hit_rate": None,
            "cache_reported": False,
        }
        error_info: dict[str, Any] | None = None
        ok = False
        content_out: str | None = None
        tool_calls_out: tuple[ToolCallItem, ...] = ()

        raw_error_body: bytes | None = None
        upstream_error_info: dict[str, str] | None = None
        outbound_reason_code: str | None = None
        try:
            if stream:
                reader = ChatCompletionStream(
                    call_meta,
                    t0,
                    first_content_timeout=first_content_timeout,
                    allow_tools=bool(tools),
                )
                try:
                    async with asyncio.timeout(timeout if total_timeout is None else total_timeout):
                        async with model_client(cfg["base_url"], timeout=timeout, event_hooks={"response": [record_response_headers]}) as client:
                            async with client.stream(
                                "POST",
                                f"{cfg['base_url'].rstrip('/')}/chat/completions",
                                headers=headers,
                                json=payload,
                                extensions={"trace": record_transport_event},
                            ) as resp:
                                if resp.status_code >= 400:
                                    try:
                                        chunks = bytearray()
                                        async for chunk in resp.aiter_bytes():
                                            chunks.extend(chunk)
                                            if len(chunks) >= 8192:
                                                break
                                        raw_error_body = bytes(chunks[:8192])
                                    except Exception:
                                        raw_error_body = None
                                resp.raise_for_status()
                                stream_result = (
                                    await reader.read(resp, on_content, on_reasoning)
                                    if (on_content or on_reasoning)
                                    else await reader.read(resp)
                                )
                    content_out = stream_result.get("content")
                    raw_stream_tools = stream_result.get("tool_calls")
                    if raw_stream_tools is not None:
                        if not isinstance(raw_stream_tools, list):
                            raise ValueError("invalid stream tool_calls")
                        if raw_stream_tools:
                            if not tools:
                                raise ValueError("unsolicited tool_calls in non-tool request")
                            tool_calls_out = _parse_response_tool_calls(raw_stream_tools)
                    if call_meta.get("finish_reason") == "tool_calls" and not tool_calls_out:
                        raise ValueError("finish_reason=tool_calls without tool_calls")
                    ok = True
                finally:
                    validated_usage = reader.usage
                    billing_usage = reader.billing_usage
                    cache_info = dict(getattr(reader, "cache_info", cache_info))
                    if getattr(reader, "reported_model", None):
                        call_meta["reported_model"] = reader.reported_model
            else:
                async with model_client(cfg["base_url"], timeout=timeout, event_hooks={"response": [record_response_headers]}) as client:
                    resp = await client.post(
                        f"{cfg['base_url'].rstrip('/')}/chat/completions",
                        headers=headers,
                        json=payload,
                        extensions={"trace": record_transport_event},
                    )
                    from app.services.project_autopilot_sources import safe_request_id

                    call_meta.update(
                        response_body_complete=True,
                        transport_phase="response_body_received",
                        response_body_ms=int((time.perf_counter() - t0) * 1000),
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    model_identity = safe_request_id(data.get("model"))
                    if model_identity:
                        call_meta["reported_model"] = model_identity
                    reported_usage = data.get("usage")
                    b_usage, s_usage, parsed_cache = extract_usage_metrics(
                        reported_usage if isinstance(reported_usage, Mapping) else None
                    )
                    billing_usage = b_usage
                    validated_usage = s_usage
                    cache_info = parsed_cache
                    if not call_meta.get("request_id"):
                        response_id = safe_request_id(data.get("id"))
                        if response_id:
                            call_meta["request_id"] = response_id
                    choice = data["choices"][0]
                    finish = choice.get("finish_reason")
                    if finish in ("stop", "length", "content_filter", "tool_calls", "function_call"):
                        call_meta["finish_reason"] = finish
                    message_obj = choice["message"]
                    raw_msg_tools = message_obj.get("tool_calls")
                    if raw_msg_tools is not None:
                        if not isinstance(raw_msg_tools, list):
                            raise ValueError("invalid response tool_calls")
                        if raw_msg_tools:
                            if not tools:
                                raise ValueError("unsolicited tool_calls in non-tool request")
                            tool_calls_out = _parse_response_tool_calls(raw_msg_tools)
                    if finish == "tool_calls" and not tool_calls_out:
                        raise ValueError("finish_reason=tool_calls without tool_calls")
                    content = message_obj.get("content")
                    if isinstance(content, str):
                        call_meta.update(
                            output_chars=len(content),
                            output_bytes=len(content.encode()),
                            output_sha256=hashlib.sha256(content.encode()).hexdigest(),
                        )
                    if tool_calls_out:
                        content_out = content if isinstance(content, str) else None
                    else:
                        if not isinstance(content, str) or not content.strip():
                            raise ValueError("invalid completion content")
                        content_out = content
                    ok = True
        except OutboundPolicyError as exc:
            outbound_reason_code = getattr(exc, "reason_code", "MODEL_OUTBOUND_POLICY")
            error_info = {"kind": "outbound_policy", "code": "MODEL_OUTBOUND_POLICY"}
            exc.request_meta = dict(call_meta)
            raise
        except (httpx.TimeoutException, TimeoutError):
            error_info = {"kind": "timeout"}
        except httpx.HTTPStatusError as exc:
            error_info = {"kind": "http", "status": exc.response.status_code}
            error_info.update({key: call_meta[key] for key in ("request_id", "retry_after") if key in call_meta})
            body_bytes = raw_error_body
            if body_bytes is None:
                try:
                    body_bytes = exc.response.content[:8192]
                except Exception:
                    body_bytes = None
            parsed_upstream = parse_upstream_error_body(body_bytes)
            if parsed_upstream:
                upstream_error_info = parsed_upstream
            err_body = ""
            if exc.response.status_code in (400, 413, 422):
                try:
                    err_body = (body_bytes or b"")[:4096].decode("utf-8", errors="replace").lower()
                except Exception:
                    err_body = ""
                if exc.response.status_code == 413 or any(tok in err_body for tok in CONTEXT_LENGTH_MARKERS):
                    error_info["context_too_long"] = True
            if exc.response.status_code in (400, 422) and (
                isinstance(payload.get("response_format"), Mapping) or payload.get("tools")
            ):
                non_feature_400 = bool(error_info.get("context_too_long")) or any(
                    tok in err_body
                    for tok in (
                        "content_filter",
                        "content management policy",
                        "insufficient_quota",
                        "model_not_found",
                        "invalid_api_key",
                    )
                )
                if (
                    exc.response.status_code == 400
                    and isinstance(payload.get("response_format"), Mapping)
                    and payload["response_format"].get("type") == "json_schema"
                ):
                    schema_markers = (
                        "response_format",
                        "json_schema",
                        "invalid_json_schema",
                        "structured outputs",
                        "strict",
                    )
                    if not non_feature_400 and any(tok in err_body for tok in schema_markers):
                        error_info["schema_rejected"] = True
                if payload.get("tools"):
                    tool_markers = (
                        "tools",
                        "tool_choice",
                        "tool_use",
                        "function calling",
                        "function_call",
                        "not support tool",
                        "does not support tools",
                    )
                    if not non_feature_400 and any(tok in err_body for tok in tool_markers):
                        error_info["tools_rejected"] = True
        except httpx.RequestError:
            error_info = {"kind": "network"}
        except StreamFailure as exc:
            error_info = {"kind": exc.kind}
        except asyncio.CancelledError:
            error_info = {"kind": "cancelled"}
            raise
        except Exception:
            record_failure(FailureCode.ADAPTER_FAILED)
            error_info = {"kind": "invalid_response"}
        finally:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            usage_for_metric = validated_usage or {}
            total_tokens = usage_for_metric.get("total_tokens") or 0
            has_output = (
                bool(ok and (content_out or tool_calls_out))
                or "first_content_ms" in call_meta
                or "first_tool_call_ms" in call_meta
                or bool(call_meta.get("output_chars"))
            )
            rejected_before_exec = bool(
                error_info
                and (error_info.get("schema_rejected") or error_info.get("tools_rejected"))
                and not has_output
                and billing_usage is None
            )
            settlement = asyncio.create_task(
                settle(
                    call_id,
                    billing_usage,
                    has_output=has_output,
                    rejected_before_execution=rejected_before_exec,
                )
            )
            try:
                charge = await asyncio.shield(settlement)
            except BudgetPolicyError as exc:
                call_meta.update(billing_phase="settlement", billing_call_id=call_id, cost_basis="unknown")
                error_info = {"kind": "billing_settlement", "code": exc.code}
                exc.usage = {k: v for k, v in (billing_usage or {}).items() if type(v) is int and v >= 0}
                exc.request_meta = dict(call_meta)
                raise
            except asyncio.CancelledError:
                charge = await settlement
                raise
            cost_val = charge.actual_nano_cny / 1_000_000_000 if charge.actual_nano_cny is not None else None
            savings_nano = getattr(charge, "cache_savings_nano_cny", 0) or 0
            cache_savings_cny = (
                round(savings_nano / 1_000_000_000, 9)
                if getattr(charge, "billing_mode", "metered") == "metered" and cost_val is not None
                else None
            )
            if getattr(charge, "billing_mode", "metered") == "token_only":
                cost_basis = "token_only"
            else:
                cost_basis = "configured_price" if cost_val is not None else "unknown"
            cached_tokens_val = int(cache_info.get("cached_tokens") or 0)
            cache_creation_val = int(cache_info.get("cache_creation_tokens") or 0)
            cache_hit_rate_val = cache_info.get("cache_hit_rate")
            call_meta.update(
                cost_cny=cost_val,
                cost_basis=cost_basis,
                billing_state=charge.state,
                cached_tokens=cached_tokens_val,
                cache_creation_tokens=cache_creation_val,
                cache_hit_rate=cache_hit_rate_val,
                cache_savings_cny=cache_savings_cny,
            )
            if validated_usage is not None:
                call_meta["usage"] = validated_usage
            if error_info is not None:
                if error_info.get("kind") != "cancelled":
                    if outbound_reason_code:
                        classified_code = outbound_reason_code
                    else:
                        classified_code, _, _ = classify_llm_error(
                            error_info,
                            cfg=cfg,
                            upstream_error=upstream_error_info,
                            stream_error=call_meta.get("stream_error"),
                        )
                    call_meta["error_code"] = classified_code
                call_meta["error"] = error_info
            ttft_ms = (
                call_meta.get("first_content_ms") or call_meta.get("first_tool_call_ms")
                if stream
                else call_meta.get("response_headers_ms")
            )
            if trace is not None and session is not None:
                try:
                    from app.services.tracing import add_span

                    detail = {
                        "agent": True,
                        "provider": cfg.get("provider"),
                        "model": cfg.get("model") or "",
                        "total_tokens": total_tokens,
                        "prompt_tokens": usage_for_metric.get("prompt_tokens"),
                        "completion_tokens": usage_for_metric.get("completion_tokens"),
                        "cached_tokens": cached_tokens_val,
                        "cache_creation_tokens": cache_creation_val,
                        "cache_hit_rate": cache_hit_rate_val,
                        "cache_savings_cny": cache_savings_cny,
                        "retry": retries,
                        "ok": ok,
                        "cost_note": cost_basis,
                        "billing_call_id": call_id,
                        "prompt_bundle_version": prompt_bundle_version,
                        "prompt_sha256": prompt_sha256,
                    }
                    if tool_schema_sha256 is not None:
                        detail["tool_schema_sha256"] = tool_schema_sha256
                    add_span(
                        session,
                        trace,
                        span_name or f"llm:{cfg.get('model') or 'unknown'}",
                        duration_ms=duration_ms,
                        cost_cny=cost_val or 0.0,
                        detail=detail,
                        status="OK" if ok else "ERROR",
                    )
                except Exception:
                    record_failure(FailureCode.SPAN_WRITE)
            metric_error = (error_info or {}).get("kind")
            if not ok and not metric_error:
                metric_error = "unclassified"
            stream_code = call_meta.get("stream_error")
            if metric_error and isinstance(stream_code, str) and stream_code.isidentifier() and len(stream_code) <= 32:
                metric_error = f"{metric_error}:{stream_code}"
            try:
                await self._record_metric(
                    kind=span_name or "llm",
                    provider=cfg.get("provider"),
                    model=cfg.get("model"),
                    duration_ms=duration_ms,
                    ttft_ms=ttft_ms,
                    usage=usage_for_metric,
                    ok=ok,
                    error_kind=metric_error,
                    finish_reason=call_meta.get("finish_reason"),
                    stream=bool(stream),
                    session=session,
                    cost_cny=cost_val,
                    cost_basis=cost_basis,
                    billing_call_id=call_id,
                    workspace_id=billing_scope.workspace_id if billing_scope else None,
                    prompt_bundle_version=prompt_bundle_version,
                    prompt_sha256=prompt_sha256,
                    tool_schema_sha256=tool_schema_sha256,
                    cached_tokens=cached_tokens_val,
                    cache_creation_tokens=cache_creation_val,
                    cache_hit_rate=cache_hit_rate_val,
                    cache_savings_cny=cache_savings_cny,
                )
            except Exception:
                record_failure(FailureCode.METRIC_WRITE)

        return LLMCallResult(
            ok=ok,
            content=content_out if ok else None,
            tool_calls=tool_calls_out if ok else (),
            finish_reason=call_meta.get("finish_reason"),
            usage=validated_usage,
            error=None if ok else error_info,
            meta=call_meta,
            upstream_error=None if ok else upstream_error_info,
        )

    async def complete_structured(
        self,
        messages: Sequence[Mapping[str, Any]],
        schema: type[Any],
        *,
        cfg: dict[str, Any] | None = None,
        repair_shots: int = 0,
        billing_scope: BillingScope | None = None,
        prompt_bundle: str | None = None,
        **kwargs: Any,
    ):
        """Schema-constrained completion (`json_schema` strict -> `json_object` + optional repair, B8)."""
        from app.services.structured_output import run_structured_completion

        return await run_structured_completion(
            self,
            messages,
            schema,
            cfg=cfg,
            repair_shots=repair_shots,
            billing_scope=billing_scope,
            prompt_bundle=prompt_bundle,
            **kwargs,
        )

    async def _record_metric(
        self,
        *,
        kind: str,
        provider: str | None,
        model: str | None,
        duration_ms: int,
        ttft_ms: int | None,
        usage: dict,
        ok: bool,
        error_kind: str | None,
        finish_reason: str | None,
        stream: bool,
        session: Any | None,
        cost_cny: float | None,
        cost_basis: str,
        billing_call_id: str,
        workspace_id: int | None,
        prompt_bundle_version: str | None = None,
        prompt_sha256: str | None = None,
        tool_schema_sha256: str | None = None,
        cached_tokens: int = 0,
        cache_creation_tokens: int = 0,
        cache_hit_rate: float | None = None,
        cache_savings_cny: float | None = None,
    ) -> None:
        """写入 agent_metrics 一行。优先复用调用方会话; 否则开独立会话提交。"""
        from app.models.metric import AgentMetric
        from app.observability import current_correlation_id, current_trace_id

        try:
            from app.services.prometheus_metrics import record_llm_call

            record_llm_call(
                provider=provider,
                model=model,
                kind=kind,
                ok=ok,
                duration_ms=duration_ms,
                ttft_ms=ttft_ms,
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                cached_tokens=cached_tokens,
                cache_savings_cny=cache_savings_cny,
                error_kind=error_kind,
            )
        except Exception:
            pass

        metric = AgentMetric(
            kind=(kind or "llm")[:48],
            provider=(provider or "")[:48] or None,
            model=(model or "")[:120] or None,
            duration_ms=int(duration_ms),
            ttft_ms=int(ttft_ms) if ttft_ms is not None else None,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            total_tokens=usage.get("total_tokens") or 0,
            cached_tokens=max(0, int(cached_tokens or 0)),
            cache_creation_tokens=max(0, int(cache_creation_tokens or 0)),
            cache_hit_rate=cache_hit_rate,
            cache_savings_cny=cache_savings_cny,
            cost_cny=cost_cny,
            cost_basis=cost_basis,
            billing_call_id=billing_call_id,
            workspace_id=workspace_id,
            ok=bool(ok),
            error_kind=(error_kind or "")[:48] or None,
            finish_reason=(finish_reason or "")[:32] or None,
            stream=bool(stream),
            correlation_id=(current_correlation_id() or "")[:128] or None,
            trace_id=(current_trace_id() or "")[:128] or None,
            prompt_bundle_version=(prompt_bundle_version or "")[:80] or None,
            prompt_sha256=(prompt_sha256 or "")[:64] or None,
            tool_schema_sha256=(tool_schema_sha256 or "")[:64] or None,
        )
        if session is not None:
            session.add(metric)
            return
        from app.db import SessionLocal

        async with SessionLocal() as own:
            own.add(metric)
            await own.commit()


def is_context_length_result(result: Any) -> bool:
    """Return True when an LLMCallResult failed due to context window / prompt length limit."""
    if result is None or getattr(result, "ok", False):
        return False
    meta = getattr(result, "meta", None) or {}
    if meta.get("error_code") == "LLM_CONTEXT_TOO_LONG":
        return True
    err = getattr(result, "error", None) or {}
    if err.get("context_too_long") is True:
        return True
    code, _, _ = classify_llm_error(
        err,
        upstream_error=getattr(result, "upstream_error", None),
        stream_error=meta.get("stream_error"),
    )
    return code == "LLM_CONTEXT_TOO_LONG"


_DEFAULT_ADAPTER_EFFECTIVE = AgentAdapter._effective
adapter = AgentAdapter()
