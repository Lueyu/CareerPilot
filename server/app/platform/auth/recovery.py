"""安全恢复码密码重置与在线密码修改（吊销旧会话）。"""
from __future__ import annotations

import secrets

from fastapi import HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Workspace
from app.models.auth import AuthAccount, AuthSession
from app.platform.auth.developer_tokens import verify_and_bind_developer_token
from app.platform.auth.registration import _ATTEMPT_WINDOW, AccountPayload
from app.platform.auth.security import (
    AuthRateLimit,
    auth_digest,
    client_ip,
    generate_recovery_code,
    hash_password,
    read_session_cookie,
    record_auth_attempt,
    recovery_code_digest,
    validate_password,
    verify_password,
)
from app.platform.auth.sessions import issue_browser_session

async def recover_account_password(
    session: AsyncSession,
    request: Request,
    response: Response,
    *,
    username_raw: str,
    recovery_code: str,
    new_password: str,
    developer_token: str | None = None,
) -> tuple[AccountPayload, str]:
    username = (username_raw or "").strip().lower()
    await record_auth_attempt(
        session,
        AuthRateLimit("recover-ip", client_ip(request), 15, _ATTEMPT_WINDOW),
        AuthRateLimit("recover-user", username or "blank", 6, _ATTEMPT_WINDOW),
    )

    supplied_hash = recovery_code_digest(recovery_code)
    validate_password(new_password, username=username)

    account = await session.scalar(select(AuthAccount).where(AuthAccount.username == username).with_for_update())
    if account is None or not account.recovery_hash or not secrets.compare_digest(account.recovery_hash, supplied_hash):
        raise HTTPException(status_code=401, detail="用户名或 32 位安全恢复码不正确。")

    dev_token_id: int | None = None
    if account.account_tier == "developer":
        tok_row = await verify_and_bind_developer_token(
            session, developer_token, account_id=account.id
        )
        dev_token_id = tok_row.id

    new_recovery = generate_recovery_code()
    account.password_hash = await hash_password(new_password)
    account.recovery_hash = recovery_code_digest(new_recovery)
    # Revoke all existing sessions on recovery.
    await session.execute(delete(AuthSession).where(AuthSession.account_id == account.id))

    workspace = await session.get(Workspace, account.workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="关联工作区不存在。")

    await issue_browser_session(
        session,
        request,
        response,
        account=account,
        workspace=workspace,
        is_owner=account.is_owner,
        auth_method="password",
        remember_me=False,
        developer_token_id=dev_token_id,
    )
    await session.commit()
    return (
        AccountPayload(
            id=account.id,
            username=account.username,
            display_name=account.display_name,
            is_owner=account.is_owner,
            account_tier=account.account_tier,
            has_password=True,
            workspace_id=workspace.id,
            workspace_slug=workspace.slug,
            workspace_name=workspace.name,
        ),
        new_recovery,
    )


async def change_account_password(
    session: AsyncSession,
    request: Request,
    *,
    account_id: int,
    current_password: str | None,
    new_password: str,
) -> str | None:
    await record_auth_attempt(
        session,
        AuthRateLimit("change-pw", str(account_id), 10, _ATTEMPT_WINDOW),
    )
    account = await session.get(AuthAccount, account_id, with_for_update=True)
    if account is None:
        raise HTTPException(status_code=404, detail="账号不存在。")

    validate_password(new_password, username=account.username)
    if account.password_hash:
        if not current_password or not await verify_password(current_password, account.password_hash):
            raise HTTPException(status_code=401, detail="当前密码不正确。")

    account.password_hash = await hash_password(new_password)
    new_recovery: str | None = None
    if not account.recovery_hash:
        new_recovery = generate_recovery_code()
        account.recovery_hash = recovery_code_digest(new_recovery)

    # Revoke every other browser session except current cookie session.
    raw_cookie = read_session_cookie(request)
    current_hash = auth_digest("session", raw_cookie) if raw_cookie else None
    stmt = delete(AuthSession).where(AuthSession.account_id == account.id)
    if current_hash:
        stmt = stmt.where(AuthSession.token_hash != current_hash)
    await session.execute(stmt)
    await session.commit()
    return new_recovery

