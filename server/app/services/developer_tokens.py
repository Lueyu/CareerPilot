"""Owner-issued Developer Access Tokens (`cp_dev_live_...`) for role-split developer diagnostics."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuthAccount, AuthSession, DeveloperAccessToken
from app.services.auth_security import auth_digest

_TOKEN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
TOKEN_PREFIX_HEADER = "cp_dev_live_"


def _mint_raw_developer_token() -> tuple[str, str]:
    body = "".join(secrets.choice(_TOKEN_ALPHABET) for _ in range(20))
    grouped = "-".join(body[i : i + 4] for i in range(0, 20, 4))
    raw = f"{TOKEN_PREFIX_HEADER}{grouped}"
    prefix = f"{TOKEN_PREFIX_HEADER}{body[:4]}"
    return raw, prefix


def normalize_developer_token(raw: str | None) -> str:
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    if cleaned.lower().startswith(TOKEN_PREFIX_HEADER):
        suffix = cleaned[len(TOKEN_PREFIX_HEADER) :].replace("-", "").replace(" ", "").upper()
        if len(suffix) >= 8:
            grouped = "-".join(suffix[i : i + 4] for i in range(0, len(suffix), 4))
            return f"{TOKEN_PREFIX_HEADER}{grouped}"
    return cleaned


def developer_token_digest(raw: str) -> str:
    norm = normalize_developer_token(raw)
    return auth_digest("dev_token", norm)


async def issue_developer_token(
    session: AsyncSession,
    *,
    note: str = "",
    days: int = 90,
    issued_by_account_id: int | None = None,
    for_username: str | None = None,
) -> tuple[DeveloperAccessToken, str]:
    if not 1 <= days <= 365:
        raise HTTPException(status_code=422, detail="开发者令牌有效期须在 1–365 天之间。")
    bound_id: int | None = None
    if for_username and for_username.strip():
        target = await session.scalar(
            select(AuthAccount).where(AuthAccount.username == for_username.strip().lower())
        )
        if target is None:
            raise HTTPException(status_code=404, detail="指定的绑定用户名不存在。")
        bound_id = target.id

    raw_token, prefix = _mint_raw_developer_token()
    now = datetime.now(timezone.utc)
    row = DeveloperAccessToken(
        token_prefix=prefix,
        token_hmac_sha256=developer_token_digest(raw_token),
        issued_by_account_id=issued_by_account_id,
        bound_account_id=bound_id,
        note=(note or "").strip()[:200],
        expires_at=now + timedelta(days=days),
        created_at=now,
    )
    session.add(row)
    await session.flush()
    return row, raw_token


async def verify_and_bind_developer_token(
    session: AsyncSession,
    raw_token: str | None,
    *,
    account_id: int,
) -> DeveloperAccessToken:
    norm = normalize_developer_token(raw_token)
    if not norm:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "DEV_TOKEN_REQUIRED",
                "message": "开发者账号注册与登录必须提供由管理员签发的有效开发者令牌。",
            },
        )
    digest = developer_token_digest(norm)
    now = datetime.now(timezone.utc)
    row = await session.scalar(
        select(DeveloperAccessToken)
        .where(DeveloperAccessToken.token_hmac_sha256 == digest)
        .with_for_update()
    )
    if row is None:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "DEV_TOKEN_INVALID",
                "message": "开发者授权令牌无效，请向系统管理员获取有效签发令牌。",
            },
        )
    if row.revoked_at is not None:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "DEV_TOKEN_REVOKED",
                "message": "该开发者授权令牌已被管理员吊销 (DEV_TOKEN_REVOKED)。",
            },
        )
    if row.expires_at <= now:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "DEV_TOKEN_EXPIRED",
                "message": "该开发者授权令牌已过期，请向管理员重新申请签发。",
            },
        )
    if row.bound_account_id is not None and row.bound_account_id != account_id:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "DEV_TOKEN_ALREADY_BOUND",
                "message": "该开发者授权令牌已绑定其他开发者账号，不可混用。",
            },
        )
    row.bound_account_id = account_id
    row.last_used_at = now
    await session.flush()
    return row


async def list_developer_tokens(session: AsyncSession) -> list[dict]:
    now = datetime.now(timezone.utc)
    rows = (
        await session.execute(
            select(DeveloperAccessToken, AuthAccount.username)
            .outerjoin(AuthAccount, AuthAccount.id == DeveloperAccessToken.bound_account_id)
            .order_by(DeveloperAccessToken.id.desc())
        )
    ).all()
    items: list[dict] = []
    for tok, bound_username in rows:
        if tok.revoked_at is not None:
            status = "REVOKED"
        elif tok.expires_at <= now:
            status = "EXPIRED"
        else:
            status = "ACTIVE"
        items.append(
            {
                "id": tok.id,
                "token_prefix": tok.token_prefix,
                "bound_account_id": tok.bound_account_id,
                "bound_username": bound_username,
                "note": tok.note,
                "status": status,
                "created_at": tok.created_at.isoformat() if tok.created_at else None,
                "expires_at": tok.expires_at.isoformat() if tok.expires_at else None,
                "last_used_at": tok.last_used_at.isoformat() if tok.last_used_at else None,
                "revoked_at": tok.revoked_at.isoformat() if tok.revoked_at else None,
            }
        )
    return items


async def revoke_developer_token(session: AsyncSession, token_id: int) -> dict:
    now = datetime.now(timezone.utc)
    tok = await session.get(DeveloperAccessToken, token_id, with_for_update=True)
    if tok is None:
        raise HTTPException(status_code=404, detail="未找到对应的开发者令牌。")
    if tok.revoked_at is None:
        tok.revoked_at = now
    # Also delete any active browser sessions bound to this token immediately
    from sqlalchemy import delete

    await session.execute(delete(AuthSession).where(AuthSession.developer_token_id == tok.id))
    await session.flush()
    return {
        "id": tok.id,
        "token_prefix": tok.token_prefix,
        "status": "REVOKED",
        "revoked_at": tok.revoked_at.isoformat(),
    }
