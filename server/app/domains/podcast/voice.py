"""Online podcast speech synthesis via OpenAI-compatible remote HTTP TTS."""
from __future__ import annotations

import asyncio
from collections.abc import Iterable
import os
import re
from typing import Any

from app.platform.tts import TtsError, resolve_tts_config, synthesize_speech

_DEFAULT_MP3_BIT_RATE = 128
_SYNTHESIS_TIMEOUT = 120.0
_MAX_SYNTHESIS_TIMEOUT = 600.0
_PER_SEGMENT_TIMEOUT = 60.0
_LANGUAGE_NAMES = {"zh": "普通话", "en": "英语"}
_LANGUAGES = (*_LANGUAGE_NAMES, "bilingual")
# Keep periods inside names and decimal numbers, and keep closing quotes with their sentence.
_SENTENCE_BREAK = re.compile(
    r'(?<=[。！？!?])(?![!?！？"”’」』）])|(?<=[.!?。！？]["”’」』])\s*'
    r'|(?<=\.)(?<![A-Za-z]\.[A-Za-z]\.)\s+'
)
_CLAUSE_BREAK = re.compile(r"(?<=[，、；：])|(?<=[,;:])(?=\s)")
_WORD_BREAK = re.compile(r"\s+|(?<=[\u3400-\u9fff])(?=[\u3400-\u9fff])")
_HAN = re.compile(r"[\u3400-\u9fff]")
_MAX_PHRASE_CHARS = 180
_MAX_TTS_SEGMENT_CHARS = 800
_MAX_REQUEST_BYTES = 48_000
_MAX_MP3_BYTES = 64 * 1024 * 1024
_OUTPUT_TOO_LARGE = "语音合成的音频超过大小限制。"

# MPEG Layer III bitrate tables (kbps) keyed by bitrate index (1..14)
_MPEG1_L3_BITRATES = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)
_MPEG2_L3_BITRATES = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0)


class PodcastAudioError(ValueError):
    """A safe message the episode job can expose to the user."""


def _speech_phrases(text: str, language: str) -> Iterable[tuple[str, int, str]]:
    """Yield text and pause milliseconds, keeping short sentences intact."""
    for paragraph in text.splitlines():
        sentences = [part.strip() for part in _SENTENCE_BREAK.split(paragraph) if part.strip()]
        for index, sentence in enumerate(sentences):
            if not any(character.isalnum() for character in sentence):
                continue
            spoken_language = language
            if language == "bilingual":
                han_count = len(_HAN.findall(sentence))
                latin_words = re.findall(r"[A-Za-z]+", sentence)
                spoken_language = "zh" if han_count and han_count >= len(latin_words) else "en"
            while len(sentence) > _MAX_PHRASE_CHARS:
                window = sentence[:_MAX_PHRASE_CHARS + 1]
                clauses = [match.start() for match in _CLAUSE_BREAK.finditer(window)]
                words = [match.start() for match in _WORD_BREAK.finditer(window)]
                cut = max((pos for pos in clauses if 60 <= pos <= _MAX_PHRASE_CHARS), default=0)
                if not cut:
                    cut = max(words, default=0)
                if not cut:
                    raise PodcastAudioError("讲稿包含无法分段的超长词语，请缩短后重试。")
                yield sentence[:cut].strip(), 90, spoken_language
                sentence = sentence[cut:].strip()
            if sentence:
                yield sentence, 280 if index == len(sentences) - 1 else 140, spoken_language


def _validate_request(text: str, language: str) -> bytes:
    if language not in _LANGUAGES:
        raise PodcastAudioError("语音语言必须为 zh、en 或 bilingual。")
    try:
        request = text.encode("utf-8")
    except UnicodeError:
        raise PodcastAudioError("讲稿包含无法编码的字符。") from None
    if len(request) > _MAX_REQUEST_BYTES:
        raise PodcastAudioError("讲稿超过语音合成的输入大小限制。")
    if not any(character.isalnum() for character in text):
        raise PodcastAudioError("讲稿没有可朗读的文字。")
    return request


def _group_tts_segments(
    text: str,
    language: str,
    *,
    max_chars: int = _MAX_TTS_SEGMENT_CHARS,
) -> list[tuple[str, str]]:
    """Merge consecutive same-language phrases into bounded remote TTS segments."""
    segments: list[tuple[str, str]] = []
    buf: list[str] = []
    buf_lang: str | None = None
    buf_len = 0

    for phrase, _pause_ms, spoken_lang in _speech_phrases(text, language):
        sep = " " if spoken_lang == "en" else ""
        added_len = len(phrase) + (len(sep) if buf else 0)
        if buf and (spoken_lang != buf_lang or buf_len + added_len > max_chars):
            joiner = " " if buf_lang == "en" else ""
            segments.append((joiner.join(buf), buf_lang or language))
            buf = [phrase]
            buf_lang = spoken_lang
            buf_len = len(phrase)
        else:
            buf.append(phrase)
            buf_lang = spoken_lang
            buf_len += added_len

    if buf and buf_lang is not None:
        joiner = " " if buf_lang == "en" else ""
        segments.append((joiner.join(buf), buf_lang))
    return segments


def _id3v2_header_size(audio: bytes | bytearray) -> int:
    if len(audio) >= 10 and audio[:3] == b"ID3":
        size = (
            ((audio[6] & 0x7F) << 21)
            | ((audio[7] & 0x7F) << 14)
            | ((audio[8] & 0x7F) << 7)
            | (audio[9] & 0x7F)
        )
        total = 10 + size
        if total < len(audio):
            return total
    return 0


def _first_mp3_frame_offset(audio: bytes | bytearray) -> int:
    offset = _id3v2_header_size(audio)
    limit = min(len(audio) - 3, offset + 4096)
    for pos in range(offset, max(offset, limit)):
        if (
            audio[pos] == 0xFF
            and audio[pos + 1] & 0xE6 == 0xE2  # sync and Layer III
            and audio[pos + 1] & 0x18 != 0x08  # reserved MPEG version
            and audio[pos + 2] & 0xF0 not in (0, 0xF0)  # valid bitrate
            and audio[pos + 2] & 0x0C != 0x0C  # valid sample rate
        ):
            return pos
    return -1


def _has_mp3_frame(audio: bytes | bytearray) -> bool:
    return len(audio) >= 192 and _first_mp3_frame_offset(audio) >= 0


def _mp3_bitrate_kbps(audio: bytes | bytearray) -> int:
    offset = _first_mp3_frame_offset(audio)
    if offset < 0:
        return _DEFAULT_MP3_BIT_RATE
    version_bits = (audio[offset + 1] >> 3) & 0x03
    bitrate_idx = (audio[offset + 2] >> 4) & 0x0F
    table = _MPEG1_L3_BITRATES if version_bits == 0x03 else _MPEG2_L3_BITRATES
    kbps = table[bitrate_idx]
    return kbps if kbps > 0 else _DEFAULT_MP3_BIT_RATE


def _mp3_duration(audio: bytes | bytearray) -> float:
    payload_bytes = max(0, len(audio) - _id3v2_header_size(audio))
    kbps = _mp3_bitrate_kbps(audio)
    return payload_bytes * 8 / (kbps * 1000)


def _voice_for_language(spoken_language: str, resolved_cfg: dict[str, str]) -> str:
    env_key = "TTS_VOICE_EN" if spoken_language == "en" else "TTS_VOICE_ZH"
    override = os.environ.get(env_key, "").strip()
    return override or resolved_cfg["voice"]


async def render_mp3_in_worker(
    text: str,
    language: str = "zh",
    *,
    cfg: dict[str, Any] | None = None,
) -> tuple[bytes, float]:
    """Synthesize podcast MP3 audio via remote OpenAI-compatible HTTP TTS (`app.platform.tts`)."""
    _validate_request(text, language)
    segments = _group_tts_segments(text, language)
    if not segments:
        raise PodcastAudioError("讲稿没有可朗读的文字。")

    resolved_cfg = resolve_tts_config(cfg)
    deadline = min(_MAX_SYNTHESIS_TIMEOUT, _SYNTHESIS_TIMEOUT + max(0, len(segments) - 1) * 45.0)
    audio = bytearray()

    try:
        async with asyncio.timeout(deadline):
            for idx, (seg_text, spoken_lang) in enumerate(segments):
                seg_voice = _voice_for_language(spoken_lang, resolved_cfg)
                chunk = await synthesize_speech(
                    seg_text,
                    cfg=resolved_cfg,
                    voice=seg_voice,
                    timeout=min(_PER_SEGMENT_TIMEOUT, deadline),
                )
                if idx > 0:
                    strip_len = _id3v2_header_size(chunk)
                    if strip_len:
                        chunk = chunk[strip_len:]
                if len(audio) + len(chunk) > _MAX_MP3_BYTES:
                    raise PodcastAudioError(_OUTPUT_TOO_LARGE)
                audio.extend(chunk)
    except PodcastAudioError:
        raise
    except TtsError as exc:
        raise PodcastAudioError(exc.message) from None
    except TimeoutError:
        raise PodcastAudioError("在线语音合成超时，请缩短讲稿后重试。") from None

    if not _has_mp3_frame(audio):
        raise PodcastAudioError("云端语音服务未返回可播放的 MP3 音频，请重试。")
    return bytes(audio), _mp3_duration(audio)


def render_mp3(
    text: str,
    language: str = "zh",
    *,
    cfg: dict[str, Any] | None = None,
) -> tuple[bytes, float]:
    """Synchronous convenience wrapper around `render_mp3_in_worker`."""
    return asyncio.run(render_mp3_in_worker(text, language=language, cfg=cfg))
