"""Tests for remote HTTP TTS (`app.platform.tts`) and podcast speech synthesis (`app.domains.podcast.voice`)."""
from __future__ import annotations

import json

import httpx
import pytest

from app.domains.podcast import voice
from app.platform import tts


def _fake_mp3_bytes(payload_size: int = 16_000, *, with_id3: bool = False) -> bytes:
    """Build valid MPEG-1 Layer III 128 kbps frame bytes for transport mocks."""
    # 0xFF 0xFB (MPEG-1 Layer III) 0x90 (128 kbps, 44.1 kHz) 0x00
    frame = b"\xff\xfb\x90\x00" + b"\x55" * max(256, payload_size - 4)
    if not with_id3:
        return frame
    return b"ID3\x03\x00\x00\x00\x00\x00\x0a" + (b"\x00" * 10) + frame


def _install_mock_tts_transport(monkeypatch: pytest.MonkeyPatch, handler) -> None:
    async def _allow_url(url: str):
        return None

    monkeypatch.setattr(tts, "validate_model_url", _allow_url)
    monkeypatch.setattr(
        tts,
        "model_client",
        lambda url, **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler), **kw),
    )


def test_bilingual_phrases_preserve_technical_terms_and_select_narrators():
    text = "先验证 FastAPI v2.1 的幂等键。\nUse Redis, e.g. for retries. Keep the gRPC method name."
    assert list(voice._speech_phrases(text, "bilingual")) == [
        ("先验证 FastAPI v2.1 的幂等键。", 280, "zh"),
        ("Use Redis, e.g. for retries.", 140, "en"),
        ("Keep the gRPC method name.", 280, "en"),
    ]
    assert {language for _, _, language in voice._speech_phrases(text, "en")} == {"en"}


def test_long_english_phrase_keeps_word_boundaries():
    text = "Retain the HTTP idempotency key during retries " * 12
    phrases = [phrase for phrase, _, _ in voice._speech_phrases(text, "en")]
    assert len(phrases) > 1
    assert all(len(phrase) <= voice._MAX_PHRASE_CHARS for phrase in phrases)
    assert " ".join(phrases) == text.strip()


@pytest.mark.asyncio
async def test_remote_tts_siliconflow_default_and_bilingual_concatenation(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "sk-sf-test-key")
    monkeypatch.delenv("TTS_API_KEY", raising=False)
    monkeypatch.delenv("TTS_BASE_URL", raising=False)
    monkeypatch.delenv("TTS_MODEL", raising=False)
    monkeypatch.setenv("TTS_VOICE_ZH", "FunAudioLLM/CosyVoice2-0.5B:alex")
    monkeypatch.setenv("TTS_VOICE_EN", "FunAudioLLM/CosyVoice2-0.5B:anna")

    requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        requests.append({"url": str(request.url), "auth": request.headers.get("Authorization"), "body": body})
        return httpx.Response(200, content=_fake_mp3_bytes(16_000, with_id3=True), headers={"content-type": "audio/mpeg"})

    _install_mock_tts_transport(monkeypatch, handler)

    audio, duration = await voice.render_mp3_in_worker("先看幂等键。\nThen check the event log.", "bilingual")
    assert len(requests) == 2
    assert all(r["url"] == "https://api.siliconflow.cn/v1/audio/speech" for r in requests)
    assert all(r["auth"] == "Bearer sk-sf-test-key" for r in requests)
    assert all(r["body"]["model"] == "FunAudioLLM/CosyVoice2-0.5B" for r in requests)
    assert all(r["body"]["response_format"] == "mp3" for r in requests)
    assert [r["body"]["voice"] for r in requests] == [
        "FunAudioLLM/CosyVoice2-0.5B:alex",
        "FunAudioLLM/CosyVoice2-0.5B:anna",
    ]
    assert voice._has_mp3_frame(audio)
    # Second chunk's ID3v2 header was stripped cleanly; 2 x 16,000 bytes at 128 kbps = 2.0s
    assert 1.9 <= duration <= 2.1


@pytest.mark.asyncio
async def test_remote_tts_fails_closed_when_api_key_missing(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("TTS_API_KEY", raising=False)
    monkeypatch.delenv("SILICONFLOW_API_KEY", raising=False)
    with pytest.raises(tts.TtsError) as exc_info:
        await tts.synthesize_speech("测试云端语音合成。")
    assert exc_info.value.code == "TTS_UNCONFIGURED"
    assert exc_info.value.status_code == 503

    with pytest.raises(voice.PodcastAudioError, match="API Key"):
        await voice.render_mp3_in_worker("测试云端语音合成。", "zh")


@pytest.mark.asyncio
async def test_remote_tts_blocks_ssrf_private_url_via_outbound_policy(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TTS_API_KEY", "sk-test")
    monkeypatch.setenv("TTS_BASE_URL", "http://127.0.0.1:9999/v1")
    with pytest.raises(tts.TtsError) as exc_info:
        await tts.synthesize_speech("SSRF guard check")
    assert exc_info.value.code == "TTS_OUTBOUND_BLOCKED"
    assert exc_info.value.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status_code", "expected_code"),
    [
        (401, "TTS_AUTH_FAILED"),
        (429, "TTS_RATE_LIMITED"),
        (500, "TTS_UPSTREAM_ERROR"),
    ],
)
async def test_remote_tts_fails_closed_on_upstream_http_errors(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    expected_code: str,
):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "sk-test")
    _install_mock_tts_transport(monkeypatch, lambda _req: httpx.Response(status_code, json={"error": "failed"}))
    with pytest.raises(tts.TtsError) as exc_info:
        await tts.synthesize_speech("测试上游异常。")
    assert exc_info.value.code == expected_code


@pytest.mark.asyncio
async def test_remote_tts_fails_closed_on_empty_or_invalid_audio(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "sk-test")

    _install_mock_tts_transport(monkeypatch, lambda _req: httpx.Response(200, content=b""))
    with pytest.raises(tts.TtsError) as exc_info:
        await tts.synthesize_speech("测试空音频。")
    assert exc_info.value.code == "TTS_EMPTY_AUDIO"

    _install_mock_tts_transport(monkeypatch, lambda _req: httpx.Response(200, content=b"not-valid-mp3-data" * 20))
    with pytest.raises(voice.PodcastAudioError, match="MP3"):
        await voice.render_mp3_in_worker("测试损坏音频。", "zh")


@pytest.mark.asyncio
async def test_worker_rejects_unsupported_language_before_starting():
    with pytest.raises(voice.PodcastAudioError, match="bilingual"):
        await voice.render_mp3_in_worker("Speak this sentence.", "fr")
