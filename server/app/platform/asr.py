"""Cloud ASR (Speech-to-Text) encrypted settings and OpenAI-compatible transcription client.

Default preset: SiliconFlow (`FunAudioLLM/SenseVoiceSmall`) via
`POST https://api.siliconflow.cn/v1/audio/transcriptions` (multipart/form-data).
All outbound calls pass through `app.platform.security.outbound` (SSRF & DNS rebinding protection).
"""
from __future__ import annotations

import os
import time
from typing import Any

import httpx
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppSetting
from app.platform.auth.secret_storage import open_setting, seal_setting
from app.platform.security.outbound import OutboundPolicyError, model_client, validate_model_url

MAX_ASR_AUDIO_BYTES = 5 * 1024 * 1024  # 5 MB (~60s WebM/Opus or MP3)
ASR_REQUEST_TIMEOUT_SECONDS = 35.0

ASR_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "id": "siliconflow",
        "label_zh": "硅基流动 SiliconFlow（推荐）",
        "label_en": "SiliconFlow (Recommended)",
        "base_url": "https://api.siliconflow.cn/v1/audio/transcriptions",
        "model": "FunAudioLLM/SenseVoiceSmall",
        "models": ["FunAudioLLM/SenseVoiceSmall", "TeleAI/TeleSpeechASR"],
        "key_placeholder": "sk-...",
    },
    {
        "id": "openai",
        "label_zh": "OpenAI Whisper",
        "label_en": "OpenAI Whisper",
        "base_url": "https://api.openai.com/v1/audio/transcriptions",
        "model": "whisper-1",
        "models": ["whisper-1", "gpt-4o-mini-transcribe"],
        "key_placeholder": "sk-...",
    },
    {
        "id": "custom",
        "label_zh": "自定义 OpenAI 兼容 ASR",
        "label_en": "Custom OpenAI-Compatible ASR",
        "base_url": "",
        "model": "FunAudioLLM/SenseVoiceSmall",
        "models": [],
        "key_placeholder": "API Key",
    },
)

DEFAULT_ASR_PROVIDER = "siliconflow"
DEFAULT_ASR_BASE_URL = "https://api.siliconflow.cn/v1/audio/transcriptions"
DEFAULT_ASR_MODEL = "FunAudioLLM/SenseVoiceSmall"

ALLOWED_AUDIO_CONTENT_TYPES = frozenset({
    "audio/webm",
    "audio/ogg",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/flac",
    "video/webm",
    "application/octet-stream",
})
ALLOWED_AUDIO_EXTENSIONS = frozenset({".webm", ".ogg", ".mp4", ".m4a", ".mp3", ".wav", ".flac", ".opus"})


class AsrError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _env_asr_config() -> dict[str, Any]:
    api_key = (os.environ.get("ASR_API_KEY") or os.environ.get("SILICONFLOW_API_KEY") or "").strip()
    base_url = (os.environ.get("ASR_BASE_URL") or DEFAULT_ASR_BASE_URL).strip()
    model = (os.environ.get("ASR_MODEL") or DEFAULT_ASR_MODEL).strip()
    provider = (os.environ.get("ASR_PROVIDER") or DEFAULT_ASR_PROVIDER).strip()
    return {
        "provider": provider or DEFAULT_ASR_PROVIDER,
        "base_url": base_url or DEFAULT_ASR_BASE_URL,
        "model": model or DEFAULT_ASR_MODEL,
        "api_key": api_key,
        "source": "env" if api_key else "none",
    }


def _mask_key(key: str) -> str:
    clean = key.strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "*" * len(clean)
    return f"{clean[:4]}…{clean[-4:]}"


_ASR_SEAL_CONTEXT = "llm:asr"


def _open_asr_raw(ws_key: str, value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    raw_key = value.get("api_key")
    if isinstance(raw_key, dict) and "$secret" in raw_key:
        try:
            opened = open_setting(_ASR_SEAL_CONTEXT, value)
            if isinstance(opened, dict):
                return opened
        except Exception:
            pass
        return open_setting(ws_key, value)
    return dict(value)


def _seal_asr_payload(ws_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    if os.environ.get("CAREERPILOT_SECRETS_KEY"):
        return seal_setting(_ASR_SEAL_CONTEXT, payload)
    return seal_setting(ws_key, payload)


async def resolve_asr_config(session: AsyncSession, workspace_id: int) -> dict[str, Any]:
    """Load effective ASR config: workspace AppSetting -> global AppSetting -> env vars."""
    ws_key = f"asr:{workspace_id}"
    row = await session.get(AppSetting, ws_key)
    if row is not None:
        raw = _open_asr_raw(ws_key, row.value)
        if isinstance(raw, dict) and raw.get("api_key"):
            return {
                "provider": str(raw.get("provider") or DEFAULT_ASR_PROVIDER),
                "base_url": str(raw.get("base_url") or DEFAULT_ASR_BASE_URL).strip(),
                "model": str(raw.get("model") or DEFAULT_ASR_MODEL).strip(),
                "api_key": str(raw.get("api_key") or "").strip(),
                "source": "workspace",
            }
    global_row = await session.get(AppSetting, "asr")
    if global_row is not None:
        raw = _open_asr_raw("asr", global_row.value)
        if isinstance(raw, dict) and raw.get("api_key"):
            return {
                "provider": str(raw.get("provider") or DEFAULT_ASR_PROVIDER),
                "base_url": str(raw.get("base_url") or DEFAULT_ASR_BASE_URL).strip(),
                "model": str(raw.get("model") or DEFAULT_ASR_MODEL).strip(),
                "api_key": str(raw.get("api_key") or "").strip(),
                "source": "global",
            }
    return _env_asr_config()


async def serialize_asr_settings(session: AsyncSession, workspace_id: int) -> dict[str, Any]:
    cfg = await resolve_asr_config(session, workspace_id)
    configured = bool(cfg.get("api_key"))
    return {
        "configured": configured,
        "active": configured,
        "api_key_set": configured,
        "provider": cfg.get("provider") or DEFAULT_ASR_PROVIDER,
        "base_url": cfg.get("base_url") or DEFAULT_ASR_BASE_URL,
        "model": cfg.get("model") or DEFAULT_ASR_MODEL,
        "key_masked": _mask_key(str(cfg.get("api_key") or "")),
        "source": cfg.get("source") or "none",
        "presets": list(ASR_PRESETS),
    }


async def save_workspace_asr_settings(
    session: AsyncSession,
    workspace_id: int,
    *,
    provider: str,
    base_url: str,
    model: str,
    api_key: str | None,
) -> dict[str, Any]:
    clean_url = base_url.strip()
    if not clean_url:
        raise AsrError("ASR_INVALID_URL", "请填写云端语音转写接口地址。", 422)
    await validate_model_url(clean_url)

    ws_key = f"asr:{workspace_id}"
    row = await session.get(AppSetting, ws_key)
    existing = _open_asr_raw(ws_key, row.value) if row is not None else {}
    effective_key = (api_key or "").strip() or str(existing.get("api_key") or "").strip()
    if not effective_key:
        raise AsrError("ASR_API_KEY_REQUIRED", "请填写语音识别 API Key（如硅基流动 SiliconFlow Key）。", 422)

    payload = {
        "provider": (provider or DEFAULT_ASR_PROVIDER).strip()[:40],
        "base_url": clean_url[:300],
        "model": (model or DEFAULT_ASR_MODEL).strip()[:160],
        "api_key": effective_key[:512],
    }
    sealed = _seal_asr_payload(ws_key, payload)
    if row is None:
        session.add(AppSetting(key=ws_key, value=sealed))
    else:
        row.value = sealed
    await session.commit()
    return await serialize_asr_settings(session, workspace_id)


async def reset_workspace_asr_settings(session: AsyncSession, workspace_id: int) -> dict[str, Any]:
    await session.execute(delete(AppSetting).where(AppSetting.key == f"asr:{workspace_id}"))
    await session.commit()
    return await serialize_asr_settings(session, workspace_id)


def _normalize_transcribe_url(raw_url: str) -> str:
    url = raw_url.strip().rstrip("/")
    if url.endswith("/audio/transcriptions"):
        return url
    if url.endswith("/v1"):
        return url + "/audio/transcriptions"
    return url


async def transcribe_audio_bytes(
    cfg: dict[str, Any],
    *,
    filename: str,
    content_type: str,
    data: bytes,
    language: str | None = None,
) -> dict[str, Any]:
    api_key = str(cfg.get("api_key") or "").strip()
    if not api_key:
        raise AsrError(
            "ASR_UNCONFIGURED",
            "尚未配置云端语音识别 API Key，请在设置页配置硅基流动 SenseVoiceSmall。",
            503,
        )
    url = _normalize_transcribe_url(str(cfg.get("base_url") or DEFAULT_ASR_BASE_URL))
    model = str(cfg.get("model") or DEFAULT_ASR_MODEL).strip() or DEFAULT_ASR_MODEL
    provider = str(cfg.get("provider") or DEFAULT_ASR_PROVIDER).strip() or DEFAULT_ASR_PROVIDER

    try:
        await validate_model_url(url)
    except OutboundPolicyError as exc:
        raise AsrError("ASR_OUTBOUND_BLOCKED", str(exc.detail or "ASR 地址被出站安全策略拒绝。"), 422) from exc

    form_data: dict[str, str] = {"model": model}
    if language and language.strip():
        form_data["language"] = language.strip()[:16]

    started = time.perf_counter()
    try:
        async with model_client(url, timeout=ASR_REQUEST_TIMEOUT_SECONDS) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}"},
                data=form_data,
                files={"file": (filename or "voice.webm", data, content_type or "audio/webm")},
            )
    except OutboundPolicyError as exc:
        raise AsrError("ASR_OUTBOUND_BLOCKED", str(exc.detail or "ASR 地址被出站安全策略拒绝。"), 422) from exc
    except httpx.TimeoutException as exc:
        raise AsrError("ASR_TIMEOUT", "云端语音转写超时，请缩短单次录音或稍后重试。", 504) from exc
    except httpx.HTTPError as exc:
        raise AsrError("ASR_NETWORK_ERROR", f"云端语音服务连接失败：{type(exc).__name__}", 502) from exc

    duration_ms = round((time.perf_counter() - started) * 1000, 1)
    if resp.status_code in (401, 403):
        raise AsrError("ASR_AUTH_FAILED", "云端语音识别 API Key 无效或无权限，请检查设置页配置。", 502)
    if resp.status_code == 429:
        raise AsrError("ASR_RATE_LIMITED", "云端语音服务触发限流，请稍后再试。", 429)
    if resp.status_code >= 400:
        raise AsrError(
            "ASR_UPSTREAM_ERROR",
            f"云端语音转写失败（HTTP {resp.status_code}），请检查模型名称与音频格式。",
            502,
        )

    text_val = ""
    try:
        parsed = resp.json()
        if isinstance(parsed, dict):
            text_val = str(parsed.get("text") or "").strip()
        elif isinstance(parsed, str):
            text_val = parsed.strip()
    except ValueError:
        text_val = resp.text.strip()

    return {
        "text": text_val,
        "model": model,
        "provider": provider,
        "duration_ms": duration_ms,
    }


async def test_asr_connection(cfg: dict[str, Any]) -> dict[str, Any]:
    """Validate outbound policy & reachability of the configured ASR provider without leaking credentials."""
    api_key = str(cfg.get("api_key") or "").strip()
    if not api_key:
        raise AsrError("ASR_UNCONFIGURED", "尚未配置云端语音识别 API Key。", 422)
    url = _normalize_transcribe_url(str(cfg.get("base_url") or DEFAULT_ASR_BASE_URL))
    await validate_model_url(url)

    # Probe /v1/models when endpoint follows OpenAI /v1/audio/transcriptions convention
    probe_url = url.replace("/audio/transcriptions", "/models") if url.endswith("/audio/transcriptions") else url
    started = time.perf_counter()
    try:
        async with model_client(probe_url, timeout=12.0) as client:
            resp = await client.get(probe_url, headers={"Authorization": f"Bearer {api_key}"})
    except OutboundPolicyError as exc:
        raise AsrError("ASR_OUTBOUND_BLOCKED", str(exc.detail or "ASR 地址被出站策略拦截。"), 422) from exc
    except httpx.TimeoutException as exc:
        raise AsrError("ASR_TIMEOUT", "连接语音服务超时。", 504) from exc
    except httpx.HTTPError as exc:
        raise AsrError("ASR_NETWORK_ERROR", f"无法连接语音服务：{type(exc).__name__}", 502) from exc

    latency_ms = round((time.perf_counter() - started) * 1000, 1)
    if resp.status_code in (401, 403):
        raise AsrError("ASR_AUTH_FAILED", "API Key 鉴权失败，请检查硅基流动/语音服务商密钥。", 422)
    if resp.status_code >= 500:
        raise AsrError("ASR_UPSTREAM_ERROR", f"语音服务上游异常（HTTP {resp.status_code}）。", 502)

    return {
        "ok": True,
        "provider": cfg.get("provider") or DEFAULT_ASR_PROVIDER,
        "model": cfg.get("model") or DEFAULT_ASR_MODEL,
        "latency_ms": latency_ms,
        "status_code": resp.status_code,
    }
