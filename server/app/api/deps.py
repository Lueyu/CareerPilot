"""Authenticated principals (HttpOnly Cookie session + PAT) and workspace isolation."""
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.models import Workspace
from app.models.auth import AuthAccount
from app.platform.auth.local_credentials import AuthenticatedPrincipal, authenticate, tenant_workspace_ids

try:
    from app.platform.auth.sessions import authenticate_cookie_session
    from app.platform.auth.security import UNSAFE_METHODS, read_session_cookie, verify_csrf_origin
except ModuleNotFoundError:  # minimal public-only image omits personal cookie auth
    authenticate_cookie_session = None  # type: ignore[assignment]
    UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
    read_session_cookie = None  # type: ignore[assignment]
    verify_csrf_origin = None  # type: ignore[assignment]


async def require_auth(
    request: Request = None,
    authorization: str | None = Header(default=None),
    x_api_token: str | None = Header(default=None),
) -> AuthenticatedPrincipal:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_api_token:
        token = x_api_token

    if token:
        return await authenticate(token)

    if (
        read_session_cookie is not None
        and verify_csrf_origin is not None
        and authenticate_cookie_session is not None
        and isinstance(request, Request)
        and read_session_cookie(request)
    ):
        verify_csrf_origin(request)
        principal = await authenticate_cookie_session(request)
        if principal is not None:
            return principal
        raise HTTPException(status_code=401, detail="登录会话已失效，请重新登录。")

    return await authenticate(None)


async def require_local_owner(scope: AuthenticatedPrincipal = Depends(require_auth)) -> None:
    if not scope.is_owner:
        raise HTTPException(status_code=403, detail="local owner required")


def _non_owner_account_workspace_ids():
    return select(AuthAccount.workspace_id).where(AuthAccount.is_owner.is_(False))


def non_owner_owned_workspace_ids():
    return select(Workspace.id).where(
        Workspace.owner_account_id.is_not(None),
        Workspace.owner_account_id.not_in(select(AuthAccount.id).where(AuthAccount.is_owner.is_(True))),
    )


def resolve_principal_workspace_stmt(_auth: AuthenticatedPrincipal, x_workspace: str | None = None):
    req_slug = (x_workspace or "").strip() or None
    if req_slug == "demo":
        return select(Workspace).where(Workspace.slug == "demo", Workspace.is_demo.is_(True))

    if _auth.account_id is not None:
        if not _auth.is_owner:
            owned_clause = or_(
                Workspace.owner_account_id == _auth.account_id,
                Workspace.id == _auth.workspace_id,
            )
            if req_slug is not None:
                return select(Workspace).where(
                    owned_clause,
                    Workspace.is_demo.is_(False),
                    Workspace.slug == req_slug,
                )
            return select(Workspace).where(Workspace.id == _auth.workspace_id)

        slug = req_slug or get_settings().default_workspace_slug
        owner_clause = or_(
            Workspace.owner_account_id == _auth.account_id,
            and_(
                Workspace.owner_account_id.is_(None),
                Workspace.id.not_in(tenant_workspace_ids()),
                Workspace.id.not_in(_non_owner_account_workspace_ids()),
            ),
        )
        return select(Workspace).where(Workspace.slug == slug, owner_clause)

    if _auth.is_owner:
        slug = req_slug or get_settings().default_workspace_slug
        return select(Workspace).where(
            Workspace.slug == slug,
            Workspace.id.not_in(tenant_workspace_ids()),
            Workspace.id.not_in(_non_owner_account_workspace_ids()),
            Workspace.id.not_in(non_owner_owned_workspace_ids()),
        )

    stmt = select(Workspace).where(Workspace.id == _auth.workspace_id)
    if req_slug is not None:
        stmt = stmt.where(Workspace.slug == req_slug)
    return stmt


async def get_workspace(
    request: Request = None,
    session: AsyncSession = Depends(get_session),
    _auth: AuthenticatedPrincipal = Depends(require_auth),
    x_workspace: str | None = Header(default=None),
) -> Workspace:
    req_slug = (x_workspace or "").strip() or None
    if req_slug == "demo" and isinstance(request, Request) and request.method.upper() in UNSAFE_METHODS:
        raise HTTPException(status_code=403, detail="演示工作区仅支持只读浏览。")

    statement = resolve_principal_workspace_stmt(_auth, req_slug)
    ws = (await session.execute(statement)).scalar_one_or_none()
    if ws is None:
        raise HTTPException(status_code=404, detail="workspace not found")
    if (ws.is_demo or ws.slug == "demo") and isinstance(request, Request) and request.method.upper() in UNSAFE_METHODS:
        raise HTTPException(status_code=403, detail="演示工作区仅支持只读浏览。")
    return ws


async def require_developer_workspace(
    ws: Workspace = Depends(get_workspace),
    _auth: AuthenticatedPrincipal = Depends(require_auth),
) -> Workspace:
    allowed = (not ws.is_demo) and (
        (_auth.account_id is None and _auth.is_owner)
        or (
            _auth.account_tier == "developer"
            and (
                _auth.is_owner
                or ws.id == _auth.workspace_id
                or getattr(ws, "owner_account_id", None) == _auth.account_id
            )
        )
    )
    if not allowed:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "DEVELOPER_TIER_REQUIRED",
                "message": "该工程诊断能力仅对已通过签发令牌认证的开发者账号开放。",
            },
        )
    return ws
