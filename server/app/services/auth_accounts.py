"""Account registration, atomic first-owner claim, login, recovery, and Cookie sessions."""
from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import User, Workspace, WorkspaceMember
from app.models.auth import AuthAccount, AuthSession, DeveloperAccessToken, UserIdentity
from app.models.local_credential import LocalCredential
from app.services.developer_tokens import verify_and_bind_developer_token
from app.services.auth_security import (
    PAT_SESSION_HOURS,
    SESSION_DAYS_DEFAULT,
    SESSION_DAYS_REMEMBER,
    AuthRateLimit,
    auth_digest,
    client_ip,
    generate_recovery_code,
    hash_password,
    normalize_username,
    read_session_cookie,
    record_auth_attempt,
    recovery_code_digest,
    set_session_cookie,
    validate_password,
    verify_password,
)
from app.services.local_credentials import AuthenticatedPrincipal, tenant_workspace_ids
from app.services.local_credentials import authenticate as authenticate_pat
from app.services.recovery_control import require_normal
from app.services.workspaces import ensure_personal_workspace

_OWNER_CLAIM_LOCK_KEY = 2026120201
_ATTEMPT_WINDOW = timedelta(minutes=15)


@dataclass(frozen=True)
class AccountPayload:
    id: int
    username: str
    display_name: str
    is_owner: bool
    account_tier: str
    has_password: bool
    workspace_id: int
    workspace_slug: str
    workspace_name: str

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "display_name": self.display_name,
            "is_owner": self.is_owner,
            "account_tier": self.account_tier,
            "has_password": self.has_password,
            "workspace_id": self.workspace_id,
            "workspace_slug": self.workspace_slug,
            "workspace_name": self.workspace_name,
        }


def _default_onboarding_prefs(*, force_wizard: bool = True) -> dict:
    return {
        "version": 1,
        "wizard_completed_at": None,
        "wizard_skipped_at": None,
        "tour_completed_at": None,
        "tour_skipped_at": None,
        "checklist_dismissed": False,
        "focus_domains": [],
        "force_wizard": force_wizard,
    }


def _ensure_onboarding_marked_pending(workspace: Workspace) -> None:
    prefs = dict(workspace.preferences or {})
    existing = prefs.get("onboarding")
    focus = list(existing.get("focus_domains") or []) if isinstance(existing, dict) else []
    prefs["onboarding"] = {
        **_default_onboarding_prefs(force_wizard=True),
        "focus_domains": focus,
    }
    workspace.preferences = prefs


async def _allocate_unique_slug(session: AsyncSession, base_username: str) -> str:
    clean = re.sub(r"[^a-z0-9-]", "-", base_username.lower()).strip("-") or "user"
    candidate = f"u-{clean}"[:54]
    existing = await session.scalar(select(Workspace.id).where(Workspace.slug == candidate))
    if existing is None:
        return candidate
    for _ in range(8):
        alt = f"{candidate[:46]}-{secrets.token_hex(3)}"
        if await session.scalar(select(Workspace.id).where(Workspace.slug == alt)) is None:
            return alt
    return f"u-{secrets.token_hex(8)}"


async def _create_account_record(
    session: AsyncSession,
    *,
    username: str,
    display_name: str,
    password_hash: str | None,
    recovery_hash: str | None,
    email: str | None = None,
) -> tuple[AuthAccount, Workspace]:
    """Always isolate new public/OAuth registrations into a fresh `u-<username>` workspace."""
    await session.execute(text(f"SELECT pg_advisory_xact_lock({_OWNER_CLAIM_LOCK_KEY})"))

    taken = await session.scalar(select(AuthAccount.id).where(AuthAccount.username == username))
    if taken is not None:
        raise HTTPException(status_code=409, detail="该用户名已被使用，请换一个用户名。")

    slug = await _allocate_unique_slug(session, username)
    workspace = Workspace(
        slug=slug,
        name=f"{display_name} 的工作区",
        target_role="AI Agent 应用开发工程师",
        target_level="P6",
        industry_key="general",
        is_demo=False,
        preferences={"onboarding": _default_onboarding_prefs(force_wizard=True)},
    )
    session.add(workspace)
    await session.flush()

    user_email = (email or "").strip().lower()
    if not user_email or await session.scalar(select(User.id).where(User.email == user_email)) is not None:
        user_email = f"acct-{secrets.token_hex(8)}@accounts.local.invalid"
    user = User(email=user_email, display_name=display_name)
    session.add(user)
    await session.flush()
    session.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))

    account = AuthAccount(
        username=username,
        display_name=display_name,
        user_id=user.id,
        workspace_id=workspace.id,
        is_owner=False,
        account_tier="standard",
        password_hash=password_hash,
        recovery_hash=recovery_hash,
    )
    session.add(account)
    await session.flush()
    workspace.owner_account_id = account.id
    await session.flush()
    return account, workspace


async def issue_browser_session(
    session: AsyncSession,
    request: Request,
    response: Response,
    *,
    account: AuthAccount | None,
    workspace: Workspace,
    is_owner: bool,
    auth_method: str,
    remember_me: bool = False,
    credential_id: str | None = None,
    developer_token_id: int | None = None,
) -> AuthSession:
    raw_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    if auth_method == "pat":
        ttl = timedelta(hours=PAT_SESSION_HOURS)
    else:
        ttl = timedelta(days=SESSION_DAYS_REMEMBER if remember_me else SESSION_DAYS_DEFAULT)
    expires_at = now + ttl
    ua = (request.headers.get("user-agent") or "")[:256] or None

    row = AuthSession(
        token_hash=auth_digest("session", raw_token),
        account_id=account.id if account else None,
        credential_id=credential_id,
        developer_token_id=developer_token_id,
        workspace_slug=workspace.slug,
        workspace_id=workspace.id,
        is_owner=is_owner,
        auth_method=auth_method,
        remember_me=remember_me,
        user_agent=ua,
        created_at=now,
        expires_at=expires_at,
        last_seen_at=now,
    )
    session.add(row)
    await session.flush()
    set_session_cookie(request, response, raw_token, max_age=int(ttl.total_seconds()))
    return row


async def register_account(
    session: AsyncSession,
    request: Request,
    response: Response,
    *,
    username_raw: str,
    password: str,
    display_name: str | None = None,
    remember_me: bool = False,
    account_tier: str = "standard",
    developer_token: str | None = None,
) -> tuple[AccountPayload, str]:
    if not get_settings().auth_allow_registration:
        raise HTTPException(status_code=403, detail="当前实例已关闭公开注册，请联系管理员。")

    tier = (account_tier or "standard").strip().lower()
    if tier not in {"standard", "developer"}:
        raise HTTPException(status_code=422, detail="账号类型必须为 standard 或 developer。")

    await record_auth_attempt(session, AuthRateLimit("register-ip", client_ip(request), 8, timedelta(hours=1)))
    username = normalize_username(username_raw)
    validate_password(password, username=username)

    pw_hash = await hash_password(password)
    recovery_code = generate_recovery_code()
    rec_hash = recovery_code_digest(recovery_code)
    shown_name = (display_name or "").strip()[:120] or username

    account, workspace = await _create_account_record(
        session,
        username=username,
        display_name=shown_name,
        password_hash=pw_hash,
        recovery_hash=rec_hash,
    )
    dev_token_id: int | None = None
    if tier == "developer":
        tok_row = await verify_and_bind_developer_token(
            session, developer_token, account_id=account.id
        )
        account.account_tier = "developer"
        dev_token_id = tok_row.id

    await issue_browser_session(
        session,
        request,
        response,
        account=account,
        workspace=workspace,
        is_owner=account.is_owner,
        auth_method="password",
        remember_me=remember_me,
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
        recovery_code,
    )


async def login_with_password(
    session: AsyncSession,
    request: Request,
    response: Response,
    *,
    username_raw: str,
    password: str,
    remember_me: bool = False,
    developer_token: str | None = None,
) -> AccountPayload:
    username = (username_raw or "").strip().lower()
    await record_auth_attempt(
        session,
        AuthRateLimit("login-ip", client_ip(request), 30, _ATTEMPT_WINDOW),
        AuthRateLimit("login-user", username or "blank", 10, _ATTEMPT_WINDOW),
    )

    account = await session.scalar(select(AuthAccount).where(AuthAccount.username == username))
    if account is None or not account.password_hash:
        await verify_password(password, None)
        raise HTTPException(status_code=401, detail="用户名或密码不正确。")

    if not await verify_password(password, account.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码不正确。")

    dev_token_id: int | None = None
    if account.account_tier == "developer":
        tok_row = await verify_and_bind_developer_token(
            session, developer_token, account_id=account.id
        )
        dev_token_id = tok_row.id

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
        remember_me=remember_me,
        developer_token_id=dev_token_id,
    )
    await session.commit()
    return AccountPayload(
        id=account.id,
        username=account.username,
        display_name=account.display_name,
        is_owner=account.is_owner,
        account_tier=account.account_tier,
        has_password=True,
        workspace_id=workspace.id,
        workspace_slug=workspace.slug,
        workspace_name=workspace.name,
    )


async def login_with_pat(
    session: AsyncSession,
    request: Request,
    response: Response,
    *,
    workspace_slug: str,
    token: str,
) -> dict:
    principal = await authenticate_pat((token or "").strip())
    slug = (workspace_slug or "").strip() or get_settings().default_workspace_slug

    stmt = select(Workspace)
    if principal.is_owner:
        non_owner_ws = select(AuthAccount.workspace_id).where(AuthAccount.is_owner.is_(False))
        non_owner_owned = select(Workspace.id).where(
            Workspace.owner_account_id.is_not(None),
            Workspace.owner_account_id.not_in(select(AuthAccount.id).where(AuthAccount.is_owner.is_(True))),
        )
        stmt = stmt.where(
            Workspace.slug == slug,
            Workspace.id.not_in(tenant_workspace_ids()),
            Workspace.id.not_in(non_owner_ws),
            Workspace.id.not_in(non_owner_owned),
        )
    else:
        stmt = stmt.where(Workspace.id == principal.workspace_id)
        if slug:
            stmt = stmt.where(Workspace.slug == slug)
    workspace = (await session.execute(stmt)).scalar_one_or_none()
    if workspace is None:
        raise HTTPException(status_code=404, detail="未找到指定工作区，或当前令牌无权访问该工作区。")

    await issue_browser_session(
        session,
        request,
        response,
        account=None,
        workspace=workspace,
        is_owner=principal.is_owner,
        auth_method="pat",
        remember_me=False,
        credential_id=principal.credential_id,
    )
    await session.commit()
    return {
        "authenticated": True,
        "auth_method": "pat",
        "is_owner": principal.is_owner,
        "account": None,
        "workspace": {
            "id": workspace.id,
            "slug": workspace.slug,
            "name": workspace.name,
            "is_demo": workspace.is_demo,
        },
    }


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


async def claim_owner_with_api_token(
    session: AsyncSession,
    request: Request,
    *,
    account_id: int,
    api_token_raw: str,
    auth_method: str = "password",
) -> dict:
    await record_auth_attempt(
        session,
        AuthRateLimit("claim-owner-ip", client_ip(request), 10, _ATTEMPT_WINDOW),
        AuthRateLimit("claim-owner-acct", str(account_id), 6, _ATTEMPT_WINDOW),
    )

    candidate = (api_token_raw or "").strip()
    if not candidate:
        raise HTTPException(status_code=403, detail="服务端 API_TOKEN 校验未通过。")

    expected_env_token = (get_settings().api_token or "").strip()
    token_ok = bool(expected_env_token and secrets.compare_digest(candidate, expected_env_token))
    if not token_ok:
        try:
            pat_principal = await authenticate_pat(candidate)
            token_ok = bool(pat_principal.is_owner)
        except HTTPException:
            token_ok = False
    if not token_ok:
        raise HTTPException(status_code=403, detail="服务端 API_TOKEN 校验未通过。")

    await session.execute(text(f"SELECT pg_advisory_xact_lock({_OWNER_CLAIM_LOCK_KEY})"))
    account = await session.get(AuthAccount, account_id, with_for_update=True)
    if account is None:
        raise HTTPException(status_code=404, detail="账号不存在。")

    other_owner_id = await session.scalar(
        select(AuthAccount.id).where(AuthAccount.is_owner.is_(True), AuthAccount.id != account.id).limit(1)
    )
    if other_owner_id is not None:
        raise HTTPException(status_code=409, detail="当前实例已存在管理员账号，无法重复认领。")

    try:
        personal = await ensure_personal_workspace(session)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    prev_ws_id = account.workspace_id
    if prev_ws_id and prev_ws_id != personal.id:
        prev_ws = await session.get(Workspace, prev_ws_id)
        if prev_ws is not None and not prev_ws.is_demo:
            prev_ws.owner_account_id = account.id

    personal.owner_account_id = account.id
    member = await session.get(WorkspaceMember, (personal.id, account.user_id))
    if member is None:
        session.add(WorkspaceMember(workspace_id=personal.id, user_id=account.user_id, role="owner"))
    else:
        member.role = "owner"

    account.is_owner = True
    account.workspace_id = personal.id

    await session.execute(
        update(AuthSession)
        .where(AuthSession.account_id == account.id)
        .values(is_owner=True, workspace_id=personal.id, workspace_slug=personal.slug)
    )
    await session.commit()

    identities = await list_account_identities(session, account.id)
    return {
        "authenticated": True,
        "auth_method": auth_method,
        "is_owner": True,
        "account": {
            "id": account.id,
            "username": account.username,
            "display_name": account.display_name,
            "is_owner": True,
            "account_tier": account.account_tier,
            "has_password": bool(account.password_hash),
            "workspace_id": personal.id,
            "workspace_slug": personal.slug,
            "workspace_name": personal.name,
        },
        "workspace": {
            "id": personal.id,
            "slug": personal.slug,
            "name": personal.name,
            "is_demo": personal.is_demo,
        },
        "identities": identities,
    }


async def authenticate_cookie_session(request: Request) -> AuthenticatedPrincipal | None:
    raw = read_session_cookie(request)
    if not raw or len(raw) > 512:
        return None
    from app import db

    token_hash = auth_digest("session", raw)
    now = datetime.now(timezone.utc)
    async with db.SessionLocal() as session, session.begin():
        generation = await require_normal(session)
        row = await session.get(AuthSession, token_hash)
        if row is None or row.expires_at <= now:
            if row is not None:
                await session.delete(row)
            return None

        if row.auth_method == "pat":
            if not row.credential_id:
                await session.delete(row)
                return None
            cred = await session.get(LocalCredential, row.credential_id)
            if cred is None or cred.revoked_at is not None or cred.expires_at <= now or cred.generation != generation:
                await session.delete(row)
                return None
            row.last_seen_at = now
            return AuthenticatedPrincipal(
                credential_id=cred.id,
                generation=generation,
                kind="OWNER" if row.is_owner else "WORKSPACE",
                workspace_id=None if row.is_owner else row.workspace_id,
                account_id=None,
                username=None,
                auth_method="pat",
            )

        account = await session.get(AuthAccount, row.account_id) if row.account_id else None
        if account is None:
            await session.delete(row)
            return None

        acct_tier = "developer" if account.account_tier == "developer" else "standard"
        if acct_tier == "developer":
            dev_tok = (
                await session.get(DeveloperAccessToken, row.developer_token_id)
                if row.developer_token_id
                else None
            )
            if (
                dev_tok is None
                or dev_tok.revoked_at is not None
                or dev_tok.expires_at <= now
                or dev_tok.bound_account_id != account.id
            ):
                await session.delete(row)
                return None

        row.last_seen_at = now
        return AuthenticatedPrincipal(
            credential_id=f"acct:{account.id}",
            generation=generation,
            kind="OWNER" if account.is_owner else "WORKSPACE",
            workspace_id=None if account.is_owner else account.workspace_id,
            account_id=account.id,
            username=account.username,
            auth_method=row.auth_method if row.auth_method in {"password", "oauth"} else "password",
            account_tier=acct_tier,
        )


async def list_account_identities(session: AsyncSession, account_id: int) -> list[dict]:
    rows = (
        await session.execute(
            select(UserIdentity).where(UserIdentity.account_id == account_id).order_by(UserIdentity.id)
        )
    ).scalars().all()
    return [
        {
            "provider": r.provider,
            "provider_name": r.provider_name,
            "provider_email": r.provider_email,
            "avatar_url": r.avatar_url,
            "linked_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


async def has_any_registered_account(session: AsyncSession) -> bool:
    return (await session.scalar(select(func.count(AuthAccount.id)))) > 0
