"""Workspace-scoped Cloud ASR audio transcription endpoint (Hold-to-Talk)."""
from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_workspace
from app.db import get_session
from app.models import Workspace
from app.platform.asr import (
    ALLOWED_AUDIO_CONTENT_TYPES,
    ALLOWED_AUDIO_EXTENSIONS,
    MAX_ASR_AUDIO_BYTES,
    AsrError,
    resolve_asr_config,
    transcribe_audio_bytes,
)

router = APIRouter(prefix="/audio", tags=["语音转写"])


@router.post("/transcribe")
async def transcribe_audio(
    file: Annotated[UploadFile, File(...)],
    language: Annotated[str | None, Form()] = None,
    ws: Workspace = Depends(get_workspace),
    session: AsyncSession = Depends(get_session),
):
    """Receive recorded audio (<=5MB) and transcribe via configured Cloud ASR (SiliconFlow SenseVoiceSmall)."""
    filename = Path(file.filename or "voice.webm").name[:120]
    ext = Path(filename).suffix.lower()
    raw_ct = (file.content_type or "audio/webm").split(";")[0].strip().lower()
    if raw_ct not in ALLOWED_AUDIO_CONTENT_TYPES and ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(
            422,
            {"code": "ASR_UNSUPPORTED_FORMAT", "message": f"不支持的音频格式：{raw_ct or ext}"},
        )

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_ASR_AUDIO_BYTES:
            raise HTTPException(
                413,
                {"code": "ASR_AUDIO_TOO_LARGE", "message": "单次录音不能超过 5MB（约 60 秒）。"},
            )
        chunks.append(chunk)

    data = b"".join(chunks)
    if not data:
        raise HTTPException(
            422,
            {"code": "ASR_EMPTY_AUDIO", "message": "未采集到有效音频内容，请按住按钮说话后再松手。"},
        )

    cfg = await resolve_asr_config(session, ws.id)
    try:
        return await transcribe_audio_bytes(
            cfg,
            filename=filename,
            content_type=raw_ct or "audio/webm",
            data=data,
            language=language,
        )
    except AsrError as exc:
        raise HTTPException(exc.status_code, {"code": exc.code, "message": exc.message}) from exc
